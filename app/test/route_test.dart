import 'package:flutter_test/flutter_test.dart';
import 'package:jarvis_app/local_commands.dart';
import 'package:jarvis_app/route_screen.dart';

void main() {
  group('раскраска маршрута по пробкам', () {
    test('интервалы Google идут подряд — куски те же', () {
      expect(routePieces(10, [
        [0, 4, 0],
        [4, 7, 2],
        [7, 9, 1],
      ]), [(0, 4, 0), (4, 7, 2), (7, 9, 1)]);
    });

    test('пропуски и хвост без данных — отдельные куски без цвета пробок', () {
      expect(routePieces(10, [
        [2, 5, 1],
      ]), [(0, 2, -1), (2, 5, 1), (5, 9, -1)]);
    });

    test('лишние индексы обрезаются, пустые и перекрытые пропускаются', () {
      expect(routePieces(5, [
        [3, 99, 2],
        [0, 3, 0],
        [1, 2, 1],
        [4, 4, 0],
      ]), [(0, 3, 0), (3, 4, 2)]);
    });

    test('без раскраски — одна линия без цвета пробок', () {
      expect(routePieces(6, []), [(0, 5, -1)]);
    });
  });

  test('карта маршрута: до дома, домой, на работу, по адресу', () {
    expect(routeTarget('покажи маршрут до дома'), 'дома');
    expect(routeTarget('покажи маршрут домой'), 'дома');
    expect(routeTarget('сколько ехать домой и какие пробки'), 'дома');
    expect(routeTarget('какие пробки до дома'), 'дома');
    expect(routeTarget('сколько ехать на работу'), 'работу');
    expect(routeTarget('сколько ехать до вилонова 17'), 'вилонова 17');
    expect(routeTarget('поехали домой'), null);
  });

  test('навигатор: до дома, домой, по адресу', () {
    expect(naviTarget('навигатор до дома'), 'дома');
    expect(naviTarget('запусти навигатор домой'), 'дома');
    expect(naviTarget('навигатор до вилонова 17'), 'вилонова 17');
    expect(naviTarget('маршрут до вилонова 17'), null);
  });
}
