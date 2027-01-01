import 'package:flutter/material.dart';

import 'ui.dart';

/// Загрузка с индикатором, ошибкой и «потяни, чтобы обновить».
class Loader extends StatefulWidget {
  final Future<dynamic> Function() load;
  final Widget Function(BuildContext, dynamic) builder;
  final Object? reloadKey;
  const Loader({super.key, required this.load, required this.builder, this.reloadKey});
  @override
  State<Loader> createState() => _LoaderState();
}

class _LoaderState extends State<Loader> with AutomaticKeepAliveClientMixin {
  dynamic _data;
  String _error = '';
  bool _busy = true;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    _go();
  }

  @override
  void didUpdateWidget(covariant Loader old) {
    super.didUpdateWidget(old);
    if (old.reloadKey != widget.reloadKey) _go();
  }

  Future<void> _go() async {
    setState(() {
      _busy = true;
      _error = '';
    });
    try {
      final d = await widget.load();
      if (mounted) setState(() => _data = d);
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    if (_busy && _data == null) return const Center(child: CircularProgressIndicator());
    if (_error.isNotEmpty && _data == null) return Center(child: ErrorBox(_error, onRetry: _go));
    return RefreshIndicator(
      onRefresh: _go,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
        children: [
          if (_busy) const LinearProgressIndicator(minHeight: 2),
          if (_error.isNotEmpty) Text(_error, style: const TextStyle(color: kBad)),
          widget.builder(context, _data),
        ],
      ),
    );
  }
}
