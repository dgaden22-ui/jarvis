import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:audioplayers/audioplayers.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'browser_screen.dart';
import 'phone_browser.dart';
import 'agent_live.dart';
import 'agent_threads.dart';
import 'api.dart';
import 'chat_drawer.dart';
import 'chat_store.dart';
import 'live_screen.dart';
import 'files.dart';
import 'fix_sheet.dart';
import 'local_commands.dart';
import 'morning_card.dart';
import 'lock.dart';
import 'md.dart';
import 'native.dart';
import 'orb.dart';
import 'ui.dart';
import 'voice_input.dart';
import 'voice_talk.dart';
part 'chat/core.dart';
part 'chat/files.dart';
part 'chat/voice.dart';
part 'chat/sync.dart';
part 'chat/send.dart';
part 'chat/look.dart';

/// Разговор с Джарвисом: текстом или голосом, ответ — текстом и (по желанию) его голосом.
class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key});
  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen>
    with AutomaticKeepAliveClientMixin, WidgetsBindingObserver, _Core, _Files, _Voice, _Sync, _Send, _Look {
  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    SharedPreferences.getInstance().then((p) {
      if (!mounted) return;
      setState(() {
        _speak = p.getBool('speak') ?? true;
        if (_input.text.isEmpty) _input.text = p.getString('draft') ?? ''; // недописанное с прошлого раза
        final id = p.getString('last_chat_id') ?? '';
        if (id.isNotEmpty && _chatId == null && _msgs.isEmpty) {
          _resumeId = id;
          _resumeTitle = p.getString('last_chat_title') ?? '';
          final pr = p.getString('last_chat_project') ?? '';
          _project = pr.isEmpty ? null : pr;
        }
      });
    });
    native.wake.addListener(_onWake);
    native.onBarge = _onBarge;
    voicePrefs.load();
    native.share.addListener(_onShare);
    WidgetsBinding.instance.addPostFrameCallback((_) => _onShare()); // поделились до того, как открылся чат
    _player.onPlayerStateChanged.listen((st) {
      final v = st == PlayerState.playing;
      if (v != _talking && mounted) setState(() => _talking = v);
    }, onError: (_) {});
    WidgetsBinding.instance.addObserver(this);
    agentLive.start();
    _scroll.addListener(() {
      if (_newCount > 0 && _atBottom()) setState(() => _newCount = 0);
    });
    // пока приложение открыто — ждём новое в этом чате одним долгим запросом (старый Джарвис — опрос раз в 7 с)
    _pollLoop();
    // сообщения, которые не ушли из-за связи: показать и отправить, как только связь вернётся
    chatCache.load();
    outbox.load().then((_) => _restoreOutbox());
    _flush = Timer.periodic(const Duration(seconds: 10), (_) => _flushOutbox());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (!_foreground) {
      SharedPreferences.getInstance().then((p) => p.setString('draft', _input.text));
    }
    if (_foreground) {
      agentLive.poll();
      _sync(); // вернулись в приложение — сразу подтянуть то, что написали на компьютере
      _flushOutbox();
      voicePrefs.load();
    }
  }

  @override
  void dispose() {
    native.share.removeListener(_onShare);
    native.wake.removeListener(_onWake);
    native.onBarge = null;
    native.bargeStop();
    WidgetsBinding.instance.removeObserver(this);
    _flush?.cancel();
    agentLive.stop();
    _focus.dispose();
    _voice.cancel();
    _player.dispose();
    super.dispose();
  }

  OrbMode get _orbMode => _listening
      ? OrbMode.listening
      : _talking
          ? OrbMode.speaking
          : _busy
              ? OrbMode.thinking
              : OrbMode.idle;

  String get _orbText => switch (_orbMode) {
        OrbMode.listening => 'Слушаю…',
        OrbMode.thinking => 'Думаю…',
        OrbMode.speaking => 'Говорю…',
        OrbMode.idle => 'Слушаю, сэр.',
      };

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return Scaffold(
      drawer: ChatDrawer(
        currentId: _chatId,
        onOpen: _openChat,
        onNew: _newChat,
        onDeleted: (id) {
          if (id == _chatId) _newChat(null);
          if (id == _resumeId) setState(() => _resumeId = null);
        },
        onRenamed: (id, title) {
          if (id == _chatId) setState(() => _title = title);
          if (id == _resumeId) setState(() => _resumeTitle = title);
        },
      ),
      appBar: AppBar(
        titleSpacing: 0,
        title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(_title.isEmpty ? 'Джарвис' : _title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
          const LinkLine(),
        ]),
        actions: [
          IconButton(
            tooltip: 'Живой разговор',
            icon: const Icon(Icons.graphic_eq, color: kAccent),
            onPressed: _openLive,
          ),
          IconButton(
            tooltip: 'Новый чат',
            icon: const Icon(Icons.edit_square),
            onPressed: () => _newChat(null),
          ),
          PopupMenuButton<String>(
            tooltip: 'Ещё',
            onSelected: (v) async {
              if (v == 'agent') {
                openAgentThreads(context);
              } else if (v == 'browser') {
                Navigator.of(context).push(MaterialPageRoute(builder: (_) => const PhoneBrowser()));
              } else if (v == 'silence') {
                _pickSilence();
              } else if (v == 'speak') {
                setState(() => _speak = !_speak);
                if (!_speak) _hush();
                (await SharedPreferences.getInstance()).setBool('speak', _speak);
              }
            },
            itemBuilder: (_) => [
              const PopupMenuItem(value: 'agent', child: ListTile(leading: Icon(Icons.forum_outlined), title: Text('Задачи агента'))),
              CheckedPopupMenuItem(value: 'speak', checked: _speak, child: const Text('Озвучивать ответы')),
              const PopupMenuItem(
                  value: 'silence', child: ListTile(leading: Icon(Icons.record_voice_over_outlined), title: Text('Разговор голосом'))),
              const PopupMenuItem(value: 'browser', child: ListTile(leading: Icon(Icons.public), title: Text('Браузер'))),
            ],
          ),
        ],
      ),
      body: Narrow(
        child: Column(
          children: [
            const AgentBar(),
            const BrowserCard(),
            Expanded(
              child: _msgs.isEmpty
                  ? _home(_orbMode, _orbText)
                  : Stack(children: [
                      _feed(),
                      ListenableBuilder(
                        listenable: _scroll,
                        builder: (_, __) => _newCount == 0 && _atBottom()
                            ? const SizedBox.shrink()
                            : Positioned(
                                right: 14,
                                bottom: 10,
                                child: FloatingActionButton.small(
                                  heroTag: 'chat_new_msgs',
                                  tooltip: 'Вниз',
                                  backgroundColor: kPanel2,
                                  onPressed: () {
                                    setState(() => _newCount = 0);
                                    _toBottom();
                                  },
                                  child: Badge(
                                    isLabelVisible: _newCount > 0,
                                    label: Text('$_newCount'),
                                    child: const Icon(Icons.arrow_downward, color: kText, size: 20),
                                  ),
                                ),
                              ),
                      ),
                    ]),
            ),
            ValueListenableBuilder<bool>(
              valueListenable: native.recording,
              builder: (_, rec, __) => !rec
                  ? const SizedBox.shrink()
                  : Padding(
                      padding: const EdgeInsets.fromLTRB(18, 4, 12, 0),
                      child: Row(children: [
                        const Expanded(
                            child: Text('Записываю голосовое, паузы не страшны', style: TextStyle(color: kGood))),
                        FilledButton(onPressed: native.recordStop, child: const Text('Готово')),
                      ]),
                    ),
            ),
            _composer(),
          ],
        ),
      ),
    );
  }

  Future<void> _openLive() async {
    _hush();
    await _bargeStop();
    await _player.stop();
    await native.wakePause(1800);
    if (!mounted) return;
    await Navigator.of(context).push(MaterialPageRoute(builder: (_) => const LiveScreen()));
    native.wakeResume();
    _sync(); // реплики разговора Джарвис сохранил в чат
  }
}
