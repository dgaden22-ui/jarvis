import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'native.dart';
import 'ui.dart';

/// Для окон поверх всего приложения (разбор звонка из уведомления).
final navKey = GlobalKey<NavigatorState>();

/// Разбор звонка после разговора (08.12.2026).
/// Android не даёт приложениям звук звонка, поэтому берём запись встроенной «Записи звонков»:
/// телефон → ПК (кусочками) → Gemini/распознавание → итог, договорённости, задачи и сроки.
/// В задачи и напоминания попадает только то, что вы отметили.
class CallDigest {
  static const _ch = MethodChannel('jarvis/native');

  static Future<bool> enabled() async => (await SharedPreferences.getInstance()).getBool('call_digest') ?? true;
  static Future<void> setEnabled(bool v) async {
    (await SharedPreferences.getInstance()).setBool('call_digest', v);
    if (v) await askPermissions();
  }

  /// Доступ к записям (аудио) и к состоянию звонка — без них уведомление после звонка не появится.
  static Future<bool> askPermissions() async {
    final a = await Permission.audio.request();
    final s = Platform.isAndroid ? await Permission.storage.request() : PermissionStatus.granted;
    await Permission.phone.request();
    await Permission.notification.request();
    try {
      await _ch.invokeMethod('calls.watch');
    } catch (_) {}
    return a.isGranted || s.isGranted;
  }

  /// Найти запись (последнюю за сутки или по uri из уведомления), отправить на ПК и разобрать.
  /// Возвращает ответ ПК: {summary, tasks, reminders, who, text} или {error}.
  static Future<Map<String, dynamic>> run({String? uri, void Function(String)? progress}) async {
    progress?.call('Ищу запись звонка…');
    var rec = await _find(uri);
    if (rec['error'] == 'perm') {
      await askPermissions();
      rec = await _find(uri);
    }
    if (rec['error'] != null) {
      return {
        'error': rec['error'] == 'perm'
            ? 'Нет доступа к записям: разрешите «Музыка и аудио» для Джарвиса'
            : 'Не нашёл записей звонков за сутки. Включите в телефоне автоматическую запись разговоров.'
      };
    }
    final f = File('${rec['path']}');
    try {
      final bytes = await f.readAsBytes();
      if (bytes.length > 40 * 1024 * 1024) return {'error': 'Запись слишком большая (больше 40 МБ)'};
      progress?.call('Отправляю запись на компьютер…');
      final id = await native.uploadBytes('${rec['name']}', bytes);
      progress?.call('Джарвис слушает разговор…');
      final r = Map<String, dynamic>.from(await api.call('call_digest', {
        'file': id,
        'who': rec['who'] ?? '',
        'dir': rec['dir'] ?? '',
        'when': rec['date'] ?? 0,
        'sec': rec['sec'] ?? rec['duration'] ?? 0,
      }, 600));
      return r;
    } catch (e) {
      final s = '$e';
      return {'error': s.contains('неизвестная команда') ? 'Нужно обновить Джарвиса на компьютере' : 'Не получилось: $s'};
    } finally {
      try {
        await f.delete();
      } catch (_) {}
    }
  }

  static Future<Map<String, dynamic>> _find(String? uri) async {
    try {
      final since = DateTime.now().subtract(const Duration(hours: 24)).millisecondsSinceEpoch;
      final r = await _ch.invokeMethod<Map>('calls.latest', {'since': since, if (uri != null) 'uri': uri});
      return Map<String, dynamic>.from(r ?? {'error': 'none'});
    } catch (e) {
      return {'error': 'none'};
    }
  }

  /// Для голоса и живого разговора: разобрать и вернуть текстом (задачи добавляются по «добавь задачи из звонка»).
  static Future<String> asText() async {
    final r = await run();
    if (r['error'] != null) return '⚠️ ${r['error']}';
    return '${r['text'] ?? r['summary'] ?? 'Готово'}';
  }

  /// Нажали уведомление или кнопку: окно с итогом и галочками «что добавить».
  static Future<void> openSheet([String? uri]) async {
    final ctx = navKey.currentContext;
    if (ctx == null) return;
    await showModalBottomSheet(
      context: ctx,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (_) => _DigestSheet(uri: uri),
    );
  }
}

class _DigestSheet extends StatefulWidget {
  final String? uri;
  const _DigestSheet({this.uri});
  @override
  State<_DigestSheet> createState() => _DigestSheetState();
}

class _DigestSheetState extends State<_DigestSheet> {
  String _status = 'Ищу запись звонка…', _error = '', _done = '';
  Map<String, dynamic>? _r;
  final _pick = <int>{};
  bool _saving = false;

  List<Map<String, dynamic>> get _items => [
        for (final x in (_r?['tasks'] as List? ?? [])) {'kind': 'task', ...Map<String, dynamic>.from(x as Map)},
        for (final x in (_r?['reminders'] as List? ?? [])) {'kind': 'reminder', ...Map<String, dynamic>.from(x as Map)},
      ];

  @override
  void initState() {
    super.initState();
    _go();
  }

  Future<void> _go() async {
    final r = await CallDigest.run(uri: widget.uri, progress: (s) => mounted ? setState(() => _status = s) : null);
    if (!mounted) return;
    setState(() {
      if (r['error'] != null) {
        _error = '${r['error']}';
      } else {
        _r = r;
        _pick.addAll(List.generate(_items.length, (i) => i));
      }
    });
  }

  Future<void> _save() async {
    setState(() => _saving = true);
    try {
      final chosen = [for (final i in _pick) _items[i]];
      final r = Map<String, dynamic>.from(await api.call('call_digest_apply', {
        'tasks': [for (final x in chosen) if (x['kind'] == 'task') x],
        'reminders': [for (final x in chosen) if (x['kind'] == 'reminder') x],
      }, 60));
      setState(() => _done = '${r['text'] ?? 'Добавлено'}');
    } catch (e) {
      setState(() => _done = 'Не получилось: $e');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final r = _r;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 20),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [
          const Icon(Icons.phone_in_talk_outlined, color: kAccent),
          const SizedBox(width: 10),
          Expanded(
              child: Text(r == null ? 'Разбор звонка' : 'Звонок${(r['who'] ?? '') != '' ? ' — ${r['who']}' : ''}',
                  style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w600))),
        ]),
        const SizedBox(height: 12),
        if (r == null && _error.isEmpty) ...[
          const LinearProgressIndicator(minHeight: 2),
          const SizedBox(height: 10),
          Text(_status, style: const TextStyle(color: kMuted)),
        ],
        if (_error.isNotEmpty) Text(_error, style: const TextStyle(color: kBad)),
        if (r != null)
          Flexible(
            child: ListView(shrinkWrap: true, children: [
              Text('${r['summary'] ?? ''}'),
              for (final k in ['agreements', 'numbers'])
                if ((r[k] as List? ?? []).isNotEmpty) ...[
                  const SizedBox(height: 10),
                  Text(k == 'agreements' ? 'Договорённости' : 'Цифры и даты',
                      style: const TextStyle(color: kMuted, fontSize: 12)),
                  for (final x in r[k] as List) Text('• $x'),
                ],
              if (_items.isNotEmpty) ...[
                const SizedBox(height: 12),
                const Text('Добавить в задачи и напоминания?', style: TextStyle(color: kMuted, fontSize: 12)),
                for (var i = 0; i < _items.length; i++)
                  CheckboxListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    value: _pick.contains(i),
                    onChanged: _done.isNotEmpty ? null : (v) => setState(() => v == true ? _pick.add(i) : _pick.remove(i)),
                    title: Text('${_items[i]['text']}'),
                    subtitle: _items[i]['kind'] == 'reminder'
                        ? Text('⏰ ${_items[i]['when']}', style: const TextStyle(fontSize: 12))
                        : null,
                  ),
              ],
            ]),
          ),
        const SizedBox(height: 10),
        if (_done.isNotEmpty) Text(_done, style: const TextStyle(color: kGood)),
        if (r != null && _items.isNotEmpty && _done.isEmpty)
          FilledButton.icon(
            onPressed: _saving || _pick.isEmpty ? null : _save,
            icon: const Icon(Icons.playlist_add_check),
            label: Text(_saving ? 'Добавляю…' : 'Добавить отмеченное'),
          ),
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Закрыть')),
      ]),
    );
  }
}

/// Карточка на «Сегодня»: разобрать последний звонок вручную.
class CallDigestCard extends StatelessWidget {
  const CallDigestCard({super.key});
  @override
  Widget build(BuildContext context) {
    return Card(
      child: ListTile(
        leading: const Icon(Icons.phone_in_talk_outlined, color: kAccent),
        title: const Text('Разобрать последний звонок'),
        subtitle: const Text('Итог, договорённости, сроки → в задачи', style: TextStyle(color: kMuted, fontSize: 12)),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => CallDigest.openSheet(),
      ),
    );
  }
}

/// Настройка в «Телефон»: уведомление после звонка.
class CallDigestSetting extends StatefulWidget {
  const CallDigestSetting({super.key});
  @override
  State<CallDigestSetting> createState() => _CallDigestSettingState();
}

class _CallDigestSettingState extends State<CallDigestSetting> {
  bool _on = true;

  @override
  void initState() {
    super.initState();
    CallDigest.enabled().then((v) => mounted ? setState(() => _on = v) : null);
  }

  @override
  Widget build(BuildContext context) {
    return Card(
      child: SwitchListTile(
        dense: true,
        value: _on,
        title: const Text('Предлагать разбор после звонка'),
        subtitle: const Text(
            'Нужна включённая автозапись разговоров в «Телефоне». После звонка придёт уведомление «Разобрать звонок?» — '
            'запись уйдёт на ваш компьютер только по нажатию.',
            style: TextStyle(color: kMuted, fontSize: 12)),
        onChanged: (v) async {
          setState(() => _on = v);
          await CallDigest.setEnabled(v);
        },
      ),
    );
  }
}
