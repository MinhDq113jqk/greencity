import 'dart:convert';

class SseFrame {
  const SseFrame({
    required this.event,
    required this.data,
    required this.rawData,
  });

  final String event;
  final Object? data;
  final String rawData;
}

class SseParser {
  String _buffer = '';

  List<SseFrame> addChunk(String chunk) {
    _buffer += chunk.replaceAll('\r\n', '\n');
    final frames = <SseFrame>[];
    while (true) {
      final boundary = _buffer.indexOf('\n\n');
      if (boundary == -1) {
        break;
      }
      final rawBlock = _buffer.substring(0, boundary);
      _buffer = _buffer.substring(boundary + 2);
      if (rawBlock.trim().isEmpty) {
        continue;
      }
      var eventName = 'message';
      final dataLines = <String>[];
      for (final line in rawBlock.split('\n')) {
        if (line.isEmpty || line.startsWith(':')) {
          continue;
        }
        if (line.startsWith('event:')) {
          final parsed = line.substring(6).trim();
          eventName = parsed.isEmpty ? 'message' : parsed;
        } else if (line.startsWith('data:')) {
          var value = line.substring(5);
          if (value.startsWith(' ')) {
            value = value.substring(1);
          }
          dataLines.add(value);
        }
      }
      if (dataLines.isEmpty) {
        continue;
      }
      final rawData = dataLines.join('\n');
      Object? parsedData = rawData;
      try {
        parsedData = jsonDecode(rawData);
      } catch (_) {
        parsedData = rawData;
      }
      frames.add(
        SseFrame(event: eventName, data: parsedData, rawData: rawData),
      );
    }
    return frames;
  }

  void reset() {
    _buffer = '';
  }
}
