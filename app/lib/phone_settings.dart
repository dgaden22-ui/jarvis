import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'call_digest.dart';
import 'lock.dart';
import 'native.dart';
import 'ui.dart';

/// «Ещё → Телефон и голос»: слово «Джарвис», разрешения на функции телефона, настройки iQOO.
class PhoneSettingsScreen extends StatefulWidget {
  const PhoneSettingsScreen({super.key});
  @override
  State<PhoneSettingsScreen> createState() => _PhoneSettingsState();
}

class _Perm {
  final String title, why;
  final List<Permission> perms;
  const _Perm(this.title, this.why, this.perms);
}

const _runtime = [
  _Perm('Микрофон', 'слышать «Джарвис» и команды', [Permission.microphone]),
  _Perm('Уведомления', 'показывать, что Джарвис слушает, и ответы', [Permission.notification]),
  _Perm('Контакты', 'находить, кому позвонить или написать', [Permission.contacts]),
  _Perm('Звонки', 'звонить, перезванивать, отвечать и сбрасывать, пропущенные', [Permission.phone]),
  _Perm('SMS', 'отправлять SMS', [Permission.sms]),
  _Perm('Календарь', 'добавлять и читать события', [Permission.calendarFullAccess]),
  _Perm('Местоположение', '«где я», маршруты', [Permission.locationWhenInUse]),
];

class _Special {
  final String key, title, why;
  const _Special(this.key, this.title, this.why);
}

const _special = [
  _Special('overlay', 'Поверх других окон', 'чтобы по слову «Джарвис» экран открывался сам из фона'),
  _Special('battery', 'Без ограничений батареи', 'чтобы Android не выключал слух в фоне'),
  _Special('notif_listener', 'Чтение уведомлений', '«что пришло?», «что написал Петров?», траты по уведомлениям банков'),
  _Special('dnd', 'Режим «Не беспокоить»', 'включать тишину и беззвучный голосом'),
  _Special('write_settings', 'Изменение настроек', 'яркость экрана голосом'),
  _Special('assistant', 'Цифровой помощник', 'долгое нажатие кнопки питания: «Обвести» экран или голос'),
];

class _PhoneSettingsState extends State<PhoneSettingsScreen> with WidgetsBindingObserver {
  bool _on = false;
  String _mode = 'screen';
  bool _orb = true;
  bool _agentNotice = true;
  String _assist = 'circle';
  final _home = TextEditingController();
  final _work = TextEditingController();
  Map<String, dynamic> _st = {};
  Map<String, bool> _sp = {};
  final Map<String, bool> _rt = {};
  Timer? _t;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    native.wakeEnabled().then((v) => setState(() => _on = v));
    native.wakeMode().then((v) => setState(() => _mode = v));
    native.agentNotice().then((v) => mounted ? setState(() => _agentNotice = v) : null);
    native.orbOverlay().then((v) => setState(() => _orb = v));
    native.assistMode().then((v) => setState(() => _assist = v));
    SharedPreferences.getInstance().then((p) {
      _home.text = p.getString('addr_home') ?? '';
      _work.text = p.getString('addr_work') ?? '';
    });
    _refresh();
    _t = Timer.periodic(const Duration(seconds: 2), (_) => _status());
  }

  @override
  void dispose() {
    _home.dispose();
    _work.dispose();
    _t?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    if (s == AppLifecycleState.resumed) _refresh(); // вернулись из настроек — обновить галочки
  }

  Future<void> _status() async {
    final st = await native.wakeStatus();
    if (mounted) setState(() => _st = st);
  }

  Future<void> _refresh() async {
    for (final p in _runtime) {
      var ok = true;
      for (final x in p.perms) {
        ok = ok && await x.isGranted;
      }
      _rt[p.title] = ok;
    }
    final sp = await native.special();
    await _status();
    if (mounted) setState(() => _sp = sp);
  }

  Future<void> _saveAddr(String key, TextEditingController c) async {
    final v = c.text.trim();
    (await SharedPreferences.getInstance()).setString(key, v);
    if (v.isEmpty) return;
    final r = await native.phone('geocache', [v]);
    if (mounted) toast(context, r.ok ? 'Запомнил. ${key == 'addr_home' ? '«Джарвис, домой»' : '«Джарвис, на работу»'} — построит маршрут' : r.text);
  }

  Widget _addr(String label, String key, TextEditingController c) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: TextField(
          controller: c,
          textInputAction: TextInputAction.done,
          decoration: InputDecoration(
            labelText: label,
            hintText: 'Город, улица, дом',
            isDense: true,
            suffixIcon: IconButton(icon: const Icon(Icons.check), onPressed: () => _saveAddr(key, c)),
          ),
          onSubmitted: (_) => _saveAddr(key, c),
        ),
      );

  Future<void> _askAll() async {
    await [for (final p in _runtime) ...p.perms].request();
    await _refresh();
    native.syncContacts(force: true);
  }

  Future<void> _toggle(bool v) async {
    if (v && !await Permission.microphone.isGranted) {
      if (!(await Permission.microphone.request()).isGranted) {
        if (mounted) toast(context, 'Без микрофона Джарвис не услышит своё имя');
        return;
      }
      await Permission.notification.request();
    }
    await native.setWake(v);
    setState(() => _on = v);
    _status();
  }

  Widget _row(String title, String why, bool ok, VoidCallback onTap) => ListTile(
        dense: true,
        leading: Icon(ok ? Icons.check_circle : Icons.radio_button_unchecked, color: ok ? kGood : kMuted),
        title: Text(title),
        subtitle: Text(why, style: const TextStyle(color: kMuted, fontSize: 12)),
        trailing: ok ? null : const Icon(Icons.chevron_right),
        onTap: ok ? null : onTap,
      );

  @override
  Widget build(BuildContext context) {
    final state = '${_st['state'] ?? ''}';
    return Scaffold(
      appBar: AppBar(title: const Text('Телефон и голос')),
      body: ListView(
        padding: const EdgeInsets.all(12),
        children: [
          Card(
            child: SwitchListTile(
              value: _on,
              onChanged: _toggle,
              title: const Text('Слушать «Джарвис»'),
              subtitle: Text(_on ? (state.isEmpty ? 'Запускаю…' : state) : 'Выключено — Джарвис откроется только кнопкой',
                  style: const TextStyle(fontSize: 12)),
            ),
          ),
          Card(
            child: AnimatedBuilder(
              animation: appLock,
              builder: (context, _) => SwitchListTile(
                value: appLock.enabled,
                onChanged: (v) async {
                  final ok = await appLock.setEnabled(v);
                  if (!ok && context.mounted) toast(context, 'Не подтверждено — оставил как было');
                },
                title: const Text('Отпечаток для важных разделов'),
                subtitle: const Text('«Финансы», «Камеры», «Мои траты» и задачи агенту открываются по отпечатку '
                    'или коду телефона. После проверки три минуты не переспрашивает.',
                    style: TextStyle(fontSize: 12)),
              ),
            ),
          ),
          Card(
            child: SwitchListTile(
              value: _agentNotice,
              onChanged: (v) async {
                setState(() => _agentNotice = v);
                await native.setAgentNotice(v);
              },
              title: const Text('Работа агента в шторке'),
              subtitle: const Text('Пока агент занят: этап, время, кнопка «Остановить» и ответы на его вопросы.',
                  style: TextStyle(fontSize: 12)),
            ),
          ),
          if (_on)
            Card(
              child: SwitchListTile(
                value: _orb,
                onChanged: (v) async {
                  await native.setOrbOverlay(v);
                  setState(() => _orb = v);
                  if (v && _sp['overlay'] != true) native.openSettings('overlay');
                },
                title: const Text('Отвечать шаром поверх экрана'),
                subtitle: const Text('Не открывать приложение: внизу экрана появится шар, ответит и погаснет. '
                    'Нужно разрешение «Поверх других окон».', style: TextStyle(fontSize: 12)),
              ),
            ),
          if (_on)
            Card(
              child: Column(children: [
                for (final m in const [
                  ['screen', 'Когда включён экран', 'Экономно: с выключенным экраном не слушает'],
                  ['car', 'В машине и в наушниках', 'Когда подключён Bluetooth-звук'],
                  ['charging', 'На зарядке', 'Дома на зарядке, в машине на проводе'],
                  ['always', 'Всегда', 'Даже с выключенным экраном — расходует батарею заметнее'],
                ])
                  RadioListTile<String>(
                    dense: true,
                    value: m[0],
                    groupValue: _mode,
                    title: Text(m[1]),
                    subtitle: Text(m[2], style: const TextStyle(color: kMuted, fontSize: 12)),
                    onChanged: (v) async {
                      if (v == null) return;
                      setState(() => _mode = v);
                      await native.setWakeMode(v);
                      _status();
                    },
                  ),
              ]),
            ),
          const Padding(
            padding: EdgeInsets.fromLTRB(8, 4, 8, 10),
            child: Text(
              'Имя распознаётся прямо на телефоне, без интернета (в первый раз скачается 45 МБ). '
              'При заряде меньше 15% слух сам ставится на паузу. '
              'Ещё способы позвать: плитка «Джарвис» в шторке, виджет на рабочем столе, кнопка помощника.',
              style: TextStyle(color: kMuted, fontSize: 12),
            ),
          ),
          const SectionTitle('Джарвис поверх приложений'),
          const A11yCard(),
          const CallDigestSetting(),
          const SectionTitle('Обвести экран'),
          Card(
            child: Column(children: [
              if (_sp['assistant'] != true)
                ListTile(
                  dense: true,
                  leading: const Icon(Icons.warning_amber_rounded, color: Colors.amber),
                  title: const Text('Назначьте Джарвиса цифровым помощником'),
                  subtitle: const Text('Настройки → Приложения по умолчанию → Цифровой помощник → Джарвис. '
                      'Там же включите «Анализ текста на экране» и «Использовать снимок экрана».',
                      style: TextStyle(color: kMuted, fontSize: 12)),
                  trailing: const Icon(Icons.open_in_new, size: 18),
                  onTap: () => native.openSettings('assistant'),
                ),
              for (final m in const [
                ['circle', 'Кнопка питания — «Обвести»', 'Обведите текст: копировать, перевести, спросить, позвонить, в календарь, 1С'],
                ['voice', 'Кнопка питания — голос', 'Как раньше: шар слушает команду'],
              ])
                RadioListTile<String>(
                  dense: true,
                  value: m[0],
                  groupValue: _assist,
                  title: Text(m[1]),
                  subtitle: Text(m[2], style: const TextStyle(color: kMuted, fontSize: 12)),
                  onChanged: (v) async {
                    if (v == null) return;
                    setState(() => _assist = v);
                    await native.setAssistMode(v);
                  },
                ),
              ListTile(
                dense: true,
                leading: const Icon(Icons.gesture),
                title: const Text('Попробовать «Обвести»'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () async {
                  if (!await native.circle() && mounted) toast(context, 'Сначала назначьте Джарвиса цифровым помощником');
                },
              ),
            ]),
          ),
          const Padding(
            padding: EdgeInsets.fromLTRB(8, 4, 8, 10),
            child: Text(
              'Ещё способы: долгое нажатие на шар, фраза «Джарвис, что на экране», плитка «Обвести» в шторке '
              '(Изменить плитки → перетащите «Обвести»). Текст берётся прямо из приложения; если это картинка — '
              'распознаётся на компьютере (Яндекс). «Спросить» отправляет Джарвису и текст, и картинку.',
              style: TextStyle(color: kMuted, fontSize: 12),
            ),
          ),
          const SectionTitle('Дом и работа'),
          _addr('Дом', 'addr_home', _home),
          _addr('Работа (клиника)', 'addr_work', _work),
          const Text('«Джарвис, домой» / «на работу» строит маршрут в Яндекс Навигаторе (в машине — в навигаторе Android Auto). '
              'Адрес запоминается с координатами, поэтому работает и без интернета.',
              style: TextStyle(color: kMuted, fontSize: 12)),
          const SectionTitle('Разрешения'),
          for (final p in _runtime) _row(p.title, p.why, _rt[p.title] == true, () async {
            final st = await p.perms.first.request();
            if (st.isPermanentlyDenied) await openAppSettings();
            _refresh();
          }),
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: FilledButton.tonal(onPressed: _askAll, child: const Text('Запросить все разрешения сразу')),
          ),
          const SectionTitle('Особые разрешения (в настройках телефона)'),
          for (final x in _special)
            _row(x.title, x.why, _sp[x.key] == true, () => native.openSettings(x.key)),
          const Padding(
            padding: EdgeInsets.fromLTRB(8, 4, 8, 4),
            child: Text(
              'Если «Чтение уведомлений» не включается («Ограниченная настройка»): Настройки → Приложения → Джарвис → '
              '⋮ вверху справа → «Разрешить ограниченные настройки», затем включите снова.',
              style: TextStyle(color: kMuted, fontSize: 12),
            ),
          ),
          const SectionTitle('iQOO / vivo: чтобы слух не выключался'),
          ListTile(
            dense: true,
            leading: const Icon(Icons.rocket_launch_outlined),
            title: const Text('Автозапуск'),
            subtitle: const Text('Разрешите Джарвису автозапуск', style: TextStyle(color: kMuted, fontSize: 12)),
            trailing: const Icon(Icons.open_in_new, size: 18),
            onTap: () => native.openSettings('autostart'),
          ),
          ListTile(
            dense: true,
            leading: const Icon(Icons.battery_charging_full),
            title: const Text('Работа в фоне'),
            subtitle: const Text('Батарея → «Высокое энергопотребление в фоне» → Джарвис: разрешить',
                style: TextStyle(color: kMuted, fontSize: 12)),
            trailing: const Icon(Icons.open_in_new, size: 18),
            onTap: () => native.openSettings('bg_power'),
          ),
          const Padding(
            padding: EdgeInsets.fromLTRB(8, 4, 8, 20),
            child: Text(
              'И ещё: откройте список недавних приложений, потяните карточку Джарвиса вниз и нажмите замок — '
              'так OriginOS не закроет его при очистке.',
              style: TextStyle(color: kMuted, fontSize: 12),
            ),
          ),
        ],
      ),
    );
  }
}


/// Служба спецвозможностей «Джарвис поверх приложений» (08.12.2026): вставка ответа, подсказки карты и суммы,
/// действия в приложениях, обучение по демонстрации.
class A11yCard extends StatefulWidget {
  const A11yCard({super.key});
  @override
  State<A11yCard> createState() => _A11yCardState();
}

class _A11yCardState extends State<A11yCard> with WidgetsBindingObserver {
  static const _ch = MethodChannel('jarvis/native');
  bool _on = false, _hints = true;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _check();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    if (s == AppLifecycleState.resumed) _check();
  }

  Future<void> _check() async {
    final on = await _ch.invokeMethod<bool>('a11y.status').catchError((_) => false) ?? false;
    final p = await SharedPreferences.getInstance();
    if (mounted) setState(() {
      _on = on;
      _hints = p.getBool('a11y_hints') ?? true;
    });
  }

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Column(children: [
        ListTile(
          dense: true,
          leading: Icon(_on ? Icons.check_circle : Icons.accessibility_new, color: _on ? kGood : Colors.amber),
          title: Text(_on ? 'Включено' : 'Включите в спецвозможностях'),
          subtitle: const Text(
              'Вставляет выбранный ответ в поле, подсказывает карту и сумму из переписки при открытии банка, '
              'выполняет действия в приложениях (останавливается перед оплатой и отправкой), запоминает показанные действия. '
              'Маленькая кнопка поверх экрана открывает панель: Сказать, Обвести, В заметки, Ответить, Проверить. '
              'Если переключатель серый: «О приложении» → ⋮ → «Разрешить ограниченные настройки».',
              style: TextStyle(color: kMuted, fontSize: 12)),
          trailing: const Icon(Icons.open_in_new, size: 18),
          onTap: () => _ch.invokeMethod('a11y.open'),
        ),
        SwitchListTile(
          dense: true,
          value: _hints,
          title: const Text('Подсказки карты и суммы в банке'),
          subtitle: const Text('Номер держится только на телефоне 10 минут и никуда не отправляется',
              style: TextStyle(color: kMuted, fontSize: 12)),
          onChanged: (v) async {
            setState(() => _hints = v);
            (await SharedPreferences.getInstance()).setBool('a11y_hints', v);
          },
        ),
      ]),
    );
  }
}
