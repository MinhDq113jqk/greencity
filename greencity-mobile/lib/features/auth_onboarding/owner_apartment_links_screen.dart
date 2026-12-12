import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../app/theme/app_theme.dart';
import '../../core/auth/session_controller.dart';
import '../../core/i18n/app_strings.dart';
import '../../core/storage/local_stores.dart';
import '../../core/theme/brand_assets.dart';
import '../../core/widgets/brand_widgets.dart';
import '../../core/widgets/status_widgets.dart';
import 'onboarding_controller.dart';

class OwnerApartmentLinksScreen extends StatefulWidget {
  const OwnerApartmentLinksScreen({super.key});

  @override
  State<OwnerApartmentLinksScreen> createState() =>
      _OwnerApartmentLinksScreenState();
}

class _OwnerApartmentLinksScreenState extends State<OwnerApartmentLinksScreen> {
  final _siteController = TextEditingController();
  final _buildingController = TextEditingController();
  final _unitController = TextEditingController();
  String _relationship = 'family_member';
  String _residency = 'TEMPORARY';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      final unit = context.read<SessionController>().activeUnit;
      if (unit != null && unit.isOwner) {
        unawaited(
          context.read<OnboardingController>().loadOwnerRequests(unit.unitId),
        );
      }
    });
  }

  @override
  void dispose() {
    _siteController.dispose();
    _buildingController.dispose();
    _unitController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<SessionController>();
    final controller = context.watch<OnboardingController>();
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final theme = Theme.of(context);
    final brand = BrandPalette.of(context);
    final unit = session.activeUnit;
    final isOwner = unit?.isOwner ?? false;

    return SecureScreenScope(
      child: Scaffold(
        appBar: AppBar(title: Text(strings.ownerApartmentLinksTitle)),
        body: SafeArea(
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: <Widget>[
              if (controller.lastError != null) ...<Widget>[
                ErrorBannerWithCorrelation(
                  error: controller.lastError!,
                  strings: strings,
                  onDismiss: controller.clearFeedback,
                ),
                const SizedBox(height: 12),
              ],
              if (controller.successMessage != null) ...<Widget>[
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: theme.colorScheme.secondaryContainer,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(controller.successMessage!),
                ),
                const SizedBox(height: 12),
              ],
              if (unit != null && isOwner) ...<Widget>[
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: <Widget>[
                        SectionHeaderRow(
                          icon: Icons.link_rounded,
                          title: '${strings.activeUnitLabel}: ${unit.displayLabel}',
                          tint: brand.canopy,
                        ),
                        const SizedBox(height: 12),
                        FilledButton.icon(
                          onPressed: controller.busy
                              ? null
                              : () {
                                  BrandHaptics.light();
                                  unawaited(
                                    controller.issueOwnerApartmentLink(unit.unitId),
                                  );
                                },
                          icon: const Icon(Icons.link),
                          label: Text(strings.generateApartmentLinkButton),
                        ),
                        if (controller.issuedLink != null) ...<Widget>[
                          const SizedBox(height: 12),
                          Container(
                            padding: const EdgeInsets.all(12),
                            decoration: BoxDecoration(
                              color: brand.surfaceSoft,
                              borderRadius: BorderRadius.circular(12),
                              border: Border.all(color: brand.cardBorder),
                            ),
                            child: SelectableText(controller.issuedLink!.shareUrl),
                          ),
                          const SizedBox(height: 8),
                          OutlinedButton.icon(
                            onPressed: () {
                              BrandHaptics.light();
                              Clipboard.setData(
                                ClipboardData(text: controller.issuedLink!.shareUrl),
                              );
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(content: Text(strings.copiedNotice)),
                              );
                            },
                            icon: const Icon(Icons.copy),
                            label: Text(strings.copyLinkButton),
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
                          icon: Icons.how_to_reg_outlined,
                          title: strings.ownerPendingLinksTitle,
                          tint: brand.riverBlue,
                        ),
                        const SizedBox(height: 10),
                        if (controller.ownerRequests.isEmpty)
                          IllustratedEmptyState(
                            imageAsset: BrandAssets.emptyRequests,
                            message: strings.isEnglish
                                ? 'No pending resident link requests'
                                : 'Chưa có yêu cầu liên kết cư dân chờ duyệt',
                            imageSize: 112,
                          )
                        else
                          for (final req in controller.ownerRequests)
                            Container(
                              margin: const EdgeInsets.only(bottom: 8),
                              padding: const EdgeInsets.all(12),
                              decoration: BoxDecoration(
                                color: brand.surfaceSoft,
                                borderRadius: BorderRadius.circular(14),
                                border: Border.all(color: brand.cardBorder),
                              ),
                              child: Row(
                                children: <Widget>[
                                  FeatureIconBadge(
                                    icon: Icons.person_outline_rounded,
                                    tint: brand.riverBlue,
                                    size: 38,
                                    iconSize: 19,
                                    borderRadius: 10,
                                  ),
                                  const SizedBox(width: 10),
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: <Widget>[
                                        Text(
                                          req.fullName,
                                          style: theme.textTheme.titleSmall
                                              ?.copyWith(
                                            fontWeight: FontWeight.w700,
                                          ),
                                        ),
                                        Text(
                                          strings.relationshipLabel(
                                            req.relationshipType,
                                          ),
                                          style: theme.textTheme.bodySmall
                                              ?.copyWith(
                                            color: theme.colorScheme
                                                .onSurfaceVariant,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                  if (req.ownerConfirmed)
                                    StatusPill(
                                      label: strings.ownerConfirmedBadge,
                                      tone: BrandStatusTone.emerald,
                                      icon: Icons.verified_outlined,
                                      compact: true,
                                    )
                                  else
                                    FilledButton(
                                      onPressed: controller.busy
                                          ? null
                                          : () {
                                              BrandHaptics.light();
                                              unawaited(
                                                controller.confirmOwnerRequest(
                                                  registrationId: req.id,
                                                  unitId: unit.unitId,
                                                ),
                                              );
                                            },
                                      child: Text(strings.ownerConfirmButton),
                                    ),
                                ],
                              ),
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
                      SectionHeaderRow(
                        icon: Icons.add_home_outlined,
                        title: strings.linkAnotherUnitTitle,
                        tint: brand.violetAccent,
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: _siteController,
                        decoration: InputDecoration(labelText: strings.siteCodeLabel),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: _buildingController,
                        decoration:
                            InputDecoration(labelText: strings.buildingCodeLabel),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: _unitController,
                        decoration:
                            InputDecoration(labelText: strings.unitNumberLabel),
                      ),
                      const SizedBox(height: 10),
                      DropdownButtonFormField<String>(
                        initialValue: _relationship,
                        decoration: InputDecoration(
                          labelText: strings.relationshipTypeLabel,
                        ),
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
                            setState(() => _relationship = value);
                          }
                        },
                      ),
                      const SizedBox(height: 10),
                      DropdownButtonFormField<String>(
                        initialValue: _residency,
                        decoration: InputDecoration(
                          labelText: strings.residencyTypeLabel,
                        ),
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
                            setState(() => _residency = value);
                          }
                        },
                      ),
                      const SizedBox(height: 14),
                      OutlinedButton(
                        onPressed: controller.busy
                            ? null
                            : () {
                                BrandHaptics.light();
                                unawaited(
                                  controller.submitExistingResidentLink(
                                    siteCode: _siteController.text,
                                    buildingCode: _buildingController.text,
                                    unitNumber: _unitController.text,
                                    relationshipType: _relationship,
                                    residencyType: _residency,
                                  ),
                                );
                              },
                        child: Text(strings.sendButton),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
