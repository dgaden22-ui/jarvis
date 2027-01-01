import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';

/// Слова самого разговора: «короче», «продолжай», «стоп», поправки на ходу. Тот же список для шара поверх
/// экрана лежит в android_src/…/Talk.kt, а для окна на компьютере в static/index.html.
enum VoiceCmd { hush, go, again, slow, fast, even, brief }

const briefAsk = 'Скажи свой последний ответ ещё короче, одной фразой';

final _word = RegExp(r'[a-zа-яё0-9]+', caseSensitive: false);
final _name = RegExp(r'^(?:д?ж[аеи]р?в[иы]с.*|джарвиз|джарви|чарвис|джарис|жарвес)$');
final _cmds = <VoiceCmd, RegExp>{
  VoiceCmd.hush: RegExp(
      r'^(?:(?:стоп|стой|хватит|отмена|отмени|не надо|замолчи|помолчи|забудь|тихо|достаточно|все|ясно|понятно|понял|ладно|спасибо)(?: |$))+$'),
  VoiceCmd.go: RegExp(r'^(?:продолжай|продолжи|договори|дальше|давай дальше|говори дальше|на чем (?:ты )?остановился)$'),
  VoiceCmd.again: RegExp(r'^(?:повтори|повтори еще раз|еще раз|скажи еще раз|что ты сказал|что ты говоришь|не расслышал|не понял повтори)$'),
  VoiceCmd.slow: RegExp(r'^(?:говори |давай |чуть |немного )*(?:помедленнее|медленнее|не так быстро)$'),
  VoiceCmd.fast: RegExp(r'^(?:говори |давай |чуть |немного )*(?:побыстрее|быстрее)$'),
  VoiceCmd.even: RegExp(r'^(?:говори )?(?:с обычной скоростью|обычная скорость|нормальная скорость)$'),
  VoiceCmd.brief: RegExp(r'^(?:говори |давай |скажи |а )*(?:короче|покороче|кратко|в двух словах)$'),
};

String _low(RegExpMatch m) => m[0]!.toLowerCase().replaceAll('ё', 'е');

/// Команда разговору или null, если это обычная фраза.
VoiceCmd? voiceCmd(String text) {
  final t = [for (final m in _word.allMatches(text)) _low(m)].where((w) => w != 'пожалуйста' && !_name.hasMatch(w)).join(' ');
  if (t.isEmpty) return null;
  for (final e in _cmds.entries) {
    if (e.value.hasMatch(t)) return e.key;
  }
  return null;
}

/// Текст после имени в начале фразы («Джарвис, а завтра?» → «а завтра?»). Имени нет — фраза целиком.
String withoutName(String text) {
  for (final m in _word.allMatches(text).take(2)) {
    if (_name.hasMatch(_low(m))) return text.substring(m.end).replaceFirst(RegExp(r'^[\s,.!?:;—-]+'), '');
  }
  return text;
}

int wordCount(String text) => _word.allMatches(text).length;

/// Что не дозвучало: [said] слов уже прозвучало целиком, фразу, на которой перебили, говорим с начала.
String restAfter(String full, int said) {
  final w = _word.allMatches(full).toList();
  return said < w.length ? full.substring(w[said].start).trim() : '';
}

final _marks = RegExp(r'\{\s*(?:пауза|медленно|быстро|тихо|громко|/)\s*\}');

/// Текст ответа без пометок для голоса.
String plainSpeech(String t) => t.replaceAll(_marks, ' ').replaceAll(RegExp(' {2,}'), ' ').trim();

/// Для речи: по предложениям, короткие склеены. Первый кусок звучит сразу, пока готовится следующий.
List<String> speechPieces(String text) {
  final out = <String>[];
  for (final m in RegExp(r'[^.!?…\n]+[.!?…]*\s*').allMatches(text)) {
    final s = m[0]!.trim();
    if (s.isEmpty) continue;
    if (out.isNotEmpty && out.last.length + s.length < 140) {
      out.last = '${out.last} $s';
    } else {
      out.add(s);
    }
  }
  return out;
}

/// Настройки голоса: свои (перебивание, вопросы подряд, скорость) и с компьютера (вечерняя громкость).
class VoicePrefs {
  bool barge = true; // перебивать голосом
  bool follow = true; // после ответа слушать следующий вопрос
  double rate = 1;
  List<int> evening = [22, 7];
  double eveningVolume = .6;
  int followSec = 8;
  bool _synced = false;

  Future<void> load() async {
    final p = await SharedPreferences.getInstance();
    barge = p.getBool('voice_barge') ?? true;
    follow = p.getBool('voice_follow') ?? true;
    rate = double.tryParse(p.getString('voice_rate') ?? '') ?? 1;
    try {
      _apply(jsonDecode(p.getString('voice_cfg') ?? '{}') as Map);
    } catch (_) {}
    if (_synced || !api.paired) return;
    try {
      final r = await api.call('voice_prefs', {}, 15);
      if (r is! Map || r['evening'] == null) return;
      _synced = true;
      _apply(r);
      await p.setString('voice_cfg', jsonEncode(r)); // отсюда же берёт шар поверх экрана
    } catch (_) {} // нет связи или старый Джарвис — остаются прежние
  }

  void _apply(Map r) {
    final e = r['evening'];
    if (e is List) evening = [for (final x in e) if (x is num) x.toInt()];
    eveningVolume = (r['evening_volume'] as num?)?.toDouble() ?? eveningVolume;
    followSec = ((r['follow_up_sec'] as num?)?.round() ?? followSec).clamp(0, 30).toInt();
  }

  Future<void> set({bool? barge, bool? follow, double? rate}) async {
    final p = await SharedPreferences.getInstance();
    if (barge != null) await p.setBool('voice_barge', this.barge = barge);
    if (follow != null) await p.setBool('voice_follow', this.follow = follow);
    if (rate != null) {
      this.rate = (rate.clamp(.7, 1.4) * 100).round() / 100;
      await p.setString('voice_rate', '${this.rate}'); // строкой: так её прочитает и Kotlin
    }
  }

  /// Поздно вечером и ночью Джарвис говорит тише.
  double loud([DateTime? now]) {
    if (evening.length != 2) return 1;
    final h = (now ?? DateTime.now()).hour, a = evening[0], b = evening[1];
    final night = a > b ? h >= a || h < b : h >= a && h < b;
    return night ? eveningVolume.clamp(.2, 1).toDouble() : 1;
  }
}

final voicePrefs = VoicePrefs();
