import 'package:flutter/material.dart';

import 'api.dart';
import 'clinic_screen.dart';
import 'native.dart';
import 'ui.dart';

/// «Мои траты»: покупки по категориям из уведомлений и SMS банков (умение spending на ПК, данные только на ПК).
/// Нажатие на покупку — сменить категорию (запоминается для этого магазина и прошлых покупок в нём).
class SpendingScreen extends StatefulWidget {
  const SpendingScreen({super.key});
  @override
  State<SpendingScreen> createState() => _SpendingScreenState();
}

class _SpendingScreenState extends State<SpendingScreen> {
  String _p = 'month';
  int _reload = 0;
  bool? _access;
  static const _periods = {
    'today': 'Сегодня',
    'week': 'Неделя',
    'month': 'Месяц',
    'last_month': 'Прошлый месяц',
    'year': 'Год',
  };

  @override
  void initState() {
    super.initState();
    native.bankFlush();
    native.special().then((s) => mounted ? setState(() => _access = s['notif_listener'] == true) : null);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Мои траты'), actions: [
        IconButton(
            tooltip: 'Обновить',
            icon: const Icon(Icons.sync),
            onPressed: () async {
              await native.bankFlush();
              await Future.delayed(const Duration(seconds: 2));
              if (mounted) setState(() => _reload++);
            }),
      ]),
      body: Column(children: [
        if (_access == false)
          Card(
            color: kWarn.withOpacity(.12),
            margin: const EdgeInsets.fromLTRB(14, 10, 14, 0),
            child: ListTile(
              leading: const Icon(Icons.notifications_off_outlined, color: kWarn),
              title: const Text('Нет доступа к уведомлениям'),
              subtitle: const Text('Без него Джарвис не видит покупки. Нажмите и включите «Джарвис».'),
              onTap: () => native.openSettings('notif_listener'),
            ),
          ),
        SizedBox(
          height: 52,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.fromLTRB(14, 10, 14, 0),
            children: [
              for (final e in _periods.entries)
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: ChoiceChip(
                      label: Text(e.value), selected: _p == e.key, onSelected: (_) => setState(() => _p = e.key)),
                ),
            ],
          ),
        ),
        Expanded(
          child: Loader(
            reloadKey: '$_p/$_reload',
            load: () => api.call('spend_summary', {'preset': _p}, 60),
            builder: (context, d) => _view(d),
          ),
        ),
      ]),
    );
  }

  Widget _stat(String label, String value, {Color? color, Widget? sub}) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: BoxDecoration(
            color: kPanel, borderRadius: BorderRadius.circular(10), border: Border.all(color: kAccent.withOpacity(.15))),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
          Text(label, style: const TextStyle(color: kMuted, fontSize: 12)),
          const SizedBox(height: 4),
          Text(value,
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600, color: color ?? Colors.white),
              maxLines: 1,
              overflow: TextOverflow.ellipsis),
          if (sub != null) Padding(padding: const EdgeInsets.only(top: 2), child: sub),
        ]),
      );

  Widget _delta(num? now, num? prev) {
    if (now == null || prev == null || prev == 0) return const SizedBox();
    final ch = (now - prev) / prev.abs();
    return Text('${ch >= 0 ? '▲' : '▼'} ${(ch.abs() * 100).round()}% к прошлому',
        style: TextStyle(fontSize: 11, color: ch <= 0 ? kGood : kBad));
  }

  Widget _view(dynamic d) {
    if (d == null) return const SizedBox();
    final groups = (d['groups'] as List? ?? []);
    final cats = [for (final c in (d['categories'] as List? ?? [])) '$c'];
    final empty = (d['count'] as num? ?? 0) == 0;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('${d['period']?['label'] ?? ''}', style: const TextStyle(color: kMuted)),
      const SizedBox(height: 8),
      StatGrid([
        _stat('Потрачено', rub(d['total']), color: kAccent, sub: _delta(d['total'], d['prev_total'])),
        _stat('Пришло', rub(d['income']), color: kGood),
        _stat('Переводы', rub(d['transfers'])),
      ]),
      if (empty)
        const Padding(
          padding: EdgeInsets.only(top: 16),
          child: Text(
              'Покупок пока нет. Они появятся с новыми уведомлениями банков (пуш или SMS). '
              'Если магазин попал не в ту категорию — нажмите на покупку или скажите Джарвису «Пятёрочка — это продукты».',
              style: TextStyle(color: kMuted)),
        ),
      if (groups.isNotEmpty) const SectionTitle('По категориям'),
      for (final g in groups) _group(Map<String, dynamic>.from(g), cats),
    ]);
  }

  Widget _group(Map<String, dynamic> g, List<String> cats) {
    final items = (g['items'] as List? ?? []);
    return Card(
      child: Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          tilePadding: const EdgeInsets.symmetric(horizontal: 14),
          title: Row(children: [
            Expanded(child: Text('${g['name']}')),
            Text(rub(g['total']), style: const TextStyle(fontWeight: FontWeight.w600)),
          ]),
          subtitle: Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Row(children: [
              Expanded(
                child: LinearProgressIndicator(
                    value: ((g['share'] as num?) ?? 0).toDouble().clamp(0, 1),
                    minHeight: 3,
                    borderRadius: BorderRadius.circular(2)),
              ),
              const SizedBox(width: 8),
              Text('${pct(g['share'])} · ${g['count']} шт.', style: const TextStyle(color: kMuted, fontSize: 11)),
            ]),
          ),
          childrenPadding: const EdgeInsets.fromLTRB(4, 0, 4, 6),
          children: [
            for (final it in items)
              ListTile(
                dense: true,
                title: Text('${(it['merchant'] ?? '').toString().isEmpty ? 'Без названия' : it['merchant']}'),
                subtitle: Text([it['when'], it['bank'], if ('${it['card'] ?? ''}'.isNotEmpty) '*${it['card']}'].join(' · '),
                    style: const TextStyle(color: kMuted, fontSize: 11)),
                trailing: Text(rub(it['amount'])),
                onTap: () => _edit(Map<String, dynamic>.from(it), cats),
              ),
          ],
        ),
      ),
    );
  }

  Future<void> _edit(Map<String, dynamic> it, List<String> cats) async {
    final r = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (c) => SafeArea(
        child: ListView(shrinkWrap: true, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: Text('${it['raw'] ?? ''}', style: const TextStyle(color: kMuted, fontSize: 12)),
          ),
          for (final cat in cats)
            ListTile(
              dense: true,
              title: Text(cat),
              trailing: cat == it['category'] ? const Icon(Icons.check, color: kAccent) : null,
              onTap: () => Navigator.pop(c, cat),
            ),
          ListTile(
            dense: true,
            leading: const Icon(Icons.delete_outline, color: kBad),
            title: const Text('Это не покупка — убрать', style: TextStyle(color: kBad)),
            onTap: () => Navigator.pop(c, '__del'),
          ),
        ]),
      ),
    );
    if (r == null || r == it['category']) return;
    try {
      if (r == '__del') {
        await api.call('spend_del', {'id': it['id']});
      } else {
        final x = await api.call('spend_set_cat', {'id': it['id'], 'category': r, 'all': true});
        if (mounted && (x['changed'] ?? 0) > 1) toast(context, 'Поправил покупок в этом магазине: ${x['changed']}');
      }
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
    if (mounted) setState(() => _reload++);
  }
}
