import re

from pydantic import ValidationError
from sqlalchemy.orm import Session

from models.tender import StatutDCE, TenderDocuments
from schemas.extraction import DonneesExtraites, DonneesExtraitesLLM
from services.decoupage_service import (
    decouper,
    extraire_pages,
    filtrer_pertinents,
    normaliser_texte,
)
from services.llm_service import appeler_llm
from services.verification_service import trouver_source_motif, trouver_source_nombre, verifier

CHAMPS_CLES = ("budget_estime", "delai_valeur", "caution_provisoire")
CONTEXTES_CHAMPS = {
    "budget_estime": r"estim|budget|montant|تقدير|مبلغ",
    "caution_provisoire": r"provisoire|caution|كفالة|مؤقتة",
    "caution_definitive_montant": r"d[ée]finitif|d[ée]finitive|نهائية",
    "caution_definitive_pourcentage": r"d[ée]finitif|d[ée]finitive|نهائية|%",
}


def detecter_devise(texte: str) -> str | None:
    t = normaliser_texte(texte).lower()
    if re.search(r"dirhams?|\bdhs?\b|\bmad\b|درهم|دراهم", t):
        return "MAD"
    if re.search(r"euros?|\beur\b|€|أورو|يورو", t):
        return "EUR"
    return None


def detecter_delai(texte: str) -> tuple[int, str] | None:
    t = normaliser_texte(texte).lower()
    m = re.search(r"d[ée]lai[^.]{0,200}?(\d+)\)?\s*(jours?|semaines?|mois)", t)
    if m:
        unite = {"jour": "jours", "semaine": "semaines", "mois": "mois"}[
            re.match(r"jour|semaine|mois", m.group(2)).group(0)
        ]
        return int(m.group(1)), unite

    m_ar = re.search(
        r"(?:أجل|اجل)\s+(?:التنفيذ|التسليم|الإنجاز|الانجاز)[^\n.]{0,80}?(\d+)\s*(يوم|يوما|أيام|ايام|أسبوع|اسبوع|أسابيع|اسابيع|شهر|شهرا|أشهر|اشهر)",
        t,
    )
    if m_ar:
        u = m_ar.group(2)
        if u in ("يوم", "يوما", "أيام", "ايام"):
            return int(m_ar.group(1)), "jours"
        if u in ("أسبوع", "اسبوع", "أسابيع", "اسابيع"):
            return int(m_ar.group(1)), "semaines"
        return int(m_ar.group(1)), "mois"
    return None


def completer(resultat: DonneesExtraites, texte: str) -> DonneesExtraites:
    a_un_montant = (
        resultat.budget_estime is not None
        or resultat.caution_provisoire is not None
        or resultat.caution_definitive_montant is not None
    )
    if resultat.devise is None and a_un_montant:
        resultat.devise = detecter_devise(texte)

    if resultat.delai_unite is None or resultat.delai_valeur is None:
        delai = detecter_delai(texte)
        if delai:
            if resultat.delai_valeur is None:
                resultat.delai_valeur = delai[0]
            if resultat.delai_unite is None:
                resultat.delai_unite = delai[1]
    return resultat


def fusionner(resultats: list[DonneesExtraites]) -> DonneesExtraites:
    """Pour chaque champ, garde la premiere valeur non nulle trouvee."""
    fusion = {}
    for champ in DonneesExtraitesLLM.model_fields:
        fusion[champ] = None
        for r in resultats:
            valeur = getattr(r, champ)
            if valeur is not None:
                fusion[champ] = valeur
                break
    return DonneesExtraites(**fusion)


def _suffisant(r: DonneesExtraites) -> bool:
    return all(getattr(r, c) is not None for c in CHAMPS_CLES)


def enrichir_sources(resultat: DonneesExtraites, texte: str) -> DonneesExtraites:
    """Rattache chaque champ extrait à son fichier, sa page source et son extrait."""
    pages = extraire_pages(texte)
    sources = {}

    for champ, contexte in CONTEXTES_CHAMPS.items():
        valeur = getattr(resultat, champ)
        if valeur is not None:
            src = trouver_source_nombre(valeur, pages, mot_cle_contexte=contexte)
            if src:
                sources[champ] = src

    if resultat.delai_valeur is not None and resultat.delai_unite is not None:
        unites_ar = {
            "jours": r"jours?|يوم|يوما|أيام|ايام",
            "semaines": r"semaines?|أسبوع|اسبوع|أسابيع|اسابيع",
            "mois": r"mois|شهر|شهرا|أشهر|اشهر",
        }[resultat.delai_unite]
        motif_delai = rf"(?:d[ée]lai|أجل|اجل)[^.\n]{{0,120}}?{resultat.delai_valeur}\)?\s*(?:{unites_ar})"
        src = trouver_source_motif(motif_delai, pages, flags=re.IGNORECASE)
        if not src:
            src = trouver_source_motif(
                rf"\b{resultat.delai_valeur}\)?\s*(?:{unites_ar})",
                pages,
                flags=re.IGNORECASE,
            )
        if src:
            sources["delai"] = src

    if resultat.devise is not None:
        motif_devise = (
            r"dirhams?|\bdhs?\b|\bmad\b|درهم|دراهم"
            if resultat.devise == "MAD"
            else r"euros?|\beur\b|€|أورو|يورو"
        )
        src = trouver_source_motif(motif_devise, pages, flags=re.IGNORECASE)
        if src:
            sources["devise"] = src

    resultat.sources = sources
    return resultat


def extraire_morceau(texte: str, tentatives: int = 2) -> DonneesExtraites:
    derniere_erreur = None
    for _ in range(tentatives):
        brut = appeler_llm(texte)
        try:
            return DonneesExtraites.model_validate_json(brut)
        except ValidationError as e:
            derniere_erreur = e
    raise ValueError(f"Extraction invalide apres {tentatives} essais : {derniere_erreur}")


def extraire(texte: str, tentatives: int = 2) -> DonneesExtraites:
    texte = normaliser_texte(texte)
    morceaux = decouper(texte)
    if len(morceaux) > 1:
        morceaux = filtrer_pertinents(morceaux)

    resultats, erreurs = [], []
    for morceau in morceaux:
        try:
            resultats.append(extraire_morceau(morceau, tentatives))
        except ValueError as e:
            erreurs.append(str(e))
            continue
        if _suffisant(fusionner(resultats)):
            break

    if morceaux and not resultats:
        raise ValueError(erreurs[0])
    resultat = completer(verifier(fusionner(resultats), texte), texte)
    return enrichir_sources(resultat, texte)


def analyser_dce(db: Session, dce: TenderDocuments) -> TenderDocuments:
    """Extrait les entites d'un TenderDocuments pret (status A_ANALYSER) et enregistre le JSON."""
    try:
        if not dce.contenu_markdown or not dce.contenu_markdown.strip():
            raise ValueError("contenu_markdown vide")
        resultat = extraire(dce.contenu_markdown)
        dce.donnees_extraites = resultat.model_dump(mode="json")
        dce.status = StatutDCE.TERMINE.value
        dce.message_erreur = None
    except Exception as e:
        dce.status = StatutDCE.ERREUR.value
        dce.message_erreur = str(e)[:2000]
    db.commit()
    db.refresh(dce)
    return dce
