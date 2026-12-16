import 'dart:async';
import 'dart:io';

import 'package:flutter/painting.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';

abstract class KeyValueStore {
  Future<void> write(String key, String value);
  Future<String?> read(String key);
  Future<void> delete(String key);
  Future<void> clear();
}

class InMemoryKeyValueStore implements KeyValueStore {
  final Map<String, String> _values = <String, String>{};

  @override
  Future<void> write(String key, String value) async {
    _values[key] = value;
  }

  @override
  Future<String?> read(String key) async => _values[key];

  @override
  Future<void> delete(String key) async {
    _values.remove(key);
  }

  @override
  Future<void> clear() async {
    _values.clear();
  }
}

class AndroidKeystoreStorage implements KeyValueStore {
  static const MethodChannel _channel =
      MethodChannel('vn.greencity.resident/secure_storage');

  @override
  Future<void> write(String key, String value) async {
    await _channel.invokeMethod<void>('write', <String, Object>{
      'key': key,
      'value': value,
    });
  }

  @override
  Future<String?> read(String key) async {
    return _channel.invokeMethod<String>('read', <String, Object>{
      'key': key,
    });
  }

  @override
  Future<void> delete(String key) async {
    await _channel.invokeMethod<void>('delete', <String, Object>{
      'key': key,
    });
  }

  @override
  Future<void> clear() async {
    await _channel.invokeMethod<void>('clear');
  }
}

abstract class DevicePlatformBridge {
  Future<void> setSecureScreen(bool enabled);
  Future<String?> getInitialDeepLink();
  Stream<String> get deepLinkStream;
  Future<bool> openFileWithProvider(String filePath, String mimeType);
  Future<PickedBinaryFile?> pickImage({int maxBytes = 10 * 1024 * 1024});
  Future<PickedBinaryFile?> pickDocument({int maxBytes = 10 * 1024 * 1024});
  Future<bool> saveAndOpenPrivateDownload({
    required String fileName,
    required String mimeType,
    required Uint8List bytes,
  });
  Future<bool> requestNotificationPermission();
  Future<void> showSystemNotification({
    required String title,
    required String body,
    String? tag,
  });
}

class PickedBinaryFile {
  const PickedBinaryFile({
    required this.fileName,
    required this.mimeType,
    required this.bytes,
  });

  final String fileName;
  final String mimeType;
  final Uint8List bytes;
}

class PickedFileTooLargeException implements Exception {
  const PickedFileTooLargeException(this.maxBytes);

  final int maxBytes;
}

class AndroidDevicePlatformBridge implements DevicePlatformBridge {
  static const MethodChannel _methodChannel =
      MethodChannel('vn.greencity.resident/device_platform');
  static const EventChannel _deepLinkChannel =
      EventChannel('vn.greencity.resident/deep_links');

  @override
  Future<void> setSecureScreen(bool enabled) async {
    try {
      await _methodChannel.invokeMethod<void>(
        'setSecureScreen',
        <String, Object>{'enabled': enabled},
      );
    } on MissingPluginException {
      return;
    }
  }

  @override
  Future<String?> getInitialDeepLink() async {
    try {
      return await _methodChannel.invokeMethod<String>('getInitialDeepLink');
    } on MissingPluginException {
      return null;
    }
  }

  @override
  Stream<String> get deepLinkStream => _deepLinkChannel
      .receiveBroadcastStream()
      .where((event) => event is String && event.isNotEmpty)
      .cast<String>();

  @override
  Future<bool> openFileWithProvider(String filePath, String mimeType) async {
    try {
      final opened = await _methodChannel.invokeMethod<bool>(
        'openFileWithProvider',
        <String, Object>{
          'filePath': filePath,
          'mimeType': mimeType,
        },
      );
      return opened ?? false;
    } on MissingPluginException {
      return false;
    }
  }

  @override
  Future<PickedBinaryFile?> pickImage({int maxBytes = 10 * 1024 * 1024}) async {
    try {
      final result = await _methodChannel.invokeMapMethod<String, dynamic>(
        'pickImage',
        <String, Object>{'maxBytes': maxBytes},
      );
      if (result == null) {
        return null;
      }
      final bytes = result['bytes'];
      final fileName = result['fileName'];
      final mimeType = result['mimeType'];
      if (bytes is Uint8List && fileName is String && mimeType is String) {
        return PickedBinaryFile(
          fileName: fileName,
          mimeType: mimeType,
          bytes: bytes,
        );
      }
      return null;
    } on PlatformException catch (error) {
      if (error.code == 'FILE_TOO_LARGE') {
        throw PickedFileTooLargeException(maxBytes);
      }
      return null;
    } on MissingPluginException {
      return null;
    }
  }

  @override
  Future<PickedBinaryFile?> pickDocument({int maxBytes = 10 * 1024 * 1024}) async {
    try {
      final result = await _methodChannel.invokeMapMethod<String, dynamic>(
        'pickDocument',
        <String, Object>{'maxBytes': maxBytes},
      );
      if (result == null) {
        return null;
      }
      final bytes = result['bytes'];
      final fileName = result['fileName'];
      final mimeType = result['mimeType'];
      if (bytes is Uint8List && fileName is String && mimeType is String) {
        return PickedBinaryFile(
          fileName: fileName,
          mimeType: mimeType,
          bytes: bytes,
        );
      }
      return null;
    } on PlatformException catch (error) {
      if (error.code == 'FILE_TOO_LARGE') {
        throw PickedFileTooLargeException(maxBytes);
      }
      return null;
    } on MissingPluginException {
      return null;
    }
  }

  @override
  Future<bool> saveAndOpenPrivateDownload({
    required String fileName,
    required String mimeType,
    required Uint8List bytes,
  }) async {
    final safeName = fileName
        .replaceAll(RegExp(r'[^A-Za-z0-9._-]'), '_')
        .replaceAll(RegExp(r'^\.+'), '');
    final finalName = safeName.isEmpty ? 'document.bin' : safeName;
    final cacheDirectory = await getTemporaryDirectory();
    final downloadsDir = Directory(
      '${cacheDirectory.path}${Platform.pathSeparator}downloads',
    );
    if (!await downloadsDir.exists()) {
      await downloadsDir.create(recursive: true);
    }
    final target = File('${downloadsDir.path}${Platform.pathSeparator}$finalName');
    await target.writeAsBytes(bytes, flush: true);
    return openFileWithProvider(target.path, mimeType);
  }

  @override
  Future<bool> requestNotificationPermission() async {
    try {
      final granted = await _methodChannel.invokeMethod<bool>(
        'requestNotificationPermission',
      );
      return granted ?? false;
    } on MissingPluginException {
      return false;
    } on PlatformException {
      return false;
    }
  }

  @override
  Future<void> showSystemNotification({
    required String title,
    required String body,
    String? tag,
  }) async {
    try {
      await _methodChannel.invokeMethod<void>(
        'showSystemNotification',
        <String, Object?>{
          'title': title,
          'body': body,
          'tag': tag,
        },
      );
    } on MissingPluginException {
      return;
    } on PlatformException {
      return;
    }
  }
}

class NoopDevicePlatformBridge implements DevicePlatformBridge {
  NoopDevicePlatformBridge({
    this.nextPickedImage,
    this.nextPickedDocument,
  });

  bool secureScreenEnabled = false;
  PickedBinaryFile? nextPickedImage;
  PickedBinaryFile? nextPickedDocument;
  final List<String> openedDownloads = <String>[];
  int notificationPermissionRequests = 0;
  final List<({String title, String body, String? tag})> postedNotifications =
      <({String title, String body, String? tag})>[];
  final StreamController<String> _links = StreamController<String>.broadcast();

  @override
  Future<void> setSecureScreen(bool enabled) async {
    secureScreenEnabled = enabled;
  }

  @override
  Future<String?> getInitialDeepLink() async => null;

  @override
  Stream<String> get deepLinkStream => _links.stream;

  @override
  Future<bool> openFileWithProvider(String filePath, String mimeType) async {
    openedDownloads.add('$filePath|$mimeType');
    return true;
  }

  @override
  Future<PickedBinaryFile?> pickImage({int maxBytes = 10 * 1024 * 1024}) async {
    final file = nextPickedImage;
    if (file != null && file.bytes.length > maxBytes) {
      throw PickedFileTooLargeException(maxBytes);
    }
    return file;
  }

  @override
  Future<PickedBinaryFile?> pickDocument({int maxBytes = 10 * 1024 * 1024}) async {
    final file = nextPickedDocument;
    if (file != null && file.bytes.length > maxBytes) {
      throw PickedFileTooLargeException(maxBytes);
    }
    return file;
  }

  @override
  Future<bool> saveAndOpenPrivateDownload({
    required String fileName,
    required String mimeType,
    required Uint8List bytes,
  }) async {
    openedDownloads.add('$fileName|$mimeType|${bytes.length}');
    return true;
  }

  @override
  Future<bool> requestNotificationPermission() async {
    notificationPermissionRequests += 1;
    return true;
  }

  @override
  Future<void> showSystemNotification({
    required String title,
    required String body,
    String? tag,
  }) async {
    postedNotifications.add((title: title, body: body, tag: tag));
  }
}

class PrivateCacheCleaner {
  Future<void> clearAll() async {
    try {
      PaintingBinding.instance.imageCache.clear();
      PaintingBinding.instance.imageCache.clearLiveImages();
    } catch (_) {}
    try {
      final cacheDirectory = await getTemporaryDirectory();
      final downloadsDir = Directory('${cacheDirectory.path}${Platform.pathSeparator}downloads');
      if (await downloadsDir.exists()) {
        await downloadsDir.delete(recursive: true);
      }
    } catch (_) {}
  }
}

class NoopPrivateCacheCleaner extends PrivateCacheCleaner {
  int clearCount = 0;

  @override
  Future<void> clearAll() async {
    clearCount += 1;
  }
}
