// Smoke test of the connection to the server, without the app:
//
//     dart tool/check_api.dart                      (server at http://127.0.0.1:8000)
//     dart tool/check_api.dart http://192.168.1.20:8000
//
// It asks one question, sends one test report and resets the conversation.
// With the real agent the question can take a few minutes.
import 'dart:io';

import '../lib/api.dart';
import '../lib/models.dart';

Future<void> main(List<String> args) async {
  final api = ApiClient(
    baseUrl: args.isNotEmpty ? args.first : 'http://127.0.0.1:8000',
  );
  try {
    print('health: ${await api.health()}');
    final reply = await api.sendMessage(
      'Quels documents faut-il pour un passeport ?',
    );
    print('verified: ${reply.verified}');
    print('sources: ${reply.sources}   live pages: ${reply.livePages}');
    print('reply: ${reply.reply}');
    await api.sendReport(
      message: 'Test report from check_api.dart: please ignore.',
      question: 'test question',
      answer: reply.reply,
      sourceUrl: reply.sources.isNotEmpty ? reply.sources.first : '',
      language: 'fr',
    );
    print('report: sent');
    await api.reset();
    print('reset: done');
  } on ApiException catch (error) {
    print('FAILED: $error');
    exit(1);
  }
}
