import 'package:flutter/material.dart';

import 'api.dart';
import 'clinic_screen.dart';
import 'ui.dart';

/// «Финансы»: доходы из 1С по врачам, расходы из «Реестра расходов» и ручные, итог и сравнение с прошлым
/// периодом, возможные дубли расходов (решить одним нажатием). Данные — finance_core на компьютере.
class FinanceTab extends StatefulWidget {
  const FinanceTab({super.key});
  @override
  State<FinanceTab> createState() => _FinanceTabState();
}

class _FinanceTabState extends State<FinanceTab> {
  String _p = 'month';
  int _reload = 0;
  static const _periods = {
    'today': 'Сегодня',
    'week': 'Неделя',
    'month': 'Месяц',
    'last_month': 'Прошлый месяц',
    'year': 'Год',
  };

  Future<void> _refresh() async {
    try {
      await api.call('fin_refresh', {}, 30);
      if (mounted) toast(context, 'Пересчитываю — обновлю через несколько секунд');
      await Future.delayed(const Duration(seconds: 6));
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
    if (mounted) setState(() => _reload++);
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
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
            IconButton(tooltip: 'Пересчитать', icon: const Icon(Icons.sync, size: 20), onPressed: _refresh),
          ],
        ),
      ),
      Expanded(
        child: Loader(
          reloadKey: '$_p/$_reload',
          load: () => api.call('fin_summary', {'preset': _p}, 120),
          builder: (context, d) => _view(d),
        ),
      ),
    ]);
  }

  Widget _delta(num? now, num? prev, {bool lessIsGood = false}) {
    if (now == null || prev == null || prev == 0) return const SizedBox();
    final ch = (now - prev) / prev.abs();
    final good = lessIsGood ? ch <= 0 : ch >= 0;
    return Text('${ch >= 0 ? '▲' : '▼'} ${(ch.abs() * 100).round()}% к прошлому',
        style: TextStyle(fontSize: 11, color: good ? kGood : kBad));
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

  Widget _view(dynamic d) {
    if (d == null) return const SizedBox();
    final t = Map<String, dynamic>.from(d['totals'] ?? {});
    final prev = t['prev'] is Map ? Map<String, dynamic>.from(t['prev']) : <String, dynamic>{};
    final inc = Map<String, dynamic>.from(d['income'] ?? {});
    final exp = Map<String, dynamic>.from(d['expenses'] ?? {});
    final period = Map<String, dynamic>.from(d['period'] ?? {});
    final profit = t['profit'] as num?;
    final docs = (inc['doctors'] as List? ?? []);
    final groups = (exp['groups'] as List? ?? []);
    final dups = (d['dups_pending'] as num?) ?? 0;
    final job = d['job'] is Map ? Map<String, dynamic>.from(d['job']) : <String, dynamic>{};
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('${period['label'] ?? ''} · ${_dmy(period['from'])} — ${_dmy(period['to'])}',
          style: const TextStyle(color: kMuted)),
      if (job['running'] == true)
        Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text('Идёт пересчёт: ${job['what'] ?? ''}', style: const TextStyle(color: kWarn, fontSize: 12))),
      const SizedBox(height: 8),
      StatGrid([
        _stat('Доход', rub(t['income']), color: kAccent, sub: _delta(t['income'], prev['income'])),
        _stat('Расход', rub(t['expenses']), sub: _delta(t['expenses'], prev['expenses'], lessIsGood: true)),
        _stat('Прибыль', rub(profit), color: (profit ?? 0) >= 0 ? kGood : kBad, sub: _delta(profit, prev['profit'])),
        _stat('Рентабельность', pct(t['margin'])),
      ]),
      if (inc['error'] != null)
        Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text('Доход из 1С не получен: ${inc['error']}', style: const TextStyle(color: kWarn))),
      if (dups > 0)
        Card(
          color: kWarn.withOpacity(.12),
          child: ListTile(
            leading: const Icon(Icons.content_copy, color: kWarn),
            title: Text('Возможные дубли расходов: $dups'),
            subtitle: const Text('Пока не решите, они не входят в расходы'),
            trailing: const Icon(Icons.chevron_right),
            onTap: () async {
              await Navigator.of(context).push(MaterialPageRoute(builder: (_) => const DupsPage()));
              if (mounted) setState(() => _reload++);
            },
          ),
        ),
      if ((exp['check'] as num? ?? 0) > 0)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text('Строк «проверить» в реестре: ${exp['check']}', style: const TextStyle(color: kWarn, fontSize: 12)),
        ),
      const SectionTitle('Доход'),
      Text(
          [
            if (inc['cash'] != null) 'наличными ${rub(inc['cash'])}',
            if (inc['card'] != null) 'картой ${rub(inc['card'])}',
            if (inc['visits'] != null) 'приёмов ${inc['visits']}',
            if ((inc['first'] ?? 0) > 0) 'первичных ${inc['first']}',
          ].join(' · '),
          style: const TextStyle(color: kMuted, fontSize: 13)),
      const SizedBox(height: 4),
      for (final r in docs)
        Card(
          child: ListTile(
            dense: true,
            title: Text('${r['name']}'),
            subtitle: Text([if ('${r['spec'] ?? ''}'.isNotEmpty) '${r['spec']}', 'приёмов ${r['visits'] ?? 0}'].join(' · ')),
            trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
              Text(rub(r['total']), style: const TextStyle(fontWeight: FontWeight.w600)),
              Text(pct(r['share']), style: const TextStyle(color: kMuted, fontSize: 11)),
            ]),
          ),
        ),
      const SectionTitle('Расходы'),
      if (exp['registry'] != true)
        const Text('Реестра расходов пока нет — на компьютере скажите «разбери расходы».', style: TextStyle(color: kMuted)),
      for (final g in groups) _group(Map<String, dynamic>.from(g)),
      if ((exp['manual_total'] as num? ?? 0) > 0)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text('В том числе внесено вручную: ${rub(exp['manual_total'])}',
              style: const TextStyle(color: kMuted, fontSize: 12)),
        ),
    ]);
  }

  Widget _group(Map<String, dynamic> g) {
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
              Text(pct(g['share']), style: const TextStyle(color: kMuted, fontSize: 11)),
            ]),
          ),
          childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 10),
          children: [
            for (final it in items)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 3),
                child: Row(children: [
                  if (it['manual'] == true) const Padding(padding: EdgeInsets.only(right: 4), child: Icon(Icons.edit, size: 12, color: kMuted)),
                  Expanded(child: Text('${it['name']}', maxLines: 2, overflow: TextOverflow.ellipsis)),
                  if ((it['count'] ?? 0) > 1) Text('${it['count']} × ', style: const TextStyle(color: kMuted, fontSize: 12)),
                  Text(rub(it['total'])),
                ]),
              ),
            if ((g['more'] ?? 0) > 0)
              Text('и ещё ${g['more']} — подробно в окне Джарвиса на компьютере',
                  style: const TextStyle(color: kMuted, fontSize: 12)),
          ],
        ),
      ),
    );
  }
}

String _dmy(dynamic iso) {
  final s = '${iso ?? ''}';
  final m = RegExp(r'^(\d{4})-(\d{2})-(\d{2})').firstMatch(s);
  return m == null ? s : '${m[3]}.${m[2]}.${m[1]}';
}

/// Возможные дубли: два похожих расхода (сумма и контрагент совпали, даты рядом). Решение — одним нажатием.
class DupsPage extends StatefulWidget {
  const DupsPage({super.key});
  @override
  State<DupsPage> createState() => _DupsPageState();
}

class _DupsPageState extends State<DupsPage> {
  Map<String, dynamic>? _d;
  String _error = '';
  final Set<String> _busy = {};

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final r = Map<String, dynamic>.from(await api.call('fin_dups', {}, 60));
      if (mounted) setState(() {
        _d = r;
        _error = '';
      });
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  Future<void> _decide(String id, String decision) async {
    setState(() => _busy.add(id));
    try {
      final r = Map<String, dynamic>.from(await api.call('fin_decide', {'id': id, 'decision': decision}, 60));
      if (mounted) setState(() => _d = r);
    } catch (e) {
      if (mounted) toast(context, '$e');
    } finally {
      if (mounted) setState(() => _busy.remove(id));
    }
  }

  Widget _side(String title, dynamic x) {
    if (x is! Map) return Text('$title: —', style: const TextStyle(color: kMuted));
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(title, style: const TextStyle(color: kMuted, fontSize: 11)),
      Text('${x['cp'] ?? '—'}', style: const TextStyle(fontWeight: FontWeight.w600)),
      Text([
        rub(x['amount']),
        _dmy(x['d']),
        if ('${x['num'] ?? ''}'.isNotEmpty) '№ ${x['num']}',
        if ('${x['group'] ?? ''}'.isNotEmpty) '${x['group']}',
      ].join(' · ')),
      if ('${x['src'] ?? ''}'.isNotEmpty)
        Text('${x['src']}', style: const TextStyle(color: kMuted, fontSize: 11), maxLines: 2, overflow: TextOverflow.ellipsis),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final pending = (_d?['pending'] as List? ?? []);
    final decided = (_d?['decided'] as List? ?? []);
    return Scaffold(
      appBar: AppBar(title: const Text('Возможные дубли')),
      body: _d == null
          ? Center(child: _error.isEmpty ? const CircularProgressIndicator() : ErrorBox(_error, onRetry: _load))
          : RefreshIndicator(
              onRefresh: _load,
              child: ListView(padding: const EdgeInsets.fromLTRB(14, 10, 14, 30), children: [
                Text('Сумма и контрагент совпали, даты ближе ${_d?['days'] ?? 5} дней, а номера нет или он другой. '
                    'Пока не решите, второй расход не входит в итоги.',
                    style: const TextStyle(color: kMuted, fontSize: 12)),
                if (pending.isEmpty)
                  const Padding(padding: EdgeInsets.all(20), child: Text('Нерешённых дублей нет.', textAlign: TextAlign.center)),
                for (final p in pending)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        _side('Уже в расходах', p['a']),
                        const Divider(height: 18),
                        _side('Похожий', p['b']),
                        const SizedBox(height: 10),
                        if (_busy.contains(p['id']))
                          const LinearProgressIndicator(minHeight: 2)
                        else
                          Row(children: [
                            Expanded(
                              child: FilledButton.tonal(
                                  onPressed: () => _decide('${p['id']}', 'dup'), child: const Text('Это дубль')),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: OutlinedButton(
                                  onPressed: () => _decide('${p['id']}', 'different'), child: const Text('Разные счета')),
                            ),
                          ]),
                      ]),
                    ),
                  ),
                if (decided.isNotEmpty) const SectionTitle('Уже решено'),
                for (final p in decided)
                  Card(
                    child: ListTile(
                      dense: true,
                      title: Text('${((p['b'] ?? p['a']) as Map?)?['cp'] ?? '—'} · ${rub(((p['b'] ?? p['a']) as Map?)?['amount'])}'),
                      subtitle: Text('${p['decision'] == 'dup' ? 'дубль — не считается' : 'разные счета — оба в расходах'}'
                          '${'${p['at'] ?? ''}'.isNotEmpty ? ' · ${p['at']}' : ''}'),
                      trailing: _busy.contains(p['id'])
                          ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                          : TextButton(onPressed: () => _decide('${p['id']}', 'reset'), child: const Text('Отменить')),
                    ),
                  ),
              ]),
            ),
    );
  }
}
