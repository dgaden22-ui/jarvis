import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';

/// Состояние шара — как в окне Джарвиса на компьютере.
enum OrbMode { idle, listening, thinking, speaking }

/// Живой шар из светящихся частиц (копия шара из окна на ПК: сфера, ядро, два кольца, свечение).
/// Цвет и «дыхание» зависят от состояния: покой — синий, слушает — бирюзовый, думает — оранжевый, говорит — голубой.
class JarvisOrb extends StatefulWidget {
  final OrbMode mode;
  final double size;

  /// Громкость голоса 0..1 (живой разговор): шар дрожит и пульсирует в такт речи, а не по заготовке.
  final ValueListenable<double>? voice;
  const JarvisOrb({super.key, this.mode = OrbMode.idle, this.size = 220, this.voice});

  @override
  State<JarvisOrb> createState() => _JarvisOrbState();
}

class _P {
  final Float32List xyz; // исходные координаты
  final Float32List rnd;
  _P(this.xyz, this.rnd);
}

class _JarvisOrbState extends State<JarvisOrb> with SingleTickerProviderStateMixin {
  late final Ticker _ticker;
  final _frame = ValueNotifier<int>(0);
  final _st = _OrbState();
  Duration _last = Duration.zero;

  @override
  void initState() {
    super.initState();
    _ticker = createTicker((now) {
      final dt = ((now - _last).inMicroseconds / 1e6).clamp(0.0, 0.1);
      _last = now;
      _st.step(now.inMicroseconds / 1e6, dt, widget.mode, widget.voice?.value);
      _frame.value++;
    })
      ..start();
  }

  @override
  void dispose() {
    _ticker.dispose();
    _frame.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => RepaintBoundary(
        child: SizedBox.square(
          dimension: widget.size,
          child: CustomPaint(painter: _OrbPainter(_st, _frame)),
        ),
      );
}

class _OrbState {
  static final _rand = math.Random(7);
  // 05.12.2026: частиц больше, а сами точки мельче — шар чёткий, а не размытое пятно
  static final orb = _sphere(5200, 1.55);
  static final core = _sphere(1400, 0.9);
  static final ring = _ring(1600, 2.15, 2.75);
  static final ring2 = _ring(700, 2.95, 3.05);

  static const colors = {
    OrbMode.idle: [0.18, 0.62, 1.00],
    OrbMode.listening: [0.25, 1.00, 0.88],
    OrbMode.thinking: [1.00, 0.66, 0.25],
    OrbMode.speaking: [0.40, 0.82, 1.00],
  };

  double t = 0, level = 0, spin = 0;
  List<double> color = [0.18, 0.62, 1.00];
  double orbRy = 0, orbRx = 0, coreRy = 0, coreRz = 0, ringRz = 0.25, ring2Rz = 0;

  static _P _sphere(int n, double radius) {
    final xyz = Float32List(n * 3), rnd = Float32List(n);
    final golden = math.pi * (3 - math.sqrt(5));
    for (var i = 0; i < n; i++) {
      final y = 1 - (i / (n - 1)) * 2;
      final r = math.sqrt(1 - y * y);
      final th = golden * i;
      final j = radius * (1 + (_rand.nextDouble() - 0.5) * 0.04);
      xyz[i * 3] = math.cos(th) * r * j;
      xyz[i * 3 + 1] = y * j;
      xyz[i * 3 + 2] = math.sin(th) * r * j;
      rnd[i] = _rand.nextDouble();
    }
    return _P(xyz, rnd);
  }

  static _P _ring(int n, double r1, double r2) {
    final xyz = Float32List(n * 3), rnd = Float32List(n);
    for (var i = 0; i < n; i++) {
      final a = _rand.nextDouble() * math.pi * 2;
      final r = r1 + math.pow(_rand.nextDouble(), 2) * (r2 - r1);
      xyz[i * 3] = math.cos(a) * r;
      xyz[i * 3 + 1] = (_rand.nextDouble() - 0.5) * 0.05;
      xyz[i * 3 + 2] = math.sin(a) * r;
      rnd[i] = _rand.nextDouble();
    }
    return _P(xyz, rnd);
  }

  double _target(double t, OrbMode m, double? v) {
    if (v != null && (m == OrbMode.speaking || m == OrbMode.listening)) {
      // настоящая громкость: тихо — почти спокоен, громко — сильно «дышит» и дрожит
      final shimmer = 0.05 * (math.sin(t * 23.0) * math.sin(t * 7.0)).abs();
      return m == OrbMode.speaking ? 0.10 + v * 1.05 + shimmer * v : 0.08 + v * 0.75;
    }
    switch (m) {
      case OrbMode.speaking:
        return 0.35 + 0.3 * (math.sin(t * 9.0) * math.sin(t * 3.3)).abs();
      case OrbMode.listening:
        return 0.18 + 0.32 * (math.sin(t * 6.5) * math.sin(t * 2.1 + 1)).abs();
      case OrbMode.thinking:
        return 0.22 + 0.08 * math.sin(t * 5.0);
      case OrbMode.idle:
        return 0.03 + 0.025 * math.sin(t * 1.2);
    }
  }

  void step(double now, double dt, OrbMode m, [double? voice]) {
    t = now;
    final f = dt * 60; // шаги окна на ПК рассчитаны на 60 кадров/с
    final target = _target(t, m, voice);
    final k = voice != null ? (target > level ? 0.6 : 0.22) : (target > level ? 0.35 : 0.08);
    level += (target - level) * (1 - math.pow(1 - k, f));
    final sp = m == OrbMode.thinking ? 1.0 : 0.0;
    spin += (sp - spin) * (1 - math.pow(0.95, f));
    final c = colors[m]!;
    final a = 1 - math.pow(0.94, f);
    for (var i = 0; i < 3; i++) {
      color[i] += (c[i] - color[i]) * a;
    }
    final speed = (m == OrbMode.thinking ? 0.022 : 0.0025) * f;
    orbRy += speed;
    orbRx = math.sin(t * 0.2) * 0.25;
    coreRy -= speed * 1.6;
    coreRz += speed * 0.5;
    ringRz += 0.0018 * f + speed * 0.5;
    ring2Rz -= 0.0012 * f + speed * 0.3;
  }
}

class _OrbPainter extends CustomPainter {
  final _OrbState s;
  _OrbPainter(this.s, Listenable repaint) : super(repaint: repaint);

  static const _cam = 6.8;
  static const _nA = 10; // ступени яркости
  static const _nS = 5; // ступени размера

  // Поворот как у Three.js (порядок XYZ): v' = Rx · Ry · Rz · v
  static List<double> _m(double rx, double ry, double rz) {
    final cx = math.cos(rx), sx = math.sin(rx), cy = math.cos(ry), sy = math.sin(ry), cz = math.cos(rz), sz = math.sin(rz);
    return [
      cy * cz, -cy * sz, sy,
      sx * sy * cz + cx * sz, -sx * sy * sz + cx * cz, -sx * cy,
      -cx * sy * cz + sx * sz, cx * sy * sz + sx * cz, cx * cy,
    ];
  }

  @override
  void paint(Canvas canvas, Size size) {
    final cx = size.width / 2, cy = size.height / 2;
    final f = (size.width / 2) * _cam / 3.35; // масштаб: внешнее кольцо почти до края
    final col = s.color;
    Color rgb(double mul, double a) => Color.fromRGBO(
        (col[0] * mul * 255).clamp(0, 255).toInt(), (col[1] * mul * 255).clamp(0, 255).toInt(),
        (col[2] * mul * 255).clamp(0, 255).toInt(), a.clamp(0.0, 1.0));

    // мягкое свечение позади
    final gr = 2.75 * f / _cam * (5.2 + s.level * 2.2) / 5.5;
    final go = 0.32 + s.level * 0.3; // свечение слабее — не заливает точки
    canvas.drawCircle(
      Offset(cx, cy),
      gr,
      Paint()
        ..blendMode = BlendMode.plus
        ..shader = ui.Gradient.radial(Offset(cx, cy), gr, [
          rgb(1, 0.9 * go),
          rgb(1, 0.35 * go),
          rgb(1, 0.08 * go),
          rgb(1, 0),
        ], const [0, 0.18, 0.5, 1]),
    );

    final scale = 1 + s.level * 0.12;
    _layer(canvas, cx, cy, f, _OrbState.orb, _m(s.orbRx, s.orbRy, 0), 3.2, s.level, scale, rgb);
    _layer(canvas, cx, cy, f, _OrbState.core, _m(0, s.coreRy, s.coreRz), 2.2, s.level, 1, rgb);
    _layer(canvas, cx, cy, f, _OrbState.ring, _m(1.25, 0, s.ringRz), 1.5, s.level * 0.3, 1, rgb);
    _layer(canvas, cx, cy, f, _OrbState.ring2, _m(1.6, 0.6, s.ring2Rz), 1.2, s.level * 0.15, 1, rgb);
  }

  void _layer(Canvas canvas, double cx, double cy, double f, _P p, List<double> m, double baseSize, double level,
      double scale, Color Function(double, double) rgb) {
    final t = s.t;
    final n = p.rnd.length;
    final buckets = List.generate(_nA * _nS, (_) => <double>[]);
    final unit = f / 170; // размер точки в логических пикселях
    for (var i = 0; i < n; i++) {
      var x = p.xyz[i * 3], y = p.xyz[i * 3 + 1], z = p.xyz[i * 3 + 2];
      final r = p.rnd[i];
      final len = math.sqrt(x * x + y * y + z * z);
      final w1 = math.sin(x * 2.6 + t * 1.10) * math.sin(y * 3.1 + t * 0.85) * math.sin(z * 2.4 + t * 1.30);
      final w2 = math.sin(x * 6.5 - t * 2.2 + r * 6.283) * math.sin(y * 5.5 + t * 1.7);
      var disp = w1 * (0.07 + level * 0.55) + w2 * (0.015 + level * 0.20);
      disp += s.spin * 0.04 * math.sin(r * 40.0 + t * 6.0);
      if (len > 0) {
        final k = 1 + disp / len;
        x *= k; y *= k; z *= k;
      }
      x *= scale; y *= scale; z *= scale;
      final rx = m[0] * x + m[1] * y + m[2] * z;
      final ry = m[3] * x + m[4] * y + m[5] * z;
      final rz = m[6] * x + m[7] * y + m[8] * z;
      final depth = _cam - rz;
      if (depth <= 0.1) continue;
      final px = cx + rx * f / depth;
      final py = cy - ry * f / depth;
      final sz = baseSize * (0.55 + r * 0.9 + level * 0.9) * (5.0 / depth);
      final a = (0.38 + r * 0.6 + disp * 1.6 + level * 0.35).clamp(0.05, 1.0);
      final ai = ((a - 0.05) / 0.95 * (_nA - 1)).round().clamp(0, _nA - 1).toInt();
      final si = ((sz - 1.0) / 3.0 * (_nS - 1)).round().clamp(0, _nS - 1).toInt();
      buckets[ai * _nS + si]
        ..add(px)
        ..add(py);
    }
    for (var ai = 0; ai < _nA; ai++) {
      final a = 0.05 + ai / (_nA - 1) * 0.95;
      for (var si = 0; si < _nS; si++) {
        final b = buckets[ai * _nS + si];
        if (b.isEmpty) continue;
        final sz = 1.0 + si / (_nS - 1) * 3.0;
        // на ПК точка мягкая (яркий центр, прозрачный край) — здесь рисуем только её яркую середину
        canvas.drawRawPoints(
          ui.PointMode.points,
          Float32List.fromList(b),
          Paint()
            ..blendMode = BlendMode.plus
            ..strokeCap = StrokeCap.round
            ..isAntiAlias = true
            ..strokeWidth = math.max(0.7, sz * unit * 0.5)
            ..color = rgb(0.75 + a * 0.7, a * 0.8),
        );
      }
    }
  }

  @override
  bool shouldRepaint(covariant _OrbPainter old) => false;
}
