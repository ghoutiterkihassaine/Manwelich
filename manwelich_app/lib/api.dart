import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'models.dart';

/// Talks to api_server.py. Uses only dart:io, so it needs no extra package
/// (it works on Android, iOS and desktop; a web build would need the `http` package instead).
class ApiClient {
  ApiClient({
    required this.baseUrl,
    this.chatTimeout = const Duration(minutes: 6),
    this.timeout = const Duration(seconds: 20),
  });

  String baseUrl;

  /// A local model on a CPU can take minutes to answer.
  final Duration chatTimeout;
  final Duration timeout;

  /// Identifies the conversation on the server. Filled in by the first answer.
  String? sessionId;

  Future<bool> health() async {
    final data = await _request('GET', '/api/health', null, timeout);
    return data['ok'] == true;
  }

  Future<ChatReply> sendMessage(String message) async {
    final data = await _request('POST', '/api/chat', {
      'message': message,
    }, chatTimeout);
    final reply = ChatReply.fromJson(data);
    if (reply.sessionId.isNotEmpty) sessionId = reply.sessionId;
    return reply;
  }

  Future<void> reset() async {
    await _request('POST', '/api/reset', <String, dynamic>{}, timeout);
  }

  Future<void> sendReport({
    required String message,
    required String question,
    required String answer,
    String sourceUrl = '',
    String language = '',
  }) async {
    await _request('POST', '/api/report', {
      'message': message,
      'question': question,
      'answer': answer,
      'source_url': sourceUrl,
      'language': language,
    }, timeout);
  }

  Future<Map<String, dynamic>> _request(
    String method,
    String path,
    Map<String, dynamic>? body,
    Duration limit,
  ) async {
    final client = HttpClient()
      ..connectionTimeout = const Duration(seconds: 10);
    try {
      final base = baseUrl.trim().replaceAll(RegExp(r'/+$'), '');
      final uri = Uri.parse('$base$path');
      final request = await client.openUrl(method, uri).timeout(limit);
      if (sessionId != null) request.headers.set('X-Session-Id', sessionId!);
      if (body != null) {
        final bytes = utf8.encode(jsonEncode(body));
        request.headers.contentType = ContentType(
          'application',
          'json',
          charset: 'utf-8',
        );
        // Without the exact size, dart:io sends the body in "chunks", which the Python server cannot read.
        request.contentLength = bytes.length;
        request.add(bytes);
      }
      final response = await request.close().timeout(limit);
      final text = await response.transform(utf8.decoder).join().timeout(limit);

      Map<String, dynamic> data = {};
      try {
        final decoded = jsonDecode(text);
        if (decoded is Map<String, dynamic>) data = decoded;
      } on FormatException {
        // A non-JSON answer is handled below, from the status code.
      }

      final status = response.statusCode;
      if (status == 429) throw ApiException(ApiError.rateLimited);
      if (status >= 500) throw ApiException(ApiError.server);
      if (status >= 400)
        throw ApiException(ApiError.badRequest, data['error']?.toString());
      if (data.isEmpty) throw ApiException(ApiError.server);
      return data;
    } on TimeoutException {
      throw ApiException(ApiError.network);
    } on IOException {
      throw ApiException(ApiError.network);
    } on ArgumentError {
      throw ApiException(ApiError.network); // a badly typed server address
    } on FormatException {
      throw ApiException(ApiError.network); // a badly typed server address
    } finally {
      client.close(force: true);
    }
  }
}
