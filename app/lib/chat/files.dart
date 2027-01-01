part of '../chat_screen.dart';

/// Вложения: выбор, загрузка на компьютер, «Поделиться → Джарвис».
mixin _Files on _Core {
  /// Загрузить байты на компьютер (для голосовых в Telegram) и вернуть id файла.
  @override
  Future<String> _uploadBytes(String name, Uint8List bytes) async {
    final a = Att(name, bytes, false);
    a.done = _upload(a);
    await a.done;
    if (!a.ok) throw ApiError(a.error.isEmpty ? 'не загрузилось' : a.error);
    return a.id;
  }

  /// «Поделиться → Джарвис»: файлы — во вложения, текст и ссылки — в поле ввода. Остаётся написать, что сделать.
  Future<void> _onShare() async {
    final v = native.takeShare();
    if (v == null || !mounted) return;
    var n = 0;
    for (final f in (v['files'] as List? ?? [])) {
      final m = Map<String, dynamic>.from(f as Map);
      try {
        final bytes = await File('${m['path']}').readAsBytes();
        final name = '${m['name'] ?? 'файл'}';
        final mime = '${m['mime'] ?? ''}';
        final low = name.toLowerCase();
        _addAtt(name, bytes, mime.startsWith('image/') || low.endsWith('.jpg') || low.endsWith('.jpeg') ||
            low.endsWith('.png') || low.endsWith('.webp') || low.endsWith('.heic'));
        n++;
      } catch (_) {}
    }
    final text = '${v['text'] ?? ''}'.trim();
    if (text.isNotEmpty) {
      _input.text = _input.text.trim().isEmpty ? text : '${_input.text.trim()}\n$text';
      _input.selection = TextSelection.collapsed(offset: _input.text.length);
    }
    if (!mounted) return;
    if (n > 0 || text.isNotEmpty) {
      toast(context, n > 0 ? 'Добавил ${n == 1 ? 'файл' : 'файлов: $n'} — напишите, что с ${n == 1 ? 'ним' : 'ними'} сделать' : 'Текст в поле ввода — допишите вопрос');
    } else {
      toast(context, 'Не получилось взять файл');
    }
  }

  /// Загрузить вложение на компьютер кусочками (по 4 параллельно).
  Future<void> _upload(Att a) async {
    final uid = List.generate(16, (_) => Random.secure().nextInt(16).toRadixString(16)).join();
    final total = max(1, (a.bytes.length / _chunk).ceil());
    var next = 0, sent = 0;
    Future<void> worker() async {
      while (next < total && a.id.isEmpty && a.error.isEmpty) {
        final seq = next++;
        final part = a.bytes.sublist(seq * _chunk, min(a.bytes.length, (seq + 1) * _chunk));
        Map<String, dynamic>? r;
        for (var attempt = 0; attempt < 3; attempt++) {
          try {
            r = Map<String, dynamic>.from(await api.call('upload',
                {'id': uid, 'name': a.name, 'seq': seq, 'total': total, 'data': base64Encode(part)}, 60));
            break;
          } catch (e) {
            if (attempt == 2) {
              a.error = '$e';
              return;
            }
          }
        }
        sent++;
        if (r != null && r['id'] != null) a.id = '${r['id']}';
        if (mounted) setState(() => a.progress = sent / total);
      }
    }

    await Future.wait(List.generate(min(4, total), (_) => worker()));
    if (a.id.isEmpty && a.error.isEmpty) a.error = 'файл не собрался на компьютере';
    if (mounted) setState(() {});
  }

  void _addAtt(String name, Uint8List bytes, bool image) {
    if (_atts.length >= 10) {
      toast(context, 'Не больше 10 файлов за раз');
      return;
    }
    if (bytes.length > _maxBytes) {
      toast(context, '«$name» больше 15 МБ — не отправлю');
      return;
    }
    final a = Att(name, bytes, image);
    a.done = _upload(a);
    setState(() => _atts.add(a));
  }

  Future<void> _pick() async {
    final how = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (c) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          ListTile(leading: const Icon(Icons.photo_camera), title: const Text('Сфотографировать'),
              subtitle: const Text('Документ, счёт, экран — Джарвис прочитает'), onTap: () => Navigator.pop(c, 'camera')),
          ListTile(leading: const Icon(Icons.photo_library), title: const Text('Фото из галереи'),
              onTap: () => Navigator.pop(c, 'gallery')),
          ListTile(leading: const Icon(Icons.attach_file), title: const Text('Файл'),
              subtitle: const Text('PDF, Word, Excel, текст…'), onTap: () => Navigator.pop(c, 'file')),
        ]),
      ),
    );
    if (how == null) return;
    try {
      final picker = ImagePicker();
      if (how == 'camera') {
        final x = await picker.pickImage(source: ImageSource.camera, maxWidth: 2200, maxHeight: 2200, imageQuality: 85);
        if (x != null) _addAtt('фото-${DateTime.now().toIso8601String().substring(0, 19).replaceAll(':', '-')}.jpg',
            await x.readAsBytes(), true);
      } else if (how == 'gallery') {
        for (final x in await picker.pickMultiImage(maxWidth: 2200, maxHeight: 2200, imageQuality: 85)) {
          _addAtt(x.name, await x.readAsBytes(), true);
        }
      } else {
        final r = await FilePicker.platform.pickFiles(allowMultiple: true, withData: true);
        for (final f in r?.files ?? <PlatformFile>[]) {
          if (f.bytes != null) {
            final n = f.name.toLowerCase();
            _addAtt(f.name, f.bytes!, n.endsWith('.jpg') || n.endsWith('.jpeg') || n.endsWith('.png') || n.endsWith('.webp'));
          }
        }
      }
    } catch (e) {
      if (mounted) toast(context, 'Не получилось: $e');
    }
  }
}
