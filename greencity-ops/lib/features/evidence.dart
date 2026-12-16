import 'dart:typed_data';

import 'package:greencity_core/network/api_error.dart';
import 'package:material_ui/material_ui.dart';

import '../app/session.dart';
import '../app/ui.dart';

const phaseNames = {
  'BEFORE': 'Trước xử lý',
  'AFTER': 'Sau xử lý',
  'GENERAL': 'Ảnh bổ sung',
};

Future<void> snap(
  BuildContext context,
  OpsSession s,
  String kind,
  String id,
  String label, {
  String? stage,
}) async {
  final queue = FieldQueue(s);
  final bytes = await s.vault.capture();
  if (bytes == null || !context.mounted) return;
  s.check(queue.revision);
  final image = ResizeImage(MemoryImage(bytes), width: 800);
  try {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(phaseNames[stage] ?? 'Kiểm tra ảnh'),
        content: Image(image: image, fit: BoxFit.contain),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('Bỏ ảnh'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text('Gửi ảnh'),
          ),
        ],
      ),
    );
    if (ok != true) return;
  } finally {
    await image.evict();
  }
  final photo = await queue.add(bytes, kind, id, label, stage);
  try {
    await queue.send(photo);
  } catch (e) {
    if (context.mounted) {
      tell(context, 'Đã lưu ảnh trên thiết bị. ${failure(e)}');
    }
    return;
  }
  if (context.mounted) tell(context, 'Đã gửi ảnh.');
}

Future<void> showPhoto(
  BuildContext context,
  OpsSession s,
  String path, {
  String? attachment,
}) async {
  final current = s.revision;
  Future<Uint8List> load() async {
    if (attachment == null) return s.api.getBinary(path);
    final data = await s.api.getJson('/attachments/$attachment/signed-link');
    final token = Uri.parse(data['url']).queryParameters['signed_token'];
    if (token == null || token.isEmpty) {
      throw const ApiError(message: 'Liên kết xem ảnh đã hết hạn.');
    }
    s.check(current);
    return s.api.getBinary(
      '/attachments/$attachment/content',
      queryParameters: {'signed_token': token},
    );
  }

  Uint8List bytes;
  try {
    bytes = await load();
  } on ApiError catch (e) {
    if (attachment == null || !{403, 404, 410}.contains(e.status)) rethrow;
    s.check(current);
    bytes = await load();
  }
  s.check(current);
  if (!context.mounted) return;
  final image = MemoryImage(bytes);
  try {
    await showDialog<void>(
      context: context,
      builder: (c) => Dialog.fullscreen(
        backgroundColor: Colors.black,
        child: SafeArea(
          child: Stack(
            children: [
              Positioned.fill(
                child: InteractiveViewer(
                  maxScale: 6,
                  child: Image(image: image),
                ),
              ),
              Align(
                alignment: Alignment.topRight,
                child: IconButton.filled(
                  tooltip: 'Đóng ảnh',
                  onPressed: () => Navigator.pop(c),
                  icon: const Icon(Icons.close),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  } finally {
    await image.evict();
  }
}
