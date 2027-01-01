import 'dart:async';

import 'package:flutter/material.dart';

import 'api.dart';
import 'morning_card.dart';
import 'ui.dart';
import 'watch_card.dart';
import 'call_digest.dart';
import 'health_card.dart';

/// «Сегодня»: погода, режим сна, напоминания, заметки, наблюдения за трансляциями, VPN-сервер, Synology и резервные копии.
class TodayScreen extends StatefulWidget {
  const TodayScreen({super.key});
  @override
  State<TodayScreen> createState() => _TodayScreenState();
}

class _TodayScreenState extends State<TodayScreen> with AutomaticKeepAliveClientMixin {
  Map<String, dynamic>? _d;
  String _error = '';
  bool _busy = false;
  final _note = TextEditingController();
  Timer? _again;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _again?.cancel();
    _note.dispose();
    super.dispose();
  }

  Future<void> _load({bool force = false}) async {
    setState(() => _busy = true);
    try {
      final r = Map<String, dynamic>.from(await api.call('today', {if (force) 'force': 1}, 40));
      if (!mounted) return;
      setState(() {
        _d = r;
        _error = '';
      });
      // VPN и Synology собираются на компьютере в фоне — через несколько секунд покажем свежее
      if ((r['busy'] as List? ?? []).isNotEmpty || (force && r['vpn'] == null)) {
        _again?.cancel();
        _again = Timer(const Duration(seconds: 6), () => _load());
      }
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _do(String action, [String arg = '']) async {
    try {
      final r = await api.call('today_do', {'action': action, 'arg': arg}, 30);
      final t = r is Map ? '${r['text'] ?? ''}' : '';
      if (t.isNotEmpty && mounted) toast(context, t);
      if (r is Map && r['ok'] == false && mounted) toast(context, 'Не получилось');
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
    await _load();
  }

  String _hm(DateTime d) => '${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';

  String _due(dynamic ts) {
    if (ts is! num) return '';
    final d = DateTime.fromMillisecondsSinceEpoch((ts * 1000).round());
    final now = DateTime.now();
    final days = DateTime(d.year, d.month, d.day).difference(DateTime(now.year, now.month, now.day)).inDays;
    final day = days == 0 ? 'сегодня' : days == 1 ? 'завтра' : ruDate(d);
    return '$day, ${_hm(d)}';
  }

  // ---------------------------------------------------------------- блоки
  Widget _weather() {
    final w = _d?['weather'];
    final now = DateTime.now();
    final title = Text(ruDate(now)[0].toUpperCase() + ruDate(now).substring(1),
        style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w600));
    if (w is! Map) return Padding(padding: const EdgeInsets.only(bottom: 4), child: title);
    final t = w['temp'];
    final temp = t is num ? '${t > 0 ? '+' : ''}$t°' : '';
    return Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
      Expanded(child: title),
      Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
        Text(temp, style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w300, color: kAccent)),
        Text([w['desc'], w['city']].where((x) => '${x ?? ''}'.isNotEmpty).join(' · '),
            style: const TextStyle(color: kMuted, fontSize: 12)),
      ]),
    ]);
  }

  Widget _sleep() {
    final s = _d?['sleep'];
    final on = s is Map && s['on'] == true;
    return Card(
      child: ListTile(
        leading: Icon(on ? Icons.bedtime : Icons.bedtime_outlined, color: on ? const Color(0xFFB6A8FF) : kMuted),
        title: Text(on ? 'Режим сна до ${s['until'] ?? ''}' : 'Режим сна выключен'),
        subtitle: Text(on ? 'Джарвис молчит и копит сообщения до утра' : 'Ночью без Telegram и без отклика на «Джарвис»',
            style: const TextStyle(fontSize: 12)),
        trailing: on
            ? TextButton(onPressed: () => _do('sleep_off'), child: const Text('Разбудить'))
            : TextButton(
                onPressed: () async {
                  final t = await showTimePicker(
                    context: context,
                    initialTime: const TimeOfDay(hour: 8, minute: 0),
                    helpText: 'До скольких спать',
                  );
                  if (t != null) _do('sleep_on', '${t.hour}:${t.minute.toString().padLeft(2, '0')}');
                },
                child: const Text('Иду спать'),
              ),
      ),
    );
  }

  Widget _reminders() {
    final list = [for (final x in (_d?['reminders'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
    const icons = {'wake': Icons.alarm, 'timer': Icons.timer_outlined, 'service': Icons.settings_outlined};
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Напоминания'),
      if (list.isEmpty)
        const Text('Нет. Скажите: «Джарвис, напомни в 18:00 позвонить в лабораторию».',
            style: TextStyle(color: kMuted, fontSize: 13)),
      for (final r in list)
        Card(
          child: ListTile(
            dense: true,
            leading: Icon(icons[r['kind']] ?? Icons.notifications_none, color: kAccent),
            title: Text('${r['text']}'),
            subtitle: Text(_due(r['due']), style: const TextStyle(color: kMuted, fontSize: 12)),
            trailing: IconButton(
              tooltip: 'Отменить',
              icon: const Icon(Icons.close, size: 18),
              onPressed: () => _do('cancel_reminder', '${r['id']}'),
            ),
          ),
        ),
    ]);
  }

  Widget _row(Color dot, String title, String text) => Card(
        child: ListTile(
          dense: true,
          leading: Icon(Icons.circle, size: 12, color: dot),
          title: Text(title),
          subtitle: Text(text, style: const TextStyle(fontSize: 12)),
        ),
      );

  String _bkResult(dynamic r) {
    final s = '${r ?? ''}'.toLowerCase();
    return const {'done': 'успешно', 'success': 'успешно', 'backingup': 'идёт сейчас', 'none': 'ещё не было'}[s] ??
        (s.isEmpty ? '?' : s);
  }

  Widget _systems() {
    final d = _d ?? {};
    final err = Map<String, dynamic>.from(d['err'] as Map? ?? {});
    final busy = (d['busy'] as List? ?? []);
    final rows = <Widget>[const SectionTitle('Серверы и копии')];
    if (!d.containsKey('vpn') && !d.containsKey('nas')) {
      rows.add(const Text('Обновите Джарвиса на компьютере — тогда здесь появятся VPN и Synology.',
          style: TextStyle(color: kMuted, fontSize: 13)));
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: rows);
    }
    final v = d['vpn'];
    if (err['vpn'] != null) {
      rows.add(_row(kBad, 'VPN-сервер', '${err['vpn']}'));
    } else if (v is Map && v['configured'] == true) {
      rows.add(_row(v['ok'] == true ? kGood : kBad, 'VPN-сервер', [
        v['ok'] == true ? 'работает' : 'ядро остановлено',
        if (v['online'] != null) 'онлайн ${v['online']}',
        if (v['cpu'] != null) 'ЦП ${v['cpu']}%',
        if (v['mem'] != null) 'память ${v['mem']}%',
      ].join(' · ')));
    } else if (v is Map) {
      rows.add(_row(kMuted, 'VPN-сервер', 'не подключён'));
    } else if (busy.contains('vpn')) {
      rows.add(_row(kMuted, 'VPN-сервер', 'проверяю…'));
    }
    final n = d['nas'];
    if (err['nas'] != null) {
      rows.add(_row(kBad, 'Synology', '${err['nas']}'));
    } else if (n is Map && n['configured'] == true) {
      final probs = [for (final p in (n['problems'] as List? ?? [])) '$p'];
      final vols = [
        for (final x in (n['volumes'] as List? ?? []))
          if (x is Map) '${x['name']}: свободно ${x['free_gb']} ГБ'
      ];
      rows.add(_row(probs.isEmpty ? kGood : kWarn, 'Synology${n['model'] != null ? ' ${n['model']}' : ''}',
          [probs.isNotEmpty ? probs.join('; ') : (vols.isEmpty ? 'в порядке' : vols.join(' · ')), if (n['temp'] != null) '${n['temp']}°C']
              .join(' · ')));
      for (final b in (n['backups'] as List? ?? [])) {
        if (b is! Map) continue;
        final res = _bkResult(b['result']);
        final bad = RegExp('fail|error', caseSensitive: false).hasMatch('${b['result']}');
        rows.add(_row(bad ? kBad : kGood, 'Резервная копия «${b['name']}»',
            'последняя: ${b['last'] ?? '?'} — $res${b['next'] != null ? ' · следующая: ${b['next']}' : ''}'));
      }
    } else if (n is Map) {
      rows.add(_row(kMuted, 'Synology', 'не подключён'));
    } else if (busy.contains('nas')) {
      rows.add(_row(kMuted, 'Synology', 'проверяю…'));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: rows);
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Сегодня'), actions: [
        IconButton(tooltip: 'Обновить', icon: const Icon(Icons.refresh), onPressed: _busy ? null : () => _load(force: true)),
      ]),
      body: _d == null && _error.isNotEmpty
          ? Center(child: ErrorBox(_error, onRetry: () => _load(force: true)))
          : _d == null
              ? const Center(child: CircularProgressIndicator())
              : RefreshIndicator(
                  onRefresh: () => _load(force: true),
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(14, 6, 14, 30),
                    children: [
                      if (_busy) const LinearProgressIndicator(minHeight: 2),
                      if (_error.isNotEmpty) Text(_error, style: const TextStyle(color: kBad)),
                      _weather(),
                      const MorningCard(always: true),
                      const SizedBox(height: 8),
                      _sleep(),
                      const HealthCard(),
                      const CallDigestCard(),
                      _reminders(),
                      const WatchCard(),
                      _systems(),
                    ],
                  ),
                ),
    );
  }
}
