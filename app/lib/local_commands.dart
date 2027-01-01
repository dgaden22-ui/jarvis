import 'native.dart';
import 'route_screen.dart';

/// Куда показать карту маршрута (команда уже в нижнем регистре): «сколько ехать до дома» → «дома». Не про карту — null.
String? routeTarget(String t) {
  final m = RegExp(r'^(?:покажи|показать|нарисуй) (?:мне )?маршрут (?:до|в|на|к) (.+)$|^сколько (?:мне )?ехать (?:до|в|на|к) (.+?)(?: и .*)?$|^(?:какие|есть ли|большие ли) пробки (?:до|в|на|к) (.+)$')
      .firstMatch(_homeward(t));
  return m == null ? null : m.group(1) ?? m.group(2) ?? m.group(3);
}

/// Куда запустить Яндекс Навигатор: «навигатор до …», «навигатор домой».
String? naviTarget(String t) =>
    RegExp(r'^(?:запусти |открой |включи )?(?:яндекс )?навигатор (?:до|в|на|к) (.+)$').firstMatch(_homeward(t))?.group(1);

/// «ехать домой» → «ехать до дома»: дальше один разбор.
String _homeward(String t) => t.replaceFirst(RegExp(r' домой(?= |$)'), ' до дома');

/// Мгновенные команды, которые телефон выполняет сам — без компьютера и интернета:
/// будильник, таймер, звонок, фонарик, «открой…», музыка, громкость, заряд, время.
/// Если не подошло (или телефон не справился) — команда уходит Джарвису на компьютер.
class LocalResult {
  final String text;
  LocalResult(this.text);
}

final _wake = RegExp(r'^\s*(?:джарвис|жарвис|джервис)[\s,.!]*', caseSensitive: false);

Future<LocalResult?> tryLocal(String input) async {
  var t = input.toLowerCase().replaceAll('ё', 'е').replaceFirst(_wake, '').trim();
  t = t.replaceAll(RegExp(r'[.!?]+$'), '').replaceFirst(RegExp(r'^(пожалуйста|будь добр)\s+'), '');
  if (t.isEmpty) return null;
  RegExpMatch? m;

  // будильник на 7 / на 6:40 / на 7 вечера
  m = RegExp(r'^(?:поставь|заведи|установи|включи)?\s*будильник\s+на\s+(\d{1,2})(?:[:\s.](\d{2}))?\s*(утра|вечера|дня|ночи)?(?:\s+(.+))?$')
      .firstMatch(t);
  if (m != null) {
    var h = int.parse(m.group(1)!);
    final mm = int.tryParse(m.group(2) ?? '0') ?? 0;
    if ((m.group(3) == 'вечера' || m.group(3) == 'дня') && h < 12) h += 12;
    final rest = m.group(4) ?? '';
    final days = RegExp(r'будн|выходн|кажд').hasMatch(rest) ? rest : '';
    return _do('alarm', ['$h:${mm.toString().padLeft(2, '0')}', '', days]);
  }
  // таймер на 5 минут / на 30 секунд / на полчаса
  m = RegExp(r'^(?:поставь|заведи|засеки|включи)?\s*таймер\s+на\s+(\d+|полчаса|час|минуту)\s*(секунд[а-яa-z]*|минут[а-яa-z]*|час[а-яa-z]*)?(?:\s+(.+))?$')
      .firstMatch(t);
  if (m != null) {
    final n = m.group(1)!;
    final unit = m.group(2) ?? '';
    int sec;
    if (n == 'полчаса') {
      sec = 1800;
    } else if (n == 'час') {
      sec = 3600;
    } else if (n == 'минуту') {
      sec = 60;
    } else {
      final k = int.parse(n);
      sec = unit.startsWith('сек') ? k : unit.startsWith('час') ? k * 3600 : k * 60;
    }
    return _do('timer', ['$sec', m.group(3) ?? '']);
  }
  // позвони / набери …
  m = RegExp(r'^(?:позвони|набери|звони|вызови)\s+(.+)$').firstMatch(t);
  if (m != null && !RegExp(r'телеграм|ватсап|whatsapp|telegram').hasMatch(t)) return _do('call', [m.group(1)!], fallback: true);
  if (RegExp(r'^перезвони(?:\s+(?:последнему|тому кто звонил))?$').hasMatch(t)) return _do('callback', []);
  // фонарик
  if (RegExp(r'^(?:включи\s+)?фонарик$').hasMatch(t)) return _do('flashlight', ['on']);
  if (RegExp(r'^(?:выключи|погаси)\s+фонарик$').hasMatch(t)) return _do('flashlight', ['off']);
  // музыка и громкость
  if (RegExp(r'^(?:пауза|стоп|останови музыку|поставь на паузу)$').hasMatch(t)) return _do('media', ['pause']);
  if (RegExp(r'^(?:играй|продолжи|включи музыку|воспроизведи)$').hasMatch(t)) return _do('media', ['play']);
  if (RegExp(r'^(?:следующ[а-яa-z]+(?: трек| песн[а-яa-z]+)?|дальше|переключи(?: трек| песню)?)$').hasMatch(t)) return _do('media', ['next']);
  if (RegExp(r'^(?:предыдущ[а-яa-z]+(?: трек| песн[а-яa-z]+)?|назад|верни(?: трек| песню)?)$').hasMatch(t)) return _do('media', ['prev']);
  if (RegExp(r'^(?:громче|прибавь(?: звук| громкость)?|сделай громче)$').hasMatch(t)) return _do('volume', ['up']);
  if (RegExp(r'^(?:тише|убавь(?: звук| громкость)?|сделай тише)$').hasMatch(t)) return _do('volume', ['down']);
  m = RegExp(r'^громкость\s+(?:на\s+)?(\d{1,3})').firstMatch(t);
  if (m != null) return _do('volume', [m.group(1)!]);
  if (RegExp(r'^(?:беззвучн[а-яa-z]+(?: режим)?|выключи звук(?: телефона)?)$').hasMatch(t)) return _do('ringer', ['silent']);
  if (RegExp(r'^(?:режим )?вибраци[а-яa-z]*$').hasMatch(t)) return _do('ringer', ['vibrate']);
  if (RegExp(r'^(?:включи звук(?: телефона)?|обычный режим)$').hasMatch(t)) return _do('ringer', ['normal']);
  // карта маршрута с пробками (экран в приложении): «покажи маршрут до …», «сколько ехать до …», «какие пробки до …»
  final onMap = routeTarget(t);
  if (onMap != null) {
    final (show, _) = await RouteView.open(onMap);
    return LocalResult(show.replaceFirst('🗺 ', ''));
  }
  // поездка — Яндекс Навигатор: «навигатор до …», «навигатор домой»
  final ride = naviTarget(t);
  if (ride != null) return _do('navi', [ride]);
  // маршруты: «домой», «на работу», «маршрут до …» — Яндекс Навигатор или навигатор на экране машины
  if (RegExp(r'^(?:поехали |едем |маршрут |построй маршрут |веди |вези )?(?:домой|до дома)$').hasMatch(t)) {
    return _do('navigate', ['дом']);
  }
  if (RegExp(r'^(?:поехали |едем |маршрут |построй маршрут |веди |вези )?(?:на работу|в клинику|до работы|до клиники)$').hasMatch(t)) {
    return _do('navigate', ['работа']);
  }
  m = RegExp(r'^(?:построй |проложи )?маршрут (?:до|в|на|к) (.+)$|^(?:поехали|едем|веди|вези|отвези) (?:до|в|на|к) (.+)$').firstMatch(t);
  if (m != null) return _do('navigate', [m.group(1) ?? m.group(2)!]);
  if (RegExp(r'^(?:включи )?(?:режим )?не беспокоить$').hasMatch(t)) return _do('dnd', ['on']);
  if (RegExp(r'^(?:выключи|отключи) (?:режим )?не беспокоить$').hasMatch(t)) return _do('dnd', ['off']);
  if (RegExp(r'^(?:какие |есть )?пропущенн[а-яa-z]*(?: звонки| вызовы)?$|^кто (?:мне )?звонил$').hasMatch(t)) {
    final r = await native.phone('missed', []);
    return LocalResult(r.result ?? r.text);
  }
  if (RegExp(r'^(?:кто (?:у меня )?в избранн[а-яa-z]*|избранн[а-яa-z]*(?: контакты)?)$').hasMatch(t)) {
    final r = await native.phone('favorites', []);
    return LocalResult(r.result ?? r.text);
  }
  if (RegExp(r'^(?:какое (?:сегодня )?число|какой (?:сегодня )?день|какая (?:сегодня )?дата)$').hasMatch(t)) {
    final n = DateTime.now();
    const m = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
    const w = ['понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье'];
    return LocalResult('Сегодня ${w[n.weekday - 1]}, ${n.day} ${m[n.month - 1]}');
  }
  // заряд, время
  if (RegExp(r'^(?:сколько\s+)?(?:заряд[а-яa-z]*|батаре[а-яa-z]+)(?:\s+телефона)?$|^сколько заряда').hasMatch(t)) {
    final r = await native.phone('battery', []);
    return LocalResult(r.result ?? r.text);
  }
  if (RegExp(r'^(?:который час|сколько времени|сколько сейчас времени)$').hasMatch(t)) {
    final n = DateTime.now();
    return LocalResult('Сейчас ${n.hour}:${n.minute.toString().padLeft(2, '0')}');
  }
  // паркинг: шлагбаум открывается звонком на номер «Паркинг Зверева» — сразу с телефона, без интернета и ПК
  if (RegExp(r'^(?:открой|открыть|открывай|подними)\s+(?:мне\s+)?(?:паркинг|парковку|шлагбаум|ворота)(?:\s+.*)?$').hasMatch(t)) {
    return _do('call', ['Паркинг Зверева'], fallback: true);
  }
  // открой … (только если такое приложение есть на телефоне)
  m = RegExp(r'^(?:открой|запусти|включи)\s+(?:приложение\s+)?(.+)$').firstMatch(t);
  if (m != null && !RegExp(r'компьютер|окно|папк|файл|отчет|сайт|телевизор|на тв').hasMatch(t)) {
    return _do('open', [m.group(1)!], fallback: true);
  }
  return null;
}

Future<LocalResult?> _do(String action, List<String> args, {bool fallback = false}) async {
  final r = await native.phone(action, args);
  if (!r.ok && fallback) return null; // не нашёл контакт/приложение — пусть разбирается Джарвис
  return LocalResult(r.text);
}
