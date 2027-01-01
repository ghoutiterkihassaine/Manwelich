import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:speech_to_text/speech_to_text.dart';

import 'api.dart';
import 'models.dart';
import 'report_sheet.dart';
import 'strings.dart';

const Color _green = Color(0xFF064B30);
const _voices = {'ar': 'ar_DZ', 'fr': 'fr_FR', 'en': 'en_US'};

class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key, required this.api, required this.language, required this.onLanguageChanged});

  final ApiClient api;
  final String language;
  final void Function(String code) onLanguageChanged;

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final _speech = SpeechToText();
  SharedPreferences? _prefs;
  List<Map<String, dynamic>> _chats = [];
  Map<String, dynamic> _chat = _empty();
  late String _voice = widget.language;
  bool _busy = false;
  bool _listening = false;

  static Map<String, dynamic> _empty() => {'title': '', 'sid': null, 'messages': <dynamic>[]};
  Strings get s => Strings(widget.language);
  List get _messages => _chat['messages'] as List;
  String _t(String ar, String fr, String en) => switch (widget.language) { 'fr' => fr, 'en' => en, _ => ar };

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    if (!mounted) return;
    setState(() {
      _prefs = prefs;
      _chats = (jsonDecode(prefs.getString('chats') ?? '[]') as List).cast<Map<String, dynamic>>();
      _voice = prefs.getString('voice') ?? _voice;
    });
    final lang = prefs.getString('lang');
    if (lang != null) widget.onLanguageChanged(lang);
  }

  void _save() => _prefs?.setString('chats', jsonEncode(_chats.take(50).toList()));

  @override
  void dispose() {
    _speech.cancel();
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _open(Map<String, dynamic> chat) {
    setState(() => _chat = chat);
    Navigator.pop(context);
  }

  Future<void> _mic() async {
    if (_listening) {
      await _speech.stop();
      if (mounted) setState(() => _listening = false);
      return;
    }
    final ready = await _speech.initialize(
      onStatus: (status) {
        if (mounted && status != 'listening') setState(() => _listening = false);
      },
      onError: (_) {
        if (mounted) setState(() => _listening = false);
      },
    );
    if (!mounted) return;
    if (!ready) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text(_t('اسمح باستعمال الميكروفون', 'Autorisez le micro', 'Allow the microphone'))));
      return;
    }
    setState(() => _listening = true);
    await _speech.listen(
      localeId: _voices[_voice],
      onResult: (r) {
        if (mounted) _input.text = r.recognizedWords;
      },
    );
  }

  void _down() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients) _scroll.jumpTo(_scroll.position.maxScrollExtent);
      });

  Future<void> _send([String? preset]) async {
    if (_busy) return;
    final text = (preset ?? _input.text).trim();
    if (text.isEmpty) return;
    await _speech.cancel();
    if (!mounted) return;
    final chat = _chat;
    setState(() {
      _busy = true;
      _listening = false;
      _input.clear();
      if ((chat['messages'] as List).isEmpty) chat['title'] = text;
      (chat['messages'] as List).add({'user': true, 'text': text});
      _chats
        ..remove(chat)
        ..insert(0, chat);
    });
    _save();
    _down();
    Map<String, dynamic> answer;
    try {
      widget.api.sessionId = chat['sid'] as String?;
      final reply = await widget.api.sendMessage(text);
      chat['sid'] = widget.api.sessionId;
      answer = {
        'text': reply.reply,
        'question': text,
        'verified': reply.verified,
        'sources': reply.verified ? reply.sources : reply.livePages,
        'done': <dynamic>[],
      };
    } on ApiException catch (e) {
      answer = {
        'error': true,
        'question': text,
        'text': switch (e.kind) {
          ApiError.network => s.networkError,
          ApiError.rateLimited => s.busyError,
          ApiError.server => s.serverError,
          ApiError.badRequest => e.detail ?? s.serverError,
        },
      };
    }
    (chat['messages'] as List).add(answer);
    _save();
    if (!mounted) return;
    setState(() => _busy = false);
    _down();
  }

  /// Bullet lines of an answer become the checklist.
  List<String> _items(String text) => RegExp(r'^\s*[-*•]\s+(?:\[.\]\s*)?(.+)$', multiLine: true)
      .allMatches(text)
      .map((m) => m.group(1)!.replaceAll('**', '').trim())
      .toList();

  void _checklist(Map message) {
    final items = _items(message['text'] as String);
    final done = message['done'] as List;
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => StatefulBuilder(
        builder: (_, refresh) => SafeArea(
          child: SizedBox(
            height: MediaQuery.of(context).size.height * 0.7,
            child: Column(children: [
              LinearProgressIndicator(value: done.length / items.length),
              Padding(
                padding: const EdgeInsets.all(12),
                child: Text(
                  done.length == items.length
                      ? _t('✅ أنت جاهز! اذهب لاستخراج وثائقك', '✅ Vous êtes prêt !', '✅ You are ready to go!')
                      : '${done.length} / ${items.length}',
                  style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
                ),
              ),
              Expanded(
                child: ListView(children: [
                  for (var i = 0; i < items.length; i++)
                    CheckboxListTile(
                      value: done.contains(i),
                      title: Text(items[i]),
                      controlAffinity: ListTileControlAffinity.leading,
                      onChanged: (v) {
                        refresh(() => v == true ? done.add(i) : done.remove(i));
                        _save();
                      },
                    ),
                ]),
              ),
            ]),
          ),
        ),
      ),
    );
  }

  Widget _bubble(Map m) {
    final user = m['user'] == true;
    final text = m['text'] as String;
    final sources = (m['sources'] as List?) ?? const [];
    return Align(
      alignment: user ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 5),
        padding: const EdgeInsets.all(14),
        constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * (user ? 0.8 : 0.94)),
        decoration: BoxDecoration(
          color: user ? _green : (m['error'] == true ? Colors.red.shade50 : Colors.white),
          borderRadius: BorderRadius.circular(18),
        ),
        child: user
            ? Text(text, style: const TextStyle(color: Colors.white, fontSize: 16))
            : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                MarkdownBody(
                  data: text,
                  selectable: true,
                  styleSheet: MarkdownStyleSheet.fromTheme(Theme.of(context)).copyWith(
                    p: const TextStyle(fontSize: 16, height: 1.5, color: Colors.black87),
                    h2: const TextStyle(fontSize: 19, fontWeight: FontWeight.bold, color: _green),
                    h3: const TextStyle(fontSize: 17, fontWeight: FontWeight.bold, color: _green),
                    strong: const TextStyle(fontWeight: FontWeight.bold),
                  ),
                ),
                if (m['verified'] == true) Chip(avatar: const Icon(Icons.verified, color: _green), label: Text(s.verified)),
                for (final url in sources)
                  Directionality(
                    textDirection: TextDirection.ltr,
                    child: SelectableText('🔗 $url', style: const TextStyle(fontSize: 12, color: Colors.blueGrey)),
                  ),
                if (m['error'] == true)
                  TextButton.icon(
                    onPressed: () => _send(m['question'] as String),
                    icon: const Icon(Icons.refresh),
                    label: Text(_t('أعد المحاولة', 'Réessayer', 'Retry')),
                  )
                else
                  Wrap(children: [
                    if (_items(text).isNotEmpty)
                      FilledButton.tonalIcon(
                        onPressed: () => _checklist(m),
                        icon: const Icon(Icons.checklist),
                        label: Text(_t('قائمة وثائقي', 'Ma liste', 'My checklist')),
                      ),
                    if (m['question'] != '') IconButton(
                      tooltip: s.report,
                      icon: const Icon(Icons.flag_outlined),
                      onPressed: () => showModalBottomSheet<bool>(
                        context: context,
                        isScrollControlled: true,
                        builder: (_) => ReportSheet(
                          api: widget.api,
                          language: widget.language,
                          question: (m['question'] ?? '') as String,
                          answer: text,
                          sourceUrl: sources.isEmpty ? '' : sources.first as String,
                        ),
                      ),
                    ),
                  ]),
              ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFFF6F4EE),
      appBar: AppBar(
        backgroundColor: _green,
        foregroundColor: Colors.white,
        title: const Text('MANWELICH', style: TextStyle(fontWeight: FontWeight.bold, letterSpacing: 2)),
        actions: [
          PopupMenuButton<String>(
            icon: const Icon(Icons.language),
            onSelected: (code) {
              _prefs?.setString('lang', code);
              widget.onLanguageChanged(code);
            },
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'ar', child: Text('العربية')),
              PopupMenuItem(value: 'fr', child: Text('Français')),
              PopupMenuItem(value: 'en', child: Text('English')),
            ],
          ),
        ],
      ),
      drawer: Drawer(
        child: SafeArea(
          child: Column(children: [
            ListTile(
              leading: const Icon(Icons.add_comment_outlined),
              title: Text(s.newChat),
              onTap: _busy ? null : () => _open(_empty()),
            ),
            const Divider(),
            Expanded(
              child: ListView(children: [
                for (final chat in _chats)
                  ListTile(
                    selected: identical(chat, _chat),
                    title: Text(chat['title'] as String, maxLines: 1, overflow: TextOverflow.ellipsis),
                    onTap: _busy ? null : () => _open(chat),
                    trailing: IconButton(
                      icon: const Icon(Icons.delete_outline),
                      onPressed: _busy
                          ? null
                          : () {
                              setState(() {
                                _chats.remove(chat);
                                if (identical(chat, _chat)) _chat = _empty();
                              });
                              _save();
                            },
                    ),
                  ),
              ]),
            ),
          ]),
        ),
      ),
      body: Column(children: [
        Expanded(
          child: ListView(
            controller: _scroll,
            padding: const EdgeInsets.all(10),
            children: [
              _bubble({'text': s.hello, 'question': '', 'error': false}),
              for (final m in _messages) _bubble(m as Map),
            ],
          ),
        ),
        if (_busy) ...[
          const LinearProgressIndicator(),
          Padding(padding: const EdgeInsets.all(6), child: Text(s.thinking)),
        ],
        SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.all(8),
            child: Row(children: [
              Expanded(
                child: TextField(
                  controller: _input,
                  minLines: 1,
                  maxLines: 4,
                  decoration: InputDecoration(
                    hintText: s.hint,
                    filled: true,
                    fillColor: Colors.white,
                    border: OutlineInputBorder(borderRadius: BorderRadius.circular(24)),
                  ),
                ),
              ),
              PopupMenuButton<String>(
                tooltip: _t('لغة الصوت', 'Langue de la voix', 'Voice language'),
                initialValue: _voice,
                onSelected: (code) {
                  setState(() => _voice = code);
                  _prefs?.setString('voice', code);
                },
                itemBuilder: (_) => const [
                  PopupMenuItem(value: 'ar', child: Text('🎙️ العربية / دارجة')),
                  PopupMenuItem(value: 'fr', child: Text('🎙️ Français')),
                  PopupMenuItem(value: 'en', child: Text('🎙️ English')),
                ],
                child: Padding(padding: const EdgeInsets.all(6), child: Text(_voice.toUpperCase())),
              ),
              IconButton(
                onPressed: _busy ? null : _mic,
                color: _listening ? Colors.red : _green,
                icon: Icon(_listening ? Icons.stop_circle : Icons.mic),
              ),
              IconButton.filled(onPressed: _busy ? null : () => _send(), icon: const Icon(Icons.send)),
            ]),
          ),
        ),
      ]),
    );
  }
}