import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

import 'api.dart';
import 'call_digest.dart' show navKey;
import 'native.dart';
import 'ui.dart';

/// Карта маршрута с пробками (01.01.2027). Схема пользователь: в Джарвисе — маршрут, пробки цветом, время и расстояние;
/// поездку ведёт Яндекс Навигатор (кнопка «Поехать»). Пошаговой навигации здесь нет.
/// Маршрут считает компьютер (команда route: Google Routes с пробками, без ключа — OSRM без пробок),
/// карта — OpenStreetMap (ключ не нужен).

/// Цвета пробок: 0 — свободно, 1 — медленно, 2 — затор. Без данных о пробках — синий.
const kFree = Color(0xFF2EB85C), kSlow = Color(0xFFF5B82E), kJam = Color(0xFFE5483B), kNoTraffic = Color(0xFF3D8BFF);

/// Куски линии маршрута по раскраске пробок: (точки с индекса a по b включительно, уровень).
/// Пробелы между интервалами и хвост без данных — уровень -1 (нет данных).
List<(int, int, int)> routePieces(int count, List segs) {
  final out = <(int, int, int)>[];
  if (count < 2) return out;
  var at = 0;
  final list = [for (final s in segs) ((s[0] as num).toInt(), (s[1] as num).toInt(), (s[2] as num).toInt())]
    ..sort((a, b) => a.$1.compareTo(b.$1));
  for (final (a0, b0, lvl) in list) {
    final a = a0.clamp(0, count - 1), b = b0.clamp(0, count - 1);
    if (b <= a) continue;
    if (a > at) out.add((at, a, -1));
    if (a < at && b <= at) continue;
    out.add((a < at ? at : a, b, lvl));
    at = b;
  }
  if (at < count - 1) out.add((at, count - 1, -1));
  return out;
}

String _mins(num sec) {
  final m = (sec / 60).round().clamp(1, 100000);
  if (m < 60) return '$m мин';
  return m % 60 == 0 ? '${m ~/ 60} ч' : '${m ~/ 60} ч ${m % 60} мин';
}

String _km(num m) => m >= 1000 ? '${(m / 1000).toStringAsFixed(1).replaceAll('.0', '').replaceAll('.', ',')} км' : '${m.round()} м';

class RouteView {
  /// Действие [[phone: route; адрес]]: узнать, где телефон, посчитать маршрут на компьютере, открыть карту.
  /// Возвращает (что показать в чате, итог для Джарвиса).
  static Future<(String, String)> open(String addr) async {
    if (addr.trim().isEmpty) return ('⚠️ Не сказано, куда строить маршрут', 'Не получилось (route): нет адреса');
    final prep = await native.phone('route_prep', [addr]);
    if (!prep.ok || prep.result == null) {
      return ('⚠️ ${prep.text}', 'Не получилось показать маршрут: ${prep.text}');
    }
    try {
      final req = Map<String, dynamic>.from(jsonDecode(prep.result!) as Map);
      final res = Map<String, dynamic>.from(await api.call('route', req, 60) as Map);
      final nav = navKey.currentState;
      if (nav != null) nav.push(MaterialPageRoute(builder: (_) => RouteScreen(data: res, query: addr)));
      final text = '${res['text'] ?? ''}';
      return ('🗺 $text', 'Карта маршрута открыта на телефоне. $text');
    } catch (e) {
      return ('⚠️ Маршрут не построен: $e', 'Не получилось построить маршрут: $e');
    }
  }
}

class RouteScreen extends StatefulWidget {
  final Map<String, dynamic> data;
  final String query;
  const RouteScreen({super.key, required this.data, required this.query});

  @override
  State<RouteScreen> createState() => _RouteScreenState();
}

class _RouteScreenState extends State<RouteScreen> {
  final _map = MapController();
  late Map<String, dynamic> _d = widget.data;
  int _sel = 0;
  bool _busy = false;

  List get _routes => (_d['routes'] as List?) ?? const [];
  bool get _traffic => _d['traffic'] == true;
  Map get _to => (_d['to'] as Map?) ?? const {};

  List<LatLng> _pts(Map r) => [for (final p in (r['points'] as List)) LatLng((p[0] as num).toDouble(), (p[1] as num).toDouble())];

  void _fit() {
    if (_routes.isEmpty) return;
    final pts = _pts(_routes[_sel] as Map);
    _map.fitCamera(CameraFit.bounds(bounds: LatLngBounds.fromPoints(pts), padding: const EdgeInsets.fromLTRB(40, 60, 40, 260)));
  }

  Future<void> _refresh() async {
    setState(() => _busy = true);
    final prep = await native.phone('route_prep', [widget.query]);
    try {
      if (!prep.ok || prep.result == null) throw prep.text;
      final res = Map<String, dynamic>.from(await api.call('route', Map<String, dynamic>.from(jsonDecode(prep.result!) as Map), 60) as Map);
      if (!mounted) return;
      setState(() {
        _d = res;
        _sel = 0;
      });
      _fit();
    } catch (e) {
      if (mounted) toast(context, 'Не обновилось: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _go() async {
    final r = await native.phone('navi', ['${_to['addr'] ?? widget.query}', '${_to['lat'] ?? ''}', '${_to['lon'] ?? ''}']);
    if (mounted && r.text.isNotEmpty) toast(context, r.ok ? r.text : '⚠️ ${r.text}');
  }

  List<Polyline> _lines() {
    final out = <Polyline>[];
    for (var i = 0; i < _routes.length; i++) {
      if (i == _sel) continue;
      out.add(Polyline(points: _pts(_routes[i] as Map), color: const Color(0xFF9AA7B2), strokeWidth: 5,
          borderColor: const Color(0xFF5E6A74), borderStrokeWidth: 1));
    }
    if (_routes.isEmpty) return out;
    final r = _routes[_sel] as Map;
    final pts = _pts(r);
    final segs = (r['segs'] as List?) ?? const [];
    if (!_traffic || segs.isEmpty) {
      out.add(Polyline(points: pts, color: _traffic ? kFree : kNoTraffic, strokeWidth: 7,
          borderColor: const Color(0xFF15324A), borderStrokeWidth: 1.5));
      return out;
    }
    for (final (a, b, lvl) in routePieces(pts.length, segs)) {
      out.add(Polyline(points: pts.sublist(a, b + 1), strokeWidth: 7,
          color: switch (lvl) { 2 => kJam, 1 => kSlow, 0 => kFree, _ => kNoTraffic },
          borderColor: const Color(0xFF15324A), borderStrokeWidth: 1.5));
    }
    return out;
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    if (_routes.isEmpty) {
      return Scaffold(appBar: AppBar(title: const Text('Маршрут')), body: const Center(child: Text('Маршрут не построен')));
    }
    final r = _routes[_sel] as Map;
    final pts = _pts(r);
    final sec = (r['sec'] as num?) ?? 0, free = (r['free_sec'] as num?) ?? sec;
    final delay = sec - free;
    final arrive = DateTime.now().add(Duration(seconds: sec.round()));
    final hhmm = '${arrive.hour.toString().padLeft(2, '0')}:${arrive.minute.toString().padLeft(2, '0')}';
    final trafficLine = !_traffic
        ? 'Без учёта пробок${(_d['note'] ?? '').toString().isNotEmpty ? ' — Google не ответил' : ' — ключ Google не подключён'}'
        : delay >= 120
            ? 'Пробки добавляют ${_mins(delay)}'
            : 'Пробок почти нет';
    return Scaffold(
      appBar: AppBar(
        title: Text('До ${_to['label'] ?? widget.query}', overflow: TextOverflow.ellipsis),
        actions: [
          IconButton(tooltip: 'Показать весь маршрут', icon: const Icon(Icons.fit_screen), onPressed: _fit),
          IconButton(
              tooltip: 'Обновить',
              icon: _busy ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.refresh),
              onPressed: _busy ? null : _refresh),
        ],
      ),
      body: Stack(children: [
        FlutterMap(
          mapController: _map,
          options: MapOptions(
            initialCameraFit: CameraFit.bounds(bounds: LatLngBounds.fromPoints(pts), padding: const EdgeInsets.fromLTRB(40, 60, 40, 260)),
            interactionOptions: const InteractionOptions(flags: InteractiveFlag.all & ~InteractiveFlag.rotate),
          ),
          children: [
            TileLayer(urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', userAgentPackageName: 'ru.ortoart.jarvis_app'),
            PolylineLayer(polylines: _lines()),
            MarkerLayer(markers: [
              Marker(point: pts.first, width: 22, height: 22,
                  child: Container(decoration: BoxDecoration(color: kNoTraffic, shape: BoxShape.circle, border: Border.all(color: Colors.white, width: 3)))),
              Marker(point: pts.last, width: 40, height: 40, alignment: Alignment.topCenter,
                  child: const Icon(Icons.location_on, color: kJam, size: 40)),
            ]),
          ],
        ),
        const Positioned(right: 6, top: 4, child: Text('© OpenStreetMap', style: TextStyle(fontSize: 10, color: Color(0xFF444444)))),
        Positioned(
          left: 10, right: 10, bottom: 10,
          child: SafeArea(
            child: Card(
              color: cs.surface,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 14, 16, 12),
                child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                    Text(_mins(sec), style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w700)),
                    const SizedBox(width: 10),
                    Padding(padding: const EdgeInsets.only(bottom: 4), child: Text('${_km((r['meters'] as num?) ?? 0)} · прибытие $hhmm')),
                  ]),
                  const SizedBox(height: 4),
                  Text(trafficLine, style: TextStyle(color: !_traffic ? cs.onSurfaceVariant : delay >= 120 ? kJam : kFree)),
                  if (_traffic) ...[
                    const SizedBox(height: 6),
                    const Row(children: [
                      _Legend(kFree, 'свободно'), SizedBox(width: 12), _Legend(kSlow, 'медленно'), SizedBox(width: 12), _Legend(kJam, 'затор'),
                    ]),
                  ],
                  if (_routes.length > 1) ...[
                    const SizedBox(height: 8),
                    Wrap(spacing: 8, children: [
                      for (var i = 0; i < _routes.length; i++)
                        ChoiceChip(
                          label: Text('${i == 0 ? 'Быстрый' : 'Вариант ${i + 1}'} · ${_mins(((_routes[i] as Map)['sec'] as num?) ?? 0)}'),
                          selected: i == _sel,
                          onSelected: (_) {
                            setState(() => _sel = i);
                            _fit();
                          },
                        ),
                    ]),
                  ],
                  const SizedBox(height: 10),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton.icon(
                      onPressed: _go,
                      icon: const Icon(Icons.navigation),
                      label: const Text('Поехать — Яндекс Навигатор'),
                    ),
                  ),
                ]),
              ),
            ),
          ),
        ),
      ]),
    );
  }
}

class _Legend extends StatelessWidget {
  final Color color;
  final String text;
  const _Legend(this.color, this.text);

  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        Container(width: 18, height: 5, decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(3))),
        const SizedBox(width: 4),
        Text(text, style: const TextStyle(fontSize: 12)),
      ]);
}
