import re

TAILLE_MAX = 6000
MOTS_CLES = ("caution", "délai", "delai", "montant", "estim", "budget", "dirham", "euro")

# Formats de marqueurs de page reconnus (Binôme 2 : Docling / Marker / PyMuPDF)
MOTIF_PAGE = re.compile(
    r"(?im)^(?:"
    r"<!--\s*page\s+(\d+)\s*-->"
    r"|[-=]{3,}\s*page\s+(\d+)\s*[-=]{3,}"
    r"|#{1,4}\s*page\s+(\d+)\b"
    r"|\[page\s+(\d+)\]"
    r")\s*$"
)


def extraire_pages(texte: str) -> list[tuple[int | None, str]]:
    """Découpe le Markdown par marqueurs de page en conservant le numéro de page."""
    matches = list(MOTIF_PAGE.finditer(texte))
    if not matches:
        return [(None, texte)]

    pages: list[tuple[int | None, str]] = []
    if matches[0].start() > 0:
        intro = texte[: matches[0].start()].strip()
        if intro:
            pages.append((None, intro))

    for idx, match in enumerate(matches):
        num_str = next(g for g in match.groups() if g is not None)
        fin = matches[idx + 1].start() if idx + 1 < len(matches) else len(texte)
        contenu = texte[match.end() : fin].strip()
        pages.append((int(num_str), contenu))
    return pages


def _couper_long(section: str, taille_max: int) -> list[str]:
    """Coupe une section trop longue par paragraphes, sans rien perdre."""
    if len(section) <= taille_max:
        return [section]
    parties, courant = [], ""
    for para in re.split(r"(?<=\n\n)", section):
        while len(para) > taille_max:
            if courant:
                parties.append(courant)
                courant = ""
            parties.append(para[:taille_max])
            para = para[taille_max:]
        if len(courant) + len(para) > taille_max:
            parties.append(courant)
            courant = ""
        courant += para
    if courant:
        parties.append(courant)
    return parties


def decouper(texte: str, taille_max: int = TAILLE_MAX) -> list[str]:
    if len(texte) <= taille_max:
        return [texte]
    sections = [s for s in re.split(r"(?m)^(?=#{1,4}\s)", texte) if s]
    morceaux, courant = [], ""
    for section in sections:
        for partie in _couper_long(section, taille_max):
            if courant and len(courant) + len(partie) > taille_max:
                morceaux.append(courant)
                courant = ""
            courant += partie
    if courant:
        morceaux.append(courant)
    return morceaux


def filtrer_pertinents(morceaux: list[str]) -> list[str]:
    return [m for m in morceaux if any(mot in m.lower() for mot in MOTS_CLES)]
