import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'ui.dart';

/// Шторка слева: «Новый чат», поиск, чаты и проекты — тот же список, что в окне Джарвиса на компьютере.
///
/// 08.12.2026 (как в ChatGPT): закреплённые чаты наверху, остальные по датам (Сегодня, Вчера, 7 дней…),
/// долгое нажатие — закрепить, переименовать, перенести в проект, удалить; поиск и по тексту переписки;
/// список хранится на телефоне и виден без связи.
class ChatDrawer extends StatefulWidget {
  final String? currentId;
  final void Function(String id) onOpen;
  final void Function(String? projectId) onNew;
  final void Function(String id)? onDeleted;
  final void Function(String id, String title)? onRenamed;
  const ChatDrawer({
    super.key,
    required this.currentId,
    required this.onOpen,
    required this.onNew,
    this.onDeleted,
    this.onRenamed,
  });

  @override
  State<ChatDrawer> createState() => _ChatDrawerState();
}

const _kCache = 'drawer_cache_v1';
const _kPins = 'pinned_chats';
const _months = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];

class _ChatDrawerState extends State<ChatDrawer> {
  List<Map<String, dynamic>> _projects = [];
  List<Map<String, dynamic>> _items = [];
  Set<String> _pins = {};
  String _error = '';
  bool _loading = true;
  bool _cached = false; // показан сохранённый список (нет связи)
  String _q = '';

  // поиск по тексту переписки (на компьютере)
  Timer? _debounce;
  List<Map<String, dynamic>> _found = [];
  bool _searching = false;
  String _foundFor = '';
  String _searchNote = '';

  @override
  void initState() {
    super.initState();
    _restore().then((_) => _load());
  }

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  Future<void> _restore() async {
    final sp = await SharedPreferences.getInstance();
    _pins = (sp.getStringList(_kPins) ?? const []).toSet();
    final raw = sp.getString(_kCache);
    if (raw != null && raw.isNotEmpty) {
      try {
        _apply(Map<String, dynamic>.from(jsonDecode(raw) as Map));
        _loading = _items.isEmpty;
      } catch (_) {}
    }
    if (mounted) setState(() {});
  }

  void _apply(Map<String, dynamic> r) {
    _projects = [for (final x in (r['projects'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
    _items = [for (final x in (r['items'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
  }

  Future<void> _save() async {
    final sp = await SharedPreferences.getInstance();
    await sp.setString(_kCache, jsonEncode({'projects': _projects, 'items': _items}));
  }

  Future<void> _savePins() async {
    final sp = await SharedPreferences.getInstance();
    await sp.setStringList(_kPins, _pins.toList());
  }

  Future<void> _load() async {
    if (!mounted) return;
    setState(() {
      _loading = true;
      _error = '';
    });
    try {
      final r = Map<String, dynamic>.from(await api.call('chats_list', {}, 30));
      if (!mounted) return;
      setState(() {
        _apply(r);
        _cached = false;
        // закреплённые, которых больше нет на компьютере, забываем
        final ids = {for (final c in _items) '${c['id']}'};
        final before = _pins.length;
        _pins.removeWhere((id) => !ids.contains(id));
        if (_pins.length != before) _savePins();
      });
      _save();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        if (_items.isEmpty) {
          _error = '$e';
        } else {
          _cached = true;
        }
      });
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  // ------------------------------------------------------------------ даты
  DateTime? _dt(dynamic ts) => ts is num ? DateTime.fromMillisecondsSinceEpoch((ts * 1000).round()) : null;

  int _daysAgo(DateTime d) {
    final now = DateTime.now();
    return DateTime(now.year, now.month, now.day).difference(DateTime(d.year, d.month, d.day)).inDays;
  }

  String _when(dynamic ts) {
    final d = _dt(ts);
    if (d == null) return '';
    final days = _daysAgo(d);
    if (days == 0) return '${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';
    if (days == 1) return 'вчера';
    if (days < 7) return '$days дн. назад';
    return ruDate(d);
  }

  String _group(dynamic ts) {
    final d = _dt(ts);
    if (d == null) return 'Ранее';
    final days = _daysAgo(d);
    if (days <= 0) return 'Сегодня';
    if (days == 1) return 'Вчера';
    if (days < 7) return 'Последние 7 дней';
    if (days < 30) return 'Последние 30 дней';
    final now = DateTime.now();
    return d.year == now.year ? _months[d.month - 1] : '${_months[d.month - 1]} ${d.year}';
  }

  num _upd(Map<String, dynamic> c) => (c['updated'] as num?) ?? 0;

  // ------------------------------------------------------------------ поиск
  bool _match(Map<String, dynamic> c) => _q.isEmpty || '${c['title'] ?? ''}'.toLowerCase().replaceAll('ё', 'е').contains(_q);

  void _onQuery(String v) {
    final q = v.trim().toLowerCase().replaceAll('ё', 'е');
    setState(() => _q = q);
    _debounce?.cancel();
    if (q.length < 3) {
      setState(() {
        _found = [];
        _foundFor = '';
        _searching = false;
        _searchNote = '';
      });
      return;
    }
    _debounce = Timer(const Duration(milliseconds: 650), () => _searchText(q));
  }

  Future<void> _searchText(String q) async {
    setState(() {
      _searching = true;
      _searchNote = '';
    });
    try {
      final r = Map<String, dynamic>.from(await api.call('chat_search', {'q': q}, 40));
      if (!mounted || _q != q) return;
      setState(() {
        _found = [for (final x in (r['items'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
        _foundFor = q;
      });
    } catch (e) {
      if (!mounted || _q != q) return;
      final s = '$e';
      setState(() {
        _found = [];
        _foundFor = q;
        _searchNote = s.contains('неизвестная команда')
            ? 'Поиск по тексту заработает после обновления Джарвиса на компьютере.'
            : 'Поиск по тексту не удался: $s';
      });
    } finally {
      if (mounted && _q == q) setState(() => _searching = false);
    }
  }

  // ------------------------------------------------------------------ действия с чатом
  String _err(Object e) {
    final s = '$e';
    return s.contains('неизвестная команда') ? 'Нужно обновить Джарвиса на компьютере' : s;
  }

  Future<void> _menu(Map<String, dynamic> c) async {
    final id = '${c['id']}';
    final pinned = _pins.contains(id);
    final act = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      backgroundColor: kPanel,
      builder: (ctx) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
            child: Text('${c['title'] ?? 'Без названия'}',
                maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
          ),
          ListTile(
            leading: Icon(pinned ? Icons.push_pin_outlined : Icons.push_pin, color: kAccent),
            title: Text(pinned ? 'Открепить' : 'Закрепить'),
            onTap: () => Navigator.pop(ctx, 'pin'),
          ),
          ListTile(
            leading: const Icon(Icons.edit_outlined, color: kAccent),
            title: const Text('Переименовать'),
            onTap: () => Navigator.pop(ctx, 'rename'),
          ),
          ListTile(
            leading: const Icon(Icons.drive_file_move_outline, color: kAccent),
            title: const Text('Перенести в проект'),
            onTap: () => Navigator.pop(ctx, 'move'),
          ),
          ListTile(
            leading: const Icon(Icons.delete_outline, color: kBad),
            title: const Text('Удалить', style: TextStyle(color: kBad)),
            onTap: () => Navigator.pop(ctx, 'delete'),
          ),
          const SizedBox(height: 8),
        ]),
      ),
    );
    if (!mounted || act == null) return;
    switch (act) {
      case 'pin':
        setState(() => pinned ? _pins.remove(id) : _pins.add(id));
        _savePins();
      case 'rename':
        await _rename(c);
      case 'move':
        await _move(c);
      case 'delete':
        await _delete(c);
    }
  }

  Future<void> _rename(Map<String, dynamic> c) async {
    final ctl = TextEditingController(text: '${c['title'] ?? ''}');
    final title = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Название чата'),
        content: TextField(
          controller: ctl,
          autofocus: true,
          maxLength: 80,
          textCapitalization: TextCapitalization.sentences,
          onSubmitted: (v) => Navigator.pop(ctx, v),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Отмена')),
          FilledButton(onPressed: () => Navigator.pop(ctx, ctl.text), child: const Text('Сохранить')),
        ],
      ),
    );
    final t = (title ?? '').trim();
    if (!mounted || t.isEmpty || t == '${c['title'] ?? ''}') return;
    final id = '${c['id']}';
    try {
      await api.call('chat_rename', {'id': id, 'title': t}, 30);
      if (!mounted) return;
      setState(() {
        for (final x in _items) {
          if (x['id'] == c['id']) x['title'] = t;
        }
      });
      _save();
      widget.onRenamed?.call(id, t);
    } catch (e) {
      if (mounted) toast(context, 'Не переименовал: ${_err(e)}');
    }
  }

  Future<void> _move(Map<String, dynamic> c) async {
    final cur = c['project'] == null ? 'none' : '${c['project']}';
    final pid = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      backgroundColor: kPanel,
      isScrollControlled: true,
      builder: (ctx) => SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.of(ctx).size.height * .7),
          child: ListView(shrinkWrap: true, children: [
            const Padding(
              padding: EdgeInsets.fromLTRB(20, 0, 20, 8),
              child: Text('Перенести в проект', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
            ),
            ListTile(
              leading: const Icon(Icons.chat_bubble_outline),
              title: const Text('Без проекта'),
              trailing: cur == 'none' ? const Icon(Icons.check, color: kAccent) : null,
              onTap: () => Navigator.pop(ctx, 'none'),
            ),
            for (final p in _projects)
              ListTile(
                leading: const Icon(Icons.folder_outlined, color: kAccent),
                title: Text('${p['name']}', maxLines: 1, overflow: TextOverflow.ellipsis),
                trailing: cur == '${p['id']}' ? const Icon(Icons.check, color: kAccent) : null,
                onTap: () => Navigator.pop(ctx, '${p['id']}'),
              ),
            if (_projects.isEmpty)
              const Padding(
                padding: EdgeInsets.all(20),
                child: Text('Проектов пока нет — их создают в окне Джарвиса на компьютере.', style: TextStyle(color: kMuted)),
              ),
          ]),
        ),
      ),
    );
    if (!mounted || pid == null || pid == cur) return;
    try {
      await api.call('chat_move', {'id': '${c['id']}', 'project': pid}, 30);
      if (!mounted) return;
      setState(() {
        for (final x in _items) {
          if (x['id'] == c['id']) x['project'] = pid == 'none' ? null : pid;
        }
      });
      _save();
    } catch (e) {
      if (mounted) toast(context, 'Не перенёс: ${_err(e)}');
    }
  }

  Future<void> _delete(Map<String, dynamic> c) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Удалить чат?'),
        content: Text('«${c['title'] ?? 'Без названия'}» удалится и на компьютере. Вернуть его будет нельзя.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Нет')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: kBad),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Удалить'),
          ),
        ],
      ),
    );
    if (!mounted || ok != true) return;
    final id = '${c['id']}';
    try {
      await api.call('chat_delete', {'id': id}, 30);
      if (!mounted) return;
      setState(() {
        _items.removeWhere((x) => '${x['id']}' == id);
        _found.removeWhere((x) => '${x['id']}' == id);
        if (_pins.remove(id)) _savePins();
      });
      _save();
      widget.onDeleted?.call(id);
    } catch (e) {
      if (mounted) toast(context, 'Не удалил: ${_err(e)}');
    }
  }

  // ------------------------------------------------------------------ виджеты
  void _open(String id) {
    Navigator.pop(context);
    widget.onOpen(id);
  }

  Widget _chat(Map<String, dynamic> c, {bool showProject = false}) {
    final id = '${c['id']}';
    final cur = id == widget.currentId;
    final pinned = _pins.contains(id);
    String sub = _when(c['updated']);
    if (showProject && c['project'] != null) {
      final p = _projects.where((p) => p['id'] == c['project']).toList();
      if (p.isNotEmpty) sub = '${p.first['name']} · $sub';
    }
    return ListTile(
      dense: true,
      selected: cur,
      selectedTileColor: kAccent.withOpacity(.12),
      title: Text('${c['title'] ?? 'Без названия'}', maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text(sub, style: const TextStyle(color: kMuted, fontSize: 11), maxLines: 1, overflow: TextOverflow.ellipsis),
      trailing: pinned ? const Icon(Icons.push_pin, size: 16, color: kMuted) : null,
      onTap: () => _open(id),
      onLongPress: () => _menu(c),
    );
  }

  Widget _head(String text) => Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
        child: Text(text.toUpperCase(), style: const TextStyle(color: kMuted, fontSize: 11, letterSpacing: 1.5)),
      );

  List<Widget> _found_() {
    if (_q.length < 3) return [];
    final out = <Widget>[_head('В тексте переписки')];
    if (_searching && _foundFor != _q) {
      out.add(const Padding(
        padding: EdgeInsets.fromLTRB(16, 4, 16, 8),
        child: Text('Ищу на компьютере…', style: TextStyle(color: kMuted, fontSize: 13)),
      ));
      return out;
    }
    if (_searchNote.isNotEmpty) {
      out.add(Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
        child: Text(_searchNote, style: const TextStyle(color: kMuted, fontSize: 13)),
      ));
      return out;
    }
    if (_found.isEmpty) {
      out.add(const Padding(
        padding: EdgeInsets.fromLTRB(16, 4, 16, 8),
        child: Text('Ничего не нашлось.', style: TextStyle(color: kMuted, fontSize: 13)),
      ));
      return out;
    }
    for (final f in _found) {
      final id = '${f['id']}';
      final c = _items.firstWhere((x) => '${x['id']}' == id, orElse: () => f);
      out.add(ListTile(
        dense: true,
        selected: id == widget.currentId,
        selectedTileColor: kAccent.withOpacity(.12),
        title: Text('${c['title'] ?? f['title'] ?? 'Без названия'}', maxLines: 1, overflow: TextOverflow.ellipsis),
        subtitle: Text('${f['snip'] ?? ''}',
            maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: kMuted, fontSize: 12)),
        onTap: () => _open(id),
        onLongPress: () => _menu(c),
      ));
    }
    return out;
  }

  @override
  Widget build(BuildContext context) {
    final pinned = _items.where((c) => _pins.contains('${c['id']}') && _match(c)).toList()
      ..sort((a, b) => _upd(b).compareTo(_upd(a)));
    final plain = _items.where((c) => c['project'] == null && !_pins.contains('${c['id']}') && _match(c)).toList()
      ..sort((a, b) => _upd(b).compareTo(_upd(a)));
    final groups = <String, List<Map<String, dynamic>>>{};
    for (final c in plain) {
      groups.putIfAbsent(_group(c['updated']), () => []).add(c);
    }
    return Drawer(
      child: SafeArea(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 12, 12, 6),
              child: FilledButton.icon(
                icon: const Icon(Icons.add),
                label: const Text('Новый чат'),
                onPressed: () {
                  Navigator.pop(context);
                  widget.onNew(null);
                },
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 4, 12, 6),
              child: TextField(
                decoration: InputDecoration(
                  isDense: true,
                  prefixIcon: const Icon(Icons.search, size: 20),
                  hintText: 'Поиск по чатам и переписке',
                  suffixIcon: _searching
                      ? const Padding(
                          padding: EdgeInsets.all(12),
                          child: SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
                        )
                      : null,
                ),
                onChanged: _onQuery,
              ),
            ),
            if (_loading) const LinearProgressIndicator(minHeight: 2),
            if (_cached && !_loading)
              Material(
                color: kWarn.withOpacity(.12),
                child: InkWell(
                  onTap: _load,
                  child: const Padding(
                    padding: EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                    child: Row(children: [
                      Icon(Icons.cloud_off, size: 16, color: kWarn),
                      SizedBox(width: 8),
                      Expanded(
                        child: Text('Нет связи — список с прошлого раза. Нажмите, чтобы обновить.',
                            style: TextStyle(fontSize: 12, color: kWarn)),
                      ),
                    ]),
                  ),
                ),
              ),
            Expanded(
              child: _error.isNotEmpty
                  ? Center(child: ErrorBox(_error, onRetry: _load))
                  : RefreshIndicator(
                      onRefresh: _load,
                      child: ListView(
                        children: [
                          if (pinned.isNotEmpty) ...[
                            _head('Закреплённые'),
                            for (final c in pinned) _chat(c, showProject: true),
                          ],
                          for (final p in _projects)
                            Builder(builder: (_) {
                              final chats = _items
                                  .where((c) => c['project'] == p['id'] && !_pins.contains('${c['id']}') && _match(c))
                                  .toList()
                                ..sort((a, b) => _upd(b).compareTo(_upd(a)));
                              if (_q.isNotEmpty && chats.isEmpty) return const SizedBox.shrink();
                              return ExpansionTile(
                                leading: const Icon(Icons.folder_outlined, color: kAccent),
                                title: Text('${p['name']}', maxLines: 1, overflow: TextOverflow.ellipsis),
                                trailing: Text('${chats.length}', style: const TextStyle(color: kMuted)),
                                initiallyExpanded: _q.isNotEmpty || chats.any((c) => c['id'] == widget.currentId),
                                childrenPadding: const EdgeInsets.only(left: 12),
                                children: [
                                  ListTile(
                                    dense: true,
                                    leading: const Icon(Icons.add, size: 18),
                                    title: const Text('Новый чат в проекте'),
                                    onTap: () {
                                      Navigator.pop(context);
                                      widget.onNew('${p['id']}');
                                    },
                                  ),
                                  for (final c in chats) _chat(c),
                                ],
                              );
                            }),
                          if (_projects.isNotEmpty) const Divider(height: 1),
                          for (final g in groups.entries) ...[
                            _head(g.key),
                            for (final c in g.value) _chat(c),
                          ],
                          if (plain.isEmpty && pinned.isEmpty && !_loading && _q.isEmpty)
                            const Padding(
                              padding: EdgeInsets.all(16),
                              child: Text('Пока нет чатов.', style: TextStyle(color: kMuted)),
                            ),
                          ..._found_(),
                          if (_items.isNotEmpty && _q.isEmpty)
                            const Padding(
                              padding: EdgeInsets.fromLTRB(16, 14, 16, 18),
                              child: Text('Удерживайте чат, чтобы закрепить, переименовать, перенести или удалить.',
                                  style: TextStyle(color: kMuted, fontSize: 11)),
                            ),
                        ],
                      ),
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
