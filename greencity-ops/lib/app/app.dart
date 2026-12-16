import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:greencity_core/realtime/realtime_hub.dart';

import '../features/assistant.dart';
import '../features/common.dart';
import '../features/outbox.dart';
import '../features/security.dart';
import '../features/technician.dart';
import 'session.dart';
import 'ui.dart';

void launch(Environment environment) {
  WidgetsFlutterBinding.ensureInitialized();
  if (appFlavor != null && appFlavor != environment.name) {
    throw StateError('Môi trường ứng dụng không khớp với bản cài Android.');
  }
  runApp(OpsApp(session: OpsSession(environment)));
}

class OpsApp extends StatefulWidget {
  const OpsApp({super.key, required this.session});
  final OpsSession session;
  @override
  State<OpsApp> createState() => _OpsAppState();
}

class _OpsAppState extends State<OpsApp> with WidgetsBindingObserver {
  OpsSession get s => widget.session;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    unawaited(s.restore());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused) {
      s.pause();
    }
    if (state == AppLifecycleState.resumed) {
      unawaited(s.resume());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    s.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: s,
    builder: (_, _) => MaterialApp(
      key: ValueKey(s.revision),
      title: 'GreenCity Ops',
      debugShowCheckedModeBanner: false,
      theme: opsTheme(),
      darkTheme: opsTheme(dark: true),
      themeMode: ThemeMode.system,
      home: s.initializing
          ? const Scaffold(body: Center(child: CircularProgressIndicator()))
          : s.active
          ? FieldShell(s)
          : SignIn(s),
    ),
  );
}

class SignIn extends StatefulWidget {
  const SignIn(this.s, {super.key});
  final OpsSession s;
  @override
  State<SignIn> createState() => _SignInState();
}

class _SignInState extends State<SignIn> {
  final form = GlobalKey<FormState>();
  final name = TextEditingController(),
      password = TextEditingController(),
      next = TextEditingController();
  bool hidden = true;
  OpsSession get s => widget.s;
  bool get changing => s.user?.mustChangePassword == true;
  @override
  void dispose() {
    name.dispose();
    password.dispose();
    next.dispose();
    super.dispose();
  }

  Future<void> submit() async {
    if (s.busy || !form.currentState!.validate()) return;
    FocusScope.of(context).unfocus();
    if (changing) {
      await s.changePassword(password.text, next.text);
    } else {
      await s.login(name.text, password.text);
    }
  }

  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return Scaffold(
      body: Stack(
        fit: StackFit.expand,
        children: [
          Image.asset(
            opsSignInBackdrop,
            fit: BoxFit.cover,
            alignment: Alignment.topCenter,
            excludeFromSemantics: true,
            filterQuality: FilterQuality.medium,
            errorBuilder: (_, _, _) => const ColoredBox(color: forest),
          ),
          DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                colors: [
                  forest.withValues(alpha: 0.48),
                  forest.withValues(alpha: 0.70),
                  (dark ? const Color(0xff0a1716) : const Color(0xff062924))
                      .withValues(alpha: 0.92),
                ],
                stops: const [0.0, 0.44, 1.0],
              ),
            ),
          ),
          SafeArea(
            child: Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.symmetric(
                  vertical: 22,
                  horizontal: 20,
                ),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 440),
                  child: Form(
                    key: form,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Padding(
                          padding: const EdgeInsets.fromLTRB(4, 6, 4, 8),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  const OpsBrandMark(size: 46),
                                  const SizedBox(width: 12),
                                  Flexible(
                                    child: Text(
                                      'GreenCity Ops',
                                      style: title.copyWith(
                                        color: Colors.white,
                                        fontSize: 22,
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 22),
                              const Text(
                                'Tác nghiệp\nhiện trường',
                                style: TextStyle(
                                  fontWeight: FontWeight.w700,
                                  fontSize: 32,
                                  height: 1.12,
                                  letterSpacing: -0.9,
                                  color: Colors.white,
                                ),
                              ),
                              const SizedBox(height: 12),
                              Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 12,
                                  vertical: 6,
                                ),
                                decoration: BoxDecoration(
                                  color: Colors.black.withValues(alpha: 0.28),
                                  borderRadius: BorderRadius.circular(999),
                                  border: Border.all(
                                    color: Colors.white.withValues(alpha: 0.2),
                                  ),
                                ),
                                child: const Text(
                                  'Kỹ thuật  ·  An ninh',
                                  style: TextStyle(
                                    color: leaf,
                                    fontWeight: FontWeight.w700,
                                    fontSize: 13,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: 18),
                        Panel(
                          padding: const EdgeInsets.fromLTRB(18, 20, 18, 20),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Text(
                                changing ? 'Đổi mật khẩu' : 'Đăng nhập',
                                style: heading.copyWith(fontSize: 24),
                              ),
                              const SizedBox(height: 6),
                              Text(
                                changing
                                    ? 'Đặt mật khẩu mới để tiếp tục.'
                                    : 'Sử dụng tài khoản nhân sự của bạn.',
                                style: small.copyWith(
                                  fontSize: 14,
                                  color: Theme.of(
                                    context,
                                  ).colorScheme.onSurfaceVariant,
                                ),
                              ),
                              const SizedBox(height: 18),
                              if (!changing) ...[
                                TextFormField(
                                  controller: name,
                                  autocorrect: false,
                                  textInputAction: TextInputAction.next,
                                  decoration: const InputDecoration(
                                    labelText: 'Tên đăng nhập',
                                    prefixIcon: Icon(
                                      Icons.person_outline_rounded,
                                    ),
                                  ),
                                  validator: (v) =>
                                      v == null || v.trim().isEmpty
                                      ? 'Nhập tên đăng nhập'
                                      : null,
                                ),
                                const SizedBox(height: 14),
                              ],
                              TextFormField(
                                controller: password,
                                obscureText: hidden,
                                enableSuggestions: false,
                                autocorrect: false,
                                textInputAction: changing
                                    ? TextInputAction.next
                                    : TextInputAction.done,
                                onFieldSubmitted: (_) {
                                  if (!changing) submit();
                                },
                                decoration: InputDecoration(
                                  labelText: changing
                                      ? 'Mật khẩu hiện tại'
                                      : 'Mật khẩu',
                                  prefixIcon: const Icon(Icons.lock_outline),
                                  suffixIcon: IconButton(
                                    tooltip: hidden
                                        ? 'Hiện mật khẩu'
                                        : 'Ẩn mật khẩu',
                                    icon: Icon(
                                      hidden
                                          ? Icons.visibility_outlined
                                          : Icons.visibility_off_outlined,
                                    ),
                                    onPressed: () {
                                      tapHaptic();
                                      setState(() => hidden = !hidden);
                                    },
                                  ),
                                ),
                                validator: (v) => v == null || v.isEmpty
                                    ? 'Nhập mật khẩu'
                                    : null,
                              ),
                              if (changing) ...[
                                const SizedBox(height: 14),
                                TextFormField(
                                  controller: next,
                                  obscureText: true,
                                  enableSuggestions: false,
                                  decoration: const InputDecoration(
                                    labelText: 'Mật khẩu mới',
                                    prefixIcon: Icon(Icons.vpn_key_outlined),
                                  ),
                                  validator: (v) => (v ?? '').length < 12
                                      ? 'Dùng tối thiểu 12 ký tự'
                                      : null,
                                ),
                              ],
                              if (s.message != null)
                                Container(
                                  margin: const EdgeInsets.only(top: 14),
                                  padding: const EdgeInsets.all(12),
                                  decoration: BoxDecoration(
                                    color: Theme.of(
                                      context,
                                    ).colorScheme.errorContainer,
                                    borderRadius: BorderRadius.circular(12),
                                  ),
                                  child: Row(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Icon(
                                        Icons.error_outline_rounded,
                                        size: 18,
                                        color: Theme.of(
                                          context,
                                        ).colorScheme.onErrorContainer,
                                      ),
                                      const SizedBox(width: 8),
                                      Expanded(
                                        child: Text(
                                          s.message!,
                                          style: small.copyWith(
                                            color: Theme.of(
                                              context,
                                            ).colorScheme.onErrorContainer,
                                            fontWeight: FontWeight.w600,
                                          ),
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              const SizedBox(height: 18),
                              Act(
                                changing ? 'Lưu mật khẩu' : 'Đăng nhập',
                                s.busy ? null : submit,
                                icon: Icons.arrow_forward_rounded,
                              ),
                              if (changing) ...[
                                const SizedBox(height: 6),
                                TextButton(
                                  onPressed: s.busy ? null : s.logout,
                                  child: const Text('Đăng xuất'),
                                ),
                              ],
                            ],
                          ),
                        ),
                        if (s.environment != Environment.prod)
                          Padding(
                            padding: const EdgeInsets.only(top: 10),
                            child: Text(
                              s.environment == Environment.dev
                                  ? 'Môi trường phát triển'
                                  : 'Môi trường kiểm thử',
                              textAlign: TextAlign.center,
                              style: small.copyWith(
                                color: Colors.white.withValues(alpha: 0.85),
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class FieldShell extends StatefulWidget {
  const FieldShell(this.s, {super.key});
  final OpsSession s;
  @override
  State<FieldShell> createState() => _FieldShellState();
}

class _FieldShellState extends State<FieldShell> {
  int index = 0;
  OpsSession get s => widget.s;
  @override
  Widget build(BuildContext context) {
    final tech = s.role == FieldRole.technician;
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final dark = theme.brightness == Brightness.dark;
    final tabs = <(String, IconData, IconData, Widget)>[
      if (tech) ...[
        (
          'Phiếu của tôi',
          Icons.assignment_outlined,
          Icons.assignment_rounded,
          WorkBoard(s),
        ),
        (
          'Lịch làm việc',
          Icons.calendar_month_outlined,
          Icons.calendar_month_rounded,
          Schedule(s),
        ),
      ] else ...[
        ('Ca trực', Icons.shield_outlined, Icons.shield_rounded, GuardBoard(s)),
        (
          'Tra cứu',
          Icons.manage_search_rounded,
          Icons.manage_search_rounded,
          Lookup(s),
        ),
        (
          'Sự cố và vi phạm',
          Icons.report_outlined,
          Icons.report_rounded,
          Incidents(s),
        ),
      ],
      (
        'Thông báo',
        Icons.notifications_none_rounded,
        Icons.notifications_rounded,
        Inbox(s),
      ),
      (
        'Tài khoản',
        Icons.person_outline_rounded,
        Icons.person_rounded,
        Account(s),
      ),
    ];
    final activePill = dark
        ? scheme.primary.withValues(alpha: 0.2)
        : scheme.primaryContainer;
    final activeIconColor = dark ? scheme.primary : forest;
    return Scaffold(
      appBar: AppBar(
        toolbarHeight: 18 + MediaQuery.textScalerOf(context).scale(46),
        titleSpacing: 16,
        title: Row(
          children: [
            const ExcludeSemantics(child: OpsBrandMark(size: 34)),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    tabs[index].$1,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  Text(
                    s.user!.activeSite!.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: small.copyWith(color: scheme.onSurfaceVariant),
                  ),
                ],
              ),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Trợ lý AI',
            onPressed: () {
              tapHaptic();
              open(context, OpsAssistant(s));
            },
            icon: Container(
              padding: const EdgeInsets.all(6),
              decoration: BoxDecoration(
                color: dark
                    ? scheme.primary.withValues(alpha: 0.2)
                    : scheme.primaryContainer,
                shape: BoxShape.circle,
              ),
              child: Icon(
                Icons.auto_awesome_rounded,
                size: 20,
                color: dark ? scheme.primary : forest,
              ),
            ),
          ),
          if (s.hub != null)
            ListenableBuilder(
              listenable: s.hub!,
              builder: (_, _) {
                final connected =
                    s.hub!.status == RealtimeConnectionStatus.connected;
                return IconButton(
                  onPressed: () {
                    tapHaptic();
                    tell(
                      context,
                      connected
                          ? 'Đang nhận cập nhật trực tiếp.'
                          : 'Chưa nhận được cập nhật trực tiếp. Kéo xuống để tải lại.',
                    );
                  },
                  tooltip: connected
                      ? 'Đang nhận cập nhật'
                      : 'Chưa kết nối cập nhật',
                  icon: Icon(
                    connected
                        ? Icons.cloud_done_outlined
                        : Icons.cloud_off_outlined,
                    color: connected ? scheme.primary : scheme.onSurfaceVariant,
                  ),
                );
              },
            ),
          ListenableBuilder(
            listenable: FieldQueue(s),
            builder: (_, _) {
              final queue = FieldQueue(s);
              return IconButton(
                tooltip: 'Đồng bộ và bản nháp',
                onPressed: () {
                  tapHaptic();
                  open(context, Outbox(s));
                },
                icon: Badge(
                  isLabelVisible: queue.count > 0,
                  label: Text('${queue.count}'),
                  child: const Icon(Icons.cloud_upload_outlined),
                ),
              );
            },
          ),
          const SizedBox(width: 6),
        ],
      ),
      body: Stack(
        fit: StackFit.expand,
        children: [
          Positioned(
            top: 0,
            left: 0,
            right: 0,
            height: 220,
            child: IgnorePointer(
              child: ExcludeSemantics(
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    Opacity(
                      opacity: dark ? 0.16 : 0.14,
                      child: Image.asset(
                        tech ? opsTechnicianBackdrop : opsSecurityBackdrop,
                        fit: BoxFit.cover,
                        alignment: Alignment.topCenter,
                        errorBuilder: (_, _, _) => const SizedBox.shrink(),
                      ),
                    ),
                    DecoratedBox(
                      decoration: BoxDecoration(
                        gradient: LinearGradient(
                          begin: Alignment.topCenter,
                          end: Alignment.bottomCenter,
                          colors: [
                            theme.scaffoldBackgroundColor.withValues(
                              alpha: 0.15,
                            ),
                            theme.scaffoldBackgroundColor,
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          SafeArea(
            top: false,
            child: KeyedSubtree(key: ValueKey(index), child: tabs[index].$4),
          ),
        ],
      ),
      bottomNavigationBar: DecoratedBox(
        decoration: BoxDecoration(
          color: scheme.surface,
          border: Border(top: BorderSide(color: scheme.outlineVariant)),
          boxShadow: dark
              ? null
              : [
                  BoxShadow(
                    color: ink.withValues(alpha: 0.05),
                    blurRadius: 12,
                    offset: const Offset(0, -2),
                  ),
                ],
        ),
        child: Material(
          color: Colors.transparent,
          child: SafeArea(
            top: false,
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (int i = 0; i < tabs.length; i++)
                  Expanded(
                    child: Semantics(
                      selected: index == i,
                      button: true,
                      child: InkWell(
                        onTap: () {
                          if (index != i) {
                            tapHaptic();
                            setState(() => index = i);
                          }
                        },
                        child: Padding(
                          padding: const EdgeInsets.fromLTRB(2, 8, 2, 10),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              AnimatedContainer(
                                duration: const Duration(milliseconds: 180),
                                curve: Curves.easeOutCubic,
                                width: index == i ? 54 : 42,
                                height: 32,
                                decoration: BoxDecoration(
                                  color: index == i
                                      ? activePill
                                      : Colors.transparent,
                                  borderRadius: BorderRadius.circular(16),
                                ),
                                child: Icon(
                                  index == i ? tabs[i].$3 : tabs[i].$2,
                                  color: index == i
                                      ? activeIconColor
                                      : scheme.onSurfaceVariant,
                                  size: 22,
                                ),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                tabs[i].$1,
                                textAlign: TextAlign.center,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(
                                  fontSize: 12,
                                  height: 1.16,
                                  fontWeight: index == i
                                      ? FontWeight.w700
                                      : FontWeight.w500,
                                  color: index == i
                                      ? scheme.primary
                                      : scheme.onSurfaceVariant,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
