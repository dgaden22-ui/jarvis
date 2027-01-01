// Карточка кода с кнопкой «Скопировать» для мобильного приложения Джарвиса (Flutter).
// Исходников основного приложения (Jarvis-1.0.21.apk) на ПК нет, поэтому это готовый файл для вставки:
//   1) положить в lib/code_card.dart приложения;
//   2) там, где ответ Джарвиса показывается как текст/markdown, вместо одного Text/MarkdownBody собрать
//      список виджетов:  Column(children: buildMessageBlocks(text, textBuilder: (t) => <ваш прежний виджет для t>))
//      — обычные куски идут через ваш прежний рендер (markdown, таблицы, ссылки), код — карточками.
// Зависимости: только flutter/material и flutter/services.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// Кусок ответа: либо обычный текст (markdown), либо ограждённый блок кода.
class MessageBlock {
  final bool isCode;
  final String text; // для кода — содержимое без ограждений, переносы строк сохранены
  final String lang; // как написал автор после тройных кавычек, в нижнем регистре
  const MessageBlock.text(this.text)
      : isCode = false,
        lang = '';
  const MessageBlock.code(this.text, this.lang) : isCode = true;
}

final RegExp _open = RegExp(r'^\s{0,3}(`{3,})\s*([\w+#.\-]*)[^`]*$');

/// Делит ответ на текст и ограждённые блоки. Внутри блока markdown не разбирается.
/// Незакрытый блок (ответ ещё приходит) тоже считается кодом до конца текста.
List<MessageBlock> splitMessage(String src) {
  final lines = src.replaceAll('\r', '').split('\n');
  final out = <MessageBlock>[];
  final buf = <String>[];
  void flushText() {
    final t = buf.join('\n');
    buf.clear();
    if (t.trim().isNotEmpty) out.add(MessageBlock.text(t));
  }

  var i = 0;
  while (i < lines.length) {
    final m = _open.firstMatch(lines[i]);
    if (m == null) {
      buf.add(lines[i++]);
      continue;
    }
    flushText();
    final fenceLen = m.group(1)!.length;
    final lang = (m.group(2) ?? '').toLowerCase();
    final close = RegExp('^\\s{0,3}`{$fenceLen,}\\s*\$');
    final code = <String>[];
    i++;
    while (i < lines.length && !close.hasMatch(lines[i])) {
      code.add(lines[i++]);
    }
    i++; // закрывающее ограждение
    out.add(MessageBlock.code(code.join('\n'), lang));
  }
  flushText();
  return out;
}

const _langAlias = <String, String>{
  'bash': 'bash', 'sh': 'bash', 'shell': 'bash', 'zsh': 'bash', 'console': 'bash',
  'powershell': 'powershell', 'ps1': 'powershell', 'pwsh': 'powershell', 'ps': 'powershell',
  'python': 'python', 'py': 'python', 'json': 'json', 'sql': 'sql',
  'yaml': 'yaml', 'yml': 'yaml', 'xml': 'xml', 'html': 'xml', 'svg': 'xml',
  'plaintext': 'plaintext', 'text': 'plaintext', 'txt': 'plaintext', '': 'plaintext',
};

String codeLangLabel(String lang) {
  final l = lang.toLowerCase();
  final a = _langAlias[l];
  if (a != null) return a;
  return l.length <= 16 ? l : 'plaintext';
}

/// Список виджетов для ответа: текст — через [textBuilder] (ваш прежний рендер), код — [CodeCard].
List<Widget> buildMessageBlocks(String text, {required Widget Function(String) textBuilder}) {
  return [
    for (final b in splitMessage(text))
      b.isCode ? CodeCard(code: b.text, lang: b.lang) : textBuilder(b.text),
  ];
}

class CodeCard extends StatefulWidget {
  final String code;
  final String lang;
  const CodeCard({super.key, required this.code, this.lang = ''});

  @override
  State<CodeCard> createState() => _CodeCardState();
}

enum _Btn { idle, ok, error }

class _CodeCardState extends State<CodeCard> {
  _Btn _state = _Btn.idle;
  int _gen = 0;

  Future<void> _copy() async {
    final gen = ++_gen;
    var next = _Btn.ok;
    try {
      await Clipboard.setData(ClipboardData(text: widget.code)); // переносы строк сохраняются как есть
    } catch (_) {
      next = _Btn.error; // буфер недоступен — сообщение вместо падения
    }
    if (!mounted) return;
    setState(() => _state = next);
    await Future<void>.delayed(const Duration(milliseconds: 1250));
    if (mounted && gen == _gen) setState(() => _state = _Btn.idle);
  }

  @override
  Widget build(BuildContext context) {
    const mono = TextStyle(fontFamily: 'monospace', fontSize: 12.5, height: 1.4, color: Color(0xFFD6E4EE));
    final label = _state == _Btn.ok
        ? 'Скопировано'
        : _state == _Btn.error
            ? 'Не удалось скопировать'
            : 'Скопировать';
    final color = _state == _Btn.ok
        ? const Color(0xFF6FE3A1)
        : _state == _Btn.error
            ? const Color(0xFFFF8A8A)
            : const Color(0xFF9FD6EA);
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 6),
      decoration: BoxDecoration(
        color: const Color(0xFF0B1118),
        border: Border.all(color: const Color(0x4746C8FF)),
        borderRadius: BorderRadius.circular(8),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Container(
            color: const Color(0x1446C8FF),
            padding: const EdgeInsets.only(left: 10, right: 4),
            child: Row(
              children: [
                Text(codeLangLabel(widget.lang),
                    style: const TextStyle(fontFamily: 'monospace', fontSize: 11, color: Color(0xFF7FA3B6))),
                const Spacer(),
                TextButton(
                  key: const ValueKey('code-copy'),
                  onPressed: _copy,
                  style: TextButton.styleFrom(
                    foregroundColor: color,
                    minimumSize: const Size(0, 32),
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                  ),
                  child: Text(label, style: const TextStyle(fontSize: 12)),
                ),
              ],
            ),
          ),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal, // длинная команда прокручивается, а не переносится
            padding: const EdgeInsets.all(10),
            child: SelectableText(widget.code, style: mono),
          ),
        ],
      ),
    );
  }
}
