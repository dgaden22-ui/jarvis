import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:webview_flutter/webview_flutter.dart';

import 'api.dart';
import 'browser_screen.dart';
import 'ui.dart';

/// Браузер на самом телефоне (WebView): быстрый, мобильные версии сайтов, ничего не повторяет на компьютере.
/// Вкладки, поиск Google (можно сменить), история и закладки на телефоне, блокировка рекламы, версия для ПК,
/// скачивание файлов, «Джарвису» — передать страницу в браузер Джарвиса на ПК с заданием.
/// Прежний вид «экран браузера на ПК» — в меню.

// ---------------------------------------------------------------- настройки
class PbSettings {
  String engine = 'google';
  bool adblock = true;
  String home = '';

  static const engines = {
    'google': ('Google', 'https://www.google.com/search?q=', 'https://www.google.com'),
    'yandex': ('Яндекс', 'https://ya.ru/search/?text=', 'https://ya.ru'),
    'ddg': ('DuckDuckGo', 'https://duckduckgo.com/?q=', 'https://duckduckgo.com'),
  };

  String get homeUrl => home.isNotEmpty ? home : (engines[engine] ?? engines['google']!).$3;
  String search(String q) => '${(engines[engine] ?? engines['google']!).$2}${Uri.encodeQueryComponent(q)}';

  Future<void> load() async {
    final p = await SharedPreferences.getInstance();
    engine = p.getString('pb_engine') ?? 'google';
    adblock = p.getBool('pb_adblock') ?? true;
    home = p.getString('pb_home') ?? '';
  }

  Future<void> save() async {
    final p = await SharedPreferences.getInstance();
    await p.setString('pb_engine', engine);
    await p.setBool('pb_adblock', adblock);
    await p.setString('pb_home', home);
  }
}

final pbSettings = PbSettings();

// ---------------------------------------------------------------- история и закладки на телефоне
class PbStore {
  static const _hKey = 'pb_history', _bKey = 'pb_bookmarks';
  static const _max = 3000;

  static Future<List<Map<String, dynamic>>> _read(String k) async {
    final p = await SharedPreferences.getInstance();
    try {
      return [for (final x in (jsonDecode(p.getString(k) ?? '[]') as List)) Map<String, dynamic>.from(x)];
    } catch (_) {
      return [];
    }
  }

  static Future<void> _write(String k, List<Map<String, dynamic>> v) async {
    final p = await SharedPreferences.getInstance();
    await p.setString(k, jsonEncode(v));
  }

  static Future<void> visit(String url, String title) async {
    if (!url.startsWith('http')) return;
    final h = await _read(_hKey);
    final now = DateTime.now().millisecondsSinceEpoch / 1000;
    if (h.isNotEmpty && h.last['url'] == url) {
      h.last['t'] = now;
      if (title.isNotEmpty) h.last['title'] = title;
    } else {
      h.add({'url': url, 'title': title, 't': now});
    }
    await _write(_hKey, h.length > _max ? h.sublist(h.length - _max) : h);
  }

  static Future<List<Map<String, dynamic>>> history(String q) async {
    final h = await _read(_hKey);
    final s = q.trim().toLowerCase();
    return [
      for (final x in h.reversed)
        if (s.isEmpty || '${x['title']}'.toLowerCase().contains(s) || '${x['url']}'.toLowerCase().contains(s)) x
    ];
  }

  static Future<void> removeHistory(String url) async =>
      _write(_hKey, (await _read(_hKey)).where((x) => x['url'] != url).toList());

  static Future<void> clearHistory({double since = 0}) async =>
      _write(_hKey, since <= 0 ? [] : (await _read(_hKey)).where((x) => ((x['t'] as num?) ?? 0) < since).toList());

  static Future<List<Map<String, dynamic>>> bookmarks() => _read(_bKey);

  static Future<bool> toggleBookmark(String url, String title) async {
    final b = await _read(_bKey);
    final i = b.indexWhere((x) => x['url'] == url);
    if (i >= 0) {
      b.removeAt(i);
      await _write(_bKey, b);
      return false;
    }
    b.insert(0, {'url': url, 'title': title.isEmpty ? url : title});
    await _write(_bKey, b);
    return true;
  }

  static Future<bool> isBookmarked(String url) async => (await _read(_bKey)).any((x) => x['url'] == url);
}

// ---------------------------------------------------------------- блокировка рекламы
/// WebView на Android не принимает расширения вроде AdBlock, поэтому блокировка своя:
/// не пускаем переходы и всплывающие окна на рекламные адреса и прячем рекламные блоки на странице.
class AdBlock {
  static const hosts = [
    'doubleclick.net', 'googlesyndication.com', 'googleadservices.com', 'adservice.google', 'googletagservices.com',
    'an.yandex.ru', 'yandexadexchange.net', 'adfox.ru', 'adfox.yandex.ru', 'adriver.ru', 'mytarget.ru', 'ad.mail.ru',
    'r.mradx.net', 'adnxs.com', 'criteo.com', 'criteo.net', 'taboola.com', 'outbrain.com', 'popads.net', 'propellerads',
    'exoclick.com', 'adsterra', 'mgid.com', 'smi2.ru', 'betweendigital.com', 'otm-r.com', 'buzzoola.com', 'adhigh.net',
    'moevideo', 'videonow.ru', 'admitad.com', 'onclickads', 'clickadu', 'trafficstars', 'adskeeper', 'directadvert.ru',
  ];

  static bool isAd(String url) {
    final h = (Uri.tryParse(url)?.host ?? '').toLowerCase();
    return h.isNotEmpty && hosts.any((x) => h == x || h.endsWith('.$x') || h.contains(x));
  }

  static String get script => '''
(function(){
  if (window.__jarvisAB) return; window.__jarvisAB = 1;
  var H = ${jsonEncode(hosts)};
  var bad = function(u){ try { var h = new URL(u, location.href).hostname.toLowerCase();
    return H.some(function(x){ return h === x || h.endsWith('.' + x) || h.indexOf(x) >= 0; }); } catch(e) { return false; } };
  var css = '.adsbygoogle,ins.adsbygoogle,[id^="google_ads"],[id^="div-gpt-ad"],[id^="yandex_rtb"],[id^="adfox"],[class*="adfox"],'
    + '[data-ad-slot],[data-adfox],[data-google-query-id],.ad-banner,.ad_banner,.banner-ad,.advert,.advertisement,'
    + '[class^="ad-"],[class*=" ad-"],[id^="ad-"],[id^="ad_"],[class*="sponsored"],[aria-label="Реклама"],'
    + 'iframe[src*="doubleclick"],iframe[src*="googlesyndication"],iframe[src*="an.yandex"],iframe[src*="adfox"]'
    + '{display:none!important;visibility:hidden!important;height:0!important;min-height:0!important}';
  var st = document.createElement('style'); st.textContent = css;
  (document.head || document.documentElement).appendChild(st);
  var clean = function(root){
    (root || document).querySelectorAll('iframe,script[src],img[src]').forEach(function(n){
      if (bad(n.src || '')) n.remove(); });
  };
  clean();
  new MutationObserver(function(m){ m.forEach(function(r){ r.addedNodes.forEach(function(n){
    if (n.nodeType !== 1) return;
    if ((n.tagName === 'IFRAME' || n.tagName === 'SCRIPT' || n.tagName === 'IMG') && bad(n.src || '')) { n.remove(); return; }
    if (n.querySelectorAll) clean(n); }); }); }).observe(document.documentElement, {childList:true, subtree:true});
  var wo = window.open;
  window.open = function(u){ if (!u || bad(u)) return null; JarvisTabs.postMessage(String(new URL(u, location.href))); return null; };
})();
''';

  /// Без блокировки: окна, которые сайт открывает (window.open), — в новую вкладку.
  static const popupsOnly = '''
(function(){ if (window.__jarvisPop) return; window.__jarvisPop = 1;
  window.open = function(u){ if (u) JarvisTabs.postMessage(String(new URL(u, location.href))); return null; }; })();
''';
}

// ---------------------------------------------------------------- вкладка
class _Tab {
  final WebViewController c;
  String url = '';
  String title = '';
  int progress = 100;
  bool desktop = false;
  _Tab(this.c);
}

const _desktopUA =
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
final _fileRe = RegExp(r'\.(pdf|docx?|xlsx?|pptx?|zip|rar|7z|apk|txt|csv|stl|dcm|mp3|mp4)(\?|#|$)', caseSensitive: false);

class PhoneBrowser extends StatefulWidget {
  final String? url;
  const PhoneBrowser({super.key, this.url});
  @override
  State<PhoneBrowser> createState() => _PhoneBrowserState();
}

class _PhoneBrowserState extends State<PhoneBrowser> {
  final List<_Tab> _tabs = [];
  int _cur = 0;
  final _addr = TextEditingController();
  final _addrFocus = FocusNode();
  bool _ready = false, _starred = false;

  _Tab get _t => _tabs[_cur];

  @override
  void initState() {
    super.initState();
    _init();
  }

  Future<void> _init() async {
    await pbSettings.load();
    var u = widget.url;
    if (u == null || u.isEmpty) {
      final p = await SharedPreferences.getInstance();
      u = p.getString('phone_browser_last') ?? '';
    }
    _newTab(u.isEmpty ? pbSettings.homeUrl : u);
    if (mounted) setState(() => _ready = true);
  }

  @override
  void dispose() {
    _addr.dispose();
    _addrFocus.dispose();
    super.dispose();
  }

  String _toUrl(String s) {
    s = s.trim();
    if (s.isEmpty) return pbSettings.homeUrl;
    if (RegExp(r'^[a-z]+://', caseSensitive: false).hasMatch(s)) return s;
    if (!s.contains(' ') && RegExp(r'^[\w.-]+\.[a-zа-яё]{2,}(:\d+)?(/.*)?$', caseSensitive: false).hasMatch(s)) {
      return 'https://$s';
    }
    return pbSettings.search(s);
  }

  void _newTab(String url) {
    late final _Tab tab;
    final c = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(const Color(0xFF020A12))
      ..addJavaScriptChannel('JarvisTabs', onMessageReceived: (m) {
        if (mounted && m.message.startsWith('http')) _newTab(m.message);
      });
    tab = _Tab(c);
    c.setNavigationDelegate(NavigationDelegate(
      onNavigationRequest: (req) {
        if (pbSettings.adblock && AdBlock.isAd(req.url)) return NavigationDecision.prevent;
        final u = req.url;
        if (!u.startsWith('http') && !u.startsWith('about:') && !u.startsWith('data:') && !u.startsWith('blob:')) {
          return NavigationDecision.prevent; // intent://, market:// и т.п. — не уходим из приложения
        }
        if (req.isMainFrame && _fileRe.hasMatch(Uri.tryParse(u)?.path ?? '')) {
          _download(u);
          return NavigationDecision.prevent;
        }
        return NavigationDecision.navigate;
      },
      onProgress: (p) {
        tab.progress = p;
        if (mounted && identical(tab, _t)) setState(() {});
      },
      onPageStarted: (u) {
        tab.url = u;
        if (identical(tab, _t)) _showAddr(u);
      },
      onUrlChange: (ch) {
        final u = ch.url ?? '';
        if (u.isEmpty) return;
        tab.url = u;
        if (identical(tab, _t)) _showAddr(u);
      },
      onPageFinished: (u) async {
        tab.url = u;
        try {
          await c.runJavaScript(pbSettings.adblock ? AdBlock.script : AdBlock.popupsOnly);
        } catch (_) {}
        tab.title = (await c.getTitle()) ?? '';
        if (identical(tab, _t)) _showAddr(u);
        PbStore.visit(u, tab.title);
        final p = await SharedPreferences.getInstance();
        await p.setString('phone_browser_last', u);
      },
    ));
    _tabs.add(tab);
    _cur = _tabs.length - 1;
    final first = _toUrl(url);
    tab.url = first;
    _showAddr(first);
    c.loadRequest(Uri.parse(first));
    if (mounted) setState(() {});
  }

  Future<void> _showAddr(String u) async {
    if (!_addrFocus.hasFocus) _addr.text = u;
    final s = await PbStore.isBookmarked(u);
    if (mounted) setState(() => _starred = s);
  }

  void _open(String s) {
    _addrFocus.unfocus();
    final u = _toUrl(s);
    _t.url = u;
    _showAddr(u);
    _t.c.loadRequest(Uri.parse(u));
  }

  void _switch(int i) {
    setState(() => _cur = i);
    _showAddr(_t.url);
  }

  void _closeTab(int i) {
    if (_tabs.length == 1) {
      _open(pbSettings.homeUrl);
      return;
    }
    setState(() {
      _tabs.removeAt(i);
      if (_cur >= _tabs.length) _cur = _tabs.length - 1;
    });
    _showAddr(_t.url);
  }

  Future<void> _download(String url) async {
    var name = 'файл';
    try {
      final seg = Uri.parse(url).pathSegments;
      if (seg.isNotEmpty && seg.last.isNotEmpty) name = Uri.decodeComponent(seg.last);
    } catch (_) {}
    if (mounted) toast(context, 'Скачиваю $name…');
    try {
      final r = await http.get(Uri.parse(url)).timeout(const Duration(minutes: 3));
      if (r.statusCode >= 400) throw Exception('сайт ответил ${r.statusCode}');
      final dir = await getApplicationDocumentsDirectory();
      final f = File('${dir.path}/Загрузки/$name');
      await f.parent.create(recursive: true);
      await f.writeAsBytes(r.bodyBytes);
      if (!mounted) return;
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(SnackBar(
          content: Text('Скачано: $name'),
          action: SnackBarAction(label: 'Открыть', onPressed: () => OpenFilex.open(f.path)),
        ));
    } catch (e) {
      if (mounted) toast(context, 'Не скачалось: $e');
    }
  }

  Future<void> _toggleStar() async {
    final on = await PbStore.toggleBookmark(_t.url, _t.title);
    if (mounted) {
      setState(() => _starred = on);
      toast(context, on ? 'Добавил в закладки' : 'Убрал из закладок');
    }
  }

  Future<void> _desktop() async {
    _t.desktop = !_t.desktop;
    await _t.c.setUserAgent(_t.desktop ? _desktopUA : null);
    await _t.c.reload();
    if (mounted) {
      setState(() {});
      toast(context, _t.desktop ? 'Версия для компьютера' : 'Мобильная версия');
    }
  }

  Future<void> _fromPc() async {
    try {
      final r = await api.call('browser_state', {}, 15);
      final u = r is Map ? '${r['url'] ?? ''}' : '';
      if (u.isEmpty || u == 'about:blank') {
        if (mounted) toast(context, 'В браузере Джарвиса на компьютере ничего не открыто');
        return;
      }
      _newTab(u);
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
  }

  Future<void> _toJarvis() async {
    final cur = (await _t.c.currentUrl()) ?? _t.url;
    if (!mounted) return;
    final task = TextEditingController();
    final quick = ['Перескажи эту страницу', 'Найди здесь цены и сравни', 'Сохрани главное в заметки', 'Скачай документ с этой страницы'];
    final res = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      backgroundColor: kPanel,
      builder: (ctx) => Padding(
        padding: EdgeInsets.fromLTRB(16, 14, 16, MediaQuery.of(ctx).viewInsets.bottom + 16),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Text('Передать страницу Джарвису', style: TextStyle(fontWeight: FontWeight.w600)),
          const SizedBox(height: 4),
          Text(_t.title.isNotEmpty ? _t.title : cur,
              maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: kMuted, fontSize: 12)),
          const SizedBox(height: 10),
          Wrap(spacing: 6, runSpacing: 6, children: [
            for (final q in quick)
              ActionChip(label: Text(q, style: const TextStyle(fontSize: 12)), onPressed: () => Navigator.pop(ctx, q)),
          ]),
          const SizedBox(height: 8),
          TextField(
            controller: task,
            textInputAction: TextInputAction.send,
            decoration: const InputDecoration(hintText: 'Или своё задание по этой странице'),
            onSubmitted: (v) => Navigator.pop(ctx, v.trim()),
          ),
          const SizedBox(height: 8),
          Row(children: [
            TextButton(onPressed: () => Navigator.pop(ctx, ''), child: const Text('Только открыть на ПК')),
            const Spacer(),
            FilledButton(onPressed: () => Navigator.pop(ctx, task.text.trim()), child: const Text('Поручить')),
          ]),
        ]),
      ),
    );
    if (res == null) return;
    try {
      await api.call('browser_open', {'url': cur}, 60);
      if (res.isNotEmpty) {
        final say = await browserState.task('$res. Страница уже открыта в браузере: $cur');
        if (mounted) toast(context, say);
      } else if (mounted) {
        toast(context, 'Открыл в браузере Джарвиса на компьютере');
      }
    } catch (e) {
      if (mounted) toast(context, '$e');
    }
  }

  Future<void> _showTabs() async {
    final pick = await showModalBottomSheet<int>(
      context: context,
      backgroundColor: kPanel,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => SafeArea(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            ListTile(
              leading: const Icon(Icons.add, color: kAccent),
              title: const Text('Новая вкладка'),
              onTap: () => Navigator.pop(ctx, -1),
            ),
            Flexible(
              child: ListView(shrinkWrap: true, children: [
                for (var i = 0; i < _tabs.length; i++)
                  ListTile(
                    selected: i == _cur,
                    leading: Icon(i == _cur ? Icons.tab : Icons.tab_unselected, size: 20),
                    title: Text(_tabs[i].title.isEmpty ? _tabs[i].url : _tabs[i].title,
                        maxLines: 1, overflow: TextOverflow.ellipsis),
                    subtitle: Text(Uri.tryParse(_tabs[i].url)?.host ?? '', style: const TextStyle(fontSize: 11)),
                    trailing: IconButton(
                      icon: const Icon(Icons.close, size: 18),
                      onPressed: () {
                        _closeTab(i);
                        set(() {});
                        if (_tabs.length == 1) Navigator.pop(ctx);
                      },
                    ),
                    onTap: () => Navigator.pop(ctx, i),
                  ),
              ]),
            ),
          ]),
        ),
      ),
    );
    if (pick == null) return;
    if (pick == -1) {
      _newTab(pbSettings.homeUrl);
    } else if (pick < _tabs.length) {
      _switch(pick);
    }
  }

  Future<void> _lists() async {
    final url = await Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => const PbHistoryPage()));
    if (url != null && url.isNotEmpty) _open(url);
  }

  Future<void> _settings() async {
    await showModalBottomSheet(
      context: context,
      backgroundColor: kPanel,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              const Text('Настройки браузера', style: TextStyle(fontWeight: FontWeight.w600)),
              const SizedBox(height: 10),
              const Text('Поиск', style: TextStyle(color: kMuted, fontSize: 12)),
              const SizedBox(height: 4),
              SegmentedButton<String>(
                segments: [
                  for (final e in PbSettings.engines.entries) ButtonSegment(value: e.key, label: Text(e.value.$1)),
                ],
                selected: {pbSettings.engine},
                onSelectionChanged: (v) {
                  set(() => pbSettings.engine = v.first);
                  pbSettings.save();
                },
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Блокировать рекламу'),
                subtitle: const Text('Рекламные блоки, баннеры и всплывающие окна', style: TextStyle(fontSize: 12)),
                value: pbSettings.adblock,
                onChanged: (v) {
                  set(() => pbSettings.adblock = v);
                  pbSettings.save();
                },
              ),
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Домашняя страница'),
                subtitle: Text(pbSettings.home.isEmpty ? 'страница поиска' : pbSettings.home,
                    maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 12)),
                trailing: TextButton(
                  onPressed: () {
                    set(() => pbSettings.home = pbSettings.home == _t.url ? '' : _t.url);
                    pbSettings.save();
                  },
                  child: Text(pbSettings.home == _t.url ? 'Сбросить' : 'Сделать эту'),
                ),
              ),
            ]),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (!_ready || _tabs.isEmpty) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    final t = _t;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) async {
        if (didPop) return;
        if (await t.c.canGoBack()) {
          t.c.goBack();
        } else if (context.mounted) {
          Navigator.of(context).pop();
        }
      },
      child: Scaffold(
        appBar: AppBar(
          titleSpacing: 0,
          title: TextField(
            controller: _addr,
            focusNode: _addrFocus,
            style: const TextStyle(fontSize: 14),
            keyboardType: TextInputType.url,
            textInputAction: TextInputAction.go,
            decoration: InputDecoration(
              isDense: true,
              hintText: 'Поиск ${PbSettings.engines[pbSettings.engine]?.$1 ?? ''} или адрес',
              prefixIcon: t.url.startsWith('https://')
                  ? const Icon(Icons.lock_outline, size: 16, color: kMuted)
                  : const Icon(Icons.public, size: 16, color: kMuted),
              prefixIconConstraints: const BoxConstraints(minWidth: 30),
            ),
            onTap: () => _addr.selection = TextSelection(baseOffset: 0, extentOffset: _addr.text.length),
            onSubmitted: _open,
          ),
          actions: [
            IconButton(
              tooltip: 'Вкладки',
              onPressed: _showTabs,
              icon: Container(
                width: 22,
                height: 22,
                alignment: Alignment.center,
                decoration: BoxDecoration(border: Border.all(color: Colors.white70, width: 1.4), borderRadius: BorderRadius.circular(5)),
                child: Text('${_tabs.length}', style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w600)),
              ),
            ),
            PopupMenuButton<String>(
              onSelected: (v) {
                switch (v) {
                  case 'fwd':
                    t.c.goForward();
                  case 'reload':
                    t.c.reload();
                  case 'star':
                    _toggleStar();
                  case 'lists':
                    _lists();
                  case 'jarvis':
                    _toJarvis();
                  case 'pc':
                    _fromPc();
                  case 'copy':
                    Clipboard.setData(ClipboardData(text: t.url));
                    toast(context, 'Ссылка скопирована');
                  case 'desktop':
                    _desktop();
                  case 'home':
                    _open(pbSettings.homeUrl);
                  case 'settings':
                    _settings();
                  case 'screen':
                    Navigator.of(context).push(MaterialPageRoute(builder: (_) => const BrowserLive()));
                }
              },
              itemBuilder: (_) => [
                const PopupMenuItem(value: 'fwd', child: ListTile(leading: Icon(Icons.arrow_forward), title: Text('Вперёд'), dense: true)),
                const PopupMenuItem(value: 'reload', child: ListTile(leading: Icon(Icons.refresh), title: Text('Обновить'), dense: true)),
                PopupMenuItem(
                    value: 'star',
                    child: ListTile(
                        leading: Icon(_starred ? Icons.star : Icons.star_border, color: _starred ? kWarn : null),
                        title: Text(_starred ? 'Убрать из закладок' : 'В закладки'),
                        dense: true)),
                const PopupMenuItem(value: 'lists', child: ListTile(leading: Icon(Icons.history), title: Text('История и закладки'), dense: true)),
                const PopupMenuItem(value: 'home', child: ListTile(leading: Icon(Icons.home_outlined), title: Text('Домой'), dense: true)),
                const PopupMenuItem(value: 'copy', child: ListTile(leading: Icon(Icons.link), title: Text('Скопировать ссылку'), dense: true)),
                PopupMenuItem(
                    value: 'desktop',
                    child: ListTile(
                        leading: Icon(t.desktop ? Icons.phone_android : Icons.desktop_windows_outlined),
                        title: Text(t.desktop ? 'Мобильная версия' : 'Версия для ПК'),
                        dense: true)),
                const PopupMenuDivider(),
                const PopupMenuItem(value: 'jarvis', child: ListTile(leading: Icon(Icons.send_to_mobile_outlined), title: Text('Передать Джарвису'), dense: true)),
                const PopupMenuItem(value: 'pc', child: ListTile(leading: Icon(Icons.download_for_offline_outlined), title: Text('Открыть то, что на ПК'), dense: true)),
                const PopupMenuItem(value: 'screen', child: ListTile(leading: Icon(Icons.cast), title: Text('Экран браузера на ПК'), dense: true)),
                const PopupMenuItem(value: 'settings', child: ListTile(leading: Icon(Icons.tune), title: Text('Настройки'), dense: true)),
              ],
            ),
          ],
          bottom: PreferredSize(
            preferredSize: const Size.fromHeight(2),
            child: t.progress < 100
                ? LinearProgressIndicator(value: t.progress / 100, minHeight: 2, color: kAccent, backgroundColor: Colors.transparent)
                : const SizedBox(height: 2),
          ),
        ),
        body: IndexedStack(
          index: _cur,
          children: [for (final x in _tabs) WebViewWidget(key: ObjectKey(x), controller: x.c)],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------- история и закладки
class PbHistoryPage extends StatefulWidget {
  const PbHistoryPage({super.key});
  @override
  State<PbHistoryPage> createState() => _PbHistoryPageState();
}

class _PbHistoryPageState extends State<PbHistoryPage> {
  final _q = TextEditingController();
  List<Map<String, dynamic>> _h = [], _b = [];
  Timer? _deb;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _deb?.cancel();
    _q.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final h = await PbStore.history(_q.text);
    final b = await PbStore.bookmarks();
    if (mounted) setState(() {
      _h = h.take(500).toList();
      _b = b;
    });
  }

  String _day(DateTime d) {
    final now = DateTime.now();
    final k = DateTime(now.year, now.month, now.day).difference(DateTime(d.year, d.month, d.day)).inDays;
    if (k == 0) return 'Сегодня';
    if (k == 1) return 'Вчера';
    final s = ruDate(d);
    return s[0].toUpperCase() + s.substring(1);
  }

  String _host(String u) {
    final h = Uri.tryParse(u)?.host ?? '';
    return h.startsWith('www.') ? h.substring(4) : h;
  }

  Future<void> _clear() async {
    final what = await showDialog<double>(
      context: context,
      builder: (ctx) => SimpleDialog(title: const Text('Очистить историю'), children: [
        SimpleDialogOption(
            onPressed: () => Navigator.pop(ctx, DateTime.now().millisecondsSinceEpoch / 1000 - 3600), child: const Text('За последний час')),
        SimpleDialogOption(
            onPressed: () {
              final n = DateTime.now();
              Navigator.pop(ctx, DateTime(n.year, n.month, n.day).millisecondsSinceEpoch / 1000);
            },
            child: const Text('За сегодня')),
        SimpleDialogOption(onPressed: () => Navigator.pop(ctx, 0.0), child: const Text('Всю историю', style: TextStyle(color: kBad))),
      ]),
    );
    if (what == null) return;
    await PbStore.clearHistory(since: what);
    _load();
  }

  Widget _historyList() {
    final rows = <Widget>[];
    var last = '';
    for (final x in _h) {
      final d = DateTime.fromMillisecondsSinceEpoch((((x['t'] as num?) ?? 0) * 1000).round());
      final dn = _day(d);
      if (dn != last) {
        rows.add(SectionTitle(dn));
        last = dn;
      }
      final url = '${x['url']}';
      final title = '${x['title'] ?? ''}'.trim();
      rows.add(ListTile(
        dense: true,
        contentPadding: const EdgeInsets.only(left: 4),
        minLeadingWidth: 36,
        leading: Text('${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}',
            style: const TextStyle(color: kMuted, fontSize: 12)),
        title: Text(title.isEmpty ? _host(url) : title, maxLines: 1, overflow: TextOverflow.ellipsis),
        subtitle: Text(_host(url), style: const TextStyle(color: kMuted, fontSize: 11)),
        trailing: IconButton(
            icon: const Icon(Icons.close, size: 18),
            onPressed: () async {
              await PbStore.removeHistory(url);
              _load();
            }),
        onTap: () => Navigator.pop(context, url),
      ));
    }
    if (rows.isEmpty) {
      return Center(child: Text(_q.text.isEmpty ? 'История пока пустая' : 'Ничего не нашлось', style: const TextStyle(color: kMuted)));
    }
    return ListView(padding: const EdgeInsets.fromLTRB(10, 0, 10, 20), children: rows);
  }

  Widget _bookmarksList() {
    if (_b.isEmpty) {
      return const Center(child: Text('Закладок пока нет — ☆ в меню страницы', style: TextStyle(color: kMuted)));
    }
    return ListView(padding: const EdgeInsets.fromLTRB(10, 8, 10, 20), children: [
      for (final x in _b)
        ListTile(
          leading: const Icon(Icons.star, color: kWarn, size: 20),
          title: Text('${x['title']}', maxLines: 1, overflow: TextOverflow.ellipsis),
          subtitle: Text(_host('${x['url']}'), style: const TextStyle(color: kMuted, fontSize: 11)),
          trailing: IconButton(
              icon: const Icon(Icons.close, size: 18),
              onPressed: () async {
                await PbStore.toggleBookmark('${x['url']}', '');
                _load();
              }),
          onTap: () => Navigator.pop(context, '${x['url']}'),
        ),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 3,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('История и закладки'),
          actions: [IconButton(tooltip: 'Очистить историю', icon: const Icon(Icons.delete_sweep_outlined), onPressed: _clear)],
          bottom: const TabBar(tabs: [Tab(text: 'История'), Tab(text: 'Закладки'), Tab(text: 'На компьютере')]),
        ),
        body: TabBarView(children: [
          Column(children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 4),
              child: TextField(
                controller: _q,
                decoration: const InputDecoration(isDense: true, prefixIcon: Icon(Icons.search), hintText: 'Поиск по названию или адресу'),
                onChanged: (_) {
                  _deb?.cancel();
                  _deb = Timer(const Duration(milliseconds: 300), _load);
                },
              ),
            ),
            Expanded(child: _historyList()),
          ]),
          _bookmarksList(),
          _PcHistory(onPick: (u) => Navigator.pop(context, u)),
        ]),
      ),
    );
  }
}

/// История браузера Джарвиса на компьютере — открыть её страницу на телефоне.
class _PcHistory extends StatefulWidget {
  final void Function(String) onPick;
  const _PcHistory({required this.onPick});
  @override
  State<_PcHistory> createState() => _PcHistoryState();
}

class _PcHistoryState extends State<_PcHistory> {
  List<Map<String, dynamic>>? _items;
  String _err = '';

  @override
  void initState() {
    super.initState();
    api.call('browser_history', {'limit': 200}, 20).then((r) {
      if (mounted) setState(() => _items = [for (final x in ((r as Map)['items'] as List? ?? [])) Map<String, dynamic>.from(x)]);
    }).catchError((e) {
      if (mounted) setState(() => _err = '$e');
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_err.isNotEmpty) return Center(child: ErrorBox(_err));
    if (_items == null) return const Center(child: CircularProgressIndicator());
    if (_items!.isEmpty) return const Center(child: Text('На компьютере история пустая', style: TextStyle(color: kMuted)));
    return ListView(padding: const EdgeInsets.fromLTRB(10, 8, 10, 20), children: [
      for (final x in _items!)
        ListTile(
          dense: true,
          leading: const Icon(Icons.computer, size: 18, color: kMuted),
          title: Text('${x['title'] ?? ''}'.trim().isEmpty ? '${x['url']}' : '${x['title']}', maxLines: 1, overflow: TextOverflow.ellipsis),
          subtitle: Text(Uri.tryParse('${x['url']}')?.host ?? '', style: const TextStyle(color: kMuted, fontSize: 11)),
          onTap: () => widget.onPick('${x['url']}'),
        ),
    ]);
  }
}
