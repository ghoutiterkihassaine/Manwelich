"""Offline tests for the source catalog (no network, no Ollama).

Run:  uv run tests_catalog.py
"""
from catalog import check_catalog, extra_allowed_domains, find_sources, format_matches, normalize, score_keywords


def first(query: str) -> str:
    matches = find_sources(query)
    return matches[0]["id"] if matches else "-"


def test_catalog_is_well_formed():
    assert check_catalog() == [], check_catalog()


def test_questions_in_three_languages_find_the_right_site():
    assert first("ما هي الوثائق المطلوبة للحصول على جواز السفر؟") == "passport"
    assert first("What documents do I need for a biometric passport?") == "passport"
    assert first("Comment légaliser un document au ministère des Affaires étrangères ?") == "mfa-legalisation"
    assert first("كيف أصدق وثائقي لدى وزارة الخارجية؟") == "mfa-legalisation"
    assert first("كيف أستخرج شهادة الميلاد رقم 12 س؟") == "birth-12s"
    assert first("How do I pay my taxes online?") == "jibayatic"
    assert first("Comment renouveler ma carte Chifa ?") == "cnas"
    assert first("كيف أشترك في خدمة الإنترنت لدى اتصالات الجزائر؟") == "algerie-telecom"
    assert first("How do I get a driving licence?") == "interior-services"
    assert first("Je veux m'inscrire à l'AADL pour un logement") == "aadl"
    assert first("Comment obtenir un casier judiciaire ?") == "dzds"  # the online route is listed first


def test_darija_and_spelling_variants():
    assert first("كيفاش نخرج جواز السفر البيومتري؟") == "passport"  # Algerian Arabic
    assert first("اريد شهادة الجنسيه") in {"dzds", "justice"}  # ة written as ه, alef without hamza
    assert first("EXTRAIT DE NAISSANCE") == "dzds"  # capitals and accents do not matter
    assert first("acte de naissance") == "dzds"


def test_unknown_topic_returns_nothing_and_says_what_is_covered():
    assert find_sources("ركوب الخيل") == []
    assert find_sources("") == []
    assert find_sources("Un système unifié") == []  # "nif" inside "unifié" must not match
    text = format_matches([], "horse riding")
    assert "Do NOT guess" in text and "passport" in text


def test_result_text_marks_unverified_links():
    text = format_matches(find_sources("carte chifa"), "carte chifa")
    assert "https://cnas.dz" in text and "not yet verified" in text
    verified = format_matches(find_sources("passeport"), "passeport")
    assert "https://passeport.interieur.gov.dz" in verified and "not yet verified" not in verified


def test_allowed_domains_follow_the_catalog():
    domains = extra_allowed_domains()
    assert "aadl.com.dz" in domains and "jibayatic.mf.gov.dz" in domains
    assert not any(domain.startswith("www.") for domain in domains)


def test_score_keywords():
    assert score_keywords(["جواز السفر"], "كيف أحصل على جواز السفر؟") > 0
    assert score_keywords(["passeport"], "Mon PASSEPORT est perdu") > 0
    assert score_keywords(["passeport"], "Comment payer mes impôts ?") == 0
    assert score_keywords([], "anything") == 0


def test_normalize():
    assert normalize("  Légalisation   DES Documents ") == "legalisation des documents"
    assert normalize("شَهَادَةُ الْمِيلَادِ") == normalize("شهادة الميلاد")
    assert normalize("أمر") == normalize("امر") == normalize("إمر")  # alef forms are unified
    assert normalize("المدرسة") == normalize("المدرسه")  # ة and ه are unified


if __name__ == "__main__":
    test_catalog_is_well_formed()
    test_questions_in_three_languages_find_the_right_site()
    test_darija_and_spelling_variants()
    test_unknown_topic_returns_nothing_and_says_what_is_covered()
    test_result_text_marks_unverified_links()
    test_allowed_domains_follow_the_catalog()
    test_score_keywords()
    test_normalize()
    print("All catalog tests passed.")
