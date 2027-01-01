import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'ui.dart';

/// «Сон и здоровье» во вкладке «Сегодня» (11.12.2026).
/// Данные часов берутся из Health Connect на телефоне (HealthSync.kt) и уходят на ПК (health_push);
/// карточка показывает то, что уже лежит на ПК (health_get), — так телефон и Джарвис видят одно и то же.
class HealthCard extends StatefulWidget {
  const HealthCard({super.key});
  @override
  State<HealthCard> createState() => _HealthCardState();
}

class _HealthCardState extends State<HealthCard> {
  static const _ch = MethodChannel('jarvis/native');
  String _status = '';            // ok / none / update / '' (ещё не знаем)
  List<String> _granted = [];
  Map<String, dynamic>? _d;
  String _error = '';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _refresh();
    appVisible.addListener(_onVisible);
  }

  @override
  void dispose() {
    appVisible.removeListener(_onVisible);
    super.dispose();
  }

  void _onVisible() {
    if (appVisible.value) _refresh();
  }

  Future<void> _refresh({bool force = false}) async {
    if (_busy) return;
    _busy = true;
    try {
      final st = Map<String, dynamic>.from(await _ch.invokeMethod<Map>('health.status') ?? {});
      _status = '${st['status'] ?? 'none'}';
      _granted = [for (final x in (st['granted'] as List? ?? [])) '$x'];
      if (_status == 'ok' && _granted.isNotEmpty) {
        await _ch.invokeMethod('health.sync', {'force': force});
      }
      final r = await api.call('health_get', {}, 20);
      if (!mounted) return;
      setState(() {
        _d = r is Map ? Map<String, dynamic>.from(r) : null;
        _error = '';
      });
    } on MissingPluginException {
      _status = 'none';
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      _busy = false;
      if (mounted) setState(() {});
    }
  }

  Future<void> _connect() async {
    if (_status != 'ok') {
      await _ch.invokeMethod('health.request');
      return;
    }
    final ok = await _ch.invokeMethod<bool>('health.request') ?? false;
    if (!mounted) return;
    if (!ok) {
      toast(context, 'Доступ не дан. Можно включить в настройках Health Connect.');
    } else {
      toast(context, 'Готово, забираю сон и шаги…');
    }
    await _refresh(force: true);
  }

  String _dur(num? min) {
    if (min == null) return '—';
    final m = min.round();
    return m >= 60 ? '${m ~/ 60} ч ${m % 60} мин' : '$m мин';
  }

  String _hm(num? ts) {
    if (ts == null) return '';
    final d = DateTime.fromMillisecondsSinceEpoch((ts * 1000).round());
    return '${d.hour}:${d.minute.toString().padLeft(2, '0')}';
  }

  Widget _connectBox() {
    final text = _status == 'none'
        ? 'На телефоне нет Health Connect. Установите его, затем в приложении часов включите передачу данных в Health Connect.'
        : _status == 'update'
            ? 'Health Connect нужно обновить.'
            : 'Джарвис будет брать сон, шаги и пульс из Health Connect (туда их пишет приложение часов) и рассказывать утром, как вы спали.';
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(text, style: const TextStyle(fontSize: 13)),
          const SizedBox(height: 10),
          FilledButton.icon(
            onPressed: _connect,
            icon: const Icon(Icons.watch_outlined),
            label: Text(_status == 'ok' ? 'Подключить сон и шаги' : 'Открыть Health Connect'),
          ),
        ]),
      ),
    );
  }

  Widget _week(List<Map<String, dynamic>> nights) {
    final last = nights.length > 7 ? nights.sublist(nights.length - 7) : nights;
    if (last.length < 2) return const SizedBox.shrink();
    const maxMin = 10 * 60.0;
    return Padding(
      padding: const EdgeInsets.only(top: 10),
      child: SizedBox(
        height: 70,
        child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
          for (final n in last)
            Expanded(
              child: Column(mainAxisAlignment: MainAxisAlignment.end, children: [
                Text(((n['minutes'] as num? ?? 0) / 60).toStringAsFixed(1),
                    style: const TextStyle(fontSize: 9, color: kMuted)),
                const SizedBox(height: 2),
                Container(
                  margin: const EdgeInsets.symmetric(horizontal: 3),
                  height: 40 * (((n['minutes'] as num? ?? 0) / maxMin).clamp(0.05, 1.0)).toDouble(),
                  decoration: BoxDecoration(
                    color: (n['minutes'] as num? ?? 0) < 6 * 60 ? kWarn : const Color(0xFFB6A8FF),
                    borderRadius: BorderRadius.circular(3),
                  ),
                ),
                const SizedBox(height: 2),
                Text('${n['wd'] ?? ''}', style: const TextStyle(fontSize: 9, color: kMuted)),
              ]),
            ),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final d = _d ?? {};
    final nights = [for (final x in (d['nights'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
    final days = [for (final x in (d['days'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
    final hasData = nights.isNotEmpty || days.isNotEmpty;
    final rows = <Widget>[const SectionTitle('Сон и здоровье')];
    if (_status.isEmpty && _d == null) {
      return const SizedBox.shrink();
    }
    if (_status != 'ok' || _granted.isEmpty) {
      rows.add(_connectBox());
      if (!hasData) return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: rows);
    }
    if (!hasData) {
      rows.add(Text(
          _error.isNotEmpty
              ? _error
              : 'Пока пусто. Проверьте, что приложение часов передаёт данные в Health Connect (в его настройках: «Health Connect» или «Связанные приложения»).',
          style: const TextStyle(color: kMuted, fontSize: 13)));
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: rows);
    }
    final n = d['last_night'] is Map ? Map<String, dynamic>.from(d['last_night'] as Map) : null;
    final t = d['today'] is Map ? Map<String, dynamic>.from(d['today'] as Map) : null;
    rows.add(Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            const Icon(Icons.nights_stay_outlined, color: Color(0xFFB6A8FF)),
            const SizedBox(width: 10),
            Expanded(
              child: n == null
                  ? const Text('Сон этой ночью ещё не пришёл', style: TextStyle(color: kMuted))
                  : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('Сон: ${_dur(n['minutes'] as num?)}',
                          style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
                      Text(
                          [
                            '${_hm(n['start'] as num?)}–${_hm(n['end'] as num?)}',
                            if (n['deep'] != null) 'глубокий ${_dur(n['deep'] as num?)}',
                            if (n['rem'] != null) 'быстрый ${_dur(n['rem'] as num?)}',
                            if (n['awake'] != null && (n['awake'] as num) >= 5) 'просыпались ${_dur(n['awake'] as num?)}',
                          ].join(' · '),
                          style: const TextStyle(fontSize: 12, color: kMuted)),
                    ]),
            ),
          ]),
          if (t != null) ...[
            const SizedBox(height: 10),
            Row(children: [
              const Icon(Icons.directions_walk, color: kAccent, size: 20),
              const SizedBox(width: 8),
              Text(t['steps'] != null ? '${t['steps']} шагов' : 'шагов нет'),
              const Spacer(),
              if (t['rhr'] != null || t['hr_avg'] != null) ...[
                const Icon(Icons.favorite_border, color: kBad, size: 18),
                const SizedBox(width: 6),
                Text(t['rhr'] != null ? 'в покое ${t['rhr']}' : 'пульс ~${t['hr_avg']}'),
              ],
            ]),
          ],
          _week(nights),
          if (d['note'] != null && '${d['note']}'.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text('${d['note']}', style: const TextStyle(fontSize: 12, color: kWarn)),
          ],
        ]),
      ),
    ));
    if (days.isEmpty && nights.isEmpty) return const SizedBox.shrink();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: rows);
  }
}
