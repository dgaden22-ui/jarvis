import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/material.dart';

import 'api.dart';
import 'agent_threads.dart' show agentThreadOf;
import 'native.dart';
import 'notes.dart';

final messengerKey = GlobalKey<ScaffoldMessengerState>();
bool _listening = false;
String? _token;   // адрес для push от Google — держим, пока сервер его не принял
bool _sending = false;

/// Нажали на уведомление о задаче агента — открываем сразу её тред: ответ и файлы лежат там, а не в чате.
void _opened(RemoteMessage m) {
  notes.fetch();
  final thread = agentThreadOf(m.data['kind']);
  if (thread != null) native.thread.value = thread;
}

/// Push-уведомления через Firebase. Если приложение собрано без google-services.json — тихо выключены.
/// Причина, почему не включились, видна во вкладке «Ещё» (notes.pushInfo).
Future<void> initPush() async {
  try {
    await Firebase.initializeApp();
  } catch (e) {
    notes.pushOn = false;
    notes.pushInfo = 'в этой версии нет Firebase';
    return;
  }
  final fm = FirebaseMessaging.instance;
  try {
    final st = await fm.requestPermission();
    if (st.authorizationStatus == AuthorizationStatus.denied) {
      notes.pushInfo = 'уведомления запрещены в настройках Android';
    }
  } catch (_) {}
  if (!_listening) {
    _listening = true;
    fm.onTokenRefresh.listen((t) => _register(t));
    FirebaseMessaging.onMessage.listen((m) {
      notes.fetch();
      final body = m.notification?.body ?? '';
      if (body.isNotEmpty) {
        final thread = agentThreadOf(m.data['kind']);
        messengerKey.currentState?.showSnackBar(SnackBar(
          content: Text(body, maxLines: 6, overflow: TextOverflow.ellipsis),
          duration: const Duration(seconds: 6),
          action: thread == null
              ? null
              : SnackBarAction(label: 'Открыть', onPressed: () => native.thread.value = thread),
        ));
      }
    });
    FirebaseMessaging.onMessageOpenedApp.listen(_opened);
    try {
      final first = await fm.getInitialMessage(); // приложение запустили нажатием на уведомление
      if (first != null) _opened(first);
    } catch (_) {}
  }
  // Токен у Google: при плохой связи с Google получается не с первого раза — пробуем несколько раз
  for (var i = 0; i < 5; i++) {
    try {
      final token = await fm.getToken().timeout(const Duration(seconds: 25));
      if (token != null && token.isNotEmpty) {
        _token = token;
        await _register(token);
        return; // не принял сервер — повторит retryPushRegister при следующем обновлении уведомлений
      }
      notes.pushInfo = 'Google не выдал адрес для уведомлений';
    } on TimeoutException {
      notes.pushInfo = 'нет связи с Google (попробуйте с VPN или Wi-Fi)';
    } catch (e) {
      final s = '$e';
      notes.pushInfo = s.contains('SERVICE_NOT_AVAILABLE') || s.contains('TIMEOUT')
          ? 'нет связи с Google (попробуйте с VPN или Wi-Fi)'
          : 'ошибка Firebase: ${s.length > 120 ? s.substring(0, 120) : s}';
    }
    notes.touch();
    await Future.delayed(Duration(seconds: 20 * (i + 1)));
  }
}

Future<void> _register(String token) async {
  _token = token;
  if (!api.paired || _sending) return;
  _sending = true;
  try {
    await api.sendPushToken(token);
    notes.pushOn = true;
    notes.pushInfo = '';
  } catch (e) {
    notes.pushInfo = 'не удалось сообщить серверу, повторю: $e';
  } finally {
    _sending = false;
  }
  notes.touch();
}

/// Сервер не принял адрес для push (не было связи) — пробуем снова. Зовётся из notes.fetch().
Future<void> retryPushRegister() async {
  final t = _token;
  if (t != null && !notes.pushOn) await _register(t);
}
