/// All the texts of the app, in Arabic, French and English, side by side.
/// Add a text once here, with its three translations, then use it as `strings.theName`.
class Strings {
  const Strings(this.code);

  /// 'ar', 'fr' or 'en'
  final String code;

  String _t(String ar, String fr, String en) {
    switch (code) {
      case 'fr':
        return fr;
      case 'en':
        return en;
      default:
        return ar;
    }
  }

  String get appTitle => _t('منويليتش', 'Manwelich', 'Manwelich');
  String get subtitle => _t(
    'مساعد الوثائق الإدارية الجزائرية',
    "Assistant pour les démarches administratives en Algérie",
    'Algerian paperwork assistant',
  );
  String get hello => _t(
    'مرحباً! اسألني عن أي إجراء إداري: جواز السفر، شهادة الميلاد، التصديق، بطاقة الشفاء، الضرائب…',
    'Bonjour ! Posez-moi vos questions sur les démarches administratives : passeport, acte de naissance, légalisation, carte Chifa, impôts…',
    'Hello! Ask me about any administrative procedure: passport, birth certificate, legalisation, Chifa card, taxes…',
  );
  String get hint =>
      _t('اكتب سؤالك هنا', 'Écrivez votre question', 'Type your question');
  String get thinking => _t(
    'جاري البحث في المواقع الرسمية… قد يستغرق ذلك بضع دقائق',
    'Recherche sur les sites officiels… cela peut prendre quelques minutes',
    'Searching the official sites… this can take a few minutes',
  );
  String get verified => _t(
    'معلومة تحقق منها الفريق',
    "Information vérifiée par l'équipe",
    'Verified by the team',
  );
  String get live => _t(
    'من الموقع الرسمي مباشرة، ولم يراجعها الفريق بعد',
    "Lue sur le site officiel, pas encore vérifiée par l'équipe",
    'Read from the official site, not reviewed by the team yet',
  );
  String get sources => _t('المصادر', 'Sources', 'Sources');
  String get report =>
      _t('أبلغ عن خطأ', 'Signaler une erreur', 'Report a mistake');
  String get reportTitle => _t(
    'ما الخطأ في هذه الإجابة؟',
    "Qu'est-ce qui est faux dans cette réponse ?",
    'What is wrong with this answer?',
  );
  String get reportHint => _t(
    'مثال: طلبوا مني 3 صور وليس 2',
    "Exemple : on m'a demandé 3 photos et non 2",
    'Example: they asked me for 3 photos, not 2',
  );
  String get reportPrivacy => _t(
    'لا تكتب اسمك أو رقم هاتفك أو أي معلومات شخصية.',
    "N'écrivez ni votre nom, ni votre numéro de téléphone, ni aucune donnée personnelle.",
    'Do not write your name, phone number or any personal information.',
  );
  String get reportSubmit =>
      _t('إرسال البلاغ', 'Envoyer le signalement', 'Send report');
  String get reportThanks => _t(
    'شكراً! سيراجع الفريق بلاغك.',
    "Merci ! L'équipe va examiner votre signalement.",
    'Thank you! The team will review your report.',
  );
  String get reportTooShort => _t(
    'اكتب جملة واحدة على الأقل.',
    'Écrivez au moins une phrase.',
    'Write at least one sentence.',
  );
  String get reportError => _t(
    'تعذر إرسال البلاغ. حاول مرة أخرى.',
    "Impossible d'envoyer le signalement. Réessayez.",
    'Could not send the report. Try again.',
  );
  String get networkError => _t(
    'تعذر الاتصال بالخادم. تأكد من الإنترنت ومن عنوان الخادم.',
    "Connexion au serveur impossible. Vérifiez internet et l'adresse du serveur.",
    'Cannot reach the server. Check your internet and the server address.',
  );
  String get busyError => _t(
    'الخادم مشغول أو الطلبات كثيرة. انتظر قليلاً ثم حاول مجدداً.',
    'Serveur occupé ou trop de demandes. Patientez un peu puis réessayez.',
    'The server is busy or there are too many requests. Wait a little and try again.',
  );
  String get serverError => _t(
    'حدث خطأ في الخادم. حاول مرة أخرى لاحقاً.',
    'Erreur du serveur. Réessayez plus tard.',
    'Server error. Please try again later.',
  );
  String get newChat => _t('محادثة جديدة', 'Nouvelle conversation', 'New chat');
  String get serverAddress =>
      _t('عنوان الخادم', 'Adresse du serveur', 'Server address');
  String get save => _t('حفظ', 'Enregistrer', 'Save');
  String get cancel => _t('إلغاء', 'Annuler', 'Cancel');
  String get disclaimer => _t(
    'إجابات إرشادية، وهذا التطبيق ليس جهة إدارية رسمية.',
    "Réponses à titre indicatif. Cette application n'est pas un service administratif officiel.",
    'Guidance only. This app is not an official government service.',
  );
  String get q1 => _t(
    'وثائق جواز السفر؟',
    'Documents pour le passeport ?',
    'Passport documents?',
  );
  String get q2 => _t(
    'كيف أصدق وثيقة؟',
    'Comment légaliser un document ?',
    'How to legalise a document?',
  );
}
