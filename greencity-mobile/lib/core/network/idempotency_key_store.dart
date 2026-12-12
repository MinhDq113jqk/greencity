import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:uuid/uuid.dart';

class IdempotencyKeyStore {
  IdempotencyKeyStore({Uuid? uuid}) : _uuid = uuid ?? const Uuid();

  final Uuid _uuid;
  final Map<String, _TrackedKey> _keys = <String, _TrackedKey>{};

  String keyFor({
    required String operation,
    required Object payload,
  }) {
    final digest = sha256.convert(utf8.encode(jsonEncode(payload))).toString();
    final existing = _keys[operation];
    if (existing != null && existing.fingerprint == digest) {
      return existing.key;
    }
    final fresh = '$operation-${_uuid.v4()}';
    _keys[operation] = _TrackedKey(fingerprint: digest, key: fresh);
    return fresh;
  }

  void clearOperation(String operation) {
    _keys.remove(operation);
  }

  void clearAll() {
    _keys.clear();
  }
}

class _TrackedKey {
  const _TrackedKey({
    required this.fingerprint,
    required this.key,
  });

  final String fingerprint;
  final String key;
}
