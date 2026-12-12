class InvalidAudioSdpException implements Exception {
  const InvalidAudioSdpException(this.message);

  final String message;

  @override
  String toString() => 'InvalidAudioSdpException: $message';
}

class AudioSdpSanitizer {
  static const int maxSdpLength = 24000;

  static String sanitizeAndValidate(String rawSdp) {
    if (rawSdp.contains('\u0000')) {
      throw const InvalidAudioSdpException(
        'Mô tả SDP không được chứa ký tự NUL.',
      );
    }
    final normalized = rawSdp.replaceAll('\r\n', '\n').replaceAll('\r', '\n');
    final lines = normalized.split('\n');
    final sessionLines = <String>[];
    final audioLines = <String>[];
    String? currentMedia;
    String? audioMid;

    for (final line in lines) {
      if (line.isEmpty) {
        continue;
      }
      if (line.startsWith('m=')) {
        if (line.startsWith('m=audio ') && audioLines.isEmpty) {
          currentMedia = 'audio';
          audioLines.add(line);
        } else {
          currentMedia = 'other';
        }
        continue;
      }
      if (currentMedia == null) {
        sessionLines.add(line);
      } else if (currentMedia == 'audio') {
        audioLines.add(line);
        if (line.startsWith('a=mid:')) {
          audioMid = line.substring(6).trim();
        }
      }
    }

    final rewrittenSession = sessionLines.map((line) {
      if (line.startsWith('a=group:BUNDLE ') &&
          audioMid != null &&
          audioMid.isNotEmpty) {
        return 'a=group:BUNDLE $audioMid';
      }
      return line;
    }).toList(growable: false);

    final filtered = <String>[...rewrittenSession, ...audioLines];
    final result = '${filtered.join('\r\n')}\r\n';
    validate(result);
    return result;
  }

  static void validate(String sdp) {
    if (sdp.length > maxSdpLength) {
      throw const InvalidAudioSdpException(
        'Mô tả SDP vượt quá giới hạn 24.000 ký tự.',
      );
    }
    if (sdp.contains('\u0000')) {
      throw const InvalidAudioSdpException(
        'Mô tả SDP chứa ký tự không hợp lệ.',
      );
    }
    final lines = sdp.replaceAll('\r\n', '\n').split('\n');
    if (lines.isEmpty || lines.first != 'v=0') {
      throw const InvalidAudioSdpException(
        'Mô tả SDP phải bắt đầu bằng v=0.',
      );
    }
    final mediaLines =
        lines.where((line) => line.startsWith('m=')).toList(growable: false);
    if (mediaLines.length != 1 || !mediaLines.first.startsWith('m=audio ')) {
      throw const InvalidAudioSdpException(
        'Mô tả SDP chỉ được phép chứa đúng một dòng âm thanh m=audio.',
      );
    }
    final hasFingerprint =
        lines.any((line) => line.startsWith('a=fingerprint:'));
    if (!hasFingerprint) {
      throw const InvalidAudioSdpException(
        'Mô tả SDP thiếu chữ ký xác thực DTLS a=fingerprint:.',
      );
    }
  }
}
