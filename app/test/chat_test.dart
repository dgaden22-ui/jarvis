import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:jarvis_app/agent_live.dart';
import 'package:jarvis_app/agent_policy.dart';
import 'package:jarvis_app/agent_threads.dart';
import 'package:jarvis_app/api.dart';
import 'package:jarvis_app/lock.dart';
import 'package:jarvis_app/main.dart';
import 'package:jarvis_app/morning_card.dart';
import 'package:jarvis_app/native.dart';
import 'package:jarvis_app/ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Джарвис для проверок: вопросы ждут, пока тест не ответит сам.
class FakeApi extends Api {
  final asked = <String>[];
  final answers = <Completer<dynamic>>[];
  final chat = <Map<String, dynamic>>[]; // что «записано» в чате на компьютере
  Map<String, dynamic> live = {'running': false};
  String? settingsError;
  String partial = ''; // что компьютер уже написал, пока ответ не готов
  Map<String, dynamic> extra = {}; // что ещё лежит в итоге ответа
  final calls = <(String, Map<String, dynamic>)>[];
  List<Map<String, dynamic>> of(String method) => [for (final c in calls) if (c.$1 == method) c.$2];
  Map<String, dynamic> morning = {'failed': [], 'agent': {'asks': [], 'unread': []}};
  final policy = <String, dynamic>{
    'saved': false, 'own': '',
    'modes': [{'id': 'do', 'title': 'Делать самому'}, {'id': 'ask', 'title': 'Спросить меня'}, {'id': 'me', 'title': 'Оставить мне'}],
    'kinds': [
      {'id': 'install', 'title': 'Установка программ', 'about': 'Новые программы и обновления на компьютере', 'allowed': ['do', 'ask', 'me'], 'value': 'ask'},
      {'id': 'send', 'title': 'Сообщения и публикации', 'about': 'Писать людям и публиковать от вашего имени', 'allowed': ['ask', 'me'], 'value': 'ask'},
      {'id': 'money', 'title': 'Деньги', 'about': 'Покупки, оплаты, подписки', 'allowed': ['ask', 'me'], 'value': 'me'},
    ],
  };
  final replies = <String>[];
  final threads = <Map<String, dynamic>>[
    {'id': 7, 'title': 'Отчёт по расходам за ноябрь', 'state': 'running', 'updated': 1797964300.0, 'unread': false, 'files': 0, 'last': 'Разношу по категориям', 'ask': true},
    {'id': 6, 'title': 'Презентация для врачей', 'state': 'done', 'updated': 1797960000.0, 'unread': true, 'files': 2, 'last': 'Готово: 12 слайдов', 'ask': false},
    {'id': 5, 'title': 'Проверить место на диске C', 'state': 'interrupted', 'updated': 1797860000.0, 'unread': false, 'files': 0, 'last': 'Джарвис перезапустился', 'ask': false},
  ];
  final thread = <String, dynamic>{
    'id': 7, 'title': 'Отчёт по расходам за ноябрь', 'state': 'running', 'updated': 1797964300.0, 'hears': true,
    'msgs': [
      {'n': 1, 'who': 'user', 'text': 'Собери отчёт по расходам за ноябрь', 't': 1797964000.0},
      {'n': 2, 'who': 'agent', 'text': 'Собрал **128 операций**.\n\n- аренда\n- зарплата', 't': 1797964100.0},
      {'n': 3, 'who': 'file', 'text': 'Черновик', 't': 1797964200.0, 'files': [1]},
      {'n': 4, 'who': 'note', 'text': 'Вы вернули файл к прошлой версии', 't': 1797964250.0},
    ],
    'files': [{'n': 1, 'name': 'Расходы ноябрь.xlsx', 'size': 48200, 't': 1797964200.0}],
    'job': {'id': 'j1', 'status': 'running', 'ok': true, 'elapsed': 95, 'plan': [
      {'text': 'Собрать расходы', 'status': 'completed'}, {'text': 'Разнести по категориям', 'status': 'in_progress'}], 'children': []},
    'question': {'question': 'Аренду считать одним платежом?', 'options': ['Одним', 'Двумя'], 'rec': 1},
  };
  final saved = <Map<String, dynamic>>[];
  final settings = <String, dynamic>{
    'scheme': 'parts', 'engine': 'claude_sub', 'model': 'opus', 'models': ['auto', 'sonnet', 'opus'], 'busy': true,
    'schemes': [
      for (final x in const [['auto', 'Авто'], ['single', 'Один'], ['review', 'С проверкой'], ['plan', 'План + исполнение'], ['parts', 'По частям'], ['variants', 'Два варианта']])
        {'id': x[0], 'title': x[1]},
    ],
    'engines': [
      {'id': 'claude_sub', 'title': 'Claude (подписка)', 'ready': true, 'models': true},
      {'id': 'chatgpt_sub', 'title': 'ChatGPT (подписка)', 'ready': true, 'models': false},
      {'id': 'gemini', 'title': 'Gemini', 'ready': false, 'models': false},
    ],
    'choices': [
      {'id': 'claude_sub:opus', 'title': 'Claude Opus · подписка', 'ready': true},
      {'id': 'claude_sub:sonnet', 'title': 'Claude Sonnet · подписка', 'ready': true},
      {'id': 'gemini', 'title': 'Gemini', 'ready': false},
    ],
    'roles': [
      {'scheme': 'review', 'id': 'doer', 'title': 'Исполнитель', 'value': 'claude_sub:opus'},
      {'scheme': 'parts', 'id': 'lead', 'title': 'Бригадир', 'value': 'claude_sub:opus'},
      {'scheme': 'parts', 'id': 'workers', 'title': 'Работники', 'value': 'claude_sub:sonnet'},
    ],
  };

  @override
  bool get paired => true;

  void reply(String text) {
    chat.add({'me': true, 'text': asked[asked.length - 1]});
    chat.add({'me': false, 'text': text});
    answers.last.complete({'reply': text});
  }

  @override
  Future<bool> reachable() async => false;

  @override
  Future<List<Map<String, dynamic>>> notifications(int after) async => [];

  @override
  Future<Map<String, dynamic>> status() async => {'jarvis_online': true};

  @override
  Future<dynamic> call(String method, [Map<String, dynamic>? params, int seconds = 200, String? rid]) async {
    lastOk = DateTime.now();
    calls.add((method, {...?params}));
    switch (method) {
      case 'chat_new':
        return {'id': 'c1'};
      case 'ask':
        asked.add('${params!['text']}');
        final c = Completer<dynamic>();
        answers.add(c);
        return c.future;
      case 'ask_live':
        asked.add('${params!['text']}');
        answers.add(Completer<dynamic>());
        return {};
      case 'ask_parts':
        final now = answers.last;
        await Future.any([now.future.then((_) {}, onError: (_) {}), Future.delayed(const Duration(milliseconds: 300))]);
        if (!now.isCompleted) return {'parts': [], 'next': 0, 'done': false, 'text': partial};
        final r = await now.future;
        final voice = of('ask_live').last['voice'] == true;
        return {
          'parts': [if (voice) {'text': r['reply'], 'audio': ''}],
          'next': voice ? 1 : 0, 'done': true, 'text': r['reply'],
          'result': {'reply': r['reply'], 'speech': r['reply'], ...extra},
        };
      case 'ask_redo':
        asked.add('${params!['text']}');
        answers.add(Completer<dynamic>());
        return {};
      case 'chat_fork':
        return {'id': 'c2', 'title': 'ветка'};
      case 'chat_open':
        return {'id': params!['id'], 'title': 'Ветка чата', 'messages': [for (final (i, m) in chat.indexed) {...m, 'idx': i}], 'total': chat.length};
      case 'brain':
        return {'pref': 'claude_sub', 'sub_ready': true, 'main': 'claude', 'backups': [{'id': 'gemini', 'title': 'Gemini', 'ready': true}]};
      case 'file_thumb':
        return {'data': pixel, 'w': 1, 'h': 1};
      case 'agent_new':
        return {'thread': 7, 'status': 'running'};
      case 'agent_policy':
        for (final e in ((params?['modes'] as Map?) ?? {}).entries) {
          for (final k in policy['kinds'] as List) {
            if (k['id'] == e.key) k['value'] = e.value;
          }
        }
        if (params?['own'] != null) policy['own'] = params!['own'];
        if (params?.isNotEmpty == true) policy['saved'] = params!['reset'] != true;
        return {...policy};
      case 'morning':
        return {...morning, 'date': isoDate(MorningCard.now())};
      case 'chat_since':
        final after = params!['after'] as int;
        return {
          'total': chat.length,
          'waited': true,
          'messages': [for (var i = after + 1; i < chat.length; i++) {...chat[i], 'idx': i}],
        };
      case 'agent_live':
        return live;
      case 'agent_threads':
        return {'threads': threads};
      case 'agent_thread':
        return thread;
      case 'agent_thread_reply':
        if (settingsError != null) throw ApiError(settingsError!);
        replies.add('${params!['text']}');
        (thread['msgs'] as List).add({'n': 50 + replies.length, 'who': 'user', 'text': replies.last, 't': 1797964400.0});
        return {'status': 'queued', 'why': 'агент занят'};
      case 'agent_thread_retry':
      case 'agent_answer':
        return {'ok': true, 'status': 'running'};
      case 'agent_settings':
        if (settingsError != null) throw ApiError(settingsError!);
        saved.add({...?params});
        for (final k in ['scheme', 'engine', 'model']) {
          if (params?[k] != null) settings[k] = params![k];
        }
        if (params?['role'] != null) {
          for (final r in settings['roles'] as List) {
            if ('${r['scheme']}.${r['id']}' == params!['role']) r['value'] = params['value'];
          }
        }
        return settings;
    }
    return {};
  }
}

/// Картинка в одну точку.
const pixel = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';

late FakeApi fake;

Future<void> open(WidgetTester t, {Widget? home}) async {
  t.view.physicalSize = const Size(1080, 2280);
  t.view.devicePixelRatio = 2.75;
  addTearDown(t.view.reset);
  await t.pumpWidget(MaterialApp(
      debugShowCheckedModeBanner: false, theme: jarvisTheme(), home: home ?? Home(onUnpaired: () {})));
  await settle(t);
}

/// pumpAndSettle не годится: шар и опросы не останавливаются никогда.
Future<void> settle(WidgetTester t, [int n = 6]) async {
  for (var i = 0; i < n; i++) {
    await t.pump(const Duration(milliseconds: 120));
  }
}

Future<void> close(WidgetTester t) async {
  await t.pumpWidget(const SizedBox());
  await t.pump(const Duration(seconds: 90));
}

Future<void> type(WidgetTester t, String s) async {
  await t.enterText(find.byType(TextField), s);
  await t.pump();
  await t.tap(find.byIcon(Icons.arrow_upward));
  await settle(t);
}

double y(WidgetTester t, String s) => t.getTopLeft(find.textContaining(s, findRichText: true).last).dy;

final shots = Platform.environment['SHOTS'];
Future<void> shot(WidgetTester t, String name) async {
  if (shots == null) return;
  await expectLater(find.byType(MaterialApp), matchesGoldenFile('$shots/$name.png'));
}

void main() {
  setUpAll(() async {
    final dir = Platform.environment['FONTS'];
    if (dir == null) return;
    final r = FontLoader('Roboto');
    for (final f in ['Regular', 'Medium', 'Bold']) {
      r.addFont(File('$dir/Roboto-$f.ttf').readAsBytes().then((b) => ByteData.sublistView(b)));
    }
    await r.load();
    await (FontLoader('MaterialIcons')
          ..addFont(File('$dir/MaterialIcons-Regular.otf').readAsBytes().then((b) => ByteData.sublistView(b))))
        .load();
  });

  setUp(() {
    SharedPreferences.setMockInitialValues({'speak': false});
    api = fake = FakeApi();
    agentLive.show({});
    MorningCard.now = () => DateTime(2026, 12, 22, 15);
    native.thread.value = null;
    mainTab.value = 0;
    final m = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    for (final n in ['jarvis/native', 'xyz.luan/audioplayers', 'xyz.luan/audioplayers.global', 'xyz.luan/audioplayers.global/events', 'flutter_tts']) {
      m.setMockMethodCallHandler(MethodChannel(n), (_) async => null);
    }
    // у каждого плеера свой канал событий со случайным именем — заранее его не назвать
    m.allMessagesHandler = (channel, handler, message) async => channel.startsWith('xyz.luan/audioplayers/events/')
        ? const StandardMethodCodec().encodeSuccessEnvelope(null)
        : await handler?.call(message);
    m.setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/path_provider'),
        (_) async => Directory.systemTemp.path);
  });

  testWidgets('пока Джарвис отвечает, можно писать: сообщение уходит следом и по порядку', (t) async {
    await open(t);
    await shot(t, '1-home');
    await type(t, 'первый вопрос');
    expect(fake.asked, ['первый вопрос']);

    await type(t, 'второй вопрос');
    await type(t, 'третий вопрос');
    expect(fake.asked, ['первый вопрос'], reason: 'ждут ответа на первый');
    expect(find.text('Уйдёт после ответа'), findsNWidgets(2));
    await shot(t, '2-queue');

    fake.reply('ответ один');
    await settle(t);
    expect(fake.asked, ['первый вопрос', 'второй вопрос']);
    expect(y(t, 'первый вопрос') < y(t, 'ответ один'), isTrue);
    expect(y(t, 'ответ один') < y(t, 'второй вопрос'), isTrue);
    expect(y(t, 'второй вопрос') < y(t, 'третий вопрос'), isTrue);

    fake.reply('ответ два');
    await settle(t);
    fake.reply('ответ три');
    await settle(t);
    expect(fake.asked.last, 'третий вопрос');
    expect(y(t, 'ответ два') < y(t, 'третий вопрос'), isTrue);
    expect(find.text('Уйдёт после ответа'), findsNothing);
    // опрос чата не должен показать те же сообщения второй раз
    await settle(t, 40);
    expect(find.text('второй вопрос'), findsOneWidget);
    await close(t);
  });

  testWidgets('с озвучкой: новое сообщение не ждёт, пока Джарвис договорит', (t) async {
    SharedPreferences.setMockInitialValues({'speak': true});
    final speech = Completer<Object?>(); // голос «звучит», пока его не перебьют
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(const MethodChannel('flutter_tts'), (c) async {
      if (c.method == 'speak') return speech.future;
      if (c.method == 'stop' && !speech.isCompleted) speech.complete(null);
      return null;
    });
    await open(t);
    await type(t, 'первый вопрос');
    fake.reply('длинный ответ');
    await settle(t);
    expect(find.byTooltip('Замолчать'), findsOneWidget);
    await type(t, 'второй вопрос');
    await settle(t, 12);
    expect(fake.asked, ['первый вопрос', 'второй вопрос']);
    await t.tap(find.byTooltip('Остановить ответ'));
    await settle(t);
    expect(find.byTooltip('Остановить ответ'), findsNothing);
    await close(t);
  });

  testWidgets('ожидающее сообщение можно убрать или вернуть в поле ввода', (t) async {
    await open(t);
    await type(t, 'первый вопрос');
    await type(t, 'лишнее');
    await t.tap(find.byTooltip('Не отправлять'));
    await settle(t);
    expect(find.text('лишнее'), findsNothing);
    await type(t, 'с опечаткой');
    await t.tap(find.text('Изменить'));
    await settle(t);
    expect(t.widget<TextField>(find.byType(TextField)).controller!.text, 'с опечаткой');
    fake.reply('ответ');
    await settle(t);
    expect(fake.asked, ['первый вопрос']);
    await close(t);
  });

  testWidgets('«Стоп» отпускает чат сразу, а поздний ответ приходит без повтора вопроса', (t) async {
    await open(t);
    await type(t, 'долгий вопрос');
    await t.tap(find.byTooltip('Остановить ответ'));
    await settle(t);
    expect(find.byTooltip('Остановить ответ'), findsNothing);
    fake.reply('поздний ответ');
    await settle(t, 40);
    expect(find.textContaining('поздний ответ', findRichText: true), findsOneWidget);
    expect(find.text('долгий вопрос'), findsNWidgets(2), reason: 'пузырь и название чата, без второй копии');
    await type(t, 'а подробнее?');
    expect(fake.asked.last, 'а подробнее?');
    await close(t);
  });

  testWidgets('ошибка показывает кнопку повтора', (t) async {
    await open(t);
    await type(t, 'вопрос');
    fake.answers.last.completeError(ApiError('Джарвис долго не отвечает', 500));
    await settle(t);
    await t.tap(find.text('Отправить ещё раз'));
    await settle(t);
    expect(fake.asked, ['вопрос', 'вопрос']);
    await close(t);
  });

  testWidgets('ответ с разметкой показывается без звёздочек и решёток', (t) async {
    await open(t);
    await type(t, 'Что сегодня в клинике?');
    fake.reply('Сегодня **14 приёмов**, два окна после обеда.\n\n'
        '## По врачам\n- Иванова: 6 приёмов\n- Петров: 8 приёмов\n\n'
        '| Показатель | Сегодня | Вчера |\n|---|---|---|\n| Выручка | 184 000 ₽ | 171 500 ₽ |\n| Новые | 3 | 5 |');
    await settle(t);
    expect(find.textContaining('**', findRichText: true), findsNothing);
    expect(find.textContaining('##', findRichText: true), findsNothing);
    expect(find.byType(Table), findsOneWidget);
    await shot(t, '3-reply');
    await close(t);
  });

  testWidgets('работа агента: этапы, вопрос с вариантами, узкий экран и крупный шрифт', (t) async {
    fake.live = {
      'running': true,
      'job': {
        'id': 'j1', 'title': 'Собери отчёт по расходам за ноябрь и пришли в PDF', 'status': 'running', 'ok': true,
        'engine': 'Claude', 'model': 'opus', 'elapsed': 192,
        'plan': [
          {'text': 'Собрать расходы из 1С и банка', 'status': 'completed'},
          {'text': 'Разнести по категориям', 'status': 'in_progress'},
          {'text': 'Сверстать PDF', 'status': 'pending'},
        ],
        'children': [],
      },
      'queue': [{'text': 'Проверить место на диске C', 't': 5.0}],
    };
    await open(t);
    await type(t, 'Как дела у агента?');
    await agentLive.poll();
    await settle(t);
    expect(find.text('Этап 2 из 3: Разнести по категориям'), findsOneWidget);
    await shot(t, '4-agent');
    await t.tap(find.textContaining('Агент работает', findRichText: true).first);
    await settle(t, 10);
    expect(find.text('Остановить задачу'), findsOneWidget);
    await shot(t, '5-agent-sheet');
    await t.tapAt(const Offset(100, 30));
    await settle(t, 10);

    fake.live = {
      ...fake.live,
      'question': {'question': 'Аренду за ноябрь считать одним платежом или двумя?', 'options': ['Одним', 'Двумя'], 'rec': 1},
    };
    await agentLive.poll();
    await settle(t);
    expect(find.text('Одним (советует)'), findsOneWidget);
    await shot(t, '6-question');
    t.view.physicalSize = const Size(320 * 2, 560 * 2);
    t.view.devicePixelRatio = 2;
    t.platformDispatcher.textScaleFactorTestValue = 1.5;
    addTearDown(t.platformDispatcher.clearTextScaleFactorTestValue);
    await settle(t);
    expect(t.takeException(), isNull);
    await shot(t, '7-small');
    await close(t);
  });

  testWidgets('«Ещё» открывается', (t) async {
    await open(t);
    await t.tap(find.text('Ещё'));
    await settle(t);
    expect(find.text('Уведомления'), findsOneWidget);
    await shot(t, '8-more');
    await close(t);
  });

  testWidgets('«Агент»: модель роли, схема и основной агент сохраняются на компьютере', (t) async {
    await open(t);
    await t.tap(find.text('Ещё'));
    await settle(t);
    await t.tap(find.text('Агент'));
    await settle(t, 10);
    expect(find.text('Бригадир'), findsOneWidget);
    expect(find.text('Исполнитель'), findsNothing);
    await shot(t, '9-agent-settings');
    await t.tap(find.text('Работники'));
    await settle(t, 10);
    await shot(t, '10-agent-role');
    await t.tap(find.text('Gemini')); // не подключён — нажатие ничего не меняет
    await settle(t);
    expect(fake.saved.last, isEmpty);
    await t.tap(find.text('Claude Opus · подписка').last);
    await settle(t, 10);
    expect(fake.saved.last, {'role': 'parts.workers', 'value': 'claude_sub:opus'});
    expect(find.text('Claude Opus · подписка'), findsNWidgets(2));

    await t.tap(find.text('Один'));
    await settle(t);
    expect(fake.saved.last, {'scheme': 'single'});
    expect(find.text('Бригадир'), findsNothing);
    await t.tap(find.text('ChatGPT (подписка)'));
    await settle(t);
    expect(fake.saved.last, {'engine': 'chatgpt_sub'});
    expect(find.text('Sonnet'), findsNothing);

    fake.settingsError = 'этот агент не подключён на компьютере';
    await t.tap(find.text('Claude (подписка)'));
    await settle(t);
    expect(find.text('этот агент не подключён на компьютере'), findsOneWidget);
    expect(find.text('Sonnet'), findsNothing); // отказ — на экране прежний выбор

    fake.settingsError = null;
    t.view.physicalSize = const Size(320 * 2, 560 * 2);
    t.view.devicePixelRatio = 2;
    t.platformDispatcher.textScaleFactorTestValue = 1.5;
    addTearDown(t.platformDispatcher.clearTextScaleFactorTestValue);
    await settle(t);
    expect(t.takeException(), isNull);
    await close(t);
  });

  testWidgets('треды агента: список, переписка, ответ на вопрос, ошибка не теряет текст', (t) async {
    appLock.enabled = false;
    addTearDown(() => appLock.enabled = true);
    await open(t, home: const AgentThreadsScreen());
    expect(find.text('Ждёт вашего ответа'), findsOneWidget);
    expect(find.text('Прервалась, можно продолжить'), findsOneWidget);
    await shot(t, '11-threads');
    await t.tap(find.text('Отчёт по расходам за ноябрь'));
    await settle(t, 10);
    expect(find.textContaining('**', findRichText: true), findsNothing);
    expect(find.text('Расходы ноябрь.xlsx'), findsOneWidget);
    await shot(t, '12-thread');
    await t.tap(find.text('Одним (советует)'));
    await settle(t);
    expect(fake.replies, ['1']);

    fake.settingsError = 'нет связи';
    await type(t, 'Добавь график');
    expect(find.text('Добавь график'), findsOneWidget); // остался в поле ввода
    fake.settingsError = null;
    await t.tap(find.byIcon(Icons.arrow_upward));
    await settle(t);
    expect(fake.replies.last, 'Добавь график');
    expect(t.widget<TextField>(find.byType(TextField)).controller!.text, '');

    t.view.physicalSize = const Size(320 * 2, 560 * 2);
    t.view.devicePixelRatio = 2;
    t.platformDispatcher.textScaleFactorTestValue = 1.5;
    addTearDown(t.platformDispatcher.clearTextScaleFactorTestValue);
    await settle(t);
    expect(t.takeException(), isNull);
    await close(t);
  });

  testWidgets('непрочитанный ответ агента виден над чатом, раздел закрыт отпечатком', (t) async {
    fake.live = {'running': false, 'unread': 1};
    await open(t);
    await agentLive.poll();
    await settle(t);
    await t.tap(find.text('Агент ответил, вы ещё не читали'));
    await settle(t, 10);
    expect(find.text('Раздел закрыт отпечатком'), findsOneWidget);
    expect(find.text('Презентация для врачей'), findsNothing);
    await close(t);
  });

  testWidgets('без озвучки текст появляется по мере написания', (t) async {
    await open(t);
    await type(t, 'расскажи');
    fake.partial = 'Начало ответа';
    await settle(t, 8);
    expect(find.textContaining('Начало ответа', findRichText: true), findsOneWidget);
    fake.partial = 'Начало ответа и продолжение';
    await settle(t, 8);
    expect(find.textContaining('и продолжение', findRichText: true), findsOneWidget);
    fake.reply('Начало ответа и продолжение, всё.');
    await settle(t, 8);
    expect(find.textContaining('Начало ответа', findRichText: true), findsOneWidget, reason: 'один пузырь, а не три');
    expect(find.textContaining('всё.', findRichText: true), findsOneWidget);
    await close(t);
  });

  testWidgets('«Стоп» останавливает и компьютер, следующий вопрос ждёт записи остановленного', (t) async {
    await open(t);
    await type(t, 'долгий вопрос');
    fake.partial = 'Половина';
    await settle(t, 8);
    await t.tap(find.byTooltip('Остановить ответ'));
    await settle(t);
    expect(fake.of('ask_stop').last['hard'], isTrue);
    expect(find.textContaining('Половина', findRichText: true), findsOneWidget, reason: 'написанное остаётся');
    await type(t, 'другое');
    expect(fake.of('ask_live').last['after_sid'], fake.of('ask_live').first['sid']);
    fake.reply('ответ');
    await settle(t);
    await close(t);
  });

  testWidgets('«Учесть сейчас» прерывает ответ и отправляет сообщение сразу', (t) async {
    await open(t);
    await type(t, 'составь план');
    await type(t, 'только на неделю');
    expect(fake.asked, ['составь план']);
    await t.tap(find.text('Учесть сейчас'));
    await settle(t);
    expect(fake.of('ask_stop').last['hard'], isTrue);
    expect(fake.asked, ['составь план', 'только на неделю']);
    fake.reply('план на неделю');
    await settle(t);
    expect(find.text('Уйдёт после ответа'), findsNothing);
    await close(t);
  });

  testWidgets('меню ответа: заново, другой моделью, ветка; неудача возвращает прежний ответ', (t) async {
    await open(t);
    await type(t, 'вопрос');
    fake.reply('первый ответ');
    await settle(t);
    await t.tap(find.byTooltip('Ответить заново'));
    await settle(t);
    expect(find.textContaining('первый ответ', findRichText: true), findsNothing);
    fake.chat.clear();
    fake.reply('второй ответ');
    await settle(t);
    expect(find.textContaining('второй ответ', findRichText: true), findsOneWidget);
    expect(find.textContaining('первый ответ', findRichText: true), findsNothing);

    await t.tap(find.byTooltip('Ещё действия'));
    await settle(t, 10);
    await shot(t, '14-reply-menu');
    await t.tap(find.text('Спросить другую модель'));
    await settle(t, 10);
    await t.tap(find.text('Gemini'));
    await settle(t, 10);
    expect(fake.of('ask_redo').last['pref'], 'gemini');
    fake.answers.last.completeError(ApiError('эта модель не ответила', 500));
    await settle(t);
    expect(find.textContaining('второй ответ', findRichText: true), findsOneWidget);
    expect(find.textContaining('эта модель не ответила', findRichText: true), findsOneWidget);
    await close(t);
  });

  testWidgets('повтор ответа, который что-то сделал, сначала переспрашивает', (t) async {
    await open(t);
    fake.extra = {'acts': true};
    await type(t, 'запиши встречу');
    fake.reply('записал');
    await settle(t);
    await t.tap(find.byTooltip('Ответить заново'));
    await settle(t, 10);
    expect(find.text('Ответить заново?'), findsOneWidget);
    await t.tap(find.text('Нет'));
    await settle(t, 10);
    expect(fake.of('ask_redo'), isEmpty);
    await close(t);
  });

  testWidgets('фото из ответа видно в чате, у файла есть «Поделиться»', (t) async {
    await open(t);
    fake.extra = {
      'phone': [
        {'action': 'download', 'args': ['f1', 'снимок.png', '70']},
      ]
    };
    await type(t, 'пришли снимок');
    fake.reply('Вот он');
    await settle(t, 10);
    expect(find.bySemanticsLabel(RegExp('Фото снимок.png')), findsOneWidget);
    await close(t);
  });

  testWidgets('нажатие на уведомление об агенте открывает его тред', (t) async {
    expect(agentThreadOf('agent:12'), 12);
    expect(agentThreadOf('reminder'), isNull);
    appLock.enabled = false;
    addTearDown(() => appLock.enabled = true);
    await open(t);
    native.thread.value = 7;
    await settle(t, 12);
    expect(find.text('Отчёт по расходам за ноябрь'), findsOneWidget);
    native.thread.value = 7; // второе нажатие не открывает вторую копию
    await settle(t, 12);
    await t.pageBack();
    await settle(t, 10);
    expect(find.byType(AgentThreadScreen), findsNothing);
    await close(t);
  });

  testWidgets('новая задача агенту уходит отдельным тредом', (t) async {
    appLock.enabled = false;
    addTearDown(() => appLock.enabled = true);
    await open(t, home: const AgentThreadsScreen());
    await settle(t, 10);
    await shot(t, '15-threads-new');
    await t.tap(find.text('Новая задача'));
    await settle(t, 10);
    await t.enterText(find.byType(TextField), 'Собери отчёт');
    await settle(t);
    await shot(t, '16-new-task');
    await t.tap(find.text('Начать'));
    await settle(t, 12);
    expect(fake.of('agent_new').single['text'], 'Собери отчёт');
    expect(find.byType(AgentThreadScreen), findsOneWidget);
    await close(t);
  });

  testWidgets('правила агента сохраняются сразу, свой текст кнопкой', (t) async {
    appLock.enabled = false;
    addTearDown(() => appLock.enabled = true);
    await open(t, home: const AgentPolicyScreen());
    await settle(t, 10);
    await shot(t, '17-policy');
    await t.tap(find.text('Делать самому'));
    await settle(t);
    expect(fake.of('agent_policy').last, {'modes': {'install': 'do'}});
    await t.scrollUntilVisible(find.byType(TextField), 200, scrollable: find.byType(Scrollable).first);
    await t.enterText(find.byType(TextField), 'Отчёты в Word');
    await settle(t);
    await t.ensureVisible(find.text('Сохранить текст'));
    await settle(t);
    await t.tap(find.text('Сохранить текст'));
    await settle(t);
    expect(fake.of('agent_policy').last, {'own': 'Отчёты в Word'});
    await close(t);
  });

  testWidgets('утренняя карточка: утром видна, крестик убирает до завтра, днём её нет', (t) async {
    fake.morning = {
      'clinic': {'booked': 14, 'first': 3, 'doctors': 4, 'free': 5.5},
      'calendar': {'today': [{'title': 'Планёрка', 'start': DateTime(2026, 12, 22, 9, 30).millisecondsSinceEpoch / 1000, 'all_day': false}]},
      'missed': {'n': 2, 'items': [{'phone': '+7 900 000-00-01', 'start': 0}, {'phone': '+7 900 000-00-02', 'start': 0}]},
      'failed': [],
      'agent': {'asks': [{'question': 'Аренду считать одним платежом?', 'thread': 7}], 'unread': [{'id': 6, 'title': 'Презентация'}]},
    };
    MorningCard.now = () => DateTime(2026, 12, 22, 8);
    await open(t);
    await settle(t);
    expect(find.text('В клинике 14 записей'), findsOneWidget);
    expect(find.text('9:30  Планёрка'), findsOneWidget);
    expect(find.text('Без ответа 2 звонка'), findsOneWidget);
    await shot(t, '18-morning');
    await t.tap(find.byTooltip('Убрать до завтра'));
    await settle(t);
    expect(find.text('В клинике 14 записей'), findsNothing);
    await close(t);
    await open(t);
    expect(find.text('В клинике 14 записей'), findsNothing);
    await close(t);
  });

  group('перебить голосом', () {
    late List<String> spoken;
    late Completer<Object?> speech;
    Future<void> start(WidgetTester t) async {
      SharedPreferences.setMockInitialValues({'speak': true, 'wake_on': true});
      spoken = [];
      speech = Completer<Object?>();
      final m = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
      m.setMockMethodCallHandler(const MethodChannel('flutter_tts'), (c) async {
        if (c.method == 'speak') {
          spoken.add('${c.arguments is Map ? (c.arguments as Map)['text'] : c.arguments}');
          speech = Completer<Object?>();
          return speech.future;
        }
        if (c.method == 'stop' && !speech.isCompleted) speech.complete(null);
        return null;
      });
      m.setMockMethodCallHandler(const MethodChannel('jarvis/native'), (c) async => c.method == 'barge.start' ? true : null);
      await open(t);
      await type(t, 'что в клинике');
    }

    Future<void> hear(WidgetTester t, String text, [String? command]) async {
      native.onBarge!({'what': 'hit'});
      await settle(t);
      native.onBarge!({'what': 'end', 'text': text, 'path': '', 'command': command});
      await settle(t, 12);
    }

    testWidgets('«короче» просит краткий ответ, «стоп» просто замолкает', (t) async {
      await start(t);
      fake.reply('Сегодня четырнадцать приёмов. Два окна после обеда.');
      await settle(t);
      expect(spoken, hasLength(1));
      await hear(t, 'короче', 'brief');
      expect(fake.asked.last, contains('короче, одной фразой'));
      fake.reply('Четырнадцать приёмов.');
      await settle(t);
      await hear(t, 'стоп', 'hush');
      expect(fake.asked, hasLength(2));
      expect(find.byTooltip('Замолчать'), findsNothing);
      await close(t);
    });

    testWidgets('поправка до ответа уходит вместе с вопросом', (t) async {
      await start(t);
      await hear(t, 'и ещё курс доллара');
      final p = fake.of('ask_live').last;
      expect(p['text'], 'и ещё курс доллара');
      expect(p['add_to'], 'что в клинике');
      expect(p['after_sid'], fake.of('ask_live').first['sid']);
      await close(t);
    });

    testWidgets('показалось: Джарвис досказывает сам', (t) async {
      await start(t);
      fake.reply('Сегодня четырнадцать приёмов.');
      await settle(t);
      await hear(t, '');
      expect(spoken, ['Сегодня четырнадцать приёмов.', 'Сегодня четырнадцать приёмов.']);
      expect(fake.asked, hasLength(1));
      await close(t);
    });

    testWidgets('показалось, пока ответ готовился: он всё равно прозвучит', (t) async {
      await start(t);
      await hear(t, '');
      expect(spoken, isEmpty);
      fake.reply('Сегодня четырнадцать приёмов.');
      await settle(t, 14);
      expect(spoken, ['Сегодня четырнадцать приёмов.']);
      await close(t);
    });

    testWidgets('новый вопрос поверх ответа', (t) async {
      await start(t);
      fake.reply('Сегодня четырнадцать приёмов.');
      await settle(t);
      await hear(t, 'Джарвис, а завтра?');
      expect(fake.asked.last, 'а завтра?');
      expect(fake.of('ask_live').last.containsKey('add_to'), isFalse);
      await close(t);
    });
  });

  testWidgets('план агента: «Начать», «Поправить»; вопросов несколько', (t) async {
    final plan = {
      'question': 'План:\n1. Собрать расходы из банка\n2. Сверстать PDF\n\nНачинать? Или напишите, что поправить. Без ответа начну сам через 10 минут.',
      'options': ['Начинай', 'Не надо, отмени задачу'], 'rec': 1, 'job': 'j1', 'thread': 7,
    };
    fake.live = {
      'running': true, 'job': {'id': 'j1', 'title': 'Отчёт', 'status': 'running', 'elapsed': 5}, 'queue': [],
      'question': plan, 'questions': [plan, {'question': 'Какой банк?', 'options': [], 'job': 'j2', 'thread': 8}], 'waiting': 3,
    };
    await open(t);
    await agentLive.poll();
    await settle(t);
    expect(find.textContaining('Ждут вас: 3', findRichText: true), findsOneWidget);
    expect(find.text('Собрать расходы из банка'), findsOneWidget);
    await shot(t, '30-plan');
    await t.tap(find.text('Поправить'));
    await settle(t);
    await t.enterText(find.descendant(of: find.byType(AlertDialog), matching: find.byType(TextField)), 'без PDF');
    await t.tap(find.text('Отправить'));
    await settle(t);
    expect(fake.of('agent_answer').last, containsPair('text', 'без PDF'));
    expect(fake.of('agent_answer').last, containsPair('job', 'j1'));
    await t.tap(find.text('Начать'));
    await settle(t);
    expect(fake.of('agent_answer').last, containsPair('text', '1'));
    await close(t);
  });

  testWidgets('тред агента: что проверено и «Исправить и повторить» другой моделью', (t) async {
    appLock.enabled = false;
    addTearDown(() => appLock.enabled = true);
    fake.thread
      ..['state'] = 'done'
      ..remove('job')
      ..remove('question');
    (fake.thread['msgs'] as List).add({
      'n': 9, 'who': 'agent', 't': 1797964300.0, 'check': 'part',
      'text': 'Отчёт готов.\n\n**Проверено:**\n- суммы сходятся с банком\n\n**Не проверено:**\n- печать',
    });
    await open(t, home: const AgentThreadsScreen());
    await settle(t, 14);
    expect(find.textContaining('Ждут вас'), findsOneWidget);
    await shot(t, '31-waiting');
    await t.tap(find.text('Отчёт по расходам за ноябрь'));
    await settle(t, 10);
    expect(find.text('Проверено частично'), findsOneWidget);
    await shot(t, '32-check');
    await t.tap(find.byTooltip('Исправить и повторить').first);
    await settle(t, 10);
    await t.enterText(find.widgetWithText(TextField, 'Собери отчёт по расходам за ноябрь'), 'Собери отчёт за декабрь');
    await t.tap(find.text('Claude Sonnet · подписка'));
    await settle(t);
    await shot(t, '33-fix');
    await t.tap(find.text('Повторить'));
    await settle(t, 10);
    expect(fake.of('agent_thread_retry').single, {'id': 7, 'n': 1, 'text': 'Собери отчёт за декабрь', 'engine': 'claude_sub:sonnet'});
    await close(t);
  });

  testWidgets('чат: «Исправить и повторить» заменяет вопрос и ответ', (t) async {
    await open(t);
    await type(t, 'планы на среду');
    fake.reply('В среду пусто');
    await settle(t);
    await t.longPress(find.text('планы на среду').first);
    await settle(t);
    await t.tap(find.text('Исправить и повторить'));
    await settle(t, 10);
    await t.enterText(find.widgetWithText(TextField, 'планы на среду'), 'планы на четверг');
    await t.tap(find.text('Повторить'));
    await settle(t, 10);
    final p = fake.of('ask_redo').single;
    expect((p['text'], p['new_text']), ('планы на среду', 'планы на четверг'));
    fake.reply('В четверг два приёма');
    await settle(t);
    expect(find.textContaining('В среду пусто', findRichText: true), findsNothing);
    expect(find.text('планы на четверг'), findsOneWidget);
    await close(t);
  });
}
