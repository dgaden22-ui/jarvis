import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';

import 'api.dart';
import 'native.dart';
import 'orb.dart';
import 'ui.dart';

/// «Живой разговор» (Gemini Live), 05.12.2026: говорите свободно, Джарвис отвечает живым голосом, его можно перебить.
/// Звук идёт через ваш сервер-посредник (jarvis.example.com) — VPN на телефоне не нужен и не мешает.
/// Дела (клиника, календарь, сообщения, звонки…) Gemini передаёт Джарвису на компьютер, действия [[phone: …]]
/// выполняются здесь, на телефоне.
class LiveScreen extends StatefulWidget {
  const LiveScreen({super.key});
  @override
  State<LiveScreen> createState() => _LiveScreenState();
}

class _LiveScreenState extends State<LiveScreen> {
  static const _ch = MethodChannel('jarvis/native');
  static const _mic = EventChannel('jarvis/live_mic');

  WebSocket? _ws;
  StreamSubscription? _micSub, _wsSub;
  Timer? _tick;
  OrbMode _mode = OrbMode.thinking;
  String _status = 'Подключаюсь…';
  String _you = '', _him = '', _tool = '', _screen = '';
  bool _micOn = true, _closing = false, _ready = false;
  DateTime _lastAudio = DateTime(2000);

  final _input = TextEditingController();
  bool _typed = false; // последний вопрос напечатан: расшифровки голоса для него не будет

  // Камера: посредник принимает кадры JPEG, Gemini смотрит по одному кадру в секунду — чаще слать незачем.
  static const _shotEvery = Duration(milliseconds: 1500), _maxShot = 420000; // байт; в base64 это 560 тысяч знаков
  bool _canSee = false; // посредник новой версии
  CameraController? _cam;
  bool _camBusy = false, _front = false, _shooting = false;
  Timer? _shotTimer;

  // Громкость для шара: голос Джарвиса — по кусочкам звука в момент, когда они реально звучат; ваш — по микрофону.
  final _voice = ValueNotifier<double>(0);
  final List<(int, double)> _frames = []; // (когда прозвучит, мс от эпохи; громкость 0..1)
  int _playEnd = 0; // когда закончится уже принятый звук
  double _micLvl = 0;
  Timer? _vTick;
  static const _outRate = 24000, _lag = 120; // Gemini отдаёт 24 кГц; задержка воспроизведения на телефоне ~0,1 с

  static double _rms(Uint8List b, int from, int to) {
    final bd = ByteData.sublistView(b);
    var sum = 0.0;
    var n = 0;
    for (var i = from; i + 1 < to; i += 2) {
      final x = bd.getInt16(i, Endian.little).toDouble();
      sum += x * x;
      n++;
    }
    if (n == 0) return 0;
    final rms = math.sqrt(sum / n);
    final db = 20 * math.log(rms / 32768 + 1e-9) / math.ln10;
    final v = ((db + 52) / 40).clamp(0.0, 1.0);
    return math.pow(v, 1.4).toDouble();
  }

  void _queueAudio(Uint8List pcm) {
    final now = DateTime.now().millisecondsSinceEpoch;
    var t = math.max(now + _lag, _playEnd);
    const frame = _outRate * 2 * 40 ~/ 1000; // 40 мс
    for (var i = 0; i < pcm.length; i += frame) {
      _frames.add((t, _rms(pcm, i, math.min(i + frame, pcm.length))));
      t += 40 * math.min(frame, pcm.length - i) ~/ frame;
    }
    _playEnd = t;
  }

  void _voiceTick() {
    final now = DateTime.now().millisecondsSinceEpoch;
    double? v;
    while (_frames.isNotEmpty && _frames.first.$1 <= now) {
      v = _frames.removeAt(0).$2;
    }
    if (now < _playEnd) {
      if (v != null) _voice.value = v;
    } else {
      _voice.value = _micOn ? _micLvl : 0;
    }
  }

  @override
  void initState() {
    super.initState();
    appVisible.addListener(_hidden);
    _input.addListener(() => setState(() {}));
    _start();
  }

  Future<void> _start() async {
    if (!await Permission.microphone.request().isGranted) {
      _fail('Нужно разрешение на микрофон');
      return;
    }
    if (!api.paired) {
      _fail('Приложение не привязано к Джарвису');
      return;
    }
    final url = '${api.base.replaceFirst('https://', 'wss://').replaceFirst('http://', 'ws://')}/live';
    // Первое соединение после запуска приложения иногда попадает не туда (сертификат «не того» сервера),
    // а повторное проходит — поэтому до трёх попыток с короткой паузой и новым соединением.
    Object? last;
    for (var i = 0; i < 3 && _ws == null && mounted; i++) {
      try {
        final c = HttpClient()..connectionTimeout = const Duration(seconds: 8);
        _ws = await WebSocket.connect(url, headers: {'Authorization': 'Bearer ${api.token}'}, customClient: c)
            .timeout(const Duration(seconds: 15));
      } catch (e) {
        last = e;
        await Future.delayed(Duration(milliseconds: 600 * (i + 1)));
      }
    }
    if (_ws == null) {
      _fail('Нет связи с сервером: $last');
      return;
    }
    _ws!.pingInterval = const Duration(seconds: 20);
    _wsSub = _ws!.listen(_onMsg, onDone: () {
      if (!_closing) _fail('Разговор завершён');
    }, onError: (e) {
      if (!_closing) _fail('Связь оборвалась: $e');
    });
  }

  Future<void> _begin() async {
    final ok = await _ch.invokeMethod<bool>('live.start') ?? false;
    if (!ok) {
      _fail('Микрофон занят другим приложением');
      return;
    }
    _micSub = _mic.receiveBroadcastStream().listen((d) {
      if (_micOn && d is Uint8List) {
        _ws?.add(d);
        _micLvl = _micLvl * 0.4 + _rms(d, 0, d.length) * 0.6;
      }
    });
    _vTick = Timer.periodic(const Duration(milliseconds: 30), (_) => _voiceTick());
    _tick = Timer.periodic(const Duration(milliseconds: 200), (_) => _paint());
    setState(() {
      _ready = true;
      _mode = OrbMode.listening;
      _status = 'Говорите — можно перебивать';
    });
  }

  void _paint() {
    if (!mounted || !_ready) return;
    final speaking = DateTime.now().millisecondsSinceEpoch < _playEnd ||
        DateTime.now().difference(_lastAudio).inMilliseconds < 450;
    final m = _tool.isNotEmpty ? OrbMode.thinking : (speaking ? OrbMode.speaking : OrbMode.listening);
    if (m != _mode) setState(() => _mode = m);
  }

  void _onMsg(dynamic data) {
    if (data is List<int>) {
      _lastAudio = DateTime.now();
      final pcm = Uint8List.fromList(data);
      _queueAudio(pcm);
      _ch.invokeMethod('live.play', {'pcm': pcm});
      return;
    }
    Map m;
    try {
      m = jsonDecode('$data') as Map;
    } catch (_) {
      return;
    }
    switch (m['type']) {
      case 'ready':
        _canSee = m['video'] == true;
        _begin();
      case 'you':
        setState(() {
          if (_typed || (_him.isNotEmpty && _youDone)) {
            _you = '';
            _him = '';
            _screen = '';
          }
          _typed = false;
          _youDone = false;
          _you += '${m['text']}';
        });
      case 'him':
        setState(() {
          _youDone = true;
          _him += '${m['text']}';
        });
      case 'interrupted':
        _ch.invokeMethod('live.flush');
        _lastAudio = DateTime(2000);
        _frames.clear();
        _playEnd = 0;
      case 'turn':
        _youDone = true;
        if (RegExp(r'^\s*(пока|до свидания|отбой)', caseSensitive: false).hasMatch(_you)) {
          Future.delayed(const Duration(seconds: 3), _close);
        }
      case 'tool':
        setState(() => _tool = '${m['command'] ?? ''}');
      case 'tool_done':
        setState(() {
          _tool = '';
          final s = '${m['screen'] ?? ''}'.trim();
          if (s.isNotEmpty) _screen = s;
        });
        final acts = (m['phone'] as List? ?? []);
        if (acts.isNotEmpty) _runPhone(acts);
      case 'error':
        setState(() => _status = '${m['text'] ?? 'Ошибка'}');
      case 'bye':
        if (!_closing) _fail(_status.startsWith('Говорите') ? 'Разговор завершён' : _status);
    }
  }

  bool _youDone = false;

  /// Напечатать вместо того, чтобы говорить: в шумном месте или когда рядом люди.
  void _sendText() {
    final t = _input.text.trim();
    if (t.isEmpty || !_ready || _ws == null) return;
    _ws!.add(jsonEncode({'type': 'text', 'text': t}));
    _ch.invokeMethod('live.flush'); // договаривать прошлый ответ незачем
    _frames.clear();
    _playEnd = 0;
    _input.clear();
    setState(() {
      _you = t;
      _him = '';
      _screen = '';
      _youDone = true;
      _typed = true;
    });
  }

  Future<void> _camera(bool on, {bool? front}) async {
    if (_camBusy) return;
    setState(() => _camBusy = true);
    try {
      _shotTimer?.cancel();
      final old = _cam;
      if (old != null) {
        setState(() => _cam = null); // сначала убираем картинку, потом закрываем камеру
        await old.dispose();
      }
      if (!on) return;
      if (!await Permission.camera.request().isGranted) {
        if (mounted) toast(context, 'Нужно разрешение на камеру');
        return;
      }
      final all = await availableCameras();
      if (all.isEmpty) throw 'на телефоне нет камеры';
      _front = front ?? false;
      final want = _front ? CameraLensDirection.front : CameraLensDirection.back;
      final c = CameraController(all.firstWhere((x) => x.lensDirection == want, orElse: () => all.first),
          ResolutionPreset.medium,
          enableAudio: false, // микрофон занят самим разговором
          imageFormatGroup: ImageFormatGroup.jpeg);
      try {
        await c.initialize();
        await c.setFlashMode(FlashMode.off);
      } catch (_) {
        await c.dispose();
        rethrow;
      }
      if (!mounted || !_ready || !appVisible.value) {
        await c.dispose(); // пока включалась, разговор кончился или приложение свернули
        return;
      }
      setState(() => _cam = c);
      _shotTimer = Timer.periodic(_shotEvery, (_) => _shot());
    } catch (e) {
      if (mounted) toast(context, 'Камера не включилась: ${e is CameraException ? e.description ?? e.code : e}');
    } finally {
      _camBusy = false;
      if (mounted) setState(() {});
    }
  }

  Future<void> _shot() async {
    final c = _cam;
    if (c == null || _shooting || _camBusy) return;
    _shooting = true;
    File? f;
    try {
      f = File((await c.takePicture()).path);
      final b = await f.readAsBytes();
      if (_cam == c && _ready && b.length <= _maxShot) {
        _ws?.add(jsonEncode({'type': 'image', 'data': base64Encode(b)}));
      }
    } catch (_) {
      // один кадр не получился — будет следующий
    } finally {
      _shooting = false;
      try {
        await f?.delete();
      } catch (_) {}
    }
  }

  // свернули приложение — камеру отпускаем: снимать незаметно нельзя, да и Android её отнимет
  void _hidden() {
    if (!appVisible.value && _cam != null) _camera(false);
  }

  /// Действия [[phone: …]] из ответа Джарвиса. Звонок — сначала освобождаем микрофон (разговор заканчивается),
  /// иначе Android не даст звонку звук. Что не получилось — говорим Gemini, чтобы он не уверял, что всё сделано.
  Future<void> _runPhone(List acts) async {
    final calling = acts.any((a) => const {'call', 'callback', 'answer'}.contains('${(a as Map)['action']}'));
    if (calling) {
      await Future.delayed(const Duration(milliseconds: 1500)); // даём Gemini договорить «звоню»
      await _shutdown();
    }
    final (shown, results) = await native.runAll(acts);
    final bad = shown.where((x) => x.startsWith('⚠️')).map((x) => x.substring(2).trim()).toList();
    if (calling) {
      if (bad.isNotEmpty && mounted) {
        setState(() => _status = 'Не получилось: ${bad.join('; ')}');
      } else if (mounted) {
        Navigator.of(context).maybePop();
      }
      return;
    }
    final info = [...bad.map((x) => 'Не получилось: $x'), ...results];
    if (info.isNotEmpty && _ws != null) {
      _ws!.add(jsonEncode({'type': 'text', 'text': '[Ответ телефона] ${info.join('\n')}'}));
    }
  }

  void _fail(String why) {
    if (!mounted) return;
    setState(() {
      _status = why;
      _mode = OrbMode.idle;
      _ready = false;
    });
    _shutdown();
  }

  Future<void> _shutdown() async {
    _closing = true;
    _shotTimer?.cancel();
    final cam = _cam;
    _cam = null;
    try {
      await cam?.dispose();
    } catch (_) {}
    _tick?.cancel();
    _vTick?.cancel();
    _voice.value = 0;
    await _micSub?.cancel();
    _micSub = null;
    try {
      await _ch.invokeMethod('live.stop');
    } catch (_) {}
    try {
      _ws?.add(jsonEncode({'type': 'stop'}));
      await _ws?.close();
    } catch (_) {}
    await _wsSub?.cancel();
    _ws = null;
  }

  Future<void> _close() async {
    await _shutdown();
    if (mounted) Navigator.of(context).maybePop();
  }

  @override
  void dispose() {
    appVisible.removeListener(_hidden);
    _input.dispose();
    _shutdown();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final cam = _cam;
    final typing = MediaQuery.of(context).viewInsets.bottom > 0; // открыта клавиатура — места мало
    return Scaffold(
      backgroundColor: kBg,
      appBar: AppBar(title: const Text('Живой разговор'), backgroundColor: kBg),
      body: SafeArea(
        child: Column(children: [
          const SizedBox(height: 12),
          if (cam != null && cam.value.isInitialized)
            SizedBox(
              height: typing ? 140 : 300,
              child: Stack(alignment: Alignment.bottomRight, children: [
                Center(
                    child: ClipRRect(borderRadius: BorderRadius.circular(20), child: CameraPreview(cam))),
                Padding(
                  padding: const EdgeInsets.only(right: 12),
                  child: JarvisOrb(mode: _mode, size: 72, voice: _voice),
                ),
              ]),
            )
          else
            Center(child: JarvisOrb(mode: _mode, size: typing ? 96 : 240, voice: _ready ? _voice : null)),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 6),
            child: Text(_tool.isNotEmpty ? 'Джарвис: $_tool' : _status,
                textAlign: TextAlign.center, style: const TextStyle(color: kMuted, fontSize: 14)),
          ),
          Expanded(
            child: ListView(padding: const EdgeInsets.symmetric(horizontal: 18), children: [
              if (_you.isNotEmpty)
                Align(
                  alignment: Alignment.centerRight,
                  child: Text(_you.trim(), textAlign: TextAlign.right, style: const TextStyle(color: kMuted, fontSize: 16)),
                ),
              if (_him.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 10),
                  child: Text(_him.trim(), style: const TextStyle(fontSize: 19, height: 1.35)),
                ),
              if (_screen.isNotEmpty)
                Container(
                  margin: const EdgeInsets.only(top: 14),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(color: kPanel, borderRadius: BorderRadius.circular(12)),
                  child: SelectableText(_screen, style: const TextStyle(fontSize: 14, height: 1.35)),
                ),
            ]),
          ),
          Container(
            margin: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            decoration: BoxDecoration(
                color: kPanel, borderRadius: BorderRadius.circular(26), border: Border.all(color: kLine)),
            child: Row(children: [
              const SizedBox(width: 18),
              Expanded(
                child: TextField(
                  controller: _input,
                  enabled: _ready,
                  minLines: 1,
                  maxLines: 3,
                  maxLength: 2000,
                  textCapitalization: TextCapitalization.sentences,
                  decoration: const InputDecoration(
                      hintText: 'Можно и написать',
                      hintStyle: TextStyle(color: kMuted),
                      counterText: '',
                      filled: false,
                      isDense: true,
                      contentPadding: EdgeInsets.symmetric(vertical: 14)),
                ),
              ),
              IconButton(
                  tooltip: 'Отправить',
                  onPressed: _ready && _input.text.trim().isNotEmpty ? _sendText : null,
                  icon: const Icon(Icons.arrow_upward, color: kAccent)),
            ]),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 8, 20, 18),
            child: Row(mainAxisAlignment: MainAxisAlignment.spaceEvenly, children: [
              IconButton.filledTonal(
                iconSize: 30,
                tooltip: _micOn ? 'Выключить микрофон' : 'Включить микрофон',
                onPressed: _ready ? () => setState(() => _micOn = !_micOn) : null,
                icon: Icon(_micOn ? Icons.mic : Icons.mic_off, color: _micOn ? kAccent : kWarn),
              ),
              if (_canSee)
                IconButton.filledTonal(
                  iconSize: 30,
                  tooltip: cam == null ? 'Показать через камеру' : 'Выключить камеру',
                  onPressed: _ready && !_camBusy ? () => _camera(cam == null) : null,
                  icon: Icon(cam == null ? Icons.videocam_off_outlined : Icons.videocam,
                      color: cam == null ? kMuted : kAccent),
                ),
              if (cam != null)
                IconButton.filledTonal(
                  iconSize: 30,
                  tooltip: 'Другая камера',
                  onPressed: _ready && !_camBusy ? () => _camera(true, front: !_front) : null,
                  icon: const Icon(Icons.cameraswitch_outlined),
                ),
              FilledButton.icon(
                style: FilledButton.styleFrom(backgroundColor: kBad, padding: const EdgeInsets.symmetric(horizontal: 26, vertical: 14)),
                onPressed: _close,
                icon: const Icon(Icons.call_end),
                label: const Text('Завершить'),
              ),
            ]),
          ),
        ]),
      ),
    );
  }
}
