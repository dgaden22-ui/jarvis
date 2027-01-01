part of '../chat_screen.dart';

/// Отправка вопроса и получение ответа (обычного и «живого»), слежение за агентом.
mixin _Send on _Core, _Voice {
  static final _agentCmd = RegExp(r'^\s*(?:джарвис[\s,]+)?агент(?:[\s,:]|$)');
  bool _gating = false;
  bool _flushing = false;

  /// Параметры вопроса: телефон называет свой чат, поэтому на компьютере остаётся открыт свой.
  Map<String, dynamic> _askParams(String text, List<String> files, [String addTo = '']) => {
        'text': text,
        'phone': true,
        if ((_chatId ?? '').isNotEmpty) 'chat': _chatId,
        if (files.isNotEmpty) 'files': files,
        if (addTo.isNotEmpty) 'add_to': addTo,
      };

  /// Завести на компьютере чат для телефона (чат, открытый на компьютере, не меняется).
  Future<void> _createChat(String text) async {
    try {
      final n = await api.call('chat_new', {'project': _project ?? '', 'keep': true}, 30);
      _chatId = '${n['id'] ?? ''}';
    } catch (e) {
      if (Api.offline(e)) rethrow; // нет связи — вопрос подождёт в очереди
    } // старый Джарвис на компьютере — пишем в его текущий чат
    if (_title.isEmpty && mounted) setState(() => _title = text.length > 40 ? '${text.substring(0, 40)}…' : text);
  }

  /// [queued] — сообщение из очереди неотправленных: пузырь уже на экране, номер запроса прежний.
  /// [wait] — написано, пока Джарвис отвечал на прошлое: пузырь и вложения уже есть.
  @override
  Future<void> _send(String text, {bool spoken = false, Pending? queued, Waiting? wait, _Redo? redo, Msg? question}) async {
    text = text.trim();
    final again = queued != null || wait != null || redo != null;
    if (text.isEmpty && redo == null && (again ? (wait?.atts ?? const []) : _atts).isEmpty) return;
    if (_busy && again) return;
    if (_telling) _hush(resume: false); // новый вопрос: прежний ответ больше не досказываем
    _tellNo++;
    _cut = false;
    if (!again) {
      // тот же вопрос дважды за 5 секунд — это эхо распознавания, а не новая просьба
      if (_atts.isEmpty && text == _lastSent && DateTime.now().difference(_lastSentAt).inSeconds < 5) return;
      // задача агенту управляет компьютером — только после отпечатка
      if (_agentCmd.hasMatch(text.toLowerCase()) && !appLock.open) {
        if (_gating) return;
        _gating = true;
        final ok = await appLock.ensure('Задача агенту');
        _gating = false;
        if (!mounted) return;
        if (!ok) {
          toast(context, 'Задача агенту не отправлена: не подтверждено отпечатком');
          return;
        }
      }
      _lastSent = text;
      _lastSentAt = DateTime.now();
      _input.clear();
      HapticFeedback.lightImpact();
      if (_busy || _waitlist.isNotEmpty) {
        _enqueue(text, spoken);
        return;
      }
    }
    final atts = wait?.atts ?? (again ? <Att>[] : List<Att>.from(_atts));
    var rid = queued?.rid ?? api.newRid();
    final mine = question ?? wait?.msg ?? (queued == null ? null : _queuedMsgs[rid]) ?? _bubble(text, atts);
    final run = _Run();
    setState(() {
      if (!again) _atts.clear();
      if (redo != null) _msgs.removeWhere(redo.old.contains);
      mine.waiting = false;
      if (!_msgs.contains(mine)) _add(mine);
      _busy = true;
      _run = run;
      _answered = false;
      _sendNo++;
    });
    _lateFor = _latePart = null; // прошлый остановленный ответ больше не ждём
    if (queued == null) _toBottom();
    Msg? replied, liveMsg;
    var halted = false, asked = false, follow = false;
    _spokenTurn = spoken;
    _question = text;
    _later = '';
    var started = false; // компьютер уже принял вопрос — откладывать и слать заново нельзя
    try {
      if (atts.isEmpty && queued == null && redo == null) {
        final loc = await tryLocal(text);          // будильник, звонок, фонарик… — сразу на телефоне
        if (loc != null) {
          _note(loc.text);
          if (_speak) await native.say(loc.text);
          native.wakeResume();
          return;
        }
      }
      await run.or(Future.wait(atts.map((a) => a.done)));
      final bad = atts.where((a) => !a.ok).toList();
      if (bad.isNotEmpty) {
        if (mounted) toast(context, 'Не загрузилось: ${bad.map((a) => '${a.name} (${a.error})').join('; ')}');
      }
      final files = [for (final a in atts) if (a.ok) a.id];
      for (final a in atts) {
        if (a.ok) mine.files.add(ChatFile(a.id, a.name, a.bytes.length, a.image ? a.bytes : null));
      }
      if (text.isEmpty && files.isEmpty && redo == null) throw ApiError('файлы не загрузились');
      if (_fresh) {
        final last = _resumeId;
        if (last != null && last.isNotEmpty) {
          // продолжаем последний чат: вопрос уйдёт в него, а на компьютере останется открыт свой чат
          _chatId = last;
          _resumeId = null;
          if (mounted && _title.isEmpty) setState(() => _title = _resumeTitle);
        } else {
          await _createChat(text);
        }
        _fresh = false;
        _rememberChat();
      }
      asked = true;
      if (_speak) await _bargeStart(spoken);
      Map r = const {};
      var voiced = false;
      for (var attempt = 0;; attempt++) {
        try {
          try {
            final lr = await run.or(
                _askLive(run, text, files, spoken, (m) => liveMsg = m, rid, () => started = true, redo, wait?.addTo ?? ''));
            r = lr.$1;
            voiced = lr.$2;
          } on _NoLive {
            r = await run.or<dynamic>(api.call('ask', _askParams(text, files, wait?.addTo ?? ''), 240, rid));
          }
          break;
        } on ApiError catch (e) {
          // чат удалили на компьютере — заводим новый и спрашиваем ещё раз (с новым номером запроса)
          if (attempt > 0 || redo != null || !e.message.contains('чат не найден')) rethrow;
          _chatId = null;
          started = false;
          rid = api.newRid();
          await _createChat(text);
          _rememberChat();
        }
      }
      started = true;
      if (mine.queued || queued != null) {
        _queuedMsgs.remove(queued?.rid ?? rid);
        if (queued != null) await outbox.remove(queued.rid);
        if (mounted) setState(() => mine.queued = false);
      }
      final reply = '${r['reply'] ?? ''}'.trim();
      final Msg answer;
      if (liveMsg != null) {
        final a = liveMsg!;
        setState(() => a.text = reply.isEmpty ? a.text : reply);
        answer = a;
      } else {
        answer = Msg(false, reply.isEmpty ? '…' : reply, at: DateTime.now());
        setState(() => _add(answer));
      }
      replied = answer;
      setState(() => _answered = true);
      if (_waitlist.isNotEmpty) _interrupt(); // уже ждёт следующий вопрос — вслух не договариваем
      _toReply(answer); // длинный ответ — с начала, читать сверху вниз
      final speech = '${r['speech'] ?? ''}'.trim();
      answer.acts = r['acts'] == true;
      if (_speak && speech.isNotEmpty) _remember(speech);
      // присланные файлы видны в ответе; картинку показываем сразу здесь, а не открываем в другом приложении
      final acts = <Map>[];
      for (final a in (r['phone'] as List? ?? [])) {
        final f = a is Map ? ChatFile.ofAction(a) : null;
        if (f != null) answer.files.add(f);
        if (a is Map && f?.image != true) acts.add(a);
      }
      if (answer.files.isNotEmpty) setState(() {});
      final agentId = '${r['agent'] ?? ''}';
      if (agentId.isNotEmpty) _followAgent(agentId);
      if (acts.isEmpty) {
        if (_speak && speech.isNotEmpty && !voiced && !_cut) await _say(speech);
        follow = spoken && speech.isNotEmpty && !_cut;
      } else {
        // сначала договорим (чтобы запись голосового не поймала голос Джарвиса), потом — действия на телефоне
        if (_speak && speech.isNotEmpty && !voiced && !_cut) await _say(speech);
        if (!_barging) await _bargeStop(); // микрофон может понадобиться самому действию
        final (shown, results) = await native.runAll(acts, upload: _uploadBytes);
        for (final x in shown) {
          _note(x);
        }
        if (results.isNotEmpty) {
          final r2 = await api.call('ask', _askParams('[Результат с телефона]\n${results.join('\n')}', const []), 240);
          final reply2 = '${r2['reply'] ?? ''}'.trim();
          if (reply2.isNotEmpty) _note(reply2);
          final speech2 = '${r2['speech'] ?? ''}'.trim();
          if (_speak && speech2.isNotEmpty && !_cut) await _say(speech2);
          final more = (r2['phone'] as List? ?? []);
          if (more.isNotEmpty) {
            final (shown2, _) = await native.runAll(more, upload: _uploadBytes);
            for (final x in shown2) {
              _note(x);
            }
          }
        } else {
          final bad = shown.where((x) => x.startsWith('⚠️')).toList();
          if (_speak && bad.isNotEmpty) await native.say(bad.first.substring(2).trim());
        }
      }
    } on _Halted {
      halted = true;
      if (mine.queued || queued != null) {
        _queuedMsgs.remove(queued?.rid ?? rid);
        mine.queued = false;
        if (queued != null) await outbox.remove(queued.rid);
      }
      if (asked) _lateFor = mine;
      _latePart = liveMsg;
    } catch (e) {
      replied = null;
      final p = queued ?? Pending(rid, text, _chatId, spoken, DateTime.now());
      if (!started && atts.isEmpty && Api.offline(e) && p.fresh(DateTime.now())) {
        // вопрос не дошёл из-за связи: оставляем его на экране и отправим сами, когда связь вернётся
        await outbox.add(p);
        _queuedMsgs[p.rid] = mine;
        if (mounted) setState(() => mine.queued = true);
      } else if (mounted) {
        if (queued != null) {
          _queuedMsgs.remove(queued.rid);
          await outbox.remove(queued.rid);
          mine.queued = false;
        }
        setState(() {
          if (redo != null) {
            if (liveMsg != null) _msgs.remove(liveMsg);
            mine.text = redo.was;
            final at = _msgs.indexOf(mine); // не вышло: прежний ответ возвращается на место
            _msgs.insertAll(at < 0 ? _msgs.length : at + 1, redo.old);
          }
          _add(Msg(false, '$e', error: true, retry: atts.isEmpty && redo == null ? text : ''));
        });
      }
    } finally {
      _liveSid = null;
      _cut = false;
      if (!_barging) await _bargeStop();
      if (!_listening) native.wakeResume(); // пока идёт запись, микрофон занят ею
      if (mounted) {
        setState(() {
          _busy = false;
          _run = null;
          _answered = false;
        });
      }
      // ответ уже показан с начала — не дёргать экран в конец (раньше после озвучки прыгало вниз)
      final shown = _msgs.where((m) => !m.waiting);
      if (!halted && (replied == null || !identical(shown.isEmpty ? null : shown.last, replied))) _toBottom();
      if (outbox.items.isNotEmpty) Future.delayed(const Duration(seconds: 2), _flushOutbox);
      // свой вопрос и ответ уже на экране — только сдвинуть номер, чтобы не задвоить. Следующий вопрос уходит
      // после этого: иначе его собственная запись в чате пришла бы как новая.
      if (!halted) await _sync(own: true).timeout(const Duration(seconds: 4), onTimeout: () => false);
      _drain();
      final later = _later;
      _later = '';
      if (later.isNotEmpty && !_busy && !_barging && !_listening) {
        _tell(later == 'full' || _rest.isEmpty ? _full : _rest); // просили досказать, пока ответ ещё дописывался
      } else if (follow) {
        _followUp();
      }
    }
  }

  Msg _bubble(String text, List<Att> atts, {bool waiting = false}) =>
      Msg(true, text, waiting: waiting, at: DateTime.now())..sending = atts;

  /// Джарвис занят прошлым вопросом: сообщение сразу появляется в чате и уйдёт следом.
  void _enqueue(String text, bool spoken) {
    final atts = List<Att>.from(_atts);
    final m = _bubble(text, atts, waiting: true);
    setState(() {
      _atts.clear();
      _msgs.add(m);
      _waitlist.add(Waiting(text, spoken, atts, m));
    });
    _toBottom();
    if (_answered) _interrupt(); // ответ уже на экране, Джарвис только договаривает — не ждём
  }

  /// Поправка на ходу: «нет, на среду», «и ещё курс». Прежний ответ не нужен, Джарвис отвечает сразу на всё.
  /// [to] — к какому вопросу поправка; пусто — это новый вопрос, просто прежний ответ дослушивать не стали.
  @override
  void _addition(String text, String to) {
    final m = _bubble(text, const [], waiting: true);
    setState(() {
      _msgs.add(m);
      _waitlist.insert(0, Waiting(text, true, const [], m, addTo: to));
    });
    _toBottom();
    _run == null ? _drain() : _stopAnswer();
  }

  /// Передумали: убрать ожидающее сообщение; [edit] — вернуть текст и вложения в поле ввода.
  void _unwait(Msg m, {bool edit = false}) {
    final i = _waitlist.indexWhere((w) => identical(w.msg, m));
    if (i < 0) return;
    final w = _waitlist.removeAt(i);
    setState(() {
      _msgs.remove(m);
      if (edit) {
        _atts.addAll(w.atts);
        _input.text = [w.text, _input.text].where((x) => x.trim().isNotEmpty).join('\n');
        _input.selection = TextSelection.collapsed(offset: _input.text.length);
      }
    });
    if (_lastSent == w.text) _lastSent = ''; // тот же текст можно отправить сразу снова
  }

  /// Отправить следующее из написанного, пока Джарвис отвечал.
  @override
  void _drain() {
    if (!mounted || _busy || _waitlist.isEmpty) return;
    final w = _waitlist.removeAt(0);
    // вопрос встаёт в конец разговора, остальные ожидающие — после него
    setState(() {
      _msgs.remove(w.msg);
      w.msg.waiting = false;
      _add(w.msg);
    });
    unawaited(_send(w.text, spoken: w.spoken, wait: w));
  }

  /// «Учесть сейчас»: прервать текущий ответ и сразу отправить это сообщение; оба вопроса и начало ответа
  /// остаются в чате, поэтому Джарвис отвечает с учётом всего.
  void _sendNow(Msg m) {
    final i = _waitlist.indexWhere((w) => identical(w.msg, m));
    if (i < 0) return;
    setState(() => _waitlist.insert(0, _waitlist.removeAt(i)));
    if (_run == null) {
      _drain();
    } else {
      _stopAnswer();
    }
  }

  /// Задать последний вопрос заново. Прежний ответ на компьютере не удаляется, а откладывается.
  /// [edited] — вопрос с правкой: он заменяет прежний и здесь, и на компьютере.
  Future<void> _again({String pref = '', String edited = ''}) async {
    if (_busy) return;
    final q = _msgs.lastIndexWhere((m) => m.me && !m.waiting && !m.queued);
    if (q < 0 || (_chatId ?? '').isEmpty) return;
    final old = [for (final m in _msgs.skip(q + 1)) if (!m.waiting && !m.queued) m];
    if (old.any((m) => m.acts)) {
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Ответить заново?'),
          content: const Text('Отвечая, Джарвис что-то сделал. Если спросить заново, он может сделать это ещё раз.'),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Нет')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Заново')),
          ],
        ),
      );
      if (ok != true || !mounted || _busy) return;
    }
    final was = _msgs[q].text;
    if (edited.isNotEmpty) setState(() => _msgs[q].text = edited);
    await _send(_msgs[q].text, redo: _Redo(pref, old, was: was), question: _msgs[q]);
  }

  /// Кнопка «Стоп»: прекратить ответ и на компьютере. То, что он успел написать, остаётся в чате.
  @override
  void _stopAnswer() {
    final run = _run;
    if (run == null) return _hush();
    HapticFeedback.mediumImpact();
    _interrupt(hard: !_answered);
    if (!_answered) run.halt();
  }

  /// После запуска приложения: что осталось в очереди. Устаревшее убираем, свежее уйдёт при первой связи.
  void _restoreOutbox() {
    if (mounted && outbox.items.isNotEmpty) _flushOutbox();
  }

  /// Отправить то, что ждало связи. Зовётся раз в 10 с и при возврате в приложение.
  Future<void> _flushOutbox() async {
    if (_flushing || _busy || !_foreground || outbox.items.isEmpty || !mounted) return;
    _flushing = true;
    try {
      final now = DateTime.now();
      for (final p in List<Pending>.from(outbox.items)) {
        if (p.fresh(now)) continue;
        // ждало дольше 15 минут: само не отправляем — команда могла устареть
        await outbox.remove(p.rid);
        final m = _queuedMsgs.remove(p.rid);
        if (!mounted) return;
        setState(() {
          m?.queued = false;
          if (m != null && _msgs.contains(m)) {
            _msgs.insert(_msgs.indexOf(m) + 1,
                Msg(false, 'Не отправлено: связи не было больше 15 минут. Если вопрос ещё нужен, отправьте его снова.', error: true));
          }
        });
        if (m == null) toast(context, 'Сообщение не отправлено: долго не было связи');
      }
      if (outbox.items.isEmpty || _busy || !await api.reachable() || !mounted || _busy) return;
      final p = outbox.items.first;
      final bubble = _queuedMsgs[p.rid];
      if (bubble != null && _msgs.contains(bubble)) {
        unawaited(_send(p.text, spoken: p.spoken, queued: p)); // ответ появится в чате как обычно
        return;
      }
      // чат с этим сообщением сейчас не на экране — отправляем тихо, ответ будет ждать в том чате
      try {
        var chat = p.chat ?? '';
        if (chat.isEmpty) {
          final n = await api.call('chat_new', {'project': '', 'keep': true}, 30);
          chat = '${n['id'] ?? ''}';
        }
        await api.call('ask', {'text': p.text, 'phone': true, if (chat.isNotEmpty) 'chat': chat}, 240, p.rid);
        await outbox.remove(p.rid);
        _queuedMsgs.remove(p.rid);
        if (mounted) toast(context, 'Отложенное сообщение отправлено — ответ в его чате');
      } catch (e) {
        if (!Api.offline(e)) {
          await outbox.remove(p.rid);
          _queuedMsgs.remove(p.rid);
        }
      }
    } finally {
      _flushing = false;
    }
  }

  /// Ответ по мере написания: ask_live начинает его на компьютере, ask_parts отдаёт готовое. С озвучкой
  /// приходят предложения со звуком, без неё — только текст. Возвращает (итог как у ask, прозвучало ли что-то).
  Future<(Map, bool)> _askLive(_Run run, String text, List<String> files, bool spoken, void Function(Msg) onMsg, String rid,
      void Function() onStarted, _Redo? redo, String addTo) async {
    final sid = 'p${DateTime.now().millisecondsSinceEpoch}';
    final voice = _speak, after = _afterSid;
    _afterSid = null;
    try {
      await api.call(redo == null ? 'ask_live' : 'ask_redo', {
        ..._askParams(redo == null ? text : redo.was, files, addTo),
        if (redo != null && redo.was != text) 'new_text': text,
        'spoken': spoken,
        'sid': sid,
        'voice': voice,
        if (after != null) 'after_sid': after,
        if (redo != null && redo.pref.isNotEmpty) 'pref': redo.pref,
      }, 40, rid);
    } on ApiError catch (e) {
      final old = e.message.contains('неизвестная команда') || e.message.contains('обновите');
      if (old && redo != null) throw ApiError('Джарвис на компьютере ещё не обновился. Перезапустите его на вкладке «Ещё».');
      if (old) throw _NoLive();
      rethrow;
    }
    if (run.halted) {
      _afterSid = sid;
      api.call('ask_stop', {'sid': sid, 'hard': true}, 15).catchError((_) => null);
      throw _Halted();
    }
    onStarted();
    _liveSid = sid;
    final queue = <Map>[];
    var fetching = true;
    Map? result;
    Object? err;
    Msg? msg;
    Completer<void>? wake;
    void nudge() {
      final w = wake;
      wake = null;
      if (w != null && !w.isCompleted) w.complete();
    }

    void show(String t) {
      if (t.isEmpty || !mounted || msg?.text == t) return;
      if (msg == null) {
        msg = Msg(false, t, at: DateTime.now());
        onMsg(msg!);
        setState(() => _add(msg!));
        _toReply(msg!);
        return;
      }
      final follow = _atBottom();
      setState(() => msg!.text = t);
      if (follow) _follow(msg!);
    }

    final fetcher = () async {
      var next = 0, fails = 0;
      while (mounted && !run.halted) {
        try {
          final p = Map<String, dynamic>.from(
              await api.call('ask_parts', {'sid': sid, 'after': next, 'wait': 10}, 50) as Map);
          if (run.halted) break;
          fails = 0;
          final whole = '${p['text'] ?? ''}'.trim(); // новый Джарвис отдаёт весь написанный текст
          for (final x in (p['parts'] as List? ?? [])) {
            final part = Map<String, dynamic>.from(x as Map);
            if (voice) queue.add(part);
            final t = '${part['text'] ?? ''}'.trim();
            if (whole.isEmpty && t.isNotEmpty) show(msg == null ? t : '${msg!.text} $t');
          }
          show(whole);
          next = (p['next'] as num?)?.toInt() ?? next;
          if (p['done'] == true) {
            result = p['result'] is Map ? Map<String, dynamic>.from(p['result'] as Map) : <String, dynamic>{};
            if (msg != null && mounted) {
              setState(() => _answered = true); // весь ответ уже на экране, осталось договорить
              if (_waitlist.isNotEmpty) _interrupt();
            }
            break;
          }
        } catch (e) {
          // связь мигнула: ответ пишется на компьютере, ждём его до двух минут; ошибку самой команды не ждём
          final link = Api.offline(e) || (e is ApiError && const {0, 502, 504}.contains(e.status));
          if (!link || ++fails >= 8) {
            err = e;
            break;
          }
          await Future.delayed(Duration(seconds: fails < 4 ? 1 : 5));
        }
        nudge();
      }
      fetching = false;
      nudge();
    }();

    var voiced = false;
    if (voice) _remember('');
    while (voice && mounted && !_cut && !run.halted) {
      if (queue.isEmpty) {
        if (!fetching) break;
        final w = wake = Completer<void>();
        await w.future.timeout(const Duration(seconds: 1), onTimeout: () {});
        continue;
      }
      final part = queue.removeAt(0);
      if (!voiced) {
        voiced = true;
        if (!_bargeOn) native.wakeResume(); // пока Джарвис говорит, «Джарвис» вас слышит — можно перебить
      }
      final t = plainSpeech('${part['text'] ?? ''}');
      _full = '$_full $t'.trim();
      if (_bargeOn) await native.bargeSay(t);
      final b64 = '${part['audio'] ?? ''}';
      final audio = b64.isEmpty ? null : base64Decode(b64);
      if (audio != null && audio.length > 200) {
        final ok = await _playBytes(audio, t, '${part['mime'] ?? ''}');
        if (!ok && !_cut && t.isNotEmpty) await native.say(t);
      } else if (t.isNotEmpty) {
        await native.say(t);
      }
      if (!_cut) _said += wordCount(t);
    }
    if (run.halted) throw _Halted();
    if (_cut) voiced = true;           // перебили — недосказанное не повторяем
    await fetcher;
    final res = result;
    if (res == null) throw err ?? ApiError('нет ответа от Джарвиса');
    if (res['error'] != null && res['reply'] == null) throw ApiError('${res['error']}');
    return (res, voiced);
  }

  /// Агент работает в фоне: показываем ход работы и итог.
  Future<void> _followAgent(String id) async {
    final m = Msg(false, 'Агент начинает…', working: true, at: DateTime.now());
    setState(() => _add(m));
    _toBottom();
    agentLive.poll(); // полоска с этапами над чатом появляется сразу
    var fails = 0;
    while (mounted) {
      await Future.delayed(const Duration(seconds: 3));
      try {
        final s = await api.call('agent_status', {'id': id}, 30);
        fails = 0;
        if (s['status'] != 'running') {
          setState(() {
            m.text = '${s['result'] ?? 'Готово.'}';
            m.working = false;
          });
          _toReply(m);
          final firstLine = '${s['result'] ?? ''}'.split('\n').first;
          if (_speak && !_listening && !_busy) _say('Агент закончил. $firstLine');
          agentLive.poll();
          return;
        }
        final job = agentLive.job;
        final now = job != null && agentLive.running ? '\n${job.stage}' : '';
        if (mounted) setState(() => m.text = 'Агент работает…$now');
      } catch (e) {
        if (++fails >= 5) {
          setState(() {
            m.text = 'Не получаю вестей от агента: $e. Итог придёт уведомлением.';
            m.working = false;
          });
          return;
        }
      }
    }
  }
}

/// На компьютере старый Джарвис — живого ответа нет, спрашиваем по-старому.
class _NoLive implements Exception {}
