import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Сообщение, которое не ушло из-за связи и ждёт её возвращения.
class Pending {
  final String rid; // номер запроса: по нему компьютер не выполнит вопрос дважды
  final String text;
  final String? chat;
  final bool spoken;
  final DateTime at;
  Pending(this.rid, this.text, this.chat, this.spoken, this.at);

  /// Сколько сообщение ждёт связи. Дольше — не отправляем сами: команда могла устареть.
  static const life = Duration(minutes: 15);
  bool fresh(DateTime now) => now.difference(at) < life;

  Map<String, dynamic> toJson() =>
      {'rid': rid, 'text': text, 'chat': chat, 'spoken': spoken, 'at': at.millisecondsSinceEpoch};

  static Pending? fromJson(dynamic j) {
    if (j is! Map || j['rid'] is! String || j['text'] is! String) return null;
    return Pending(j['rid'] as String, j['text'] as String, j['chat'] is String ? j['chat'] as String : null,
        j['spoken'] == true, DateTime.fromMillisecondsSinceEpoch((j['at'] as num?)?.toInt() ?? 0));
  }
}

/// Очередь неотправленных сообщений (хранится в настройках телефона и переживает перезапуск приложения).
class Outbox {
  final items = <Pending>[];

  static List<Pending> decode(String? raw) {
    if (raw == null || raw.isEmpty) return [];
    try {
      return [for (final x in jsonDecode(raw) as List) Pending.fromJson(x)].whereType<Pending>().toList();
    } catch (_) {
      return [];
    }
  }

  static String encode(List<Pending> items) => jsonEncode([for (final p in items) p.toJson()]);

  Future<void> load() async {
    items
      ..clear()
      ..addAll(decode((await SharedPreferences.getInstance()).getString('outbox')));
  }

  Future<void> _save() async => (await SharedPreferences.getInstance()).setString('outbox', encode(items));

  Future<void> add(Pending p) async {
    if (items.any((x) => x.rid == p.rid)) return;
    items.add(p);
    await _save();
  }

  Future<void> remove(String rid) async {
    items.removeWhere((x) => x.rid == rid);
    await _save();
  }
}

/// Последние сообщения нескольких чатов на телефоне: чат открывается сразу и виден без связи.
class ChatCache {
  static const maxChats = 8;
  static const maxMsgs = 80;
  Map<String, dynamic> _chats = {};
  bool _loaded = false;
  Timer? _timer;

  /// Что кладём в память о чате: последние [maxMsgs] сообщений и номер последнего сообщения на компьютере.
  /// [files] — фото и файлы сообщений, по одному списку на сообщение.
  static Map<String, dynamic> pack(String title, String? project, int lastIdx, List<(bool, String)> msgs, DateTime now,
      {List<List<Map<String, dynamic>>>? files}) {
    final from = msgs.length > maxMsgs ? msgs.length - maxMsgs : 0;
    return {
      'title': title,
      'project': project,
      'lastIdx': lastIdx,
      'at': now.millisecondsSinceEpoch,
      'msgs': [
        for (final (i, m) in msgs.indexed.skip(from))
          {
            'me': m.$1,
            'text': m.$2.length > 6000 ? m.$2.substring(0, 6000) : m.$2,
            if (files != null && files[i].isNotEmpty) 'files': files[i],
          }
      ],
    };
  }

  /// Оставить только [maxChats] чатов, которые открывали последними.
  static Map<String, dynamic> trim(Map<String, dynamic> chats) {
    if (chats.length <= maxChats) return chats;
    int at(dynamic v) => v is Map && v['at'] is num ? (v['at'] as num).toInt() : 0;
    final keys = chats.keys.toList()..sort((a, b) => at(chats[b]).compareTo(at(chats[a])));
    return {for (final k in keys.take(maxChats)) k: chats[k]};
  }

  Future<File> _file() async => File('${(await getApplicationSupportDirectory()).path}/chat_cache.json');

  Future<void> load() async {
    if (_loaded) return;
    _loaded = true;
    try {
      final j = jsonDecode(await (await _file()).readAsString());
      if (j is Map) _chats = Map<String, dynamic>.from(j);
    } catch (_) {}
  }

  Map<String, dynamic>? get(String id) {
    final c = _chats[id];
    return c is Map ? Map<String, dynamic>.from(c) : null;
  }

  void put(String id, Map<String, dynamic> packed) {
    _chats[id] = packed;
    _chats = trim(_chats);
    _timer?.cancel();
    _timer = Timer(const Duration(seconds: 2), _save); // не писать файл на каждое сообщение
  }

  void drop(String id) {
    if (_chats.remove(id) != null) put0();
  }

  void put0() {
    _timer?.cancel();
    _timer = Timer(const Duration(seconds: 2), _save);
  }

  Future<void> _save() async {
    try {
      final f = await _file();
      final tmp = File('${f.path}.tmp');
      await tmp.writeAsString(jsonEncode(_chats), flush: true);
      await tmp.rename(f.path);
    } catch (_) {}
  }
}

final outbox = Outbox();
final chatCache = ChatCache();
