import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';

/// Ошибка, которую можно показать пользователю как есть.
class ApiError implements Exception {
  final String message;
  final int status;
  ApiError(this.message, [this.status = 0]);
  @override
  String toString() => message;
}

/// Общая фраза «нет связи». Когда все повторы не помогли, её заменяет точная причина (Api.whyNoLink).
const kNoLink = 'Нет связи с сервером Джарвиса — проверьте интернет или VPN на телефоне';

/// Связь с Джарвисом через посредника на сервере (jarvis.example.com).
class Api {
  static const _storage = FlutterSecureStorage(
    aOptions: AndroidOptions(encryptedSharedPreferences: true),
  );

  String base = '';
  String token = '';

  /// Одно постоянное соединение с сервером вместо нового на каждый запрос (j66): по журналу связь рвётся
  /// именно при установке защищённого соединения, а так их в разы меньше.
  ///
  /// j71: при сбое раньше вызывался IOClient.close() — это закрывает соединение ПРИНУДИТЕЛЬНО и обрывает все
  /// остальные запросы, которые в этот момент шли (чат опрашивает ПК раз в 7 с, уведомления, «Ещё»…). Они падали,
  /// тоже пересоздавали соединение и обрывали уже новые запросы — отсюда «нет связи» на 10+ секунд при открытии.
  /// Теперь: старое соединение закрывается мягко (идущие запросы доживают), сбрасывает его только тот запрос,
  /// который на нём и упал, а после сворачивания приложения соединение заводится заново заранее.
  HttpClient? _hc;
  http.Client? _client;
  int _gen = 0;

  (http.Client, int) _take() {
    if (_client == null) {
      _hc = HttpClient()
        ..connectionTimeout = const Duration(seconds: 8)
        ..idleTimeout = const Duration(seconds: 25) // дольше простаивать — Android/сеть по пути тихо рвут сокет
        ..maxConnectionsPerHost = 6;
      _client = IOClient(_hc!);
    }
    return (_client!, _gen);
  }

  void _resetClient([int? gen]) {
    if (gen != null && gen != _gen) return; // соединение уже заменили — не трогаем новое
    final old = _hc;
    _hc = null;
    _client = null;
    _gen++;
    try {
      old?.close(); // мягко: новые запросы не принимает, начатые доживают
    } catch (_) {}
  }

  /// Вернулись в приложение после паузы — старые сокеты могли умереть, а запрос по мёртвому сокету висит до таймаута.
  void freshConnection() => _resetClient();

  /// Когда в последний раз сервер и Джарвис ответили. Любой удачный вызов — значит, связь есть.
  DateTime lastOk = DateTime(2000);
  bool get recentlyOk => DateTime.now().difference(lastOk).inSeconds < 45;

  final _rnd = Random();
  String newRid() =>
      '${DateTime.now().microsecondsSinceEpoch.toRadixString(36)}${_rnd.nextInt(1 << 30).toRadixString(36)}';

  /// Запрос не дошёл из-за связи (сеть телефона, посредник или выключенный компьютер), а не из-за ошибки
  /// в самой команде. Такой вопрос можно отложить и отправить, когда связь вернётся.
  static bool offline(Object e) =>
      e is ApiError && ((e.status == 0 && !e.message.startsWith('Джарвис долго')) || e.status == 503);

  /// Почему нет связи: нет интернета на телефоне, недоступен сервер-посредник или связь просто мигнула.
  /// (Выключенный компьютер посредник называет сам, ошибкой 503.)
  Future<String> whyNoLink() async {
    Future<bool> reach(String host, int port) async {
      try {
        final s = await Socket.connect(host, port, timeout: const Duration(seconds: 3));
        s.destroy();
        return true;
      } catch (_) {
        return false;
      }
    }

    final net = (await Future.wait([reach('77.88.8.8', 53), reach('1.1.1.1', 53)])).contains(true);
    if (!net) return 'Нет интернета на телефоне — проверьте Wi-Fi или мобильную сеть';
    final u = Uri.tryParse(base);
    if (u != null && u.host.isNotEmpty && !await reach(u.host, u.hasPort ? u.port : (u.scheme == 'http' ? 80 : 443))) {
      return 'Интернет есть, но сервер Джарвиса недоступен — попробуйте включить или выключить VPN';
    }
    return 'Связь с сервером Джарвиса прерывается — повторите через несколько секунд';
  }

  Future<ApiError> _explain(ApiError e) async =>
      e.status == 0 && e.message == kNoLink ? ApiError(await whyNoLink()) : e;

  /// Быстрая проверка без повторов: посредник отвечает и компьютер на связи.
  Future<bool> reachable() async {
    try {
      final r = await _get('/api/status', timeout: const Duration(seconds: 6));
      return r is Map && r['jarvis_online'] == true;
    } catch (_) {
      return false;
    }
  }

  bool get paired => base.isNotEmpty && token.isNotEmpty;

  Future<void> load() async {
    base = await _storage.read(key: 'base') ?? '';
    token = await _storage.read(key: 'token') ?? '';
  }

  Future<void> _save() async {
    await _storage.write(key: 'base', value: base);
    await _storage.write(key: 'token', value: token);
  }

  Future<void> forget() async {
    base = '';
    token = '';
    await _storage.deleteAll();
  }

  Map<String, String> get _headers => {
        'Content-Type': 'application/json; charset=utf-8',
        'Authorization': 'Bearer $token',
      };

  static String normalizeUrl(String url) {
    var u = url.trim();
    if (u.isEmpty) return u;
    if (!u.startsWith('http://') && !u.startsWith('https://')) u = 'https://$u';
    while (u.endsWith('/')) {
      u = u.substring(0, u.length - 1);
    }
    return u;
  }

  dynamic _decode(http.Response r) {
    dynamic body;
    try {
      body = jsonDecode(utf8.decode(r.bodyBytes));
    } catch (_) {
      body = null;
    }
    if (r.statusCode >= 400) {
      final msg = (body is Map && body['error'] != null) ? '${body['error']}' : 'Ошибка сервера (${r.statusCode})';
      if (r.statusCode == 401) {
        throw ApiError('Телефон отвязан от Джарвиса — привяжите заново', 401);
      }
      throw ApiError(msg, r.statusCode);
    }
    return body;
  }

  Future<dynamic> _get(String path, {Duration timeout = const Duration(seconds: 20)}) async {
    final (c, g) = _take();
    try {
      final r = await c.get(Uri.parse('$base$path'), headers: _headers).timeout(timeout);
      return _decode(r);
    } on ApiError {
      rethrow;
    } catch (e) {
      _resetClient(g);
      throw ApiError(kNoLink);
    }
  }

  Future<dynamic> _post(String path, Map<String, dynamic> body,
      {Duration timeout = const Duration(seconds: 30), bool auth = true}) async {
    final (c, g) = _take();
    try {
      final r = await c
          .post(Uri.parse('$base$path'),
              headers: auth ? _headers : {'Content-Type': 'application/json; charset=utf-8'},
              body: jsonEncode(body))
          .timeout(timeout);
      return _decode(r);
    } on ApiError {
      rethrow;
    } catch (e) {
      // ответ на долгую команду (отчёт, агент) может просто долго считаться — это не повод рвать соединение
      if (!(e is TimeoutException && timeout.inSeconds > 30)) _resetClient(g);
      throw ApiError(e is TimeoutException || e.toString().contains('Timeout')
          ? 'Джарвис долго не отвечает'
          : kNoLink);
    }
  }

  /// Привязка: одноразовый код из QR-кода в окне Джарвиса → постоянный ключ телефона.
  Future<void> pair(String url, String code, String deviceName) async {
    base = normalizeUrl(url);
    final r = await _post('/api/pair', {'code': code.trim().toUpperCase(), 'name': deviceName}, auth: false);
    token = '${r['token']}';
    await _save();
  }

  /// Состояние связи. Раньше — одна попытка: первый запрос после запуска/возврата в приложение часто падал
  /// на установке соединения, и «Ещё» показывала «Нет связи», пока не обновишь вручную. Теперь сам повторяет.
  Future<Map<String, dynamic>> status() async {
    const waits = [1, 2, 3];
    for (var i = 0;; i++) {
      try {
        // обычно ответ за 1–2 с; если 7 с тишина — соединение мёртвое, быстрее открыть новое, чем ждать
        final r = Map<String, dynamic>.from(await _get('/api/status', timeout: const Duration(seconds: 7)));
        if (r['jarvis_online'] == true) lastOk = DateTime.now();
        return r;
      } on ApiError catch (e) {
        final retry = e.status == 0 || e.status == 502 || e.status == 503 || e.status == 504;
        if (!retry) rethrow;
        if (i >= waits.length) throw await _explain(e);
        await Future.delayed(Duration(seconds: waits[i]));
      }
    }
  }

  /// Команды, которые только читают: их можно спокойно повторить, если связь мигнула.
  static const _readOnly = {
    'ping', 'today', 'dashboard', 'brain', 'clinic_day', 'clinic_stats', 'doctors', 'diary_day', 'diary_templates',
    'diary_open', 'browser_state', 'browser_shot', 'browser_bookmarks', 'browser_history', 'camera_state',
    'camera_shot', 'agent_status', 'chats_list', 'chat_open', 'chat_since', 'chat_current', 'ccam_config',
    'ccam_grid', 'ccam_frame', 'fin_summary', 'fin_dups', 'watch_list', 'watch_shot', 'memory_list',
    'agent_live', 'agent_threads', 'agent_thread', 'agent_thread_file', 'file_thumb', 'file_get', 'ask_parts', 'morning',
  };

  /// Команда Джарвису. Долгие (1С, отчёты) — с большим таймаутом.
  /// Если связь компьютера с сервером на секунды пропала («Джарвис не в сети»), запрос тихо повторяется —
  /// раньше в «Клинике» приходилось много раз жать «Повторить».
  ///
  /// j66: у каждого запроса свой номер (_rid). Если связь оборвалась, телефон тихо шлёт тот же запрос ещё раз,
  /// а Джарвис на компьютере по номеру понимает, что это повтор: не выполняет второй раз (сообщение в чат
  /// не уйдёт дважды), а отдаёт ответ первого. Поэтому повторять можно любые команды, не только «читающие».
  /// [rid] — свой номер запроса: отложенный вопрос уходит повторно с тем же номером.
  Future<dynamic> call(String method, [Map<String, dynamic>? params, int seconds = 200, String? rid]) async {
    final safe = _readOnly.contains(method);
    final body = {
      'method': method,
      'params': {...?params, '_rid': rid ?? newRid()},
    };
    const waits = [1, 2, 3, 5, 8];
    for (var i = 0;; i++) {
      try {
        final r = await _post('/api/call', body, timeout: Duration(seconds: seconds));
        lastOk = DateTime.now();
        return r['result'];
      } on ApiError catch (e) {
        // 503 — посредник не передал запрос (Джарвис переподключается); 0 — сеть телефона (обрыв, рукопожатие):
        // повторяем всё. 502/504 — только читающие команды. «Долго не отвечает» — не повторяем.
        final net = e.status == 0 && !e.message.startsWith('Джарвис долго');
        final offline = e.status == 503;
        final flaky = safe && (e.status == 502 || e.status == 504);
        final retry = net || offline || flaky;
        if (!retry) rethrow;
        if (i >= (flaky ? 2 : waits.length)) throw await _explain(e);
        await Future.delayed(Duration(seconds: waits[i]));
      }
    }
  }

  Future<void> sendPushToken(String fcm) async {
    await _post('/api/push_token', {'token': fcm});
  }

  Future<List<Map<String, dynamic>>> notifications(int after) async {
    final r = await _get('/api/notifications?after=$after');
    return [for (final x in (r['items'] as List? ?? [])) Map<String, dynamic>.from(x)];
  }

  Future<void> unpair() async {
    try {
      await _post('/api/unpair', {});
    } catch (_) {}
    await forget();
  }
}

Api api = Api(); // не final: в проверках (app/test) подставляется свой
