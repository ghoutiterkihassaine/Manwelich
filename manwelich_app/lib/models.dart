/// Plain data classes. No Flutter code here, so they are easy to test.
enum Sender { user, bot }

/// One message in the chat.
class ChatMessage {
  ChatMessage({
    required this.sender,
    required this.text,
    this.verified = false,
    this.sources = const [],
    this.livePages = const [],
    this.isError = false,
    this.question = '',
  });

  final Sender sender;
  final String text;

  /// True when the answer comes from a record that the team checked against the official site.
  final bool verified;

  /// Official pages behind a verified answer.
  final List<String> sources;

  /// Official pages that were read live (not yet reviewed by the team).
  final List<String> livePages;

  final bool isError;

  /// For an answer: the question it answers (sent with a report).
  final String question;

  bool get canReport => sender == Sender.bot && !isError && question.isNotEmpty;
}

/// The server's answer to one question.
class ChatReply {
  ChatReply({
    required this.sessionId,
    required this.reply,
    required this.verified,
    required this.sources,
    required this.livePages,
  });

  factory ChatReply.fromJson(Map<String, dynamic> json) {
    List<String> strings(Object? value) => value is List
        ? value.map((item) => item.toString()).toList()
        : <String>[];
    return ChatReply(
      sessionId: json['session_id']?.toString() ?? '',
      reply: json['reply']?.toString() ?? '',
      verified: json['verified'] == true,
      sources: strings(json['sources']),
      livePages: strings(json['live_pages']),
    );
  }

  final String sessionId;
  final String reply;
  final bool verified;
  final List<String> sources;
  final List<String> livePages;
}

enum ApiError { network, rateLimited, server, badRequest }

/// Thrown by ApiClient. The screens turn [kind] into a message in the user's language.
class ApiException implements Exception {
  ApiException(this.kind, [this.detail]);

  final ApiError kind;

  /// The server's own message (only for [ApiError.badRequest]).
  final String? detail;

  @override
  String toString() => 'ApiException($kind, $detail)';
}
