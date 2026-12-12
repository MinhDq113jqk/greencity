import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/storage/local_stores.dart';
import '../../core/theme/brand_assets.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import '../auth_onboarding/owner_apartment_links_screen.dart';
import 'account_profile_controller.dart';
import 'notification_preferences_controller.dart';

class AccountScreen extends StatelessWidget {
  const AccountScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final accountProfile = context.watch<AccountProfileController>();
    final notificationPrefs = context.watch<NotificationPreferencesController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final user = session.user;
    final profile = session.portalProfile;
    final accountData = accountProfile.profile;
    final unit = session.activeUnit;
    final displayName = accountData?.fullName.isNotEmpty == true
        ? accountData!.fullName
        : profile?.fullName.isNotEmpty == true
            ? profile!.fullName
            : (user?.fullName ?? '');

    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
        if (session.lastError != null) ...<Widget>[
          ErrorBannerWithCorrelation(
            error: session.lastError!,
            strings: strings,
            onDismiss: session.clearError,
          ),
          const SizedBox(height: 12),
        ],
        if (accountProfile.lastError != null) ...<Widget>[
          ErrorBannerWithCorrelation(
            error: accountProfile.lastError!,
            strings: strings,
            onDismiss: accountProfile.clearFeedback,
          ),
          const SizedBox(height: 12),
        ],
        if (accountProfile.statusMessage != null) ...<Widget>[
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: theme.colorScheme.secondaryContainer,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Text(accountProfile.statusMessage!),
          ),
          const SizedBox(height: 12),
        ],
        EditorialHeroBanner(
          imageAsset: BrandAssets.communityHero,
          minHeight: 152,
          borderRadius: 22,
          padding: const EdgeInsets.all(18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Row(
                children: <Widget>[
                  Container(
                    width: 54,
                    height: 54,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: Colors.white.withValues(alpha: 0.22),
                      shape: BoxShape.circle,
                      border: Border.all(
                        color: Colors.white.withValues(alpha: 0.45),
                        width: 1.5,
                      ),
                    ),
                    child: Text(
                      _initials(displayName),
                      style: theme.textTheme.titleLarge?.copyWith(
                        color: Colors.white,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          displayName,
                          style: theme.textTheme.titleLarge?.copyWith(
                            color: Colors.white,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        if (user != null)
                          Text(
                            '@${user.username}',
                            style: theme.textTheme.bodyMedium?.copyWith(
                              color: Colors.white.withValues(alpha: 0.88),
                            ),
                          ),
                      ],
                    ),
                  ),
                  const GreenCityLogoMark(
                    size: 36,
                    padding: 5,
                    borderRadius: 11,
                    elevated: false,
                  ),
                ],
              ),
              if (unit != null) ...<Widget>[
                const SizedBox(height: 14),
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 12,
                    vertical: 6,
                  ),
                  decoration: BoxDecoration(
                    color: Colors.black.withValues(alpha: 0.32),
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(
                      color: Colors.white.withValues(alpha: 0.25),
                    ),
                  ),
                  child: Text(
                    '${unit.displayLabel} · ${strings.relationshipLabel(unit.relationshipType)}',
                    style: theme.textTheme.labelMedium?.copyWith(
                      color: Colors.white,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 14),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                SectionHeaderRow(
                  icon: Icons.badge_outlined,
                  tint: BrandPalette.of(context).emerald,
                  title: strings.profileSectionTitle,
                ),
                const SizedBox(height: 12),
                if (profile != null && profile.phoneMasked.isNotEmpty) ...<Widget>[
                  Row(
                    children: <Widget>[
                      Icon(
                        Icons.phone_outlined,
                        size: 18,
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                      const SizedBox(width: 8),
                      Expanded(child: Text(profile.phoneMasked)),
                    ],
                  ),
                ],
                if (accountData?.email != null &&
                    accountData!.email!.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 6),
                  Row(
                    children: <Widget>[
                      Icon(
                        Icons.email_outlined,
                        size: 18,
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                      const SizedBox(width: 8),
                      Expanded(child: Text(accountData.email!)),
                    ],
                  ),
                ] else if (profile != null &&
                    profile.emailMasked.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 6),
                  Row(
                    children: <Widget>[
                      Icon(
                        Icons.email_outlined,
                        size: 18,
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                      const SizedBox(width: 8),
                      Expanded(child: Text(profile.emailMasked)),
                    ],
                  ),
                ],
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    OutlinedButton.icon(
                      onPressed: accountProfile.submitting
                          ? null
                          : () => _openEditFullNameDialog(
                                context,
                                accountProfile,
                                displayName,
                                strings,
                              ),
                      icon: const Icon(Icons.badge_outlined, size: 18),
                      label: Text(strings.editFullNameAction),
                    ),
                    OutlinedButton.icon(
                      onPressed: accountProfile.submitting
                          ? null
                          : () => _openEmailChangeDialog(
                                context,
                                accountProfile,
                                strings,
                              ),
                      icon: const Icon(Icons.mark_email_unread_outlined, size: 18),
                      label: Text(strings.changeEmailAction),
                    ),
                    OutlinedButton.icon(
                      onPressed: () {
                        Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) => const OwnerApartmentLinksScreen(),
                          ),
                        );
                      },
                      icon: const Icon(Icons.link, size: 18),
                      label: Text(strings.ownerApartmentLinksTitle),
                    ),
                  ],
                ),
                if (unit != null) ...<Widget>[
                  const Divider(height: 24),
                  Text(
                    '${strings.activeUnitLabel}: ${unit.displayLabel} · ${strings.relationshipLabel(unit.relationshipType)}',
                    style: theme.textTheme.bodyMedium?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(
                    strings.permissionsSectionTitle,
                    style: theme.textTheme.labelLarge,
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: unit.permissions
                        .map(
                          (permission) => _buildPermissionPill(
                            permission,
                            isEnglish: strings.isEnglish,
                          ),
                        )
                        .toList(growable: false),
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        if (user != null && user.allowedSites.length > 1) ...<Widget>[
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    strings.activeSiteLabel,
                    style: theme.textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 12),
                  DropdownButtonFormField<String>(
                    initialValue: user.activeSite?.id,
                    items: user.allowedSites
                        .map(
                          (site) => DropdownMenuItem<String>(
                            value: site.id,
                            child: Text('${site.code} · ${site.name}'),
                          ),
                        )
                        .toList(growable: false),
                    onChanged: session.isBusy
                        ? null
                        : (siteId) {
                            if (siteId != null) {
                              session.switchSite(siteId);
                            }
                          },
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
        ],
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                SectionHeaderRow(
                  icon: Icons.palette_outlined,
                  tint: BrandPalette.of(context).violetAccent,
                  title: strings.displaySettingsTitle,
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    ChoiceChip(
                      selected: prefs.language == 'vi',
                      label: const Text('Tiếng Việt'),
                      onSelected: (_) => prefs.update(language: 'vi'),
                    ),
                    ChoiceChip(
                      selected: prefs.language == 'en',
                      label: const Text('English'),
                      onSelected: (_) => prefs.update(language: 'en'),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<AppThemePreference>(
                  isExpanded: true,
                  initialValue: prefs.themePreference,
                  decoration: InputDecoration(labelText: strings.appearanceLabel),
                  items: <DropdownMenuItem<AppThemePreference>>[
                    DropdownMenuItem<AppThemePreference>(
                      value: AppThemePreference.light,
                      child: Text(
                        strings.themeLight,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    DropdownMenuItem<AppThemePreference>(
                      value: AppThemePreference.dark,
                      child: Text(
                        strings.themeDark,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    DropdownMenuItem<AppThemePreference>(
                      value: AppThemePreference.system,
                      child: Text(
                        strings.themeSystem,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    DropdownMenuItem<AppThemePreference>(
                      value: AppThemePreference.scheduled,
                      child: Text(
                        strings.themeScheduled,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  ],
                  onChanged: (mode) {
                    if (mode != null) {
                      prefs.update(themePreference: mode);
                    }
                  },
                ),
                if (prefs.themePreference == AppThemePreference.scheduled) ...<Widget>[
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: <Widget>[
                      OutlinedButton.icon(
                        onPressed: () => _pickScheduledTime(
                          context,
                          current: prefs.lightFrom,
                          fallbackHour: 6,
                          onSelected: (hhmm) => prefs.update(lightFrom: hhmm),
                        ),
                        icon: const Icon(Icons.light_mode_outlined, size: 18),
                        label: Text(
                          '${strings.scheduledLightFromLabel}: ${prefs.lightFrom}',
                        ),
                      ),
                      OutlinedButton.icon(
                        onPressed: () => _pickScheduledTime(
                          context,
                          current: prefs.darkFrom,
                          fallbackHour: 18,
                          onSelected: (hhmm) => prefs.update(darkFrom: hhmm),
                        ),
                        icon: const Icon(Icons.dark_mode_outlined, size: 18),
                        label: Text(
                          '${strings.scheduledDarkFromLabel}: ${prefs.darkFrom}',
                        ),
                      ),
                    ],
                  ),
                ],
                if (accountData != null) ...<Widget>[
                  const SizedBox(height: 12),
                  DropdownButtonFormField<String>(
                    isExpanded: true,
                    initialValue: accountData.preferredLanguage,
                    decoration: InputDecoration(
                      labelText: strings.preferredTranslationLanguageLabel,
                    ),
                    items: AccountProfileController.supportedTranslationLanguages
                        .map(
                          (code) => DropdownMenuItem<String>(
                            value: code,
                            child: Text(code.toUpperCase()),
                          ),
                        )
                        .toList(growable: false),
                    onChanged: accountProfile.submitting
                        ? null
                        : (lang) {
                            if (lang != null) {
                              accountProfile.updatePreferredLanguage(lang);
                            }
                          },
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                SectionHeaderRow(
                  icon: Icons.notifications_active_outlined,
                  tint: BrandPalette.of(context).riverBlue,
                  title: strings.notificationPrefsTitle,
                ),
                if (notificationPrefs.lastError != null) ...<Widget>[
                  const SizedBox(height: 10),
                  ErrorBannerWithCorrelation(
                    error: notificationPrefs.lastError!,
                    strings: strings,
                    onDismiss: notificationPrefs.clearError,
                  ),
                ],
                const SizedBox(height: 8),
                ...NotificationPreferencesController.allCategories.map((cat) {
                  final pref = notificationPrefs.preferenceFor(cat);
                  final mandatory = notificationPrefs.isMandatory(cat);
                  return Padding(
                    padding: const EdgeInsets.symmetric(vertical: 6),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Row(
                          children: <Widget>[
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: <Widget>[
                                  Text(
                                    strings.notificationCategoryLabel(cat),
                                    style: theme.textTheme.titleSmall?.copyWith(
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                  if (mandatory)
                                    Text(
                                      strings.mandatoryCategoryLockedNote,
                                      style: theme.textTheme.bodySmall?.copyWith(
                                        color: theme.colorScheme.onSurfaceVariant,
                                      ),
                                    ),
                                ],
                              ),
                            ),
                            Switch(
                              value: mandatory ? true : pref.enabled,
                              onChanged: (mandatory || notificationPrefs.saving)
                                  ? null
                                  : (value) {
                                      notificationPrefs.savePreference(
                                        category: cat,
                                        channel: pref.channel,
                                        enabled: value,
                                      );
                                    },
                            ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        Wrap(
                          spacing: 8,
                          children: NotificationPreferencesController.channels
                              .map(
                                (channel) => ChoiceChip(
                                  label: Text(
                                    channel == 'IN_APP'
                                        ? (strings.isEnglish
                                            ? 'In-app'
                                            : 'Trong ứng dụng')
                                        : (strings.isEnglish
                                            ? 'Email'
                                            : 'Thư điện tử'),
                                  ),
                                  selected: pref.channel == channel,
                                  onSelected: notificationPrefs.saving
                                      ? null
                                      : (_) {
                                          notificationPrefs.savePreference(
                                            category: cat,
                                            channel: channel,
                                            enabled: mandatory
                                                ? true
                                                : pref.enabled,
                                          );
                                        },
                                ),
                              )
                              .toList(growable: false),
                        ),
                      ],
                    ),
                  );
                }),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                SectionHeaderRow(
                  icon: Icons.security_outlined,
                  tint: BrandPalette.of(context).coralAlert,
                  title: strings.securitySectionTitle,
                ),
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  onPressed: session.isBusy
                      ? null
                      : () => _openChangePasswordDialog(context, session, strings),
                  icon: const Icon(Icons.password_outlined),
                  label: Text(strings.changePasswordAction),
                ),
                const SizedBox(height: 10),
                OutlinedButton.icon(
                  onPressed: session.isBusy ? null : () => session.logout(),
                  icon: const Icon(Icons.logout),
                  label: Text(strings.signOutCurrentDevice),
                ),
                const SizedBox(height: 10),
                FilledButton.tonalIcon(
                  onPressed: session.isBusy
                      ? null
                      : () => session.logout(allDevices: true),
                  icon: const Icon(Icons.phonelink_erase_outlined),
                  label: Text(strings.signOutAllDevices),
                ),
              ],
            ),
          ),
        ),
        ],
      ),
    );
  }

  Future<void> _openEditFullNameDialog(
    BuildContext context,
    AccountProfileController controller,
    String currentName,
    AppStrings strings,
  ) async {
    final nameController = TextEditingController(text: currentName);
    final passwordController = TextEditingController();
    final formKey = GlobalKey<FormState>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(strings.editFullNameAction),
          content: Form(
            key: formKey,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                TextFormField(
                  controller: nameController,
                  decoration: InputDecoration(labelText: strings.fullNameLabel),
                  validator: (value) => (value == null || value.trim().length < 2)
                      ? strings.fullNameLabel
                      : null,
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: passwordController,
                  obscureText: true,
                  decoration: InputDecoration(
                    labelText: strings.currentPasswordLabel,
                  ),
                  validator: (value) => (value == null || value.isEmpty)
                      ? strings.currentPasswordLabel
                      : null,
                ),
              ],
            ),
          ),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: Text(strings.dismissButton),
            ),
            FilledButton(
              onPressed: () async {
                if (!formKey.currentState!.validate()) {
                  return;
                }
                final ok = await controller.updateFullName(
                  fullName: nameController.text,
                  currentPassword: passwordController.text,
                );
                if (ok && dialogContext.mounted) {
                  Navigator.of(dialogContext).pop();
                }
              },
              child: Text(strings.requestSaveChangesButton),
            ),
          ],
        );
      },
    );

    nameController.dispose();
    passwordController.dispose();
  }

  Future<void> _openEmailChangeDialog(
    BuildContext context,
    AccountProfileController controller,
    AppStrings strings,
  ) async {
    final emailController = TextEditingController();
    final passwordController = TextEditingController();
    final requestIdController = TextEditingController(
      text: controller.pendingEmailChange?.requestId ?? '',
    );
    final tokenController = TextEditingController();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return SecureScreenScope(
          child: StatefulBuilder(
            builder: (dialogContext, setDialogState) {
              return AlertDialog(
                title: Text(strings.changeEmailAction),
                content: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      TextField(
                        controller: emailController,
                        keyboardType: TextInputType.emailAddress,
                        decoration: InputDecoration(
                          labelText: strings.newEmailLabel,
                        ),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: passwordController,
                        obscureText: true,
                        decoration: InputDecoration(
                          labelText: strings.currentPasswordLabel,
                        ),
                      ),
                      const SizedBox(height: 10),
                      OutlinedButton(
                        onPressed: () async {
                          final pending = await controller.requestEmailChange(
                            newEmail: emailController.text,
                            currentPassword: passwordController.text,
                          );
                          if (pending != null) {
                            setDialogState(() {
                              requestIdController.text = pending.requestId;
                            });
                          }
                        },
                        child: Text(strings.requestEmailOtpButton),
                      ),
                      const Divider(height: 24),
                      TextField(
                        controller: requestIdController,
                        decoration: InputDecoration(
                          labelText: strings.recoveryRequestIdLabel,
                        ),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: tokenController,
                        decoration: InputDecoration(
                          labelText: strings.recoveryTokenLabel,
                        ),
                      ),
                    ],
                  ),
                ),
                actions: <Widget>[
                  TextButton(
                    onPressed: () => Navigator.of(dialogContext).pop(),
                    child: Text(strings.dismissButton),
                  ),
                  FilledButton(
                    onPressed: () async {
                      final ok = await controller.confirmEmailChange(
                        requestId: requestIdController.text,
                        token: tokenController.text,
                      );
                      if (ok && dialogContext.mounted) {
                        Navigator.of(dialogContext).pop();
                      }
                    },
                    child: Text(strings.confirmEmailOtpButton),
                  ),
                ],
              );
            },
          ),
        );
      },
    );

    emailController.dispose();
    passwordController.dispose();
    requestIdController.dispose();
    tokenController.dispose();
  }

  Future<void> _openChangePasswordDialog(
    BuildContext context,
    SessionController session,
    AppStrings strings,
  ) async {
    final currentController = TextEditingController();
    final newController = TextEditingController();
    final confirmController = TextEditingController();
    final formKey = GlobalKey<FormState>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(strings.changePasswordAction),
          content: Form(
            key: formKey,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  TextFormField(
                    controller: currentController,
                    obscureText: true,
                    decoration: InputDecoration(
                      labelText: strings.currentPasswordLabel,
                    ),
                    validator: (value) => (value == null || value.isEmpty)
                        ? strings.currentPasswordLabel
                        : null,
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    controller: newController,
                    obscureText: true,
                    decoration: InputDecoration(
                      labelText: strings.newPasswordLabel,
                    ),
                    validator: (value) => (value == null || value.length < 12)
                        ? strings.passwordTooShortError
                        : null,
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    controller: confirmController,
                    obscureText: true,
                    decoration: InputDecoration(
                      labelText: strings.confirmPasswordLabel,
                    ),
                    validator: (value) => value != newController.text
                        ? strings.passwordMismatchError
                        : null,
                  ),
                ],
              ),
            ),
          ),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: Text(strings.dismissButton),
            ),
            FilledButton(
              onPressed: () async {
                if (!formKey.currentState!.validate()) {
                  return;
                }
                final ok = await session.changePassword(
                  currentPassword: currentController.text,
                  newPassword: newController.text,
                );
                if (ok && dialogContext.mounted) {
                  Navigator.of(dialogContext).pop();
                }
              },
              child: Text(strings.updatePasswordButton),
            ),
          ],
        );
      },
    );

    currentController.dispose();
    newController.dispose();
    confirmController.dispose();
  }

  Future<void> _pickScheduledTime(
    BuildContext context, {
    required String current,
    required int fallbackHour,
    required ValueChanged<String> onSelected,
  }) async {
    final parts = current.split(':');
    final initialHour = parts.length == 2
        ? (int.tryParse(parts[0]) ?? fallbackHour)
        : fallbackHour;
    final initialMinute =
        parts.length == 2 ? (int.tryParse(parts[1]) ?? 0) : 0;
    final picked = await showTimePicker(
      context: context,
      initialTime: TimeOfDay(
        hour: initialHour.clamp(0, 23),
        minute: initialMinute.clamp(0, 59),
      ),
    );
    if (picked != null) {
      final hh = picked.hour.toString().padLeft(2, '0');
      final mm = picked.minute.toString().padLeft(2, '0');
      onSelected('$hh:$mm');
    }
  }

  String _initials(String name) {
    final parts = name
        .trim()
        .split(RegExp(r'\s+'))
        .where((part) => part.isNotEmpty)
        .toList(growable: false);
    if (parts.isEmpty) {
      return 'GC';
    }
    if (parts.length == 1) {
      return parts.first.substring(0, 1).toUpperCase();
    }
    return '${parts.first.substring(0, 1)}${parts.last.substring(0, 1)}'
        .toUpperCase();
  }

  Widget _buildPermissionPill(String code, {required bool isEnglish}) {
    final normalized = code.trim().toLowerCase();
    final (String label, IconData icon, BrandStatusTone tone) = switch (normalized) {
      'profile' => (
          isEnglish ? 'Profile' : 'Hồ sơ',
          Icons.person_outline_rounded,
          BrandStatusTone.emerald,
        ),
      'requests' => (
          isEnglish ? 'Requests' : 'Yêu cầu',
          Icons.handyman_outlined,
          BrandStatusTone.info,
        ),
      'finance' => (
          isEnglish ? 'Billing' : 'Tài chính',
          Icons.receipt_long_outlined,
          BrandStatusTone.warning,
        ),
      'payment' => (
          isEnglish ? 'Payments' : 'Thanh toán',
          Icons.payments_outlined,
          BrandStatusTone.emerald,
        ),
      'documents' => (
          isEnglish ? 'Documents' : 'Tài liệu',
          Icons.description_outlined,
          BrandStatusTone.info,
        ),
      'parking' => (
          isEnglish ? 'Parking' : 'Bãi xe',
          Icons.directions_car_outlined,
          BrandStatusTone.emerald,
        ),
      'booking' => (
          isEnglish ? 'Bookings' : 'Đặt tiện ích',
          Icons.event_available_outlined,
          BrandStatusTone.violet,
        ),
      _ => (code, Icons.verified_user_outlined, BrandStatusTone.neutral),
    };
    return StatusPill(label: label, icon: icon, tone: tone);
  }
}
