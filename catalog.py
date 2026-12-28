"""Catalog of official Algerian sources, searchable by topic (Arabic, French or English).

Owner of the content: A (Collector). Anyone can add an entry.

HOW TO ADD A SOURCE: copy one dictionary below and fill it in.
  - url:      the exact official page. Open it in a browser first.
  - status:   "verified" only if the team opened it and read the procedure there,
              otherwise "check_link" (the agent then tells the user the link is not yet verified).
  - keywords: words a citizen would use, in Arabic, French and English. Short roots work
              ("legalis" finds legalisation, legaliser...). Latin keywords match the START of a
              word, Arabic keywords match anywhere in the text.
Run `uv run tests_catalog.py` after editing: it checks the catalog is well formed.
"""
import re
import unicodedata
from urllib.parse import urlparse

CATALOG: list[dict] = [
    {
        "id": "dzds",
        "name": "Dzair Digital Services (national digital services portal)",
        "url": "https://dzds.dz",
        "status": "verified",
        "description": "Unified government portal, services listed by ministry: civil status documents, "
        "criminal record, nationality certificate, NIF, CNAS/CASNOS, retirement, unemployment, school and "
        "exams, university, tourism and crafts, building permit, Hadj, foreign diploma equivalence, utilities.",
        "keywords": [
            "acte de naissance", "extrait de naissance", "acte de mariage", "acte de deces", "etat civil",
            "livret de famille", "fiche familiale", "certificat de residence", "casier judiciaire",
            "certificat de nationalite", "nif", "casnos", "cnas", "carte chifa", "retraite",
            "allocation chomage", "bac", "bem", "inscription scolaire", "espace parents", "bourse",
            "progres", "registre de commerce", "creation d'entreprise", "permis de construire", "hadj",
            "equivalence", "diplome etranger", "raccordement eau", "artisan", "tourisme",
            "agence de voyage", "birth certificate", "marriage certificate", "death certificate",
            "criminal record", "police record", "nationality certificate", "residence certificate",
            "family book", "unemployment", "retirement", "school registration", "scholarship",
            "business registration", "building permit", "diploma equivalence",
            "شهادة الميلاد", "عقد الميلاد", "عقد الزواج", "عقد الوفاة", "شهادة الوفاة", "الحالة المدنية",
            "البطاقة العائلية", "شهادة الاقامة", "صحيفة السوابق", "السوابق القضائية", "شهادة الجنسية",
            "رقم التعريف الجبائي", "كاسنوس", "الضمان الاجتماعي", "التقاعد", "منحة البطالة", "البكالوريا",
            "التعليم المتوسط", "التسجيل المدرسي", "رخصة البناء", "السجل التجاري", "الحج", "معادلة الشهادات",
            "الحرف", "السياحة", "بطاقة الشفاء",
        ],
    },
    {
        "id": "passport",
        "name": "Passport Portal (Ministry of Interior)",
        "url": "https://passeport.interieur.gov.dz",
        "status": "verified",
        "description": "Passport and biometric ID card requests, application tracking, forms, required documents.",
        "keywords": [
            "passeport", "passport", "biometrique", "biometric", "carte d'identite", "carte nationale",
            "identity card", "id card", "cni", "جواز", "جواز السفر", "بطاقة التعريف", "بطاقة الهوية",
            "البيومترية", "بيومتري",
        ],
    },
    {
        "id": "interior-services",
        "name": "Interior Services (Ministry of Interior services entry point)",
        "url": "https://services.interieur.gov.dz",
        "status": "verified",
        "description": "Entry point for Ministry of Interior services: ID, passport, driving licence.",
        "keywords": [
            "permis de conduire", "driving licence", "driving license", "رخصة السياقة", "رخصة القيادة",
            "services du ministere de l'interieur", "interior ministry services",
        ],
    },
    {
        "id": "birth-12s",
        "name": "Birth certificate 12S (Ministry of Interior)",
        "url": "https://demande12s.interieur.gov.dz",
        "status": "verified",
        "description": "Online request for the special birth certificate number 12S.",
        "keywords": [
            "12s", "12 s", "extrait special", "special birth certificate", "شهادة الميلاد رقم 12", "12 س", "12س",
        ],
    },
    {
        "id": "interior",
        "name": "Ministry of Interior and Local Authorities",
        "url": "https://interieur.gov.dz",
        "status": "verified",
        "description": "Main site: news, civil status, local administration announcements.",
        "keywords": [
            "ministere de l'interieur", "ministry of interior", "collectivites locales", "local authorities",
            "وزارة الداخلية", "الجماعات المحلية",
        ],
    },
    {
        "id": "mfa-legalisation",
        "name": "Ministry of Foreign Affairs - legalisation of documents",
        "url": "https://mfa.gov.dz/services-for-algerians/legalisation-of-documents-1",
        "status": "verified",
        "description": "How to legalise Algerian documents for use abroad: conditions, fiscal stamp, submission "
        "in person, regional annexes.",
        "keywords": [
            "legalis", "legaliz", "apostille", "تصديق", "التصديق", "مصادقة على الوثائق",
            "اصدق وثائق", "اصدق الوثائق", "اصادق على وثائق", "توثيق الوثائق",
        ],
    },
    {
        "id": "mfa-tasdik",
        "name": "Ministry of Foreign Affairs - T@SDIK service (legalisation through the post office)",
        "url": "https://mfa.gov.dz/services-for-algerians/service-tsdik",
        "status": "verified",
        "description": "Legalisation request submitted through Algérie Poste offices, with online tracking.",
        "keywords": ["tasdik", "t@sdik", "tsdik", "تاسديك", "legalisation par la poste", "legalisation by post"],
    },
    {
        "id": "mfa-consular",
        "name": "Ministry of Foreign Affairs - consular services for Algerians",
        "url": "https://mfa.gov.dz/services-for-algerians/consular-services",
        "status": "verified",
        "description": "Consular services for Algerians, including those living abroad.",
        "keywords": [
            "consulat", "consular", "diaspora", "algeriens a l'etranger", "algerians abroad",
            "القنصلية", "الجالية الجزائرية", "المقيمين بالخارج",
        ],
    },
    {
        "id": "jibayatic",
        "name": "Jibayatic (tax declaration and payment portal, DGI)",
        "url": "https://jibayatic.mf.gov.dz",
        "status": "verified",
        "description": "Online tax declaration and payment. Address changed in April 2026 from "
        "jibayatic.mfdgi.gov.dz to jibayatic.mf.gov.dz.",
        "keywords": [
            "impot", "fiscal", "declaration fiscale", "jibayatic", "taxes", "tax return", "income tax",
            "pay tax", "الضرائب", "جبايتك", "التصريح الجبائي", "ضريبة",
        ],
    },
    {
        "id": "nif-online",
        "name": "NIF online (remote tax identification number, DGI)",
        "url": "https://nifenligne.mf.gov.dz",
        "status": "verified",
        "description": "Remote request for the tax identification number (NIF). Address changed in April 2026 "
        "from nifenligne.mfdgi.gov.dz.",
        "keywords": ["nif", "numero d'identification fiscale", "tax id", "tax identification", "رقم التعريف الجبائي"],
    },
    {
        "id": "cnas",
        "name": "CNAS (social security for employees)",
        "url": "https://cnas.dz",
        "status": "check_link",
        "description": "Social security for employees: affiliation, Chifa card, attestations.",
        "keywords": [
            "cnas", "chifa", "carte chifa", "assurance maladie", "securite sociale", "affiliation",
            "health insurance", "social security", "الشفاء", "بطاقة الشفاء", "الضمان الاجتماعي", "الكناس",
        ],
    },
    {
        "id": "casnos",
        "name": "CASNOS (social security for non-salaried workers)",
        "url": "https://www.casnos.com.dz",
        "status": "check_link",
        "description": "Social security for self-employed and non-salaried workers.",
        "keywords": [
            "casnos", "non salarie", "auto-entrepreneur", "freelance", "self-employed", "كاسنوس", "غير الاجراء",
        ],
    },
    {
        "id": "cnr",
        "name": "CNR (national retirement fund)",
        "url": "https://www.cnr.dz",
        "status": "check_link",
        "description": "Retirement pensions and related procedures.",
        "keywords": [
            "retraite", "pension", "cnr", "caisse nationale des retraites", "retirement", "التقاعد", "المعاش",
        ],
    },
    {
        "id": "anem",
        "name": "ANEM (national employment agency)",
        "url": "https://www.anem.dz",
        "status": "check_link",
        "description": "Job seekers registration and unemployment allowance.",
        "keywords": [
            "anem", "emploi", "chomage", "allocation chomage", "unemployment", "job seeker", "التشغيل",
            "البطالة", "منحة البطالة", "طالب شغل",
        ],
    },
    {
        "id": "justice",
        "name": "Ministry of Justice",
        "url": "https://www.mjustice.dz",
        "status": "check_link",
        "description": "Criminal record, nationality certificate, court procedures.",
        "keywords": [
            "justice", "tribunal", "casier judiciaire", "certificat de nationalite", "court",
            "criminal record", "nationality certificate", "محكمة", "وزارة العدل", "صحيفة السوابق",
            "شهادة الجنسية",
        ],
    },
    {
        "id": "algerie-telecom",
        "name": "Algérie Télécom (Actel procedures)",
        "url": "https://www.algerietelecom.dz",
        "status": "check_link",
        "description": "Actel procedures: new line, internet, transfer, termination.",
        "keywords": [
            "actel", "algerie telecom", "ligne telephonique", "internet", "adsl", "fibre", "idoom",
            "telephone fixe", "phone line", "broadband", "اتصالات الجزائر", "الانترنت", "خط هاتف", "هاتف ثابت",
        ],
    },
    {
        "id": "algerie-poste",
        "name": "Algérie Poste",
        "url": "https://www.poste.dz",
        "status": "check_link",
        "description": "Post office services, CCP accounts, Edahabia card.",
        "keywords": [
            "poste", "postal", "post office", "ccp", "edahabia", "compte courant postal", "بريد الجزائر",
            "الحساب البريدي", "البطاقة الذهبية",
        ],
    },
    {
        "id": "joradp",
        "name": "Journal Officiel (official gazette)",
        "url": "https://www.joradp.dz",
        "status": "check_link",
        "description": "Laws and decrees that legally define which documents are required.",
        "keywords": [
            "journal officiel", "loi", "decret", "ordonnance", "arrete", "official gazette", "decree",
            "الجريدة الرسمية", "قانون", "مرسوم",
        ],
    },
    {
        "id": "aadl",
        "name": "AADL (public housing agency)",
        "url": "https://www.aadl.com.dz",
        "status": "check_link",
        "description": "AADL housing programmes: registration and file follow-up.",
        "keywords": ["aadl", "logement", "lpa", "housing", "السكن", "سكنات"],
    },
    {
        "id": "progres",
        "name": "PROGRES (higher education services)",
        "url": "https://progres.mesrs.dz",
        "status": "check_link",
        "description": "University registration, student services and scholarships.",
        "keywords": [
            "progres", "universite", "university", "bourse universitaire", "inscription universitaire",
            "الجامعة", "التسجيل الجامعي", "المنحة الجامعية",
        ],
    },
    {
        "id": "sonelgaz",
        "name": "Sonelgaz (electricity and gas)",
        "url": "https://www.sonelgaz.dz",
        "status": "check_link",
        "description": "Electricity and gas: connection, bills, subscriptions.",
        "keywords": [
            "sonelgaz", "electricite", "gaz naturel", "facture gaz", "facture electricite", "electricity",
            "gas bill", "سونلغاز", "الكهرباء",
        ],
    },
    {
        "id": "ade",
        "name": "ADE (Algérienne des Eaux, water)",
        "url": "https://www.ade.dz",
        "status": "check_link",
        "description": "Drinking water: connection, bills, subscriptions.",
        "keywords": [
            "eau potable", "algerienne des eaux", "facture eau", "water bill", "water connection",
            "الجزائرية للمياه", "المياه",
        ],
    },
]

# Shown to the user when nothing matches, so "I don't know" also tells what IS covered.
COVERED_AREAS = [
    "civil status certificates (birth, marriage, death, family book)",
    "passport and biometric ID card",
    "driving licence",
    "legalisation of documents and consular services",
    "taxes and tax ID (NIF)",
    "social security (CNAS, CASNOS, Chifa card) and retirement",
    "employment and unemployment allowance",
    "criminal record and nationality certificate",
    "housing (AADL)",
    "telephone and internet (Algérie Télécom), post office",
    "university and school services",
    "electricity, gas and water",
    "laws and decrees (Journal Officiel)",
]

_ARABIC_MARKS = re.compile(r"[\u064B-\u0652\u0640]")  # diacritics and the stretching mark
_ARABIC_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"})
_HAS_ARABIC = re.compile(r"[\u0600-\u06FF]")


def normalize(text: str) -> str:
    """Make texts comparable: no accents, no capitals, no Arabic diacritics, one kind of alef."""
    text = _ARABIC_MARKS.sub("", text).translate(_ARABIC_LETTERS)
    text = unicodedata.normalize("NFD", text.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"[’`]", "'", text)
    return re.sub(r"\s+", " ", text).strip()


_INDEX = [(entry, [normalize(word) for word in entry["keywords"]]) for entry in CATALOG]


def _matches(keyword: str, query: str) -> bool:
    if _HAS_ARABIC.search(keyword):
        return keyword in query  # Arabic: prefixes like لل / بال are glued to words, so match anywhere
    return re.search(r"(?<!\w)" + re.escape(keyword), query) is not None  # Latin: start of a word


def find_sources(query: str, limit: int = 3) -> list[dict]:
    """Best matching catalog entries for a question or topic (longer keyword matches count more)."""
    text = normalize(query)
    if not text:
        return []
    scored = []
    for entry, keywords in _INDEX:
        score = sum(len(word) for word in keywords if _matches(word, text))
        if score:
            scored.append((score, entry))
    scored.sort(key=lambda item: -item[0])  # stable: on a tie, the entry listed first wins
    return [entry for _, entry in scored[:limit]]


def score_keywords(keywords: list[str], text: str) -> int:
    """How well a list of keywords matches a text (0 = no match). Same rules as find_sources."""
    query = normalize(text)
    words = [normalize(word) for word in keywords]
    return sum(len(word) for word in words if word and _matches(word, query))


def format_matches(matches: list[dict], topic: str = "") -> str:
    """The text the model receives as the result of the find_official_source tool."""
    if not matches:
        return (
            f"No official source for '{topic}' was found in the catalog. Do NOT guess a website. "
            "Tell the user clearly that this topic is not covered yet. "
            "Topics that ARE covered: " + "; ".join(COVERED_AREAS) + "."
        )
    lines = [f"Official sources for '{topic}':"]
    for number, entry in enumerate(matches, start=1):
        note = "" if entry["status"] == "verified" else " (link not yet verified by the team)"
        lines.append(f"{number}. {entry['name']} - {entry['url']}{note}\n   {entry['description']}")
    lines.append("Next: call fetch_page on one of these exact URLs. If the page is only a menu, call get_links on it.")
    return "\n".join(lines)


def extra_allowed_domains() -> tuple[str, ...]:
    """Hosts of every catalog entry, so adding a source here also allows fetching it."""
    hosts = {(urlparse(entry["url"]).hostname or "").lower().removeprefix("www.") for entry in CATALOG}
    return tuple(sorted(host for host in hosts if host))


def check_catalog() -> list[str]:
    """Return a list of problems (an empty list means the catalog is well formed)."""
    problems: list[str] = []
    seen: set[str] = set()
    for entry in CATALOG:
        name = entry.get("id", "?")
        if name in seen:
            problems.append(f"duplicate id: {name}")
        seen.add(name)
        parsed = urlparse(entry.get("url", ""))
        if parsed.scheme != "https" or not parsed.hostname:
            problems.append(f"{name}: url must be a full https address")
        if entry.get("status") not in {"verified", "check_link"}:
            problems.append(f"{name}: status must be 'verified' or 'check_link'")
        if not entry.get("keywords"):
            problems.append(f"{name}: no keywords")
        if not entry.get("description") or not entry.get("name"):
            problems.append(f"{name}: name and description are required")
    return problems
