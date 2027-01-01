import 'package:flutter/material.dart';

import 'api.dart';
import 'ui.dart';

/// «Память» (08.12.2026): что Джарвис помнит о вас. Факты общие для всех ИИ — DeepSeek, Claude, резервного ИИ,
/// агента и живого разговора. Джарвис пополняет их сам из разговоров (автопамять), здесь их можно
/// посмотреть, поправить, удалить или добавить свои. Хранятся на компьютере (data/memory.json).
class MemoryScreen extends StatefulWidget {
  const MemoryScreen({super.key});
  @override
  State<MemoryScreen> createState() => _MemoryScreenState();
}

class _MemoryScreenState extends State<MemoryScreen> {
  List<Map<String, dynamic>> _items = [];
  bool _auto = true;
  bool _loading = true;
  bool _busy = false;
  String _error = '';
  String _lastRun = '';
  int _limit = 150;
  String _q = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = _items.isEmpty;
      _error = '';
    });
    try {
      final r = Map<String, dynamic>.from(await api.call('memory_list', {}, 30) as Map);
      if (!mounted) return;
      setState(() {
        _items = [for (final x in (r['items'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
        _auto = r['auto'] != false;
        _lastRun = '${r['last_run_text'] ?? ''}';
        _limit = (r['limit'] as num?)?.toInt() ?? 150;
        _busy = r['busy'] == true;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      final s = '$e';
      setState(() {
        _loading = false;
        _error = s.contains('неизвестная команда')
            ? 'Обновите Джарвиса на компьютере — в нём пока нет автопамяти.'
            : s;
      });
    }
  }

  Future<bool> _do(String method, Map<String, dynamic> p, [String? done]) async {
    try {
      final r = Map<String, dynamic>.from(await api.call(method, p, 60) as Map);
      if (r['ok'] == false) {
        if (mounted) toast(context, 'Не вышло: ${r['error'] ?? 'ошибка'}');
        return false;
      }
      if (done != null && mounted) toast(context, done);
      await _load();
      return true;
    } catch (e) {
      if (mounted) toast(context, 'Не вышло: $e');
      return false;
    }
  }

  Future<String?> _ask(String title, [String initial = '']) {
    final c = TextEditingController(text: initial);
    return showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: TextField(
          controller: c,
          autofocus: true,
          maxLines: 3,
          minLines: 1,
          maxLength: 160,
          textCapitalization: TextCapitalization.sentences,
          decoration: const InputDecoration(hintText: 'Например: любит кофе без сахара'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Отмена')),
          FilledButton(onPressed: () => Navigator.pop(ctx, c.text.trim()), child: const Text('Сохранить')),
        ],
      ),
    );
  }

  Future<void> _add() async {
    final t = await _ask('Запомнить');
    if (t == null || t.isEmpty) return;
    await _do('memory_add', {'text': t}, 'Запомнил');
  }

  Future<void> _edit(Map<String, dynamic> it) async {
    final old = '${it['text']}';
    final t = await _ask('Исправить', old);
    if (t == null || t.isEmpty || t == old) return;
    await _do('memory_edit', {'old': old, 'text': t}, 'Исправил');
  }

  Future<void> _delete(Map<String, dynamic> it) async {
    final text = '${it['text']}';
    setState(() {
      _items.remove(it);
    });
    final ok = await _do('memory_delete', {'text': text});
    if (ok && mounted) {
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(SnackBar(
          content: Text('Забыл: $text', maxLines: 2, overflow: TextOverflow.ellipsis),
          action: SnackBarAction(label: 'Вернуть', onPressed: () => _do('memory_add', {'text': text})),
        ));
    }
  }

  Future<void> _setAuto(bool on) async {
    setState(() => _auto = on);
    await _do('memory_auto', {'on': on}, on ? 'Буду сам запоминать важное' : 'Сам больше не запоминаю');
  }

  Future<void> _learn() async {
    final days = await showDialog<int>(
      context: context,
      builder: (ctx) => SimpleDialog(
        title: const Text('Изучить прошлые разговоры'),
        children: [
          for (final d in const [[1, 'За сутки'], [7, 'За неделю'], [30, 'За месяц']])
            SimpleDialogOption(onPressed: () => Navigator.pop(ctx, d[0] as int), child: Text(d[1] as String)),
        ],
      ),
    );
    if (days == null) return;
    final ok = await _do('memory_learn', {'days': days});
    if (ok && mounted) {
      toast(context, 'Читаю разговоры на компьютере — новые факты появятся здесь через пару минут');
    }
  }

  static const _srcLabel = {'auto': 'запомнил сам', 'phone': 'добавлено в приложении', 'manual': 'вы попросили'};

  @override
  Widget build(BuildContext context) {
    final q = _q.toLowerCase();
    final shown = q.isEmpty ? _items : _items.where((x) => '${x['text']}'.toLowerCase().contains(q)).toList();
    // свежие сверху
    final list = shown.reversed.toList();
    return Scaffold(
      appBar: AppBar(
        title: const Text('Память'),
        actions: [
          IconButton(tooltip: 'Обновить', icon: const Icon(Icons.refresh), onPressed: _load),
        ],
      ),
      floatingActionButton: _error.isEmpty
          ? FloatingActionButton(onPressed: _add, tooltip: 'Запомнить', child: const Icon(Icons.add))
          : null,
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error.isNotEmpty
              ? Center(child: ErrorBox(_error, onRetry: _load))
              : RefreshIndicator(
                  onRefresh: _load,
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
                    children: [
                      Card(
                        child: SwitchListTile(
                          value: _auto,
                          onChanged: _setAuto,
                          title: const Text('Запоминать самому'),
                          subtitle: Text(
                            'Джарвис раз в 15 минут просматривает новые разговоры и запоминает важное о вас. '
                            'Клиника, пациенты, пароли и номера сюда не попадают.'
                            '${_lastRun.isNotEmpty ? '\nПоследний раз: $_lastRun' : ''}',
                            style: const TextStyle(fontSize: 12, color: kMuted),
                          ),
                        ),
                      ),
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Row(children: [
                          Expanded(
                            child: Text('Помню ${_items.length} из $_limit. Это видят все ИИ Джарвиса.',
                                style: const TextStyle(color: kMuted, fontSize: 12)),
                          ),
                          TextButton.icon(
                            onPressed: _busy ? null : _learn,
                            icon: _busy
                                ? const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2))
                                : const Icon(Icons.history, size: 18),
                            label: const Text('Изучить прошлое'),
                          ),
                        ]),
                      ),
                      if (_items.length > 8)
                        Padding(
                          padding: const EdgeInsets.only(top: 6, bottom: 4),
                          child: TextField(
                            decoration: const InputDecoration(
                              prefixIcon: Icon(Icons.search),
                              hintText: 'Поиск',
                              isDense: true,
                            ),
                            onChanged: (v) => setState(() => _q = v.trim()),
                          ),
                        ),
                      if (_items.isEmpty)
                        const Padding(
                          padding: EdgeInsets.only(top: 32),
                          child: Text(
                            'Пока ничего не помню. Скажите «Джарвис, запомни, что …» или нажмите «+».',
                            textAlign: TextAlign.center,
                            style: TextStyle(color: kMuted),
                          ),
                        ),
                      for (final it in list)
                        Dismissible(
                          key: ValueKey('${it['text']}'),
                          direction: DismissDirection.endToStart,
                          background: Container(
                            alignment: Alignment.centerRight,
                            padding: const EdgeInsets.only(right: 20),
                            color: kBad.withOpacity(.25),
                            child: const Icon(Icons.delete_outline, color: kBad),
                          ),
                          onDismissed: (_) => _delete(it),
                          child: Card(
                            child: ListTile(
                              title: Text('${it['text']}'),
                              subtitle: Text(
                                [
                                  if ('${it['cat']}'.isNotEmpty) '${it['cat']}',
                                  _srcLabel['${it['src']}'] ?? '',
                                  if ('${it['when']}'.isNotEmpty) '${it['when']}',
                                ].where((s) => s.isNotEmpty).join(' · '),
                                style: const TextStyle(color: kMuted, fontSize: 11),
                              ),
                              leading: Icon(
                                it['src'] == 'auto' ? Icons.auto_awesome : Icons.push_pin_outlined,
                                color: it['src'] == 'auto' ? kAccent : kMuted,
                                size: 20,
                              ),
                              onTap: () => _edit(it),
                              trailing: IconButton(
                                icon: const Icon(Icons.close, size: 18, color: kMuted),
                                tooltip: 'Забыть',
                                onPressed: () => _delete(it),
                              ),
                            ),
                          ),
                        ),
                      const Padding(
                        padding: EdgeInsets.only(top: 10),
                        child: Text('Нажмите на факт, чтобы исправить; смахните влево или «×», чтобы забыть.',
                            style: TextStyle(color: kMuted, fontSize: 12)),
                      ),
                    ],
                  ),
                ),
    );
  }
}
