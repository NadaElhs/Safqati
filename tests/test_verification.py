from schemas.extraction import DonneesExtraites
from services.verification_service import nombre_present, verifier


def test_formats_acceptes():
    assert nombre_present(1200000, "montant 1 200 000,00 dirhams")
    assert nombre_present(1200000, "montant 1200000 DH")
    assert nombre_present(20000, "caution (20.000,00)")


def test_nombre_absent():
    assert not nombre_present(75000, "caution 30 000 et 3 %")


def test_pas_de_faux_positif_sur_un_nombre_plus_grand():
    assert not nombre_present(200000, "montant 1 200 000 dirhams")


def test_verifier_retire_la_valeur_inventee():
    r = DonneesExtraites(caution_definitive_montant=75000.0, caution_provisoire=30000.0)
    v = verifier(r, "Caution provisoire : 30 000,00 dirhams. Definitive : 3 %.")
    assert v.caution_definitive_montant is None
    assert v.caution_provisoire == 30000.0
