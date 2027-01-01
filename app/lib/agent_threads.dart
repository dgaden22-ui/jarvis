import 'dart:async';

import 'package:flutter/material.dart';

import 'agent_live.dart';
import 'agent_new.dart';
import 'api.dart';
import 'files.dart';
import 'fix_sheet.dart';
import 'lock.dart';
import 'md.dart';
import 'ui.dart';

void openAgentThreads(BuildContext context) =>
    Navigator.of(context).push(MaterialPageRoute(builder: (_) => const AgentThreadsScreen()));

/// Открыть тред по номеру: из уведомления, сводки, шторки. 0 — номера нет, показываем список.
void openAgentThread(BuildContext context, int id) {
  if (id <= 0) return openAgentThreads(context);
  if (_AgentThreadScreenState.shown == id) return; // уже на экране, обновится сам
  Navigator.of(context)
      .push(MaterialPageRoute(builder: (_) => AgentThreadScreen(id: id, title: 'Задача агента')));
}

/// Номер треда из вида уведомления «agent:12»; null — уведомление не о задаче агента.
int? agentThreadOf(dynamic kind) {
  final m = RegExp(r'^agent:(\d+)$').firstMatch('$kind');
  return m == null ? null : int.parse(m[1]!);
}

List<Map<String, dynamic>> _maps(dynamic v) =>
    [for (final x in (v is List ? v : const [])) if (x is Map) Map<String, dynamic>.from(x)];

/// Время сообщения: сегодня «14:05», раньше «21.12 14:05».
String _when(dynamic ts) {
  if (ts is! num || ts <= 0) return '';
  final d = DateTime.fromMillisecondsSinceEpoch((ts * 1000).round()), n = DateTime.now();
  String two(int x) => x.toString().padLeft(2, '0');
  final hm = '${d.hour}:${two(d.minute)}';
  return d.year == n.year && d.month == n.month && d.day == n.day ? hm : '${two(d.day)}.${two(d.month)} $hm';
}

String agentError(Object e) => '$e'.contains('неизвестная команда')
    ? 'Джарвис на компьютере ещё не обновился. Перезапустите его на вкладке «Ещё».'
    : '$e';

(IconData, Color, String) _state(String s) => switch (s) {
      'running' => (Icons.play_circle_outline, kAccent, 'Работает'),
      'queued' => (Icons.schedule, kMuted, 'В очереди'),
      'done' => (Icons.check_circle, kGood, 'Готово'),
      'error' => (Icons.error_outline, kBad, 'Не получилось'),
      'stopped' => (Icons.stop_circle_outlined, kMuted, 'Остановлена'),
      'interrupted' => (Icons.pause_circle_outline, kWarn, 'Прервалась, можно продолжить'),
      _ => (Icons.circle_outlined, kMuted, ''),
    };

/// Общее у списка и треда: запрос при открытии и дальше раз в несколько секунд, пока экран видно.
mixin _Polling<T extends StatefulWidget> on State<T> {
  Timer? _timer;
  bool _loading = false;
  DateTime _next = DateTime(2000);
  Map<String, dynamic>? data;
  String error = '';

  String get method;
  Map<String, dynamic> get params => const {};
  int get every;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (DateTime.now().isAfter(_next)) load();
    });
    WidgetsBinding.instance.addPostFrameCallback((_) => load());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> load() async {
    // без отпечатка содержимое не запрашиваем: открытый тред на компьютере помечается прочитанным
    if (_loading || !mounted || !appVisible.value || !appLock.open || ModalRoute.of(context)?.isCurrent == false) return;
    _loading = true;
    try {
      final r = await api.call(method, params, 30);
      if (mounted) {
        setState(() {
          data = Map<String, dynamic>.from(r as Map);
          error = '';
        });
      }
    } catch (e) {
      if (mounted) setState(() => error = agentError(e));
    } finally {
      _loading = false;
      _next = DateTime.now().add(Duration(seconds: error.isEmpty ? every : 15));
    }
  }

  Widget waiting() => Center(
        child: error.isEmpty
            ? const CircularProgressIndicator()
            : Padding(
                padding: const EdgeInsets.all(24),
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  Text(error, textAlign: TextAlign.center),
                  const SizedBox(height: 12),
                  FilledButton.tonal(onPressed: load, child: const Text('Повторить')),
                ]),
              ),
      );
}

/// «Задачи агента»: у каждой задачи свой тред с памятью, те же, что в окне на компьютере.
class AgentThreadsScreen extends StatefulWidget {
  const AgentThreadsScreen({super.key});
  @override
  State<AgentThreadsScreen> createState() => _AgentThreadsScreenState();
}

class _AgentThreadsScreenState extends State<AgentThreadsScreen> with _Polling {
  @override
  String get method => 'agent_threads';
  List<Map<String, dynamic>> get _items => _maps(data?['threads']);
  @override
  int get every => _items.any((x) => x['state'] == 'running' || x['state'] == 'queued') ? 5 : 20;

  Future<void> _open(Map<String, dynamic> x) async {
    await Navigator.of(context)
        .push(MaterialPageRoute(builder: (_) => AgentThreadScreen(id: x['id'], title: '${x['title']}')));
    load();
    agentLive.poll();
  }

  /// Те же группы, что в окне на компьютере.
  static const _groups = ['Закреплённые', 'Ждут вас', 'В работе', 'Не активно'];
  static int _group(Map<String, dynamic> x) {
    final busy = x['state'] == 'running' || x['state'] == 'queued';
    if (x['ask'] == true || (!busy && (x['state'] == 'interrupted' || x['unread'] == true))) return 1;
    return x['pinned'] == true ? 0 : (busy ? 2 : 3);
  }

  List<Widget> _grouped() {
    final by = <int, List<Map<String, dynamic>>>{};
    for (final x in _items) {
      (by[_group(x)] ??= []).add(x);
    }
    return [
      for (final g in const [1, 0, 2, 3])
        if (by[g] case final list?) ...[
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
            child: Text(g == 1 ? '${_groups[g]}: ${list.length}' : _groups[g],
                style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: g == 1 ? kWarn : kMuted)),
          ),
          for (final x in list) ...[_tile(x), const Divider(height: 1, indent: 56, color: kLine)],
        ],
    ];
  }

  Widget _tile(Map<String, dynamic> x) {
    final (icon, color, word) = _state('${x['state']}');
    final ask = x['ask'] == true, unread = x['unread'] == true;
    final last = '${x['last'] ?? ''}'.trim();
    final files = x['files'] is num ? (x['files'] as num).toInt() : 0;
    return ListTile(
      leading: Icon(ask ? Icons.help_outline : icon, color: ask ? kWarn : color),
      title: Text('${x['title']}',
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(fontWeight: unread ? FontWeight.w600 : FontWeight.w400)),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(ask ? 'Ждёт вашего ответа' : word, style: TextStyle(fontSize: 13, color: ask ? kWarn : kMuted)),
        if (last.isNotEmpty && x['state'] != 'interrupted')
          Text(last, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 13, color: kMuted)),
      ]),
      trailing: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.end, children: [
        Text(_when(x['updated']), style: const TextStyle(fontSize: 12, color: kMuted)),
        const SizedBox(height: 4),
        Row(mainAxisSize: MainAxisSize.min, children: [
          if (files > 0) ...[
            const Icon(Icons.attach_file, size: 14, color: kMuted),
            Text('$files', style: const TextStyle(fontSize: 12, color: kMuted)),
          ],
          if (unread)
            const Padding(padding: EdgeInsets.only(left: 6), child: Icon(Icons.circle, size: 10, color: kAccent)),
        ]),
      ]),
      onTap: () => _open(x),
    );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Задачи агента')),
        floatingActionButton: FloatingActionButton.extended(
          onPressed: () async {
            await Navigator.of(context).push(MaterialPageRoute(builder: (_) => const AgentNewScreen()));
            load();
          },
          icon: const Icon(Icons.add),
          label: const Text('Новая задача'),
        ),
        body: Locked(
          title: 'Задачи агента',
          child: data == null
              ? waiting()
              : RefreshIndicator(
                  onRefresh: load,
                  child: ListView(padding: const EdgeInsets.only(bottom: 88), physics: const AlwaysScrollableScrollPhysics(), children: [
                    if (error.isNotEmpty)
                      Padding(padding: const EdgeInsets.all(16), child: Text(error, style: const TextStyle(color: kWarn))),
                    if (_items.isEmpty)
                      const Padding(
                        padding: EdgeInsets.all(32),
                        child: Text('Задач пока нет. Нажмите «Новая задача» и напишите, что сделать.',
                            textAlign: TextAlign.center, style: TextStyle(color: kMuted)),
                      ),
                    ..._grouped(),
                  ]),
                ),
        ),
      );
}

/// Одна задача: переписка, ход работы, вопрос агента, файлы и поле, чтобы дописать или продолжить.
class AgentThreadScreen extends StatefulWidget {
  final dynamic id;
  final String title;
  const AgentThreadScreen({super.key, required this.id, required this.title});
  @override
  State<AgentThreadScreen> createState() => _AgentThreadScreenState();
}

class _AgentThreadScreenState extends State<AgentThreadScreen> with _Polling {
  static int? shown; // какой тред сейчас открыт
  final _input = TextEditingController();
  bool _sending = false;
  String _notice = ''; // над полем ввода: всплывающая плашка закрыла бы кнопку отправки
  bool _noticeBad = false;
  String _rid = '', _ridText = ''; // повтор того же текста после обрыва — с тем же номером, второй раз не выполнится

  @override
  String get method => 'agent_thread';
  @override
  Map<String, dynamic> get params => {'id': widget.id};
  @override
  int get every => data?['state'] == 'running' || data?['state'] == 'queued' ? 4 : 15;

  @override
  void initState() {
    super.initState();
    if (widget.id is int) shown = widget.id as int;
  }

  @override
  void dispose() {
    if (shown == widget.id) shown = null;
    _input.dispose();
    super.dispose();
  }

  void _say(String text, {bool bad = false}) => setState(() {
        _notice = text;
        _noticeBad = bad;
      });

  Future<String?> _reply(String text) async {
    if (text != _ridText || _rid.isEmpty) {
      _rid = api.newRid();
      _ridText = text;
    }
    try {
      final r = await api.call('agent_thread_reply', {'id': widget.id, 'text': text}, 60, _rid);
      _rid = '';
      if (mounted && r is Map && r['status'] == 'queued') {
        final why = '${r['why'] ?? ''}';
        _say('В очереди${why.isEmpty ? '' : ': $why'}. Начнётся само.');
      }
      await load();
      return null;
    } catch (e) {
      return agentError(e);
    }
  }

  Future<void> _send() async {
    final text = _input.text.trim();
    if (text.isEmpty || _sending) return;
    if (!await appLock.ensure('Сообщение агенту')) return;
    if (!mounted) return;
    setState(() {
      _sending = true;
      _notice = '';
    });
    final err = await _reply(text);
    if (!mounted) return;
    setState(() => _sending = false);
    if (err != null) {
      _say(err, bad: true); // текст остаётся в поле
    } else if (_input.text.trim() == text) {
      _input.clear();
    }
  }

  /// Исправить своё сообщение: задача пойдёт заново с этого места, прежняя попытка останется на компьютере.
  Future<void> _fix(Map<String, dynamic> m) async {
    final state = data?['state'];
    if (state == 'running' || state == 'queued') {
      toast(context, 'Агент ещё работает здесь. Сначала остановите задачу');
      return;
    }
    final r = await showFixSheet(context, '${m['text'] ?? ''}'.split('\n📎 ').first, () async {
      try {
        final s = await api.call('agent_settings', {}, 30) as Map;
        return [for (final x in _maps(s['choices'])) if (x['ready'] == true) ('${x['id']}', '${x['title']}')];
      } catch (_) {
        return null; // без списка останется «Как сейчас»
      }
    });
    if (r == null || !mounted || !await appLock.ensure('Сообщение агенту')) return;
    if (!mounted) return;
    setState(() => _sending = true);
    String? err;
    try {
      await api.call('agent_thread_retry', {'id': widget.id, 'n': m['n'], 'text': r.$1, 'engine': r.$2}, 60, api.newRid());
      await load();
    } catch (e) {
      err = agentError(e);
    }
    if (!mounted) return;
    setState(() => _sending = false);
    if (err != null) _say(err, bad: true);
  }

  Widget _check(String v) {
    final (icon, color, word) = switch (v) {
      'ok' => (Icons.verified_outlined, kGood, 'Результат проверен'),
      'part' => (Icons.rule, kWarn, 'Проверено частично'),
      _ => (Icons.warning_amber_rounded, kWarn, 'Результат не проверен'),
    };
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Row(children: [
        Icon(icon, size: 16, color: color),
        const SizedBox(width: 6),
        Text(word, style: TextStyle(fontSize: 13, color: color)),
      ]),
    );
  }

  Future<void> _stop(String job) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Остановить задачу?'),
        content: const Text('Агент бросит её на текущем шаге. Потом её можно продолжить сообщением.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Нет')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Остановить')),
        ],
      ),
    );
    if (ok != true) return;
    final err = await agentLive.halt(job);
    if (err != null && mounted) toast(context, err);
    load();
  }

  Widget _file(Map<String, dynamic> f) {
    final n = (f['n'] as num).toInt();
    return FileTile(
      key: ValueKey(n),
      name: '${f['name']}',
      size: f['size'],
      explain: agentError,
      part: (off) async => Map<String, dynamic>.from(
          await api.call('agent_thread_file', {'id': widget.id, 'n': n, 'offset': off, 'size': 400000}, 60) as Map),
    );
  }

  Widget _msg(Map<String, dynamic> m) {
    final who = '${m['who']}', text = '${m['text'] ?? ''}'.trim();
    final nums = [for (final n in (m['files'] as List? ?? const [])) n];
    final files = [for (final f in _maps(data?['files'])) if (nums.contains(f['n'])) f];
    if (who == 'note') {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 16),
        child: Text(text, textAlign: TextAlign.center, style: const TextStyle(fontSize: 13, color: kMuted)),
      );
    }
    final time = Text(_when(m['t']), style: const TextStyle(fontSize: 11, color: kMuted));
    if (who == 'user') {
      return Align(
        alignment: Alignment.centerRight,
        child: Container(
          margin: const EdgeInsets.only(left: 48, top: 8, bottom: 8),
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 8),
          decoration: BoxDecoration(color: kPanel2, borderRadius: BorderRadius.circular(18)),
          child: Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
            SelectableText(text, style: const TextStyle(fontSize: 16, height: 1.4)),
            Row(mainAxisSize: MainAxisSize.min, children: [
              if (m['n'] is num)
                IconButton(
                  tooltip: 'Исправить и повторить',
                  iconSize: 18,
                  visualDensity: VisualDensity.compact,
                  color: kMuted,
                  icon: const Icon(Icons.edit_outlined),
                  onPressed: _sending ? null : () => _fix(m),
                ),
              time,
            ]),
          ]),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (who == 'question') const Text('Агент спросил', style: TextStyle(fontSize: 13, color: kWarn)),
        if (text.isNotEmpty) ReplyText(text),
        for (final f in files) _file(f),
        if (who == 'agent' && '${m['check'] ?? ''}'.isNotEmpty) _check('${m['check']}'),
        const SizedBox(height: 4),
        time,
      ]),
    );
  }

  Widget _work(AgentJob job) => Card(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 10, 8, 10),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              Expanded(
                  child: Text('Агент работает · ${agentTime(job.elapsed)}',
                      style: const TextStyle(fontSize: 13, color: kMuted))),
              TextButton(
                  onPressed: () => _stop(job.id),
                  style: TextButton.styleFrom(foregroundColor: kBad),
                  child: const Text('Остановить')),
            ]),
            AgentStages(job),
            for (final c in job.children)
              if (c.running) ...[
                const SizedBox(height: 8),
                Text(c.role.isEmpty ? 'Помощник' : c.role, style: const TextStyle(fontWeight: FontWeight.w600)),
                AgentStages(c),
              ],
          ]),
        ),
      );

  Widget _body() {
    final d = data!;
    final q = d['question'] is Map ? Map<String, dynamic>.from(d['question'] as Map) : null;
    final job = d['job'] is Map ? AgentJob(Map<String, dynamic>.from(d['job'] as Map)) : null;
    var msgs = _maps(d['msgs']);
    // вопрос без ответа показан внизу кнопками — вторым разом в переписке он не нужен
    if (q != null && msgs.isNotEmpty && msgs.last['who'] == 'question') msgs = msgs.sublist(0, msgs.length - 1);
    final tail = <Widget>[
      if (error.isNotEmpty) Text(error, style: const TextStyle(color: kWarn, fontSize: 13)),
      if (job != null) _work(job),
      if (q != null)
        Card(
          child: Padding(
              padding: const EdgeInsets.all(14), child: AgentQuestion(q, onAnswer: _reply, hint: 'в поле ниже')),
        ),
    ];
    final rows = [for (final m in msgs) _msg(m), ...tail];
    return ListView.builder(
      reverse: true, // открывается сразу на последних сообщениях
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
      itemCount: rows.length,
      itemBuilder: (_, i) => rows[rows.length - 1 - i],
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = '${data?['state'] ?? ''}';
    final (_, color, word) = _state(state);
    return Scaffold(
      appBar: AppBar(
        title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${data?['title'] ?? ''}'.isEmpty ? widget.title : '${data!['title']}', maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 17)),
          if (word.isNotEmpty) Text(word, style: TextStyle(fontSize: 12, color: color)),
        ]),
      ),
      body: Locked(
        title: 'Задачи агента',
        child: Narrow(
          child: Column(children: [
            Expanded(child: data == null ? waiting() : _body()),
            if (_notice.isNotEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 4),
                child: Text(_notice, style: TextStyle(fontSize: 13, color: _noticeBad ? kBad : kMuted)),
              ),
            SafeArea(
              top: false,
              child: Container(
                margin: const EdgeInsets.fromLTRB(10, 4, 10, 8),
                decoration: BoxDecoration(
                    color: kPanel, borderRadius: BorderRadius.circular(26), border: Border.all(color: kLine)),
                child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                  const SizedBox(width: 18),
                  Expanded(
                    child: TextField(
                      controller: _input,
                      minLines: 1,
                      maxLines: 5,
                      style: const TextStyle(fontSize: 16, height: 1.35),
                      textCapitalization: TextCapitalization.sentences,
                      decoration: InputDecoration(
                        hintText: state == 'running' ? 'Уточнить на ходу' : 'Продолжить задачу',
                        hintStyle: const TextStyle(color: kMuted),
                        filled: false,
                        isDense: true,
                        contentPadding: const EdgeInsets.symmetric(vertical: 16),
                      ),
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.all(3),
                    child: IconButton.filled(
                      tooltip: 'Отправить',
                      onPressed: _sending || data == null ? null : _send,
                      icon: _sending
                          ? const SizedBox.square(dimension: 20, child: CircularProgressIndicator(strokeWidth: 2))
                          : const Icon(Icons.arrow_upward, color: kBg),
                    ),
                  ),
                ]),
              ),
            ),
          ]),
        ),
      ),
    );
  }
}
