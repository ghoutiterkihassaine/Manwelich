import 'package:flutter/material.dart';

import 'api.dart';
import 'models.dart';
import 'strings.dart';

/// The "report a mistake" form. It closes with `true` when the report was sent.
class ReportSheet extends StatefulWidget {
  const ReportSheet({
    super.key,
    required this.api,
    required this.language,
    required this.question,
    required this.answer,
    required this.sourceUrl,
  });

  final ApiClient api;
  final String language;
  final String question;
  final String answer;
  final String sourceUrl;

  @override
  State<ReportSheet> createState() => _ReportSheetState();
}

class _ReportSheetState extends State<ReportSheet> {
  final TextEditingController _controller = TextEditingController();
  bool _sending = false;
  String? _error;

  Strings get s => Strings(widget.language);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final text = _controller.text.trim();
    if (text.length < 5) {
      setState(() => _error = s.reportTooShort);
      return;
    }
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      await widget.api.sendReport(
        message: text,
        question: widget.question,
        answer: widget.answer,
        sourceUrl: widget.sourceUrl,
        language: widget.language,
      );
      if (!mounted) return;
      Navigator.of(context).pop(true);
    } on ApiException catch (error) {
      if (!mounted) return;
      setState(() {
        _sending = false;
        _error = error.kind == ApiError.rateLimited
            ? s.busyError
            : s.reportError;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      // Lifts the form above the keyboard.
      padding: EdgeInsets.only(
        left: 16,
        right: 16,
        top: 16,
        bottom: MediaQuery.of(context).viewInsets.bottom + 16,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(s.reportTitle, style: theme.textTheme.titleMedium),
          const SizedBox(height: 8),
          Text(s.reportPrivacy, style: theme.textTheme.bodySmall),
          const SizedBox(height: 12),
          TextField(
            controller: _controller,
            maxLines: 4,
            maxLength: 600,
            autofocus: true,
            decoration: InputDecoration(
              hintText: s.reportHint,
              border: const OutlineInputBorder(),
              errorText: _error,
            ),
          ),
          const SizedBox(height: 8),
          SizedBox(
            width: double.infinity,
            child: FilledButton(
              onPressed: _sending ? null : _submit,
              child: _sending
                  ? const SizedBox(
                      height: 20,
                      width: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : Text(s.reportSubmit),
            ),
          ),
        ],
      ),
    );
  }
}
