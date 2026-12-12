import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/app_config.dart';
import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/storage/local_stores.dart';
import '../../core/theme/brand_assets.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import 'pre_login_flows_screen.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _formKey = GlobalKey<FormState>();
  final _usernameController = TextEditingController();
  final _passwordController = TextEditingController();
  bool _obscurePassword = true;

  @override
  void dispose() {
    _usernameController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  Future<void> _submit(SessionController session) async {
    if (session.isBusy || !(_formKey.currentState?.validate() ?? false)) {
      return;
    }
    await session.login(
      username: _usernameController.text,
      password: _passwordController.text,
    );
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final config = context.read<AppConfig>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final compactAccessibility =
        MediaQuery.textScalerOf(context).scale(1) > 1.4;

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: EdgeInsets.fromLTRB(
              16,
              compactAccessibility ? 10 : 16,
              16,
              20,
            ),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: Form(
                key: _formKey,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    EditorialHeroBanner(
                      imageAsset: BrandAssets.loginHero,
                      minHeight: compactAccessibility ? 84 : 196,
                      borderRadius: compactAccessibility ? 18 : 24,
                      padding: EdgeInsets.all(compactAccessibility ? 12 : 18),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: <Widget>[
                          Row(
                            crossAxisAlignment: CrossAxisAlignment.center,
                            children: <Widget>[
                              GreenCityLogoMark(
                                size: compactAccessibility ? 40 : 48,
                                padding: 5,
                                borderRadius: 12,
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: <Widget>[
                                    Text(
                                      config.appLabel,
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                      style: (compactAccessibility
                                              ? theme.textTheme.titleLarge
                                              : theme.textTheme.headlineSmall)
                                          ?.copyWith(
                                        color: Colors.white,
                                        fontWeight: FontWeight.w800,
                                        letterSpacing: -0.3,
                                      ),
                                    ),
                                    if (!compactAccessibility) ...<Widget>[
                                      const SizedBox(height: 2),
                                      Text(
                                        strings.residentPortalSubtitle,
                                        style: theme.textTheme.bodyMedium?.copyWith(
                                          color: Colors.white.withValues(alpha: 0.92),
                                        ),
                                      ),
                                    ],
                                  ],
                                ),
                              ),
                              const SizedBox(width: 6),
                              Material(
                                color: Colors.white.withValues(alpha: 0.18),
                                borderRadius: BorderRadius.circular(12),
                                child: InkWell(
                                  borderRadius: BorderRadius.circular(12),
                                  onTap: () {
                                    prefs.update(
                                      language: prefs.isEnglish ? 'vi' : 'en',
                                    );
                                  },
                                  child: ConstrainedBox(
                                    constraints: const BoxConstraints(
                                      minWidth: 48,
                                      minHeight: 48,
                                    ),
                                    child: Center(
                                      child: Text(
                                        prefs.isEnglish ? 'VI' : 'EN',
                                        style: theme.textTheme.labelLarge?.copyWith(
                                          color: Colors.white,
                                          fontWeight: FontWeight.w800,
                                        ),
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ],
                          ),
                          if (!compactAccessibility) ...<Widget>[
                            const SizedBox(height: 22),
                            Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 8,
                              ),
                              decoration: BoxDecoration(
                                color: Colors.black.withValues(alpha: 0.34),
                                borderRadius: BorderRadius.circular(16),
                                border: Border.all(
                                  color: Colors.white.withValues(alpha: 0.22),
                                ),
                              ),
                              child: Row(
                                children: <Widget>[
                                  GreenMascotView(
                                    playWelcome: true,
                                    size: 40,
                                    isEnglish: prefs.isEnglish,
                                  ),
                                  const SizedBox(width: 10),
                                  Expanded(
                                    child: Text(
                                      prefs.isEnglish
                                          ? 'Eco-smart urban living at your fingertips'
                                          : 'Không gian sống xanh, kết nối tiện ích thông minh',
                                      style: theme.textTheme.bodySmall?.copyWith(
                                        color: Colors.white,
                                        fontWeight: FontWeight.w600,
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                    SizedBox(height: compactAccessibility ? 10 : 16),
                    if (session.sessionNotice != null) ...<Widget>[
                      Container(
                        padding: const EdgeInsets.all(14),
                        decoration: BoxDecoration(
                          color: theme.colorScheme.secondaryContainer,
                          borderRadius: BorderRadius.circular(14),
                          border: Border.all(
                            color: theme.colorScheme.secondary.withValues(alpha: 0.28),
                          ),
                        ),
                        child: Row(
                          children: <Widget>[
                            Icon(
                              Icons.info_outline,
                              color: theme.colorScheme.onSecondaryContainer,
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: Text(
                                session.sessionNotice!,
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  color: theme.colorScheme.onSecondaryContainer,
                                  fontWeight: FontWeight.w500,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 14),
                    ],
                    if (session.lastError != null) ...<Widget>[
                      ErrorBannerWithCorrelation(
                        error: session.lastError!,
                        strings: strings,
                        onDismiss: session.clearError,
                      ),
                      const SizedBox(height: 14),
                    ],
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: <Widget>[
                            TextFormField(
                              controller: _usernameController,
                              textInputAction: TextInputAction.next,
                              autofillHints: const <String>[AutofillHints.username],
                              decoration: InputDecoration(
                                labelText: strings.usernameLabel,
                                prefixIcon: const Icon(Icons.person_outline),
                              ),
                              validator: (value) {
                                if (value == null || value.trim().isEmpty) {
                                  return strings.usernameRequiredError;
                                }
                                return null;
                              },
                            ),
                            const SizedBox(height: 14),
                            TextFormField(
                              controller: _passwordController,
                              obscureText: _obscurePassword,
                              textInputAction: TextInputAction.done,
                              autofillHints: const <String>[AutofillHints.password],
                              onFieldSubmitted: (_) => _submit(session),
                              decoration: InputDecoration(
                                labelText: strings.passwordLabel,
                                prefixIcon: const Icon(Icons.lock_outline),
                                suffixIcon: IconButton(
                                  tooltip: _obscurePassword
                                      ? strings.showPasswordAction
                                      : strings.hidePasswordAction,
                                  onPressed: () {
                                    setState(() {
                                      _obscurePassword = !_obscurePassword;
                                    });
                                  },
                                  icon: Icon(
                                    _obscurePassword
                                        ? Icons.visibility_outlined
                                        : Icons.visibility_off_outlined,
                                  ),
                                ),
                              ),
                              validator: (value) {
                                if (value == null || value.isEmpty) {
                                  return strings.passwordRequiredError;
                                }
                                return null;
                              },
                            ),
                            const SizedBox(height: 20),
                            RateLimitCountdownButton(
                              label: strings.signInButton,
                              busyLabel: strings.signingInLabel,
                              isBusy: session.isBusy,
                              retryAfterSeconds: session.lastError?.retryAfterSeconds,
                              strings: strings,
                              onPressed: () => _submit(session),
                            ),
                            const SizedBox(height: 14),
                            OutlinedButton.icon(
                              onPressed: session.isBusy
                                  ? null
                                  : () {
                                      Navigator.of(context).push(
                                        MaterialPageRoute<void>(
                                          builder: (_) => const PreLoginFlowsScreen(),
                                        ),
                                      );
                                    },
                              icon: Icon(
                                Icons.how_to_reg_outlined,
                                color: brand.emerald,
                              ),
                              label: Text(
                                strings.preLoginEntryButton,
                                textAlign: TextAlign.center,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                    if (config.environment != AppEnvironment.prod) ...<Widget>[
                      const SizedBox(height: 14),
                      Center(
                        child: Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 12,
                            vertical: 6,
                          ),
                          decoration: BoxDecoration(
                            color: brand.surfaceSoft,
                            borderRadius: BorderRadius.circular(999),
                            border: Border.all(color: brand.cardBorder),
                          ),
                          child: Text(
                            config.apiBaseUrl,
                            textAlign: TextAlign.center,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class MandatoryPasswordChangeScreen extends StatefulWidget {
  const MandatoryPasswordChangeScreen({super.key});

  @override
  State<MandatoryPasswordChangeScreen> createState() =>
      _MandatoryPasswordChangeScreenState();
}

class _MandatoryPasswordChangeScreenState
    extends State<MandatoryPasswordChangeScreen> {
  final _formKey = GlobalKey<FormState>();
  final _currentController = TextEditingController();
  final _newController = TextEditingController();
  final _confirmController = TextEditingController();

  @override
  void dispose() {
    _currentController.dispose();
    _newController.dispose();
    _confirmController.dispose();
    super.dispose();
  }

  Future<void> _submit(SessionController session) async {
    if (!_formKey.currentState!.validate()) {
      return;
    }
    await session.changePassword(
      currentPassword: _currentController.text,
      newPassword: _newController.text,
    );
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);

    return PopScope(
      canPop: false,
      child: SecureScreenScope(
        child: Scaffold(
          appBar: AppBar(
            automaticallyImplyLeading: false,
            title: Row(
              children: <Widget>[
                const GreenCityLogoMark(
                  size: 32,
                  padding: 4,
                  borderRadius: 10,
                  elevated: false,
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    strings.mandatoryPasswordTitle,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
            actions: <Widget>[
              TextButton(
                onPressed: session.isBusy ? null : () => session.logout(),
                child: Text(strings.signOutCurrentDevice),
              ),
            ],
          ),
          body: SafeArea(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(20),
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(20),
                  child: Form(
                    key: _formKey,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: <Widget>[
                        Row(
                          children: <Widget>[
                            FeatureIconBadge(
                              icon: Icons.shield_outlined,
                              tint: brand.emerald,
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Text(
                                strings.mandatoryPasswordSubtitle,
                                style: theme.textTheme.bodyMedium,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 18),
                        if (session.lastError != null) ...<Widget>[
                          ErrorBannerWithCorrelation(
                            error: session.lastError!,
                            strings: strings,
                            onDismiss: session.clearError,
                          ),
                          const SizedBox(height: 16),
                        ],
                        TextFormField(
                          controller: _currentController,
                          obscureText: true,
                          decoration: InputDecoration(
                            labelText: strings.currentPasswordLabel,
                            prefixIcon: const Icon(Icons.lock_clock_outlined),
                          ),
                          validator: (value) {
                            if (value == null || value.isEmpty) {
                              return strings.currentPasswordLabel;
                            }
                            return null;
                          },
                        ),
                        const SizedBox(height: 14),
                        TextFormField(
                          controller: _newController,
                          obscureText: true,
                          decoration: InputDecoration(
                            labelText: strings.newPasswordLabel,
                            prefixIcon: const Icon(Icons.vpn_key_outlined),
                          ),
                          validator: (value) {
                            if (value == null || value.length < 12) {
                              return strings.passwordTooShortError;
                            }
                            return null;
                          },
                        ),
                        const SizedBox(height: 14),
                        TextFormField(
                          controller: _confirmController,
                          obscureText: true,
                          decoration: InputDecoration(
                            labelText: strings.confirmPasswordLabel,
                            prefixIcon: const Icon(Icons.verified_outlined),
                          ),
                          validator: (value) {
                            if (value != _newController.text) {
                              return strings.passwordMismatchError;
                            }
                            return null;
                          },
                        ),
                        const SizedBox(height: 20),
                        FilledButton(
                          onPressed: session.isBusy ? null : () => _submit(session),
                          child: Text(strings.updatePasswordButton),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class BlockedNonResidentScreen extends StatelessWidget {
  const BlockedNonResidentScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      const Center(
                        child: GreenCityLogoMark(
                          size: 60,
                          padding: 8,
                          borderRadius: 18,
                        ),
                      ),
                      const SizedBox(height: 18),
                      Text(
                        strings.blockedPortalTitle,
                        textAlign: TextAlign.center,
                        style: theme.textTheme.titleLarge?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 12),
                      Text(
                        session.blockedPortalHint ?? '',
                        textAlign: TextAlign.center,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                      const SizedBox(height: 24),
                      FilledButton(
                        onPressed: session.dismissBlockedNotice,
                        child: Text(strings.backToSignInButton),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
