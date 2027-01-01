import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'api.dart';
import 'chat_screen.dart';
import 'config.dart';

void main() => runApp(const ManwelichApp());

class ManwelichApp extends StatefulWidget {
  const ManwelichApp({super.key});

  @override
  State<ManwelichApp> createState() => _ManwelichAppState();
}

class _ManwelichAppState extends State<ManwelichApp> {
  // Arabic first. Flutter turns the screen right-to-left by itself for Arabic.
  Locale _locale = const Locale('ar');
  final ApiClient _api = ApiClient(baseUrl: defaultServerUrl);

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Manwelich',
      debugShowCheckedModeBanner: false,
      locale: _locale,
      supportedLocales: const [Locale('ar'), Locale('fr'), Locale('en')],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      theme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF0A6B45)),
        scaffoldBackgroundColor: const Color(0xFFF6F4EE),
        appBarTheme: const AppBarTheme(
          backgroundColor: Color(0xFF064B30),
          foregroundColor: Colors.white,
        ),
        inputDecorationTheme: const InputDecorationTheme(
          filled: true,
          fillColor: Colors.white,
        ),
      ),
      home: ChatScreen(
        api: _api,
        language: _locale.languageCode,
        onLanguageChanged: (code) => setState(() => _locale = Locale(code)),
      ),
    );
  }
}
