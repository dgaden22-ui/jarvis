import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import 'api.dart';
import 'car_probe.dart';
import 'ui.dart';

/// Первая привязка телефона: сканируем QR-код из окна Джарвиса (кнопка «Телефон»).
class PairScreen extends StatefulWidget {
  final VoidCallback onPaired;
  const PairScreen({super.key, required this.onPaired});

  @override
  State<PairScreen> createState() => _PairScreenState();
}

class _PairScreenState extends State<PairScreen> {
  final _url = TextEditingController(text: 'https://jarvis.example.com');
  final _code = TextEditingController();
  final _name = TextEditingController(text: 'Мой телефон');
  bool _busy = false;
  bool _scan = false;
  String _error = '';

  Future<void> _pair(String url, String code) async {
    setState(() {
      _busy = true;
      _error = '';
      _scan = false;
    });
    try {
      await api.pair(url, code, _name.text.trim().isEmpty ? 'Телефон' : _name.text.trim());
      widget.onPaired();
    } catch (e) {
      setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _onDetect(BarcodeCapture cap) {
    if (_busy) return;
    for (final b in cap.barcodes) {
      final raw = b.rawValue ?? '';
      try {
        final j = jsonDecode(raw);
        if (j is Map && j['jarvis'] != null && j['code'] != null) {
          _url.text = '${j['jarvis']}';
          _code.text = '${j['code']}';
          _pair('${j['jarvis']}', '${j['code']}');
          return;
        }
      } catch (_) {}
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Привязка к Джарвису')),
      body: ListView(
        padding: const EdgeInsets.all(18),
        children: [
          const Text(
            'На компьютере в окне Джарвиса нажмите «Телефон» → «Показать QR-код» и наведите на него камеру.',
            style: TextStyle(color: kMuted),
          ),
          const SizedBox(height: 14),
          TextField(controller: _name, decoration: const InputDecoration(labelText: 'Название телефона')),
          const SizedBox(height: 14),
          if (_scan)
            ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: SizedBox(height: 300, child: MobileScanner(onDetect: _onDetect)),
            )
          else
            FilledButton.icon(
              onPressed: _busy ? null : () => setState(() => _scan = true),
              icon: const Icon(Icons.qr_code_scanner),
              label: const Text('Сканировать QR-код'),
            ),
          const SizedBox(height: 22),
          const SectionTitle('или вручную'),
          TextField(controller: _url, decoration: const InputDecoration(labelText: 'Адрес сервера')),
          const SizedBox(height: 10),
          TextField(
            controller: _code,
            textCapitalization: TextCapitalization.characters,
            decoration: const InputDecoration(labelText: 'Код из окна Джарвиса'),
          ),
          const SizedBox(height: 12),
          OutlinedButton(
            onPressed: _busy ? null : () => _pair(_url.text, _code.text),
            child: _busy
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Text('Привязать'),
          ),
          if (_error.isNotEmpty) ...[
            const SizedBox(height: 14),
            Text(_error, style: const TextStyle(color: kBad)),
          ],
          const SizedBox(height: 24),
          TextButton.icon(
            icon: const Icon(Icons.directions_car),
            label: const Text('Диагностика магнитолы (для машины)'),
            onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const CarProbeScreen())),
          ),
        ],
      ),
    );
  }
}
