import re
import unicodedata

TAILLE_MAX = 6000
MOTS_CLES = (
    # Français
    "caution", "délai", "delai", "montant", "estim", "budget", "dirham", "euro",
    # Arabe (normalisé NFKC)
    "كفالة", "الكفالة", "ضمان", "مبلغ", "تقدير", "التقدير", "أجل", "اجل", "مدة", "درهم", "دراهم", "أورو",
)

# Marqueurs de fichier et de page produits par Binôme 2 :
# <!-- file="01_Avis/avis.pdf" type=AVIS -->
# <!-- page:1 methode:ocr confiance:90.8 --> ou <!-- page:NA methode:docling --> ou <!-- page 14 -->
MOTIF_MARQUEUR = re.compile(
    r"(?im)^(?:"
    r"<!--\s*file=\"([^\"]+)\"[^>]*-->"
    r"|<!--\s*page[:\s]+(\d+|NA)\b[^>]*-->"
    r"|[-=]{3,}\s*page\s+(\d+)\s*[-=]{3,}"
    r"|#{1,4}\s*page\s+(\d+)\b"
    r"|\[page\s+(\d+)\]"
    r")\s*$"
)


def normaliser_texte(texte: str) -> str:
    """Normalise l'Unicode (convertit les formes de présentation arabes FE70-FEFF en arabe standard)."""
    return unicodedata.normalize("NFKC", texte)


def extraire_pages(texte: str) -> list[tuple[str | None, int | None, str]]:
    """Découpe le Markdown par marqueurs de fichier et de page : [(fichier, page, contenu), ...]."""
    matches = list(MOTIF_MARQUEUR.finditer(texte))
    if not matches:
        return [(None, None, texte)]

    segments: list[tuple[str | None, int | None, str]] = []
    fichier_courant: str | None = None
    page_courante: int | None = None

    if matches[0].start() > 0:
        intro = texte[: matches[0].start()].strip()
        if intro:
            segments.append((None, None, intro))

    for idx, match in enumerate(matches):
        if match.group(1) is not None:
            fichier_courant = match.group(1)
            page_courante = None
        else:
            page_str = next((g for g in match.groups()[1:] if g is not None), None)
            page_courante = int(page_str) if page_str and page_str.isdigit() else None

        fin = matches[idx + 1].start() if idx + 1 < len(matches) else len(texte)
        contenu = texte[match.end() : fin].strip()
        if contenu:
            segments.append((fichier_courant, page_courante, contenu))

    return segments or [(None, None, texte)]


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
