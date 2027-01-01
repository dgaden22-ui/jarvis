part of '../chat_screen.dart';

/// Внешний вид чата: сообщения, поле ввода, пустой экран.
mixin _Look on _Core, _Files, _Voice, _Sync, _Send {
  static String _hm(DateTime d) => '${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';

  static bool _sameDay(DateTime a, DateTime b) => a.year == b.year && a.month == b.month && a.day == b.day;

  static String _day(DateTime d) {
    final now = DateTime.now();
    if (_sameDay(d, now)) return 'Сегодня';
    if (_sameDay(d, DateTime(now.year, now.month, now.day - 1))) return 'Вчера';
    return ruDate(d);
  }

  Future<void> _copy(String text) async {
    await Clipboard.setData(ClipboardData(text: text));
    if (mounted) toast(context, 'Скопировано');
  }

  Future<void> _readAloud(String text) async {
    _spokenTurn = false;
    await _tell(plainText(text));
  }

  // ---------------------------------------------------------------- сообщения
  /// Лента: сообщения, «думает» на месте будущего ответа, а после него то, что ждёт очереди.
  Widget _feed() {
    final firstWait = _msgs.indexWhere((m) => m.waiting);
    // пока ответ не начал появляться, на его месте видно, что Джарвис думает
    final thinking = _run != null && !_answered && _msgs.isNotEmpty;
    final at = firstWait < 0 ? _msgs.length : firstWait;
    return ListView.builder(
      controller: _scroll,
      cacheExtent: 2500, // новый ответ строится заранее — можно сразу прокрутить к его началу
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
      itemCount: _msgs.length + (thinking ? 1 : 0),
      itemBuilder: (context, i) {
        if (thinking && i == at) return Thinking(key: ObjectKey(_run));
        final k = thinking && i > at ? i - 1 : i;
        final m = _msgs[k];
        DateTime? prev;
        for (var j = k - 1; j >= 0 && prev == null; j--) {
          prev = _msgs[j].at;
        }
        final day = m.at != null && (prev == null || !_sameDay(prev, m.at!)) ? _day(m.at!) : '';
        return Column(key: m.key, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (day.isNotEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 10),
              child: Text(day, textAlign: TextAlign.center, style: const TextStyle(color: kMuted, fontSize: 13)),
            ),
          if (m.me) _mine(m) else _his(m),
        ]);
      },
    );
  }

  Widget _mine(Msg m) => Align(
        alignment: Alignment.centerRight,
        child: Padding(
          padding: const EdgeInsets.only(left: 48, top: 8, bottom: 8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
            for (final f in _shownFiles(m)) f.image ? ChatPhoto(f, key: ValueKey('${f.id}${f.name}')) : _sentFile(f),
            Material(
              color: kPanel2.withOpacity(m.waiting || m.queued ? .55 : 1),
              borderRadius: const BorderRadius.only(
                topLeft: Radius.circular(20),
                topRight: Radius.circular(20),
                bottomLeft: Radius.circular(20),
                bottomRight: Radius.circular(6),
              ),
              clipBehavior: Clip.antiAlias,
              child: InkWell(
                onLongPress: () => _menu(m),
                child: m.text.isEmpty
                    ? const SizedBox.shrink()
                    : Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
                        child: Text(m.text, style: const TextStyle(fontSize: 16, height: 1.4, color: Colors.white)),
                      ),
              ),
            ),
            if (m.queued)
              const Padding(
                padding: EdgeInsets.only(top: 4),
                child: Text('Нет связи. Отправлю сам, когда появится', style: TextStyle(fontSize: 13, color: kWarn)),
              ),
            if (m.waiting)
              Wrap(alignment: WrapAlignment.end, crossAxisAlignment: WrapCrossAlignment.center, children: [
                const Text('Уйдёт после ответа', style: TextStyle(fontSize: 13, color: kMuted)),
                if (_run != null && !_answered)
                  TextButton(
                    style: TextButton.styleFrom(visualDensity: VisualDensity.compact),
                    onPressed: () => _sendNow(m),
                    child: const Text('Учесть сейчас'),
                  ),
                TextButton(
                  style: TextButton.styleFrom(visualDensity: VisualDensity.compact),
                  onPressed: () => _unwait(m, edit: true),
                  child: const Text('Изменить'),
                ),
                IconButton(
                  tooltip: 'Не отправлять',
                  visualDensity: VisualDensity.compact,
                  icon: const Icon(Icons.close, size: 18, color: kMuted),
                  onPressed: () => _unwait(m),
                ),
              ]),
          ]),
        ),
      );

  /// Файлы своего сообщения: загруженные, а пока идёт отправка — те, что ещё загружаются.
  List<ChatFile> _shownFiles(Msg m) => m.files.isNotEmpty
      ? m.files
      : [for (final a in m.sending) ChatFile(a.id, a.name, a.bytes.length, a.image ? a.bytes : null)];

  Widget _sentFile(ChatFile f) => f.id.isEmpty
      ? Padding(
          padding: const EdgeInsets.only(bottom: 4),
          child: Text(f.name, style: const TextStyle(color: kMuted, fontSize: 14)),
        )
      : Padding(padding: const EdgeInsets.only(bottom: 4), child: FileTile.chat(f));

  Widget _his(Msg m) {
    if (m.working) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Padding(
            padding: EdgeInsets.only(top: 3, right: 12),
            child: SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
          ),
          Expanded(child: Text(m.text, style: const TextStyle(fontSize: 15, height: 1.4, color: kMuted))),
        ]),
      );
    }
    if (m.error) {
      return Container(
        margin: const EdgeInsets.symmetric(vertical: 8),
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 10),
        decoration: BoxDecoration(color: kBad.withOpacity(.1), borderRadius: BorderRadius.circular(14)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(m.text, style: const TextStyle(fontSize: 15, height: 1.4)),
          if (m.retry.isNotEmpty)
            TextButton.icon(
              style: TextButton.styleFrom(padding: EdgeInsets.zero),
              icon: const Icon(Icons.refresh, size: 18),
              label: const Text('Отправить ещё раз'),
              onPressed: () {
                setState(() => _msgs.remove(m));
                _lastSent = '';
                _send(m.retry);
              },
            ),
        ]),
      );
    }
    final writing = _run != null && !_answered && identical(m, _msgs.lastWhere((x) => !x.waiting));
    return Padding(
      padding: const EdgeInsets.only(top: 6, bottom: 4),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (m.text.isNotEmpty) ReplyText(m.text),
        for (final f in m.files)
          f.image
              ? Align(alignment: Alignment.centerLeft, child: ChatPhoto(f, key: ValueKey(f.id)))
              : FileTile.chat(f, key: ValueKey(f.id)),
        if (!writing)
          Row(children: [
            _small(Icons.copy_outlined, 'Скопировать', () => _copy(m.text)),
            _small(Icons.volume_up_outlined, 'Прочитать вслух', _busy ? null : () => _readAloud(m.text)),
            if (_canRedo(m)) _small(Icons.refresh, 'Ответить заново', _busy ? null : _again),
            _small(Icons.more_horiz, 'Ещё действия', () => _replyMenu(m)),
            const Spacer(),
            if (m.at != null) Text(_hm(m.at!), style: const TextStyle(color: kMuted, fontSize: 12)),
          ]),
      ]),
    );
  }

  Widget _small(IconData icon, String tip, VoidCallback? onTap) => IconButton(
        tooltip: tip,
        visualDensity: VisualDensity.compact,
        iconSize: 18,
        color: kMuted,
        icon: Icon(icon),
        onPressed: onTap,
      );

  /// Заново можно спросить только последний вопрос: дальше разговор уже ушёл вперёд.
  bool _canRedo(Msg m) =>
      (_chatId ?? '').isNotEmpty &&
      _msgs.any((x) => x.me && !x.waiting && !x.queued) &&
      identical(m, _msgs.lastWhere((x) => !x.waiting && !x.queued));

  Future<void> _replyMenu(Msg m) async {
    ListTile row(BuildContext c, IconData icon, String title, String act, [String? sub]) => ListTile(
        leading: Icon(icon),
        title: Text(title),
        subtitle: sub == null ? null : Text(sub, style: const TextStyle(color: kMuted, fontSize: 13)),
        onTap: () => Navigator.pop(c, act));
    final act = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (c) => SafeArea(
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            if (_canRedo(m) && !_busy) ...[
              row(c, Icons.refresh, 'Ответить заново', 'again'),
              row(c, Icons.swap_horiz, 'Спросить другую модель', 'model', 'Только этот ответ, выбор мозга не изменится'),
            ],
            if ((_chatId ?? '').isNotEmpty && !_busy)
              row(c, Icons.call_split, 'Ответвить чат отсюда', 'fork', 'Новый чат с перепиской до этого места'),
            row(c, Icons.share_outlined, 'Поделиться текстом', 'share'),
            const SizedBox(height: 8),
          ]),
        ),
      ),
    );
    if (!mounted) return;
    switch (act) {
      case 'again':
        await _again();
      case 'model':
        final id = await _pickModel();
        if (id != null && mounted) await _again(pref: id);
      case 'fork':
        await _fork(m);
      case 'share':
        if (!await native.shareText(plainText(m.text)) && mounted) toast(context, 'Не получилось открыть «Поделиться»');
    }
  }

  /// Готовые модели, кроме той, что отвечает сейчас: (номер, название).
  Future<List<(String, String)>?> _models() async {
    final Map<String, dynamic> b;
    try {
      b = Map<String, dynamic>.from(await api.call('brain', {}, 30) as Map);
    } catch (e) {
      if (mounted) toast(context, 'Список моделей не загрузился: $e');
      return null;
    }
    final pref = '${b['pref'] ?? ''}';
    return [
      if (b['sub_ready'] == true) ('claude_sub', 'Claude по подписке'),
      if (b['main'] == 'claude') ('claude', 'Claude'),
      if (b['main'] == 'deepseek') ('claude', 'DeepSeek'),
      for (final x in (b['backups'] as List? ?? []))
        if (x is Map && x['ready'] == true) ('${x['id']}', '${x['title'] ?? x['short'] ?? x['id']}'),
    ].where((x) => x.$1 != pref).toList();
  }

  Future<String?> _pickModel() async {
    final list = await _models();
    if (list == null || !mounted) return null;
    if (list.isEmpty) {
      toast(context, 'Других подключённых моделей на компьютере нет');
      return null;
    }
    return showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (c) => SafeArea(
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            const Text('Кого спросить', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
            const SizedBox(height: 6),
            for (final x in list) ListTile(title: Text(x.$2), onTap: () => Navigator.pop(c, x.$1)),
            const SizedBox(height: 8),
          ]),
        ),
      ),
    );
  }

  /// «Исправить и повторить»: вопрос с правкой встаёт на место прежнего, при желании отвечает другая модель.
  Future<void> _fix(Msg m) async {
    final r = await showFixSheet(context, m.text, _models);
    if (r == null || !mounted) return;
    if (_busy || !_isLast(m)) {
      toast(context, 'В чате уже есть сообщения новее. Отправьте исправленное как новое');
      _input.text = r.$1;
      return;
    }
    await _again(pref: r.$2, edited: r.$1);
  }

  bool _isLast(Msg m) =>
      (_chatId ?? '').isNotEmpty && identical(m, _msgs.lastWhere((x) => x.me && !x.waiting && !x.queued, orElse: () => m));

  Future<void> _fork(Msg m) async {
    try {
      final r = await api.call('chat_fork', {'id': _chatId, 'idx': m.idx, 'text': m.text}, 30);
      if (!mounted) return;
      await _openChat('${r['id']}');
      if (mounted) toast(context, 'Это новая ветка. Прежний чат остался как был');
    } catch (e) {
      if (mounted) {
        toast(context, '$e'.contains('неизвестная команда')
            ? 'Джарвис на компьютере ещё не обновился. Перезапустите его на вкладке «Ещё»'
            : 'Ветка не создалась: $e');
      }
    }
  }

  /// Долгое нажатие на своё сообщение.
  Future<void> _menu(Msg m) async {
    final act = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (c) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          ListTile(
              leading: const Icon(Icons.copy_outlined),
              title: const Text('Скопировать'),
              onTap: () => Navigator.pop(c, 'copy')),
          if (!m.waiting && !m.queued && !_busy && _isLast(m))
            ListTile(
                leading: const Icon(Icons.edit_outlined),
                title: const Text('Исправить и повторить'),
                subtitle: const Text('Прежний ответ заменится новым', style: TextStyle(color: kMuted, fontSize: 13)),
                onTap: () => Navigator.pop(c, 'fix'))
          else if (!m.waiting && !m.queued)
            ListTile(
                leading: const Icon(Icons.edit_outlined),
                title: const Text('Изменить и отправить снова'),
                onTap: () => Navigator.pop(c, 'edit')),
          const SizedBox(height: 8),
        ]),
      ),
    );
    if (act == 'copy') await _copy(m.text);
    if (act == 'fix' && mounted) await _fix(m);
    if (act == 'edit' && mounted) {
      _input.text = m.text.split('\n📎 ').first;
      _input.selection = TextSelection.collapsed(offset: _input.text.length);
      _focus.requestFocus();
    }
  }

  // ---------------------------------------------------------------- пустой экран
  Widget _home(OrbMode mode, String status) {
    final h = DateTime.now().hour;
    final hello = h < 5 ? 'Доброй ночи' : h < 12 ? 'Доброе утро' : h < 18 ? 'Добрый день' : 'Добрый вечер';
    return LayoutBuilder(
      builder: (context, box) => ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
        children: [
          Center(child: JarvisOrb(mode: mode, size: (box.maxHeight * .36).clamp(110.0, 230.0))),
          const SizedBox(height: 8),
          Text(mode == OrbMode.idle ? hello : status,
              textAlign: TextAlign.center, style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w600)),
          const SizedBox(height: 20),
          const MorningCard(),
          if (_resumeId != null) ...[
            Card(
              margin: EdgeInsets.zero,
              clipBehavior: Clip.antiAlias,
              child: ListTile(
                leading: const Icon(Icons.history, color: kAccent),
                title: Text(_resumeTitle.isEmpty ? 'Последний чат' : _resumeTitle,
                    maxLines: 1, overflow: TextOverflow.ellipsis),
                subtitle: const Text('Сообщение продолжит этот чат', style: TextStyle(color: kMuted, fontSize: 13)),
                trailing: TextButton(onPressed: () => _newChat(null), child: const Text('Новый')),
                onTap: () => _openChat(_resumeId!),
              ),
            ),
            const SizedBox(height: 10),
          ],
          for (var i = 0; i < _quick.length; i += 2)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Row(children: [
                Expanded(child: _quickCard(_quick[i])),
                const SizedBox(width: 10),
                Expanded(child: i + 1 < _quick.length ? _quickCard(_quick[i + 1]) : const SizedBox.shrink()),
              ]),
            ),
        ],
      ),
    );
  }

  Widget _quickCard((IconData, String, String) q) => Material(
        color: kPanel,
        shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16), side: const BorderSide(color: kLine)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: () => _send(q.$3),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
            child: Row(children: [
              Icon(q.$1, size: 20, color: kAccent),
              const SizedBox(width: 10),
              Expanded(child: Text(q.$2, style: const TextStyle(fontSize: 14, height: 1.25))),
            ]),
          ),
        ),
      );

  // ---------------------------------------------------------------- поле ввода
  Widget _composer() => SafeArea(
        top: false,
        child: Container(
          margin: const EdgeInsets.fromLTRB(10, 4, 10, 8),
          decoration: BoxDecoration(
            color: kPanel,
            borderRadius: BorderRadius.circular(26),
            border: Border.all(color: _listening ? kGood : kLine),
          ),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (_atts.isNotEmpty) _attachments(),
            if (_listening) _listeningRow() else _inputRow(),
          ]),
        ),
      );

  Widget _inputRow() => Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
        Padding(
          padding: const EdgeInsets.all(3),
          child: IconButton(
            tooltip: 'Прикрепить фото или файл',
            onPressed: _pick,
            icon: const Icon(Icons.add, size: 26, color: kMuted),
          ),
        ),
        Expanded(
          child: TextField(
            controller: _input,
            focusNode: _focus,
            minLines: 1,
            maxLines: 6,
            style: const TextStyle(fontSize: 16, height: 1.35),
            textCapitalization: TextCapitalization.sentences,
            textInputAction: TextInputAction.send,
            onSubmitted: _send,
            decoration: const InputDecoration(
              hintText: 'Сообщение',
              hintStyle: TextStyle(color: kMuted),
              filled: false,
              isDense: true,
              contentPadding: EdgeInsets.symmetric(vertical: 16),
            ),
          ),
        ),
        ValueListenableBuilder<TextEditingValue>(
          valueListenable: _input,
          builder: (_, v, __) {
            final empty = v.text.trim().isEmpty && _atts.isEmpty;
            return Padding(
              padding: const EdgeInsets.all(3),
              child: Row(mainAxisSize: MainAxisSize.min, children: [
                // пока Джарвис отвечает, справа «Стоп», но микрофон и ввод работают
                if (empty)
                  GestureDetector(
                    onLongPress: _pickSilence,
                    child: _run == null
                        ? IconButton.filled(
                            tooltip: 'Голосом (долгое нажатие: пауза до конца записи)',
                            onPressed: _mic,
                            icon: const Icon(Icons.mic, color: kBg))
                        : IconButton(tooltip: 'Голосом', onPressed: _mic, icon: const Icon(Icons.mic, color: kAccent)),
                  )
                else
                  IconButton.filled(
                    tooltip: _busy ? 'Отправить после ответа' : 'Отправить',
                    onPressed: () => _send(_input.text),
                    icon: const Icon(Icons.arrow_upward, color: kBg),
                  ),
                if (empty && (_run != null || _telling))
                  IconButton.filled(
                    tooltip: _answered || _run == null ? 'Замолчать' : 'Остановить ответ',
                    style: IconButton.styleFrom(backgroundColor: kText),
                    onPressed: _stopAnswer,
                    icon: Icon(_answered || _run == null ? Icons.volume_off : Icons.stop_rounded, color: kBg),
                  ),
              ]),
            );
          },
        ),
      ]);

  Widget _listeningRow() => Padding(
        padding: const EdgeInsets.fromLTRB(18, 10, 8, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 140),
            child: SingleChildScrollView(
              reverse: true,
              child: Text(
                  _partial.isNotEmpty ? _partial : (_following && !_barging ? 'Можно спросить ещё' : 'Говорите, паузы не страшны'),
                  style: TextStyle(fontSize: 16, height: 1.4, color: _partial.isEmpty ? kMuted : Colors.white)),
            ),
          ),
          Row(children: [
            const Icon(Icons.mic, size: 18, color: kGood),
            const SizedBox(width: 6),
            const Expanded(child: Text('Слушаю', style: TextStyle(color: kGood, fontSize: 14))),
            TextButton(onPressed: _cancelMic, child: const Text('Отмена')),
            if (!_barging) ...[
              const SizedBox(width: 4),
              FilledButton(onPressed: () => _voice.done(), child: const Text('Готово')),
            ],
          ]),
        ]),
      );

  Widget _attachments() => SizedBox(
        height: 76,
        child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.fromLTRB(12, 12, 12, 0), children: [
          for (final a in _atts)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: Stack(children: [
                Container(
                  width: a.image ? 64 : 170,
                  height: 64,
                  decoration: BoxDecoration(
                    color: kPanel2,
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: a.error.isNotEmpty ? kBad : kLine),
                    image: a.image ? DecorationImage(image: MemoryImage(a.bytes), fit: BoxFit.cover) : null,
                  ),
                  padding: const EdgeInsets.fromLTRB(10, 8, 26, 8),
                  alignment: Alignment.centerLeft,
                  child: a.image
                      ? null
                      : Text(a.name, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 13)),
                ),
                if (a.error.isNotEmpty)
                  const Positioned(left: 6, bottom: 6, child: Icon(Icons.error_outline, size: 18, color: kBad))
                else if (!a.ok)
                  Positioned(
                    left: 6,
                    bottom: 6,
                    child: SizedBox.square(
                        dimension: 16, child: CircularProgressIndicator(strokeWidth: 2.5, value: a.progress)),
                  ),
                Positioned(
                  right: 0,
                  top: 0,
                  child: Semantics(
                    button: true,
                    label: 'Убрать ${a.name}',
                    child: GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onTap: () => setState(() => _atts.remove(a)),
                      child: const Padding(
                        padding: EdgeInsets.fromLTRB(12, 4, 4, 12),
                        child: CircleAvatar(
                            radius: 10, backgroundColor: kBg, child: Icon(Icons.close, size: 14, color: kText)),
                      ),
                    ),
                  ),
                ),
              ]),
            ),
        ]),
      );
}

/// «Думает» на месте будущего ответа; с десятой секунды видно, сколько уже ждём.
class Thinking extends StatefulWidget {
  const Thinking({super.key});
  @override
  State<Thinking> createState() => _ThinkingState();
}

class _ThinkingState extends State<Thinking> {
  final _t0 = DateTime.now();
  late final Timer _t = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));

  @override
  void initState() {
    super.initState();
    _t;
  }

  @override
  void dispose() {
    _t.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = DateTime.now().difference(_t0).inSeconds;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 10),
      child: Row(children: [
        const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2, color: kWarn)),
        const SizedBox(width: 12),
        Text(s < 10 ? 'Отвечает…' : 'Отвечает… ${agentTime(s)}', style: const TextStyle(color: kMuted, fontSize: 15)),
      ]),
    );
  }
}

/// Строка под названием чата: на связи ли компьютер.
class LinkLine extends StatefulWidget {
  const LinkLine({super.key});
  @override
  State<LinkLine> createState() => _LinkLineState();
}

class _LinkLineState extends State<LinkLine> {
  late final Timer _t;
  final _born = DateTime.now();

  @override
  void initState() {
    super.initState();
    _t = Timer.periodic(const Duration(seconds: 3), (_) {
      if (mounted && appVisible.value) setState(() {});
    });
  }

  @override
  void dispose() {
    _t.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final ok = api.recentlyOk;
    final early = DateTime.now().difference(_born).inSeconds < 12;
    final color = ok ? kGood : (early ? kMuted : kWarn);
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Icon(Icons.circle, size: 8, color: color),
      const SizedBox(width: 6),
      Flexible(
        child: Text(ok ? 'на связи' : (early ? 'подключаюсь' : 'нет связи с компьютером'),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(fontSize: 12, height: 1.2, color: ok ? kMuted : color, fontWeight: FontWeight.w400)),
      ),
    ]);
  }
}
