import 'package:flutter/material.dart';

import 'agent_threads.dart';
import 'api.dart';
import 'lock.dart';
import 'ui.dart';

/// «Правила агента»: что он делает сам, о чём спрашивает, а что оставляет вам. Хранятся на компьютере.
class AgentPolicyScreen extends StatefulWidget {
  const AgentPolicyScreen({super.key});
  @override
  State<AgentPolicyScreen> createState() => _AgentPolicyScreenState();
}

class _AgentPolicyScreenState extends State<AgentPolicyScreen> {
  final _own = TextEditingController();
  Map<String, dynamic>? _d;
  bool _busy = false;
  String _error = '';

  @override
  void initState() {
    super.initState();
    _own.addListener(() => setState(() {}));
    _send({});
  }

  @override
  void dispose() {
    _own.dispose();
    super.dispose();
  }

  bool get _ownChanged => _d != null && _own.text.trim() != '${_d!['own'] ?? ''}'.trim();

  Future<bool> _send(Map<String, dynamic> p) async {
    // выбор уезжает на компьютер сразу, поэтому палец спрашиваем и здесь: экран мог простоять открытым
    if (_busy || (p.isNotEmpty && !await appLock.ensure('Правила агента')) || !mounted) return false;
    setState(() {
      _busy = true;
      _error = '';
    });
    try {
      final r = Map<String, dynamic>.from(await api.call('agent_policy', p, 30) as Map);
      if (!mounted) return false;
      final typed = _ownChanged && !p.containsKey('own') && p['reset'] != true; // недописанное не стираем
      setState(() => _d = r);
      if (!typed) _own.text = '${r['own'] ?? ''}';
      return true;
    } catch (e) {
      if (mounted) _d == null ? setState(() => _error = agentError(e)) : toast(context, agentError(e));
      return false;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _reset() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Вернуть обычные правила?'),
        content: const Text('Ваш выбор и текст ниже сотрутся, агент будет работать как до этого экрана.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Нет')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Вернуть')),
        ],
      ),
    );
    if (ok == true && await _send({'reset': true}) && mounted) toast(context, 'Действуют обычные правила');
  }

  List<Map<String, dynamic>> _list(String k) =>
      [for (final x in (_d?[k] as List? ?? const [])) Map<String, dynamic>.from(x as Map)];

  Widget _kind(Map<String, dynamic> k, Map<String, String> modes) => Card(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${k['title']}', style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
            const SizedBox(height: 2),
            Text('${k['about']}', style: const TextStyle(fontSize: 13, color: kMuted)),
            const SizedBox(height: 10),
            Wrap(spacing: 8, runSpacing: 4, children: [
              for (final m in (k['allowed'] as List? ?? const []))
                ChoiceChip(
                  label: Text(modes['$m'] ?? '$m'),
                  selected: k['value'] == m,
                  onSelected: (_) => _busy || k['value'] == m
                      ? null
                      : _send({
                          'modes': {'${k['id']}': m}
                        }),
                ),
            ]),
          ]),
        ),
      );

  Widget _body() {
    final modes = {for (final m in _list('modes')) '${m['id']}': '${m['title']}'};
    return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 28), children: [
      const Text(
          'Это указания агенту, он читает их перед каждой задачей. Жёсткие запреты в самом Джарвисе, например отправка в Телеграм, отсюда не снимаются.',
          style: TextStyle(color: kMuted, fontSize: 13, height: 1.4)),
      const SizedBox(height: 6),
      for (final k in _list('kinds')) _kind(k, modes),
      const SectionTitle('Своими словами'),
      TextField(
        controller: _own,
        minLines: 3,
        maxLines: 10,
        maxLength: 3000,
        textCapitalization: TextCapitalization.sentences,
        decoration: const InputDecoration(
            hintText: 'Например: отчёты делай в Word, не в PDF', hintStyle: TextStyle(color: kMuted)),
      ),
      if (_ownChanged)
        FilledButton(
            onPressed: _busy
                ? null
                : () async {
                    FocusScope.of(context).unfocus();
                    if (await _send({'own': _own.text.trim()}) && mounted) toast(context, 'Сохранено');
                  },
            child: const Text('Сохранить текст')),
      const SizedBox(height: 8),
      const Text('Подействует со следующей задачи.', style: TextStyle(color: kMuted, fontSize: 13)),
      if (_d!['saved'] == true)
        Align(
            alignment: Alignment.centerLeft,
            child: TextButton(onPressed: _busy ? null : _reset, child: const Text('Вернуть обычные правила'))),
    ]);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(
          title: const Text('Правила агента'),
          bottom: PreferredSize(
              preferredSize: const Size.fromHeight(2),
              child: _busy && _d != null ? const LinearProgressIndicator(minHeight: 2) : const SizedBox(height: 2)),
        ),
        body: Locked(
          title: 'Правила агента',
          child: _d != null
              ? Narrow(child: _body())
              : Center(
                  child: _error.isEmpty
                      ? const CircularProgressIndicator()
                      : Padding(
                          padding: const EdgeInsets.all(24),
                          child: Column(mainAxisSize: MainAxisSize.min, children: [
                            Text(_error, textAlign: TextAlign.center),
                            const SizedBox(height: 12),
                            FilledButton.tonal(onPressed: () => _send({}), child: const Text('Повторить')),
                          ]),
                        ),
                ),
        ),
      );
}
