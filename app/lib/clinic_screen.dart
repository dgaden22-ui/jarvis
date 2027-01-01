import 'package:flutter/material.dart';

import 'api.dart';
import 'cams_screen.dart';
import 'diary_screen.dart';
import 'finance_screen.dart';
import 'lock.dart';
import 'ui.dart';

/// Клиника: день, расписание врача с картами приёмов, период, финансы, камеры.
/// «Долги» и «Звонки» убраны 30.11.2026 — по просьбе, чтобы не перегружать (спросить можно в чате).
class ClinicScreen extends StatelessWidget {
  const ClinicScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 5,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Клиника'),
          bottom: const TabBar(
            isScrollable: true,
            tabAlignment: TabAlignment.start,
            tabs: [
              Tab(text: 'День'),
              Tab(text: 'Расписание ААА'),
              Tab(text: 'Период'),
              Tab(text: 'Финансы'),
              Tab(text: 'Камеры'),
            ],
          ),
        ),
        body: const TabBarView(children: [_DayTab(), ScheduleTab(), _PeriodTab(), Locked(title: 'Финансы', child: FinanceTab()), Locked(title: 'Камеры', child: CamsTab(tabIndex: 4))]),
      ),
    );
  }
}

/// Загрузка с индикатором, ошибкой и «потяни, чтобы обновить».
class Loader extends StatefulWidget {
  final Future<dynamic> Function() load;
  final Widget Function(BuildContext, dynamic) builder;
  final Object? reloadKey;
  const Loader({super.key, required this.load, required this.builder, this.reloadKey});
  @override
  State<Loader> createState() => _LoaderState();
}

class _LoaderState extends State<Loader> with AutomaticKeepAliveClientMixin {
  dynamic _data;
  String _error = '';
  bool _busy = true;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    _go();
  }

  @override
  void didUpdateWidget(covariant Loader old) {
    super.didUpdateWidget(old);
    if (old.reloadKey != widget.reloadKey) _go();
  }

  Future<void> _go() async {
    setState(() {
      _busy = true;
      _error = '';
    });
    try {
      final d = await widget.load();
      if (mounted) setState(() => _data = d);
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    if (_busy && _data == null) return const Center(child: CircularProgressIndicator());
    if (_error.isNotEmpty && _data == null) return Center(child: ErrorBox(_error, onRetry: _go));
    return RefreshIndicator(
      onRefresh: _go,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
        children: [
          if (_busy) const LinearProgressIndicator(minHeight: 2),
          if (_error.isNotEmpty) Text(_error, style: const TextStyle(color: kBad)),
          widget.builder(context, _data),
        ],
      ),
    );
  }
}

class _DayTab extends StatefulWidget {
  const _DayTab();
  @override
  State<_DayTab> createState() => _DayTabState();
}

class _DayTabState extends State<_DayTab> {
  DateTime _day = DateTime.now();

  bool _same(DateTime a, DateTime b) => a.year == b.year && a.month == b.month && a.day == b.day;

  @override
  Widget build(BuildContext context) {
    final today = DateTime.now();
    final tomorrow = today.add(const Duration(days: 1));
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 0),
          child: Row(
            children: [
              ChoiceChip(
                  label: const Text('Сегодня'),
                  selected: _same(_day, today),
                  onSelected: (_) => setState(() => _day = today)),
              const SizedBox(width: 8),
              ChoiceChip(
                  label: const Text('Завтра'),
                  selected: _same(_day, tomorrow),
                  onSelected: (_) => setState(() => _day = tomorrow)),
              const Spacer(),
              TextButton.icon(
                icon: const Icon(Icons.event, size: 18),
                label: Text(ruDate(_day)),
                onPressed: () async {
                  final d = await showDatePicker(
                    context: context,
                    initialDate: _day,
                    firstDate: today.subtract(const Duration(days: 365)),
                    lastDate: today.add(const Duration(days: 120)),
                    locale: const Locale('ru'),
                  );
                  if (d != null) setState(() => _day = d);
                },
              ),
            ],
          ),
        ),
        Expanded(
          child: Loader(
            reloadKey: isoDate(_day),
            load: () => api.call('clinic_day', {'date': isoDate(_day)}),
            builder: (context, d) => _dayView(d),
          ),
        ),
      ],
    );
  }

  Widget _dayView(dynamic d) {
    if (d == null) return const SizedBox();
    final docs = (d['doctors'] as List? ?? []);
    final hasMoney = d['revenue'] != null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        StatGrid([
          if (hasMoney) Stat('Выручка', rub(d['revenue']), color: kAccent),
          Stat('Записей', '${d['booked_total'] ?? 0}'),
          Stat('Первичных', '${d['first_total'] ?? 0}'),
          if (hasMoney) Stat('Приёмов проведено', '${d['visits'] ?? 0}'),
          if (hasMoney) Stat('Неявок', '${d['noshow'] ?? 0}', color: (d['noshow'] ?? 0) > 0 ? kWarn : null),
          if (hasMoney) Stat('Заполняемость', pct(d['fill'])),
          if (hasMoney) Stat('Средний чек', rub(d['avg_check'])),
          if (hasMoney && d['cash'] != null) Stat('Наличными', rub(d['cash'])),
        ]),
        const SectionTitle('Врачи'),
        if (docs.isEmpty) const Text('Записей нет.', style: TextStyle(color: kMuted)),
        for (final r in docs)
          Card(
            child: ListTile(
              title: Text('${r['name'] ?? ''}'),
              subtitle: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text([
                    if ((r['spec'] ?? '').toString().isNotEmpty) '${r['spec']}',
                    'записей ${r['n'] ?? 0}',
                    if ((r['first'] ?? 0) > 0) 'первичных ${r['first']}',
                  ].join(' · ')),
                  if (r['revenue'] != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 3),
                      child: Text('Сдал: ${rub(r['revenue'])}',
                          style: const TextStyle(color: kAccent, fontWeight: FontWeight.w600)),
                    ),
                ],
              ),
              trailing: _load(r),
            ),
          ),
      ],
    );
  }

  Widget? _load(dynamic r) {
    final sched = (r['sched'] as num?) ?? 0;
    final booked = (r['booked'] as num?) ?? 0;
    final free = (r['free'] as num?) ?? 0;
    if (sched <= 0) return null;
    final f = (booked / sched).clamp(0, 1).toDouble();
    return SizedBox(
      width: 74,
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Text(pct(f), style: TextStyle(color: f >= .8 ? kGood : (f < .5 ? kWarn : Colors.white))),
          const SizedBox(height: 4),
          LinearProgressIndicator(value: f, minHeight: 4, borderRadius: BorderRadius.circular(2)),
          if (free >= 1) Text('своб. ${free.round()} ч', style: const TextStyle(fontSize: 11, color: kMuted)),
        ],
      ),
    );
  }
}

class _PeriodTab extends StatefulWidget {
  const _PeriodTab();
  @override
  State<_PeriodTab> createState() => _PeriodTabState();
}

class _PeriodTabState extends State<_PeriodTab> {
  String _p = 'month';
  static const _periods = {
    'week': 'Неделя',
    'last_week': 'Прошлая неделя',
    'month': 'Месяц',
    'last_month': 'Прошлый месяц',
  };

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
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
            reloadKey: _p,
            load: () => api.call('clinic_stats', {'period': _p}),
            builder: (context, d) => _view(d),
          ),
        ),
      ],
    );
  }

  Widget _view(dynamic d) {
    if (d == null) return const SizedBox();
    final plan = d['план_месяца'] as num?;
    final rev = d['выручка'] as num?;
    final docs = (d['врачи'] as List? ?? []);
    final top = (d['топ_услуг'] as List? ?? []);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('${d['с']} — ${d['по']}', style: const TextStyle(color: kMuted)),
        const SizedBox(height: 8),
        StatGrid([
          Stat('Выручка', rub(rev), color: kAccent),
          if (plan != null && plan > 0 && rev != null) Stat('План месяца', '${(rev / plan * 100).round()}%'),
          Stat('Приёмов', '${d['приёмов'] ?? 0}'),
          Stat('Новых пациентов', '${d['новых_пациентов'] ?? 0}'),
          Stat('Средний чек', rub(d['средний_чек'])),
          Stat('Заполняемость', pct(d['заполняемость'])),
          Stat('Неявок', '${d['неявок'] ?? 0} (${pct(d['доля_неявок'])})', color: kWarn),
          Stat('Потери от неявок', rub(d['потери_от_неявок_и_отмен_руб']), color: kBad),
        ]),
        const SectionTitle('Врачи'),
        for (final r in docs)
          Card(
            child: ListTile(
              title: Text('${r['врач']}'),
              subtitle: Text('приёмов ${r['приёмов']} · новых ${r['новых']} · чек ${rub(r['средний_чек'])}'
                  '${r['заполняемость'] != null ? ' · заполн. ${pct(r['заполняемость'])}' : ''}'),
              trailing: Text(rub(r['выручка']), style: const TextStyle(fontWeight: FontWeight.w600)),
            ),
          ),
        if (top.isNotEmpty) const SectionTitle('Топ услуг'),
        for (final r in top)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 4),
            child: Row(children: [
              Expanded(child: Text('${r['услуга']}', maxLines: 2, overflow: TextOverflow.ellipsis)),
              Text('${r['кол']} × ', style: const TextStyle(color: kMuted)),
              Text(rub(r['сумма'])),
            ]),
          ),
      ],
    );
  }
}
