part of '../chat_screen.dart';

class Msg {
  final bool me;
  String text;
  final bool error;
  bool working;
  bool queued; // не ушло из-за связи — ждёт в очереди
  bool waiting; // написано, пока Джарвис отвечал, — уйдёт следом
  final String retry; // у ошибки: какой вопрос повторить кнопкой
  final DateTime? at;
  final List<ChatFile> files;
  List<Att> sending = const []; // вложения, которые ещё загружаются
  int idx; // номер сообщения в чате на компьютере; -1 — пока неизвестен
  bool acts; // ответ что-то сделал: «заново» сделает это ещё раз
  final key = GlobalKey(); // чтобы прокрутить к началу именно этого сообщения
  Msg(this.me, this.text,
      {this.error = false, this.working = false, this.queued = false, this.waiting = false, this.retry = '', this.at,
      List<ChatFile>? files, this.idx = -1, this.acts = false})
      : files = files ?? [];

  /// Сообщение чата с компьютера ({me, text, ts}).
  static Msg of(Map m) {
    final files = ChatFile.list(m['files']);
    // имена файлов в тексте нужны компьютеру, а здесь видны сами файлы
    final text = '${m['text'] ?? ''}';
    return Msg(m['me'] == true, files.isEmpty || m['me'] != true ? text : text.split(RegExp(r'\n?📎 ')).first,
        at: m['ts'] is num ? DateTime.fromMillisecondsSinceEpoch(((m['ts'] as num) * 1000).round()) : null,
        files: files,
        idx: m['idx'] is num ? (m['idx'] as num).toInt() : -1,
        acts: m['acts'] == true);
  }
}

/// Сообщение, написанное, пока Джарвис отвечал на прошлое.
class Waiting {
  final String text;
  final bool spoken;
  final List<Att> atts;
  final Msg msg;
  final String addTo; // поправка на ходу: к какому вопросу она относится
  Waiting(this.text, this.spoken, this.atts, this.msg, {this.addTo = ''});
}

/// «Ответить заново»: тот же вопрос ещё раз, прежний ответ уходит с экрана (на компьютере он сохраняется).
class _Redo {
  final String pref; // чем отвечать: '' — как обычно, иначе номер модели
  final List<Msg> old;
  final String was; // вопрос до правки, если его исправили
  _Redo(this.pref, this.old, {this.was = ''});
}

/// Один вопрос Джарвису. «Стоп» завершает ожидание сразу, не дожидаясь компьютера.
class _Run {
  final _stop = Completer<Never>();
  _Run() {
    _stop.future.ignore();
  }
  bool get halted => _stop.isCompleted;
  void halt() {
    if (!halted) _stop.completeError(_Halted());
  }

  Future<T> or<T>(Future<T> f) => Future.any<T>([f, _stop.future]);
}

class _Halted implements Exception {}

/// Вложение: фото или файл, который уходит Джарвису вместе с вопросом.
class Att {
  final String name;
  final Uint8List bytes;
  final bool image;
  String id = '';
  String error = '';
  double progress = 0;
  late final Future<void> done;
  Att(this.name, this.bytes, this.image);
  bool get ok => id.isNotEmpty;
}

const _maxBytes = 15 * 1024 * 1024;
const _chunk = 45000; // посредник пропускает небольшие сообщения — режем файл на кусочки

const _quick = <(IconData, String, String)>[
  (Icons.local_hospital_outlined, 'Клиника сегодня', 'Что сегодня в клинике?'),
  (Icons.event_outlined, 'Планы на завтра', 'Какие планы на завтра?'),
  (Icons.checklist, 'Задачи', 'Задачи на сегодня'),
  (Icons.phone_missed_outlined, 'Пропущенные', 'Пропущенные звонки'),
];

/// Общее состояние экрана чата и мелкие помощники. Остальные части (файлы, голос, синхронизация, отправка)
/// лежат рядом в папке chat/ и работают с этими полями.
mixin _Core on State<ChatScreen> {
  final _input = TextEditingController();
  final _focus = FocusNode();
  final _scroll = ScrollController();
  final _msgs = <Msg>[];
  final _voice = VoiceInput();
  final _player = AudioPlayer();
  bool _listening = false;
  bool _busy = false;
  bool _speak = true;
  bool _talking = false; // играет голос Джарвиса — шар «говорит»
  // живой разговор (05.12.2026): ответ звучит по предложениям, пока Джарвис ещё пишет; можно перебить
  String? _liveSid;
  String? _afterSid; // остановленный ответ: следующий вопрос ждёт на компьютере, пока он запишется в чат
  bool _cut = false;
  _Run? _run; // вопрос, на который сейчас ждём ответ
  bool _answered = false; // ответ уже на экране, Джарвис только договаривает
  final _waitlist = <Waiting>[]; // написанное, пока Джарвис отвечает
  Msg? _lateFor; // остановленный вопрос: компьютер всё равно допишет ответ, и он придёт опросом
  Msg? _latePart; // и то, что от ответа успело показаться
  int _partNo = 0;
  String _partial = '';
  final _atts = <Att>[];
  // какой чат на компьютере открыт здесь. После запуска экран чистый (как раньше), но первое сообщение уходит
  // в чат, с которым работали в последний раз (_resumeId, хранится в телефоне); «Новый чат» — начать с нуля.
  String? _chatId;
  String? _resumeId;
  String _resumeTitle = '';
  String _title = '';
  String? _project;
  bool _fresh = true;
  // синхронизация с компьютером: номер последнего сообщения чата, которое уже показано (нумерация с 0)
  int _lastIdx = -1;
  int _newCount = 0; // пришло новых, пока вы читали выше
  bool _syncing = false;
  bool _foreground = true;
  Timer? _flush;
  bool _longPoll = true; // компьютер умеет ждать новое сообщение (chat_since с wait); нет — опрос раз в 7 с
  int _sendNo = 0; // растёт с каждым своим вопросом: ответ опроса, начатого до вопроса, не показываем
  final _queuedMsgs = <String, Msg>{}; // номер запроса → пузырь сообщения, которое ждёт связи
  String _lastSent = '';
  DateTime _lastSentAt = DateTime(2000);

  // эти методы живут в соседних частях
  Future<void> _send(String text, {bool spoken = false});
  void _addition(String text, String to);
  void _stopAnswer();
  Future<bool> _sync({bool own = false});
  void _drain();
  void _interrupt({bool hard = false});
  Future<void> _say(String text);
  Future<bool> _playBytes(Uint8List audio, String text, String mime);
  Future<String> _uploadBytes(String name, Uint8List bytes);

  bool _atBottom() =>
      !_scroll.hasClients || !_scroll.position.hasContentDimensions ||
      _scroll.position.maxScrollExtent - _scroll.position.pixels < 80;

  void _note(String text) {
    if (!mounted || text.isEmpty) return;
    setState(() => _add(Msg(false, text, at: DateTime.now())));
    _toBottom();
  }

  /// Новое сообщение встаёт перед теми, что ещё ждут своей очереди: вопрос и ответ остаются рядом.
  void _add(Msg m) {
    final i = _msgs.indexWhere((x) => x.waiting);
    i < 0 ? _msgs.add(m) : _msgs.insert(i, m);
  }

  /// Сохранить последние сообщения чата на телефоне: без связи чат откроется из этой памяти.
  void _saveCache() {
    final id = _chatId;
    if (id == null || id.isEmpty) return;
    final keep = [for (final m in _msgs) if (!m.error && !m.working && !m.queued && !m.waiting && m.text != '…') m];
    if (keep.isEmpty) return;
    chatCache.put(
        id,
        ChatCache.pack(_title, _project, _lastIdx, [for (final m in keep) (m.me, m.text)], DateTime.now(),
            files: [for (final m in keep) [for (final f in m.files) if (f.id.isNotEmpty) f.toJson()]]));
  }

  /// Запомнить чат, с которым работаем, — следующий запуск приложения продолжит его.
  Future<void> _rememberChat() async {
    final id = _chatId;
    if (id == null || id.isEmpty) return;
    final p = await SharedPreferences.getInstance();
    await p.setString('last_chat_id', id);
    await p.setString('last_chat_title', _title);
    await p.setString('last_chat_project', _project ?? '');
  }

  void _toBottom({bool jump = false}) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scroll.hasClients) return;
      if (jump) {
        // длинный чат: высота строк ещё не посчитана — прыгаем дважды, чтобы точно оказаться в самом низу
        _scroll.jumpTo(_scroll.position.maxScrollExtent);
        Future.delayed(const Duration(milliseconds: 120), () {
          if (_scroll.hasClients) _scroll.jumpTo(_scroll.position.maxScrollExtent);
        });
      } else {
        _scroll.animateTo(_scroll.position.maxScrollExtent,
            duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
      }
    });
  }

  /// Ответ дописывается: держать его конец на виду, пока начало не дошло до верха экрана, — дальше читают сами.
  void _follow(Msg m) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final box = m.key.currentContext?.findRenderObject();
      if (!mounted || !_scroll.hasClients || box is! RenderBox || !box.hasSize) return;
      if (box.size.height < _scroll.position.viewportDimension * 0.75) _scroll.jumpTo(_scroll.position.maxScrollExtent);
    });
  }

  /// Показать новый ответ Джарвиса: короткий — как раньше, внизу; длинный (выше экрана) — начало ответа
  /// у верхнего края, дальше читается обычной прокруткой вниз.
  void _toReply(Msg m) {
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      if (!mounted || !_scroll.hasClients) return;
      var ctx = m.key.currentContext;
      if (ctx == null) {
        // сообщение ещё не построено (далеко ниже экрана) — подъехать к нему и подождать кадр
        _scroll.jumpTo(_scroll.position.maxScrollExtent);
        await WidgetsBinding.instance.endOfFrame;
        if (!mounted || !_scroll.hasClients) return;
        ctx = m.key.currentContext;
      }
      final box = ctx?.findRenderObject();
      if (ctx == null || !ctx.mounted || box is! RenderBox || !box.hasSize) {
        _toBottom();
        return;
      }
      if (box.size.height < _scroll.position.viewportDimension * 0.75) {
        _toBottom();
        return;
      }
      await Scrollable.ensureVisible(ctx,
          alignment: 0.0, duration: const Duration(milliseconds: 300), curve: Curves.easeOut);
    });
  }
}
