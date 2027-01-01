import 'package:flutter/material.dart';
import 'package:flutter_markdown/flutter_markdown.dart';

import 'code_card.dart';
import 'phone_browser.dart';
import 'ui.dart';

/// Текст ответа с разметкой: жирный, списки, заголовки, таблицы, ссылки. Код — отдельной карточкой.
class ReplyText extends StatelessWidget {
  final String text;
  const ReplyText(this.text, {super.key});

  static const _base = TextStyle(fontSize: 16, height: 1.45, color: kText);

  static final _style = MarkdownStyleSheet(
    p: _base,
    pPadding: EdgeInsets.zero,
    a: const TextStyle(color: kAccent, decoration: TextDecoration.underline, decorationColor: Color(0x6646C8FF)),
    strong: const TextStyle(fontWeight: FontWeight.w600, color: Colors.white),
    h1: _base.copyWith(fontSize: 20, fontWeight: FontWeight.w600, color: Colors.white),
    h2: _base.copyWith(fontSize: 18, fontWeight: FontWeight.w600, color: Colors.white),
    h3: _base.copyWith(fontSize: 16, fontWeight: FontWeight.w600, color: Colors.white),
    listBullet: _base.copyWith(color: kMuted),
    listIndent: 22,
    blockSpacing: 10,
    code: const TextStyle(fontFamily: 'monospace', fontSize: 14, color: Color(0xFFBFE6F7), backgroundColor: kPanel2),
    blockquote: _base.copyWith(color: kMuted),
    blockquotePadding: const EdgeInsets.fromLTRB(12, 2, 0, 2),
    blockquoteDecoration: const BoxDecoration(border: Border(left: BorderSide(color: kLine, width: 3))),
    tableHead: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: Colors.white),
    tableBody: const TextStyle(fontSize: 14, height: 1.35, color: kText),
    tableBorder: TableBorder.all(color: kLine),
    tableCellsPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
    tableColumnWidth: const IntrinsicColumnWidth(),
    horizontalRuleDecoration: const BoxDecoration(border: Border(top: BorderSide(color: kLine))),
  );

  static void _link(BuildContext context, String? href) {
    final u = Uri.tryParse(href ?? '');
    if (u == null || !(u.isScheme('http') || u.isScheme('https'))) return;
    if (u.host == 'localhost' || u.host == '127.0.0.1') {
      toast(context, 'Этот файл открывается в окне на компьютере. Скажите «пришли на телефон», и Джарвис его пришлёт');
      return;
    }
    Navigator.of(context).push(MaterialPageRoute(builder: (_) => PhoneBrowser(url: href)));
  }

  @override
  Widget build(BuildContext context) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: buildMessageBlocks(
          text,
          textBuilder: (t) => MarkdownBody(
            data: t.trim(),
            selectable: true,
            softLineBreak: true, // Джарвис разделяет строки одним переносом
            styleSheet: _style,
            // картинки из ответа сами не загружаем: чужой адрес узнал бы, что вы открыли сообщение
            sizedImageBuilder: (c) => Text(c.alt ?? '', style: const TextStyle(color: kMuted)),
            onTapLink: (_, href, __) => _link(context, href),
          ),
        ),
      );
}

/// Тот же текст без знаков разметки: «Поделиться» отправляет его в другие приложения, где звёздочки и решётки лишние.
String plainText(String md) => md
    .split('\n')
    .where((s) => !RegExp(r'^\s*(```.*|\|?\s*:?-{3,}[-:|\s]*)$').hasMatch(s))
    .map((s) {
      if (RegExp(r'^\s*\|.*\|\s*$').hasMatch(s)) {
        s = s.trim();
        s = [for (final c in s.substring(1, s.length - 1).split('|')) if (c.trim().isNotEmpty) c.trim()].join(' · ');
      }
      return s
          .replaceFirst(RegExp(r'^\s*(#{1,6}|>)\s+'), '')
          .replaceFirstMapped(RegExp(r'^(\s*)[*+]\s+'), (m) => '${m[1]}- ')
          .replaceAllMapped(RegExp(r'\*\*(.+?)\*\*|__(.+?)__|`([^`]+)`'), (m) => m[1] ?? m[2] ?? m[3]!)
          .replaceAllMapped(RegExp(r'\[([^\]]+)\]\((https?:[^)\s]+)\)'), (m) => m[1] == m[2] ? m[2]! : '${m[1]} (${m[2]})');
    })
    .join('\n')
    .trim();
