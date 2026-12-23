"""Official Algerian administrative portals and URL allowlist."""
from urllib.parse import urlparse

from catalog import extra_allowed_domains

OFFICIAL_SOURCES: list[dict[str, str]] = [
    {
        "name": "Dzair Digital Services",
        "name_ar": "بوابة الجزائر للخدمات الرقمية",
        "url": "https://dzds.dz",
        "description": "Unified government portal. Birth certificates, casier judiciaire, NIF, CASNOS and more online.",
        "description_ar": "البوابة الحكومية الموحدة: شهادات الميلاد، صحيفة السوابق القضائية، رقم التعريف، كاسنوس وغيرها.",
        "status": "verified",
    },
    {
        "name": "Interior Services",
        "name_ar": "خدمات وزارة الداخلية",
        "url": "https://services.interieur.gov.dz",
        "description": "Entry point for Ministry of Interior services: ID, passport, licence.",
        "description_ar": "بوابة خدمات وزارة الداخلية: بطاقة التعريف، جواز السفر، رخصة السياقة.",
        "status": "verified",
    },
    {
        "name": "Passport Portal",
        "name_ar": "بوابة جواز السفر البيومتري",
        "url": "https://passeport.interieur.gov.dz",
        "description": "Passport and biometric ID requests, application tracking, forms.",
        "description_ar": "طلب جواز السفر وبطاقة التعريف البيومترية، متابعة الطلب والاستمارات.",
        "status": "verified",
    },
    {
        "name": "Birth Certificate 12S",
        "name_ar": "طلب شهادة الميلاد 12س",
        "url": "https://demande12s.interieur.gov.dz",
        "description": "Online request for the special 12S birth certificate.",
        "description_ar": "الطلب الإلكتروني لشهادة الميلاد الخاصة 12س.",
        "status": "verified",
    },
    {
        "name": "Ministry of Interior",
        "name_ar": "وزارة الداخلية والجماعات المحلية",
        "url": "https://interieur.gov.dz",
        "description": "Main site: news, etat civil, local administration announcements.",
        "description_ar": "الموقع الرسمي لوزارة الداخلية: الأخبار، الحالة المدنية وإعلانات الإدارة المحلية.",
        "status": "verified",
    },
    {
        "name": "Foreign Affairs",
        "name_ar": "وزارة الشؤون الخارجية (التصديق)",
        "url": "https://mfa.gov.dz/services-for-algerians/legalisation-of-documents-1",
        "description": "Legalization of documents, T@SDIK service, consular procedures.",
        "description_ar": "تصديق الوثائق، خدمة تصديق، والإجراءات القنصلية.",
        "status": "verified",
    },
    {
        "name": "Algérie Télécom",
        "name_ar": "اتصالات الجزائر",
        "url": "https://www.algerietelecom.dz",
        "description": "Actel procedures: new line, internet, transfers, termination.",
        "description_ar": "خدمات الوكالة التجارية: خط جديد، الإنترنت، التحويل وفسخ العقد.",
        "status": "check_link",
    },
    {
        "name": "CNAS",
        "name_ar": "الصندوق الوطني للتأمينات الاجتماعية (كناس)",
        "url": "https://cnas.dz",
        "description": "Social security for employees: affiliation, Chifa card, attestations.",
        "description_ar": "الضمان الاجتماعي للأجراء: الانتساب، بطاقة الشفاء، الشهادات.",
        "status": "check_link",
    },
    {
        "name": "Ministry of Justice",
        "name_ar": "وزارة العدل",
        "url": "https://www.mjustice.dz",
        "description": "Casier judiciaire, nationality certificate, court procedures.",
        "description_ar": "صحيفة السوابق القضائية، شهادة الجنسية، والإجراءات القضائية.",
        "status": "check_link",
    },
    {
        "name": "Algérie Poste",
        "name_ar": "بريد الجزائر",
        "url": "https://www.poste.dz",
        "description": "Post office services, T@SDIK submission, CCP accounts.",
        "description_ar": "خدمات البريد، إيداع ملفات تصديق، والحسابات البريدية الجارية.",
        "status": "check_link",
    },
    {
        "name": "Journal Officiel",
        "name_ar": "الجريدة الرسمية",
        "url": "https://www.joradp.dz",
        "description": "Laws and decrees that legally define required documents.",
        "description_ar": "القوانين والمراسيم التي تحدد الوثائق المطلوبة رسمياً.",
        "status": "check_link",
    },
]

ALLOWED_DOMAINS: tuple[str, ...] = (
    "dzds.dz",
    "interieur.gov.dz",
    "mfa.gov.dz",
    "algerietelecom.dz",
    "cnas.dz",
    "mjustice.dz",
    "mjustice.gov.dz",
    "poste.dz",
    "joradp.dz",
    "gov.dz",  # any official Algerian government site (ministries, agencies)
)

# Every portal added to catalog.py is allowed automatically.
ALLOWED_DOMAINS = ALLOWED_DOMAINS + extra_allowed_domains()


def _normalize_host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host.removeprefix("www.")


def is_allowed_url(url: str, extra_urls: set[str] | None = None) -> bool:
    """Allow official portal domains (including subdomains) or URLs explicitly given by the user."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False

    host = _normalize_host(url)
    if any(host == domain or host.endswith(f".{domain}") for domain in ALLOWED_DOMAINS):
        return True

    if extra_urls:
        extra_hosts = {_normalize_host(item) for item in extra_urls}
        return host in extra_hosts

    return False


def format_sources_for_prompt() -> str:
    """Format official portals for inclusion in the agent system prompt."""
    lines = []
    for src in OFFICIAL_SOURCES:
        lines.append(
            f"- {src['name']} ({src['name_ar']}): {src['url']} — {src['description']}"
        )
    return "\n".join(lines)
