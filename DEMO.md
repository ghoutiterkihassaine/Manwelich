# Manwelich — 90-second demo script (screen recording)

Use this script for a Loom/OBS recording or a live buyer call. The whole flow runs locally: Ollama (`qwen3.5:4b`) + `webapp.py`.

## Setup (before recording)

```powershell
ollama list                                  # confirms qwen3.5:4b is installed
ollama serve                                 # if Ollama is not already running
.\.venv\Scripts\python.exe webapp.py         # http://127.0.0.1:8000
```

Open `http://127.0.0.1:8000` in a fresh browser window (full screen, 100% zoom) and wait for the chat card to show "جاهز".

## Recording flow (approx. 90 s)

1. **Landing page (0:00–0:10).** Show the hero "وثائقك الإدارية… بخطوات واضحة" and the three value cards: official sites only, three languages, sources shown.
2. **Arabic question (0:10–0:40).** Click the chip "ما هي الوثائق المطلوبة للحصول على جواز السفر؟". While it works, note the status "جاري البحث في المواقع الرسمية…". When the answer arrives, point at:
   - the numbered Arabic answer;
   - the source chips under the reply (`passeport.interieur.gov.dz/…`);
   - the "تم فحص N صفحة/أداة" line.
3. **Language switch (0:40–1:00).** Click the French chip "Quels documents pour un passeport algérien ?". The reply comes back in French with its own source chips — no language setting to change.
4. **Trust / safety moment (1:00–1:15).** Scroll to "لماذا منويليتش؟" and say: the agent only reads the 11 official portals listed on the page, and refuses guessed or non-official URLs. (Optional: in the terminal, show `.\\.venv\\Scripts\\python.exe evaluator.py --mock` passing 8/8 in under a second.)
5. **Close (1:15–1:30).** Scroll to "المواقع الرسمية المتاحة" and close on the offer: web demo today, WhatsApp/Telegram channel next, pilot for offices (cybercafés, translation offices, admin desks).

## French voice-over (one take, ~45 s)

> Chaque démarche administrative en Algérie — passeport, acte de naissance 12S, carte Chifa, légalisation — oblige à chercher l'information sur plusieurs sites, souvent sans savoir si c'est à jour. Manwelich répond en arabe, en français ou en anglais, en lisant uniquement les portails officiels algériens, et il affiche toujours ses sources. Ici, en arabe : la liste des documents pour le passeport, avec le lien officiel. Même question en français : la réponse s'adapte automatiquement. Le code est prêt, testé par notre évaluateur, et tourne en local — pas de coût cloud. Prochaine étape : un canal WhatsApp et des pilotes avec des cybercafés et des bureaux de services.

## Arabic voice-over (alternative)

> كل إجراء إداري في الجزائر — جواز السفر، شهادة الميلاد 12 س، بطاقة الشفاء، التصديق — يحتاج بحثاً في عدة مواقع، وأحياناً معلومات قديمة. منويليتش يجيب بالعربية أو الفرنسية أو الإنجليزية، بالاعتماد فقط على المواقع الحكومية الرسمية، ويعرض المصدر في كل جواب. اسألوا بالعربية: قائمة وثائق جواز السفر مع الرابط الرسمي. اسألوا بالفرنسية: الجواب يتبع لغة السؤال تلقائياً. المشروع جاهز ويعمل محلياً بدون تكاليف سحابية، والخطوة القادمة قناة واتساب وتجارب مع مكاتب الخدمات والإنترنت.

## Notes

- On a CPU-only laptop a real answer can take 1–3 minutes because the model runs locally. Cut waiting time in the recording, or mention it as "working offline on this machine".
- `Ctrl+C` in the `webapp.py` terminal stops the server.
- Evaluation numbers for the pitch live in `eval_report.md` and `PITCH.md`.
