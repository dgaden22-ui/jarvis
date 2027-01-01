part of '../chat_screen.dart';

/// Голос: микрофон, слово «Джарвис», озвучка ответа, «перебить».
mixin _Voice on _Core {
  /// Позвали «Джарвис» (слово, плитка, виджет, кнопка помощника) — сразу слушаем команду.
  DateTime _lastWake = DateTime(2000);

  void _onWake() {
    if (!mounted) return;
    final now = DateTime.now();
    if (_liveSid != null && !_listening && now.difference(_lastWake).inSeconds >= 2) {
      _lastWake = now;                      // «Джарвис» посреди ответа — замолкаем и слушаем
      _mic();
      return;
    }
    if (_busy || _listening || now.difference(_lastWake).inSeconds < 4) return; // один вызов — одно прослушивание
    _lastWake = now;
    _mic();
  }

  /// Перебили: замолчать сейчас же; Джарвис на компьютере больше кусков не готовит.
  @override
  void _interrupt({bool hard = false}) {
    _cut = true;
    _player.stop();
    native.stopSay();
    final sid = _liveSid;
    if (sid != null) _askStop(sid, hard);
  }

  /// hard — прекратить не только говорить, но и отвечать: мозг на компьютере останавливается.
  void _askStop(String sid, bool hard) {
    if (hard) _afterSid = sid;
    api.call('ask_stop', {'sid': sid, if (hard) 'hard': true}, 15).catchError((_) => null);
  }

  // ---------------------------------------------------------------- речь: что сказано и что не дозвучало
  String _full = ''; // последний ответ вслух
  int _said = 0; // сколько слов из него прозвучало целыми фразами
  DateTime _toldAt = DateTime(2000);
  int _tellNo = 0;
  bool _telling = false; // досказывает или повторяет уже после ответа
  bool _spokenTurn = false; // вопрос был голосом: и слушаем дальше голосом
  String _question = '';

  bool get _fresh15 => _full.isNotEmpty && DateTime.now().difference(_toldAt).inMinutes < 15;
  String get _rest => restAfter(_full, _said);

  /// Новый ответ. То, что уже прозвучало, засчитано; полный текст точнее, чем сумма кусков.
  void _remember(String speech) {
    _full = plainSpeech(speech);
    if (_full.isEmpty) _said = 0;
    _toldAt = DateTime.now();
  }

  /// Озвучить голосом Джарвиса (с компьютера) и дождаться конца; нет связи — голосом телефона.
  /// Голос всегда один: голос телефона включается, только если звук с компьютера так и не начал играть.
  /// Говорит по предложениям: первое звучит сразу, следующее готовится, пока звучит это.
  @override
  Future<void> _say(String text) async {
    text = plainSpeech(text);
    final pieces = speechPieces(text);
    if (pieces.isEmpty) return;
    if (!_full.endsWith(text)) _full = text;
    _said = wordCount(_full) - wordCount(text);
    _toldAt = DateTime.now();
    final my = _tellNo; // новый вопрос или «Замолчать» меняют номер
    bool off() => _cut || !mounted || my != _tellNo;
    var next = _voiceOf(pieces.first);
    for (var i = 0; i < pieces.length; i++) {
      final audio = await next;
      if (off()) return; // пока готовился звук, Джарвиса перебили
      if (i + 1 < pieces.length) next = _voiceOf(pieces[i + 1]);
      if (_bargeOn) await native.bargeSay(pieces[i]);
      if (audio == null || !await _playBytes(audio, pieces[i], '')) {
        if (!off()) await native.say(pieces[i]);
      }
      if (off()) return;
      _said += wordCount(pieces[i]);
    }
    _toldAt = DateTime.now();
  }

  Future<Uint8List?> _voiceOf(String text) async {
    try {
      final r = await api.call('tts', {'text': text}, 60);
      final a = base64Decode('${r['audio']}');
      return a.length < 200 ? null : a;
    } catch (_) {
      return null;
    }
  }

  /// Досказать, повторить, прочитать вслух: речь вне ответа на вопрос. Её тоже можно перебить.
  Future<void> _tell(String text) async {
    _hush(resume: false);
    if (plainSpeech(text).isEmpty) return;
    final my = ++_tellNo;
    _cut = false;
    setState(() => _telling = true);
    await _bargeStart(_spokenTurn);
    await _say(text);
    if (!mounted || my != _tellNo) return;
    final cut = _cut;
    setState(() => _telling = false);
    if (_barging) return;
    await _bargeStop();
    if (!_listening) native.wakeResume();
    if (!cut && _spokenTurn) _followUp();
  }

  /// Замолчать, что бы сейчас ни звучало.
  void _hush({bool resume = true}) {
    if (_run != null) return _interrupt();
    _cut = true;
    _tellNo++;
    _player.stop();
    native.stopSay();
    if (_telling && mounted) setState(() => _telling = false);
    if (_bargeOn && !_barging) _bargeStop().then((_) => _listening || !resume ? null : native.wakeResume());
  }

  // ---------------------------------------------------------------- перебить голосом
  bool _bargeOn = false; // микрофон слушает, пока Джарвис думает и говорит
  bool _barging = false; // вы заговорили: идёт запись вашей фразы
  bool _early = false; // заговорили раньше, чем появился ответ
  String _later = ''; // ответ ещё дописывается: потом досказать остаток ('rest') или всё ('full')
  int _falseHits = 0;

  /// Ответ готовится, и ни слова из него ещё не прозвучало: сказанное сейчас дополняет сам вопрос.
  bool get _unheard => _run != null && !_answered && _full.isEmpty;

  Future<void> _bargeStart(bool spoken) async {
    if (_bargeOn || _listening || !voicePrefs.barge || !_foreground) return;
    if (!spoken && !await native.wakeEnabled()) return; // пишет руками и слух выключен — микрофон не трогаем
    final on = await native.bargeStart(await VoiceInput.loadSilence(), _falseHits >= 2);
    if (!mounted || _listening) {
      native.bargeStop();
      return;
    }
    _bargeOn = on;
  }

  Future<void> _bargeStop() async {
    if (!_bargeOn) return;
    _bargeOn = false;
    await native.bargeStop();
  }

  Future<void> _onBarge(Map<String, dynamic> e) async {
    if (!mounted || !_bargeOn) return;
    switch (e['what']) {
      case 'hit':
        _barging = true;
        _early = _unheard;
        if (_run != null) {
          _interrupt(); // замолкает; ответ на экране дописывается
        } else {
          _cut = true;
          _player.stop();
          native.stopSay();
        }
        setState(() {
          _listening = true;
          _partial = '';
        });
      case 'partial':
        if (_barging) setState(() => _partial = '${e['text'] ?? ''}');
      case 'end':
        final text = await _exact(e);
        if (!mounted || !_barging) return; // пока разбирали, нажали «Отмена»
        await _bargeStop();
        if (!mounted) return;
        setState(() {
          _barging = _listening = false;
          _partial = '';
        });
        final said = withoutName(text);
        if (text.trim().isEmpty) {
          _falseHits++;
          _goOn();
        } else if (said.isEmpty) {
          _mic(); // позвали по имени и ждут
        } else {
          _heard(said, talk: true);
        }
    }
  }

  /// Команда понятна сразу, остальное точнее разбирает компьютер; не вышло — берём то, что расслышал телефон.
  Future<String> _exact(Map<String, dynamic> e) async {
    final rough = '${e['text'] ?? ''}', path = '${e['path'] ?? ''}';
    if (path.isEmpty || e['command'] != null || (rough.isNotEmpty && withoutName(rough).isEmpty)) return rough;
    try {
      final f = File(path);
      final id = await native.uploadBytes('фраза.wav', await f.readAsBytes());
      f.delete().ignore();
      final r = await api.call('stt', {'file': id}, 60);
      final t = await native.bargeClean('${r['text'] ?? ''}'.trim());
      return t.trim().isEmpty ? rough : t;
    } catch (_) {
      return rough;
    }
  }

  /// Показалось, что вас слышно: Джарвис досказывает с той фразы, на которой замолчал.
  void _goOn() {
    if (_run != null) {
      _later = 'rest';
      return;
    }
    _rest.isEmpty ? native.wakeResume() : _tell(_rest);
  }

  /// Сказанное голосом: команда самому разговору или вопрос. [talk] — сказано поверх ответа или сразу после него.
  void _heard(String text, {bool talk = false}) {
    final cmd = voiceCmd(text);
    final writing = _run != null && !_answered, early = _early && writing;
    _early = false;
    if (cmd == VoiceCmd.hush && talk) {
      if (early) _stopAnswer();
      native.wakeResume();
      return;
    }
    if (early) return _addition(text, _question);
    if (cmd == null || cmd == VoiceCmd.hush || cmd == VoiceCmd.brief || !_fresh15 || (cmd == VoiceCmd.go && !writing && _rest.isEmpty)) {
      final ask = cmd == VoiceCmd.brief && _fresh15 ? briefAsk : text;
      writing ? _addition(ask, '') : _send(ask, spoken: true);
      return;
    }
    if (cmd == VoiceCmd.slow) voicePrefs.set(rate: voicePrefs.rate - .15);
    if (cmd == VoiceCmd.fast) voicePrefs.set(rate: voicePrefs.rate + .15);
    if (cmd == VoiceCmd.even) voicePrefs.set(rate: 1);
    _spokenTurn = true;
    if (_run != null) {
      _later = cmd == VoiceCmd.again ? 'full' : 'rest';
    } else {
      _tell(cmd == VoiceCmd.again || _rest.isEmpty ? _full : _rest);
    }
  }

  /// После ответа ещё несколько секунд слушаем следующий вопрос, без слова «Джарвис».
  Future<void> _followUp() async {
    bool free() =>
        mounted && _foreground && _speak && !_busy && !_listening && !_telling && _waitlist.isEmpty && _input.text.isEmpty &&
        mainTab.value == 0 && ModalRoute.of(context)?.isCurrent != false;
    if (!voicePrefs.follow || voicePrefs.followSec == 0 || !free()) return;
    if (await native.musicActive() || !free()) return; // в микрофон попала бы песня или фильм
    await _mic(follow: true);
  }

  /// Сыграть звук с компьютера и дождаться конца. false — так и не заиграл (тогда скажем голосом телефона).
  @override
  Future<bool> _playBytes(Uint8List audio, String text, String mime) async {
    var started = false;
    final end = Completer<void>();
    void finish() {
      if (!end.isCompleted) end.complete();
    }

    // ошибки плеера приходят в эти потоки — они не должны запускать второй голос
    final subState = _player.onPlayerStateChanged.listen((s) {
      if (s == PlayerState.playing) started = true;
      if (started && (s == PlayerState.completed || s == PlayerState.stopped)) finish();
    }, onError: (_) {});
    final subDone = _player.onPlayerComplete.listen((_) => finish(), onError: (_) {});
    try {
      await native.stopSay();
      await _player.stop();
      // через файл — так же, как играет шар поверх экрана; куски живого ответа — в разные файлы
      final ext = mime.contains('wav') ? 'wav' : 'audio';
      final f = File('${(await getTemporaryDirectory()).path}/jarvis-say-${_partNo++ % 4}.$ext');
      await f.writeAsBytes(audio, flush: true);
      await _player.setVolume(voicePrefs.loud());
      await _player.play(DeviceFileSource(f.path));
      started = true;
      await _player.setPlaybackRate(voicePrefs.rate);
    } catch (_) {
      if (!started && _player.state != PlayerState.playing) {
        await subState.cancel();
        await subDone.cancel();
        return false;
      }
    }
    // примерная длина речи: не ждём дольше, даже если плеер не сообщил об окончании
    final limit = Duration(seconds: (text.length / 8 / voicePrefs.rate + 8).clamp(8, 180).toInt());
    await end.future.timeout(limit, onTimeout: () {});
    await subState.cancel();
    await subDone.cancel();
    return true;
  }

  bool _following = false; // слушаем после ответа, сами

  Future<void> _mic({bool follow = false}) async {
    if (_listening) {
      if (!_barging) await _voice.done(); // повторное нажатие = «Готово»
      return;
    }
    final over = _run != null || _telling; // Джарвис говорит — замолкает, слушаем вас
    _early = _unheard;
    if (over) _hush(resume: false);
    await _bargeStop();
    await _player.stop();
    await native.wakePause(200); // микрофон нужен распознаванию команды
    final ok = await _voice.start(
      waitSec: follow ? voicePrefs.followSec : VoiceInput.waitSpeechSec,
      quick: (t) => voiceCmd(t) != null,
      onText: (t) {
        if (mounted) setState(() => _partial = t);
      },
      onFinish: (t) {
        if (!mounted) return;
        setState(() {
          _listening = false;
          _partial = '';
        });
        if (t.trim().isNotEmpty) {
          _heard(t, talk: follow || over);
        } else {
          native.wakeResume();
        }
      },
    );
    if (!ok) {
      if (mounted) toast(context, 'Распознавание речи недоступно — нужен Google или разрешение на микрофон');
      native.wakeResume();
      return;
    }
    if (mounted) {
      setState(() {
        _listening = true;
        _following = follow;
        _partial = '';
      });
    }
  }

  Future<void> _cancelMic() async {
    if (_barging) {
      _barging = false;
      await _bargeStop();
    } else {
      await _voice.cancel();
    }
    if (mounted) {
      setState(() {
        _listening = false;
        _partial = '';
      });
    }
    native.wakeResume();
  }

  /// Долгое нажатие на микрофон: перебивание, вопросы подряд и сколько ждать тишины до конца фразы.
  Future<void> _pickSilence() async {
    var cur = await VoiceInput.loadSilence();
    if (!mounted) return;
    String sec(double s) => '${s.toString().replaceAll('.0', '').replaceAll('.', ',')} с';
    await showModalBottomSheet<void>(
      context: context,
      backgroundColor: kPanel,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, paint) => SafeArea(
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              SwitchListTile(
                title: const Text('Перебивать голосом'),
                subtitle: const Text('Заговорили, и Джарвис замолчал. Нужен слух «Джарвис»: он скачивается при первом включении',
                    style: TextStyle(color: kMuted, fontSize: 13)),
                value: voicePrefs.barge,
                onChanged: (v) async {
                  await voicePrefs.set(barge: v);
                  paint(() {});
                },
              ),
              SwitchListTile(
                title: const Text('Вопросы подряд'),
                subtitle: const Text('После ответа вслух ещё несколько секунд слушает без слова «Джарвис»',
                    style: TextStyle(color: kMuted, fontSize: 13)),
                value: voicePrefs.follow,
                onChanged: (v) async {
                  await voicePrefs.set(follow: v);
                  paint(() {});
                },
              ),
              const Padding(
                padding: EdgeInsets.fromLTRB(16, 12, 16, 0),
                child: Text('Сколько тишины считать концом фразы', style: TextStyle(fontSize: 16)),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 10, 16, 20),
                child: Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final s in const [3.0, 3.5, 4.0, 5.0, 6.0])
                    ChoiceChip(
                      label: Text(sec(s)),
                      selected: s == cur,
                      onSelected: (_) async {
                        await VoiceInput.saveSilence(s);
                        paint(() => cur = s);
                      },
                    ),
                ]),
              ),
            ]),
          ),
        ),
      ),
    );
  }
}
