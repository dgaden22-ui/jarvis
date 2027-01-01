import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'native.dart';
import 'ui.dart';

/// Диагностика магнитолы: собрать отчёт и отправить Джарвису на компьютер.
class CarProbeScreen extends StatefulWidget {
  const CarProbeScreen({super.key});
  @override
  State<CarProbeScreen> createState() => _CarProbeState();
}

class _CarProbeState extends State<CarProbeScreen> {
  String _text = '';
  bool _busy = true;
  String _sent = '';

  @override
  void initState() {
    super.initState();
    native.carProbe().then((t) => setState(() {
          _text = t;
          _busy = false;
        }));
  }

  Future<void> _send() async {
    setState(() => _sent = 'Отправляю…');
    try {
      final stamp = DateTime.now().toIso8601String().substring(0, 16).replaceAll(':', '-');
      await native.uploadBytes('магнитола-$stamp.txt', Uint8List.fromList(utf8.encode(_text)));
      setState(() => _sent = 'Отправлено на компьютер (Документы\\JARVIS\\data\\uploads). Напишите об этом в чат.');
    } catch (e) {
      setState(() => _sent = 'Не отправилось: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Диагностика магнитолы'), actions: [
        IconButton(
          tooltip: 'Копировать',
          icon: const Icon(Icons.copy),
          onPressed: _text.isEmpty ? null : () => Clipboard.setData(ClipboardData(text: _text)),
        ),
      ]),
      body: _busy
          ? const Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
              CircularProgressIndicator(),
              SizedBox(height: 12),
              Text('Смотрю, что доступно в машине…'),
            ]))
          : Column(children: [
              Padding(
                padding: const EdgeInsets.all(12),
                child: Column(children: [
                  FilledButton.icon(
                      onPressed: _send, icon: const Icon(Icons.send), label: const Text('Отправить отчёт Джарвису')),
                  if (_sent.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(_sent, style: const TextStyle(color: kMuted, fontSize: 12), textAlign: TextAlign.center),
                    ),
                ]),
              ),
              Expanded(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(12),
                  child: SelectableText(_text, style: const TextStyle(fontFamily: 'monospace', fontSize: 11)),
                ),
              ),
            ]),
    );
  }
}
