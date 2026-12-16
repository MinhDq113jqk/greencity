import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';

const parkingPath = '/portal/control/visitor-parking';
const vehicleTypes = {
  'CAR': 'Ô tô',
  'MOTORBIKE': 'Xe máy',
  'BICYCLE': 'Xe đạp',
};

String feeText(int amount) {
  final value = amount.toString().replaceAllMapped(
    RegExp(r'(\d)(?=(\d{3})+$)'),
    (m) => '${m[1]}.',
  );
  return '$value đồng';
}

Future<List<Json>> parkingLots(OpsSession session) async {
  final result = await session.api.getJson(
    '/portal/resources',
    queryParameters: {'kind': 'PARKING'},
  );
  return rows(result['items'])
      .where((item) => item['kind'] == 'PARKING')
      .toList();
}

String parkingOperation(String plate) => sha256
    .convert(
      utf8.encode(
        '$parkingPath:${plate.toUpperCase().replaceAll(RegExp(r'[^A-Z0-9]'), '')}',
      ),
    )
    .toString()
    .substring(0, 28);

Future<Json> enterParking(OpsSession s, String plate, Json request) =>
    s.command(
      parkingPath,
      {
        'resource_id': request['resource_id'],
        'vehicle_type': request['vehicle_type'],
        'plate': plate.trim().toUpperCase(),
        'rate_vnd': request['rate_vnd'],
        'entered_at': 'SERVER_NOW',
      },
      keyed: true,
      operation: parkingOperation(plate),
    );

Future<Json> updateVisit(
  OpsSession s,
  Json visit,
  String action, {
  String? reference,
}) {
  final reason = switch (action) {
    'EXIT' => 'Ghi nhận xe vãng lai ra khỏi bãi.',
    'RECEIPT' => 'Ghi nhận chứng từ thu phí gửi xe.',
    'RECONCILE' => 'Đã đối chiếu lượt gửi xe và phí phải thu.',
    _ => throw ArgumentError.value(action),
  };
  return s.command('$parkingPath/${visit['id']}/actions', {
    'action': action,
    'expected_version': visit['version'],
    'reason': reason,
    'data': {
      if (action == 'EXIT') 'exited_at': 'SERVER_NOW',
      if (action == 'RECEIPT') 'reference': reference!.trim(),
    },
  }, keyed: true);
}

class ParkingEntry extends StatefulWidget {
  const ParkingEntry(this.plate, this.lots, {super.key});
  final String plate;
  final List<Json> lots;
  @override
  State<ParkingEntry> createState() => _ParkingEntryState();
}

class _ParkingEntryState extends State<ParkingEntry> {
  late String? lot = widget.lots.length == 1 ? widget.lots.single['id'] : null;
  String? type;
  int? rate;
  @override
  Widget build(BuildContext context) => AlertDialog(
    scrollable: true,
    title: const Text('Ghi xe vào bãi'),
    content: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(widget.plate, style: heading),
        const SizedBox(height: 18),
        DropdownButtonFormField<String>(
          decoration: const InputDecoration(labelText: 'Bãi xe'),
          isExpanded: true,
          initialValue: lot,
          items: [
            for (final row in widget.lots)
              DropdownMenuItem(
                value: row['id'] as String,
                child: Text(row['name'], overflow: TextOverflow.ellipsis),
              ),
          ],
          onChanged: (v) => setState(() => lot = v),
        ),
        const SizedBox(height: 14),
        DropdownButtonFormField<String>(
          decoration: const InputDecoration(labelText: 'Loại xe'),
          isExpanded: true,
          items: [
            for (final entry in vehicleTypes.entries)
              DropdownMenuItem(value: entry.key, child: Text(entry.value)),
          ],
          onChanged: (v) => setState(() => type = v),
        ),
        const SizedBox(height: 14),
        TextField(
          decoration: const InputDecoration(
            labelText: 'Phí mỗi giờ (đồng)',
            counterText: '',
          ),
          keyboardType: TextInputType.number,
          maxLength: 10,
          inputFormatters: [FilteringTextInputFormatter.digitsOnly],
          onChanged: (value) => setState(() => rate = int.tryParse(value)),
        ),
        if (rate != null) ...[
          const SizedBox(height: 10),
          Text(
            rate == 0 ? 'Miễn phí gửi xe' : '${feeText(rate!)} mỗi giờ',
            style: title,
          ),
        ],
      ],
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Quay lại'),
      ),
      FilledButton(
        onPressed: lot == null || rate == null || type == null
            ? null
            : () => Navigator.pop(context, <String, dynamic>{
                'resource_id': lot,
                'vehicle_type': type,
                'rate_vnd': rate,
              }),
        child: const Text('Xác nhận xe vào'),
      ),
    ],
  );
}

class VisitPanel extends StatelessWidget {
  const VisitPanel(this.visit, this.lot, this.onUpdate, {super.key});
  final Json visit;
  final String? lot;
  final Future<void> Function(String action, String? reference) onUpdate;

  @override
  Widget build(BuildContext context) {
    final status = visit['status'];
    final fee = visit['fee_vnd'] as int?;
    final plate = textOf(visit['plate']);
    final action = switch (status) {
      'ENTERED' => 'EXIT',
      'EXITED' when fee != null && fee > 0 => 'RECEIPT',
      'PAID' ||
      'EXITED' when fee != null && visit['paid_vnd'] == fee => 'RECONCILE',
      _ => null,
    };
    final button = switch (action) {
      'EXIT' => 'Ghi xe ra',
      'RECEIPT' => 'Ghi chứng từ thu',
      _ => 'Đối chiếu lượt gửi',
    };
    final scheme = Theme.of(context).colorScheme;
    final accent = switch (status) {
      'ENTERED' => amber,
      'EXITED' => sky,
      'PAID' || 'RECONCILED' => scheme.primary,
      _ => null,
    };
    final tone = switch (status) {
      'ENTERED' => LabelTone.warning,
      'EXITED' => LabelTone.info,
      'PAID' || 'RECONCILED' => LabelTone.normal,
      _ => LabelTone.neutral,
    };
    return Panel(
      accent: accent,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: 10,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(plate, style: heading),
              Label(statusText(status), tone: tone),
            ],
          ),
          const SizedBox(height: 8),
          MetaRow(
            Icons.local_parking_rounded,
            [
              ?lot,
              vehicleTypes[visit['vehicle_type']] ?? 'Xe vãng lai',
            ].join(' · '),
            color: scheme.onSurface,
            style: title,
            top: 0,
          ),
          MetaRow(
            Icons.login_rounded,
            'Vào lúc ${clockText(visit['entered_at'], date: true)}',
          ),
          if (visit['exited_at'] != null)
            MetaRow(
              Icons.logout_rounded,
              'Ra lúc ${clockText(visit['exited_at'], date: true)}',
            ),
          if (status == 'ENTERED' && visit['rate_vnd'] is int)
            MetaRow(
              Icons.payments_outlined,
              '${feeText(visit['rate_vnd'])} mỗi giờ',
            )
          else if (fee != null)
            MetaRow(
              Icons.payments_outlined,
              'Phí gửi xe · ${feeText(fee)}',
              color: scheme.onSurface,
              style: title,
            ),
          if (visit['receipt_reference'] != null)
            MetaRow(
              Icons.receipt_outlined,
              'Chứng từ · ${visit['receipt_reference']}',
            ),
          if (action != null &&
              visit['version'] is int &&
              visit['id'] != null) ...[
            const SizedBox(height: 14),
            Act(button, () async {
              String? reference;
              if (action == 'RECEIPT') {
                reference = await askText(
                  context,
                  'Mã chứng từ thu',
                  'Tiếp tục',
                  max: 150,
                );
                if (reference == null || !context.mounted) return;
              }
              final notice = [
                ?lot,
                'Vào lúc ${clockText(visit['entered_at'], date: true)}',
                if (action != 'EXIT') 'Phí gửi xe · ${feeText(fee!)}',
                if (reference != null) 'Mã chứng từ · $reference',
                if (visit['receipt_reference'] != null)
                  'Chứng từ · ${visit['receipt_reference']}',
              ].join('\n');
              if (await confirm(
                    context,
                    '$button cho xe $plate?',
                    button,
                    notice: notice,
                  ) &&
                  context.mounted) {
                await onUpdate(action, reference);
              }
            }),
          ],
        ],
      ),
    );
  }
}
