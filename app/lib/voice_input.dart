import 'dart:async';

import 'package:shared_preferences/shared_preferences.dart';
import 'package:speech_to_text/speech_to_text.dart';

/// Голосовой ввод, который не обрывается на короткой паузе.
///
/// Движок Android заканчивает распознавание сам через ~1 с тишины и часто не слушается pauseFor. Поэтому:
/// • текст копится по кусочкам, а после каждого «обрыва» движка слушание тут же перезапускается;
/// • конец записи решаем сами: тишина дольше [silenceSec] после того, как речь уже была (по умолчанию 3,5 с, не меньше 3 с,
///   настраивается долгим нажатием на микрофон), или кнопка «Готово»;
/// • пока речи не было — ждём до 9 с, потолок записи — 3 минуты.
class VoiceInput {
  static const waitSpeechSec = 9;
  static const maxSec = 180;
  static const minSilenceSec = 3.0; // меньше 3 с не бывает, даже если в настройках осталось старое 1,5–2 с
  static const prefKey = 'voice_silence_sec';

  final _stt = SpeechToText();
  bool _ready = false;
  bool active = false;
  bool _seg = false; // идёт кусочек распознавания
  bool _manual = false; // нажали «Готово»
  bool _cancelled = false;
  bool _heard = false;
  String _acc = '';
  String _partial = '';
  DateTime _start = DateTime(2000);
  DateTime _last = DateTime(2000);
  double silenceSec = 3.5;
  int _wait = waitSpeechSec;
  bool Function(String)? _quick;
  Timer? _tick;
  void Function(String)? _onText;
  void Function(String)? _onFinish;

  String get text => _join(_acc, _partial);

  static String _join(String a, String b) => [a.trim(), b.trim()].where((s) => s.isNotEmpty).join(' ');

  static Future<double> loadSilence() async {
    try {
      return (await SharedPreferences.getInstance()).getDouble(prefKey) ?? 3.5;
    } catch (_) {
      return 3.5;
    }
  }

  static Future<void> saveSilence(double v) async {
    try {
      await (await SharedPreferences.getInstance()).setDouble(prefKey, v);
    } catch (_) {}
  }

  /// Начать запись. onText — текст по ходу, onFinish — итог (пустая строка, если ничего не сказали).
  /// waitSec — сколько ждать начала речи; quick — фраза и так закончена («стоп», «короче»), долгая пауза не нужна.
  /// minSilence — для длинной диктовки (карта приёма) пауза не короче этого.
  Future<bool> start({
    required void Function(String) onText,
    required void Function(String) onFinish,
    double minSilence = 0,
    int waitSec = waitSpeechSec,
    bool Function(String)? quick,
  }) async {
    if (active) return true;
    final s = await loadSilence();
    final floor = minSilence > minSilenceSec ? minSilence : minSilenceSec;
    silenceSec = s < floor ? floor : s;
    if (!_ready) {
      _ready = await _stt.initialize(onStatus: _status, onError: (_) => _ended());
      if (!_ready) return false;
    }
    _onText = onText;
    _wait = waitSec;
    _quick = quick;
    _onFinish = onFinish;
    _acc = '';
    _partial = '';
    _manual = false;
    _cancelled = false;
    _heard = false;
    _start = DateTime.now();
    _last = _start;
    active = true;
    _tick?.cancel();
    _tick = Timer.periodic(const Duration(milliseconds: 250), (_) => _check());
    await _listen();
    return true;
  }

  Future<void> _listen() async {
    _seg = true;
    try {
      await _stt.listen(
        localeId: 'ru_RU',
        listenFor: const Duration(seconds: maxSec),
        pauseFor: Duration(milliseconds: (silenceSec * 1000).round()),
        listenOptions: SpeechListenOptions(
          partialResults: true,
          cancelOnError: false,
          listenMode: ListenMode.dictation,
        ),
        onResult: (r) {
          final w = r.recognizedWords;
          if (w.trim().isNotEmpty) {
            _heard = true;
            _last = DateTime.now();
          }
          if (r.finalResult) {
            _acc = _join(_acc, w);
            _partial = '';
          } else {
            _partial = w;
          }
          _onText?.call(text);
        },
      );
    } catch (_) {
      _seg = false;
      _finish();
    }
  }

  /// Своя «тишина»: речь была, а потом молчим дольше silenceSec — запись окончена.
  void _check() {
    if (!active || _manual || _cancelled) return;
    final now = DateTime.now();
    final total = now.difference(_start).inSeconds;
    final quiet = now.difference(_last).inMilliseconds / 1000.0;
    final enough = quiet >= 1.2 && _quick?.call(text) == true ? 1.2 : silenceSec;
    if (total >= maxSec || (_heard && quiet >= enough) || (!_heard && total >= _wait)) {
      done();
    }
  }

  void _status(String s) {
    if (s == 'done' || s == 'notListening') _ended();
  }

  /// Движок закончил кусочек. Если запись ещё не окончена — сразу слушаем дальше.
  void _ended() {
    if (!_seg) return;
    _seg = false;
    if (!active) return;
    if (_cancelled) {
      active = false;
      _tick?.cancel();
      return;
    }
    if (_manual) {
      _finish();
      return;
    }
    if (_partial.trim().isNotEmpty) {
      _acc = _join(_acc, _partial);
      _partial = '';
    }
    Future.delayed(const Duration(milliseconds: 120), () {
      if (active && !_manual && !_cancelled && !_seg) _listen();
    });
  }

  void _finish() {
    if (!active) return;
    active = false;
    _tick?.cancel();
    final t = text;
    _onFinish?.call(t);
  }

  /// «Готово»: закончить и отдать накопленный текст.
  Future<void> done() async {
    if (!active || _manual) return;
    _manual = true;
    if (_seg) {
      try {
        await _stt.stop();
      } catch (_) {}
      // последний кусочек придёт в onResult; если движок промолчит — заканчиваем сами
      Future.delayed(const Duration(milliseconds: 900), () {
        if (active) {
          _seg = false;
          _finish();
        }
      });
    } else {
      _finish();
    }
  }

  /// «Отмена»: ничего не отправлять.
  Future<void> cancel() async {
    _cancelled = true;
    active = false;
    _tick?.cancel();
    try {
      await _stt.cancel();
    } catch (_) {}
  }
}
