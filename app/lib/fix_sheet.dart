import 'package:flutter/material.dart';

import 'ui.dart';

/// «Исправить и повторить»: правка своего сообщения и выбор, кто ответит. Возвращает (текст, модель), модель '' —
/// как сейчас; null — передумали. Список моделей приходит с компьютера уже после открытия.
Future<(String, String)?> showFixSheet(
        BuildContext context, String text, Future<List<(String, String)>?> Function() models) =>
    showModalBottomSheet<(String, String)>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (_) => _FixSheet(text, models),
    );

class _FixSheet extends StatefulWidget {
  final String text;
  final Future<List<(String, String)>?> Function() models;
  const _FixSheet(this.text, this.models);
  @override
  State<_FixSheet> createState() => _FixSheetState();
}

class _FixSheetState extends State<_FixSheet> {
  late final _c = TextEditingController(text: widget.text);
  List<(String, String)> _models = const [];
  String _pick = '';

  @override
  void initState() {
    super.initState();
    widget.models().then((v) {
      if (mounted && v != null) setState(() => _models = v);
    });
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Padding(
        padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
        child: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              const Text('Исправить и повторить', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
              const SizedBox(height: 12),
              TextField(
                controller: _c,
                autofocus: true,
                minLines: 2,
                maxLines: 8,
                textCapitalization: TextCapitalization.sentences,
                style: const TextStyle(fontSize: 16, height: 1.35),
              ),
              if (_models.isNotEmpty) ...[
                const SizedBox(height: 14),
                const Text('Кто ответит', style: TextStyle(color: kMuted, fontSize: 13)),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final (id, title) in [('', 'Как сейчас'), ..._models])
                    ChoiceChip(label: Text(title), selected: _pick == id, onSelected: (_) => setState(() => _pick = id)),
                ]),
              ],
              const SizedBox(height: 16),
              ValueListenableBuilder(
                valueListenable: _c,
                builder: (_, v, __) => FilledButton(
                  onPressed: v.text.trim().isEmpty ? null : () => Navigator.pop(context, (_c.text.trim(), _pick)),
                  child: const Text('Повторить'),
                ),
              ),
            ]),
          ),
        ),
      );
}
