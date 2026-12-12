import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/i18n/app_strings.dart';
import '../../core/storage/local_stores.dart';
import 'translation_controller.dart';

class RecordTranslationStrip extends StatelessWidget {
  const RecordTranslationStrip({
    super.key,
    required this.resourceType,
    required this.resourceId,
    this.unitId,
  });

  final String resourceType;
  final String resourceId;
  final String? unitId;

  @override
  Widget build(BuildContext context) {
    final translation = context.watch<TranslationController>();
    if (!translation.enabled) {
      return const SizedBox.shrink();
    }
    final prefs = context.watch<DisplayPreferencesController>();
    final strings = AppStrings(prefs.language);
    final loading = translation.isLoadingRecord(resourceType, resourceId);
    final cached = translation.cachedRecord(resourceType, resourceId);
    final showing = translation.isShowingTranslated(resourceType, resourceId);
    final theme = Theme.of(context);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        TextButton.icon(
          onPressed: loading
              ? null
              : () => translation.toggleOrTranslateRecord(
                    resourceType: resourceType,
                    resourceId: resourceId,
                    unitId: unitId,
                  ),
          icon: loading
              ? const SizedBox(
                  width: 14,
                  height: 14,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : const Icon(Icons.translate, size: 16),
          label: Text(
            cached == null
                ? strings.translateRecordButton
                : showing
                    ? strings.showOriginalButton
                    : strings.showTranslationButton,
          ),
        ),
        if (showing && cached != null && cached.fields.isNotEmpty)
          Container(
            width: double.infinity,
            margin: const EdgeInsets.only(bottom: 8),
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: theme.colorScheme.surfaceContainerHighest,
              borderRadius: BorderRadius.circular(10),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                ...cached.fields.entries.map(
                  (entry) => Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text(entry.value),
                  ),
                ),
                if (cached.disclaimer.isNotEmpty)
                  Text(
                    cached.disclaimer,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
              ],
            ),
          ),
      ],
    );
  }
}
