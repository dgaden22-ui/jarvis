import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'api.dart';
import 'ui.dart';

/// Камеры клиники (регистратор в клинике → Джарвис на компьютере → телефон).
/// Сетка обновляется раз в 5 с, только пока вкладка открыта и приложение на экране.
class CamsTab extends StatefulWidget {
  /// Номер этой вкладки внутри «Клиники» — чтобы не тянуть кадры, когда открыта другая.
  final int tabIndex;
  const CamsTab({super.key, required this.tabIndex});
  @override
  State<CamsTab> createState() => _CamsTabState();
}

class _CamsTabState extends State<CamsTab> with AutomaticKeepAliveClientMixin {
  List<Map<String, dynamic>> _items = [];
  final Map<int, Uint8List> _img = {};
  String _error = '';
  bool _busy = false, _loaded = false;
  Timer? _t;
  TabController? _tabs;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    _t = Timer.periodic(const Duration(seconds: 5), (_) => _tick());
    mainTab.addListener(_tick);
    appVisible.addListener(_tick);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final t = DefaultTabController.maybeOf(context);
    if (t != _tabs) {
      _tabs?.removeListener(_tick);
      _tabs = t;
      _tabs?.addListener(_tick);
    }
    WidgetsBinding.instance.addPostFrameCallback((_) => _tick());
  }

  @override
  void dispose() {
    _t?.cancel();
    _tabs?.removeListener(_tick);
    mainTab.removeListener(_tick);
    appVisible.removeListener(_tick);
    super.dispose();
  }

  bool get _visible =>
      mounted && mainTab.value == 1 && appVisible.value && (_tabs == null || _tabs!.index == widget.tabIndex) &&
      ModalRoute.of(context)?.isCurrent != false;

  Future<void> _tick() async {
    if (!_visible || _busy) return;
    _busy = true;
    try {
      final r = Map<String, dynamic>.from(await api.call('ccam_grid', {'w': 360, if (_items.isEmpty) 'first': true}, 70));
      if (!mounted) return;
      if (r['ok'] != true) {
        setState(() {
          _error = '${r['error'] ?? 'камеры недоступны'}';
          _loaded = true;
        });
        if (r['starting'] == true) Future.delayed(const Duration(seconds: 2), _tick);
        return;
      }
      final items = [for (final x in (r['items'] as List? ?? [])) Map<String, dynamic>.from(x)];
      for (final it in items) {
        final b = it['img'];
        if (b is String && b.isNotEmpty) _img[it['ch'] as int] = base64Decode(b);
      }
      setState(() {
        _items = items;
        _error = '';
        _loaded = true;
      });
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      _busy = false;
    }
  }

  Future<void> _rename(Map<String, dynamic> it) async {
    final c = TextEditingController(text: '${it['name'] ?? ''}');
    final name = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Камера ${it['ch']}'),
        content: TextField(controller: c, autofocus: true, decoration: const InputDecoration(hintText: 'Например: Ресепшен')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Отмена')),
          FilledButton(onPressed: () => Navigator.pop(ctx, c.text.trim()), child: const Text('Сохранить')),
        ],
      ),
    );
    if (name == null) return;
    try {
      await api.call('ccam_rename', {'ch': it['ch'], 'name': name}, 20);
      _tick();
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    if (!_loaded) {
      return Center(
          child: _error.isNotEmpty
              ? ErrorBox(_error, onRetry: _tick)
              : const Column(mainAxisSize: MainAxisSize.min, children: [
                  CircularProgressIndicator(),
                  SizedBox(height: 12),
                  Text('Подключаюсь к регистратору…', style: TextStyle(color: kMuted)),
                ]));
    }
    if (_items.isEmpty) return Center(child: ErrorBox(_error.isEmpty ? 'Камер нет' : _error, onRetry: _tick));
    return RefreshIndicator(
      onRefresh: _tick,
      child: GridView.builder(
        padding: const EdgeInsets.fromLTRB(10, 10, 10, 30),
        gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
            crossAxisCount: 2, mainAxisSpacing: 8, crossAxisSpacing: 8, childAspectRatio: 16 / 11),
        itemCount: _items.length + (_error.isNotEmpty ? 1 : 0),
        itemBuilder: (ctx, i) {
          if (i >= _items.length) {
            return Center(child: Text(_error, style: const TextStyle(color: kBad, fontSize: 12)));
          }
          final it = _items[i];
          final ch = it['ch'] as int;
          final img = _img[ch];
          return GestureDetector(
            onTap: () => Navigator.of(context).push(MaterialPageRoute(
                builder: (_) => CamView(items: _items, index: i), fullscreenDialog: true)),
            onLongPress: () => _rename(it),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: Stack(fit: StackFit.expand, children: [
                Container(color: kPanel),
                if (img != null) Image.memory(img, fit: BoxFit.cover, gaplessPlayback: true),
                if (img == null)
                  Center(
                      child: Padding(
                    padding: const EdgeInsets.all(8),
                    child: Text('${it['err'] ?? 'жду кадр…'}',
                        textAlign: TextAlign.center, style: const TextStyle(color: kMuted, fontSize: 11)),
                  )),
                Positioned(
                  left: 0,
                  right: 0,
                  bottom: 0,
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                    color: Colors.black54,
                    child: Text('${it['name']}',
                        maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 12)),
                  ),
                ),
              ]),
            ),
          );
        },
      ),
    );
  }
}

/// Одна камера крупно, «вживую» (кадр примерно раз в 0,7 с). Листается влево-вправо.
class CamView extends StatefulWidget {
  final List<Map<String, dynamic>> items;
  final int index;
  const CamView({super.key, required this.items, required this.index});
  @override
  State<CamView> createState() => _CamViewState();
}

class _CamViewState extends State<CamView> {
  late int _i = widget.index;
  Uint8List? _img;
  double _ts = 0;
  bool _hq = false, _run = true, _busy = false;
  String _err = '';
  int _gen = 0;

  Map<String, dynamic> get _it => widget.items[_i];

  @override
  void initState() {
    super.initState();
    appVisible.addListener(_resume);
    _loop();
  }

  @override
  void dispose() {
    _run = false;
    appVisible.removeListener(_resume);
    api.call('ccam_stop', {}, 10).catchError((_) => null);
    super.dispose();
  }

  void _resume() {
    if (appVisible.value) _loop();
  }

  Future<void> _loop() async {
    if (_busy) return;
    _busy = true;
    final gen = _gen;
    try {
      while (_run && mounted && appVisible.value && gen == _gen) {
        final t0 = DateTime.now();
        try {
          final r = Map<String, dynamic>.from(await api.call(
              'ccam_frame', {'ch': _it['ch'], 'q': _hq ? 'main' : 'sub', 'after': _ts}, 30));
          if (!mounted || gen != _gen) break;
          if (r['ok'] == true && r['img'] is String) {
            setState(() {
              _img = base64Decode(r['img']);
              _ts = (r['ts'] as num?)?.toDouble() ?? 0;
              _err = '';
            });
          } else {
            setState(() => _err = '${r['error'] ?? 'нет кадра'}');
            await Future.delayed(const Duration(seconds: 1));
          }
        } catch (e) {
          if (mounted) setState(() => _err = '$e');
          await Future.delayed(const Duration(seconds: 2));
        }
        final spent = DateTime.now().difference(t0).inMilliseconds;
        if (spent < 600) await Future.delayed(Duration(milliseconds: 600 - spent));
      }
    } finally {
      _busy = false;
    }
    if (_run && mounted && appVisible.value && gen != _gen) _loop();
  }

  void _go(int d) {
    final n = widget.items.length;
    setState(() {
      _i = (_i + d + n) % n;
      _img = null;
      _ts = 0;
      _err = '';
      _gen++;
    });
    _loop();
  }

  void _quality(bool hq) {
    setState(() {
      _hq = hq;
      _ts = 0;
      _gen++;
    });
    _loop();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        title: Text('${_it['name']}'),
        actions: [
          TextButton(
            onPressed: () => _quality(!_hq),
            child: Text(_hq ? 'Высокое' : 'Обычное', style: const TextStyle(color: kAccent)),
          ),
        ],
      ),
      body: GestureDetector(
        onHorizontalDragEnd: (d) {
          final v = d.primaryVelocity ?? 0;
          if (v.abs() > 300) _go(v < 0 ? 1 : -1);
        },
        child: Column(children: [
          Expanded(
            child: Center(
              child: _img == null
                  ? Column(mainAxisSize: MainAxisSize.min, children: [
                      if (_err.isEmpty) const CircularProgressIndicator(),
                      if (_err.isNotEmpty) Text(_err, style: const TextStyle(color: kWarn), textAlign: TextAlign.center),
                    ])
                  : InteractiveViewer(
                      maxScale: 5,
                      child: Image.memory(_img!, fit: BoxFit.contain, gaplessPlayback: true),
                    ),
            ),
          ),
          if (_err.isNotEmpty && _img != null)
            Padding(
                padding: const EdgeInsets.all(6),
                child: Text(_err, style: const TextStyle(color: kWarn, fontSize: 12))),
          SafeArea(
            top: false,
            child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
              IconButton(icon: const Icon(Icons.chevron_left, size: 32), onPressed: () => _go(-1)),
              Text('${_i + 1} из ${widget.items.length}', style: const TextStyle(color: kMuted)),
              IconButton(icon: const Icon(Icons.chevron_right, size: 32), onPressed: () => _go(1)),
            ]),
          ),
        ]),
      ),
    );
  }
}
