"""
services/parser_service.py  (Binôme 2)

Pipeline : MinIO (ZIP du DCE) -> dézippage -> Markdown par fichier -> texte consolidé
           -> MinIO (bucket des markdowns).

Les fonctions de traitement (extraction ZIP, OCR Tesseract, PyMuPDF, Docling, fusion)
viennent du notebook Version2.ipynb ; seule la couche MinIO est nouvelle.

Variables d'environnement (déjà définies dans docker-compose.yml) :
    MINIO_ENDPOINT      ex. http://minio:9000
    MINIO_ACCESS_KEY
    MINIO_SECRET_KEY
    MINIO_BUCKET        bucket source des ZIP            (défaut : dce-files)
    MINIO_BUCKET_MD     bucket de sortie des markdowns   (défaut : dce-markdowns, créé si absent)

Sortie dans MINIO_BUCKET_MD : un seul fichier par DCE, nommé comme le ZIP.
    Pour le ZIP "AO-123.zip"  ->  "AO-123.md"
Ce fichier est le Markdown fusionné de tous les fichiers du DCE. Les Markdown intermédiaires
(un par fichier), les .json et le manifest ne vivent que dans un dossier temporaire, supprimé à la fin.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import tempfile
import time
import zipfile
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

try:
    import pymupdf as fitz  # nom récent de PyMuPDF
except ImportError:  # anciennes versions
    import fitz

import pytesseract
from PIL import Image
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
from docling.document_converter import DocumentConverter, PdfFormatOption

# --------------------------------------------------------------------------- #
# Paramètres
# --------------------------------------------------------------------------- #
SEUIL_CARACTERES = 50        # en dessous : la page est considérée comme scannée
COUVERTURE_IMAGE = 0.85      # une image couvrant >= 85 % de la page + peu de texte = scan
DPI_OCR = 300
EXT_PDF = {".pdf"}
EXT_DOCX = {".docx"}
EXT_IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
CHEMINS_TESSERACT_WINDOWS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]


def log(message: str) -> None:
    print(message, flush=True)


# =========================================================================== #
# PARTIE 1 : MinIO (boto3)
# =========================================================================== #
def _bucket_source() -> str:
    return os.getenv("MINIO_BUCKET", "dce-files")


def _bucket_markdown() -> str:
    return os.getenv("MINIO_BUCKET_MD", "dce-markdowns")


@lru_cache(maxsize=1)
def _get_s3():
    return boto3.client(
        "s3",
        endpoint_url=os.getenv("MINIO_ENDPOINT", "http://minio:9000"),
        aws_access_key_id=os.getenv("MINIO_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("MINIO_SECRET_KEY"),
        region_name="us-east-1",  # valeur factice requise par boto3
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def assurer_bucket(bucket: str) -> None:
    """Crée le bucket s'il n'existe pas."""
    s3 = _get_s3()
    try:
        s3.head_bucket(Bucket=bucket)
    except ClientError:
        s3.create_bucket(Bucket=bucket)
        log(f"Bucket créé : {bucket}")


def lister_zips(prefix: str = "") -> list[str]:
    """Liste les clés des .zip du bucket source."""
    s3 = _get_s3()
    cles: list[str] = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=_bucket_source(), Prefix=prefix):
        for obj in page.get("Contents", []):
            if obj["Key"].lower().endswith(".zip"):
                cles.append(obj["Key"])
    return sorted(cles)


def _cle_markdown(cle_zip: str) -> str:
    """'AO-123.zip' -> 'AO-123.md' (clé du Markdown fusionné dans le bucket markdowns)."""
    base = cle_zip[:-4] if cle_zip.lower().endswith(".zip") else cle_zip
    return f"{base}.md"


def deja_traite(cle_zip: str) -> bool:
    """Vrai si le Markdown de ce DCE existe déjà dans le bucket des markdowns."""
    try:
        _get_s3().head_object(Bucket=_bucket_markdown(), Key=_cle_markdown(cle_zip))
        return True
    except ClientError:
        return False


def telecharger_zip(cle_zip: str, dossier: str) -> str:
    """Télécharge le ZIP depuis MinIO dans `dossier` et retourne son chemin local."""
    chemin = os.path.join(dossier, os.path.basename(cle_zip))
    _get_s3().download_file(_bucket_source(), cle_zip, chemin)
    return chemin


def uploader_markdown(cle_zip: str, texte: str) -> str:
    """Envoie le Markdown fusionné du DCE dans le bucket markdowns. Retourne la clé créée."""
    assurer_bucket(_bucket_markdown())
    cle = _cle_markdown(cle_zip)
    _get_s3().put_object(
        Bucket=_bucket_markdown(),
        Key=cle,
        Body=texte.encode("utf-8"),
        ContentType="text/markdown; charset=utf-8",
    )
    return cle


def lire_markdown_consolide(cle_zip: str) -> str:
    """Relit le Markdown fusionné d'un DCE depuis MinIO (utile au Binôme 3 ou pour contenu_markdown)."""
    obj = _get_s3().get_object(Bucket=_bucket_markdown(), Key=_cle_markdown(cle_zip))
    return obj["Body"].read().decode("utf-8")


# =========================================================================== #
# PARTIE 2 : traitement documentaire (repris du notebook)
# =========================================================================== #
# --------------------------------------------------------------------------- #
# 1. Extraction du ZIP (avec filtre des fichiers parasites)
# --------------------------------------------------------------------------- #
def corriger_nom(nom: str) -> str:
    # Les ZIP créés sous Windows encodent parfois les accents en CP437 au lieu d'UTF-8
    try:
        return nom.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return nom


def extraire_zip(zip_path: str, dest: str) -> list[Path]:
    dest = Path(dest).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    fichiers: list[Path] = []

    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            nom = info.filename if info.flag_bits & 0x800 else corriger_nom(info.filename)
            if "__MACOSX" in nom or Path(nom).name.startswith("~$"):
                continue
            cible = (dest / nom).resolve()

            # Protection zip slip : le fichier doit rester dans dest
            if not cible.is_relative_to(dest):
                log(f"chemin dangereux ignoré : {info.filename}")
                continue

            cible.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(cible, "wb") as out:
                shutil.copyfileobj(src, out)  # copie par blocs (évite de charger tout le fichier en RAM)
            fichiers.append(cible)

    return fichiers


# --------------------------------------------------------------------------- #
# 2. Tesseract
# --------------------------------------------------------------------------- #
def configurer_tesseract() -> str | None:
    """Retourne la chaîne de langues à utiliser (ex. 'fra+ara'), ou None si indisponible."""
    cmd = os.environ.get("TESSERACT_CMD")
    if not cmd:
        cmd = next((p for p in CHEMINS_TESSERACT_WINDOWS if Path(p).exists()), None)
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd

    try:
        disponibles = set(pytesseract.get_languages(config=""))
    except Exception as e:  # tesseract introuvable
        log(f"[AVERTISSEMENT] Tesseract indisponible ({e}). Les pages scannées ne seront pas lues.")
        return None

    langues = [l for l in ("fra", "ara", "eng") if l in disponibles]
    manquantes = [l for l in ("fra", "ara", "eng") if l not in disponibles]
    if manquantes:
        log(f"[AVERTISSEMENT] Langues Tesseract manquantes : {manquantes}")
    return "+".join(langues) if langues else None


def ocr_image(img: Image.Image, langues: str) -> tuple[str, float | None]:
    """OCR d'une image. Retourne (texte, confiance moyenne 0-100)."""
    data = pytesseract.image_to_data(img, lang=langues, output_type=pytesseract.Output.DICT)
    lignes: dict[tuple, list[str]] = {}
    confiances: list[float] = []
    for i, mot in enumerate(data["text"]):
        mot = mot.strip()
        if not mot:
            continue
        cle = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lignes.setdefault(cle, []).append(mot)
        conf = float(data["conf"][i])
        if conf >= 0:
            confiances.append(conf)
    texte = "\n".join(" ".join(mots) for mots in lignes.values())
    confiance = round(sum(confiances) / len(confiances), 1) if confiances else None
    return texte, confiance


# --------------------------------------------------------------------------- #
# 3. PyMuPDF : texte natif
# --------------------------------------------------------------------------- #
def texte_natif(page) -> str:
    # blocs triés de haut en bas puis de gauche à droite ; type 0 = texte
    blocs = page.get_text("blocks", sort=True)
    return "\n\n".join(b[4].strip() for b in blocs if b[6] == 0 and b[4].strip())


def couverture_images(page) -> float:
    aire = page.rect.width * page.rect.height
    if not aire:
        return 0.0
    total = 0.0
    for info in page.get_image_info():
        total += (fitz.Rect(info["bbox"]) & page.rect).get_area()
    return min(total / aire, 1.0)


def rendre_page(page) -> Image.Image:
    pix = page.get_pixmap(dpi=DPI_OCR)
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


# --------------------------------------------------------------------------- #
# 4. Docling : tableaux (PDF) et DOCX
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=1)
def creer_convertisseur() -> DocumentConverter:
    """Créé une seule fois par processus (le chargement des modèles Docling est coûteux)."""
    opts = PdfPipelineOptions()
    opts.do_ocr = False  # l'OCR est fait par Tesseract, pas par Docling
    opts.do_table_structure = True
    opts.table_structure_options.mode = TableFormerMode.ACCURATE
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
    )


def tableaux_par_page(convertisseur: DocumentConverter, chemin: Path) -> dict[int, list[str]]:
    resultat = convertisseur.convert(str(chemin))
    doc = resultat.document
    par_page: dict[int, list[str]] = {}
    for table in doc.tables:
        if not table.prov:
            continue
        par_page.setdefault(table.prov[0].page_no, []).append(table.export_to_markdown(doc=doc))
    return par_page


# --------------------------------------------------------------------------- #
# 5. Traitement par type de fichier
# --------------------------------------------------------------------------- #
def traiter_pdf(chemin: Path, langues_ocr: str | None, convertisseur) -> dict:
    pages: list[dict] = []
    avertissements: list[str] = []
    tableaux: dict[int, list[str]] = {}

    if convertisseur is not None:
        try:
            tableaux = tableaux_par_page(convertisseur, chemin)
        except Exception as e:
            avertissements.append(f"Docling (tableaux) a échoué : {e}")

    with fitz.open(chemin) as doc:
        for numero, page in enumerate(doc, start=1):
            texte = texte_natif(page)
            scannee = len(texte) < SEUIL_CARACTERES or (
                couverture_images(page) >= COUVERTURE_IMAGE and len(texte) < 300
            )
            methode, confiance = "natif", None

            if scannee:
                if langues_ocr is None:
                    methode = "ocr_indisponible"
                    avertissements.append(f"Page {numero} : page scannée, Tesseract indisponible")
                else:
                    texte_ocr, confiance = ocr_image(rendre_page(page), langues_ocr)
                    if len(texte_ocr) >= len(texte):
                        texte, methode = texte_ocr, "ocr"
                    else:
                        confiance = None

            if not texte.strip():
                avertissements.append(f"Page {numero} : aucun texte extrait")

            pages.append({
                "numero_page": numero,
                "methode": methode,
                "confiance": confiance,
                "nb_caracteres": len(texte),
                "texte": texte,
                "tableaux": tableaux.get(numero, []),
            })

    return {"pages": pages, "avertissements": avertissements}


def traiter_docx(chemin: Path, convertisseur) -> dict:
    # Un DOCX n'a pas de pagination fixe : un seul bloc, numero_page = None
    doc = convertisseur.convert(str(chemin)).document
    texte = doc.export_to_markdown()
    return {
        "pages": [{
            "numero_page": None,
            "methode": "docling",
            "confiance": None,
            "nb_caracteres": len(texte),
            "texte": texte,
            "tableaux": [],
        }],
        "avertissements": [],
    }


def traiter_image(chemin: Path, langues_ocr: str | None) -> dict:
    if langues_ocr is None:
        return {"pages": [], "avertissements": ["Image ignorée : Tesseract indisponible"]}
    texte, confiance = ocr_image(Image.open(chemin).convert("RGB"), langues_ocr)
    return {
        "pages": [{
            "numero_page": 1,
            "methode": "ocr",
            "confiance": confiance,
            "nb_caracteres": len(texte),
            "texte": texte,
            "tableaux": [],
        }],
        "avertissements": [] if texte.strip() else ["Image : aucun texte extrait"],
    }


# --------------------------------------------------------------------------- #
# 6. Sorties : Markdown + JSON
# --------------------------------------------------------------------------- #
def vers_markdown(resultat: dict) -> str:
    blocs: list[str] = []
    for p in resultat["pages"]:
        num = p["numero_page"]
        etiquette = f"page {num}" if num else "document"
        entete = f"<!-- {etiquette} | {p['methode']}"
        if p["confiance"] is not None:
            entete += f" | confiance {p['confiance']}"
        blocs.append(entete + " -->")
        blocs.append(p["texte"])
        for t in p["tableaux"]:
            blocs.append(f"<!-- tableau Docling, {etiquette} -->\n{t}")
    return "\n\n".join(blocs) + "\n"


def ecrire_sorties(chemin_md: Path, source: Path, resultat: dict) -> None:
    chemin_md.parent.mkdir(parents=True, exist_ok=True)
    chemin_md.write_text(vers_markdown(resultat), encoding="utf-8")
    contenu_json = {
        "fichier": source.name,
        "nb_pages": len(resultat["pages"]),
        "avertissements": resultat["avertissements"],
        "pages": resultat["pages"],
    }
    chemin_md.with_suffix(".json").write_text(
        json.dumps(contenu_json, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# --------------------------------------------------------------------------- #
# 7. Prétraitement d'un ZIP local
# --------------------------------------------------------------------------- #
def pretraiter_dossier(
    zip_path: str,
    out_dir: str = "markdowns",
    extract_dir: str = "fichiers",
    avec_tableaux: bool = True,
) -> list[dict]:
    """ZIP -> fichiers .md et .json (un par document) + rapport.json. Retourne le rapport."""
    fichiers = extraire_zip(zip_path, extract_dir)
    racine = Path(extract_dir).resolve()
    sortie = Path(out_dir)
    sortie.mkdir(parents=True, exist_ok=True)

    langues_ocr = configurer_tesseract()
    log(f"Langues OCR : {langues_ocr or 'aucune (OCR désactivé)'}")
    convertisseur = creer_convertisseur()

    rapport: list[dict] = []
    for chemin in fichiers:
        ext = chemin.suffix.lower()
        if ext not in EXT_PDF | EXT_DOCX | EXT_IMAGES:
            log(f"Ignoré (format non géré) : {chemin.name}")
            rapport.append({"fichier": chemin.name, "statut": "ignore", "raison": f"extension {ext}"})
            continue

        debut = time.time()
        try:
            log(f"Conversion : {chemin.name}")
            if ext in EXT_PDF:
                res = traiter_pdf(chemin, langues_ocr, convertisseur if avec_tableaux else None)
            elif ext in EXT_DOCX:
                res = traiter_docx(chemin, convertisseur)
            else:
                res = traiter_image(chemin, langues_ocr)

            chemin_md = (sortie / chemin.relative_to(racine)).with_suffix(".md")
            ecrire_sorties(chemin_md, chemin, res)

            methodes = [p["methode"] for p in res["pages"]]
            rapport.append({
                "fichier": chemin.name,
                "statut": "ok",
                "nb_pages": len(res["pages"]),
                "pages_natives": methodes.count("natif"),
                "pages_ocr": methodes.count("ocr"),
                "avertissements": res["avertissements"],
                "duree_s": round(time.time() - debut, 1),
                "sortie": str(chemin_md),
            })
            log(f"Terminé : {chemin_md}")
        except Exception as e:
            log(f"Erreur avec {chemin.name} : {e}")
            rapport.append({"fichier": chemin.name, "statut": "erreur", "erreur": str(e)})

    (sortie / "rapport.json").write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log("Traitement terminé !")
    return rapport


# --------------------------------------------------------------------------- #
# 8. Fusion : un .md par fichier -> un texte consolidé par DCE
# --------------------------------------------------------------------------- #
TYPES_DOC = ("AVIS", "RC", "CPS", "CCAP", "BORDEREAU", "ATTESTATION", "ANNEXE", "AUTRE")
ORDRE_TYPES = {t: i for i, t in enumerate(TYPES_DOC)}  # ordre d'apparition dans le texte consolidé


def _motif(*mots: str) -> re.Pattern:
    # Frontières de lettres (et non \b) : "_" n'est pas une lettre, donc "02_RC" doit matcher "rc"
    return re.compile(r"(?<![a-zà-ÿ])(?:" + "|".join(mots) + r")(?![a-zà-ÿ])")


# Testées dans cet ordre sur le nom du dossier, puis sur le nom du fichier
REGLES_NOM = [
    ("CCAP", _motif("ccap")),
    ("CPS", _motif("cps", r"cahier[_ -]?des[_ -]?(?:charges|prescriptions)")),
    ("RC", _motif("rc", r"r[eè]glement[_ -]?de[_ -]?consultation")),
    ("BORDEREAU", _motif("bordereau", "bpu", "dqe", r"d[eé]tail[_ -]?estimatif")),
    ("ATTESTATION", _motif("attestations?", "quitus", "cnss")),
    ("AVIS", _motif("avis")),
    ("ANNEXE", _motif("annexes?", "plans?")),
]

# Dernier recours : titre du document (1500 premiers caractères), le motif le plus tôt l'emporte
REGLES_CONTENU = [
    ("RC", re.compile(r"r[eè]glement\s+de\s+consultation")),
    ("CCAP", re.compile(r"cahier\s+des\s+clauses\s+administratives")),
    ("CPS", re.compile(r"cahier\s+des\s+(?:prescriptions|charges)")),
    ("BORDEREAU", re.compile(r"bordereau\s+des\s+prix|d[eé]tail\s+estimatif")),
    ("AVIS", re.compile(r"avis\s+d['’]\s*appel\s+d['’]\s*offres?")),
]


def detecter_type(dossier: str, nom: str, texte: str) -> tuple[str, str]:
    """Retourne (type_doc, origine_de_la_detection)."""
    for origine, valeur in (("dossier", dossier), ("nom", nom)):
        valeur = valeur.lower()
        for type_doc, rx in REGLES_NOM:
            if rx.search(valeur):
                return type_doc, origine

    debut = texte[:1500].lower()
    trouves = [(m.start(), t) for t, rx in REGLES_CONTENU if (m := rx.search(debut))]
    if trouves:
        return min(trouves)[1], "contenu"
    return "AUTRE", "defaut"


def bloc_fichier(fichier_id: str, type_doc: str, pages: list[dict]) -> str:
    """Un fichier -> un bloc Markdown avec marqueurs file / page / tableau."""
    blocs = [f'<!-- file="{fichier_id}" type={type_doc} -->']
    for p in pages:
        num = p["numero_page"] if p["numero_page"] else "NA"  # DOCX : pas de pagination
        marqueur = f"<!-- page:{num} methode:{p['methode']}"
        if p["confiance"] is not None:
            marqueur += f" confiance:{p['confiance']}"
        blocs.append(marqueur + " -->")
        if p["texte"].strip():
            blocs.append(p["texte"].strip())
        for t in p["tableaux"]:
            blocs.append(f"<!-- tableau page:{num} -->\n{t.strip()}")
    return "\n\n".join(blocs)


def fusionner_dce(out_dir: str, rapport: list[dict], ao_id: str) -> tuple[str, dict]:
    """
    rapport (de pretraiter_dossier) + .json par fichier -> (texte consolidé, manifeste).
    Écrit DCE_consolide.md et manifest.json dans out_dir.
    """
    sortie = Path(out_dir)
    documents: list[dict] = []
    echecs: list[dict] = []
    ignores: list[dict] = []
    blocs: list[tuple[tuple, str]] = []

    for entree in rapport:
        if entree["statut"] == "erreur":
            echecs.append({"fichier": entree["fichier"], "erreur": entree["erreur"]})
            continue
        if entree["statut"] == "ignore":
            ignores.append({"fichier": entree["fichier"], "raison": entree["raison"]})
            continue

        chemin_md = Path(entree["sortie"])
        rel = chemin_md.relative_to(sortie)
        data = json.loads(chemin_md.with_suffix(".json").read_text(encoding="utf-8"))
        pages = data["pages"]
        nb_car = sum(len(p["texte"].strip()) for p in pages)

        # Fichier traité mais sans aucun texte : inutile pour le LLM, on le signale comme manquant
        if nb_car == 0:
            echecs.append({"fichier": data["fichier"], "erreur": "aucun texte extrait"})
            continue

        fichier_id = (rel.parent / data["fichier"]).as_posix()
        debut_texte = "\n".join(p["texte"] for p in pages[:2])
        type_doc, origine = detecter_type(rel.parent.as_posix(), data["fichier"], debut_texte)

        confs = [p["confiance"] for p in pages if p["confiance"] is not None]
        methodes = [p["methode"] for p in pages]
        documents.append({
            "fichier": fichier_id,
            "md": rel.as_posix(),
            "type": type_doc,
            "detection": origine,
            "nb_pages": len(pages),
            "pages_natives": methodes.count("natif"),
            "pages_ocr": methodes.count("ocr"),
            "confiance_ocr_moyenne": round(sum(confs) / len(confs), 1) if confs else None,
            "nb_caracteres": nb_car,
            "avertissements": data["avertissements"],
        })
        blocs.append(((ORDRE_TYPES[type_doc], fichier_id.lower()), bloc_fichier(fichier_id, type_doc, pages)))

    blocs.sort(key=lambda b: b[0])
    documents.sort(key=lambda d: (ORDRE_TYPES[d["type"]], d["fichier"].lower()))

    manquants = [e["fichier"] for e in echecs] + [i["fichier"] for i in ignores]
    # L'en-tête permet au Binôme 3 de savoir ce qui manque, même s'il ne lit que contenu_markdown
    entete = (f'<!-- dce id="{ao_id}" fichiers_ok={len(documents)} '
              f'manquants="{", ".join(manquants)}" -->')
    consolide = entete + "\n\n" + "\n\n".join(b for _, b in blocs) + "\n"

    manifest = {
        "ao_id": ao_id,
        "genere_le": datetime.now().isoformat(timespec="seconds"),
        "pret_pour_analyse": bool(documents),  # False -> ne pas passer le statut à A_ANALYSER
        "documents": documents,
        "fichiers_en_echec": echecs,
        "fichiers_ignores": ignores,
    }
    (sortie / "DCE_consolide.md").write_text(consolide, encoding="utf-8")
    (sortie / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return consolide, manifest


def pretraiter_et_fusionner(
    zip_path: str,
    out_dir: str = "markdowns",
    extract_dir: str = "fichiers",
    avec_tableaux: bool = True,
) -> tuple[str, dict]:
    """ZIP -> .md/.json par fichier -> texte consolidé. Retourne (consolide, manifest)."""
    rapport = pretraiter_dossier(zip_path, out_dir, extract_dir, avec_tableaux)
    consolide, manifest = fusionner_dce(out_dir, rapport, Path(zip_path).stem)
    manquants = len(manifest["fichiers_en_echec"]) + len(manifest["fichiers_ignores"])
    log(f"Fusion : {len(manifest['documents'])} fichier(s) fusionné(s), {manquants} manquant(s)")
    return consolide, manifest


# --------------------------------------------------------------------------- #
# 9. Côté Binôme 3 : relire le texte consolidé sans perdre fichier/page
# --------------------------------------------------------------------------- #
RE_FICHIER = re.compile(r'<!-- file="([^"]+)" type=(\w+) -->')
RE_PAGE = re.compile(r"<!-- page:(\d+|NA) methode:(\w+)(?: confiance:([\d.]+))? -->")


def decouper_consolide(texte: str) -> list[dict]:
    """-> [{'fichier', 'type', 'pages': [{'page', 'methode', 'texte'}]}]"""
    sections = []
    parties = RE_FICHIER.split(texte)  # [avant, fichier, type, corps, fichier, type, corps, ...]
    for i in range(1, len(parties), 3):
        fichier, type_doc, corps = parties[i], parties[i + 1], parties[i + 2]
        morceaux = RE_PAGE.split(corps)  # [avant, page, methode, confiance, texte, ...]
        pages = [
            {
                "page": None if morceaux[j] == "NA" else int(morceaux[j]),
                "methode": morceaux[j + 1],
                "texte": morceaux[j + 3].strip(),
            }
            for j in range(1, len(morceaux), 4)
        ]
        sections.append({"fichier": fichier, "type": type_doc, "pages": pages})
    return sections


def sections_par_type(texte: str, *types: str) -> list[dict]:
    """Ex. sections_par_type(consolide, 'RC', 'AVIS') pour le module Go/No-Go."""
    return [s for s in decouper_consolide(texte) if s["type"] in types]


# =========================================================================== #
# PARTIE 3 : points d'entrée MinIO -> Markdown -> MinIO
# =========================================================================== #
def parser_dce(cle_zip: str, avec_tableaux: bool = True) -> dict:
    """
    Traite UN DCE :
      1. télécharge le ZIP depuis MinIO (bucket MINIO_BUCKET)
      2. le dézippe et convertit chaque fichier en Markdown
      3. fusionne les Markdown en un seul texte consolidé
      4. envoie ce seul fichier dans MinIO (bucket MINIO_BUCKET_MD), nommé comme le ZIP : AO-123.zip -> AO-123.md

    Retourne : {"cle_zip", "bucket_md", "cle_md", "consolide", "manifest"}
    `consolide` peut être écrit dans tender_documents.contenu_markdown, et le statut passé à
    A_ANALYSER seulement si manifest["pret_pour_analyse"] est vrai.
    """
    tmp = tempfile.mkdtemp(prefix="dce_")  # dossier de travail isolé par DCE, supprimé à la fin
    try:
        log(f"Téléchargement : s3://{_bucket_source()}/{cle_zip}")
        zip_local = telecharger_zip(cle_zip, tmp)

        out_dir = os.path.join(tmp, "markdowns")
        extract_dir = os.path.join(tmp, "fichiers")
        consolide, manifest = pretraiter_et_fusionner(zip_local, out_dir, extract_dir, avec_tableaux)

        # Seul le Markdown fusionné est stocké dans MinIO (le manifest reste dans la valeur retournée)
        cle_md = uploader_markdown(cle_zip, consolide)
        log(f"Markdown envoyé : s3://{_bucket_markdown()}/{cle_md}")

        return {
            "cle_zip": cle_zip,
            "bucket_md": _bucket_markdown(),
            "cle_md": cle_md,
            "consolide": consolide,
            "manifest": manifest,
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def parser_tous_les_dce(prefix: str = "", forcer: bool = False, avec_tableaux: bool = True) -> list[dict]:
    """
    Traite tous les ZIP du bucket source, un par un.
    Les DCE déjà traités (.md présent dans le bucket markdowns) sont ignorés sauf si forcer=True.
    Un échec sur un DCE n'arrête pas les suivants.
    """
    resultats: list[dict] = []
    for cle in lister_zips(prefix):
        if not forcer and deja_traite(cle):
            log(f"Déjà traité, ignoré : {cle}")
            resultats.append({"cle_zip": cle, "statut": "deja_traite"})
            continue
        try:
            res = parser_dce(cle, avec_tableaux)
            resultats.append({
                "cle_zip": cle,
                "statut": "ok",
                "pret_pour_analyse": res["manifest"]["pret_pour_analyse"],
                "cle_md": res["cle_md"],
            })
        except Exception as e:
            log(f"Erreur sur {cle} : {e}")
            resultats.append({"cle_zip": cle, "statut": "erreur", "erreur": str(e)})
    return resultats


# =========================================================================== #
# PARTIE 4 : liaison avec la base (tender_documents) : A_PARSER -> A_ANALYSER
# =========================================================================== #
STATUT_A_PARSER = "A_PARSER"
STATUT_A_ANALYSER = "A_ANALYSER"


def _cle_zip_depuis_chemin(chemin_local_zip: str) -> str:
    """Le scraper stocke 'bucket/nom.zip' dans chemin_local_zip : la clé MinIO est la partie après le bucket."""
    return chemin_local_zip.split("/", 1)[1] if "/" in chemin_local_zip else chemin_local_zip


def traiter_en_attente(avec_tableaux: bool = True) -> list[dict]:
    """
    Traite toutes les lignes tender_documents au statut A_PARSER :
      - parse le ZIP (ou relit le .md s'il existe déjà dans MinIO),
      - écrit le Markdown fusionné dans contenu_markdown,
      - passe le statut à A_ANALYSER seulement si le DCE est exploitable.
    Une ligne en échec reste A_PARSER (elle sera réessayée au prochain passage) et n'arrête pas les suivantes.
    """
    # Imports ici : ce module reste utilisable en ligne de commande sans la base
    from database import SessionLocal
    from models import TenderDocuments

    bilan: list[dict] = []
    db = SessionLocal()
    try:
        lignes = db.query(TenderDocuments).filter(TenderDocuments.status == STATUT_A_PARSER).all()
        log(f"{len(lignes)} DCE à parser (statut {STATUT_A_PARSER}).")

        for ligne in lignes:
            ref = ligne.reference_offre
            try:
                cle_zip = _cle_zip_depuis_chemin(ligne.chemin_local_zip)

                if deja_traite(cle_zip):
                    # Le .md existe déjà (ex. écriture en base interrompue) : inutile de tout reparser
                    consolide = lire_markdown_consolide(cle_zip)
                    m = re.search(r"fichiers_ok=(\d+)", consolide[:500])
                    pret = bool(m and int(m.group(1)) > 0)
                else:
                    res = parser_dce(cle_zip, avec_tableaux)
                    consolide = res["consolide"]
                    pret = res["manifest"]["pret_pour_analyse"]

                ligne.contenu_markdown = consolide
                if pret:
                    ligne.status = STATUT_A_ANALYSER
                db.commit()
                bilan.append({"reference_offre": ref, "statut": "ok" if pret else "non_exploitable"})
                log(f"{ref} : {'A_ANALYSER' if pret else 'aucun texte exploitable, statut inchangé'}")
            except Exception as e:
                db.rollback()
                log(f"Erreur parsing {ref} : {e}")
                bilan.append({"reference_offre": ref, "statut": "erreur", "erreur": str(e)})
    finally:
        db.close()
    return bilan


# --------------------------------------------------------------------------- #
# Utilisation en ligne de commande (test dans le conteneur worker)
#   docker compose exec worker python -m services.parser_service --lister
#   docker compose exec worker python -m services.parser_service AO-123.zip
#   docker compose exec worker python -m services.parser_service --tous
#   docker compose exec worker python -m services.parser_service --db
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="DCE (ZIP dans MinIO) -> Markdown dans MinIO.")
    ap.add_argument("cle", nargs="?", help="clé du ZIP dans le bucket source (ex. AO-123.zip)")
    ap.add_argument("--tous", action="store_true", help="traiter tous les ZIP du bucket")
    ap.add_argument("--lister", action="store_true", help="lister les ZIP du bucket et quitter")
    ap.add_argument("--db", action="store_true", help="traiter les lignes tender_documents au statut A_PARSER")
    ap.add_argument("--prefix", default="", help="préfixe pour filtrer les ZIP (avec --tous / --lister)")
    ap.add_argument("--forcer", action="store_true", help="retraiter même si déjà traité")
    ap.add_argument("--sans-tableaux", action="store_true", help="désactive Docling sur les PDF")
    args = ap.parse_args()

    if args.lister:
        for c in lister_zips(args.prefix):
            print(c)
    elif args.db:
        print(json.dumps(traiter_en_attente(not args.sans_tableaux), ensure_ascii=False, indent=2))
    elif args.tous:
        bilan = parser_tous_les_dce(args.prefix, args.forcer, not args.sans_tableaux)
        print(json.dumps(bilan, ensure_ascii=False, indent=2))
    elif args.cle:
        res = parser_dce(args.cle, not args.sans_tableaux)
        print(json.dumps(res["manifest"], ensure_ascii=False, indent=2))
    else:
        ap.print_help()
