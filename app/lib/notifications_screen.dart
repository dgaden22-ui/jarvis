import 'package:flutter/material.dart';

import 'agent_threads.dart';
import 'notes.dart';
import 'ui.dart';

/// Уведомления Джарвиса по дням, новые сверху. Открыли экран, значит прочитали.
class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});
  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      await notes.fetch();
      if (mounted) notes.markSeen();
    });
  }

  static DateTime? _at(Map n) => n['ts'] is num ? DateTime.fromMillisecondsSinceEpoch(((n['ts'] as num) * 1000).round()) : null;

  static String _day(DateTime d) {
    final now = DateTime.now();
    final days = DateTime(now.year, now.month, now.day).difference(DateTime(d.year, d.month, d.day)).inHours / 24;
    return days.round() == 0 ? 'Сегодня' : days.round() == 1 ? 'Вчера' : ruDate(d);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Уведомления')),
        body: AnimatedBuilder(
          animation: notes,
          builder: (context, _) {
            final rows = <Widget>[
              if (!notes.pushOn)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Text(
                      'Push-уведомления пока не включены${notes.pushInfo.isNotEmpty ? ' (${notes.pushInfo})' : ''}. Новые сообщения видны здесь, когда открываете приложение.',
                      style: const TextStyle(color: kMuted, fontSize: 13)),
                ),
            ];
            var day = '';
            for (final n in notes.items.reversed.take(100)) {
              final at = _at(n);
              final d = at == null ? '' : _day(at);
              if (d.isNotEmpty && d != day) {
                day = d;
                rows.add(SectionTitle(d));
              }
              final thread = agentThreadOf(n['kind']);
              rows.add(Card(
                clipBehavior: Clip.antiAlias,
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    SelectableText('${n['body']}', style: const TextStyle(fontSize: 15, height: 1.4)),
                    if (at != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 6),
                        child: Text(
                            '${at.hour.toString().padLeft(2, '0')}:${at.minute.toString().padLeft(2, '0')}',
                            style: const TextStyle(color: kMuted, fontSize: 12)),
                      ),
                    if (thread != null)
                      TextButton(
                        style: TextButton.styleFrom(padding: EdgeInsets.zero),
                        onPressed: () => openAgentThread(context, thread),
                        child: const Text('Открыть задачу и файлы'),
                      ),
                  ]),
                ),
              ));
            }
            if (notes.items.isEmpty) {
              rows.add(const Padding(
                padding: EdgeInsets.only(top: 40),
                child: Text('Пока пусто', textAlign: TextAlign.center, style: TextStyle(color: kMuted)),
              ));
            }
            return RefreshIndicator(
              onRefresh: notes.fetch,
              child: ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 28), children: rows),
            );
          },
        ),
      );
}
