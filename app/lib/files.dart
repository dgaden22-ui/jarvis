import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';

import 'api.dart';
import 'native.dart';
import 'ui.dart';

/// Файл в чате: лежит на компьютере, номер [id] отдаёт его через file_get.
class ChatFile {
  final String id;
  final String name;
  final int size;
  final Uint8List? bytes; // только что отправленное фото: качать его обратно незачем
  const ChatFile(this.id, this.name, this.size, [this.bytes]);

  bool get image => RegExp(r'\.(jpe?g|png|webp|gif)$', caseSensitive: false).hasMatch(name);

  Map<String, dynamic> toJson() => {'id': id, 'name': name, 'size': size};

  static List<ChatFile> list(dynamic v) => [
        for (final x in (v is List ? v : const []))
          if (x is Map && x['id'] is String && x['id'] != '')
            ChatFile(x['id'] as String, '${x['name'] ?? 'файл'}', x['size'] is num ? (x['size'] as num).toInt() : 0)
      ];

  /// Действия [[phone: download]] из ответа: [номер, имя, размер].
  static ChatFile? ofAction(Map a) {
    final args = [for (final x in (a['args'] as List? ?? [])) '$x'];
    if (a['action'] != 'download' || args.isEmpty) return null;
    return ChatFile(args[0], args.length > 1 ? args[1] : 'файл', args.length > 2 ? int.tryParse(args[2]) ?? 0 : 0);
  }
}

String fileSize(dynamic v) {
  final b = v is num ? v : 0;
  return b >= 1048576 ? '${(b / 1048576).toStringAsFixed(1)} МБ' : '${(b / 1024).ceil()} КБ';
}

typedef FilePart = Future<Map<String, dynamic>> Function(int offset);

/// Скачать файл с компьютера кусками. Недокачанный файл не остаётся: он появляется под своим именем только целиком.
Future<File> fetchFile(String name, FilePart part, {void Function(double)? onProgress, bool Function()? stop}) async {
  final dir = Directory('${(await getApplicationDocumentsDirectory()).path}/С компьютера');
  await dir.create(recursive: true);
  final clean = name.split(RegExp(r'[\\/]')).last;
  final tmp = File('${dir.path}/.${DateTime.now().microsecondsSinceEpoch}.part');
  final sink = tmp.openWrite();
  try {
    var off = 0;
    while (true) {
      final r = await part(off);
      final data = base64Decode('${r['data']}');
      sink.add(data);
      off += data.length;
      final total = r['size'] is num ? r['size'] as num : 0;
      if (total > 0) onProgress?.call(off / total);
      if (r['eof'] == true || data.isEmpty) break;
      if (stop?.call() == true) throw ApiError('скачивание прервано');
    }
    await sink.close();
    return await tmp.rename('${dir.path}/$clean');
  } catch (_) {
    try {
      await sink.close();
    } catch (_) {}
    if (tmp.existsSync()) tmp.deleteSync();
    rethrow;
  }
}

Future<File> fetchChatFile(ChatFile f, {void Function(double)? onProgress, bool Function()? stop}) => fetchFile(
    f.name,
    (off) async =>
        Map<String, dynamic>.from(await api.call('file_get', {'id': f.id, 'offset': off, 'size': 400000}, 60) as Map),
    onProgress: onProgress,
    stop: stop);

/// Уменьшенные картинки: в памяти и на телефоне, чтобы лента не качала их при каждом открытии.
class Thumbs {
  static const _keep = 60;
  final _mem = <String, Uint8List>{};
  final _busy = <String, Future<Uint8List>>{};

  Future<File> _file(String id) async {
    final dir = Directory('${(await getTemporaryDirectory()).path}/thumbs');
    await dir.create(recursive: true);
    var name = base64Url.encode(utf8.encode(id));
    if (name.length > 180) name = name.substring(name.length - 180);
    return File('${dir.path}/$name');
  }

  Uint8List? ready(String id) => _mem[id];

  Future<Uint8List> get(String id) => _busy[id] ??= _load(id).whenComplete(() => _busy.remove(id));

  Future<Uint8List> _load(String id) async {
    final f = await _file(id);
    Uint8List b;
    if (f.existsSync()) {
      b = f.readAsBytesSync();
    } else {
      final r = await api.call('file_thumb', {'id': id, 'w': 900}, 40);
      b = base64Decode('${r['data']}');
      f.writeAsBytesSync(b);
    }
    if (_mem.length >= _keep) _mem.remove(_mem.keys.first);
    return _mem[id] = b;
  }
}

final thumbs = Thumbs();

/// Фотография в ленте; нажатие открывает её целиком.
class ChatPhoto extends StatefulWidget {
  final ChatFile file;
  const ChatPhoto(this.file, {super.key});
  @override
  State<ChatPhoto> createState() => _ChatPhotoState();
}

class _ChatPhotoState extends State<ChatPhoto> {
  late Uint8List? _b = widget.file.bytes ?? thumbs.ready(widget.file.id);
  String _error = '';

  @override
  void initState() {
    super.initState();
    if (_b == null) _load();
  }

  Future<void> _load() async {
    if (_error.isNotEmpty) setState(() => _error = '');
    try {
      final b = await thumbs.get(widget.file.id);
      if (mounted) setState(() => _b = b);
    } catch (e) {
      if (mounted) setState(() => _error = '$e'.contains('неизвестная команда') ? 'Обновите Джарвиса на компьютере' : '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final b = _b;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Semantics(
        button: true,
        label: 'Фото ${widget.file.name}',
        child: Material(
          color: kPanel,
          borderRadius: BorderRadius.circular(16),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: b == null
                ? (_error.isEmpty ? null : _load)
                : () => Navigator.of(context)
                    .push(MaterialPageRoute(builder: (_) => PhotoScreen(widget.file, preview: b))),
            child: b == null
                ? SizedBox(
                    width: 240,
                    height: 150,
                    child: Center(
                      child: _error.isEmpty
                          ? const SizedBox.square(dimension: 22, child: CircularProgressIndicator(strokeWidth: 2))
                          : Padding(
                              padding: const EdgeInsets.all(12),
                              child: Text('Фото не загрузилось. Нажмите, чтобы повторить.\n$_error',
                                  maxLines: 5,
                                  overflow: TextOverflow.ellipsis,
                                  textAlign: TextAlign.center,
                                  style: const TextStyle(color: kMuted, fontSize: 13)),
                            ),
                    ),
                  )
                : ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 280, maxHeight: 320),
                    child: Image.memory(b,
                        fit: BoxFit.cover,
                        gaplessPlayback: true,
                        cacheWidth: 900,
                        errorBuilder: (_, __, ___) => const Padding(
                            padding: EdgeInsets.all(16), child: Text('Картинка не открылась', style: TextStyle(color: kMuted)))),
                  ),
          ),
        ),
      ),
    );
  }
}

/// Фото на весь экран: сначала уменьшенное, потом настоящее; можно увеличить, сохранить, отправить.
class PhotoScreen extends StatefulWidget {
  final ChatFile file;
  final Uint8List preview;
  const PhotoScreen(this.file, {super.key, required this.preview});
  @override
  State<PhotoScreen> createState() => _PhotoScreenState();
}

class _PhotoScreenState extends State<PhotoScreen> {
  File? _full;
  double _p = 0;
  String _error = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final f = await fetchChatFile(widget.file,
          onProgress: (p) => mounted ? setState(() => _p = p) : null, stop: () => !mounted);
      if (mounted) setState(() => _full = f);
    } catch (e) {
      if (mounted) setState(() => _error = 'Полный размер не загрузился: $e');
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        backgroundColor: Colors.black,
        appBar: AppBar(
          backgroundColor: Colors.black,
          title: Text(widget.file.name, style: const TextStyle(fontSize: 16), overflow: TextOverflow.ellipsis),
          actions: [
            IconButton(
                tooltip: 'Поделиться',
                icon: const Icon(Icons.share_outlined),
                onPressed: _full == null ? null : () => shareFile(context, _full!)),
          ],
          bottom: _full == null && _error.isEmpty
              ? PreferredSize(
                  preferredSize: const Size.fromHeight(2), child: LinearProgressIndicator(minHeight: 2, value: _p == 0 ? null : _p))
              : null,
        ),
        body: Column(children: [
          Expanded(
            child: InteractiveViewer(
              maxScale: 6,
              child: Center(
                child: _full == null
                    ? Image.memory(widget.preview, fit: BoxFit.contain)
                    : Image.file(_full!, fit: BoxFit.contain, gaplessPlayback: true,
                        errorBuilder: (_, __, ___) => Image.memory(widget.preview, fit: BoxFit.contain)),
              ),
            ),
          ),
          if (_error.isNotEmpty)
            SafeArea(
                child: Padding(padding: const EdgeInsets.all(12), child: Text(_error, style: const TextStyle(color: kWarn)))),
        ]),
      );
}

Future<void> shareFile(BuildContext context, File f) async {
  if (!await native.shareFile(f.path) && context.mounted) toast(context, 'Не получилось открыть «Поделиться»');
}

/// Файл строкой: нажатие скачивает и открывает, кнопка справа отправляет в другое приложение (Телеграм, почта).
class FileTile extends StatefulWidget {
  final String name;
  final dynamic size;
  final FilePart part;
  final String Function(Object e)? explain;
  const FileTile({super.key, required this.name, required this.size, required this.part, this.explain});

  FileTile.chat(ChatFile f, {super.key})
      : name = f.name,
        size = f.size,
        explain = null,
        part = ((off) async => Map<String, dynamic>.from(
            await api.call('file_get', {'id': f.id, 'offset': off, 'size': 400000}, 60) as Map));

  @override
  State<FileTile> createState() => _FileTileState();
}

class _FileTileState extends State<FileTile> {
  double? _p;

  Future<void> _get({required bool share}) async {
    if (_p != null) return;
    setState(() => _p = 0);
    try {
      final f = await fetchFile(widget.name, widget.part,
          onProgress: (p) => mounted ? setState(() => _p = p) : null, stop: () => !mounted);
      if (!mounted) return;
      if (share) {
        await shareFile(context, f);
      } else {
        final res = await OpenFilex.open(f.path);
        if (res.type != ResultType.done && mounted) toast(context, 'На телефоне нет приложения для этого файла');
      }
    } catch (e) {
      if (mounted) toast(context, 'Файл не скачался: ${widget.explain?.call(e) ?? e}');
    } finally {
      if (mounted) setState(() => _p = null);
    }
  }

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(top: 8),
        child: Material(
          color: kPanel,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: const BorderSide(color: kLine)),
          clipBehavior: Clip.antiAlias,
          child: ListTile(
            dense: true,
            contentPadding: const EdgeInsets.only(left: 16, right: 4),
            leading: _p == null
                ? const Icon(Icons.insert_drive_file_outlined, color: kAccent)
                : SizedBox.square(
                    dimension: 22, child: CircularProgressIndicator(strokeWidth: 2.5, value: _p == 0 ? null : _p)),
            title: Text(widget.name, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 14)),
            subtitle: Text(fileSize(widget.size), style: const TextStyle(fontSize: 12, color: kMuted)),
            trailing: IconButton(
                tooltip: 'Поделиться файлом',
                icon: const Icon(Icons.share_outlined, color: kMuted, size: 20),
                onPressed: () => _get(share: true)),
            onTap: () => _get(share: false),
          ),
        ),
      );
}
