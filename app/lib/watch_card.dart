import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';

import 'api.dart';
import 'ui.dart';

/// «Наблюдения»: за какими трансляциями Джарвис сейчас следит (встроенный браузер или Chrome),
/// что видно на последнем кадре, сколько было совпадений; кадр, «Стоп», новое наблюдение.
class WatchCard extends StatefulWidget {
  const WatchCard({super.key});
  @override
  State<WatchCard> createState() => _WatchCardState();
}

class _WatchCardState extends State<WatchCard> {
  List<Map<String, dynamic>> _items = [];
  String _error = '';
  bool _loaded = false, _busy = false;
  Timer? _t;

  @override
  void initState() {
    super.initState();
    _load();
    _t = Timer.periodic(const Duration(seconds: 20), (_) {
      if (mainTab.value == 2 && appVisible.value) _load();
    });
    mainTab.addListener(_onTab);
  }

  @override
  void dispose() {
    _t?.cancel();
    mainTab.removeListener(_onTab);
    super.dispose();
  }

  void _onTab() {
    if (mainTab.value == 2) _load();
  }

  Future<void> _load() async {
    if (_busy) return;
    _busy = true;
    try {
      final r = Map<String, dynamic>.from(await api.call('watch_list', {}, 20));
      if (!mounted) return;
      setState(() {
        _items = [for (final x in (r['items'] as List? ?? [])) Map<String, dynamic>.from(x)];
        _error = '';
        _loaded = true;
      });
    } catch (e) {
      if (mounted) setState(() {
        _error = '$e';
        _loaded = true;
      });
    } finally {
      _busy = false;
    }
  }

  Future<void> _stop(String id) async {
    try {
      final r = await api.call('watch_stop', {'id': id}, 30);
      if (mounted && r is Map && '${r['text'] ?? ''}'.isNotEmpty) toast(context, '${r['text']}');
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
    _load();
  }

  Future<void> _shot(Map<String, dynamic> it) async {
    showDialog(
      context: context,
      builder: (ctx) => Dialog(
        insetPadding: const EdgeInsets.all(10),
        child: FutureBuilder(
          future: api.call('watch_shot', {'id': it['id'], 'w': 1000}, 30),
          builder: (ctx, snap) {
            if (snap.hasError) return Padding(padding: const EdgeInsets.all(20), child: Text('${snap.error}'));
            if (!snap.hasData) return const SizedBox(height: 200, child: Center(child: CircularProgressIndicator()));
            final img = base64Decode('${(snap.data as Map)['img']}');
            return Column(mainAxisSize: MainAxisSize.min, children: [
              InteractiveViewer(maxScale: 5, child: Image.memory(img)),
              Padding(
                padding: const EdgeInsets.all(10),
                child: Text('${it['seen'] ?? ''}', style: const TextStyle(color: kMuted, fontSize: 12)),
              ),
            ]);
          },
        ),
      ),
    );
  }

  Future<void> _add() async {
    final c = TextEditingController();
    var chrome = false;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => AlertDialog(
          title: const Text('Новое наблюдение'),
          content: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(
              controller: c,
              autofocus: true,
              maxLines: 3,
              minLines: 1,
              decoration: const InputDecoration(hintText: 'Что ждать на экране, например: в списке появится Иванов Иван'),
            ),
            const SizedBox(height: 8),
            SegmentedButton<bool>(
              segments: const [
                ButtonSegment(value: false, label: Text('Браузер Джарвиса')),
                ButtonSegment(value: true, label: Text('Chrome')),
              ],
              selected: {chrome},
              onSelectionChanged: (v) => set(() => chrome = v.first),
            ),
            const SizedBox(height: 6),
            Text(chrome ? 'Возьмётся вкладка, открытая сейчас в Chrome на компьютере.' : 'Возьмётся вкладка, открытая сейчас во встроенном браузере.',
                style: const TextStyle(color: kMuted, fontSize: 12)),
          ]),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Отмена')),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Следить')),
          ],
        ),
      ),
    );
    if (ok != true || c.text.trim().isEmpty) return;
    try {
      final r = await api.call('watch_start', {'cond': c.text.trim(), 'src': chrome ? 'chrome' : 'builtin'}, 60);
      if (mounted && r is Map) toast(context, '${r['text'] ?? 'Слежу'}');
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
    _load();
  }

  String _ago(dynamic ts) {
    if (ts is! num || ts <= 0) return 'ещё не смотрел';
    final s = DateTime.now().millisecondsSinceEpoch / 1000 - ts;
    if (s < 60) return 'только что';
    return '${(s / 60).floor()} мин назад';
  }

  @override
  Widget build(BuildContext context) {
    if (!_loaded) return const SizedBox();
    if (_error.isNotEmpty && _items.isEmpty) {
      // старый Джарвис на компьютере без этой команды — карточку просто не показываем
      if (_error.contains('неизвестная команда') || _error.contains('не загружено')) return const SizedBox();
    }
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 8, 6, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            const Icon(Icons.visibility_outlined, size: 18, color: kAccent),
            const SizedBox(width: 8),
            Expanded(child: Text(_items.isEmpty ? 'Наблюдений нет' : 'Наблюдения: ${_items.length}')),
            if (_items.length > 1)
              TextButton(onPressed: () => _stop('all'), child: const Text('Стоп все', style: TextStyle(color: kBad))),
            IconButton(tooltip: 'Новое наблюдение', icon: const Icon(Icons.add), onPressed: _add),
          ]),
          if (_error.isNotEmpty) Text(_error, style: const TextStyle(color: kBad, fontSize: 12)),
          for (final it in _items)
            Padding(
              padding: const EdgeInsets.only(top: 4, right: 4),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Padding(
                  padding: const EdgeInsets.only(top: 3, right: 8),
                  child: Icon(it['src'] == 'chrome' ? Icons.travel_explore : Icons.public,
                      size: 16, color: it['match'] == true ? kGood : (it['ok'] == false ? kWarn : kMuted)),
                ),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('${it['cond']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                    Text(
                        [
                          it['src'] == 'chrome' ? 'Chrome' : 'браузер Джарвиса',
                          'каждые ${it['interval']} с',
                          'смотрел ${_ago(it['looked_at'])}',
                          if ((it['hits'] ?? 0) > 0) 'совпадений ${it['hits']}',
                        ].join(' · '),
                        style: const TextStyle(color: kMuted, fontSize: 12)),
                    if (it['match'] == true && '${it['details'] ?? ''}'.isNotEmpty)
                      Text('${it['details']}', style: const TextStyle(color: kGood, fontSize: 12))
                    else if ('${it['note'] ?? ''}'.isNotEmpty && it['note'] != 'кадр не изменился')
                      Text('${it['note']}', style: const TextStyle(color: kWarn, fontSize: 12))
                    else if ('${it['seen'] ?? ''}'.isNotEmpty)
                      Text('${it['seen']}', style: const TextStyle(fontSize: 12), maxLines: 2, overflow: TextOverflow.ellipsis),
                  ]),
                ),
                if (it['has_shot'] == true)
                  IconButton(
                      visualDensity: VisualDensity.compact,
                      tooltip: 'Последний кадр',
                      icon: const Icon(Icons.image_outlined, size: 20),
                      onPressed: () => _shot(it)),
                IconButton(
                    visualDensity: VisualDensity.compact,
                    tooltip: 'Остановить',
                    icon: const Icon(Icons.stop_circle_outlined, size: 20, color: kBad),
                    onPressed: () => _stop('${it['id']}')),
              ]),
            ),
        ]),
      ),
    );
  }
}
