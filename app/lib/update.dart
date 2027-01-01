import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';

import 'api.dart';

/// Номер сборки этого приложения (1.0.<kBuild>) — его передаёт сборка на GitHub (--dart-define=BUILD=…).
const kBuild = int.fromEnvironment('BUILD', defaultValue: 0);
String get kVersion => kBuild > 0 ? '1.0.$kBuild' : 'тестовая сборка';

/// Обновление приложения «по воздуху» (08.12.2026): компьютер берёт новую версию с GitHub,
/// телефон скачивает её кусками через посредника и открывает установщик Android.
class AppUpdate extends ChangeNotifier {
  Map<String, dynamic>? info; // ответ app_update_info
  String error = '';
  bool checking = false;
  bool downloading = false;
  double progress = 0; // 0..1
  DateTime _checkedAt = DateTime(2000);

  int get latest => (info?['build'] as num?)?.toInt() ?? 0;
  String get latestVersion => '${info?['version'] ?? ''}';
  int get size => (info?['size'] as num?)?.toInt() ?? 0;
  bool get available => kBuild > 0 && latest > kBuild;
  bool get preparing => info?['preparing'] == true;

  /// Проверить, есть ли новая версия. Без force — не чаще раза в 30 минут.
  Future<void> check({bool force = false}) async {
    if (checking || downloading) return;
    if (!force && DateTime.now().difference(_checkedAt).inMinutes < 30) return;
    if (!api.paired) return;
    checking = true;
    error = '';
    notifyListeners();
    try {
      info = Map<String, dynamic>.from(await api.call('app_update_info', {'have': kBuild, 'force': force}, 30));
      _checkedAt = DateTime.now();
      final e = '${info?['error'] ?? ''}';
      if (e.isNotEmpty && !available) error = e;
    } catch (e) {
      final s = '$e';
      error = s.contains('неизвестная команда') ? 'Нужно обновить Джарвиса на компьютере' : s;
    } finally {
      checking = false;
      notifyListeners();
    }
  }

  /// Скачать новую версию (с докачкой, если прервалось) и открыть установщик.
  Future<String?> install() async {
    if (downloading || !available) return null;
    downloading = true;
    progress = 0;
    error = '';
    notifyListeners();
    try {
      final build = latest, total = size;
      final dir = Directory('${(await getApplicationDocumentsDirectory()).path}/Обновление');
      await dir.create(recursive: true);
      // старые скачанные версии не храним
      await for (final f in dir.list()) {
        if (f is File && !f.path.endsWith('Jarvis-1.0.$build.apk') && !f.path.endsWith('Jarvis-1.0.$build.part')) {
          try {
            await f.delete();
          } catch (_) {}
        }
      }
      final done = File('${dir.path}/Jarvis-1.0.$build.apk');
      if (!(await done.exists() && await done.length() == total)) {
        final part = File('${dir.path}/Jarvis-1.0.$build.part');
        var off = await part.exists() ? await part.length() : 0;
        if (off > total) {
          await part.delete();
          off = 0;
        }
        final sink = part.openWrite(mode: FileMode.append);
        try {
          while (off < total) {
            final r = Map<String, dynamic>.from(
                await api.call('app_update_chunk', {'build': build, 'offset': off, 'size': 600000}, 90));
            final data = base64Decode('${r['data']}');
            if (data.isEmpty) break;
            sink.add(data);
            await sink.flush();
            off += data.length;
            progress = total > 0 ? off / total : 0;
            notifyListeners();
            if (r['eof'] == true) break;
          }
        } finally {
          await sink.close();
        }
        if (await part.length() != total) throw 'файл скачался не полностью — нажмите ещё раз, докачаю';
        await part.rename(done.path);
      }
      progress = 1;
      notifyListeners();
      // первый раз Android попросит разрешить Джарвису «установку неизвестных приложений»
      if (!await Permission.requestInstallPackages.isGranted) {
        await Permission.requestInstallPackages.request();
      }
      final res = await OpenFilex.open(done.path, type: 'application/vnd.android.package-archive');
      if (res.type != ResultType.done) return 'Установщик не открылся: ${res.message}';
      return null;
    } catch (e) {
      error = '$e';
      return 'Обновление не скачалось: $e';
    } finally {
      downloading = false;
      notifyListeners();
    }
  }
}

final appUpdate = AppUpdate();
