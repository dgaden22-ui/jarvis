import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'native.dart';
import 'ui.dart';
import 'voice_input.dart';

/// Цвета статусов приёма в расписании.
const kPink = Color(0xFFFF8FB8); // приём ещё не проведён
const kBlue = Color(0xFF46C8FF); // проведён, карта не заполнена
const kGreen = Color(0xFF5DFFB0); // карта заполнена (вручную или Джарвисом)
const kGray = Color(0xFF6E7F8C); // отменён / не пришёл

Color statusColor(String s) => switch (s) {
      'green' => kGreen,
      'blue' => kBlue,
      'gray' => kGray,
      _ => kPink,
    };

String statusText(String s) => switch (s) {
      'green' => 'карта заполнена',
      'blue' => 'приём проведён, карты нет',
      'gray' => 'отменён / не пришёл',
      _ => 'приём ещё не проведён',
    };

/// Вкладка «Расписание ААА»: приёмы врача за день с цветом статуса карты.
class ScheduleTab extends StatefulWidget {
  const ScheduleTab({super.key});
  @override
  State<ScheduleTab> createState() => _ScheduleTabState();
}

class _ScheduleTabState extends State<ScheduleTab> with AutomaticKeepAliveClientMixin {
  DateTime _day = DateTime.now();
  String _doctor = ''; // ключ врача 1С; пусто — по умолчанию Врач
  Map<String, dynamic>? _data;
  String _error = '';
  bool _busy = false;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    _init();
  }

  Future<void> _init() async {
    try {
      final sp = await SharedPreferences.getInstance();
      _doctor = sp.getString('diary_doctor') ?? '';
    } catch (_) {}
    _load();
  }

  Future<void> _pickDoctor() async {
    final docs = [for (final x in (_data?['doctors'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
    if (docs.length < 2) {
      toast(context, 'Другого врача для выбора нет');
      return;
    }
    final cur = '${_data?['doctor_key'] ?? ''}';
    final k = await showModalBottomSheet<String>(
      context: context,
      backgroundColor: kPanel,
      builder: (ctx) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          const Padding(
            padding: EdgeInsets.fromLTRB(16, 16, 16, 6),
            child: Text('Чьё расписание показать', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
          ),
          for (final d in docs)
            ListTile(
              leading: Icon(d['key'] == cur ? Icons.radio_button_checked : Icons.radio_button_off, color: kAccent),
              title: Text('${d['name']}'),
              onTap: () => Navigator.pop(ctx, '${d['key']}'),
            ),
          const SizedBox(height: 8),
        ]),
      ),
    );
    if (k == null || k == cur) return;
    // первый в списке — Врач (по умолчанию): его не запоминаем, чтобы вкладка всегда открывалась с него
    final def = docs.isNotEmpty && docs.first['key'] == k;
    _doctor = def ? '' : k;
    try {
      final sp = await SharedPreferences.getInstance();
      if (def) {
        await sp.remove('diary_doctor');
      } else {
        await sp.setString('diary_doctor', k);
      }
    } catch (_) {}
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _busy = true;
      _error = '';
    });
    try {
      final d = Map<String, dynamic>.from(await api.call('diary_day', {'date': isoDate(_day), if (_doctor.isNotEmpty) 'doctor': _doctor}));
      if (mounted) setState(() => _data = d);
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _shift(int days) {
    setState(() => _day = _day.add(Duration(days: days)));
    _load();
  }

  Future<void> _open(Map<String, dynamic> it) async {
    final st = '${it['status']}';
    if (st == 'gray') {
      toast(context, 'Приём отменён или пациент не пришёл');
      return;
    }
    if ('${it['visit'] ?? ''}'.isEmpty) {
      toast(context, 'Приём ещё не проведён в 1С — проведите его и выставьте счёт, потом заполните карту');
      return;
    }
    final changed = await Navigator.of(context).push<bool>(MaterialPageRoute(
      builder: (_) => DiaryScreen(visit: '${it['visit']}', patient: '${it['patient']}', time: '${it['time']}'),
    ));
    if (changed == true) _load();
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final items = [for (final x in (_data?['items'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(6, 6, 6, 0),
          child: Row(
            children: [
              IconButton(icon: const Icon(Icons.chevron_left), onPressed: () => _shift(-1)),
              Expanded(
                child: TextButton(
                  onPressed: () {
                    setState(() => _day = DateTime.now());
                    _load();
                  },
                  child: Text(ruDate(_day), style: const TextStyle(fontSize: 16)),
                ),
              ),
              IconButton(icon: const Icon(Icons.chevron_right), onPressed: () => _shift(1)),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(14, 0, 8, 4),
          child: Row(children: [
            const Expanded(
              child: Wrap(spacing: 12, runSpacing: 4, children: [
                _Legend(kPink, 'не проведён'),
                _Legend(kBlue, 'нет карты'),
                _Legend(kGreen, 'карта есть'),
              ]),
            ),
            ActionChip(
              avatar: const Icon(Icons.person_outline, size: 16),
              label: Text('${_data?['doctor'] ?? 'Врач'}', style: const TextStyle(fontSize: 12)),
              onPressed: _busy ? null : _pickDoctor,
            ),
          ]),
        ),
        if (_busy) const LinearProgressIndicator(minHeight: 2),
        Expanded(
          child: RefreshIndicator(
            onRefresh: _load,
            child: ListView(
              padding: const EdgeInsets.fromLTRB(14, 6, 14, 30),
              children: [
                if (_error.isNotEmpty) ErrorBox(_error, onRetry: _load),
                if (_data != null && items.isEmpty)
                  const Padding(
                    padding: EdgeInsets.all(24),
                    child: Text('На этот день приёмов нет.', textAlign: TextAlign.center, style: TextStyle(color: kMuted)),
                  ),
                for (final it in items) _row(it),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _row(Map<String, dynamic> it) {
    final c = statusColor('${it['status']}');
    final gray = it['status'] == 'gray';
    return Card(
      color: c.withOpacity(gray ? .06 : .13),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10), side: BorderSide(color: c.withOpacity(.55))),
      child: InkWell(
        borderRadius: BorderRadius.circular(10),
        onTap: () => _open(it),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
          child: Row(
            children: [
              Container(width: 6, height: 40, decoration: BoxDecoration(color: c, borderRadius: BorderRadius.circular(3))),
              const SizedBox(width: 12),
              SizedBox(
                width: 52,
                child: Text('${it['time'] ?? ''}',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: gray ? kMuted : Colors.white)),
              ),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('${it['patient'] ?? ''}',
                        style: TextStyle(
                            fontSize: 15,
                            color: gray ? kMuted : Colors.white,
                            decoration: gray ? TextDecoration.lineThrough : null)),
                    const SizedBox(height: 2),
                    Text(statusText('${it['status']}'), style: TextStyle(fontSize: 12, color: c)),
                  ],
                ),
              ),
              Icon(it['status'] == 'green' ? Icons.check_circle : Icons.edit_note, color: c),
            ],
          ),
        ),
      ),
    );
  }
}

class _Legend extends StatelessWidget {
  final Color color;
  final String text;
  const _Legend(this.color, this.text);
  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        Container(width: 10, height: 10, decoration: BoxDecoration(color: color, shape: BoxShape.circle)),
        const SizedBox(width: 5),
        Text(text, style: const TextStyle(fontSize: 12, color: kMuted)),
      ]);
}

/// Карта приёма: выбор шаблона 1С, диктовка голосом, правки, запись в 1С.
class DiaryScreen extends StatefulWidget {
  final String visit;
  final String patient;
  final String time;
  const DiaryScreen({super.key, required this.visit, required this.patient, required this.time});
  @override
  State<DiaryScreen> createState() => _DiaryScreenState();
}

class _DiaryScreenState extends State<DiaryScreen> {
  // ортодонтические шаблоны — наверх списка
  static const _top = ['Активация', 'Фиксация', 'Снятие брекет-системы', 'Консультация ортодонта', 'Сдача съемного аппарата', 'Диагностика'];

  final _voice = VoiceInput();
  final _input = TextEditingController();
  bool _listening = false;
  String _partial = '';

  bool _busy = true;
  String _error = '';
  bool _saved = false; // карта уже в 1С
  bool _savedNow = false; // записали только что (можно откатить)
  bool _dirty = false;
  String _templateKey = '';
  String _template = '';
  List<Map<String, dynamic>> _fields = [];
  Set<String> _changed = {};
  String _say = '';
  List<String> _questions = [];

  @override
  void initState() {
    super.initState();
    _open();
  }

  @override
  void dispose() {
    _voice.cancel();
    native.wakeResume();
    _input.dispose();
    super.dispose();
  }

  Future<void> _open([String template = '']) async {
    setState(() {
      _busy = true;
      _error = '';
    });
    try {
      final r = Map<String, dynamic>.from(await api.call('diary_open', {
        'visit': widget.visit,
        if (template.isNotEmpty) 'template': template,
      }));
      if (r['need_template'] == true) {
        if (mounted) setState(() => _busy = false);
        final t = await _pickTemplate();
        if (t == null) {
          if (mounted) Navigator.of(context).pop(false);
          return;
        }
        return _open(t);
      }
      if (!mounted) return;
      setState(() {
        _saved = r['saved'] == true;
        _templateKey = '${r['template_key'] ?? ''}';
        _template = '${r['template'] ?? ''}';
        _fields = [for (final f in (r['fields'] as List? ?? [])) Map<String, dynamic>.from(f as Map)];
        _changed = {};
        _dirty = false;
      });
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<String?> _pickTemplate() async {
    List<Map<String, dynamic>> items;
    try {
      final r = Map<String, dynamic>.from(await api.call('diary_templates'));
      items = [for (final x in (r['items'] as List? ?? [])) Map<String, dynamic>.from(x as Map)];
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
      return null;
    }
    int rank(Map<String, dynamic> t) {
      final i = _top.indexOf('${t['name']}');
      return i < 0 ? 100 : i;
    }

    items.sort((a, b) {
      final r = rank(a).compareTo(rank(b));
      return r != 0 ? r : '${a['name']}'.compareTo('${b['name']}');
    });
    if (!mounted) return null;
    return showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      backgroundColor: kPanel,
      builder: (ctx) => DraggableScrollableSheet(
        expand: false,
        initialChildSize: .7,
        maxChildSize: .95,
        builder: (ctx, sc) => ListView(
          controller: sc,
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 24),
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(6, 4, 6, 10),
              child: Text('Шаблон карты · ${widget.patient}', style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w600)),
            ),
            for (final t in items)
              Card(
                child: ListTile(
                  leading: Icon(rank(t) < 100 ? Icons.star_rounded : Icons.description_outlined,
                      color: rank(t) < 100 ? kAccent : kMuted),
                  title: Text('${t['name']}'),
                  subtitle: Text('полей: ${t['n']}', style: const TextStyle(color: kMuted, fontSize: 12)),
                  onTap: () => Navigator.of(ctx).pop('${t['key']}'),
                ),
              ),
          ],
        ),
      ),
    );
  }

  // ---------------------------------------------------------------- голос
  Future<void> _mic() async {
    if (_listening) {
      await _voice.done(); // повторное нажатие = «Готово»
      return;
    }
    await native.wakePause(300); // микрофон нужен диктовке
    final ok = await _voice.start(
      minSilence: 3, // диктовка карты: врач думает между фразами — пауза не короче 3 с
      onText: (t) {
        if (mounted) setState(() => _partial = t);
      },
      onFinish: (t) {
        if (!mounted) return;
        setState(() {
          _listening = false;
          _partial = '';
        });
        if (t.trim().isNotEmpty) _send(t);
      },
    );
    if (!ok) {
      if (mounted) toast(context, 'Распознавание речи недоступно — нужен Google или разрешение на микрофон');
      return;
    }
    if (mounted) {
      setState(() {
        _listening = true;
        _partial = '';
      });
    }
  }

  Future<void> _send(String text) async {
    final t = text.trim();
    if (t.isEmpty || _fields.isEmpty) return;
    setState(() {
      _busy = true;
      _say = '«$t»';
      _questions = [];
    });
    try {
      final r = Map<String, dynamic>.from(await api.call('diary_fill', {
        'template': _template,
        'fields': _fields,
        'text': t,
      }, 120));
      if (!mounted) return;
      setState(() {
        _fields = [for (final f in (r['fields'] as List? ?? [])) Map<String, dynamic>.from(f as Map)];
        final ch = [for (final x in (r['changed'] as List? ?? [])) '$x'];
        _changed = ch.toSet();
        _dirty = _dirty || ch.isNotEmpty;
        _say = '${r['say'] ?? ''}'.trim().isNotEmpty ? '${r['say']}' : (ch.isEmpty ? 'Ничего не изменил.' : 'Изменил: ${ch.join(', ')}');
        _questions = [for (final x in (r['questions'] as List? ?? [])) '$x'];
      });
      _input.clear();
    } catch (e) {
      if (mounted) toast(context, '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _editField(int i) async {
    final f = _fields[i];
    final c = TextEditingController(text: '${f['text'] ?? ''}');
    final res = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('${f['name']}'),
        content: SizedBox(
          width: double.maxFinite,
          child: TextField(controller: c, maxLines: 10, minLines: 3, autofocus: true),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Отмена')),
          FilledButton(onPressed: () => Navigator.pop(ctx, c.text), child: const Text('Готово')),
        ],
      ),
    );
    if (res != null && res != '${f['text'] ?? ''}') {
      setState(() {
        _fields[i] = {...f, 'text': res.trim()};
        _changed = {'${f['name']}'};
        _dirty = true;
      });
    }
  }

  Future<void> _save() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Записать карту в 1С?'),
        content: Text('${widget.patient}, ${widget.time}\nШаблон «$_template»'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Нет')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Записать')),
        ],
      ),
    );
    if (ok != true) return;
    setState(() => _busy = true);
    try {
      final r = Map<String, dynamic>.from(await api.call('diary_save', {
        'visit': widget.visit,
        'template_key': _templateKey,
        'patient': widget.patient,
        'fields': _fields,
      }));
      if (!mounted) return;
      toast(context, '${r['text'] ?? ''}');
      if (r['ok'] == true) {
        setState(() {
          _saved = true;
          _savedNow = true;
          _dirty = false;
          _changed = {};
        });
      }
    } catch (e) {
      if (mounted) toast(context, '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _undo() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Удалить карту из 1С?'),
        content: const Text('Джарвис удалит из 1С карту, которую записал последней.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Нет')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Удалить')),
        ],
      ),
    );
    if (ok != true) return;
    setState(() => _busy = true);
    try {
      final r = Map<String, dynamic>.from(await api.call('diary_undo'));
      if (!mounted) return;
      toast(context, '${r['text'] ?? ''}');
      setState(() {
        _saved = false;
        _savedNow = false;
        _dirty = true;
      });
    } catch (e) {
      if (mounted) toast(context, '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<bool> _confirmLeave() async {
    if (!_dirty || _saved) return true;
    final r = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Выйти без записи?'),
        content: const Text('Надиктованная карта не записана в 1С.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Остаться')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Выйти')),
        ],
      ),
    );
    return r == true;
  }

  // ---------------------------------------------------------------- экран
  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: !_dirty || _saved,
      onPopInvokedWithResult: (didPop, _) async {
        if (didPop) return;
        if (await _confirmLeave() && context.mounted) Navigator.of(context).pop(_savedNow);
      },
      child: Scaffold(
        appBar: AppBar(
          leading: BackButton(onPressed: () async {
            if (await _confirmLeave() && context.mounted) Navigator.of(context).pop(_savedNow || _saved);
          }),
          title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(widget.patient, style: const TextStyle(fontSize: 17)),
            Text([widget.time, if (_template.isNotEmpty) _template].join(' · '),
                style: const TextStyle(fontSize: 12, color: kMuted)),
          ]),
          actions: [
            if (!_saved && _fields.isNotEmpty)
              IconButton(
                tooltip: 'Другой шаблон',
                icon: const Icon(Icons.swap_horiz),
                onPressed: _busy
                    ? null
                    : () async {
                        final t = await _pickTemplate();
                        if (t != null) _open(t);
                      },
              ),
          ],
        ),
        body: Column(
          children: [
            if (_busy) const LinearProgressIndicator(minHeight: 2),
            if (_saved)
              Container(
                width: double.infinity,
                color: kGreen.withOpacity(.12),
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                child: Row(children: [
                  const Icon(Icons.check_circle, color: kGreen, size: 18),
                  const SizedBox(width: 8),
                  Expanded(
                      child: Text(_savedNow ? 'Карта записана в 1С' : 'Карта уже заполнена в 1С',
                          style: const TextStyle(color: kGreen))),
                  if (_savedNow) TextButton(onPressed: _busy ? null : _undo, child: const Text('Отменить запись')),
                ]),
              ),
            Expanded(
              child: _error.isNotEmpty
                  ? ErrorBox(_error, onRetry: () => _open())
                  : ListView(
                      padding: const EdgeInsets.fromLTRB(12, 8, 12, 16),
                      children: [
                        if (_say.isNotEmpty)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 6),
                            child: Text(_say, style: const TextStyle(color: kAccent)),
                          ),
                        for (final q in _questions)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 4),
                            child: Text('? $q', style: const TextStyle(color: kWarn)),
                          ),
                        for (var i = 0; i < _fields.length; i++) _field(i),
                      ],
                    ),
            ),
            if (!_saved && _fields.isNotEmpty) _bottom(),
          ],
        ),
      ),
    );
  }

  Widget _field(int i) {
    final f = _fields[i];
    final hot = _changed.contains('${f['name']}');
    final text = '${f['text'] ?? ''}';
    return Card(
      color: hot ? kAccent.withOpacity(.12) : null,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(10),
        side: BorderSide(color: hot ? kAccent : kAccent.withOpacity(.18)),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(10),
        onTap: _saved || _busy ? null : () => _editField(i),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${f['name']}',
                style: TextStyle(fontSize: 12, letterSpacing: .4, color: hot ? kAccent : kMuted, fontWeight: FontWeight.w600)),
            const SizedBox(height: 4),
            Text(text.isEmpty ? '—' : text, style: TextStyle(fontSize: 14, color: text.isEmpty ? kMuted : Colors.white)),
          ]),
        ),
      ),
    );
  }

  Widget _bottom() {
    return SafeArea(
      top: false,
      child: Container(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 10),
        decoration: BoxDecoration(color: kPanel, border: Border(top: BorderSide(color: kAccent.withOpacity(.18)))),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          if (_listening)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Row(children: [
                Expanded(
                  child: Text(_partial.isEmpty ? 'Слушаю… Диктуйте приём или «исправь жалобы: …»' : _partial,
                      style: const TextStyle(color: kAccent)),
                ),
                FilledButton(onPressed: () => _voice.done(), child: const Text('Готово')),
              ]),
            ),
          Row(children: [
            Expanded(
              child: TextField(
                controller: _input,
                minLines: 1,
                maxLines: 3,
                enabled: !_busy,
                decoration: const InputDecoration(
                    hintText: 'Или напишите: «в лечении дуга 016 NiTi»', isDense: true),
                onSubmitted: (v) => _send(v),
                onChanged: (_) => setState(() {}),
              ),
            ),
            const SizedBox(width: 8),
            IconButton.filled(
              iconSize: 30,
              onPressed: _busy ? null : (_input.text.trim().isNotEmpty ? () => _send(_input.text) : _mic),
              icon: Icon(_listening ? Icons.check : (_input.text.trim().isNotEmpty ? Icons.send : Icons.mic)),
            ),
          ]),
          const SizedBox(height: 8),
          SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              onPressed: _busy || _listening ? null : _save,
              icon: const Icon(Icons.save_alt),
              label: const Text('Записать карту в 1С'),
            ),
          ),
        ]),
      ),
    );
  }
}
