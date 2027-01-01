import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'call_digest.dart';
import 'route_screen.dart';
import 'api.dart';
import 'voice_talk.dart';

/// Мост к нативной части: слово «Джарвис», действия на телефоне, запись голосовых.
class Native {
  static const _ch = MethodChannel('jarvis/native');

  /// Увеличивается каждый раз, когда Джарвиса позвали (слово, плитка, виджет, кнопка помощника).
  final wake = ValueNotifier<int>(0);

  /// «Поделиться → Джарвис» из другого приложения: {'files': [{path, name, mime}], 'text': '…'}.
  /// Чат забирает и обнуляет (takeShare).
  final share = ValueNotifier<Map<String, dynamic>?>(null);

  /// Нажали уведомление о работе агента: номер треда (0 — просто открыть «Задачи агента»).
  final thread = ValueNotifier<int?>(null);

  /// Нажали уведомление «Разобрать звонок?» — uri записи.
  final callDigest = ValueNotifier<String?>(null);

  /// Перебили голосом: {what: hit | partial | end, text, path, command}. Слушает чат.
  void Function(Map<String, dynamic>)? onBarge;

  Map<String, dynamic>? takeShare() {
    final v = share.value;
    share.value = null;
    return v;
  }
  final _tts = FlutterTts();
  bool _ttsReady = false;

  Native() {
    _ch.setMethodCallHandler((call) async {
      if (call.method == 'wake') wake.value++;
      if (call.method == 'barge' && call.arguments is Map) onBarge?.call(Map<String, dynamic>.from(call.arguments as Map));
      if (call.method == 'callDigest' && call.arguments is String) callDigest.value = call.arguments as String;
      if (call.method == 'thread' && call.arguments is int) thread.value = call.arguments as int;
      if (call.method == 'share' && call.arguments is Map) share.value = Map<String, dynamic>.from(call.arguments as Map);
      return null;
    });
  }

  Future<void> init() async {
    await _safe('creds', {'base': api.base, 'token': api.token}); // для шара поверх экрана
    try {
      if (await _ch.invokeMethod<bool>('consumeWake') == true) wake.value++;
    } catch (_) {}
    try {
      final s = await _ch.invokeMethod<Map>('consumeShare');
      if (s != null) share.value = Map<String, dynamic>.from(s);
    } catch (_) {}
    try {
      final c = await _ch.invokeMethod<String>('consumeCall');
      if (c != null) callDigest.value = c;
    } catch (_) {}
    try {
      final t = await _ch.invokeMethod<int>('consumeThread');
      if (t != null) thread.value = t;
    } catch (_) {}
    if (await wakeEnabled()) await wakeStart();
    syncContacts();
    bankFlush();
  }

  /// Системное «Поделиться»: файл с телефона или текст.
  Future<bool> shareFile(String path) => _bool('share.file', {'path': path});
  Future<bool> shareText(String text) => _bool('share.text', {'text': text});

  /// Уведомление с этапами агента: пока он работает, следить за ним и из фона.
  Future<void> agentWatch() => _safe('agent.watch');
  Future<bool> agentNotice() async => (await SharedPreferences.getInstance()).getBool('agent_notice') ?? true;
  Future<void> setAgentNotice(bool v) async {
    (await SharedPreferences.getInstance()).setBool('agent_notice', v);
    await _safe('agent.watch');
  }

  Future<bool> _bool(String m, Map<String, dynamic> a) async {
    try {
      return await _ch.invokeMethod<bool>(m, a) ?? false;
    } catch (_) {
      return false;
    }
  }

  /// Отвечать шаром поверх экрана (не открывая приложение).
  Future<bool> orbOverlay() async => (await SharedPreferences.getInstance()).getBool('orb_overlay') ?? true;
  Future<void> setOrbOverlay(bool v) async => (await SharedPreferences.getInstance()).setBool('orb_overlay', v);

  /// Кнопка помощника (долгое нажатие питания): 'circle' — «Обвести», 'voice' — голос.
  Future<String> assistMode() async => (await SharedPreferences.getInstance()).getString('assist_mode') ?? 'circle';
  Future<void> setAssistMode(String v) async => (await SharedPreferences.getInstance()).setString('assist_mode', v);

  /// Проверка владельца отпечатком или кодом телефона. 'ok' — подтверждено, 'none' — на телефоне нет
  /// блокировки экрана (проверять нечем), 'cancel' / 'error' — не подтверждено.
  Future<String> unlock(String title) async {
    try {
      return await _ch.invokeMethod<String>('unlock', {'title': title}) ?? 'error';
    } on MissingPluginException {
      return 'none';
    } catch (_) {
      return 'error';
    }
  }

  /// Открыть «Обвести» (приложение уйдёт в фон, чтобы обвести то, что под ним).
  Future<bool> circle() async {
    try {
      return await _ch.invokeMethod<bool>('circle') ?? false;
    } catch (_) {
      return false;
    }
  }

  /// Диагностика магнитолы машины: что доступно приложению.
  Future<String> carProbe() async {
    try {
      return await _ch.invokeMethod<String>('carProbe') ?? '';
    } catch (e) {
      return 'Ошибка: $e';
    }
  }

  /// Отправить файл на компьютер (кусочками через посредника). Возвращает id файла.
  Future<String> uploadBytes(String name, Uint8List bytes) async {
    const chunk = 45000;
    final uid = DateTime.now().microsecondsSinceEpoch.toRadixString(16).padLeft(12, '0');
    final total = (bytes.length / chunk).ceil().clamp(1, 2000);
    var id = '';
    for (var seq = 0; seq < total; seq++) {
      final end = (seq + 1) * chunk > bytes.length ? bytes.length : (seq + 1) * chunk;
      final r = await api.call('upload',
          {'id': uid, 'name': name, 'seq': seq, 'total': total, 'data': base64Encode(bytes.sublist(seq * chunk, end))}, 60);
      if (r is Map && r['id'] != null) id = '${r['id']}';
    }
    if (id.isEmpty) throw ApiError('файл не собрался на компьютере');
    return id;
  }

  /// Когда слушать «Джарвис»: screen — при включённом экране (экономно), charging, car, always.
  Future<String> wakeMode() async => (await SharedPreferences.getInstance()).getString('wake_mode') ?? 'screen';

  Future<void> setWakeMode(String m) async {
    (await SharedPreferences.getInstance()).setString('wake_mode', m);
    await _safe('wake.reconsider');
  }

  /// Контакты → на компьютер (раз в 12 часов), чтобы «позвони…» работало и с ПК.
  Future<void> syncContacts({bool force = false}) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final last = prefs.getInt('contacts_sync') ?? 0;
      final now = DateTime.now().millisecondsSinceEpoch;
      if (!force && now - last < 12 * 3600 * 1000) return;
      final list = [for (final x in (await _ch.invokeMethod<List>('contacts') ?? [])) Map<String, dynamic>.from(x as Map)];
      if (list.isEmpty) return;
      for (var i = 0; i < list.length; i += 300) {
        await api.call('contacts_sync',
            {'items': list.sublist(i, i + 300 > list.length ? list.length : i + 300), 'first': i == 0, 'last': i + 300 >= list.length}, 60);
      }
      await prefs.setInt('contacts_sync', now);
    } catch (_) {}
  }

  // ---------------------------------------------------------------- слово «Джарвис»
  Future<bool> wakeEnabled() async => (await SharedPreferences.getInstance()).getBool('wake_on') ?? false;

  Future<void> setWake(bool on) async {
    (await SharedPreferences.getInstance()).setBool('wake_on', on);
    on ? await wakeStart() : await _safe('wake.stop');
  }

  Future<void> wakeStart() => _safe('wake.start');
  Future<void> wakePause([int seconds = 90]) => _safe('wake.pause', {'seconds': seconds});
  Future<void> wakeResume() => _safe('wake.resume');

  /// Слушать, пока Джарвис думает и говорит. false — слух ещё не скачан или микрофон недоступен.
  Future<bool> bargeStart(double silenceSec, bool strict) =>
      _bool('barge.start', {'silence': (silenceSec * 1000).round(), 'strict': strict});
  Future<void> bargeSay(String text) => _safe('barge.say', {'text': text});
  Future<void> bargeStop() => _safe('barge.stop');
  Future<String> bargeClean(String text) async {
    try {
      return await _ch.invokeMethod<String>('barge.clean', {'text': text}) ?? text;
    } catch (_) {
      return text;
    }
  }

  /// Играет ли сейчас музыка или видео в другом приложении.
  Future<bool> musicActive() => _bool('music', const {});

  Future<Map<String, dynamic>> wakeStatus() async {
    try {
      return Map<String, dynamic>.from(await _ch.invokeMethod('wake.status') ?? {});
    } catch (_) {
      return {};
    }
  }

  Future<Map<String, bool>> special() async {
    try {
      return Map<String, bool>.from(await _ch.invokeMethod('special') ?? {});
    } catch (_) {
      return {};
    }
  }

  Future<void> openSettings(String what) => _safe('open', {'what': what});

  /// Досылает на ПК уведомления банков, накопленные, пока ПК был недоступен (траты по категориям).
  Future<void> bankFlush() => _safe('bankFlush');

  Future<void> _safe(String m, [Map<String, dynamic>? a]) async {
    try {
      await _ch.invokeMethod(m, a);
    } catch (_) {}
  }

  // ---------------------------------------------------------------- действия
  Future<PhoneRes> phone(String action, List<String> args) async {
    try {
      final r = Map<String, dynamic>.from(await _ch.invokeMethod('phone', {'action': action, 'args': args}));
      return PhoneRes(r['ok'] == true, '${r['text'] ?? ''}', r['result'] as String?);
    } catch (e) {
      return PhoneRes(false, 'Телефон не смог: $e', null);
    }
  }

  /// Идёт запись голосового для Телеграма — окно показывает кнопку «Готово».
  final recording = ValueNotifier<bool>(false);
  Future<void> recordStop() => _safe('record.stop');

  Future<String?> record([int maxSec = 180]) async {
    try {
      return await _ch.invokeMethod<String>('record', {'max': maxSec});
    } catch (_) {
      return null;
    }
  }

  /// Сказать голосом телефона (без компьютера) — для мгновенных команд.
  Future<void> say(String text) async {
    try {
      if (!_ttsReady) {
        await _tts.setLanguage('ru-RU');
        await _tts.awaitSpeakCompletion(true);
        _ttsReady = true;
      }
      await _tts.setVolume(voicePrefs.loud());
      await _tts.setSpeechRate(voicePrefs.rate * .5); // 0,5 у плагина — обычная скорость
      await _tts.speak(text);
    } catch (_) {}
  }

  /// Замолчать (голос телефона) — перед тем как заговорит голос с компьютера.
  Future<void> stopSay() async {
    try {
      if (_ttsReady) await _tts.stop();
    } catch (_) {}
  }

  /// Выполнить команды [[phone: …]] из ответа Джарвиса. Возвращает (что показать, данные для Джарвиса).
  Future<(List<String>, List<String>)> runAll(List actions, {Future<String> Function(String name, Uint8List bytes)? upload}) async {
    final shown = <String>[], results = <String>[];
    for (final raw in actions) {
      final a = Map<String, dynamic>.from(raw as Map);
      final action = '${a['action']}';
      final args = [for (final x in (a['args'] as List? ?? [])) '$x'];
      switch (action) {
        case 'clip_to_pc':
          final d = await Clipboard.getData('text/plain');
          if ((d?.text ?? '').isEmpty) {
            shown.add('В буфере телефона пусто');
          } else {
            await api.call('clip_set', {'text': d!.text}, 30);
            shown.add('Буфер телефона — на компьютере');
          }
        case 'clip_from_pc':
          final r = await api.call('clip_get', {}, 30);
          await Clipboard.setData(ClipboardData(text: '${r['text'] ?? ''}'));
          shown.add('Буфер компьютера скопирован на телефон');
        case 'download':
          shown.add(await _download(args));
        case 'call_digest':
          final t = await CallDigest.asText();
          shown.add(t);
          results.add(t);
        case 'tg_voice':
          shown.add(await _tgVoice(args.isNotEmpty ? args[0] : '', upload));
        case 'route':
          final (show, res) = await RouteView.open(args.isNotEmpty ? args[0] : '');
          shown.add(show);
          results.add(res);
        default:
          final r = await phone(action, args);
          if (r.text.isNotEmpty) shown.add(r.ok ? r.text : '⚠️ ${r.text}');
          if (r.result != null && r.result!.isNotEmpty) results.add(r.result!);
          if (!r.ok && r.result == null) results.add('Не получилось ($action): ${r.text}');
      }
    }
    return (shown, results);
  }

  Future<String> _download(List<String> a) async {
    if (a.isEmpty) return '⚠️ Нечего скачивать';
    final id = a[0], name = a.length > 1 ? a[1] : 'файл';
    try {
      final dir = Directory('${(await getApplicationDocumentsDirectory()).path}/С компьютера');
      await dir.create(recursive: true);
      final f = File('${dir.path}/$name');
      final sink = f.openWrite();
      var off = 0;
      while (true) {
        final r = Map<String, dynamic>.from(await api.call('file_get', {'id': id, 'offset': off, 'size': 400000}, 60));
        final data = base64Decode('${r['data']}');
        sink.add(data);
        off += data.length;
        if (r['eof'] == true || data.isEmpty) break;
      }
      await sink.close();
      await OpenFilex.open(f.path);
      return 'Файл «$name» на телефоне';
    } catch (e) {
      return '⚠️ Файл не скачался: $e';
    }
  }

  Future<String> _tgVoice(String who, Future<String> Function(String, Uint8List)? upload) async {
    if (who.isEmpty || upload == null) return '⚠️ Не понял, кому голосовое';
    await wakePause(240);
    await say('Говорите');
    recording.value = true;
    final path = await record(180).whenComplete(() => recording.value = false);
    wakeResume();
    if (path == null) return '⚠️ Не услышал сообщение — голосовое не отправлено';
    try {
      final f = File(path);
      final id = await upload('голосовое.ogg', await f.readAsBytes());
      final r = await api.call('tg_voice', {'to': who, 'file': id}, 120);
      await f.delete();
      return '${r['text'] ?? 'Голосовое отправлено'}';
    } catch (e) {
      return '⚠️ Голосовое не отправилось: $e';
    }
  }
}

class PhoneRes {
  final bool ok;
  final String text;
  final String? result;
  PhoneRes(this.ok, this.text, this.result);
}

final native = Native();
