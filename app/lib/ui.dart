import 'package:flutter/material.dart';

const kAccent = Color(0xFF46C8FF);
const kBg = Color(0xFF040B12);
const kPanel = Color(0xFF0C1B28);
const kPanel2 = Color(0xFF12283A); // приподнятые поверхности: свои сообщения, поле ввода, кнопки
const kLine = Color(0xFF1C3547); // тонкие границы
const kText = Color(0xFFE3EEF5);
const kMuted = Color(0xFF8DB0C5);
const kWarn = Color(0xFFFFB86B);
const kGood = Color(0xFF5DFFB0);
const kBad = Color(0xFFFF8A6B);

/// Какая нижняя вкладка открыта (0 Джарвис, 1 Клиника, 2 Сегодня, 3 Ещё) — чтобы камеры и списки
/// не обновлялись, пока их не видно.
final mainTab = ValueNotifier<int>(0);

/// Приложение на экране (не свёрнуто).
final appVisible = ValueNotifier<bool>(true);

ThemeData jarvisTheme() {
  final scheme = ColorScheme.fromSeed(seedColor: kAccent, brightness: Brightness.dark).copyWith(
    primary: kAccent,
    surface: kBg,
  );
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: kBg,
    useMaterial3: true,
    appBarTheme: const AppBarTheme(backgroundColor: kBg, elevation: 0, centerTitle: false),
    cardTheme: CardTheme(
      color: kPanel,
      elevation: 0,
      margin: const EdgeInsets.symmetric(vertical: 6),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: kLine),
      ),
    ),
    listTileTheme: const ListTileThemeData(iconColor: kMuted),
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: kPanel,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(22))),
    ),
    popupMenuTheme: PopupMenuThemeData(
      color: kPanel2,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: kPanel2,
      contentTextStyle: const TextStyle(color: kText, fontSize: 14),
      actionTextColor: kAccent,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: const Color(0xFF07121C),
      indicatorColor: kAccent.withOpacity(.22),
      height: 64,
      labelTextStyle: WidgetStateProperty.resolveWith((st) => TextStyle(
          fontSize: 12,
          color: st.contains(WidgetState.selected) ? Colors.white : kMuted,
          fontWeight: st.contains(WidgetState.selected) ? FontWeight.w600 : FontWeight.w400)),
      iconTheme: WidgetStateProperty.resolveWith(
          (st) => IconThemeData(color: st.contains(WidgetState.selected) ? kAccent : kMuted)),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: kPanel,
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
    ),
  );
}

String rub(num? x) {
  if (x == null) return '—';
  final s = x.round().abs().toString();
  final b = StringBuffer();
  for (var i = 0; i < s.length; i++) {
    if (i > 0 && (s.length - i) % 3 == 0) b.write(' ');
    b.write(s[i]);
  }
  return '${x < 0 ? '−' : ''}$b ₽';
}

String pct(num? x) => x == null ? '—' : '${(x * 100).round()}%';

String ruDate(DateTime d) {
  const m = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
  const w = ['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс'];
  return '${w[d.weekday - 1]}, ${d.day} ${m[d.month - 1]}';
}

String isoDate(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

void toast(BuildContext context, String text) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(text)));
}

/// Плитка с числом: «Выручка 120 000 ₽».
class Stat extends StatelessWidget {
  final String label;
  final String value;
  final Color? color;
  const Stat(this.label, this.value, {super.key, this.color});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: kPanel,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: kLine),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(label, style: const TextStyle(color: kMuted, fontSize: 12)),
          const SizedBox(height: 4),
          Text(value,
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600, color: color ?? Colors.white),
              maxLines: 1,
              overflow: TextOverflow.ellipsis),
        ],
      ),
    );
  }
}

class StatGrid extends StatelessWidget {
  final List<Widget> children;
  const StatGrid(this.children, {super.key});

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(builder: (context, c) {
      final w = (c.maxWidth - 10) / 2;
      return Wrap(
        spacing: 10,
        runSpacing: 10,
        children: [for (final x in children) SizedBox(width: w, child: x)],
      );
    });
  }
}

class ErrorBox extends StatelessWidget {
  final String text;
  final VoidCallback? onRetry;
  const ErrorBox(this.text, {super.key, this.onRetry});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(Icons.cloud_off, color: kWarn, size: 36),
          const SizedBox(height: 10),
          Text(text, textAlign: TextAlign.center),
          if (onRetry != null) ...[
            const SizedBox(height: 12),
            OutlinedButton(onPressed: onRetry, child: const Text('Повторить')),
          ],
        ],
      ),
    );
  }
}

class SectionTitle extends StatelessWidget {
  final String text;
  const SectionTitle(this.text, {super.key});
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.fromLTRB(2, 16, 2, 6),
        child: Text(text, style: const TextStyle(color: kMuted, fontSize: 14, fontWeight: FontWeight.w600)),
      );
}

/// Экран для планшета и поворота: содержимое не растягивается шире удобной строки.
class Narrow extends StatelessWidget {
  final Widget child;
  const Narrow({super.key, required this.child});
  @override
  Widget build(BuildContext context) =>
      Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 760), child: child));
}

/// «1 запись», «3 записи», «12 записей».
String count(int n, String one, String few, String many) {
  final d = n % 10, h = n % 100;
  return '$n ${d == 1 && h != 11 ? one : d >= 2 && d <= 4 && (h < 12 || h > 14) ? few : many}';
}
