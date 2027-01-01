import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import 'agent_threads.dart';
import 'api.dart';
import 'files.dart';
import 'lock.dart';
import 'native.dart';
import 'ui.dart';

class _Att {
  final String name;
  final Uint8List bytes;
  String id = ''; // номер на компьютере, когда файл уже загружен
  _Att(this.name, this.bytes);
}

/// «Новая задача»: агент получает её отдельным тредом, обычный чат не занят.
class AgentNewScreen extends StatefulWidget {
  const AgentNewScreen({super.key});
  @override
  State<AgentNewScreen> createState() => _AgentNewScreenState();
}

class _AgentNewScreenState extends State<AgentNewScreen> {
  static const _maxFiles = 10, _maxBytes = 15 * 1024 * 1024;
  final _input = TextEditingController();
  final _atts = <_Att>[];
  bool _sending = false;
  String _step = '', _error = '';
  String _rid = '', _ridKey = ''; // повтор после обрыва связи идёт с тем же номером: вторая такая же задача не начнётся

  @override
  void initState() {
    super.initState();
    _input.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    _input.dispose();
    super.dispose();
  }

  void _add(String name, Uint8List bytes) {
    if (_atts.length >= _maxFiles) return toast(context, 'Не больше $_maxFiles файлов за раз');
    if (bytes.length > _maxBytes) return toast(context, '«$name» больше 15 МБ, не отправлю');
    setState(() => _atts.add(_Att(name, bytes)));
  }

  Future<void> _pick({required bool photos}) async {
    try {
      if (photos) {
        for (final x in await ImagePicker().pickMultiImage(maxWidth: 2200, maxHeight: 2200, imageQuality: 85)) {
          final b = await x.readAsBytes();
          if (mounted) _add(x.name, b);
        }
      } else {
        final r = await FilePicker.platform.pickFiles(allowMultiple: true, withData: true);
        if (!mounted) return;
        for (final f in r?.files ?? <PlatformFile>[]) {
          if (f.bytes != null) _add(f.name, f.bytes!);
        }
      }
    } catch (e) {
      if (mounted) toast(context, 'Не получилось: $e');
    }
  }

  Future<void> _start() async {
    final text = _input.text.trim();
    if (text.isEmpty || _sending) return;
    if (!await appLock.ensure('Задача агенту') || !mounted) return;
    setState(() {
      _sending = true;
      _error = '';
    });
    try {
      for (var i = 0; i < _atts.length; i++) {
        if (_atts[i].id.isNotEmpty) continue;
        if (mounted) setState(() => _step = 'Загружаю файл ${i + 1} из ${_atts.length}');
        _atts[i].id = await native.uploadBytes(_atts[i].name, _atts[i].bytes);
      }
      if (mounted) setState(() => _step = 'Передаю агенту');
      final ids = [for (final a in _atts) a.id];
      final key = '$text|${ids.join(',')}';
      if (key != _ridKey) {
        _ridKey = key;
        _rid = api.newRid();
      }
      final r = await api.call('agent_new', {'text': text, 'files': ids}, 60, _rid);
      native.agentWatch();
      if (!mounted) return;
      final id = r is Map && r['thread'] is num ? (r['thread'] as num).toInt() : 0;
      if (id == 0) return Navigator.pop(context);
      Navigator.of(context).pushReplacement(
          MaterialPageRoute(builder: (_) => AgentThreadScreen(id: id, title: text.split('\n').first)));
    } catch (e) {
      if (mounted) setState(() => _error = agentError(e));
    } finally {
      if (mounted) {
        setState(() {
          _sending = false;
          _step = '';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Новая задача')),
        body: Narrow(
          child: Column(children: [
            Expanded(
              child: ListView(padding: const EdgeInsets.fromLTRB(16, 8, 16, 16), children: [
                TextField(
                  controller: _input,
                  autofocus: true,
                  enabled: !_sending,
                  minLines: 6,
                  maxLines: 14,
                  textCapitalization: TextCapitalization.sentences,
                  style: const TextStyle(fontSize: 16, height: 1.4),
                  decoration: const InputDecoration(
                      hintText: 'Что сделать и каким должен быть результат', hintStyle: TextStyle(color: kMuted)),
                ),
                const SizedBox(height: 10),
                Wrap(spacing: 8, runSpacing: 8, children: [
                  ActionChip(
                      avatar: const Icon(Icons.photo_library_outlined, size: 18),
                      label: const Text('Фото'),
                      onPressed: _sending ? null : () => _pick(photos: true)),
                  ActionChip(
                      avatar: const Icon(Icons.attach_file, size: 18),
                      label: const Text('Файл'),
                      onPressed: _sending ? null : () => _pick(photos: false)),
                ]),
                for (final a in _atts)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.insert_drive_file_outlined, color: kAccent),
                    title: Text(a.name, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 14)),
                    subtitle: Text(fileSize(a.bytes.length), style: const TextStyle(fontSize: 12, color: kMuted)),
                    trailing: IconButton(
                        tooltip: 'Убрать файл',
                        icon: const Icon(Icons.close, size: 20),
                        onPressed: _sending ? null : () => setState(() => _atts.remove(a))),
                  ),
                const SizedBox(height: 10),
                const Text('Агент работает на компьютере в отдельном треде. Ход работы, вопросы и файлы будут в нём.',
                    style: TextStyle(color: kMuted, fontSize: 13, height: 1.4)),
              ]),
            ),
            SafeArea(
              top: false,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  if (_error.isNotEmpty)
                    Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(_error, style: const TextStyle(color: kBad, fontSize: 13))),
                  FilledButton(
                    style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 14)),
                    onPressed: _sending || _input.text.trim().isEmpty ? null : _start,
                    child: Text(_sending ? (_step.isEmpty ? 'Отправляю' : _step) : 'Начать'),
                  ),
                ]),
              ),
            ),
          ]),
        ),
      );
}
