import 'dart:async';

import 'package:flutter/material.dart';

import 'agent_settings.dart';
import 'agent_threads.dart';
import 'api.dart';
import 'native.dart';
import 'ui.dart';

int _int(dynamic v) => v is num ? v.toInt() : 0;
List<Map<String, dynamic>> _maps(dynamic v) =>
    [for (final x in (v is List ? v : const [])) if (x is Map) Map<String, dynamic>.from(x)];

/// «1 мин 05 с», «2 ч 10 мин».
String agentTime(int sec) {
  if (sec < 60) return '$sec с';
  if (sec < 3600) return '${sec ~/ 60} мин ${(sec % 60).toString().padLeft(2, '0')} с';
  return '${sec ~/ 3600} ч ${(sec % 3600) ~/ 60} мин';
}

/// Задача агента или роль в схеме из нескольких агентов: этапы и последние действия.
class AgentJob {
  final Map<String, dynamic> d;
  AgentJob(this.d);
  String get id => '${d['id'] ?? ''}';
  String get title => '${d['title'] ?? ''}'.trim();
  String get role => '${d['role'] ?? ''}'.trim();
  bool get running => d['status'] == 'running';
  bool get ok => d['ok'] == true && d['stopped'] != true;
  int get elapsed => _int(d['elapsed']);
  List<Map<String, dynamic>> get plan => _maps(d['plan']);
  List<String> get log => [for (final x in (d['log'] as List? ?? [])) '$x'];
  List<AgentJob> get children => [for (final x in _maps(d['children'])) AgentJob(x)];
  String get who => [d['engine'], d['model']].where((x) => '${x ?? ''}'.isNotEmpty).join(' · ');

  /// Одна строка «где сейчас»: этап из плана, а без плана — последнее действие.
  String get stage {
    final p = plan;
    if (p.isNotEmpty) {
      var i = p.indexWhere((x) => x['status'] == 'in_progress');
      if (i < 0) i = p.indexWhere((x) => x['status'] != 'completed');
      if (i < 0) return 'Все этапы готовы, пишет отчёт';
      return 'Этап ${i + 1} из ${p.length}: ${p[i]['text']}';
    }
    for (final c in children.reversed) {
      if (c.running) return '${c.role.isEmpty ? 'Помощник' : c.role}: ${c.stage}';
    }
    return log.isEmpty ? 'Разбирается в задаче' : log.last;
  }

  /// Доля готовых этапов; null — плана нет.
  double? get progress {
    final p = plan;
    return p.isEmpty ? null : p.where((x) => x['status'] == 'completed').length / p.length;
  }
}

/// Что агент делает сейчас. Один опрос на всё приложение: раз в 4 с, пока агент работает, иначе раз в 20 с.
class AgentLive extends ChangeNotifier {
  Map<String, dynamic> _d = {};
  DateTime _at = DateTime(2000);
  Timer? _t;
  bool _busy = false;
  DateTime _next = DateTime(2000);

  bool get running => _d['running'] == true && job != null;
  AgentJob? get job => _d['job'] is Map ? AgentJob(Map<String, dynamic>.from(_d['job'] as Map)) : null;
  List<Map<String, dynamic>> get queue => _maps(_d['queue']);
  Map<String, dynamic>? get question =>
      _d['question'] is Map ? Map<String, dynamic>.from(_d['question'] as Map) : null;

  /// Все вопросы без ответа, сначала самый старый. Старый Джарвис присылает только последний.
  List<Map<String, dynamic>> get questions {
    final all = _maps(_d['questions']);
    return all.isNotEmpty ? all : [if (question != null) question!];
  }

  /// «Ждут вас»: вопросы, прерванные задачи и непрочитанные итоги.
  int get waiting => _d['waiting'] is num ? _int(_d['waiting']) : questions.length + unread;

  int get more => _int(_d['more']); // сколько ещё задач идёт одновременно с этой
  int get unread => _int(_d['unread']); // треды с непрочитанным итогом

  /// Сколько секунд прошло с последнего ответа компьютера — чтобы часы шли и между опросами.
  int get age => running ? DateTime.now().difference(_at).inSeconds.clamp(0, 60).toInt() : 0;

  void start() => _t ??= Timer.periodic(const Duration(seconds: 1), (_) {
        if (mainTab.value != 0 || !appVisible.value) return;
        if (running) notifyListeners();
        if (DateTime.now().isAfter(_next)) poll();
      });

  void stop() {
    _t?.cancel();
    _t = null;
  }

  @visibleForTesting
  void show(Map<String, dynamic> d) {
    final was = running;
    _d = d;
    if (running && !was) native.agentWatch(); // уведомление с этапами продолжит следить, когда приложение свернут
    _at = DateTime.now();
    notifyListeners();
  }

  Future<void> poll() async {
    if (_busy || !api.paired) return;
    _busy = true;
    try {
      final r = await api.call('agent_live', {}, 15);
      if (r is Map) show(Map<String, dynamic>.from(r));
      _next = DateTime.now().add(Duration(seconds: running || question != null ? 4 : 20));
    } catch (e) {
      // старый Джарвис на компьютере такой команды не знает — спросим позже, вдруг его обновили
      final old = '$e'.contains('неизвестная команда');
      _next = DateTime.now().add(Duration(seconds: old ? 300 : 20));
      // связи давно нет — не показываем застывшую работу
      if (_d.isNotEmpty && DateTime.now().difference(_at).inSeconds > 60) show({});
    } finally {
      _busy = false;
    }
  }

  Future<String?> _do(String method, Map<String, dynamic> p, String failed) async {
    try {
      final r = await api.call(method, p, 20);
      final done = r is Map && (r['ok'] == true || r['stopped'] == true);
      await poll();
      return done ? null : failed;
    } catch (e) {
      return '$e';
    }
  }

  Future<String?> answer(String text, [Map<String, dynamic>? to]) {
    final q = to ?? question;
    return _do('agent_answer', {'text': text, 'question': q?['question'], if (q?['job'] != null) 'job': q!['job']},
        'Агент уже не ждёт этот ответ');
  }

  Future<String?> halt(String id) => _do('agent_halt', {'id': id}, 'Эта задача уже закончилась');
  Future<String?> unqueue(dynamic t) => _do('agent_unqueue', {'t': t}, 'Этой задачи уже нет в очереди');
}

final agentLive = AgentLive();

/// Полоска над чатом: агент работает (этап, время) или ждёт ответа. Нажатие — подробности.
class AgentBar extends StatelessWidget {
  const AgentBar({super.key});

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
        animation: agentLive,
        builder: (context, _) {
          final job = agentLive.job, qs = agentLive.questions, q = qs.isEmpty ? null : qs.first;
          final waiting = agentLive.waiting;
          if (!agentLive.running && q == null) {
            return waiting > 0 ? _unread(context, waiting) : const SizedBox.shrink();
          }
          final n = agentLive.queue.length;
          return Padding(
            padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
            child: Material(
              color: kPanel,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(16),
                side: BorderSide(color: q != null ? kWarn.withOpacity(.6) : kLine),
              ),
              clipBehavior: Clip.antiAlias,
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                InkWell(
                  onTap: () => waiting > 1 ? openAgentThreads(context) : showAgentSheet(context),
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(14, 10, 8, 10),
                    child: Row(children: [
                      if (q != null)
                        const Icon(Icons.help_outline, color: kWarn, size: 22)
                      else
                        SizedBox.square(
                          dimension: 20,
                          child: CircularProgressIndicator(
                              strokeWidth: 2.5, value: _ring(job), backgroundColor: kLine, color: kAccent),
                        ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text.rich(
                            TextSpan(children: [
                              TextSpan(
                                  text: waiting > 1
                                      ? 'Ждут вас: $waiting'
                                      : q != null
                                          ? (isPlan(q) ? 'Агент составил план' : 'Агент ждёт вашего ответа')
                                          : 'Агент работает',
                                  style: const TextStyle(fontWeight: FontWeight.w600, color: Colors.white)),
                              if (job != null && q == null)
                                TextSpan(
                                    text: '  ${agentTime(job.elapsed + agentLive.age)}${agentLive.more > 0 ? ' · и ещё ${agentLive.more}' : ''}${n > 0 ? ' · в очереди $n' : ''}',
                                    style: const TextStyle(color: kMuted, fontSize: 12)),
                            ]),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontSize: 14),
                          ),
                          if (q != null && waiting > 1)
                            Text(
                                [isPlan(q) ? 'План' : 'Вопрос', '${q['title'] ?? ''}'].where((x) => x.isNotEmpty).join(': '),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(color: kMuted, fontSize: 13)),
                          if (job != null && q == null)
                            Text(job.stage,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(color: kMuted, fontSize: 13)),
                        ]),
                      ),
                      const Icon(Icons.chevron_right, color: kMuted),
                    ]),
                  ),
                ),
                if (q != null)
                  ConstrainedBox(
                    constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * .4),
                    child: SingleChildScrollView(
                      padding: const EdgeInsets.fromLTRB(14, 0, 14, 12),
                      child: AgentQuestion(q, key: ValueKey('${q['job']}${q['question']}')),
                    ),
                  ),
              ]),
            ),
          );
        },
      );

  Widget _unread(BuildContext context, int n) => Padding(
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
        child: Material(
          color: kPanel,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16), side: const BorderSide(color: kLine)),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: () => openAgentThreads(context),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(14, 12, 8, 12),
              child: Row(children: [
                const Icon(Icons.mark_chat_unread_outlined, color: kAccent, size: 20),
                const SizedBox(width: 12),
                Expanded(
                    child: Text(n == 1 && agentLive.unread == 1 ? 'Агент ответил, вы ещё не читали' : 'Ждут вас: $n',
                        style: const TextStyle(fontSize: 14))),
                const Icon(Icons.chevron_right, color: kMuted),
              ]),
            ),
          ),
        ),
      );

  /// Пока не готов ни один этап, кольцо крутится, дальше показывает долю готового.
  static double? _ring(AgentJob? j) {
    final p = j?.progress;
    return p == null || p == 0 ? null : p;
  }
}

/// Перед большой задачей агент показывает план и ждёт: начать, поправить или отменить.
bool isPlan(Map q) =>
    '${q['question'] ?? ''}'.trimLeft().startsWith('План:') &&
    (q['options'] as List? ?? const []).isNotEmpty &&
    '${(q['options'] as List).first}' == 'Начинай';

/// Вопрос агента: варианты кнопками. Своими словами — обычным сообщением в чат.
class AgentQuestion extends StatefulWidget {
  final Map<String, dynamic> q;
  final Future<String?> Function(String)? onAnswer; // в треде ответ уходит именно в этот тред
  final String hint;
  const AgentQuestion(this.q, {super.key, this.onAnswer, this.hint = 'в чате'});
  @override
  State<AgentQuestion> createState() => _AgentQuestionState();
}

class _AgentQuestionState extends State<AgentQuestion> {
  bool _sending = false;

  Future<void> _answer(String text) async {
    setState(() => _sending = true);
    final err = await (widget.onAnswer ?? (t) => agentLive.answer(t, widget.q))(text);
    if (!mounted) return;
    setState(() => _sending = false);
    if (err != null) toast(context, err);
  }

  Future<void> _edit() async {
    final c = TextEditingController();
    final text = await showDialog<String>(
      context: context,
      builder: (d) => AlertDialog(
        title: const Text('Что поправить в плане?'),
        content: TextField(
          controller: c,
          autofocus: true,
          minLines: 2,
          maxLines: 6,
          textCapitalization: TextCapitalization.sentences,
          decoration: const InputDecoration(hintText: 'Например: без третьего пункта, результат в Excel'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(d), child: const Text('Назад')),
          FilledButton(onPressed: () => Navigator.pop(d, c.text.trim()), child: const Text('Отправить')),
        ],
      ),
    );
    if ((text ?? '').isNotEmpty && mounted) await _answer(text!);
  }

  Widget _plan() {
    final lines = '${widget.q['question']}'.trim().split('\n').skip(1).map((x) => x.trim()).where((x) => x.isNotEmpty);
    final step = RegExp(r'^(\d+)[.)]\s*(.+)$');
    final auto = RegExp(r'Без ответа[^.]*').firstMatch('${widget.q['question']}')?[0];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      for (final x in lines)
        if (step.firstMatch(x) case final m?)
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              SizedBox(width: 26, child: Text('${m[1]}.', style: const TextStyle(fontSize: 15, height: 1.4, color: kMuted))),
              Expanded(child: Text(m[2]!, style: const TextStyle(fontSize: 15, height: 1.4))),
            ]),
          )
        else if (!x.startsWith('Начинать?'))
          Padding(padding: const EdgeInsets.only(bottom: 6), child: Text(x, style: const TextStyle(fontSize: 15, height: 1.4))),
      const SizedBox(height: 6),
      Row(children: [
        Expanded(child: FilledButton(onPressed: _sending ? null : () => _answer('1'), child: const Text('Начать'))),
        const SizedBox(width: 8),
        Expanded(child: FilledButton.tonal(onPressed: _sending ? null : _edit, child: const Text('Поправить'))),
      ]),
      TextButton(
        style: TextButton.styleFrom(foregroundColor: kMuted),
        onPressed: _sending ? null : () => _answer('2'),
        child: const Text('Отменить задачу'),
      ),
      if (auto != null)
        Text('${auto.replaceAll('начну', 'агент начнёт')}.', textAlign: TextAlign.center, style: const TextStyle(color: kMuted, fontSize: 13)),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    if (isPlan(widget.q)) return _plan();
    final opts = [for (final x in (widget.q['options'] as List? ?? [])) '$x'];
    final rec = _int(widget.q['rec']);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('${widget.q['question'] ?? ''}', style: const TextStyle(fontSize: 15, height: 1.4)),
      const SizedBox(height: 8),
      for (var i = 0; i < opts.length; i++)
        Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: OutlinedButton(
            style: OutlinedButton.styleFrom(
              alignment: Alignment.centerLeft,
              foregroundColor: kText,
              backgroundColor: i + 1 == rec ? kAccent.withOpacity(.14) : null,
              side: BorderSide(color: i + 1 == rec ? kAccent : kLine),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
            ),
            onPressed: _sending ? null : () => _answer('${i + 1}'),
            child: Text('${opts[i]}${i + 1 == rec ? ' (советует)' : ''}'),
          ),
        ),
      Text(opts.isEmpty ? 'Ответьте своими словами ${widget.hint}' : 'Или ответьте своими словами ${widget.hint}',
          style: const TextStyle(color: kMuted, fontSize: 13)),
    ]);
  }
}

Future<void> showAgentSheet(BuildContext context) => showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (_) => DraggableScrollableSheet(
        expand: false,
        initialChildSize: .62,
        maxChildSize: .92,
        builder: (context, ctl) => AnimatedBuilder(animation: agentLive, builder: (context, _) => _sheet(context, ctl)),
      ),
    );

Widget _sheet(BuildContext context, ScrollController ctl) {
  final job = agentLive.job;
  final own = agentLive.questions.where((x) => x['job'] == null || x['job'] == job?.id);
  final q = own.isEmpty ? null : own.first;
  Future<void> act(Future<String?> f) async {
    final err = await f;
    if (err != null && context.mounted) toast(context, err);
  }

  if (!agentLive.running || job == null) {
    return ListView(controller: ctl, padding: const EdgeInsets.all(24), children: const [
      Icon(Icons.check_circle_outline, color: kGood, size: 36),
      SizedBox(height: 10),
      Text('Агент свободен. Итог — в чате и в «Ещё → Задачи агента».', textAlign: TextAlign.center),
    ]);
  }
  return ListView(controller: ctl, padding: const EdgeInsets.fromLTRB(20, 0, 20, 28), children: [
    Text(job.title.isEmpty ? 'Задача агента' : job.title,
        maxLines: 4,
        overflow: TextOverflow.ellipsis,
        style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600, height: 1.35)),
    const SizedBox(height: 4),
    Text(
        [if ('${job.d['scheme'] ?? ''}'.isNotEmpty) 'Схема «${job.d['scheme']}»' else job.who, agentTime(job.elapsed + agentLive.age)]
            .where((x) => x.isNotEmpty)
            .join(' · '),
        style: const TextStyle(color: kMuted, fontSize: 13)),
    const SizedBox(height: 14),
    if (q != null) ...[AgentQuestion(q), const SizedBox(height: 14)],
    AgentStages(job),
    for (final c in job.children) ...[
      const SizedBox(height: 16),
      Row(children: [
        Icon(c.running ? Icons.play_circle_outline : (c.ok ? Icons.check_circle : Icons.error_outline),
            size: 18, color: c.running ? kAccent : (c.ok ? kGood : kBad)),
        const SizedBox(width: 8),
        Expanded(child: Text(c.role.isEmpty ? 'Помощник' : c.role, style: const TextStyle(fontWeight: FontWeight.w600))),
        Text(agentTime(c.elapsed + (c.running ? agentLive.age : 0)), style: const TextStyle(color: kMuted, fontSize: 12)),
      ]),
      if (c.who.isNotEmpty)
        Padding(
            padding: const EdgeInsets.only(left: 26, bottom: 4),
            child: Text(c.who, style: const TextStyle(color: kMuted, fontSize: 12))),
      if (c.running) Padding(padding: const EdgeInsets.only(left: 26), child: AgentStages(c)),
    ],
    if (agentLive.queue.isNotEmpty) ...[
      const SizedBox(height: 10),
      SectionTitle('В очереди: ${agentLive.queue.length}'),
      for (final x in agentLive.queue)
        Row(children: [
          Expanded(child: Text('${x['text']}', maxLines: 3, overflow: TextOverflow.ellipsis)),
          IconButton(
            tooltip: 'Убрать из очереди',
            icon: const Icon(Icons.close, size: 20, color: kMuted),
            onPressed: () => act(agentLive.unqueue(x['t'])),
          ),
        ]),
    ],
    const SizedBox(height: 18),
    OutlinedButton.icon(
      style: OutlinedButton.styleFrom(foregroundColor: kText, side: const BorderSide(color: kLine)),
      icon: const Icon(Icons.forum_outlined),
      label: const Text('Все задачи агента'),
      onPressed: () => openAgentThreads(context),
    ),
    const SizedBox(height: 8),
    OutlinedButton.icon(
      style: OutlinedButton.styleFrom(foregroundColor: kText, side: const BorderSide(color: kLine)),
      icon: const Icon(Icons.tune),
      label: const Text('Схема и модели'),
      onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const AgentSettingsScreen())),
    ),
    const SizedBox(height: 8),
    OutlinedButton.icon(
      style: OutlinedButton.styleFrom(foregroundColor: kBad, side: const BorderSide(color: kLine)),
      icon: const Icon(Icons.stop_circle_outlined),
      label: const Text('Остановить задачу'),
      onPressed: () async {
        final ok = await showDialog<bool>(
          context: context,
          builder: (c) => AlertDialog(
            title: const Text('Остановить задачу?'),
            content: Text(agentLive.queue.isEmpty
                ? 'Агент бросит её на текущем шаге.'
                : 'Агент бросит её на текущем шаге и возьмёт следующую из очереди.'),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Нет')),
              FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Остановить')),
            ],
          ),
        );
        if (ok == true) await act(agentLive.halt(job.id));
      },
    ),
  ]);
}

/// Этапы: готовые зачёркнуты, текущий выделен. Плана нет — последние действия.
class AgentStages extends StatelessWidget {
  final AgentJob job;
  const AgentStages(this.job, {super.key});

  @override
  Widget build(BuildContext context) {
    final plan = job.plan;
    final rows = plan.isNotEmpty
        ? [for (final p in plan) ('${p['text']}', '${p['status']}')]
        : [
            for (var i = 0; i < job.log.length; i++)
              (job.log[i], i == job.log.length - 1 && job.running ? 'in_progress' : 'completed')
          ];
    if (rows.isEmpty) {
      return job.children.isEmpty
          ? const Text('Разбирается в задаче…', style: TextStyle(color: kMuted))
          : const SizedBox.shrink();
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      for (final (text, st) in rows)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 5),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Padding(
              padding: const EdgeInsets.only(top: 1, right: 10),
              child: Icon(
                  st == 'completed'
                      ? Icons.check_circle
                      : st == 'in_progress'
                          ? Icons.radio_button_checked
                          : Icons.radio_button_unchecked,
                  size: 18,
                  color: st == 'completed' ? kGood : (st == 'in_progress' ? kAccent : kMuted)),
            ),
            Expanded(
              child: Text(text,
                  style: TextStyle(
                    fontSize: 15,
                    height: 1.35,
                    color: st == 'in_progress' ? Colors.white : kMuted,
                    fontWeight: st == 'in_progress' ? FontWeight.w600 : FontWeight.w400,
                    decoration: st == 'completed' ? TextDecoration.lineThrough : null,
                    decorationColor: kMuted,
                  )),
            ),
          ]),
        ),
    ]);
  }
}
