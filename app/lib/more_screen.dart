import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';

import 'agent_settings.dart';
import 'agent_threads.dart';
import 'api.dart';
import 'lock.dart';
import 'notes.dart';
import 'memory_screen.dart';
import 'notifications_screen.dart';
import 'spending_screen.dart';
import 'phone_settings.dart';
import 'ui.dart';
import 'update.dart';

/// Отчёты, выбор ИИ, уведомления, состояние связи, отвязка.
class MoreScreen extends StatefulWidget {
  final VoidCallback onUnpaired;
  const MoreScreen({super.key, required this.onUnpaired});
  @override
  State<MoreScreen> createState() => _MoreScreenState();
}

class _MoreScreenState extends State<MoreScreen> {
  Map<String, dynamic>? _status;
  Map<String, dynamic>? _brain;
  String _reportBusy = '';
  String _error = '';

  bool _checking = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _refresh());
    notes.addListener(_onNotes);
    mainTab.addListener(_onTab);
    appVisible.addListener(_onTab);
  }

  @override
  void dispose() {
    notes.removeListener(_onNotes);
    mainTab.removeListener(_onTab);
    appVisible.removeListener(_onTab);
    super.dispose();
  }

  void _onNotes() => setState(() {});

  /// Вкладка строится сразу при запуске приложения (в IndexedStack). Проверяем связь при открытии вкладки и
  /// возврате в приложение, но ТИХО: на экране остаётся последнее известное состояние, а не «Проверяю связь…»,
  /// и «Нет связи» показываем, только если все попытки не удались и связи давно не было.
  DateTime _checkedAt = DateTime(2000);

  void _onTab() {
    if (mainTab.value != 4 || !appVisible.value) return;
    if (DateTime.now().difference(_checkedAt).inSeconds < 15) return; // только что проверяли
    _refresh();
  }

  Future<void> _refresh() async {
    if (_checking) return;
    _checking = true;
    if (mounted) setState(() {});
    try {
      var s = await api.status();
      // компьютер мог на секунды отключиться от посредника (он сам переподключается) — проверим ещё раз
      for (var i = 0; i < 2 && s['jarvis_online'] != true; i++) {
        await Future.delayed(const Duration(seconds: 3));
        s = await api.status();
      }
      _checkedAt = DateTime.now();
      if (!mounted) return;
      setState(() {
        _status = s;
        _error = '';
      });
      if (s['jarvis_online'] == true) {
        try {
          final b = await api.call('brain', {}, 30);
          if (mounted) setState(() => _brain = Map<String, dynamic>.from(b));
        } catch (_) {} // «Кто отвечает» не загрузился — это не «нет связи»
      }
    } catch (e) {
      // пока проверяли, другие экраны могли достучаться до Джарвиса — тогда связь есть, ошибку не показываем
      if (mounted && !api.recentlyOk) setState(() => _error = '$e');
    } finally {
      _checking = false;
      if (mounted) setState(() {});
    }
    notes.fetch();
  }

  Future<void> _report(String kind) async {
    setState(() => _reportBusy = kind);
    try {
      final r = await api.call('report', {'kind': kind}, 240);
      final dir = await getApplicationDocumentsDirectory();
      final f = File('${dir.path}/${r['name']}');
      await f.writeAsBytes(base64Decode('${r['pdf']}'));
      await OpenFilex.open(f.path, type: 'application/pdf');
    } catch (e) {
      if (mounted) toast(context, 'Отчёт: $e');
    } finally {
      if (mounted) setState(() => _reportBusy = '');
    }
  }

  Future<void> _setBrain(String pref) async {
    try {
      final b = await api.call('brain', {'pref': pref}, 30);
      setState(() => _brain = Map<String, dynamic>.from(b));
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
  }

  Future<void> _restart() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Перезапустить Джарвиса?'),
        content: const Text('Нужно после новых умений или если что-то зависло. Займёт около 20 секунд.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Нет')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Перезапустить')),
        ],
      ),
    );
    if (ok != true) return;
    try {
      final r = await api.call('restart', {}, 30);
      if (mounted) toast(context, '${r['text'] ?? 'Перезапускаюсь'}');
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
    await Future.delayed(const Duration(seconds: 20));
    if (mounted) _refresh();
  }

  Widget _brainBox() {
    final b = _brain;
    if (b == null) return const Text('—', style: TextStyle(color: kMuted));
    final backups = (b['backups'] as List? ?? []);
    final opts = <MapEntry<String, String>>[
      const MapEntry('auto', 'Авто'),
      const MapEntry('claude', 'Claude'),
      for (final x in backups) MapEntry('${x['id']}', '${x['short'] ?? x['title']}'),
    ];
    final ready = {for (final x in backups) '${x['id']}': x['ready'] == true};
    String now;
    if (b['active'] == 'backup') {
      now = 'Сейчас отвечает ${b['backup'] ?? 'резерв'}${b['pref'] == 'auto' ? ' — Claude недоступен' : ''}';
    } else {
      now = 'Сейчас отвечает Claude';
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final o in opts)
          ChoiceChip(
            label: Text(o.value),
            selected: b['pref'] == o.key,
            onSelected: (ready[o.key] ?? true) ? (_) => _setBrain(o.key) : null,
          ),
      ]),
      const SizedBox(height: 6),
      Text(now, style: TextStyle(color: b['active'] == 'backup' ? kWarn : kMuted, fontSize: 13)),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    // ещё не проверили, но чат/другие вкладки только что достучались до Джарвиса — значит, на связи
    final online = _status?['jarvis_online'] == true || (_status == null && _error.isEmpty && api.recentlyOk);
    return Scaffold(
      appBar: AppBar(title: const Text('Ещё')),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Card(
              child: ListTile(
                leading: (_status == null && _error.isEmpty && !online)
                    ? const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2))
                    : Icon(online ? Icons.check_circle : Icons.cloud_off, color: online ? kGood : kWarn),
                title: Text(_error.isNotEmpty
                    ? _error
                    : (_status == null && !online)
                        ? 'Проверяю связь…'
                        : (online ? 'Джарвис на связи' : 'Джарвис не в сети')),
                trailing: _checking && (_status != null || online)
                    ? const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 1.5))
                    : null,
                subtitle: Text(api.base, style: const TextStyle(fontSize: 13, color: kMuted)),
              ),
            ),
            Card(
              clipBehavior: Clip.antiAlias,
              child: _row(Icons.notifications_none, 'Уведомления',
                  notes.items.isEmpty ? 'Пока пусто' : '${notes.items.last['body']}', () => const NotificationsScreen(),
                  badge: notes.unread),
            ),
            Card(
              clipBehavior: Clip.antiAlias,
              child: Column(children: [
                _row(Icons.forum_outlined, 'Задачи агента', 'Ход работы, ответы, готовые файлы',
                    () => const AgentThreadsScreen()),
                const Divider(height: 1, indent: 56, color: kLine),
                _row(Icons.smart_toy_outlined, 'Агент', 'Схема, модели и правила',
                    () => const AgentSettingsScreen()),
                const Divider(height: 1, indent: 56, color: kLine),
                _row(Icons.record_voice_over_outlined, 'Телефон и голос', 'Слово «Джарвис», звонки, SMS, разрешения',
                    () => const PhoneSettingsScreen()),
                const Divider(height: 1, indent: 56, color: kLine),
                _row(Icons.psychology_outlined, 'Память', 'Что Джарвис помнит о вас', () => const MemoryScreen()),
                const Divider(height: 1, indent: 56, color: kLine),
                _row(Icons.account_balance_wallet_outlined, 'Мои траты', 'По категориям, из уведомлений банков',
                    () => const Locked(title: 'Мои траты', child: SpendingScreen())),
              ]),
            ),
            AnimatedBuilder(animation: appUpdate, builder: (context, _) => _updateCard()),
            const SectionTitle('Отчёты из 1С (PDF)'),
            Wrap(spacing: 8, runSpacing: 8, children: [
              for (final k in const [['daily', 'За день'], ['weekly', 'За неделю'], ['monthly', 'За месяц']])
                FilledButton.tonalIcon(
                  onPressed: _reportBusy.isEmpty ? () => _report(k[0]) : null,
                  icon: _reportBusy == k[0]
                      ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.picture_as_pdf),
                  label: Text(k[1]),
                ),
            ]),
            const Padding(
              padding: EdgeInsets.only(top: 6),
              child: Text('Отчёт собирается на компьютере, это может занять минуту.',
                  style: TextStyle(color: kMuted, fontSize: 12)),
            ),
            const SectionTitle('Кто отвечает в чате'),
            _brainBox(),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              icon: const Icon(Icons.restart_alt),
              label: const Text('Перезапустить Джарвиса'),
              onPressed: online ? _restart : null,
            ),
            const SizedBox(height: 24),
            OutlinedButton.icon(
              style: OutlinedButton.styleFrom(foregroundColor: kBad),
              icon: const Icon(Icons.link_off),
              label: const Text('Отвязать телефон'),
              onPressed: () async {
                final ok = await showDialog<bool>(
                  context: context,
                  builder: (c) => AlertDialog(
                    title: const Text('Отвязать телефон?'),
                    content: const Text('Чтобы снова пользоваться приложением, понадобится новый QR-код из окна Джарвиса.'),
                    actions: [
                      TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Нет')),
                      FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Отвязать')),
                    ],
                  ),
                );
                if (ok == true) {
                  await api.unpair();
                  widget.onUnpaired();
                }
              },
            ),
          ],
        ),
      ),
    );
  }

  /// Обновление приложения по воздуху: версия, «Обновить до …», прогресс скачивания.
  Widget _updateCard() {
    final u = appUpdate;
    final String title;
    String sub;
    Widget? trailing;
    if (u.downloading) {
      title = 'Скачиваю ${u.latestVersion}…';
      sub = '${(u.progress * 100).round()}% из ${(u.size / 1048576).toStringAsFixed(0)} МБ';
    } else if (u.available) {
      title = 'Есть обновление ${u.latestVersion}';
      sub = 'Сейчас $kVersion · ${(u.size / 1048576).toStringAsFixed(0)} МБ';
      trailing = FilledButton(
        onPressed: () async {
          final err = await appUpdate.install();
          if (err != null && mounted) toast(context, err);
        },
        child: const Text('Обновить'),
      );
    } else {
      title = 'Версия $kVersion';
      sub = u.checking
          ? 'Проверяю обновления…'
          : u.error.isNotEmpty
              ? u.error
              : u.preparing
                  ? 'Компьютер скачивает новую версию с GitHub…'
                  : u.info == null
                      ? 'Нажмите, чтобы проверить обновления'
                      : 'Это последняя версия';
      trailing = u.checking
          ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
          : IconButton(tooltip: 'Проверить', icon: const Icon(Icons.refresh), onPressed: () => appUpdate.check(force: true));
    }
    return Card(
      child: Column(children: [
        ListTile(
          leading: Icon(u.available ? Icons.system_update : Icons.verified_outlined, color: u.available ? kGood : kAccent),
          title: Text(title),
          subtitle: Text(sub, style: const TextStyle(fontSize: 12)),
          trailing: trailing,
          onTap: u.available || u.downloading ? null : () => appUpdate.check(force: true),
        ),
        if (u.downloading)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            child: LinearProgressIndicator(value: u.progress),
          ),
      ]),
    );
  }

  /// Строка меню: значок, название, пояснение, переход на экран.
  Widget _row(IconData icon, String title, String sub, Widget Function() screen, {int badge = 0}) => ListTile(
        leading: Icon(icon, color: kAccent),
        title: Text(title),
        subtitle: Text(sub,
            maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 13, color: kMuted)),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          if (badge > 0) Badge(label: Text('$badge'), backgroundColor: kAccent, textColor: kBg),
          const Icon(Icons.chevron_right, color: kMuted),
        ]),
        onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => screen())),
      );
}
