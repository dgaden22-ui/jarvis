import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'api.dart';
import 'ui.dart';

/// Встроенный браузер Джарвиса (работает на компьютере, browser_core.py).
/// Карточка на вкладке «Джарвис»: ход агента, снимок экрана, «да/нет» на подтверждения, задание, «стоп».
/// Полноэкранный живой режим: страница под размер телефона, касания, прокрутка, ввод текста.
class BrowserState extends ChangeNotifier {
  Map<String, dynamic> st = {};
  Uint8List? shot;
  bool busy = false;
  Timer? _t;
  int _subs = 0;
  bool live = false;
  DateTime _lastShot = DateTime(2000);

  bool get running => st['running'] == true;
  Map<String, dynamic>? get agent => st['agent'] is Map ? Map<String, dynamic>.from(st['agent']) : null;
  bool get agentBrowser => agent != null && agent!['browser'] == true;
  List<Map<String, dynamic>> get pending =>
      [for (final p in (st['pending'] as List? ?? [])) Map<String, dynamic>.from(p)];
  bool get show => running || agentBrowser || pending.isNotEmpty;

  void subscribe() {
    _subs++;
    _t ??= Timer.periodic(const Duration(milliseconds: 1500), (_) => poll());
    poll();
  }

  void unsubscribe() {
    if (_subs > 0) _subs--;
    if (_subs == 0) {
      _t?.cancel();
      _t = null;
    }
  }

  Future<void> poll() async {
    // не опрашиваем компьютер, пока приложение свёрнуто или открыта не вкладка «Джарвис» (раньше — раз в 1,5 с всегда)
    if (busy || !api.paired || live || !appVisible.value || mainTab.value != 0) return;
    busy = true;
    try {
      final r = await api.call('browser_state', {}, 15);
      if (r is Map) st = Map<String, dynamic>.from(r);
      final needShot = running && (agentBrowser || pending.isNotEmpty) &&
          DateTime.now().difference(_lastShot).inMilliseconds > 1800;
      if (needShot) await fetchShot(480);
      notifyListeners();
    } catch (_) {
    } finally {
      busy = false;
    }
  }

  Future<void> fetchShot(int w, {bool start = false}) async {
    try {
      final r = await api.call('browser_shot', {'w': w, 'q': 55, 'start': start}, 30);
      if (r is Map && r['img'] != null) {
        shot = base64Decode('${r['img']}');
        _lastShot = DateTime.now();
      }
    } catch (_) {}
  }

  Future<String> answer(String id, bool yes) async {
    try {
      await api.call('browser_answer', {'id': id, 'yes': yes}, 15);
      st['pending'] = pending.where((p) => p['id'] != id).toList();
      notifyListeners();
      return yes ? 'Разрешил' : 'Отказал';
    } catch (e) {
      return '$e';
    }
  }

  Future<String> task(String text) async {
    try {
      final r = await api.call('browser_task', {'task': text}, 120);
      poll();
      return r is Map ? '${r['say'] ?? 'Поручил'}' : 'Поручил';
    } catch (e) {
      return '$e';
    }
  }

  Future<void> stop() async {
    try {
      await api.call('browser_stop', {}, 15);
    } catch (_) {}
    poll();
  }
}

final browserState = BrowserState();

/// Карточка на вкладке «Джарвис» — появляется, когда браузер открыт или работает агент браузера.
class BrowserCard extends StatefulWidget {
  const BrowserCard({super.key});
  @override
  State<BrowserCard> createState() => _BrowserCardState();
}

class _BrowserCardState extends State<BrowserCard> {
  final _task = TextEditingController();
  bool _open = false;

  @override
  void initState() {
    super.initState();
    browserState.addListener(_ch);
    browserState.subscribe();
  }

  @override
  void dispose() {
    browserState.removeListener(_ch);
    browserState.unsubscribe();
    _task.dispose();
    super.dispose();
  }

  void _ch() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final b = browserState;
    if (!b.show) return const SizedBox.shrink();
    final a = b.agent;
    final steps = [for (final s in (a?['steps'] as List? ?? [])) '$s'];
    return Card(
      margin: const EdgeInsets.fromLTRB(10, 6, 10, 2),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 8, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Icon(Icons.public, size: 18, color: b.agentBrowser ? kGood : kAccent),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                b.agentBrowser ? 'Браузер: работает агент' : (b.st['title']?.toString().isNotEmpty == true ? '${b.st['title']}' : 'Браузер'),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontWeight: FontWeight.w500),
              ),
            ),
            if (b.agentBrowser)
              IconButton(
                tooltip: 'Остановить агента',
                icon: const Icon(Icons.stop_circle_outlined, color: kBad),
                onPressed: () => b.stop(),
              ),
            IconButton(
              tooltip: 'Открыть во весь экран',
              icon: const Icon(Icons.open_in_full, size: 20),
              onPressed: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const BrowserLive())),
            ),
            IconButton(
              tooltip: _open ? 'Свернуть' : 'Подробнее',
              icon: Icon(_open ? Icons.expand_less : Icons.expand_more),
              onPressed: () {
                setState(() => _open = !_open);
                if (_open) b.fetchShot(480).then((_) => _ch());
              },
            ),
          ]),
          if (steps.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(left: 26, bottom: 4),
              child: Text('● ${steps.last}', maxLines: 2, overflow: TextOverflow.ellipsis,
                  style: const TextStyle(color: kGood, fontSize: 12)),
            ),
          for (final p in b.pending)
            Container(
              margin: const EdgeInsets.only(top: 6, bottom: 4),
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                  border: Border.all(color: kWarn.withOpacity(.6)), borderRadius: BorderRadius.circular(8)),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Text('${p['text']}', style: const TextStyle(fontSize: 13)),
                const SizedBox(height: 8),
                Row(mainAxisAlignment: MainAxisAlignment.end, children: [
                  TextButton(onPressed: () => _say(b.answer('${p['id']}', false)), child: const Text('Нет')),
                  const SizedBox(width: 6),
                  FilledButton(onPressed: () => _say(b.answer('${p['id']}', true)), child: const Text('Да')),
                ]),
              ]),
            ),
          if ((_open || b.agentBrowser || b.pending.isNotEmpty) && b.shot != null)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: GestureDetector(
                onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const BrowserLive())),
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(6),
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxHeight: 220),
                    child: Image.memory(b.shot!, gaplessPlayback: true, fit: BoxFit.cover, alignment: Alignment.topCenter),
                  ),
                ),
              ),
            ),
          if (_open)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: TextField(
                controller: _task,
                textInputAction: TextInputAction.send,
                decoration: const InputDecoration(
                    isDense: true, hintText: 'Задание браузеру: «найди…», «сравни…», «скачай…»'),
                onSubmitted: (v) {
                  if (v.trim().isEmpty) return;
                  _task.clear();
                  _say(b.task(v.trim()));
                },
              ),
            ),
        ]),
      ),
    );
  }

  void _say(Future<String> f) async {
    final t = await f;
    if (mounted) toast(context, t);
  }
}

/// Полноэкранный живой режим: страница подстраивается под экран телефона, касания и прокрутка идут в браузер.
class BrowserLive extends StatefulWidget {
  const BrowserLive({super.key});
  @override
  State<BrowserLive> createState() => _BrowserLiveState();
}

class _BrowserLiveState extends State<BrowserLive> {
  final _addr = TextEditingController();
  final _text = TextEditingController();
  Uint8List? _img;
  Timer? _t;
  bool _loading = false, _sized = false, _closing = false;
  Size _view = Size.zero;
  double _dragY = 0;
  String _err = '';

  @override
  void initState() {
    super.initState();
    browserState.live = true;
    browserState.addListener(_ch);
    _t = Timer.periodic(const Duration(milliseconds: 700), (_) => _tick());
  }

  @override
  void dispose() {
    _t?.cancel();
    browserState.live = false;
    browserState.removeListener(_ch);
    api.call('browser_mobile', {'on': false}, 60).catchError((_) => null);
    _addr.dispose();
    _text.dispose();
    super.dispose();
  }

  void _ch() {
    if (mounted) setState(() {});
  }

  Future<void> _size(Size s) async {
    if (_sized || s.width < 50) return;
    _sized = true;
    try {
      await api.call('browser_mobile', {'on': true, 'w': s.width.round(), 'h': s.height.round()}, 120);
    } catch (e) {
      _err = '$e';
    }
  }

  int _n = 0;
  Future<void> _tick() async {
    if (_loading || _closing || !_sized || !mounted) return;
    _loading = true;
    try {
      final dpr = MediaQuery.of(context).devicePixelRatio;
      final w = (_view.width * dpr).clamp(320, 1080).round();
      final r = await api.call('browser_shot', {'w': w, 'q': 60, 'start': true}, 30);
      if (r is Map && r['img'] != null) {
        _img = base64Decode('${r['img']}');
        _err = '';
      }
      if (_n++ % 4 == 0) {
        final s = await api.call('browser_state', {}, 15);
        if (s is Map) {
          browserState.st = Map<String, dynamic>.from(s);
          if (!_addrFocus.hasFocus) _addr.text = '${s['url'] ?? ''}';
        }
      }
      if (mounted) setState(() {});
    } catch (e) {
      _err = '$e';
      if (mounted) setState(() {});
    } finally {
      _loading = false;
    }
  }

  final _addrFocus = FocusNode();

  void _send(List<Map<String, dynamic>> evs) {
    api.call('browser_input', {'events': evs}, 15).then((_) => Future.delayed(const Duration(milliseconds: 250), _tick));
  }

  Future<void> _nav(String a) async {
    try {
      await api.call('browser_nav', {'a': a}, 30);
    } catch (_) {}
    _tick();
  }

  @override
  Widget build(BuildContext context) {
    final b = browserState;
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 0,
        title: TextField(
          controller: _addr,
          focusNode: _addrFocus,
          style: const TextStyle(fontSize: 14),
          textInputAction: TextInputAction.go,
          decoration: const InputDecoration(isDense: true, hintText: 'Адрес или запрос'),
          onSubmitted: (v) async {
            try {
              await api.call('browser_open', {'url': v}, 60);
            } catch (_) {}
            _tick();
          },
        ),
        actions: [
          IconButton(icon: const Icon(Icons.arrow_back_ios_new, size: 18), tooltip: 'Назад', onPressed: () => _nav('back')),
          IconButton(icon: const Icon(Icons.refresh), tooltip: 'Обновить', onPressed: () => _nav('reload')),
          IconButton(
            icon: const Icon(Icons.history),
            tooltip: 'История',
            onPressed: () async {
              final url = await showModalBottomSheet<String>(
                context: context,
                isScrollControlled: true,
                backgroundColor: kBg,
                builder: (_) => const HistorySheet(),
              );
              if (url == null || url.isEmpty) return;
              try {
                await api.call('browser_open', {'url': url}, 60);
              } catch (e) {
                if (mounted) toast(context, '$e');
              }
              _tick();
            },
          ),
          if (b.agentBrowser)
            IconButton(icon: const Icon(Icons.stop_circle_outlined, color: kBad), tooltip: 'Стоп', onPressed: b.stop),
        ],
      ),
      body: Column(children: [
        Expanded(
          child: LayoutBuilder(builder: (ctx, c) {
            _view = Size(c.maxWidth, c.maxHeight);
            WidgetsBinding.instance.addPostFrameCallback((_) => _size(_view));
            return Stack(children: [
              Positioned.fill(
                child: GestureDetector(
                  onTapUp: (d) => _send([
                    {'t': 'tap', 'x': d.localPosition.dx / c.maxWidth, 'y': d.localPosition.dy / c.maxHeight}
                  ]),
                  onDoubleTapDown: (d) => _send([
                    {'t': 'tap', 'double': true, 'x': d.localPosition.dx / c.maxWidth, 'y': d.localPosition.dy / c.maxHeight}
                  ]),
                  onVerticalDragStart: (_) => _dragY = 0,
                  onVerticalDragUpdate: (d) => _dragY += d.delta.dy,
                  onVerticalDragEnd: (d) {
                    final v = d.primaryVelocity ?? 0;
                    final dy = -(_dragY + v * 0.15) / c.maxHeight;
                    _send([
                      {'t': 'swipe', 'dx': 0, 'dy': dy}
                    ]);
                  },
                  child: Container(
                    color: const Color(0xFF020A12),
                    alignment: Alignment.topCenter,
                    child: _img == null
                        ? const Center(child: Text('Подключаюсь к браузеру…', style: TextStyle(color: kMuted)))
                        : Image.memory(_img!, gaplessPlayback: true, fit: BoxFit.fill, width: c.maxWidth, height: c.maxHeight),
                  ),
                ),
              ),
              if (_err.isNotEmpty)
                Positioned(left: 10, right: 10, bottom: 10, child: _bubble(_err, kWarn)),
              for (final p in b.pending)
                Positioned(
                  left: 12,
                  right: 12,
                  top: 12,
                  child: Material(
                    color: kPanel,
                    borderRadius: BorderRadius.circular(10),
                    elevation: 8,
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        Text('${p['text']}'),
                        Row(mainAxisAlignment: MainAxisAlignment.end, children: [
                          TextButton(onPressed: () => b.answer('${p['id']}', false), child: const Text('Нет')),
                          FilledButton(onPressed: () => b.answer('${p['id']}', true), child: const Text('Да')),
                        ]),
                      ]),
                    ),
                  ),
                ),
            ]);
          }),
        ),
        SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(8, 6, 8, 6),
            child: Row(children: [
              Expanded(
                child: TextField(
                  controller: _text,
                  textInputAction: TextInputAction.send,
                  decoration: const InputDecoration(isDense: true, hintText: 'Текст в поле на странице (сначала коснитесь поля)'),
                  onSubmitted: (v) {
                    _send([
                      {'t': 'txt', 's': v},
                      {'t': 'k', 'key': 'Enter'}
                    ]);
                    _text.clear();
                  },
                ),
              ),
              IconButton(
                tooltip: 'Вписать без Enter',
                icon: const Icon(Icons.keyboard_return),
                onPressed: () {
                  if (_text.text.isEmpty) return;
                  _send([
                    {'t': 'txt', 's': _text.text}
                  ]);
                  _text.clear();
                },
              ),
              IconButton(
                tooltip: 'Стереть символ',
                icon: const Icon(Icons.backspace_outlined),
                onPressed: () => _send([
                  {'t': 'k', 'key': 'Backspace'}
                ]),
              ),
            ]),
          ),
        ),
      ]),
    );
  }

  Widget _bubble(String t, Color c) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        decoration: BoxDecoration(color: kPanel, borderRadius: BorderRadius.circular(16), border: Border.all(color: c)),
        child: Text(t, style: TextStyle(color: c, fontSize: 12)),
      );
}


/// История встроенного браузера на компьютере: поиск, по дням; нажатие — открыть страницу, ✕ — убрать из истории.
class HistorySheet extends StatefulWidget {
  const HistorySheet({super.key});
  @override
  State<HistorySheet> createState() => _HistorySheetState();
}

class _HistorySheetState extends State<HistorySheet> {
  final _q = TextEditingController();
  List<Map<String, dynamic>> _items = [];
  String _error = '';
  bool _busy = true;
  Timer? _deb;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _deb?.cancel();
    _q.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() => _busy = true);
    try {
      final r = await api.call('browser_history', {'q': _q.text.trim(), 'limit': 300}, 20);
      if (!mounted) return;
      setState(() {
        _items = [for (final x in ((r as Map)['items'] as List? ?? [])) Map<String, dynamic>.from(x)];
        _error = '';
      });
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _remove(String url) async {
    try {
      await api.call('browser_history_remove', {'url': url}, 20);
    } catch (_) {}
    _load();
  }

  String _day(DateTime d) {
    final now = DateTime.now();
    final k = DateTime(now.year, now.month, now.day).difference(DateTime(d.year, d.month, d.day)).inDays;
    if (k == 0) return 'Сегодня';
    if (k == 1) return 'Вчера';
    final s = ruDate(d);
    return s[0].toUpperCase() + s.substring(1);
  }

  String _host(String u) {
    final h = Uri.tryParse(u)?.host ?? '';
    return h.startsWith('www.') ? h.substring(4) : h;
  }

  @override
  Widget build(BuildContext context) {
    final rows = <Widget>[];
    var last = '';
    for (final h in _items) {
      final d = DateTime.fromMillisecondsSinceEpoch((((h['t'] as num?) ?? 0) * 1000).round());
      final dn = _day(d);
      if (dn != last) {
        rows.add(SectionTitle(dn));
        last = dn;
      }
      final url = '${h['url']}';
      final title = '${h['title'] ?? ''}'.trim();
      rows.add(ListTile(
        dense: true,
        contentPadding: const EdgeInsets.only(left: 4),
        leading: Text('${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}',
            style: const TextStyle(color: kMuted, fontSize: 12)),
        minLeadingWidth: 36,
        title: Text(title.isEmpty ? _host(url) : title, maxLines: 1, overflow: TextOverflow.ellipsis),
        subtitle: Text(_host(url), style: const TextStyle(color: kMuted, fontSize: 11)),
        trailing: IconButton(icon: const Icon(Icons.close, size: 18), tooltip: 'Убрать из истории', onPressed: () => _remove(url)),
        onTap: () => Navigator.pop(context, url),
      ));
    }
    return SafeArea(
      child: SizedBox(
        height: MediaQuery.of(context).size.height * .8,
        child: Column(children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 4),
            child: TextField(
              controller: _q,
              decoration: const InputDecoration(isDense: true, prefixIcon: Icon(Icons.search), hintText: 'Поиск по названию или адресу'),
              onChanged: (_) {
                _deb?.cancel();
                _deb = Timer(const Duration(milliseconds: 350), _load);
              },
            ),
          ),
          if (_busy) const LinearProgressIndicator(minHeight: 2),
          if (_error.isNotEmpty) Padding(padding: const EdgeInsets.all(10), child: Text(_error, style: const TextStyle(color: kBad))),
          Expanded(
            child: _items.isEmpty && !_busy
                ? Center(child: Text(_q.text.isEmpty ? 'История пока пустая' : 'Ничего не нашлось', style: const TextStyle(color: kMuted)))
                : ListView(padding: const EdgeInsets.fromLTRB(10, 0, 10, 20), children: rows),
          ),
        ]),
      ),
    );
  }
}
