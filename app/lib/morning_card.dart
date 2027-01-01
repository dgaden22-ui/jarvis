import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'agent_threads.dart';
import 'api.dart';
import 'ui.dart';

/// Утренняя сводка: клиника, календарь, пропущенные звонки, вопросы агента. Собирает компьютер (метод morning).
/// В пустом чате видна утром и убирается крестиком до завтра; [always] — во вкладке «Сегодня», весь день.
class MorningCard extends StatefulWidget {
  final bool always;
  const MorningCard({super.key, this.always = false});

  static bool isMorning(DateTime t) => t.hour >= 5 && t.hour < 12;

  @visibleForTesting
  static DateTime Function() now = DateTime.now;

  @override
  State<MorningCard> createState() => _MorningCardState();
}

class _MorningCardState extends State<MorningCard> {
  static const _hiddenKey = 'morning_hidden', _savedKey = 'morning_saved';
  Map<String, dynamic>? _d;
  bool _show = false, _busy = false;
  String _error = '';

  String get _today => isoDate(MorningCard.now());

  @override
  void initState() {
    super.initState();
    _start();
    mainTab.addListener(_seen);
    appVisible.addListener(_seen);
  }

  @override
  void dispose() {
    mainTab.removeListener(_seen);
    appVisible.removeListener(_seen);
    super.dispose();
  }

  // приложение живёт сутками: вернулись на вкладку в другой день — собираем новую сводку
  void _seen() {
    if (!appVisible.value || mainTab.value != (widget.always ? 3 : 0)) return;
    if (_d?['date'] != _today || _error.isNotEmpty) _start();
  }

  Future<void> _start() async {
    final p = await SharedPreferences.getInstance();
    if (!mounted) return;
    final show = widget.always || (MorningCard.isMorning(MorningCard.now()) && p.getString(_hiddenKey) != _today);
    if (show != _show) setState(() => _show = show);
    if (!show) return;
    try {
      final d = Map<String, dynamic>.from(jsonDecode(p.getString(_savedKey) ?? '') as Map);
      if (d['date'] == _today) setState(() => _d = d);
    } catch (_) {}
    // вкладку «Сегодня» могут не открыть за весь день — без нужды компьютер не спрашиваем
    if (mainTab.value == (widget.always ? 3 : 0)) await _load();
  }

  Future<void> _load({bool fresh = false}) async {
    if (_busy || !api.paired) return;
    setState(() {
      _busy = true;
      _error = '';
    });
    try {
      final r = Map<String, dynamic>.from(await api.call('morning', {if (fresh) 'fresh': true}, 70) as Map);
      if (!mounted) return;
      setState(() => _d = r);
      (await SharedPreferences.getInstance()).setString(_savedKey, jsonEncode(r));
    } catch (e) {
      if (!mounted) return;
      // старый Джарвис сводку не умеет: в чате карточку просто не показываем
      final old = '$e'.contains('неизвестная команда');
      setState(() {
        _error = old ? 'Сводка появится после обновления Джарвиса на компьютере' : '$e';
        if (old && !widget.always) _show = false;
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _hide() async {
    setState(() => _show = false);
    (await SharedPreferences.getInstance()).setString(_hiddenKey, _today);
  }

  static int _int(dynamic v) => v is num ? v.round() : 0;
  static List<Map> _maps(dynamic v) => [for (final x in (v is List ? v : const [])) if (x is Map) x];

  static String _hm(dynamic sec) {
    if (sec is! num) return '';
    final t = DateTime.fromMillisecondsSinceEpoch((sec * 1000).round());
    return '${t.hour}:${t.minute.toString().padLeft(2, '0')}';
  }

  Widget _row(IconData icon, String title, String sub, {Color color = kAccent, VoidCallback? onTap}) => InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 9),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(icon, size: 20, color: color),
            const SizedBox(width: 12),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(title, style: const TextStyle(fontSize: 15, height: 1.3)),
                if (sub.isNotEmpty) Text(sub, style: const TextStyle(fontSize: 13, height: 1.35, color: kMuted)),
              ]),
            ),
            if (onTap != null) const Icon(Icons.chevron_right, size: 20, color: kMuted),
          ]),
        ),
      );

  List<Widget> _rows(Map<String, dynamic> d) {
    final clinic = d['clinic'], cal = d['calendar'], missed = d['missed'], agent = d['agent'];
    final failed = [for (final x in (d['failed'] as List? ?? const [])) '$x'];
    final out = <Widget>[];
    if (clinic is Map) {
      final n = _int(clinic['booked']), docs = _int(clinic['doctors']);
      final free = clinic['free'] is num ? clinic['free'] as num : 0;
      out.add(_row(
          Icons.local_hospital_outlined,
          n == 0 ? 'В клинике записей нет' : 'В клинике ${count(n, 'запись', 'записи', 'записей')}',
          n == 0
              ? ''
              : [
                  if (_int(clinic['first']) > 0) 'первичных ${_int(clinic['first'])}',
                  'ведут приём: $docs',
                  if (free > 0) 'свободно ${'${free == free.round() ? free.round() : free}'.replaceAll('.', ',')} ч',
                ].join(' · ')));
    }
    if (cal is Map) {
      final ev = _maps(cal['today']);
      out.add(_row(
          Icons.event_outlined,
          ev.isEmpty ? 'В календаре пусто' : 'В календаре ${count(ev.length, 'событие', 'события', 'событий')}',
          [for (final e in ev) '${e['all_day'] == true ? 'Весь день' : _hm(e['start'])}  ${e['title'] ?? ''}'].join('\n')));
    }
    if (missed is Map) {
      final n = _int(missed['n']);
      if (n > 0) {
        out.add(_row(
            Icons.phone_missed_outlined,
            'Без ответа ${count(n, 'звонок', 'звонка', 'звонков')}',
            [for (final c in _maps(missed['items'])) '${c['phone'] ?? ''}'].where((x) => x.isNotEmpty).join(', '),
            color: kWarn));
      }
    }
    if (agent is Map) {
      for (final q in _maps(agent['asks'])) {
        out.add(_row(Icons.help_outline, 'Агент ждёт вашего ответа', '${q['question'] ?? ''}',
            color: kWarn, onTap: () => openAgentThread(context, _int(q['thread']))));
      }
      for (final t in _maps(agent['unread'])) {
        out.add(_row(Icons.check_circle_outline, 'Агент закончил', '${t['title'] ?? ''}',
            color: kGood, onTap: () => openAgentThread(context, _int(t['id']))));
      }
    }
    const names = {'clinic': 'клиника', 'calendar': 'календарь', 'missed': 'звонки'};
    if (failed.isNotEmpty) {
      out.add(_row(Icons.cloud_off_outlined, 'Не ответили: ${failed.map((x) => names[x] ?? x).join(', ')}',
          'Нажмите обновление справа вверху', color: kMuted));
    }
    return out;
  }

  @override
  Widget build(BuildContext context) {
    if (!_show) return const SizedBox.shrink();
    final d = _d?['date'] == _today ? _d : null;
    return Card(
      clipBehavior: Clip.antiAlias,
      child: Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.only(left: 16, right: 4),
            child: Row(children: [
              Expanded(
                  child: Text(widget.always ? 'Сводка на сегодня' : 'Сегодня, ${ruDate(MorningCard.now())}',
                      style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15))),
              IconButton(
                tooltip: 'Обновить сводку',
                onPressed: _busy ? null : () => _load(fresh: true),
                icon: _busy
                    ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.refresh, size: 20, color: kMuted),
              ),
              if (!widget.always)
                IconButton(
                    tooltip: 'Убрать до завтра', onPressed: _hide, icon: const Icon(Icons.close, size: 20, color: kMuted)),
            ]),
          ),
          if (d != null) ..._rows(d),
          if (d == null && _error.isEmpty)
            const Padding(
                padding: EdgeInsets.fromLTRB(16, 0, 16, 8),
                child: Text('Собираю клинику, календарь и звонки…', style: TextStyle(color: kMuted, fontSize: 13))),
          if (_error.isNotEmpty)
            Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
                child: Text(_error, style: const TextStyle(color: kWarn, fontSize: 13))),
        ]),
      ),
    );
  }
}
