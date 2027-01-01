import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'push.dart';

/// Уведомления Джарвиса: то, что он говорит сам (напоминания, звонки, итоги дня).
class Notes extends ChangeNotifier {
  final List<Map<String, dynamic>> items = [];
  int _lastId = 0;
  int _seenId = 0;
  bool pushOn = false;
  String pushInfo = '';

  void touch() => notifyListeners();

  int get unread => items.where((n) => (n['id'] as num) > _seenId).length;

  Future<void> fetch() async {
    if (!api.paired) return;
    final p = await SharedPreferences.getInstance();
    _seenId = p.getInt('seen_note') ?? 0;
    try {
      final fresh = await api.notifications(_lastId);
      for (final n in fresh) {
        if (!items.any((x) => x['id'] == n['id'])) items.add(n);
        if ((n['id'] as num) > _lastId) _lastId = (n['id'] as num).toInt();
      }
      if (items.length > 200) items.removeRange(0, items.length - 200);
      notifyListeners();
      if (!pushOn) retryPushRegister(); // связь с сервером есть — заодно сообщить адрес для push
    } catch (_) {}
  }

  Future<void> markSeen() async {
    _seenId = _lastId;
    (await SharedPreferences.getInstance()).setInt('seen_note', _seenId);
    notifyListeners();
  }
}

final notes = Notes();
