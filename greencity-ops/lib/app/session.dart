import 'dart:async';
import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:greencity_core/auth/auth_models.dart';
import 'package:greencity_core/network/api_client.dart';
import 'package:greencity_core/network/api_error.dart';
import 'package:greencity_core/network/idempotency_key_store.dart';
import 'package:greencity_core/realtime/realtime_hub.dart';
import 'package:uuid/uuid.dart';

part 'field_queue.dart';

typedef Json = Map<String, dynamic>;
List<Json> rows(Object? value) =>
    (value as List? ?? []).whereType<Json>().toList();
String textOf(Object? value, [String fallback = '']) =>
    value is String && value.trim().isNotEmpty ? value.trim() : fallback;
String dayOf(DateTime date) => date.toIso8601String().split('T').first;
String pad(int v) => v.toString().padLeft(2, '0');
DateTime localDay() => DateTime.now().toUtc().add(const Duration(hours: 7));
DateTime? localTime(Object? iso) =>
    DateTime.tryParse(textOf(iso))?.toUtc().add(const Duration(hours: 7));
String clockText(Object? iso, {bool date = false}) {
  final time = localTime(iso);
  if (time == null) return 'Chưa có giờ';
  return '${date ? '${pad(time.day)}/${pad(time.month)} · ' : ''}${pad(time.hour)}:${pad(time.minute)}';
}

String failure(Object error) {
  if (error is PlatformException) {
    return error.code == 'CAMERA'
        ? 'Không mở được máy ảnh. Hãy kiểm tra ứng dụng máy ảnh và quyền sử dụng.'
        : 'Không thể truy cập vùng lưu trữ riêng. Hãy kiểm tra thiết bị rồi thử lại.';
  }
  if (error is ApiError) {
    if (error.code == 'ERR-ASSET-WARRANTY-DECISION') {
      return 'Tài sản còn bảo hành. Hãy báo Tổ trưởng xác nhận bên chịu trách nhiệm trước khi ghi chi phí.';
    }
    if (error.code == 'ERR-ASSET-WARRANTY-BEARER') {
      return 'Khoản chi thuộc bảo hành nhà cung cấp, không chuyển sang cư dân.';
    }
    if (error.isNotFound || error.isForbidden) {
      return 'Dữ liệu đã thay đổi hoặc bạn không còn quyền xem. Hãy tải lại danh sách.';
    }
    if (error.isRateLimited && error.retryAfterSeconds != null) {
      return 'Vui lòng thử lại sau ${error.retryAfterSeconds} giây.';
    }
    return error.message;
  }
  if (error is ScopeCancelledException) return 'Phiên làm việc đã thay đổi.';
  return 'Chưa thể hoàn tất thao tác. Hãy kiểm tra kết nối rồi thử lại.';
}

enum Environment { dev, staging, prod }

String apiUrl(Environment env) {
  const override = String.fromEnvironment('API_BASE_URL');
  final base = override.isNotEmpty
      ? override
      : switch (env) {
          Environment.dev => 'http://127.0.0.1:8000/api/v1',
          Environment.staging => 'https://staging.greencity.vn/api/v1',
          Environment.prod => 'https://portal.greencity.vn/api/v1',
        };
  final uri = Uri.parse(base);
  if (uri.host.isEmpty ||
      uri.userInfo.isNotEmpty ||
      uri.hasQuery ||
      uri.hasFragment ||
      !(uri.scheme == 'https' ||
          env == Environment.dev &&
              uri.scheme == 'http' &&
              {'localhost', '127.0.0.1', '10.0.2.2'}.contains(uri.host))) {
    throw StateError('Địa chỉ máy chủ không hợp lệ.');
  }
  return base.replaceFirst(RegExp(r'/$'), '');
}

class OpsVault {
  const OpsVault();
  static const channel = MethodChannel('vn.greencity.ops/private');
  Future<Uint8List?> capture() => channel.invokeMethod<Uint8List>('capture');
  Future<Uint8List?> read(String scope) =>
      channel.invokeMethod<Uint8List>('read', {'scope': scope});
  Future<void> write(String scope, Uint8List data) =>
      channel.invokeMethod<void>('write', {'scope': scope, 'bytes': data});
  Future<void> delete(String scope) =>
      channel.invokeMethod<void>('delete', {'scope': scope});
  Future<bool> requestNotificationPermission() async {
    try {
      final granted = await channel.invokeMethod<bool>(
        'requestNotificationPermission',
      );
      return granted ?? false;
    } on MissingPluginException {
      return false;
    } on PlatformException {
      return false;
    }
  }

  Future<void> showNotification({
    required String title,
    required String body,
    String? tag,
  }) async {
    try {
      await channel.invokeMethod<void>('showSystemNotification', {
        'title': title,
        'body': body,
        'tag': tag,
      });
    } on MissingPluginException {
      return;
    } on PlatformException {
      return;
    }
  }
}

enum FieldRole {
  technician('Kỹ thuật viên'),
  security('Bảo vệ');

  const FieldRole(this.label);
  final String label;
}

List<FieldRole> fieldRoles(UserInfo user) {
  if (user.roles.contains('merchant') ||
      user.accountId.isEmpty ||
      user.tenantId.isEmpty ||
      !user.allowedSites.any(
        (s) => s.id.isNotEmpty && s.id == user.activeSiteId,
      )) {
    return [];
  }
  return FieldRole.values.where((r) => user.roles.contains(r.name)).toList();
}

class OpsSession extends ChangeNotifier {
  OpsSession(
    this.environment, {
    this.vault = const OpsVault(),
    HttpClientFactory? factory,
    this.live = true,
    this.automaticUploads = true,
    this.clock = DateTime.now,
  }) {
    api = GreenCityApiClient(
      baseUrl: apiUrl(environment),
      clientFactory: factory,
      onUnauthorized: (_) async =>
          clear('Phiên đã hết hạn. Vui lòng đăng nhập lại.'),
    );
  }
  final Environment environment;
  final OpsVault vault;
  final bool live;
  final bool automaticUploads;
  final DateTime Function() clock;
  FieldQueue? _queue;
  bool foreground = true;
  late final GreenCityApiClient api;
  final keys = IdempotencyKeyStore();
  final _events = <String, ({String time, String key})>{};
  final _sendingEvents = <String, Future<Json>>{};
  UserInfo? user;
  FieldRole? role;
  RealtimeHub? hub;
  StreamSubscription<RealtimeUpdateEvent>? _hubSub;
  bool _notificationPermissionRequested = false;
  bool _notificationsSeeded = false;
  final Set<String> _alertedNotifications = <String>{};
  bool busy = false;
  bool initializing = true;
  String? message;
  String get tokenKey => 'session:${environment.name}:${api.baseUrl}';
  String get scope =>
      '$tokenKey:${user!.tenantId}:${user!.accountId}:${user!.activeSiteId}:${role!.name}';
  bool get active => user != null && !user!.mustChangePassword && role != null;
  int get revision => api.scopeRevision;
  bool _disposed = false;
  void refresh() {
    if (!_disposed) notifyListeners();
  }

  Future<void> _run(Future<void> Function() call) async {
    if (busy) return;
    busy = true;
    message = null;
    refresh();
    try {
      await call();
    } on ScopeCancelledException {
      return;
    } catch (e) {
      if (user == null) api.setAccessToken(null);
      message ??= failure(e);
    } finally {
      busy = false;
      initializing = false;
      refresh();
    }
  }

  Future<void> restore() => _run(() async {
    final bytes = await vault.read(tokenKey);
    if (bytes == null) return;
    final token = utf8.decode(bytes);
    api.setAccessToken(token);
    await _apply(UserInfo.fromJson(await api.getJson('/auth/me')), token);
  });

  Future<void> login(String name, String password) => _run(() async {
    final result = LoginResponse.fromJson(
      await api.postJson(
        '/auth/login',
        authenticated: false,
        body: {'username': name.trim(), 'password': password},
      ),
    );
    await _apply(result.user, result.accessToken);
  });

  Future<void> _apply(
    UserInfo info,
    String token, {
    String? expectedSite,
  }) async {
    final supported = fieldRoles(info);
    if (token.isEmpty ||
        supported.isEmpty ||
        (expectedSite != null &&
            (expectedSite != info.activeSiteId ||
                user?.accountId != info.accountId ||
                user?.tenantId != info.tenantId))) {
      api.setAccessToken(token);
      if (token.isNotEmpty) await _revoke();
      await clear(
        info.roles.contains('merchant')
            ? 'Vui lòng sử dụng cổng đơn vị kinh doanh.'
            : info.roles.contains('resident') && supported.isEmpty
            ? 'Vui lòng sử dụng ứng dụng GreenCity dành cho cư dân.'
            : 'Tài khoản chưa có quyền Kỹ thuật viên hoặc Bảo vệ tại khu đô thị này.',
      );
      return;
    }
    _rotate();
    final current = revision;
    api.setAccessToken(token);
    try {
      await vault.write(tokenKey, utf8.encode(token));
    } catch (_) {
      await _revoke();
      await clear('Không thể lưu phiên an toàn. Hãy kiểm tra thiết bị.');
      return;
    }
    if (_disposed || current != revision) return;
    user = info;
    role = supported.contains(role) ? role : supported.first;
    _start();
    refresh();
  }

  void _attachHub() {
    if (!live || !foreground) return;
    hub ??= RealtimeHub(apiClient: api);
    _hubSub ??= hub!.events.listen((event) {
      if (event.kind == 'notification') {
        unawaited(handleRealtimeNotification(event));
      }
    });
    hub!.start();
  }

  @visibleForTesting
  Future<void> syncNotifications({bool seedOnly = false}) async {
    if (!active || _disposed) return;
    final current = revision;
    try {
      final raw = await api.getJson('/notifications');
      if (_disposed || current != revision || !active) return;
      final items = rows(raw['items']);
      if (seedOnly || !_notificationsSeeded) {
        for (final item in items) {
          final id = textOf(item['id']);
          if (id.isNotEmpty) _alertedNotifications.add(id);
        }
        _notificationsSeeded = true;
        return;
      }
      for (final item in items) {
        final id = textOf(item['id']);
        if (item['read_at'] == null &&
            id.isNotEmpty &&
            _alertedNotifications.add(id)) {
          final info = item['template_snapshot'] as Json? ?? {};
          final title = textOf(info['title'], 'Thông báo vận hành mới');
          final body = textOf(
            info['body'],
            textOf(
              info['detail'],
              textOf(info['message'], 'Mở GreenCity Ops để xem chi tiết.'),
            ),
          );
          await vault.showNotification(
            title: title,
            body: body,
            tag: 'ops-notice:$id',
          );
          return;
        }
      }
    } catch (_) {}
  }

  @visibleForTesting
  Future<void> handleRealtimeNotification(RealtimeUpdateEvent event) async {
    if (!active || _disposed || event.kind != 'notification') return;
    final current = revision;
    try {
      final raw = await api.getJson('/notifications');
      if (_disposed || current != revision || !active) return;
      _notificationsSeeded = true;
      var hasUnread = false;
      for (final item in rows(raw['items'])) {
        final id = textOf(item['id']);
        if (item['read_at'] == null && id.isNotEmpty) {
          hasUnread = true;
          if (_alertedNotifications.add(id)) {
            final info = item['template_snapshot'] as Json? ?? {};
            final title = textOf(
              info['title'],
              event.action == 'REPAIR_APPOINTMENT_REMINDER_STAFF'
                  ? 'Nhắc lịch hẹn sửa chữa sắp tới'
                  : 'Thông báo vận hành mới',
            );
            final body = textOf(
              info['body'],
              textOf(
                info['detail'],
                textOf(info['message'], 'Mở GreenCity Ops để xem chi tiết.'),
              ),
            );
            await vault.showNotification(
              title: title,
              body: body,
              tag: 'ops-notice:$id',
            );
            return;
          }
        }
      }
      if (hasUnread) return;
    } catch (_) {}
    if (_disposed || current != revision || !active) return;
    await vault.showNotification(
      title: event.action == 'REPAIR_APPOINTMENT_REMINDER_STAFF'
          ? 'Nhắc lịch hẹn sửa chữa sắp tới'
          : 'Thông báo vận hành mới',
      body: 'Mở GreenCity Ops để xem chi tiết.',
      tag: 'ops-notice:${event.action.isEmpty ? 'general' : event.action}',
    );
  }

  void _start() {
    if (!active) return;
    _attachHub();
    if (live) {
      if (!_notificationPermissionRequested) {
        _notificationPermissionRequested = true;
        unawaited(vault.requestNotificationPermission());
      }
      unawaited(syncNotifications(seedOnly: true));
    }
    unawaited(FieldQueue(this).start());
  }

  void pause() {
    foreground = false;
    hub?.stop();
    _queue?.pause();
  }

  Future<void> resume() async {
    foreground = true;
    if (!active || busy || _disposed) return;
    final current = revision;
    try {
      final info = UserInfo.fromJson(await api.getJson('/auth/me'));
      check(current);
      if (info.accountId != user!.accountId ||
          info.tenantId != user!.tenantId ||
          info.activeSiteId != user!.activeSiteId ||
          !fieldRoles(info).contains(role) ||
          info.mustChangePassword) {
        await clear('Quyền truy cập đã thay đổi. Vui lòng đăng nhập lại.');
        return;
      }
      if (!setEquals(info.roles.toSet(), user!.roles.toSet())) {
        _rotate();
        user = info;
        _start();
        refresh();
        return;
      }
      user = info;
      refresh();
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      if (current == revision && (error.isNotFound || error.isForbidden)) {
        await clear('Bạn không còn quyền truy cập khu đô thị này.');
      }
    } finally {
      if (!_disposed && foreground && current == revision && active) {
        _attachHub();
        if (live) {
          unawaited(syncNotifications());
        }
        _queue?.schedule();
      }
    }
  }

  void _rotate() {
    _queue?.dispose();
    _queue = null;
    unawaited(_hubSub?.cancel());
    _hubSub = null;
    hub?.dispose();
    hub = null;
    _notificationsSeeded = false;
    _alertedNotifications.clear();
    api.rotateScope();
    keys.clearAll();
    _events.clear();
  }

  void changeRole(FieldRole next) {
    if (busy || !active || !fieldRoles(user!).contains(next) || next == role) {
      return;
    }
    _rotate();
    role = next;
    _start();
    refresh();
  }

  Future<void> switchSite(String site) => _run(() async {
    if (!active ||
        user!.activeSiteId == site ||
        !user!.allowedSites.any((s) => s.id == site)) {
      return;
    }
    final result = LoginResponse.fromJson(
      await api.postJson('/auth/switch-site', body: {'site_id': site}),
    );
    await _apply(result.user, result.accessToken, expectedSite: site);
  });
  Future<void> changePassword(String current, String next) => _run(() async {
    await api.postNoContent(
      '/auth/change-password',
      body: {'current_password': current, 'new_password': next},
    );
    await clear('Đã đổi mật khẩu. Vui lòng đăng nhập lại.');
  });
  Future<void> _revoke() async {
    try {
      await api
          .postNoContent('/auth/logout')
          .timeout(const Duration(seconds: 5));
    } catch (_) {}
  }

  Future<void> logout() => _run(() async {
    hub?.stop();
    await _revoke();
    await clear(null);
  });
  Future<void> clear(String? notice) async {
    if (_disposed) return;
    _rotate();
    api.setAccessToken(null);
    user = null;
    role = null;
    message = notice;
    refresh();
    try {
      await vault.delete(tokenKey);
    } catch (_) {
      message = 'Không thể xóa phiên trên thiết bị. Hãy xóa dữ liệu ứng dụng.';
    }
  }

  Future<Json> command(
    String path,
    Json body, {
    bool keyed = false,
    bool patch = false,
    String? key,
    String? operation,
  }) async {
    final current = revision;
    final op =
        operation ??
        sha256.convert(utf8.encode(path)).toString().substring(0, 28);
    final unique =
        key ?? (keyed ? keys.keyFor(operation: op, payload: body) : null);
    final response = patch
        ? await api.patchJson(path, body: body, idempotencyKey: unique)
        : await api.postJson(path, body: body, idempotencyKey: unique);
    if (keyed && current == revision) keys.clearOperation(op);
    return response;
  }

  Future<Json> recordEvent(String path, Json body, String timeField) async {
    final current = revision;
    check(current);
    final digest = sha256
        .convert(utf8.encode(jsonEncode([path, body, timeField])))
        .toString();
    if (path.startsWith('/security/patrol-windows/') &&
        {'CHECK_IN', 'NOTE'}.contains(body['event_type'])) {
      final transaction = '$current:$digest';
      final queue = FieldQueue(this);
      return _sendingEvents.putIfAbsent(
        transaction,
        () => _sendPatrolLog(current, digest, path, body, timeField)
            .whenComplete(() {
              _sendingEvents.remove(transaction);
              queue._changed();
            }),
      );
    }
    final event = _events.putIfAbsent(
      digest,
      () => (time: DateTime.now().toUtc().toIso8601String(), key: newKey()),
    );
    final result = await command(path, {
      ...body,
      timeField: event.time,
    }, key: event.key);
    check(current);
    _events.remove(digest);
    return result;
  }

  Future<Json> _sendPatrolLog(
    int current,
    String digest,
    String path,
    Json body,
    String timeField,
  ) async {
    final queue = FieldQueue(this);
    final event = await queue._preparePatrol(digest, path, body);
    check(current);
    final result = await command(path, {
      ...body,
      timeField: event['time'] as String,
    }, key: event['key'] as String);
    check(current);
    await queue._dropPatrol(event);
    check(current);
    return result;
  }

  Future<Json> schedule(DateTime day) => api.getJson(
    '/portal/operations/my-schedule',
    queryParameters: {'day': dayOf(day)},
  );
  Future<List<Json>> assignments(String kind) async {
    final work = await api.getJson('/portal/operations/my-work');
    return rows(work['items'])
        .where(
          (v) =>
              v['kind'] == 'WORK_ASSIGNMENT' &&
              v['status'] == 'APPROVED' &&
              v['data']?['target_type'] == kind,
        )
        .toList();
  }

  Future<Json> acknowledge(Json offer, {String? evidence}) {
    final tech = role == FieldRole.technician;
    return command('/portal/operations/my-work/${offer['id']}/acknowledge', {
      'expected_version': offer['version'],
      'action': tech ? 'ACCEPT_TECHNICAL_WORK' : 'ACCEPT_WORK',
      'reason': tech
          ? 'Xác nhận nhận phiếu kỹ thuật.'
          : 'Xác nhận nhận ca trực.',
      if (!tech)
        'data': {
          'evidence_reference': evidence,
          'result': 'Đã xác nhận nhận ca trực.',
        },
    }, keyed: true);
  }

  void check(int captured) {
    if (_disposed || captured != revision || !active) {
      throw const ScopeCancelledException();
    }
  }

  String newKey() => const Uuid().v4();
  @override
  void dispose() {
    _disposed = true;
    _queue?.dispose();
    unawaited(_hubSub?.cancel());
    _hubSub = null;
    hub?.dispose();
    api.dispose();
    super.dispose();
  }
}
