import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'native.dart';
import 'ui.dart';
import 'voice_input.dart';

/// Вкладка «Заметки» (09.12.2026): галочка — выполнено → архив; надиктовать сразу несколько заметок —
/// Джарвис разобьёт их по отдельности (время → ещё и напоминание). Заметки из мессенджеров приходят сюда же
/// («Обвести» → «Заметка», «Поделиться → В заметки Джарвиса», голосом «запиши это в заметки»).
class NotesScreen extends StatefulWidget {
  const NotesScreen({super.key});
  @override
  State<NotesScreen> createState() => _NotesScreenState();
}

class _NotesScreenState extends State<NotesScreen> {
  final _input = TextEditingController();
  final _voice = VoiceInput();
  List<Map<String, dynamic>> _items = [];
  List<Map<String, dynamic>> _arch = [];
  bool _archive = false, _loading = false, _rec = false, _busy = false, _cached = false;
  String _error = '', _heard = '', _result = '';
  final _fading = <String>{}; // отмеченные галочкой — пока исчезают

  @override
  void initState() {
    super.initState();
    _fromCache();
    _load();
    mainTab.addListener(_onTab);
  }

  @override
  void dispose() {
    mainTab.removeListener(_onTab);
    _voice.cancel();
    _input.dispose();
    super.dispose();
  }

  void _onTab() {
    if (mainTab.value == 1) _load();
  }

  Future<void> _fromCache() async {
    final s = (await SharedPreferences.getInstance()).getString('notes_cache_v1');
    if (s == null || _items.isNotEmpty) return;
    try {
      final l = [for (final x in jsonDecode(s) as List) Map<String, dynamic>.from(x as Map)];
      if (mounted && _items.isEmpty) setState(() {
        _items = l;
        _cached = true;
      });
    } catch (_) {}
  }

  Future<void> _load() async {
    if (_loading) return;
    setState(() => _loading = true);
    try {
      final r = Map<String, dynamic>.from(await api.call('notes_list', {'archive': _archive}, 30));
      final l = [for (final x in (r['items'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
      if (!mounted) return;
      setState(() {
        if (_archive) {
          _arch = l;
        } else {
          _items = l;
          _cached = false;
        }
        _error = '';
      });
      if (!_archive) (await SharedPreferences.getInstance()).setString('notes_cache_v1', jsonEncode(l));
    } catch (e) {
      final s = '$e';
      if (mounted) {
        setState(() => _error = s.contains('неизвестная команда') ? 'Нужно обновить Джарвиса на компьютере' : s);
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<bool> _call(String m, Map<String, dynamic> p) async {
    try {
      final r = await api.call(m, p, 60);
      return !(r is Map && r['ok'] == false);
    } catch (e) {
      if (mounted) toast(context, '$e');
      return false;
    }
  }

  Future<void> _add() async {
    final t = _input.text.trim();
    if (t.isEmpty) return;
    _input.clear();
    FocusScope.of(context).unfocus();
    setState(() => _items.insert(0, {'i': -1, 'when': 'сейчас', 'text': t}));
    await _call('notes_add', {'text': t});
    await _load();
  }

  Future<void> _done(Map<String, dynamic> n) async {
    final key = '${n['i']}|${n['text']}';
    setState(() => _fading.add(key));
    final ok = await _call('notes_done', {'i': n['i'], 'text': n['text']});
    await Future.delayed(const Duration(milliseconds: 250));
    if (!mounted) return;
    setState(() => _fading.remove(key));
    if (ok) {
      messengerOf(context)?.showSnackBar(SnackBar(
        content: Text('В архиве: ${n['text']}', maxLines: 1, overflow: TextOverflow.ellipsis),
        duration: const Duration(seconds: 4),
      ));
    }
    await _load();
  }

  ScaffoldMessengerState? messengerOf(BuildContext c) => ScaffoldMessenger.maybeOf(c);

  Future<void> _edit(Map<String, dynamic> n) async {
    final c = TextEditingController(text: '${n['text']}');
    final v = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Заметка'),
        content: TextField(controller: c, autofocus: true, maxLines: 6, minLines: 1),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Отмена')),
          FilledButton(onPressed: () => Navigator.pop(ctx, c.text.trim()), child: const Text('Сохранить')),
        ],
      ),
    );
    if (v == null || v.isEmpty || v == n['text']) return;
    await _call('notes_edit', {'i': n['i'], 'text': n['text'], 'new': v});
    await _load();
  }

  Future<void> _menu(Map<String, dynamic> n) async {
    final a = await showModalBottomSheet<String>(
      context: context,
      builder: (ctx) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          if (!_archive) ListTile(leading: const Icon(Icons.edit_outlined), title: const Text('Изменить'), onTap: () => Navigator.pop(ctx, 'edit')),
          if (!_archive) ListTile(leading: const Icon(Icons.check), title: const Text('Выполнено'), onTap: () => Navigator.pop(ctx, 'done')),
          if (_archive) ListTile(leading: const Icon(Icons.undo), title: const Text('Вернуть в заметки'), onTap: () => Navigator.pop(ctx, 'restore')),
          ListTile(leading: const Icon(Icons.delete_outline, color: kBad), title: const Text('Удалить'), onTap: () => Navigator.pop(ctx, 'del')),
        ]),
      ),
    );
    switch (a) {
      case 'edit':
        await _edit(n);
      case 'done':
        await _done(n);
      case 'restore':
        await _call('notes_restore', {'id': n['id']});
        await _load();
      case 'del':
        await _call('notes_del', _archive ? {'id': n['id']} : {'i': n['i'], 'text': n['text']});
        await _load();
    }
  }

  // ------------------------------------------------------------ голос
  Future<void> _mic() async {
    if (_rec) {
      await _voice.done();
      return;
    }
    await native.wakePause(200);
    setState(() {
      _rec = true;
      _heard = '';
      _result = '';
    });
    final ok = await _voice.start(
      minSilence: 4,
      onText: (t) => mounted ? setState(() => _heard = t) : null,
      onFinish: (t) {
        native.wakeResume();
        if (!mounted) return;
        setState(() => _rec = false);
        if (t.trim().isNotEmpty) _sendVoice(t.trim());
      },
    );
    if (!ok && mounted) {
      setState(() => _rec = false);
      native.wakeResume();
      toast(context, 'Микрофон недоступен');
    }
  }

  Future<void> _sendVoice(String t) async {
    setState(() {
      _busy = true;
      _heard = t;
    });
    try {
      final r = Map<String, dynamic>.from(await api.call('notes_voice', {'text': t}, 180));
      setState(() => _result = '${r['text'] ?? 'Записал'}');
    } catch (e) {
      final s = '$e';
      setState(() => _result = s.contains('неизвестная команда') ? 'Нужно обновить Джарвиса на компьютере' : 'Не получилось: $s');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
    await _load();
    Future.delayed(const Duration(seconds: 6), () {
      if (mounted && !_rec && !_busy) setState(() => _heard = _result = '');
    });
  }

  // ------------------------------------------------------------ экран
  @override
  Widget build(BuildContext context) {
    final list = _archive ? _arch : _items;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Заметки'),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: 10),
            child: SegmentedButton<bool>(
              showSelectedIcon: false,
              style: const ButtonStyle(visualDensity: VisualDensity.compact),
              segments: const [
                ButtonSegment(value: false, label: Text('Активные')),
                ButtonSegment(value: true, label: Text('Архив')),
              ],
              selected: {_archive},
              onSelectionChanged: (s) {
                setState(() => _archive = s.first);
                _load();
              },
            ),
          ),
        ],
      ),
      floatingActionButton: _archive
          ? null
          : FloatingActionButton.extended(
              onPressed: _busy ? null : _mic,
              backgroundColor: _rec ? kBad : kAccent,
              icon: Icon(_rec ? Icons.stop : Icons.mic),
              label: Text(_rec ? 'Готово' : 'Надиктовать'),
            ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(14, 6, 14, 100),
          children: [
            if (_loading) const LinearProgressIndicator(minHeight: 2),
            if (_error.isNotEmpty) Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Text(_cached ? 'Нет связи — заметки с прошлого раза' : _error, style: const TextStyle(color: kBad, fontSize: 13)),
            ),
            if (!_archive) ...[
              TextField(
                controller: _input,
                textInputAction: TextInputAction.done,
                minLines: 1,
                maxLines: 4,
                decoration: InputDecoration(
                  hintText: 'Новая заметка',
                  isDense: true,
                  suffixIcon: IconButton(icon: const Icon(Icons.add), onPressed: _add),
                ),
                onSubmitted: (_) => _add(),
              ),
              if (_rec || _busy || _heard.isNotEmpty || _result.isNotEmpty)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      Text(_rec ? 'Слушаю — говорите сколько угодно заметок подряд, паузы не мешают' : _busy ? 'Раскладываю по заметкам…' : '',
                          style: const TextStyle(color: kMuted, fontSize: 12)),
                      if (_heard.isNotEmpty) Text(_heard),
                      if (_busy) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator(minHeight: 2)),
                      if (_result.isNotEmpty) Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Text(_result, style: const TextStyle(color: kGood)),
                      ),
                    ]),
                  ),
                ),
              const SizedBox(height: 6),
            ],
            if (list.isEmpty && !_loading)
              Padding(
                padding: const EdgeInsets.only(top: 30),
                child: Text(
                    _archive
                        ? 'Архив пуст. Сюда попадают заметки, отмеченные галочкой.'
                        : 'Заметок нет.\nИз мессенджера: «Обвести» → «📝 Заметка», или «Поделиться» → «В заметки Джарвиса», '
                            'или голосом: «Джарвис, запиши это в заметки».',
                    textAlign: TextAlign.center,
                    style: const TextStyle(color: kMuted)),
              ),
            for (final n in list) _tile(n),
          ],
        ),
      ),
    );
  }

  Widget _tile(Map<String, dynamic> n) {
    final fading = _fading.contains('${n['i']}|${n['text']}');
    final sub = _archive ? 'выполнено ${n['done_s'] ?? ''}' : '${n['when'] ?? ''}';
    return AnimatedOpacity(
      duration: const Duration(milliseconds: 250),
      opacity: fading ? 0.3 : 1,
      child: Card(
        child: ListTile(
          dense: true,
          leading: _archive
              ? const Icon(Icons.check_circle, color: kGood)
              : Checkbox(value: fading, onChanged: fading ? null : (_) => _done(n)),
          title: Text('${n['text']}',
              style: _archive || fading
                  ? const TextStyle(decoration: TextDecoration.lineThrough, color: kMuted)
                  : null),
          subtitle: sub.trim().isEmpty ? null : Text(sub, style: const TextStyle(color: kMuted, fontSize: 12)),
          onTap: _archive ? () => _menu(n) : () => _edit(n),
          onLongPress: () => _menu(n),
        ),
      ),
    );
  }
}
