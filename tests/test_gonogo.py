import json
from types import SimpleNamespace

from services import extraction_service
from services.decoupage_service import extraire_pages, filtrer_pertinents, normaliser_texte
from services.extraction_service import detecter_delai, detecter_devise
from services.gonogo_service import calculer_gonogo


def test_extraire_pages_reconnait_marqueurs():
    texte = (
        "<!-- page 1 -->\nIntro\n"
        "--- Page 4 ---\nBudget : 500 000 MAD\n"
        "[Page 14]\nCaution : 20 000 MAD"
    )
    pages = extraire_pages(texte)
    assert pages == [
        (None, 1, "Intro"),
        (None, 4, "Budget : 500 000 MAD"),
        (None, 14, "Caution : 20 000 MAD"),
    ]


def test_extraire_pages_reconnait_format_binome2_et_fichiers():
    texte = (
        '<!-- file="01_Avis/avis_bilingue_scan.pdf" type=AVIS -->\n'
        '<!-- page:1 methode:ocr confiance:90.8 -->\n'
        'الكفالة المؤقتة: 20.000,00 درهم\n'
        '<!-- file="03_CPS/CPS_arabe.docx" type=CPS -->\n'
        '<!-- page:NA methode:docling -->\n'
        'التقدير المالي: 1.250.000,00 درهم'
    )
    pages = extraire_pages(texte)
    assert pages == [
        ("01_Avis/avis_bilingue_scan.pdf", 1, "الكفالة المؤقتة: 20.000,00 درهم"),
        ("03_CPS/CPS_arabe.docx", None, "التقدير المالي: 1.250.000,00 درهم"),
    ]


def test_support_arabe_normalisation_devise_delai_et_filtre():
    # Formes de présentation arabes (FE70-FEFF) issues d'un PDF natif
    brut = "ﻧﻈﺎﻡ ﺍﻻﺳﺘﺸﺎﺭﺓ — الكفالة المؤقتة: 20.000,00 درهم — أجل التنفيذ: 90 يوما"
    norm = normaliser_texte(brut)
    assert "نظام الاستشارة" in norm
    assert filtrer_pertinents([norm]) == [norm]
    assert detecter_devise(norm) == "MAD"
    assert detecter_delai(norm) == (90, "jours")


def test_extraire_cite_la_page_source(monkeypatch):
    texte = (
        '<!-- file="02_RC/RC_arabe.pdf" type=RC -->\n'
        '<!-- page:1 methode:natif -->\n'
        "التقدير المالي لصاحب المشروع: 1.800.000,00 درهم.\n"
        '<!-- page:2 methode:natif -->\n'
        "أجل التنفيذ: 8 أشهر.\n"
        '<!-- file="01_Avis/avis.pdf" type=AVIS -->\n'
        '<!-- page:14 methode:ocr confiance:91.0 -->\n'
        "الكفالة المؤقتة: 50.000,00 درهم.\n"
    )
    reponse = json.dumps({
        "budget_estime": 1800000,
        "devise": "MAD",
        "delai_valeur": 8,
        "delai_unite": "mois",
        "caution_provisoire": 50000,
    })
    monkeypatch.setattr(extraction_service, "appeler_llm", lambda _: reponse)

    res = extraction_service.extraire(texte)
    assert res.sources["budget_estime"].fichier == "02_RC/RC_arabe.pdf"
    assert res.sources["budget_estime"].page == 1
    assert "1.800.000" in res.sources["budget_estime"].extrait
    assert res.sources["delai"].fichier == "02_RC/RC_arabe.pdf"
    assert res.sources["delai"].page == 2
    assert res.sources["caution_provisoire"].fichier == "01_Avis/avis.pdf"
    assert res.sources["caution_provisoire"].page == 14


def test_gonogo_retourne_go_avec_pages_sources():
    tender = SimpleNamespace(
        reference_id="AO-45-2026",
        lieu_execution="CASABLANCA",
        estimation_mad=1800000,
        caution_mad=50000,
        sous_categories=["BTP", "Réhabilitation"],
    )
    dce = SimpleNamespace(
        reference_offre="AO-45-2026",
        donnees_extraites={
            "budget_estime": 1800000,
            "devise": "MAD",
            "delai_valeur": 8,
            "delai_unite": "mois",
            "caution_provisoire": 50000,
            "sources": {
                "budget_estime": {"fichier": "02_RC/RC.pdf", "page": 5, "extrait": "Estimation : 1 800 000 MAD"},
                "caution_provisoire": {"fichier": "01_Avis/avis.pdf", "page": 14, "extrait": "Caution : 50 000 MAD"},
                "delai": {"fichier": "02_RC/RC.pdf", "page": 9, "extrait": "Délai : 8 mois"},
            },
        },
    )
    profil = SimpleNamespace(
        plafond_estimation_mad=3000000,
        plafond_caution_mad=100000,
        zones_intervention=["CASABLANCA", "RABAT"],
        sous_categories_acceptees=["btp"],
    )

    res = calculer_gonogo(tender, dce, profil)
    assert res.decision == "GO"
    assert res.score == 100
    pages_par_critere = {f.critere: f.page_source for f in res.facteurs}
    assert pages_par_critere["Budget estimé"] == 5
    assert pages_par_critere["Caution provisoire"] == 14
    assert pages_par_critere["Délai d'exécution"] == 9


def test_gonogo_retourne_no_go_si_caution_depassee():
    tender = SimpleNamespace(
        reference_id="AO-99-2026",
        lieu_execution="CASABLANCA",
        estimation_mad=None,
        caution_mad=None,
        sous_categories=["BTP"],
    )
    dce = SimpleNamespace(
        reference_offre="AO-99-2026",
        donnees_extraites={
            "budget_estime": 1000000,
            "caution_provisoire": 200000,
            "sources": {"caution_provisoire": {"page": 14, "extrait": "Caution 200 000 MAD"}},
        },
    )
    profil = SimpleNamespace(
        plafond_estimation_mad=2000000,
        plafond_caution_mad=80000,
        zones_intervention=["CASABLANCA"],
        sous_categories_acceptees=["btp"],
    )

    res = calculer_gonogo(tender, dce, profil)
    assert res.decision == "NO_GO"
    caution_facteur = next(f for f in res.facteurs if f.critere == "Caution provisoire")
    assert caution_facteur.impact == "negatif"
    assert caution_facteur.page_source == 14
