import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/realtime/realtime_hub.dart';
import '../../core/security/device_platform.dart';
import 'notification_models.dart';

class NotificationsController extends ChangeNotifier {
  NotificationsController({
    required this.apiClient,
    required this.realtimeHub,
    this.platformBridge,
  }) {
    _realtimeSub = realtimeHub.events.listen((event) {
      if (event.kind == 'notification' && _activeUnitId != null) {
        unawaited(refresh());
      }
    });
  }

  static const int pageSize = 20;

  final GreenCityApiClient apiClient;
  final RealtimeHub realtimeHub;
  final DevicePlatformBridge? platformBridge;

  StreamSubscription<RealtimeUpdateEvent>? _realtimeSub;
  List<ResidentNotificationItem> _items = const <ResidentNotificationItem>[];
  int _unreadCount = 0;
  int _total = 0;
  int _page = 1;
  bool _includeRead = false;
  bool _loading = false;
  bool _loadingMore = false;
  String? _activeUnitId;
  ApiError? _lastError;
  final Set<String> _busyIds = <String>{};
  final Set<String> _seenIds = <String>{};
  bool _hasLoadedInitial = false;
  bool _disposed = false;

  List<ResidentNotificationItem> get items => _items;
  int get unreadCount => _unreadCount;
  int get total => _total;
  bool get includeRead => _includeRead;
  bool get loading => _loading;
  bool get loadingMore => _loadingMore;
  bool get hasMore => _items.length < _total;
  ApiError? get lastError => _lastError;

  bool isItemBusy(String id) => _busyIds.contains(id);

  List<ResidentNotificationItem> previewItems({int limit = 4}) {
    final unread = _items.where((item) => item.isUnread).toList(growable: false);
    final requiresAck = unread.where((item) => item.requiresAck);
    final regular = unread.where((item) => !item.requiresAck);
    return <ResidentNotificationItem>[...requiresAck, ...regular]
        .take(limit)
        .toList(growable: false);
  }

  void resetForScopeChange() {
    _items = const <ResidentNotificationItem>[];
    _unreadCount = 0;
    _total = 0;
    _page = 1;
    _activeUnitId = null;
    _lastError = null;
    _busyIds.clear();
    _seenIds.clear();
    _hasLoadedInitial = false;
    _loading = false;
    _loadingMore = false;
    _safeNotify();
  }

  void clearError() {
    _lastError = null;
    _safeNotify();
  }

  Future<void> loadForUnit(String? unitId) async {
    if (_activeUnitId != unitId) {
      _seenIds.clear();
      _hasLoadedInitial = false;
    }
    _activeUnitId = unitId;
    if (unitId == null || unitId.isEmpty) {
      resetForScopeChange();
      return;
    }
    await refresh();
  }

  Future<void> setIncludeRead(bool value) async {
    if (_includeRead == value) {
      return;
    }
    _includeRead = value;
    _safeNotify();
    await refresh();
  }

  Future<void> refresh() async {
    final unitId = _activeUnitId;
    if (unitId == null || unitId.isEmpty) {
      return;
    }
    _loading = true;
    _lastError = null;
    _page = 1;
    _safeNotify();

    try {
      final raw = await apiClient.getJson(
        '/resident/notifications',
        queryParameters: <String, String?>{
          'include_read': _includeRead ? 'true' : 'false',
          'unit_id': unitId,
          'page': '1',
          'page_size': '$pageSize',
        },
      );
      final fetched = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(ResidentNotificationItem.fromJson)
          .toList(growable: false);
      if (!_hasLoadedInitial) {
        _seenIds.addAll(fetched.map((item) => item.id));
        _hasLoadedInitial = true;
      } else {
        ResidentNotificationItem? newestUnread;
        for (final item in fetched) {
          final isNew = _seenIds.add(item.id);
          if (isNew && item.isUnread && newestUnread == null) {
            newestUnread = item;
          }
        }
        if (newestUnread != null && platformBridge != null) {
          unawaited(
            platformBridge!.showSystemNotification(
              title: newestUnread.title,
              body: newestUnread.body.isNotEmpty
                  ? newestUnread.body
                  : 'Bạn có thông báo mới từ Ban quản lý.',
              tag: 'resident-notice:${newestUnread.id}',
            ),
          );
        }
      }
      _items = fetched;
      _total = (raw['total'] as int?) ?? _items.length;
      _unreadCount = (raw['unread_count'] as int?) ?? 0;
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loading = false;
      _safeNotify();
    }
  }

  Future<void> loadMore() async {
    final unitId = _activeUnitId;
    if (unitId == null || unitId.isEmpty || _loadingMore || !hasMore) {
      return;
    }
    _loadingMore = true;
    _safeNotify();
    final nextPage = _page + 1;
    try {
      final raw = await apiClient.getJson(
        '/resident/notifications',
        queryParameters: <String, String?>{
          'include_read': _includeRead ? 'true' : 'false',
          'unit_id': unitId,
          'page': '$nextPage',
          'page_size': '$pageSize',
        },
      );
      final incoming = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(ResidentNotificationItem.fromJson)
          .toList(growable: false);
      _items = <ResidentNotificationItem>[..._items, ...incoming];
      _page = nextPage;
      _total = (raw['total'] as int?) ?? _items.length;
      _unreadCount = (raw['unread_count'] as int?) ?? _unreadCount;
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingMore = false;
      _safeNotify();
    }
  }

  Future<ResidentNotificationItem?> markRead(String notificationId) async {
    _busyIds.add(notificationId);
    _lastError = null;
    _safeNotify();
    try {
      final raw = await apiClient.postJson('/resident/notifications/$notificationId/read');
      final updated = ResidentNotificationItem.fromJson(raw);
      _applyLocalUpdate(updated, decrementedUnread: _wasUnread(notificationId));
      return updated;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _busyIds.remove(notificationId);
      _safeNotify();
    }
  }

  Future<bool> acknowledge(String notificationId) async {
    _busyIds.add(notificationId);
    _lastError = null;
    _safeNotify();
    try {
      final raw = await apiClient.postJson(
        '/portal/control/notifications/$notificationId/ack',
      );
      final ackTimeRaw = raw['acknowledged_at'];
      final ackAt = ackTimeRaw is String ? DateTime.tryParse(ackTimeRaw) : DateTime.now().toUtc();
      final wasUnread = _wasUnread(notificationId);
      _items = _items.map((item) {
        if (item.id != notificationId) {
          return item;
        }
        return item.copyWith(
          readAt: item.readAt ?? ackAt ?? DateTime.now().toUtc(),
          acknowledgedAt: ackAt ?? DateTime.now().toUtc(),
        );
      }).toList(growable: false);
      if (!_includeRead) {
        _items = _items.where((item) => item.isUnread).toList(growable: false);
      }
      if (wasUnread && _unreadCount > 0) {
        _unreadCount -= 1;
      }
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      _lastError = error;
      return false;
    } finally {
      _busyIds.remove(notificationId);
      _safeNotify();
    }
  }

  bool _wasUnread(String id) {
    for (final item in _items) {
      if (item.id == id) {
        return item.isUnread;
      }
    }
    return false;
  }

  void _applyLocalUpdate(
    ResidentNotificationItem updated, {
    required bool decrementedUnread,
  }) {
    if (!_includeRead && !updated.isUnread) {
      _items = _items.where((item) => item.id != updated.id).toList(growable: false);
    } else {
      _items = _items
          .map((item) => item.id == updated.id ? updated : item)
          .toList(growable: false);
    }
    if (decrementedUnread && _unreadCount > 0) {
      _unreadCount -= 1;
    }
  }

  void _safeNotify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    unawaited(_realtimeSub?.cancel());
    super.dispose();
  }
}
