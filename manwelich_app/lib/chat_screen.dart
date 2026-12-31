import 'package:flutter/material.dart';

import 'api.dart';
import 'models.dart';
import 'report_sheet.dart';
import 'strings.dart';

class ChatScreen extends StatefulWidget {
  const ChatScreen({
    super.key,
    required this.api,
    required this.language,
    required this.onLanguageChanged,
  });

  final ApiClient api;
  final String language;
  final void Function(String code) onLanguageChanged;

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final List<ChatMessage> _messages = [];
  final TextEditingController _input = TextEditingController();
  final ScrollController _scroll = ScrollController();
  bool _busy = false;

  Strings get s => Strings(widget.language);

  @override
  void dispose() {
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _scrollDown() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(
          _scroll.position.maxScrollExtent,
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeOut,
        );
      }
    });
  }

  String _errorText(ApiException error) {
    return switch (error.kind) {
      ApiError.network => s.networkError,
      ApiError.rateLimited => s.busyError,
      ApiError.server => s.serverError,
      ApiError.badRequest => error.detail ?? s.serverError,
    };
  }

  Future<void> _send() async {
    final text = _input.text.trim();
    if (text.isEmpty || _busy) return;
    setState(() {
      _messages.add(ChatMessage(sender: Sender.user, text: text));
      _busy = true;
      _input.clear();
    });
    _scrollDown();
    try {
      final reply = await widget.api.sendMessage(text);
      if (!mounted) return;
      setState(() {
        _messages.add(
          ChatMessage(
            sender: Sender.bot,
            text: reply.reply,
            verified: reply.verified,
            sources: reply.sources,
            livePages: reply.livePages,
            question: text,
          ),
        );
      });
    } on ApiException catch (error) {
      if (!mounted) return;
      setState(() {
        _messages.add(
          ChatMessage(
            sender: Sender.bot,
            text: _errorText(error),
            isError: true,
          ),
        );
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
    _scrollDown();
  }

  Future<void> _newChat() async {
    try {
      await widget.api.reset();
    } on ApiException {
      // The server may be off: clear the screen anyway.
    }
    if (!mounted) return;
    setState(_messages.clear);
  }

  Future<void> _report(ChatMessage message) async {
    final sent = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (context) => ReportSheet(
        api: widget.api,
        language: widget.language,
        question: message.question,
        answer: message.text,
        sourceUrl: message.sources.isNotEmpty ? message.sources.first : '',
      ),
    );
    if (sent == true && mounted) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(s.reportThanks)));
    }
  }

  Future<void> _editServer() async {
    final controller = TextEditingController(text: widget.api.baseUrl);
    final saved = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(s.serverAddress),
        content: TextField(
          controller: controller,
          keyboardType: TextInputType.url,
          textDirection: TextDirection.ltr,
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: Text(s.cancel),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: Text(s.save),
          ),
        ],
      ),
    );
    if (saved == true) widget.api.baseUrl = controller.text.trim();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(s.appTitle),
            Text(s.subtitle, style: theme.textTheme.bodySmall),
          ],
        ),
        actions: [
          PopupMenuButton<String>(
            icon: const Icon(Icons.language),
            onSelected: widget.onLanguageChanged,
            itemBuilder: (context) => const [
              PopupMenuItem<String>(value: 'ar', child: Text('العربية')),
              PopupMenuItem<String>(value: 'fr', child: Text('Français')),
              PopupMenuItem<String>(value: 'en', child: Text('English')),
            ],
          ),
          IconButton(
            tooltip: s.newChat,
            icon: const Icon(Icons.add_comment_outlined),
            onPressed: _busy ? null : _newChat,
          ),
          IconButton(
            tooltip: s.serverAddress,
            icon: const Icon(Icons.settings_outlined),
            onPressed: _editServer,
          ),
        ],
      ),
      body: Column(
        children: [
          Expanded(
            child: ListView.builder(
              controller: _scroll,
              padding: const EdgeInsets.all(12),
              // Item 0 is the greeting, written in the current language.
              itemCount: _messages.length + 1,
              itemBuilder: (context, index) {
                if (index == 0) {
                  return _Bubble(
                    message: ChatMessage(sender: Sender.bot, text: s.hello),
                    strings: s,
                    onReport: () {},
                  );
                }
                final message = _messages[index - 1];
                return _Bubble(
                  message: message,
                  strings: s,
                  onReport: () => _report(message),
                );
              },
            ),
          ),
          if (_busy)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: Row(
                children: [
                  const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text(s.thinking, style: theme.textTheme.bodySmall),
                  ),
                ],
              ),
            ),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(8, 4, 8, 8),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _input,
                          enabled: !_busy,
                          minLines: 1,
                          maxLines: 4,
                          keyboardType: TextInputType.multiline,
                          textCapitalization: TextCapitalization.sentences,
                          decoration: InputDecoration(
                            hintText: s.hint,
                            border: OutlineInputBorder(
                              borderRadius: BorderRadius.circular(24),
                            ),
                            contentPadding: const EdgeInsets.symmetric(
                              horizontal: 16,
                              vertical: 10,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      IconButton.filled(
                        onPressed: _busy ? null : _send,
                        icon: const Icon(Icons.send),
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    s.disclaimer,
                    style: theme.textTheme.bodySmall,
                    textAlign: TextAlign.center,
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// One message bubble, with the trust label, the sources and the "report a mistake" button.
class _Bubble extends StatelessWidget {
  const _Bubble({
    required this.message,
    required this.strings,
    required this.onReport,
  });

  final ChatMessage message;
  final Strings strings;
  final VoidCallback onReport;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final isUser = message.sender == Sender.user;
    final background = isUser
        ? scheme.primary
        : (message.isError ? scheme.errorContainer : scheme.secondaryContainer);
    final foreground = isUser
        ? scheme.onPrimary
        : (message.isError
              ? scheme.onErrorContainer
              : scheme.onSecondaryContainer);
    final pages = message.verified ? message.sources : message.livePages;

    return Align(
      alignment: isUser
          ? AlignmentDirectional.centerEnd
          : AlignmentDirectional.centerStart,
      child: Container(
        constraints: BoxConstraints(
          maxWidth: MediaQuery.of(context).size.width * 0.86,
        ),
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: background,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            SelectableText(
              message.text,
              style: TextStyle(color: foreground, fontSize: 16, height: 1.4),
            ),
            if (message.verified)
              _Label(
                text: strings.verified,
                icon: Icons.verified_outlined,
                background: Colors.green.shade100,
                foreground: Colors.green.shade900,
              )
            else if (message.livePages.isNotEmpty)
              _Label(
                text: strings.live,
                icon: Icons.public,
                background: Colors.orange.shade100,
                foreground: Colors.orange.shade900,
              ),
            if (pages.isNotEmpty) ...[
              const SizedBox(height: 8),
              Text(
                strings.sources,
                style: TextStyle(
                  color: foreground,
                  fontSize: 12,
                  fontWeight: FontWeight.bold,
                ),
              ),
              for (final url in pages)
                Directionality(
                  textDirection: TextDirection.ltr,
                  child: SelectableText(
                    url,
                    style: TextStyle(
                      color: foreground,
                      fontSize: 12,
                      decoration: TextDecoration.underline,
                    ),
                  ),
                ),
            ],
            if (message.canReport)
              TextButton.icon(
                onPressed: onReport,
                icon: const Icon(Icons.flag_outlined, size: 16),
                label: Text(strings.report),
              ),
          ],
        ),
      ),
    );
  }
}

class _Label extends StatelessWidget {
  const _Label({
    required this.text,
    required this.icon,
    required this.background,
    required this.foreground,
  });

  final String text;
  final IconData icon;
  final Color background;
  final Color foreground;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: background,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 16, color: foreground),
            const SizedBox(width: 6),
            Flexible(
              child: Text(
                text,
                style: TextStyle(color: foreground, fontSize: 12),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
