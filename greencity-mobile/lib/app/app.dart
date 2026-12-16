import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/auth/session_controller.dart';
import '../core/widgets/brand_widgets.dart';
import '../core/network/api_client.dart';
import '../core/network/idempotency_key_store.dart';
import '../core/realtime/realtime_hub.dart';
import '../core/security/device_platform.dart';
import '../core/security/private_memory_image.dart';
import '../core/storage/local_stores.dart';
import '../features/account_preferences/account_profile_controller.dart';
import '../features/account_preferences/notification_preferences_controller.dart';
import '../features/assistant/assistant_controller.dart';
import '../features/assistant/translation_controller.dart';
import '../features/auth_onboarding/login_screen.dart';
import '../features/auth_onboarding/onboarding_controller.dart';
import '../features/auth_onboarding/onboarding_models.dart';
import '../features/auth_onboarding/pre_login_flows_screen.dart';
import '../features/commercial/commercial_controller.dart';
import '../features/dossiers_property/dossiers_documents_controller.dart';
import '../features/finance/finance_controller.dart';
import '../features/home_content/home_content_controller.dart';
import '../features/notifications/notifications_controller.dart';
import '../features/service_requests/service_request_detail_screen.dart';
import '../features/service_requests/service_requests_controller.dart';
import '../features/support_call/support_call_controller.dart';
import '../features/support_call/voice_media_engine.dart';
import '../features/support_call/webrtc_voice_media_engine.dart';
import '../features/support_chat/support_chat_controller.dart';
import '../features/support_chat/support_chat_screen.dart';
import '../features/vehicles_bookings/vehicles_bookings_controller.dart';
import 'app_config.dart';
import 'shell/resident_shell_scaffold.dart';
import 'theme/app_theme.dart';

class GreenCityResidentApp extends StatefulWidget {
  const GreenCityResidentApp({
    super.key,
    required this.config,
    this.apiClient,
    this.secureStore,
    this.preferencesStore,
    this.platformBridge,
    this.cacheCleaner,
    this.imageVault,
    this.callAudioBridge,
    this.voiceMediaEngine,
  });

  final AppConfig config;
  final GreenCityApiClient? apiClient;
  final KeyValueStore? secureStore;
  final KeyValueStore? preferencesStore;
  final DevicePlatformBridge? platformBridge;
  final PrivateCacheCleaner? cacheCleaner;
  final PrivateImageMemoryVault? imageVault;
  final CallAudioBridge? callAudioBridge;
  final VoiceMediaEngine? voiceMediaEngine;

  @override
  State<GreenCityResidentApp> createState() => _GreenCityResidentAppState();
}

class _GreenCityResidentAppState extends State<GreenCityResidentApp>
    with WidgetsBindingObserver {
  final GlobalKey<NavigatorState> _navigatorKey = GlobalKey<NavigatorState>();
  late final KeyValueStore _secureStore;
  late final KeyValueStore _preferencesStore;
  late final DevicePlatformBridge _platformBridge;
  late final PrivateCacheCleaner _cacheCleaner;
  late final PrivateImageMemoryVault _imageVault;
  late final IdempotencyKeyStore _idempotencyStore;
  late final DisplayPreferencesController _displayPreferences;
  late final AssistantLocalHistoryStore _assistantHistory;
  late final ScopedPaymentRecoveryStore _paymentRecovery;
  late final GreenCityApiClient _apiClient;
  late final SessionController _sessionController;
  late final RealtimeHub _realtimeHub;
  late final HomeContentController _homeContentController;
  late final NotificationsController _notificationsController;
  late final SupportChatController _supportChatController;
  late final ServiceRequestsController _serviceRequestsController;
  late final OnboardingController _onboardingController;
  late final AccountProfileController _accountProfileController;
  late final DossiersDocumentsController _dossiersDocumentsController;
  late final VehiclesBookingsController _vehiclesBookingsController;
  late final CommercialController _commercialController;
  late final NotificationPreferencesController _notificationPrefsController;
  late final FinanceController _financeController;
  late final AssistantController _assistantController;
  late final TranslationController _translationController;
  late final SupportCallController _supportCallController;
  StreamSubscription<String>? _deepLinkSub;
  String? _lastLoadedScopeSignature;
  bool _notificationPermissionRequested = false;
  SessionStatus _lastSessionStatus = SessionStatus.initializing;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _secureStore = widget.secureStore ?? AndroidKeystoreStorage();
    _preferencesStore = widget.preferencesStore ?? _secureStore;
    _platformBridge = widget.platformBridge ?? AndroidDevicePlatformBridge();
    _cacheCleaner = widget.cacheCleaner ?? PrivateCacheCleaner();
    _imageVault = widget.imageVault ?? PrivateImageMemoryVault();
    _idempotencyStore = IdempotencyKeyStore();
    _displayPreferences = DisplayPreferencesController(store: _preferencesStore);
    _assistantHistory = AssistantLocalHistoryStore(store: _preferencesStore);
    _paymentRecovery = ScopedPaymentRecoveryStore(store: _preferencesStore);

    _apiClient = widget.apiClient ??
        GreenCityApiClient(
          baseUrl: widget.config.apiBaseUrl,
          onUnauthorized: (error) => _sessionController.handleUnauthorized(error),
        );
    _realtimeHub = RealtimeHub(
      apiClient: _apiClient,
      onResyncRequired: _resyncActiveScope,
    );
    _homeContentController = HomeContentController(
      apiClient: _apiClient,
      idempotencyKeyStore: _idempotencyStore,
    );
    _notificationsController = NotificationsController(
      apiClient: _apiClient,
      realtimeHub: _realtimeHub,
      platformBridge: _platformBridge,
    );
    _supportChatController = SupportChatController(
      apiClient: _apiClient,
      realtimeHub: _realtimeHub,
      platformBridge: _platformBridge,
    );
    _serviceRequestsController = ServiceRequestsController(
      apiClient: _apiClient,
      idempotencyKeyStore: _idempotencyStore,
    );
    _onboardingController = OnboardingController(
      apiClient: _apiClient,
      portalPublicUrl: widget.config.portalPublicUrl,
    );
    _accountProfileController = AccountProfileController(
      apiClient: _apiClient,
      onSessionsRevoked: (notice) =>
          _sessionController.handleExternalSessionRevoked(notice),
    );
    _dossiersDocumentsController = DossiersDocumentsController(
      apiClient: _apiClient,
      idempotencyKeyStore: _idempotencyStore,
      platformBridge: _platformBridge,
    );
    _vehiclesBookingsController = VehiclesBookingsController(
      apiClient: _apiClient,
      idempotencyKeyStore: _idempotencyStore,
    );
    _commercialController = CommercialController(
      apiClient: _apiClient,
      idempotencyKeyStore: _idempotencyStore,
    );
    _notificationPrefsController = NotificationPreferencesController(
      apiClient: _apiClient,
    );
    _financeController = FinanceController(
      apiClient: _apiClient,
      idempotencyKeyStore: _idempotencyStore,
      platformBridge: _platformBridge,
      paymentRecoveryStore: _paymentRecovery,
    );
    _assistantController = AssistantController(
      apiClient: _apiClient,
      idempotencyKeyStore: _idempotencyStore,
      historyStore: _assistantHistory,
    );
    _translationController = TranslationController(
      apiClient: _apiClient,
    );
    _supportCallController = SupportCallController(
      apiClient: _apiClient,
      realtimeHub: _realtimeHub,
      audioBridge: widget.callAudioBridge ?? AndroidCallAudioBridge(),
      mediaEngine: widget.voiceMediaEngine ?? WebRtcVoiceMediaEngine(),
    );
    _sessionController = SessionController(
      apiClient: _apiClient,
      secureStore: _secureStore,
      platformBridge: _platformBridge,
      cacheCleaner: _cacheCleaner,
      assistantHistoryStore: _assistantHistory,
      paymentRecoveryStore: _paymentRecovery,
      idempotencyKeyStore: _idempotencyStore,
      onScopeInvalidated: _handleScopeInvalidated,
      initialRealtimeHub: _realtimeHub,
    );
    _sessionController.addListener(_syncScopeControllers);
    _supportChatController.addListener(_syncBackgroundIncomingCall);

    unawaited(_bootstrap());
  }

  Future<void> _bootstrap() async {
    await _displayPreferences.load();
    if (!mounted) {
      return;
    }
    await _sessionController.initialize();
    if (!mounted) {
      return;
    }
    _deepLinkSub = _platformBridge.deepLinkStream.listen(_handleIncomingAppLink);
    final initialLink = await _platformBridge.getInitialDeepLink();
    if (mounted && initialLink != null && initialLink.isNotEmpty) {
      _handleIncomingAppLink(initialLink);
    }
  }

  void _handleIncomingAppLink(String rawLink) {
    final nav = _navigatorKey.currentState;
    if (nav == null) {
      return;
    }
    if (rawLink == 'greencity://open-incoming-call') {
      if (_sessionController.status == SessionStatus.authenticated &&
          !_supportChatController.screenVisible) {
        final incomingChatId = _supportChatController.incomingCallChat?.id ??
            _supportCallController.boundChatId;
        if (incomingChatId != null && incomingChatId.isNotEmpty) {
          unawaited(_supportChatController.openConversation(incomingChatId));
        }
        nav.push(
          MaterialPageRoute<void>(
            builder: (_) => SupportChatScreen(
              onOpenLinkedServiceRequest: (requestId) {
                nav.push(
                  MaterialPageRoute<void>(
                    builder: (_) =>
                        ServiceRequestDetailScreen(requestId: requestId),
                  ),
                );
              },
            ),
          ),
        );
      }
      return;
    }
    final parsed = ParsedAppLink.parse(rawLink);
    if (parsed == null) {
      return;
    }
    if (parsed.target == AppLinkTarget.registerResident) {
      nav.push(
        MaterialPageRoute<void>(
          builder: (_) => PreLoginFlowsScreen(
            initialTab: 0,
            initialApartmentLinkCode: parsed.code,
          ),
        ),
      );
    } else if (parsed.target == AppLinkTarget.residentActivation) {
      nav.push(
        MaterialPageRoute<void>(
          builder: (_) => PreLoginFlowsScreen(
            initialTab: 2,
            initialRegistrationId: parsed.registrationId,
            initialActivationToken: parsed.token,
          ),
        ),
      );
    }
  }

  void _handleScopeInvalidated() {
    _lastLoadedScopeSignature = null;
    _imageVault.clear();
    _homeContentController.resetForScopeChange();
    _notificationsController.resetForScopeChange();
    _supportChatController.resetForScopeChange();
    _serviceRequestsController.resetForScopeChange();
    _onboardingController.resetForScopeChange();
    _accountProfileController.resetForScopeChange();
    _dossiersDocumentsController.resetForScopeChange();
    _vehiclesBookingsController.resetForScopeChange();
    _commercialController.resetForScopeChange();
    _notificationPrefsController.resetForScopeChange();
    _financeController.resetForScopeChange();
    _assistantController.resetForScopeChange();
    _translationController.resetForScopeChange();
    _supportCallController.resetForScopeChange();
  }

  void _syncScopeControllers() {
    final previousStatus = _lastSessionStatus;
    final currentStatus = _sessionController.status;
    _lastSessionStatus = currentStatus;
    if (currentStatus != SessionStatus.authenticated) {
      if (previousStatus == SessionStatus.authenticated) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted &&
              _sessionController.status != SessionStatus.authenticated) {
            _navigatorKey.currentState?.popUntil((route) => route.isFirst);
          }
        });
      }
      if (_lastLoadedScopeSignature != null) {
        _handleScopeInvalidated();
      }
      return;
    }
    final unit = _sessionController.activeUnit;
    if (unit == null) {
      if (_lastLoadedScopeSignature != null) {
        _handleScopeInvalidated();
      }
      return;
    }
    final canReadDocuments = unit.permissions.contains('documents');
    final canUseRequests = unit.permissions.contains('requests');
    final signature =
        '${_sessionController.user?.accountId ?? ''}|${_sessionController.user?.activeSiteId ?? ''}|${unit.unitId}|$canReadDocuments|$canUseRequests|${_sessionController.scopeRevision}';
    if (signature == _lastLoadedScopeSignature) {
      return;
    }
    _lastLoadedScopeSignature = signature;
    if (!_notificationPermissionRequested) {
      _notificationPermissionRequested = true;
      unawaited(_platformBridge.requestNotificationPermission());
    }
    unawaited(_accountProfileController.loadProfile());
    unawaited(_notificationPrefsController.loadPreferences());
    unawaited(_translationController.loadOptions());
    unawaited(
      _homeContentController.loadOverview(
        unitId: unit.unitId,
        canReadDocuments: canReadDocuments,
      ),
    );
    unawaited(_notificationsController.loadForUnit(unit.unitId));
    if (canUseRequests) {
      unawaited(_supportChatController.loadInbox(unit.unitId));
      unawaited(_serviceRequestsController.loadList(unitId: unit.unitId));
    } else {
      _supportChatController.resetForScopeChange();
      _serviceRequestsController.resetForScopeChange();
    }
  }

  Future<void> _resyncActiveScope() async {
    await _sessionController.refreshPortalProfile();
    if (_sessionController.status != SessionStatus.authenticated) {
      return;
    }
    final unit = _sessionController.activeUnit;
    if (unit == null) {
      return;
    }
    final canUseRequests = unit.permissions.contains('requests');
    await Future.wait<void>(<Future<void>>[
      _accountProfileController.loadProfile(),
      _notificationPrefsController.loadPreferences(),
      _translationController.loadOptions(),
      _homeContentController.loadOverview(
        unitId: unit.unitId,
        canReadDocuments: unit.permissions.contains('documents'),
      ),
      _notificationsController.refresh(),
      if (canUseRequests) _supportChatController.resyncAfterRealtimeOrResume(),
      if (canUseRequests) _supportCallController.refreshCallState(),
      if (canUseRequests) _serviceRequestsController.loadList(unitId: unit.unitId),
    ]);
  }

  void _syncBackgroundIncomingCall() {
    if (_sessionController.status != SessionStatus.authenticated) {
      return;
    }
    if (_supportChatController.screenVisible) {
      return;
    }
    final unit = _sessionController.activeUnit;
    final canUseRequests = unit?.permissions.contains('requests') ?? false;
    final incomingChat = canUseRequests && _supportChatController.inbox.voiceEnabled
        ? _supportChatController.incomingCallChat
        : null;
    if (incomingChat != null) {
      if (_supportCallController.boundChatId != incomingChat.id ||
          !_supportCallController.voiceEnabled) {
        unawaited(
          _supportCallController.bindChat(
            chatId: incomingChat.id,
            voiceEnabled: true,
          ),
        );
      }
      return;
    }
    if (!_supportCallController.hasActiveOrRingingCall &&
        _supportCallController.boundChatId != null) {
      unawaited(
        _supportCallController.bindChat(chatId: null, voiceEnabled: false),
      );
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final inForeground = state == AppLifecycleState.resumed;
    _supportChatController.setAppInForeground(inForeground);
    if (inForeground) {
      _displayPreferences.refreshScheduledTheme();
      _realtimeHub.onAppResumed();
      if (_sessionController.status == SessionStatus.authenticated) {
        unawaited(_resyncActiveScope());
      }
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _sessionController.removeListener(_syncScopeControllers);
    _supportChatController.removeListener(_syncBackgroundIncomingCall);
    unawaited(_deepLinkSub?.cancel());
    _supportCallController.dispose();
    _translationController.dispose();
    _assistantController.dispose();
    _financeController.dispose();
    _notificationPrefsController.dispose();
    _commercialController.dispose();
    _vehiclesBookingsController.dispose();
    _dossiersDocumentsController.dispose();
    _accountProfileController.dispose();
    _onboardingController.dispose();
    _serviceRequestsController.dispose();
    _supportChatController.dispose();
    _notificationsController.dispose();
    _homeContentController.dispose();
    _realtimeHub.dispose();
    _sessionController.dispose();
    _displayPreferences.dispose();
    _imageVault.clear();
    if (widget.apiClient == null) {
      _apiClient.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: <InheritedProvider<dynamic>>[
        Provider<AppConfig>.value(value: widget.config),
        Provider<GreenCityApiClient>.value(value: _apiClient),
        Provider<DevicePlatformBridge>.value(value: _platformBridge),
        Provider<PrivateImageMemoryVault>.value(value: _imageVault),
        Provider<IdempotencyKeyStore>.value(value: _idempotencyStore),
        Provider<AssistantLocalHistoryStore>.value(value: _assistantHistory),
        Provider<ScopedPaymentRecoveryStore>.value(value: _paymentRecovery),
        ChangeNotifierProvider<DisplayPreferencesController>.value(
          value: _displayPreferences,
        ),
        ChangeNotifierProvider<SessionController>.value(
          value: _sessionController,
        ),
        ChangeNotifierProvider<RealtimeHub>.value(value: _realtimeHub),
        ChangeNotifierProvider<HomeContentController>.value(
          value: _homeContentController,
        ),
        ChangeNotifierProvider<NotificationsController>.value(
          value: _notificationsController,
        ),
        ChangeNotifierProvider<SupportChatController>.value(
          value: _supportChatController,
        ),
        ChangeNotifierProvider<ServiceRequestsController>.value(
          value: _serviceRequestsController,
        ),
        ChangeNotifierProvider<OnboardingController>.value(
          value: _onboardingController,
        ),
        ChangeNotifierProvider<AccountProfileController>.value(
          value: _accountProfileController,
        ),
        ChangeNotifierProvider<DossiersDocumentsController>.value(
          value: _dossiersDocumentsController,
        ),
        ChangeNotifierProvider<VehiclesBookingsController>.value(
          value: _vehiclesBookingsController,
        ),
        ChangeNotifierProvider<CommercialController>.value(
          value: _commercialController,
        ),
        ChangeNotifierProvider<NotificationPreferencesController>.value(
          value: _notificationPrefsController,
        ),
        ChangeNotifierProvider<FinanceController>.value(
          value: _financeController,
        ),
        ChangeNotifierProvider<AssistantController>.value(
          value: _assistantController,
        ),
        ChangeNotifierProvider<TranslationController>.value(
          value: _translationController,
        ),
        ChangeNotifierProvider<SupportCallController>.value(
          value: _supportCallController,
        ),
      ],
      child: Consumer2<DisplayPreferencesController, SessionController>(
        builder: (context, prefs, session, _) {
          return MaterialApp(
            navigatorKey: _navigatorKey,
            title: widget.config.appLabel,
            debugShowCheckedModeBanner: false,
            theme: AppTheme.light(),
            darkTheme: AppTheme.dark(),
            themeMode: prefs.resolveThemeMode(),
            builder: (context, child) {
              return AnnotatedRegion<SystemUiOverlayStyle>(
                value: AppTheme.overlayStyleFor(Theme.of(context).brightness),
                child: child ?? const SizedBox.shrink(),
              );
            },
            home: _screenForSession(session.status),
          );
        },
      ),
    );
  }

  Widget _screenForSession(SessionStatus status) {
    switch (status) {
      case SessionStatus.initializing:
        return const Scaffold(
          body: Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                GreenCityLogoMark(size: 72, padding: 10, borderRadius: 20),
                SizedBox(height: 18),
                SizedBox(
                  width: 120,
                  child: LinearProgressIndicator(minHeight: 3),
                ),
              ],
            ),
          ),
        );
      case SessionStatus.unauthenticated:
        return const LoginScreen();
      case SessionStatus.mustChangePassword:
        return const MandatoryPasswordChangeScreen();
      case SessionStatus.blockedNonResident:
        return const BlockedNonResidentScreen();
      case SessionStatus.authenticated:
        return const ResidentShellScaffold();
    }
  }
}
