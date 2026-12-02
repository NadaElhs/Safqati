import re

from schemas.extraction import DonneesExtraites, SourceChamp

CHAMPS_A_VERIFIER = (
    "budget_estime",
    "caution_provisoire",
    "caution_definitive_montant",
    "caution_definitive_pourcentage",
)
SEP = r"[ \u00a0\u202f.,]"


def _motif_nombre(valeur: float) -> str | None:
    """Construit la regex d'un nombre entier avec séparateurs éventuels de milliers."""
    if valeur != int(valeur):
        return None
    chiffres = str(int(valeur))
    groupes = []
    while chiffres:
        groupes.insert(0, chiffres[-3:])
        chiffres = chiffres[:-3]
    motif = (SEP + "?").join(groupes)
    return rf"(?<!\d)(?<!\d{SEP}){motif}(?!\d)(?!{SEP}\d{{3}}(?!\d))"


def _extraire_ligne_autour(texte: str, debut: int, fin: int, max_len: int = 220) -> str:
    """Retourne la ligne ou phrase contenant la correspondance [debut:fin]."""
    ligne_debut = texte.rfind("\n", 0, debut) + 1
    ligne_fin = texte.find("\n", fin)
    if ligne_fin == -1:
        ligne_fin = len(texte)
    extrait = texte[ligne_debut:ligne_fin].strip()
    if len(extrait) <= max_len:
        return extrait
    centre = max(0, debut - ligne_debut - max_len // 2)
    return extrait[centre : centre + max_len].strip()


def nombre_present(valeur: float, texte: str) -> bool:
    """Verifie qu'un nombre entier est ecrit en chiffres dans le texte."""
    regle = _motif_nombre(valeur)
    if regle is None:
        return True  # on ne controle que les entiers
    return re.search(regle, texte) is not None


def verifier(resultat: DonneesExtraites, texte: str) -> DonneesExtraites:
    for champ in CHAMPS_A_VERIFIER:
        valeur = getattr(resultat, champ)
        if valeur is not None and not nombre_present(valeur, texte):
            setattr(resultat, champ, None)
    return resultat


def trouver_source_motif(
    motif: str,
    pages: list[tuple[str | None, int | None, str]],
    flags: int = 0,
) -> SourceChamp | None:
    """Cherche un motif regex page par page et retourne la première source trouvée."""
    for fichier, num_page, contenu in pages:
        m = re.search(motif, contenu, flags)
        if m:
            return SourceChamp(
                fichier=fichier,
                page=num_page,
                extrait=_extraire_ligne_autour(contenu, m.start(), m.end()),
            )
    return None


def trouver_source_nombre(
    valeur: float,
    pages: list[tuple[str | None, int | None, str]],
    mot_cle_contexte: str | None = None,
) -> SourceChamp | None:
    """Retrouve le fichier, la page et l'extrait d'un nombre, en priorisant le contexte s'il est fourni."""
    regle = _motif_nombre(valeur)
    if regle is None:
        regle = re.escape(str(valeur))

    if mot_cle_contexte:
        for fichier, num_page, contenu in pages:
            for m in re.finditer(regle, contenu):
                ligne = _extraire_ligne_autour(contenu, m.start(), m.end())
                if re.search(mot_cle_contexte, ligne, re.IGNORECASE):
                    return SourceChamp(fichier=fichier, page=num_page, extrait=ligne)

    return trouver_source_motif(regle, pages)
