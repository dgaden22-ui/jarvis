import 'package:flutter_test/flutter_test.dart';
import 'package:jarvis_app/api.dart';
import 'package:jarvis_app/chat_store.dart';
import 'package:jarvis_app/lock.dart';
import 'package:jarvis_app/md.dart';
import 'package:jarvis_app/ui.dart';
import 'package:jarvis_app/voice_talk.dart';

void main() {
  group('очередь неотправленных сообщений', () {
    test('сообщение ждёт связи 15 минут, потом считается устаревшим', () {
      final at = DateTime(2026, 12, 18, 12, 0);
      final p = Pending('r1', 'открой паркинг', 'c1', true, at);
      expect(p.fresh(at.add(const Duration(minutes: 14, seconds: 59))), isTrue);
      expect(p.fresh(at.add(const Duration(minutes: 15))), isFalse);
    });

    test('очередь переживает сохранение и чтение', () {
      final at = DateTime.fromMillisecondsSinceEpoch(1797620000000);
      final raw = Outbox.encode([Pending('r1', 'привет', null, false, at), Pending('r2', 'агент: тест', 'c9', true, at)]);
      final back = Outbox.decode(raw);
      expect(back.length, 2);
      expect(back[0].rid, 'r1');
      expect(back[0].chat, isNull);
      expect(back[1].chat, 'c9');
      expect(back[1].spoken, isTrue);
      expect(back[1].at, at);
    });

    test('испорченные данные не роняют приложение', () {
      expect(Outbox.decode(null), isEmpty);
      expect(Outbox.decode('не json'), isEmpty);
      expect(Outbox.decode('[{"rid": 5}, {"rid": "ok", "text": "да"}]').single.rid, 'ok');
    });
  });

  group('память чатов на телефоне', () {
    test('хранит только последние сообщения и обрезает слишком длинные', () {
      final msgs = [for (var i = 0; i < 200; i++) (i.isEven, 'сообщение $i')]..add((false, 'я' * 7000));
      final c = ChatCache.pack('Чат', null, 200, msgs, DateTime(2026));
      final list = c['msgs'] as List;
      expect(list.length, ChatCache.maxMsgs);
      expect((list.last as Map)['text'].toString().length, 6000);
      expect((list.first as Map)['text'], 'сообщение ${201 - ChatCache.maxMsgs}');
      expect(c['lastIdx'], 200);
    });

    test('оставляет чаты, которые открывали последними', () {
      final chats = <String, dynamic>{for (var i = 0; i < 12; i++) 'c$i': {'at': i}};
      final kept = ChatCache.trim(chats);
      expect(kept.length, ChatCache.maxChats);
      expect(kept.containsKey('c11'), isTrue);
      expect(kept.containsKey('c0'), isFalse);
    });
  });

  group('связь', () {
    test('адрес сервера приводится к одному виду', () {
      expect(Api.normalizeUrl(' jarvis.example.ru:8443/ '), 'https://jarvis.example.ru:8443');
      expect(Api.normalizeUrl('http://10.0.0.2:8765'), 'http://10.0.0.2:8765');
    });

    test('в очередь идут только сбои связи, а не ошибки самой команды', () {
      expect(Api.offline(ApiError(kNoLink)), isTrue);
      expect(Api.offline(ApiError('Джарвис сейчас не в сети', 503)), isTrue);
      expect(Api.offline(ApiError('Джарвис долго не отвечает')), isFalse);
      expect(Api.offline(ApiError('неизвестная команда', 502)), isFalse);
      expect(Api.offline(ApiError('Телефон отвязан', 401)), isFalse);
      expect(Api.offline(Exception('другое')), isFalse);
    });
  });

  test('замок: после проверки три минуты не переспрашивает', () {
    final ok = DateTime(2026, 12, 18, 12, 0);
    expect(AppLock.isFresh(ok, ok.add(const Duration(minutes: 2, seconds: 59))), isTrue);
    expect(AppLock.isFresh(ok, ok.add(const Duration(minutes: 3))), isFalse);
    expect(AppLock.isFresh(ok, ok.subtract(const Duration(minutes: 1))), isFalse); // часы перевели назад
  });

  test('«Поделиться» отдаёт текст без разметки', () {
    expect(plainText('## Итог\n**Всего** 5\n* раз\n| А | Б |\n|---|---|\n| 1 | 2 |\n[сайт](https://a.ru)'),
        'Итог\nВсего 5\n- раз\nА · Б\n1 · 2\nсайт (https://a.ru)');
    expect(plainText('2 * 3 * 4 и snake_case_name'), '2 * 3 * 4 и snake_case_name');
  });

  test('слова после числа', () {
    String f(int n) => count(n, 'запись', 'записи', 'записей');
    expect([1, 2, 5, 11, 21, 112].map(f), ['1 запись', '2 записи', '5 записей', '11 записей', '21 запись', '112 записей']);
  });

  group('разговор голосом', () {
    test('команды разговору не путаются с обычными просьбами', () {
      expect(voiceCmd('Короче, пожалуйста'), VoiceCmd.brief);
      expect(voiceCmd('Джарвис, продолжай'), VoiceCmd.go);
      expect(voiceCmd('чуть помедленнее'), VoiceCmd.slow);
      expect(voiceCmd('Ещё раз'), VoiceCmd.again);
      expect(voiceCmd('всё, спасибо'), VoiceCmd.hush);
      expect(voiceCmd('стоп, а завтра?'), isNull);
      expect(voiceCmd('отмени запись Петрова'), isNull);
      expect(voiceCmd('всего доброго'), isNull);
      expect(voiceCmd('Джарвис'), isNull);
    });

    test('имя в начале фразы убирается', () {
      expect(withoutName('Джарвис, а завтра?'), 'а завтра?');
      expect(withoutName('джарвис'), '');
      expect(withoutName('сервис работает'), 'сервис работает');
    });

    test('«продолжай» начинает с фразы, на которой перебили', () {
      const full = 'Сегодня 14 приёмов. Два окна после обеда. Выручка выше вчерашней.';
      expect(restAfter(full, 3), 'Два окна после обеда. Выручка выше вчерашней.');
      expect(restAfter(full, 99), '');
    });

    test('речь режется по предложениям, короткие вместе', () {
      expect(speechPieces('Да. Нет.'), ['Да. Нет.']);
      final long = List.filled(4, 'Это довольно длинное предложение про сегодняшний день в клинике и про планы на завтра.').join(' ');
      expect(speechPieces(long).length, 4);
      expect(speechPieces(''), isEmpty);
    });

    test('поздно вечером и ночью тише', () {
      final v = VoicePrefs();
      expect(v.loud(DateTime(2026, 12, 28, 23)), .6);
      expect(v.loud(DateTime(2026, 12, 28, 3)), .6);
      expect(v.loud(DateTime(2026, 12, 28, 12)), 1);
      v.evening = [];
      expect(v.loud(DateTime(2026, 12, 28, 23)), 1);
    });
  });
}
