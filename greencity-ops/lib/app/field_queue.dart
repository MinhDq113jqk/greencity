part of 'session.dart';

class FieldQueue extends ChangeNotifier {
  factory FieldQueue(OpsSession session) =>
      session._queue ??= FieldQueue._(session);
  FieldQueue._(this.session)
    : scope = session.scope,
      revision = session.revision;
  final OpsSession session;
  final String scope;
  final int revision;
  String get indexKey => '$scope:pending';
  String get draftsKey => '$scope:reports';
  String get patrolKey => '$scope:patrol';
  String photoKey(Json photo) => '$scope:photo:${photo['key']}';
  String _oldDraftKey(String slot) => '$scope:draft:$slot';

  List<Json> _items = [];
  List<Json> _drafts = [];
  List<Json> _patrol = [];
  List<Json> get patrol => List.unmodifiable(_patrol);
  List<Json> get photos => List.unmodifiable(_items);
  List<Json> get drafts => List.unmodifiable(_drafts);
  int get count => _items.length + _drafts.length + _patrol.length;
  bool ready = false;
  String? loadError;
  Future<void> _tail = Future.value();
  Timer? _timer;
  bool _closed = false;
  bool syncing = false;
  final _sending = <String, Future<void>>{};
  bool isSending(Json photo) => _sending.containsKey(photo['key']);
  static const _backoff = [10, 30, 120];

  void _check() {
    if (_closed) throw const ScopeCancelledException();
    session.check(revision);
  }

  void _changed() {
    if (!_closed) notifyListeners();
  }

  Future<T> _serial<T>(Future<T> Function() work) {
    final result = _tail.then((_) async {
      _check();
      if (!ready) await _load();
      _check();
      return work();
    });
    _tail = result.then<void>((_) {}, onError: (Object _) {});
    return result;
  }

  Future<List<Json>> _read(String location) async {
    final bytes = await session.vault.read(location);
    _check();
    if (bytes == null) return [];
    final value = jsonDecode(utf8.decode(bytes)) as List;
    return value.cast<Json>().toList();
  }

  Future<void> _load() async {
    final photos = await _read(indexKey);
    final reports = await _read(draftsKey);
    final logs = await _read(patrolKey);
    _check();
    _items = photos;
    _drafts = reports;
    _patrol = logs;
    loadError = null;
    ready = true;
    _changed();
  }

  Future<void> start() async {
    try {
      await _serial(() async {});
      if (loadError != null) {
        loadError = null;
        _changed();
      }
      schedule();
    } on ScopeCancelledException {
      return;
    } catch (e) {
      loadError = failure(e);
      _changed();
    }
  }

  Future<void> _save(List<Json> items, {bool reports = false}) async {
    _check();
    final location = reports ? draftsKey : indexKey;
    if (items.isEmpty) {
      await session.vault.delete(location);
    } else {
      await session.vault.write(location, utf8.encode(jsonEncode(items)));
    }
    _check();
    if (reports) {
      _drafts = items;
    } else {
      _items = items;
    }
    _changed();
  }

  Future<List<Json>> pending() => _serial(() async => photos);

  Future<void> _savePatrol(List<Json> logs) async {
    _check();
    if (logs.isEmpty) {
      await session.vault.delete(patrolKey);
    } else {
      await session.vault.write(patrolKey, utf8.encode(jsonEncode(logs)));
    }
    _check();
    _patrol = logs;
    _changed();
  }

  Future<Json> _preparePatrol(String digest, String path, Json body) =>
      _serial(() async {
        final previous = _patrol
            .where((log) => log['digest'] == digest)
            .firstOrNull;
        if (previous != null) return previous;
        final log = <String, dynamic>{
          'digest': digest,
          'path': path,
          'body': body,
          'time': session.clock().toUtc().toIso8601String(),
          'key': session.newKey(),
        };
        await _savePatrol([..._patrol, log]);
        return log;
      });

  Future<void> _dropPatrol(Json event) => _serial(() async {
    await _savePatrol(_patrol.where((v) => v['key'] != event['key']).toList());
  });

  bool sendingPatrol(Json event) =>
      session._sendingEvents.containsKey('$revision:${event['digest']}');

  Future<void> retryPatrol(Json event) async {
    _check();
    if (!_patrol.contains(event) || sendingPatrol(event)) return;
    final path = event['path'] as String;
    if (!RegExp(r'^/security/patrol-windows/[a-zA-Z0-9-]+/logs$')
            .hasMatch(path) ||
        session.role != FieldRole.security) {
      throw const ScopeCancelledException();
    }
    await session.recordEvent(path, event['body'] as Json, 'occurred_at');
  }

  Future<void> discardPatrol(Json event) async {
    _check();
    if (sendingPatrol(event)) return;
    await _dropPatrol(event);
  }

  Future<Json?> readDraft(String slot) => _serial(() async {
    final item = _drafts.where((e) => e['slot'] == slot).firstOrNull;
    if (item != null) return item;
    final bytes = await session.vault.read(_oldDraftKey(slot));
    _check();
    return bytes == null ? null : jsonDecode(utf8.decode(bytes)) as Json;
  });

  Future<void> saveDraft(String slot, Json draft) => _serial(() async {
    final item = <String, dynamic>{
      ...draft,
      'slot': slot,
      'saved': DateTime.now().toUtc().toIso8601String(),
    };
    await _save([
      item,
      ..._drafts.where((e) => e['slot'] != slot),
    ], reports: true);
    await session.vault.delete(_oldDraftKey(slot));
  });

  Future<void> deleteDraft(String slot, String key) => _serial(() async {
    final saved = _drafts.where((e) => e['slot'] == slot).firstOrNull;
    if (saved != null && saved['key'] != key) return;
    await session.vault.delete(_oldDraftKey(slot));
    await _save(
      _drafts.where((e) => e['slot'] != slot).toList(),
      reports: true,
    );
  });

  Future<Json> add(
    Uint8List bytes,
    String kind,
    String id,
    String label,
    String? stage,
  ) => _serial(() async {
    if (bytes.isEmpty || bytes.length > 10 * 1024 * 1024) {
      throw const ApiError(
        message: 'Chụp lại ảnh có dung lượng dưới 10 megabyte.',
      );
    }
    final photo = <String, dynamic>{
      'kind': kind,
      'id': id,
      'label': label,
      'stage': stage,
      'key': session.newKey(),
      'created': DateTime.now().toUtc().toIso8601String(),
      'attempts': 0,
    };
    await session.vault.write(photoKey(photo), bytes);
    try {
      await _save([..._items, photo]);
    } catch (_) {
      if (!_closed) await session.vault.delete(photoKey(photo));
      rethrow;
    }
    return photo;
  });

  Future<void> _drop(Json photo) async {
    await _save(_items.where((e) => e['key'] != photo['key']).toList());
    await session.vault.delete(photoKey(photo));
  }

  Future<void> remove(Json photo) => _serial(() async {
    if (isSending(photo)) {
      throw const ApiError(message: 'Ảnh đang được gửi. Vui lòng chờ kết quả.');
    }
    await _drop(photo);
    schedule();
  });

  bool _temporary(Object e) =>
      e is ApiError &&
      (e.code == 'ERR-NETWORK' ||
          e.code == 'ERR-NETWORK-TIMEOUT' ||
          {408, 429, 500, 502, 503, 504}.contains(e.status));

  bool _canRetry(Json item) =>
      item['blocked'] != true && (item['attempts'] ?? 0) <= _backoff.length;

  DateTime _due(Json item) =>
      DateTime.tryParse(textOf(item['next'])) ??
      DateTime.fromMillisecondsSinceEpoch(0, isUtc: true);

  void pause() {
    _timer?.cancel();
    _timer = null;
  }

  void schedule() {
    pause();
    if (_closed ||
        !session.automaticUploads ||
        !session.foreground ||
        syncing ||
        !ready ||
        loadError != null) {
      return;
    }
    final eligible =
        _items.where((e) => !isSending(e) && _canRetry(e)).map(_due).toList()
          ..sort();
    if (eligible.isEmpty) return;
    final delay = eligible.first.difference(session.clock().toUtc());
    _timer = Timer(
      delay.isNegative ? const Duration(seconds: 1) : delay,
      () async {
        try {
          await synchronize(automatic: true);
        } on ScopeCancelledException {
          return;
        } catch (e) {
          pause();
          loadError = failure(e);
          _changed();
        }
      },
    );
  }

  Future<void> synchronize({bool automatic = false}) async {
    _check();
    if (syncing || !session.foreground) return;
    syncing = true;
    pause();
    _changed();
    try {
      final items = await pending();
      for (final item in items) {
        _check();
        if (!session.foreground || session.busy) break;
        if (automatic &&
            (!_canRetry(item) || _due(item).isAfter(session.clock().toUtc()))) {
          continue;
        }
        if (!automatic && item['blocked'] == true) continue;
        try {
          await send(item);
        } on ScopeCancelledException {
          rethrow;
        } on ApiError catch (e) {
          if (e.isUnauthorized || _temporary(e)) break;
        }
      }
    } finally {
      syncing = false;
      _changed();
      schedule();
    }
  }

  Future<void> send(Json photo) async {
    _check();
    final key = photo['key'] as String;
    final running = _sending[key];
    if (running != null) return running;
    final task = _send(key);
    _sending[key] = task;
    _changed();
    try {
      await task;
    } finally {
      _sending.remove(key);
      _changed();
      schedule();
    }
  }

  Future<void> _send(String key) async {
    final item = await _serial(
      () async => _items.where((e) => e['key'] == key).firstOrNull,
    );
    if (item == null) return;
    final attempts = (item['attempts'] as int? ?? 0) + 1;
    try {
      await _upload(item);
    } on ScopeCancelledException {
      rethrow;
    } catch (e) {
      _check();
      final retry = _temporary(e) && attempts <= _backoff.length;
      final wait = e is ApiError ? e.retryAfterSeconds ?? 0 : 0;
      final blocked =
          e is ApiError && (e.isForbidden || e.isNotFound || e.isConflict);
      final updated = <String, dynamic>{
        ...item,
        'attempts': attempts,
        'blocked': !retry,
        'restricted': blocked,
        'message': blocked
            ? 'Phân công, quyền hoặc trạng thái đã thay đổi. Hãy kiểm tra hồ sơ.'
            : retry
            ? 'Kết nối bị gián đoạn. Ứng dụng sẽ thử lại khi đang mở.'
            : failure(e),
        'next': retry
            ? session
                  .clock()
                  .toUtc()
                  .add(
                    Duration(
                      seconds: wait > _backoff[attempts - 1]
                          ? wait
                          : _backoff[attempts - 1],
                    ),
                  )
                  .toIso8601String()
            : null,
      };
      await _serial(
        () => _save([
          for (final p in _items)
            if (p['key'] == key) updated else p,
        ]),
      );
      rethrow;
    }
    await _serial(() => _drop(item));
  }

  Future<void> _upload(Json photo) async {
    _check();
    final id = photo['id'] as String;
    final api = session.api;
    final account = session.user!.accountId;
    final info = UserInfo.fromJson(await api.getJson('/auth/me'));
    _check();
    if (info.accountId != account ||
        info.tenantId != session.user!.tenantId ||
        info.activeSiteId != session.user!.activeSiteId ||
        info.mustChangePassword ||
        !fieldRoles(info).contains(session.role)) {
      await session.clear(
        'Quyền truy cập đã thay đổi. Vui lòng đăng nhập lại.',
      );
      throw const ScopeCancelledException();
    }
    String endpoint;
    bool allowed;
    switch (photo['kind']) {
      case 'work':
        final order = await api.getJson('/work-orders/$id');
        allowed =
            session.role == FieldRole.technician &&
            order['id'] == id &&
            order['assigned_to_id'] == account &&
            order['status'] == 'IN_PROGRESS';
        endpoint = '/work-orders/$id/evidence';
      case 'incident':
        final dashboard = await api.getJson('/security/dashboard');
        final incidents = rows(dashboard['incidents']);
        final windows = rows(dashboard['shifts'])
            .where((shift) => shift['assigned_to_id'] == account)
            .expand((shift) => rows(shift['patrol_windows']))
            .map((window) => window['id'])
            .whereType<String>()
            .toSet();
        allowed =
            session.role == FieldRole.security &&
            incidents.any(
              (e) =>
                  e['id'] == id &&
                  e['status'] != 'CLOSED' &&
                  (e['reported_by_id'] == account ||
                      windows.contains(e['patrol_window_id'])),
            );
        endpoint = '/security/incidents/$id/evidence/photo';
      case 'violation':
        final records = rows(
          (await api.getJson(
            '/portal/operations/records',
            queryParameters: {'kind': 'VIOLATION', 'identifier': id},
          ))['items'],
        );
        allowed =
            session.role == FieldRole.security &&
            records.any(
              (e) =>
                  e['id'] == id &&
                  e['account_id'] == account &&
                  {'DRAFT', 'REJECTED'}.contains(e['status']),
            );
        endpoint = '/portal/operations/records/$id/evidence';
      default:
        throw const ApiError(message: 'Không xác định được hồ sơ nhận ảnh.');
    }
    _check();
    if (!allowed) {
      throw const ApiError(
        status: 409,
        message: 'Phân công hoặc trạng thái đã thay đổi. Kiểm tra hồ sơ trước khi gửi.',
      );
    }
    final bytes = await session.vault.read(photoKey(photo));
    _check();
    if (bytes == null) {
      throw const ApiError(
        message: 'Không còn ảnh trên thiết bị. Hãy chụp lại.',
      );
    }
    if (!session.foreground || session.busy) {
      throw const ApiError(
        code: 'ERR-NETWORK',
        message: 'Đang tạm dừng gửi ảnh.',
      );
    }
    final receipt = await api.uploadRawBinary(
      endpoint,
      bytes: bytes,
      contentType: 'image/jpeg',
      fileName: 'field.jpg',
      idempotencyKey: photo['key'],
      evidenceStage: photo['stage'],
    );
    _check();
    final valid =
        textOf(receipt['id']).isNotEmpty &&
        switch (photo['kind']) {
          'work' =>
            receipt['work_order_id'] == id &&
                receipt['evidence_stage'] == photo['stage'] &&
                receipt['sha256'] == sha256.convert(bytes).toString(),
          'incident' =>
            receipt['security_incident_id'] == id &&
                textOf(receipt['attachment_id']).isNotEmpty,
          'violation' =>
            receipt['size_bytes'] == bytes.length &&
                receipt['mime_type'] == 'image/jpeg',
          _ => false,
        };
    if (!valid) {
      throw const ApiError(
        message: 'Chưa xác minh được ảnh máy chủ đã nhận. Kiểm tra hồ sơ trước khi gửi lại.',
      );
    }
  }

  @override
  void dispose() {
    pause();
    _closed = true;
    _drafts = [];
    _patrol = [];
    _items = [];
    super.dispose();
  }
}
