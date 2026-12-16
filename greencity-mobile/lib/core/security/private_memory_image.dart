import 'dart:async';
import 'dart:collection';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../network/api_client.dart';

class PrivateImageMemoryVault {
  PrivateImageMemoryVault({this.maxEntries = 32});

  final int maxEntries;
  final LinkedHashMap<String, Uint8List> _entries =
      LinkedHashMap<String, Uint8List>();

  Uint8List? get(String key) {
    final existing = _entries.remove(key);
    if (existing != null) {
      _entries[key] = existing;
    }
    return existing;
  }

  void put(String key, Uint8List bytes) {
    _entries.remove(key);
    _entries[key] = bytes;
    while (_entries.length > maxEntries) {
      _entries.remove(_entries.keys.first);
    }
  }

  void clear() {
    _entries.clear();
  }

  int get length => _entries.length;
}

class PrivateMemoryImage extends StatefulWidget {
  const PrivateMemoryImage({
    super.key,
    this.cacheInVault = true,
    required this.apiPath,
    required this.scopeKey,
    this.queryParameters,
    this.semanticLabel,
    this.aspectRatio = 16 / 9,
    this.width,
    this.height,
    this.fit = BoxFit.cover,
    this.borderRadius = 12,
  });

  final bool cacheInVault;
  final String apiPath;
  final String scopeKey;
  final Map<String, String?>? queryParameters;
  final String? semanticLabel;
  final double aspectRatio;
  final double? width;
  final double? height;
  final BoxFit fit;
  final double borderRadius;

  @override
  State<PrivateMemoryImage> createState() => _PrivateMemoryImageState();
}

class _PrivateMemoryImageState extends State<PrivateMemoryImage> {
  Uint8List? _bytes;
  bool _loading = true;
  bool _failed = false;

  String get _cacheKey => '${widget.scopeKey}|${widget.apiPath}|${widget.queryParameters}';

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void didUpdateWidget(covariant PrivateMemoryImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.cacheInVault != widget.cacheInVault ||
        oldWidget.apiPath != widget.apiPath ||
        oldWidget.scopeKey != widget.scopeKey ||
        oldWidget.queryParameters.toString() != widget.queryParameters.toString()) {
      unawaited(_load());
    }
  }

  Future<void> _load() async {
    final vault = context.read<PrivateImageMemoryVault>();
    final cached = widget.cacheInVault ? vault.get(_cacheKey) : null;
    if (cached != null) {
      if (mounted) {
        setState(() {
          _bytes = cached;
          _loading = false;
          _failed = false;
        });
      }
      return;
    }

    if (mounted) {
      setState(() {
        _bytes = null;
        _loading = true;
        _failed = false;
      });
    }

    final apiClient = context.read<GreenCityApiClient>();
    final capturedKey = _cacheKey;
    try {
      final data = await apiClient.getBinary(
        widget.apiPath,
        queryParameters: widget.queryParameters,
      );
      if (!mounted || capturedKey != _cacheKey) {
        return;
      }
      if (widget.cacheInVault) vault.put(capturedKey, data);
      setState(() {
        _bytes = data;
        _loading = false;
        _failed = false;
      });
    } on ScopeCancelledException {
      return;
    } catch (_) {
      if (!mounted || capturedKey != _cacheKey) {
        return;
      }
      setState(() {
        _bytes = null;
        _loading = false;
        _failed = true;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final Widget inner;
    if (_bytes != null) {
      inner = Image.memory(
        _bytes!,
        fit: widget.fit,
        gaplessPlayback: false,
        semanticLabel: widget.semanticLabel,
        errorBuilder: (_, _, _) => _fallbackPlaceholder(theme),
      );
    } else if (_loading) {
      inner = Container(
        color: theme.colorScheme.surfaceContainerHighest,
        child: const Center(
          child: SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
        ),
      );
    } else if (_failed) {
      inner = _fallbackPlaceholder(theme);
    } else {
      inner = _fallbackPlaceholder(theme);
    }

    final clipped = ClipRRect(
      borderRadius: BorderRadius.circular(widget.borderRadius),
      child: inner,
    );

    if (widget.width != null || widget.height != null) {
      return SizedBox(
        width: widget.width,
        height: widget.height,
        child: clipped,
      );
    }

    return AspectRatio(
      aspectRatio: widget.aspectRatio,
      child: clipped,
    );
  }

  Widget _fallbackPlaceholder(ThemeData theme) {
    return Container(
      color: theme.colorScheme.surfaceContainerHighest,
      child: Center(
        child: Icon(
          Icons.image_not_supported_outlined,
          color: theme.colorScheme.onSurfaceVariant,
        ),
      ),
    );
  }
}

class PrivateSignedMemoryImage extends StatefulWidget {
  const PrivateSignedMemoryImage({
    super.key,
    required this.signedLinkApiPath,
    required this.scopeKey,
    this.semanticLabel,
    this.aspectRatio = 16 / 9,
    this.width,
    this.height,
    this.fit = BoxFit.cover,
    this.borderRadius = 12,
  });

  final String signedLinkApiPath;
  final String scopeKey;
  final String? semanticLabel;
  final double aspectRatio;
  final double? width;
  final double? height;
  final BoxFit fit;
  final double borderRadius;

  @override
  State<PrivateSignedMemoryImage> createState() =>
      _PrivateSignedMemoryImageState();
}

class _PrivateSignedMemoryImageState extends State<PrivateSignedMemoryImage> {
  Uint8List? _bytes;
  bool _loading = true;
  bool _failed = false;

  String get _cacheKey => '${widget.scopeKey}|signed|${widget.signedLinkApiPath}';

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void didUpdateWidget(covariant PrivateSignedMemoryImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.signedLinkApiPath != widget.signedLinkApiPath ||
        oldWidget.scopeKey != widget.scopeKey) {
      unawaited(_load());
    }
  }

  Future<void> _load() async {
    final vault = context.read<PrivateImageMemoryVault>();
    final cached = vault.get(_cacheKey);
    if (cached != null) {
      if (mounted) {
        setState(() {
          _bytes = cached;
          _loading = false;
          _failed = false;
        });
      }
      return;
    }

    if (mounted) {
      setState(() {
        _bytes = null;
        _loading = true;
        _failed = false;
      });
    }

    final apiClient = context.read<GreenCityApiClient>();
    final capturedKey = _cacheKey;
    try {
      final linkPayload = await apiClient.getJson(widget.signedLinkApiPath);
      final rawUrl = linkPayload['url'];
      if (rawUrl is! String || rawUrl.isEmpty) {
        throw const FormatException('Missing signed link url');
      }
      final parsed = Uri.parse(rawUrl);
      var targetPath = parsed.path;
      if (targetPath.startsWith('/api/v1')) {
        targetPath = targetPath.substring('/api/v1'.length);
      }
      final data = await apiClient.getBinary(
        targetPath,
        queryParameters: parsed.queryParameters.isEmpty ? null : parsed.queryParameters,
      );
      if (!mounted || capturedKey != _cacheKey) {
        return;
      }
      vault.put(capturedKey, data);
      setState(() {
        _bytes = data;
        _loading = false;
        _failed = false;
      });
    } on ScopeCancelledException {
      return;
    } catch (_) {
      if (!mounted || capturedKey != _cacheKey) {
        return;
      }
      setState(() {
        _bytes = null;
        _loading = false;
        _failed = true;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final Widget inner;
    if (_bytes != null) {
      inner = Image.memory(
        _bytes!,
        fit: widget.fit,
        gaplessPlayback: false,
        semanticLabel: widget.semanticLabel,
        errorBuilder: (_, _, _) => _fallback(theme),
      );
    } else if (_loading) {
      inner = Container(
        color: theme.colorScheme.surfaceContainerHighest,
        child: const Center(
          child: SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
        ),
      );
    } else if (_failed) {
      inner = _fallback(theme);
    } else {
      inner = _fallback(theme);
    }

    final clipped = ClipRRect(
      borderRadius: BorderRadius.circular(widget.borderRadius),
      child: inner,
    );

    if (widget.width != null || widget.height != null) {
      return SizedBox(
        width: widget.width,
        height: widget.height,
        child: clipped,
      );
    }

    return AspectRatio(
      aspectRatio: widget.aspectRatio,
      child: clipped,
    );
  }

  Widget _fallback(ThemeData theme) {
    return Container(
      color: theme.colorScheme.surfaceContainerHighest,
      child: Center(
        child: Icon(
          Icons.image_not_supported_outlined,
          color: theme.colorScheme.onSurfaceVariant,
        ),
      ),
    );
  }
}
