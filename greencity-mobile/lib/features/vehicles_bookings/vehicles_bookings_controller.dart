import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../../core/network/api_error.dart';
import '../../core/network/idempotency_key_store.dart';
import 'vehicles_bookings_models.dart';

class VehiclesBookingsController extends ChangeNotifier {
  VehiclesBookingsController({
    required this.apiClient,
    required this.idempotencyKeyStore,
  });

  final GreenCityApiClient apiClient;
  final IdempotencyKeyStore idempotencyKeyStore;

  List<PortalResourceItem> _parkingLots = const <PortalResourceItem>[];
  List<VehicleRegistrationItem> _vehicles = const <VehicleRegistrationItem>[];
  List<ResidentCredentialItem> _credentials = const <ResidentCredentialItem>[];
  List<PortalResourceItem> _facilities = const <PortalResourceItem>[];
  List<FacilityBookingItem> _bookings = const <FacilityBookingItem>[];
  List<ResourceClosureItem> _closures = const <ResourceClosureItem>[];
  FacilityAvailabilityView? _availability;
  bool _loadingParking = false;
  bool _loadingBookings = false;
  bool _submitting = false;
  ApiError? _lastError;
  String? _statusMessage;
  bool _disposed = false;

  List<PortalResourceItem> get parkingLots => _parkingLots;
  List<VehicleRegistrationItem> get vehicles => _vehicles;
  List<ResidentCredentialItem> get credentials => _credentials;
  List<PortalResourceItem> get facilities => _facilities;
  List<FacilityBookingItem> get bookings => _bookings;
  List<ResourceClosureItem> get closures => _closures;
  FacilityAvailabilityView? get availability => _availability;
  bool get loadingParking => _loadingParking;
  bool get loadingBookings => _loadingBookings;
  bool get submitting => _submitting;
  ApiError? get lastError => _lastError;
  String? get statusMessage => _statusMessage;

  void clearFeedback() {
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  void resetForScopeChange() {
    _parkingLots = const <PortalResourceItem>[];
    _vehicles = const <VehicleRegistrationItem>[];
    _credentials = const <ResidentCredentialItem>[];
    _facilities = const <PortalResourceItem>[];
    _bookings = const <FacilityBookingItem>[];
    _closures = const <ResourceClosureItem>[];
    _availability = null;
    _loadingParking = false;
    _loadingBookings = false;
    _submitting = false;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
  }

  Future<void> loadParkingData(String unitId) async {
    _loadingParking = true;
    _lastError = null;
    _safeNotify();
    try {
      final results = await Future.wait<Map<String, dynamic>>(
        <Future<Map<String, dynamic>>>[
          apiClient.getJson(
            '/portal/resources',
            queryParameters: <String, String?>{
              'kind': 'PARKING',
              'unit_id': unitId,
            },
          ),
          apiClient.getJson(
            '/portal/vehicles',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
          apiClient.getJson(
            '/portal/credentials',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
        ],
      );
      _parkingLots = (results[0]['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(PortalResourceItem.fromJson)
          .toList(growable: false);
      _vehicles = (results[1]['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(VehicleRegistrationItem.fromJson)
          .toList(growable: false);
      _credentials = (results[2]['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(ResidentCredentialItem.fromJson)
          .toList(growable: false);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingParking = false;
      _safeNotify();
    }
  }

  Future<VehicleRegistrationItem?> registerVehicle({
    required String unitId,
    required String resourceId,
    required String plate,
    required String vehicleType,
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    final payload = <String, Object>{
      'unit_id': unitId,
      'resource_id': resourceId,
      'plate': plate.trim().toUpperCase().replaceAll(' ', ''),
      'vehicle_type': vehicleType.trim(),
    };
    const opName = 'portal.vehicle.create';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      final raw = await apiClient.postJson(
        '/portal/vehicles',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      final created = VehicleRegistrationItem.fromJson(raw);
      _statusMessage = 'Đã gửi đăng ký xe ${created.plate}.';
      await loadParkingData(unitId);
      return created;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> submitVehicleAction({
    required String vehicleId,
    required String unitId,
    required String action,
    required int expectedVersion,
    required String reason,
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    final payload = <String, Object>{
      'action': action,
      'expected_version': expectedVersion,
      'reason': reason.trim(),
      'data': const <String, Object>{},
    };
    final opName = 'portal.vehicle.action.$vehicleId.$action';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      await apiClient.postJson(
        '/portal/vehicles/$vehicleId/actions',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadParkingData(unitId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      if (error.isConflict) {
        await loadParkingData(unitId);
      }
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> reportLostCredential({
    required String credentialId,
    required String unitId,
    required int expectedVersion,
    required String reason,
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    final payload = <String, Object>{
      'action': 'LOST',
      'expected_version': expectedVersion,
      'reason': reason.trim(),
      'data': const <String, Object>{},
    };
    final opName = 'portal.credential.lost.$credentialId';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      await apiClient.postJson(
        '/portal/credentials/$credentialId/actions',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      _statusMessage = 'Đã ghi nhận báo mất và khóa khẩn cấp thẻ.';
      await loadParkingData(unitId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      if (error.isConflict) {
        await loadParkingData(unitId);
      }
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<void> loadBookingData(String unitId) async {
    _loadingBookings = true;
    _lastError = null;
    _safeNotify();
    try {
      final results = await Future.wait<Map<String, dynamic>>(
        <Future<Map<String, dynamic>>>[
          apiClient.getJson(
            '/portal/resources',
            queryParameters: <String, String?>{
              'kind': 'FACILITY',
              'unit_id': unitId,
            },
          ),
          apiClient.getJson(
            '/portal/bookings',
            queryParameters: <String, String?>{'unit_id': unitId},
          ),
        ],
      );
      _facilities = (results[0]['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(PortalResourceItem.fromJson)
          .toList(growable: false);
      _bookings = (results[1]['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(FacilityBookingItem.fromJson)
          .toList(growable: false);
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
    } finally {
      _loadingBookings = false;
      _safeNotify();
    }
  }

  Future<void> loadClosures({
    required String resourceId,
    required String unitId,
  }) async {
    try {
      final raw = await apiClient.getJson(
        '/portal/resources/$resourceId/closures',
        queryParameters: <String, String?>{'unit_id': unitId},
      );
      _closures = (raw['items'] as List<dynamic>? ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(ResourceClosureItem.fromJson)
          .toList(growable: false);
      _safeNotify();
    } on ScopeCancelledException {
      return;
    } on ApiError catch (error) {
      _lastError = error;
      _safeNotify();
    }
  }

  Future<FacilityAvailabilityView?> checkAvailability({
    required String resourceId,
    required String unitId,
    required DateTime startsAt,
    required DateTime endsAt,
  }) async {
    _lastError = null;
    _safeNotify();
    try {
      final raw = await apiClient.getJson(
        '/portal/resources/$resourceId/availability',
        queryParameters: <String, String?>{
          'unit_id': unitId,
          'starts_at': startsAt.toUtc().toIso8601String(),
          'ends_at': endsAt.toUtc().toIso8601String(),
        },
      );
      _availability = FacilityAvailabilityView.fromJson(raw);
      _safeNotify();
      return _availability;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      _safeNotify();
      return null;
    }
  }

  Future<FacilityBookingItem?> createBooking({
    required String unitId,
    required String resourceId,
    required DateTime startsAt,
    required DateTime endsAt,
    int quantity = 1,
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    final payload = <String, Object>{
      'unit_id': unitId,
      'resource_id': resourceId,
      'starts_at': startsAt.toUtc().toIso8601String(),
      'ends_at': endsAt.toUtc().toIso8601String(),
      'quantity': quantity,
    };
    final opName = 'portal.booking.create.$resourceId';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      final raw = await apiClient.postJson(
        '/portal/bookings',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      final booking = FacilityBookingItem.fromJson(raw);
      _statusMessage = 'Đã tạo lượt đặt tiện ích (${booking.status}).';
      await loadBookingData(unitId);
      return booking;
    } on ScopeCancelledException {
      return null;
    } on ApiError catch (error) {
      _lastError = error;
      return null;
    } finally {
      _submitting = false;
      _safeNotify();
    }
  }

  Future<bool> submitBookingAction({
    required String bookingId,
    required String unitId,
    required String action,
    required int expectedVersion,
    required String reason,
  }) async {
    _submitting = true;
    _lastError = null;
    _statusMessage = null;
    _safeNotify();
    final payload = <String, Object>{
      'action': action,
      'expected_version': expectedVersion,
      'reason': reason.trim(),
      'data': const <String, Object>{},
    };
    final opName = 'portal.booking.action.$bookingId.$action';
    final key = idempotencyKeyStore.keyFor(operation: opName, payload: payload);
    try {
      await apiClient.postJson(
        '/portal/bookings/$bookingId/actions',
        body: payload,
        idempotencyKey: key,
      );
      idempotencyKeyStore.clearOperation(opName);
      await loadBookingData(unitId);
      return true;
    } on ScopeCancelledException {
      return false;
    } on ApiError catch (error) {
      if (error.isConflict) {
        await loadBookingData(unitId);
      }
      _lastError = error;
      return false;
    } finally {
      _submitting = false;
      _safeNotify();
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
    super.dispose();
  }
}
