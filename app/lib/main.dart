import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'agent_threads.dart';
import 'api.dart';
import 'call_digest.dart';
import 'today_screen.dart';
import 'chat_screen.dart';
import 'clinic_screen.dart';
import 'lock.dart';
import 'more_screen.dart';
import 'native.dart';
import 'notes_screen.dart';
import 'notes.dart';
import 'update.dart';
import 'pair_screen.dart';
import 'push.dart';
import 'ui.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await api.load();
  await appLock.load();
  runApp(const JarvisApp());
}

class JarvisApp extends StatefulWidget {
  const JarvisApp({super.key});
  @override
  State<JarvisApp> createState() => _JarvisAppState();
}

class _JarvisAppState extends State<JarvisApp> {
  bool _paired = api.paired;

  @override
  void initState() {
    super.initState();
    if (_paired) _afterPair();
  }

  void _afterPair() {
    initPush();
    notes.fetch();
    native.init();
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Джарвис',
      debugShowCheckedModeBanner: false,
      theme: jarvisTheme(),
      scaffoldMessengerKey: messengerKey,
      navigatorKey: navKey,
      locale: const Locale('ru'),
      supportedLocales: const [Locale('ru'), Locale('en')],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: _paired
          ? Home(onUnpaired: () => setState(() => _paired = false))
          : PairScreen(onPaired: () {
              setState(() => _paired = true);
              _afterPair();
            }),
    );
  }
}

class Home extends StatefulWidget {
  final VoidCallback onUnpaired;
  const Home({super.key, required this.onUnpaired});
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> with WidgetsBindingObserver {
  int _tab = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    notes.addListener(_changed);
    native.wake.addListener(_toChat);
    native.share.addListener(_onShare);
    native.callDigest.addListener(_onCall);
    native.thread.addListener(_onThread);
    if (native.thread.value != null) WidgetsBinding.instance.addPostFrameCallback((_) => _onThread());
    appUpdate.addListener(_onUpdate);
    Future.delayed(const Duration(seconds: 6), () => appUpdate.check());
  }

  int _told = 0; // о какой версии уже сказали

  /// Новая версия на компьютере — одно короткое сообщение с кнопкой «Обновить» (и точка на «Ещё»).
  void _onUpdate() {
    if (!mounted) return;
    setState(() {});
    if (!appUpdate.available || appUpdate.latest == _told || appUpdate.downloading) return;
    _told = appUpdate.latest;
    messengerKey.currentState?.showSnackBar(SnackBar(
      duration: const Duration(seconds: 10),
      content: Text('Есть обновление Джарвиса ${appUpdate.latestVersion}'),
      action: SnackBarAction(
        label: 'Обновить',
        onPressed: () {
          setState(() => _tab = 4);
          mainTab.value = 4;
          appUpdate.install().then((err) {
            if (err != null) messengerKey.currentState?.showSnackBar(SnackBar(content: Text(err)));
          });
        },
      ),
    ));
  }

  void _onCall() {
    final u = native.callDigest.value;
    if (u == null) return;
    native.callDigest.value = null;
    Future.delayed(const Duration(milliseconds: 400), () => CallDigest.openSheet(u));
  }

  /// Уведомление о задаче агента: тред открывается под отпечатком, как и весь раздел.
  void _onThread() {
    final id = native.thread.value;
    if (id == null || !mounted) return;
    native.thread.value = null;
    openAgentThread(navKey.currentContext ?? context, id);
  }

  void _onShare() {
    if (native.share.value != null) _toChat();
  }

  void _toChat() {
    if (mounted && _tab != 0) setState(() => _tab = 0);
    mainTab.value = 0;
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    notes.removeListener(_changed);
    native.wake.removeListener(_toChat);
    native.share.removeListener(_onShare);
    native.callDigest.removeListener(_onCall);
    native.thread.removeListener(_onThread);
    appUpdate.removeListener(_onUpdate);
    super.dispose();
  }

  void _changed() => setState(() {});

  DateTime? _hiddenAt;

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused || state == AppLifecycleState.hidden) _hiddenAt ??= DateTime.now();
    if (state == AppLifecycleState.resumed) {
      final away = _hiddenAt == null ? Duration.zero : DateTime.now().difference(_hiddenAt!);
      _hiddenAt = null;
      // в фоне сокеты тихо умирают — запрос по такому висит до таймаута; заводим соединение заново сразу
      if (away.inSeconds >= 20) api.freshConnection();
    }
    appVisible.value = state == AppLifecycleState.resumed;
    if (state == AppLifecycleState.resumed) {
      notes.fetch();
      appUpdate.check();
      native.bankFlush();
    }
  }

  @override
  Widget build(BuildContext context) {
    final unread = notes.unread;
    return Scaffold(
      body: IndexedStack(
        index: _tab,
        children: [
          const ChatScreen(),
          const ClinicScreen(),
          const NotesScreen(),
          const TodayScreen(),
          MoreScreen(onUnpaired: widget.onUnpaired),
        ],
      ),
      // подписи вкладок не растут вместе с крупным шрифтом телефона: иначе слова рвутся на две строки
      bottomNavigationBar: MediaQuery.withClampedTextScaling(
        maxScaleFactor: 1.1,
        child: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) {
          setState(() => _tab = i);
          mainTab.value = i;
        },
        destinations: [
          const NavigationDestination(icon: Icon(Icons.blur_circular), label: 'Джарвис'),
          const NavigationDestination(icon: Icon(Icons.local_hospital_outlined), label: 'Клиника'),
          const NavigationDestination(icon: Icon(Icons.checklist), label: 'Заметки'),
          const NavigationDestination(icon: Icon(Icons.wb_sunny_outlined), label: 'Сегодня'),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: unread > 0 || appUpdate.available,
              label: unread > 0 ? Text('$unread') : null,
              child: const Icon(Icons.more_horiz),
            ),
            label: 'Ещё',
          ),
        ],
      )),
    );
  }
}
