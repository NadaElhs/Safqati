import json
from types import SimpleNamespace

from services import extraction_service
from services.decoupage_service import extraire_pages
from services.gonogo_service import calculer_gonogo


def test_extraire_pages_reconnait_marqueurs():
    texte = (
        "<!-- page 1 -->\nIntro\n"
        "--- Page 4 ---\nBudget : 500 000 MAD\n"
        "[Page 14]\nCaution : 20 000 MAD"
    )
    pages = extraire_pages(texte)
    assert pages == [
        (1, "Intro"),
        (4, "Budget : 500 000 MAD"),
        (14, "Caution : 20 000 MAD"),
    ]


def test_extraire_cite_la_page_source(monkeypatch):
    texte = (
        "<!-- page 5 -->\nEstimation : 1 800 000,00 dirhams.\n"
        "<!-- page 9 -->\nLe délai d'exécution est de huit (8) mois.\n"
        "<!-- page 14 -->\nCaution provisoire : 50 000,00 MAD.\n"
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
    assert res.sources["budget_estime"].page == 5
    assert "1 800 000" in res.sources["budget_estime"].extrait
    assert res.sources["delai"].page == 9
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
                "budget_estime": {"page": 5, "extrait": "Estimation : 1 800 000 MAD"},
                "caution_provisoire": {"page": 14, "extrait": "Caution : 50 000 MAD"},
                "delai": {"page": 9, "extrait": "Délai : 8 mois"},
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
