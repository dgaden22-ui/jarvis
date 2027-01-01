import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'native.dart';
import 'ui.dart';

/// Защита чувствительных разделов (Финансы, Камеры, Мои траты, задачи агенту) отпечатком или кодом телефона.
/// После удачной проверки три минуты не переспрашивает. Выключается в «Ещё → Телефон и голос».
class AppLock extends ChangeNotifier {
  static const grace = Duration(minutes: 3);
  bool enabled = true;
  DateTime _okAt = DateTime(2000);

  Future<void> load() async {
    enabled = (await SharedPreferences.getInstance()).getBool('lock_on') ?? true;
    notifyListeners();
  }

  /// Открыто ли сейчас без новой проверки.
  bool get open => !enabled || isFresh(_okAt, DateTime.now());

  static bool isFresh(DateTime okAt, DateTime now) => now.difference(okAt) < grace && !now.isBefore(okAt);

  /// Попросить отпечаток. true — можно показывать. На телефоне без блокировки экрана пропускает.
  Future<bool> ensure(String title, {bool force = false}) async {
    if (!force && open) return true;
    final r = await native.unlock(title);
    if (r == 'ok' || r == 'none') {
      if (r == 'ok') _okAt = DateTime.now();
      notifyListeners();
      return true;
    }
    return false;
  }

  Future<bool> setEnabled(bool v) async {
    if (!await ensure(v ? 'Включить защиту отпечатком' : 'Выключить защиту отпечатком', force: true)) return false;
    enabled = v;
    (await SharedPreferences.getInstance()).setBool('lock_on', v);
    notifyListeners();
    return true;
  }

  void forget() {
    _okAt = DateTime(2000);
    notifyListeners();
  }
}

final appLock = AppLock();

/// Обёртка раздела: пока не приложили палец — замок и кнопка вместо содержимого.
class Locked extends StatefulWidget {
  final String title;
  final Widget child;
  const Locked({super.key, required this.title, required this.child});
  @override
  State<Locked> createState() => _LockedState();
}

class _LockedState extends State<Locked> {
  bool _shown = false;
  bool _asking = false;

  @override
  void initState() {
    super.initState();
    _shown = appLock.open;
    appLock.addListener(_changed);
    appVisible.addListener(_changed);
  }

  @override
  void dispose() {
    appLock.removeListener(_changed);
    appVisible.removeListener(_changed);
    super.dispose();
  }

  // срок вышел, пока приложение было свёрнуто, — снова прячем; защиту выключили — показываем
  void _changed() {
    if (!mounted) return;
    if (!appLock.enabled && !_shown) setState(() => _shown = true);
    if (appVisible.value && _shown && !appLock.open) setState(() => _shown = false);
  }

  Future<void> _ask() async {
    if (_asking) return;
    _asking = true;
    final ok = await appLock.ensure(widget.title);
    _asking = false;
    if (!mounted) return;
    if (ok) {
      setState(() => _shown = true);
    } else {
      toast(context, 'Не подтверждено');
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_shown) return widget.child;
    return Center(
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        const Icon(Icons.lock_outline, size: 48, color: kMuted),
        const SizedBox(height: 12),
        Text(widget.title, style: const TextStyle(fontSize: 16)),
        const SizedBox(height: 4),
        const Text('Раздел закрыт отпечатком', style: TextStyle(color: kMuted, fontSize: 13)),
        const SizedBox(height: 16),
        FilledButton.icon(onPressed: _ask, icon: const Icon(Icons.fingerprint), label: const Text('Открыть')),
      ]),
    );
  }
}
