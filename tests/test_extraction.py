import json
from types import SimpleNamespace

import pytest

from models.tender import StatutDCE
from schemas.extraction import DonneesExtraites
from services import extraction_service
from services.decoupage_service import decouper, filtrer_pertinents
from services.extraction_service import (
    analyser_dce,
    completer,
    detecter_delai,
    detecter_devise,
    fusionner,
)


def test_texte_court_non_decoupe():
    assert decouper("# Titre\nTexte court") == ["# Titre\nTexte court"]


def test_texte_long_decoupe_sans_perte():
    texte = "\n\n".join(f"## Article {i}\n" + "mot " * 300 for i in range(30))
    morceaux = decouper(texte, taille_max=3000)
    assert len(morceaux) > 1
    assert all(len(m) <= 3000 for m in morceaux)
    assert "".join(morceaux) == texte


def test_filtre_garde_les_morceaux_utiles():
    m = ["Texte sans rapport", "La caution provisoire est de 5 000 dirhams"]
    assert filtrer_pertinents(m) == [m[1]]


def test_fusion_prend_la_premiere_valeur_non_nulle():
    a = DonneesExtraites(budget_estime=100.0)
    b = DonneesExtraites(budget_estime=999.0, delai_valeur=6, delai_unite="mois")
    f = fusionner([a, b])
    assert f.budget_estime == 100.0
    assert f.delai_valeur == 6


def test_devise_detectee():
    assert detecter_devise("vingt mille dirhams") == "MAD"
    assert detecter_devise("5 000 euros") == "EUR"
    assert detecter_devise("rien du tout") is None


def test_delai_detecte():
    assert detecter_delai("Le délai d'exécution est fixé à six (6) mois") == (6, "mois")
    assert detecter_delai("délai de 90 jours") == (90, "jours")


def test_completer_ajoute_devise_et_delai():
    texte = "Le délai d'exécution est de six (6) mois. Caution : 20 000 dirhams."
    r = completer(DonneesExtraites(caution_provisoire=20000.0), texte)
    assert r.devise == "MAD"
    assert (r.delai_valeur, r.delai_unite) == (6, "mois")
    assert r.delai_en_jours() == 180


def test_extraire_avec_llm_simule(monkeypatch):
    reponse = json.dumps({"budget_estime": 1200000, "delai_valeur": 6, "delai_unite": "mois"})
    monkeypatch.setattr(extraction_service, "appeler_llm", lambda texte: reponse)
    r = extraction_service.extraire("# Test\nBudget 1 200 000 dirhams")
    assert r.budget_estime == 1200000.0
    assert r.devise == "MAD"


def test_reponse_invalide_leve_une_erreur(monkeypatch):
    monkeypatch.setattr(extraction_service, "appeler_llm", lambda texte: "ceci n'est pas du json")
    with pytest.raises(ValueError):
        extraction_service.extraire("# Test\ncaution 5 dirhams")


def test_analyser_dce_met_a_jour_tender_documents(monkeypatch):
    class FakeDB:
        def __init__(self):
            self.committed = False
            self.refreshed = False

        def commit(self):
            self.committed = True

        def refresh(self, obj):
            self.refreshed = True

    reponse = json.dumps({"budget_estime": 500000, "caution_provisoire": 10000})
    monkeypatch.setattr(extraction_service, "appeler_llm", lambda texte: reponse)

    dce = SimpleNamespace(
        reference_offre="AO-2026-01",
        contenu_markdown="# DCE\nBudget : 500 000 MAD. Caution provisoire : 10 000 MAD.",
        status=StatutDCE.A_ANALYSER.value,
        donnees_extraites=None,
        message_erreur=None,
    )
    db = FakeDB()
    res = analyser_dce(db, dce)

    assert db.committed and db.refreshed
    assert res.status == StatutDCE.TERMINE.value
    assert res.donnees_extraites["budget_estime"] == 500000.0
    assert res.donnees_extraites["caution_provisoire"] == 10000.0
    assert res.message_erreur is None
