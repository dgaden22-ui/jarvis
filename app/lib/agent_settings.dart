import 'package:flutter/material.dart';

import 'agent_policy.dart';
import 'api.dart';
import 'ui.dart';

/// Что делает каждая схема — простыми словами.
const _about = {
  'auto': 'Джарвис сам выбирает схему под задачу',
  'single': 'Всё делает один агент',
  'review': 'Один делает, второй проверяет и возвращает замечания',
  'plan': 'Один пишет план, второй делает по нему',
  'parts': 'Бригадир делит задачу, работники делают части одновременно',
  'variants': 'Двое делают одно и то же, вы выбираете лучшее',
};

const _models = {'auto': 'Авто', 'opus': 'Opus', 'sonnet': 'Sonnet', 'haiku': 'Haiku'};

/// «Агент»: схема работы, основной агент и модели по ролям. Хранится на компьютере, общее с окном Джарвиса.
class AgentSettingsScreen extends StatefulWidget {
  const AgentSettingsScreen({super.key});
  @override
  State<AgentSettingsScreen> createState() => _AgentSettingsScreenState();
}

class _AgentSettingsScreenState extends State<AgentSettingsScreen> {
  Map<String, dynamic>? _d;
  String _error = '';
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _send({});
  }

  /// Пустой запрос — только прочитать. В ответ всегда приходит то, что на самом деле стоит на компьютере.
  Future<void> _send(Map<String, dynamic> p) async {
    setState(() {
      _saving = p.isNotEmpty;
      _error = '';
    });
    try {
      final r = await api.call('agent_settings', p, 30);
      if (mounted) setState(() => _d = Map<String, dynamic>.from(r as Map));
    } catch (e) {
      if (!mounted) return;
      final s = '$e'.contains('неизвестная команда')
          ? 'Джарвис на компьютере ещё не обновился. Перезапустите его на вкладке «Ещё».'
          : '$e';
      _d == null ? setState(() => _error = s) : toast(context, s);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  List<Map<String, dynamic>> _list(String k) =>
      [for (final x in (_d?[k] as List? ?? const [])) Map<String, dynamic>.from(x as Map)];

  String _choice(dynamic id) =>
      '${_list('choices').firstWhere((x) => x['id'] == id, orElse: () => {'title': id})['title']}';

  Future<void> _pickRole(Map<String, dynamic> role) async {
    final v = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (c) => SafeArea(
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Text('${role['title']}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
            const SizedBox(height: 8),
            for (final x in _list('choices'))
              _option('${x['title']}', x['id'] == role['value'],
                  ready: x['ready'] == true, onTap: () => Navigator.pop(c, '${x['id']}')),
            const SizedBox(height: 12),
          ]),
        ),
      ),
    );
    if (v != null && v != role['value']) _send({'role': '${role['scheme']}.${role['id']}', 'value': v});
  }

  Widget _option(String title, bool on, {String? sub, bool ready = true, required VoidCallback onTap}) => ListTile(
        enabled: ready,
        leading: Icon(on ? Icons.radio_button_checked : Icons.radio_button_off, color: on ? kAccent : kMuted),
        title: Text(title),
        subtitle: !ready
            ? const Text('Не подключён на компьютере', style: TextStyle(fontSize: 13))
            : (sub == null ? null : Text(sub, style: const TextStyle(fontSize: 13, color: kMuted))),
        onTap: onTap,
      );

  Widget _card(List<Widget> rows) => Card(clipBehavior: Clip.antiAlias, child: Column(children: rows));

  List<Widget> _body() {
    final scheme = '${_d!['scheme']}';
    final engine = _list('engines').firstWhere((x) => x['id'] == _d!['engine'], orElse: () => {});
    final names = {for (final x in _list('schemes')) x['id']: x['title']};
    void set(Map<String, dynamic> p) => _saving ? null : _send(p);
    return [
      const SectionTitle('Схема'),
      _card([
        for (final x in _list('schemes'))
          _option('${x['title']}', x['id'] == scheme,
              sub: _about[x['id']], onTap: () => x['id'] == scheme ? null : set({'scheme': x['id']})),
      ]),
      if (scheme == 'single' || scheme == 'auto') ...[
        SectionTitle(scheme == 'auto' ? 'Если хватит одного агента' : 'Кто выполняет'),
        _card([
          for (final x in _list('engines'))
            _option('${x['title']}', x['id'] == _d!['engine'],
                ready: x['ready'] == true, onTap: () => x['id'] == _d!['engine'] ? null : set({'engine': x['id']})),
        ]),
        if (engine['models'] == true)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Wrap(spacing: 8, runSpacing: 8, children: [
              for (final m in (_d!['models'] as List? ?? const []))
                ChoiceChip(
                  label: Text(_models[m] ?? '$m'),
                  selected: m == _d!['model'],
                  onSelected: (_) => m == _d!['model'] ? null : set({'model': m}),
                ),
            ]),
          ),
      ],
      for (final s in names.keys)
        if (_list('roles').any((r) => r['scheme'] == s) && (scheme == s || scheme == 'auto')) ...[
          SectionTitle(scheme == 'auto' ? 'Схема «${names[s]}»' : 'Кто что делает'),
          _card([
            for (final r in _list('roles').where((r) => r['scheme'] == s))
              ListTile(
                title: Text('${r['title']}'),
                subtitle: Text(_choice(r['value']), style: const TextStyle(fontSize: 13, color: kMuted)),
                trailing: const Icon(Icons.chevron_right, color: kMuted),
                onTap: _saving ? null : () => _pickRole(r),
              ),
          ]),
        ],
      const SectionTitle('Разрешения'),
      _card([
        ListTile(
          leading: const Icon(Icons.rule, color: kMuted),
          title: const Text('Правила агента'),
          subtitle: const Text('Что делает сам, о чём спрашивает', style: TextStyle(fontSize: 13, color: kMuted)),
          trailing: const Icon(Icons.chevron_right, color: kMuted),
          onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const AgentPolicyScreen())),
        ),
      ]),
      const SizedBox(height: 12),
      Text(
          _d!['busy'] == true
              ? 'Агент сейчас работает. Новая модель роли подействует со следующего шага, а схема и основной агент — со следующей задачи.'
              : 'Подействует со следующей задачи. Эти же настройки видны в окне на компьютере.',
          style: const TextStyle(color: kMuted, fontSize: 13)),
      const SizedBox(height: 24),
    ];
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(
          title: const Text('Агент'),
          bottom: PreferredSize(
            preferredSize: const Size.fromHeight(2),
            child: _saving ? const LinearProgressIndicator(minHeight: 2) : const SizedBox(height: 2),
          ),
        ),
        body: _d != null
            ? ListView(padding: const EdgeInsets.symmetric(horizontal: 16), children: _body())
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
      );
}
