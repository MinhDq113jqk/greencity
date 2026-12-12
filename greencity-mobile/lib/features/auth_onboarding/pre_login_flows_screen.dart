import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/storage/local_stores.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import 'onboarding_controller.dart';

class PreLoginFlowsScreen extends StatefulWidget {
  const PreLoginFlowsScreen({
    super.key,
    this.initialTab = 0,
    this.initialApartmentLinkCode,
    this.initialRegistrationId,
    this.initialActivationToken,
  });

  final int initialTab;
  final String? initialApartmentLinkCode;
  final String? initialRegistrationId;
  final String? initialActivationToken;

  @override
  State<PreLoginFlowsScreen> createState() => _PreLoginFlowsScreenState();
}

class _PreLoginFlowsScreenState extends State<PreLoginFlowsScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;

  final _linkCodeController = TextEditingController();
  final _siteCodeController = TextEditingController();
  final _buildingCodeController = TextEditingController();
  final _unitNumberController = TextEditingController();
  final _fullNameController = TextEditingController();
  final _birthDateController = TextEditingController();
  final _identityNumberController = TextEditingController();
  final _phoneController = TextEditingController();
  final _emailController = TextEditingController();
  String _relationshipType = 'tenant';
  String _residencyType = 'TEMPORARY';
  String _identityType = 'CCCD';

  final _trackIdController = TextEditingController();
  final _trackCodeController = TextEditingController();
  final _supplementNoteController = TextEditingController();

  final _activateIdController = TextEditingController();
  final _activateTokenController = TextEditingController();
  final _activatePasswordController = TextEditingController();
  final _inviteIdController = TextEditingController();
  final _inviteTokenController = TextEditingController();
  final _invitePasswordController = TextEditingController();

  final _recoveryUsernameController = TextEditingController();
  final _recoveryReqIdController = TextEditingController();
  final _recoveryTokenController = TextEditingController();
  final _recoveryPasswordController = TextEditingController();

  @override
  void initState() {
    super.initState();
    _tabController = TabController(
      length: 4,
      vsync: this,
      initialIndex: widget.initialTab.clamp(0, 3),
    );
    if (widget.initialApartmentLinkCode != null &&
        widget.initialApartmentLinkCode!.isNotEmpty) {
      _linkCodeController.text = widget.initialApartmentLinkCode!;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) {
          unawaited(_resolveLinkCode());
        }
      });
    }
    if (widget.initialRegistrationId != null) {
      _activateIdController.text = widget.initialRegistrationId!;
    }
    if (widget.initialActivationToken != null) {
      _activateTokenController.text = widget.initialActivationToken!;
    }
  }

  @override
  void dispose() {
    _tabController.dispose();
    _linkCodeController.dispose();
    _siteCodeController.dispose();
    _buildingCodeController.dispose();
    _unitNumberController.dispose();
    _fullNameController.dispose();
    _birthDateController.dispose();
    _identityNumberController.dispose();
    _phoneController.dispose();
    _emailController.dispose();
    _trackIdController.dispose();
    _trackCodeController.dispose();
    _supplementNoteController.dispose();
    _activateIdController.dispose();
    _activateTokenController.dispose();
    _activatePasswordController.dispose();
    _inviteIdController.dispose();
    _inviteTokenController.dispose();
    _invitePasswordController.dispose();
    _recoveryUsernameController.dispose();
    _recoveryReqIdController.dispose();
    _recoveryTokenController.dispose();
    _recoveryPasswordController.dispose();
    super.dispose();
  }

  Future<void> _resolveLinkCode() async {
    final code = _linkCodeController.text.trim();
    if (code.isEmpty) {
      return;
    }
    final resolved = await context
        .read<OnboardingController>()
        .resolveApartmentLink(code);
    if (resolved != null && mounted) {
      setState(() {
        _siteCodeController.text = resolved.siteCode;
        _buildingCodeController.text = resolved.buildingCode;
        _unitNumberController.text = resolved.unitNumber;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<OnboardingController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final brand = BrandPalette.of(context);

    return SecureScreenScope(
      child: Scaffold(
        appBar: AppBar(
          title: Row(
            children: <Widget>[
              const GreenCityLogoMark(
                size: 30,
                padding: 4,
                borderRadius: 8,
                elevated: false,
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  strings.preLoginTitle,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            ],
          ),
          bottom: TabBar(
            controller: _tabController,
            isScrollable: true,
            tabAlignment: TabAlignment.start,
            tabs: <Tab>[
              Tab(text: strings.preLoginTabRegister),
              Tab(text: strings.preLoginTabTrack),
              Tab(text: strings.preLoginTabActivate),
              Tab(text: strings.preLoginTabRecover),
            ],
          ),
        ),
        body: SafeArea(
          child: Column(
            children: <Widget>[
              if (controller.lastError != null)
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                  child: ErrorBannerWithCorrelation(
                    error: controller.lastError!,
                    strings: strings,
                    onDismiss: controller.clearFeedback,
                  ),
                ),
              if (controller.successMessage != null)
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                  child: Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: brand.surfaceSoft,
                      borderRadius: BorderRadius.circular(14),
                      border: Border.all(color: brand.canopy.withValues(alpha: 0.4)),
                    ),
                    child: SelectableText(controller.successMessage!),
                  ),
                ),
              Expanded(
                child: TabBarView(
                  controller: _tabController,
                  children: <Widget>[
                    _buildRegisterTab(context, controller, strings),
                    _buildTrackTab(context, controller, strings),
                    _buildActivateTab(context, controller, strings),
                    _buildRecoverTab(context, controller, strings),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildRegisterTab(
    BuildContext context,
    OnboardingController controller,
    AppStrings strings,
  ) {
    final last = controller.lastRegistration;
    final brand = BrandPalette.of(context);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                SectionHeaderRow(
                  icon: Icons.qr_code_2_outlined,
                  title: strings.apartmentLinkCodeLabel,
                  tint: brand.riverBlue,
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _linkCodeController,
                  decoration: InputDecoration(
                    labelText: strings.apartmentLinkCodeLabel,
                  ),
                ),
                const SizedBox(height: 10),
                OutlinedButton(
                  onPressed: controller.busy
                      ? null
                      : () {
                          BrandHaptics.selection();
                          unawaited(_resolveLinkCode());
                        },
                  child: Text(strings.resolveLinkButton),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        if (last != null && last.trackingCode != null) ...<Widget>[
          Card(
            color: brand.surfaceSoft,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  SectionHeaderRow(
                    icon: Icons.check_circle_outline_rounded,
                    title: strings.registrationSubmittedTitle,
                    tint: brand.emerald,
                  ),
                  const SizedBox(height: 10),
                  SelectableText('${strings.registrationIdLabel}: ${last.id}'),
                  SelectableText('${strings.trackingCodeLabel}: ${last.trackingCode}'),
                  const SizedBox(height: 8),
                  TextButton.icon(
                    onPressed: () {
                      BrandHaptics.light();
                      Clipboard.setData(
                        ClipboardData(
                          text: 'ID: ${last.id}\nCODE: ${last.trackingCode}',
                        ),
                      );
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(content: Text(strings.copiedNotice)),
                      );
                    },
                    icon: const Icon(Icons.copy),
                    label: Text(strings.copyLinkButton),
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
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                TextField(
                  controller: _siteCodeController,
                  decoration: InputDecoration(labelText: strings.siteCodeLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _buildingCodeController,
                  decoration: InputDecoration(labelText: strings.buildingCodeLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _unitNumberController,
                  decoration: InputDecoration(labelText: strings.unitNumberLabel),
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<String>(
                  initialValue: _relationshipType,
                  decoration: InputDecoration(labelText: strings.relationshipTypeLabel),
                  items: const <String>['owner', 'tenant', 'family_member']
                      .map(
                        (item) => DropdownMenuItem<String>(
                          value: item,
                          child: Text(strings.relationshipLabel(item)),
                        ),
                      )
                      .toList(growable: false),
                  onChanged: (value) {
                    if (value != null) {
                      setState(() => _relationshipType = value);
                    }
                  },
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<String>(
                  initialValue: _residencyType,
                  decoration: InputDecoration(labelText: strings.residencyTypeLabel),
                  items: const <String>['PERMANENT', 'TEMPORARY', 'UNSPECIFIED']
                      .map(
                        (item) => DropdownMenuItem<String>(
                          value: item,
                          child: Text(item),
                        ),
                      )
                      .toList(growable: false),
                  onChanged: (value) {
                    if (value != null) {
                      setState(() => _residencyType = value);
                    }
                  },
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _fullNameController,
                  decoration: InputDecoration(labelText: strings.fullNameLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _birthDateController,
                  decoration: InputDecoration(labelText: strings.birthDateLabel),
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<String>(
                  initialValue: _identityType,
                  decoration: InputDecoration(labelText: strings.identityTypeLabel),
                  items: const <String>['CCCD', 'PASSPORT', 'TAX_ID']
                      .map(
                        (item) => DropdownMenuItem<String>(
                          value: item,
                          child: Text(item),
                        ),
                      )
                      .toList(growable: false),
                  onChanged: (value) {
                    if (value != null) {
                      setState(() => _identityType = value);
                    }
                  },
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _identityNumberController,
                  decoration: InputDecoration(labelText: strings.identityNumberLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _phoneController,
                  keyboardType: TextInputType.phone,
                  decoration: InputDecoration(labelText: strings.phoneLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _emailController,
                  keyboardType: TextInputType.emailAddress,
                  decoration: InputDecoration(labelText: strings.emailLabel),
                ),
                const SizedBox(height: 16),
                FilledButton(
                  onPressed: controller.busy
                      ? null
                      : () async {
                          final result = await controller.submitRegistration(
                            siteCode: _siteCodeController.text,
                            buildingCode: _buildingCodeController.text,
                            unitNumber: _unitNumberController.text,
                            relationshipType: _relationshipType,
                            residencyType: _residencyType,
                            fullName: _fullNameController.text,
                            birthDate: _birthDateController.text,
                            identityType: _identityType,
                            identityNumber: _identityNumberController.text,
                            phone: _phoneController.text,
                            email: _emailController.text,
                          );
                          if (result != null && result.trackingCode != null) {
                            BrandHaptics.light();
                            _trackIdController.text = result.id;
                            _trackCodeController.text = result.trackingCode!;
                          }
                        },
                  child: Text(strings.preLoginTabRegister),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildTrackTab(
    BuildContext context,
    OnboardingController controller,
    AppStrings strings,
  ) {
    final current = controller.lastRegistration;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                TextField(
                  controller: _trackIdController,
                  decoration: InputDecoration(labelText: strings.registrationIdLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _trackCodeController,
                  decoration: InputDecoration(labelText: strings.trackingCodeLabel),
                ),
                const SizedBox(height: 14),
                FilledButton(
                  onPressed: controller.busy
                      ? null
                      : () => controller.trackRegistration(
                            registrationId: _trackIdController.text,
                            trackingCode: _trackCodeController.text,
                          ),
                  child: Text(strings.trackRegistrationButton),
                ),
              ],
            ),
          ),
        ),
        if (current != null) ...<Widget>[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: <Widget>[
                      StatusPill(
                        label: current.status,
                        tone: StatusPill.toneForCode(current.status),
                        compact: true,
                      ),
                      StatusPill(
                        label: current.nextAction,
                        tone: BrandStatusTone.info,
                        compact: true,
                      ),
                      StatusPill(
                        label: 'v${current.version}',
                        tone: BrandStatusTone.neutral,
                        compact: true,
                      ),
                    ],
                  ),
                  if (current.decisionReason != null) ...<Widget>[
                    const SizedBox(height: 6),
                    Text(current.decisionReason!),
                  ],
                  if (current.needsSupplement) ...<Widget>[
                    const SizedBox(height: 12),
                    TextField(
                      controller: _supplementNoteController,
                      maxLines: 3,
                      decoration: InputDecoration(
                        labelText: strings.supplementNoteLabel,
                      ),
                    ),
                    const SizedBox(height: 10),
                    FilledButton(
                      onPressed: controller.busy
                          ? null
                          : () => controller.supplementRegistration(
                                registrationId: current.id,
                                trackingCode: _trackCodeController.text,
                                expectedVersion: current.version,
                                note: _supplementNoteController.text,
                              ),
                      child: Text(strings.sendSupplementButton),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }

  Widget _buildActivateTab(
    BuildContext context,
    OnboardingController controller,
    AppStrings strings,
  ) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                SectionHeaderRow(
                  icon: Icons.verified_user_outlined,
                  title: strings.activateAccountButton,
                  tint: BrandPalette.of(context).canopy,
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _activateIdController,
                  decoration: InputDecoration(labelText: strings.registrationIdLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _activateTokenController,
                  decoration: InputDecoration(labelText: strings.activationTokenLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _activatePasswordController,
                  obscureText: true,
                  decoration: InputDecoration(labelText: strings.newPasswordLabel),
                ),
                const SizedBox(height: 14),
                FilledButton(
                  onPressed: controller.busy
                      ? null
                      : () => controller.activateRegistration(
                            registrationId: _activateIdController.text,
                            token: _activateTokenController.text,
                            password: _activatePasswordController.text,
                          ),
                  child: Text(strings.activateAccountButton),
                ),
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
                  icon: Icons.mark_email_read_outlined,
                  title: strings.invitationSectionTitle,
                  tint: BrandPalette.of(context).riverBlue,
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _inviteIdController,
                  decoration: InputDecoration(labelText: strings.invitationIdLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _inviteTokenController,
                  decoration: InputDecoration(labelText: strings.activationTokenLabel),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _invitePasswordController,
                  obscureText: true,
                  decoration: InputDecoration(labelText: strings.newPasswordLabel),
                ),
                const SizedBox(height: 14),
                OutlinedButton(
                  onPressed: controller.busy
                      ? null
                      : () => controller.acceptInvitation(
                            invitationId: _inviteIdController.text,
                            token: _inviteTokenController.text,
                            password: _invitePasswordController.text,
                          ),
                  child: Text(strings.acceptInvitationButton),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildRecoverTab(
    BuildContext context,
    OnboardingController controller,
    AppStrings strings,
  ) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                SectionHeaderRow(
                  icon: Icons.lock_reset_outlined,
                  title: strings.recoveryRequestTitle,
                  tint: BrandPalette.of(context).sunGold,
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _recoveryUsernameController,
                  decoration: InputDecoration(labelText: strings.usernameLabel),
                ),
                const SizedBox(height: 12),
                RateLimitCountdownButton(
                  label: strings.submitRecoveryRequestButton,
                  busyLabel: strings.submitRecoveryRequestButton,
                  isBusy: controller.busy,
                  retryAfterSeconds: controller.lastError?.retryAfterSeconds,
                  strings: strings,
                  onPressed: () => controller.requestRecovery(
                    _recoveryUsernameController.text,
                  ),
                ),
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
                  icon: Icons.key_outlined,
                  title: strings.recoveryCompleteTitle,
                  tint: BrandPalette.of(context).emerald,
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _recoveryReqIdController,
                  decoration: InputDecoration(
                    labelText: strings.recoveryRequestIdLabel,
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _recoveryTokenController,
                  decoration: InputDecoration(
                    labelText: strings.recoveryTokenLabel,
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _recoveryPasswordController,
                  obscureText: true,
                  decoration: InputDecoration(labelText: strings.newPasswordLabel),
                ),
                const SizedBox(height: 14),
                FilledButton(
                  onPressed: controller.busy
                      ? null
                      : () => controller.completeRecovery(
                            requestId: _recoveryReqIdController.text,
                            token: _recoveryTokenController.text,
                            newPassword: _recoveryPasswordController.text,
                          ),
                  child: Text(strings.completeRecoveryButton),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
