enum AppEnvironment {
  dev,
  staging,
  prod,
}

class AppConfig {
  const AppConfig({
    required this.environment,
    required this.apiBaseUrl,
    required this.portalPublicUrl,
    required this.appLabel,
  });

  final AppEnvironment environment;
  final String apiBaseUrl;
  final String portalPublicUrl;
  final String appLabel;

  factory AppConfig.forEnvironment(AppEnvironment environment) {
    final definedApiBase = const String.fromEnvironment('API_BASE_URL');
    final definedPortalUrl = const String.fromEnvironment('PORTAL_PUBLIC_URL');

    switch (environment) {
      case AppEnvironment.dev:
        return AppConfig(
          environment: environment,
          apiBaseUrl: _normalizeBaseUrl(
            definedApiBase.isEmpty ? 'http://127.0.0.1:8000/api/v1' : definedApiBase,
          ),
          portalPublicUrl: _normalizeBaseUrl(
            definedPortalUrl.isEmpty ? 'http://127.0.0.1:3000' : definedPortalUrl,
          ),
          appLabel: 'GreenCity Dev',
        );
      case AppEnvironment.staging:
        return AppConfig(
          environment: environment,
          apiBaseUrl: _normalizeBaseUrl(
            definedApiBase.isEmpty ? 'https://staging.greencity.vn/api/v1' : definedApiBase,
          ),
          portalPublicUrl: _normalizeBaseUrl(
            definedPortalUrl.isEmpty ? 'https://staging.greencity.vn' : definedPortalUrl,
          ),
          appLabel: 'GreenCity Staging',
        );
      case AppEnvironment.prod:
        return AppConfig(
          environment: environment,
          apiBaseUrl: _normalizeBaseUrl(
            definedApiBase.isEmpty ? 'https://portal.greencity.vn/api/v1' : definedApiBase,
          ),
          portalPublicUrl: _normalizeBaseUrl(
            definedPortalUrl.isEmpty ? 'https://portal.greencity.vn' : definedPortalUrl,
          ),
          appLabel: 'GreenCity',
        );
    }
  }

  static String _normalizeBaseUrl(String raw) {
    final trimmed = raw.trim();
    if (trimmed.endsWith('/')) {
      return trimmed.substring(0, trimmed.length - 1);
    }
    return trimmed;
  }
}
