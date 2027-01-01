part of '../chat_screen.dart';

/// Синхронизация чата с компьютером: дочитать новое, открыть чат, начать новый.
mixin _Sync on _Core {
  /// Пока приложение открыто, держим один долгий запрос: компьютер отвечает сразу, как только в чате
  /// появилось новое сообщение (или через 20 с тишины). Раньше приложение спрашивало каждые 7 секунд.
  Future<void> _pollLoop() async {
    while (mounted) {
      if (!_foreground || _busy || _syncing || (_chatId ?? '').isEmpty) {
        await Future.delayed(const Duration(seconds: 2));
        continue;
      }
      final t0 = DateTime.now();
      final ok = await _sync(wait: _longPoll ? 20 : 0);
      if (!mounted) return;
      final quick = DateTime.now().difference(t0).inSeconds < 2;
      // старый Джарвис или сбой — как раньше, раз в 7 с; ответ пришёл сразу — секунда передышки
      if (!ok || !_longPoll) {
        await Future.delayed(const Duration(seconds: 7));
      } else if (quick) {
        await Future.delayed(const Duration(seconds: 1));
      }
    }
  }

  /// Дочитать сообщения чата, появившиеся на компьютере после [_lastIdx].
  /// own=true — сразу после своего вопроса с телефона: эти сообщения уже на экране, только сдвигаем номер.
  /// wait — сколько секунд компьютеру ждать новое сообщение. Возвращает false при сбое.
  @override
  Future<bool> _sync({bool own = false, int wait = 0}) async {
    final id = _chatId;
    if (id == null || id.isEmpty || _syncing || (!own && (_busy || !_foreground))) return true;
    _syncing = true;
    final sendNo = _sendNo;
    try {
      final r = Map<String, dynamic>.from(await api.call(
          'chat_since', {'id': id, 'after': _lastIdx, if (wait > 0) 'wait': wait}, wait > 0 ? wait + 25 : 20));
      if (wait > 0 && r['waited'] != true) _longPoll = false; // компьютер ещё не умеет ждать
      if (!mounted || id != _chatId) return true;
      // пока ждали, с телефона задали вопрос: он и ответ уже на экране — этот ответ опроса устарел
      if (!own && (_busy || sendNo != _sendNo)) return true;
      final list = [for (final m in (r['messages'] as List? ?? [])) Map<String, dynamic>.from(m as Map)];
      final total = (r['total'] as num?)?.toInt() ?? (_lastIdx + 1);
      if (list.isEmpty) {
        if (total - 1 > _lastIdx && own) _lastIdx = total - 1;
        return true;
      }
      final maxIdx = list.map((m) => (m['idx'] as num?)?.toInt() ?? 0).reduce(max);
      if (own) {
        _lastIdx = maxIdx;
        _saveCache();
        return true;
      }
      final bottom = _atBottom();
      var added = <Msg>[];
      setState(() {
        if (r['reset'] == true) {
          _msgs
            ..clear()
            ..addAll([for (final m in list) Msg.of(m)])
            ..addAll([for (final w in _waitlist) w.msg]);
          _lateFor = _latePart = null;
        } else {
          added = _dropLate([for (final m in list) Msg.of(m)]);
          added.forEach(_add);
          if (!bottom) _newCount += added.length;
        }
        _lastIdx = maxIdx;
      });
      _saveCache();
      if (r['reset'] == true) {
        _toBottom();
      } else if (bottom) {
        // пришёл ответ с компьютера — показать его с начала, а не с конца
        final first = added.where((m) => !m.me).toList();
        if (first.isEmpty) {
          _toBottom();
        } else {
          _toReply(first.first);
        }
      }
      return true;
    } catch (_) {
      // нет связи — тихо попробуем позже
      return false;
    } finally {
      _syncing = false;
    }
  }

  /// После «Стоп»: свой вопрос уже на экране, а начало ответа заменяется полным, когда компьютер его допишет.
  List<Msg> _dropLate(List<Msg> list) {
    if (_lateFor != null) {
      final i = list.indexWhere((m) => m.me);
      if (i >= 0) {
        list.removeAt(i);
        _lateFor = null;
      }
    }
    if (_lateFor == null && _latePart != null && list.any((m) => !m.me)) {
      _msgs.remove(_latePart);
      _latePart = null;
    }
    return list;
  }

  /// Открыть чат из шторки. Чат читается с компьютера, но на компьютере остаётся открыт свой чат.
  /// Если чат уже открывали, он появляется сразу из памяти телефона и потом обновляется; без связи остаётся
  /// то, что запомнено.
  Future<void> _openChat(String id) async {
    if (_busy) {
      toast(context, 'Джарвис ещё отвечает здесь. Дождитесь ответа или нажмите «Стоп»');
      return;
    }
    _lateFor = _latePart = null;
    await chatCache.load();
    final saved = chatCache.get(id);
    setState(() {
      _busy = true;
      if (saved != null) {
        _msgs
          ..clear()
          ..addAll([
            for (final m in (saved['msgs'] as List? ?? []))
              if (m is Map) Msg.of(m)
          ]);
        _chatId = id;
        _title = '${saved['title'] ?? ''}';
        _project = saved['project'] is String ? saved['project'] as String : null;
        _fresh = false;
        _newCount = 0;
        _lastIdx = (saved['lastIdx'] as num?)?.toInt() ?? -1;
        _resumeId = null;
      }
    });
    if (saved != null) _toBottom(jump: true);
    try {
      final r = Map<String, dynamic>.from(await api.call('chat_open', {'id': id, 'peek': true}, 40));
      if (!mounted) return;
      final list = [for (final m in (r['messages'] as List? ?? [])) Map<String, dynamic>.from(m as Map)];
      // неотправленные сообщения этого чата остаются на экране
      final waiting = [
        for (final p in outbox.items)
          if (p.chat == id && _queuedMsgs[p.rid] != null) _queuedMsgs[p.rid]!
      ];
      setState(() {
        _msgs
          ..clear()
          ..addAll([for (final m in list) Msg.of(m)])
          ..addAll(waiting)
          ..addAll([for (final w in _waitlist) w.msg]); // успели написать, пока чат открывался
        _chatId = '${r['id']}';
        _title = '${r['title'] ?? ''}';
        _project = r['project'] == null ? null : '${r['project']}';
        _fresh = false;
        _newCount = 0;
        final total = (r['total'] as num?)?.toInt();
        final idxs = [for (final m in list) if (m['idx'] is num) (m['idx'] as num).toInt()];
        _lastIdx = total != null ? total - 1 : (idxs.isEmpty ? list.length - 1 : idxs.reduce(max));
        _resumeId = null;
      });
      _rememberChat();
      _saveCache();
      _toBottom(jump: true);
    } catch (e) {
      if (!mounted) return;
      if (saved != null && Api.offline(e)) {
        _rememberChat();
        toast(context, 'Нет связи — показываю чат, как он был в прошлый раз');
      } else {
        if (e is ApiError && e.message.contains('чат не найден')) chatCache.drop(id);
        toast(context, 'Не открылся чат: $e');
      }
    } finally {
      if (mounted) setState(() => _busy = false);
      _drain();
    }
  }

  /// Новый чат (в проекте или без). На компьютере он начнётся с первым сообщением.
  void _newChat(String? project) {
    if (_busy) {
      toast(context, 'Джарвис ещё отвечает здесь. Дождитесь ответа или нажмите «Стоп»');
      return;
    }
    _lateFor = _latePart = null;
    setState(() {
      _msgs.clear();
      _atts.clear();
      _chatId = null;
      _resumeId = null;                             // явно выбрали «Новый чат» — не продолжаем прошлый
      _resumeTitle = '';
      _title = '';
      _project = project;
      _fresh = true;
      _lastIdx = -1;
      _newCount = 0;
    });
  }
}
