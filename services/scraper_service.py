import os
import re
import time
from datetime import datetime
from playwright.sync_api import TimeoutError
from config import settings

# Plan B = formulaire du portail officiel (marchespublics.gov.ma). Désactivé par défaut :
# on ne télécharge que la « copie MarchéFacile ». Pour l'activer : DCE_PLAN_B=1 dans .env
PLAN_B_ACTIF = os.getenv("DCE_PLAN_B", "0") == "1"

# Liste des marchés déjà filtrée sur « DCE disponible » (paramètre dce=true) : plus besoin de cliquer.
URL_LISTE_DCE = os.getenv(
    "URL_LISTE_DCE",
    "https://marchefacile.ma/marches?sort_by=date_mise_en_ligne_desc&dce=true&type=marches&alerte=1",
)


def _fermer_popups(page):
    """
    Ferme la fenêtre « Le portail officiel est de nouveau en ligne » (bouton « Plus tard »).
    Elle recouvre la page et bloque tous les clics. Sans effet s'il n'y a pas de pop-up.
    """
    try:
        bouton = page.locator("button, a").filter(
            has_text=re.compile(r"^\s*Plus tard\s*$", re.I)
        ).first
        bouton.wait_for(state="visible", timeout=3000)
        bouton.click(timeout=5000)
        page.wait_for_timeout(500)
        print("🪟 Pop-up d'information fermé (« Plus tard »).")
        return True
    except Exception:
        return False


# ----------------------------------------------------------------------
# Utilitaires
# ----------------------------------------------------------------------
def _ref_safe(reference_id: str) -> str:
    """Rend une référence (ex: 93/2026/S2A) utilisable dans un nom de fichier."""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in reference_id)


def _param(nom: str, defaut: str = "") -> str:
    """Lit un paramètre dans settings, sinon dans les variables d'environnement."""
    return getattr(settings, nom, None) or os.getenv(nom, defaut)


def parser_date_limite(texte):
    if not texte:
        return None
    try:
        return datetime.strptime(texte.strip(), "%d/%m/%y %H:%M")
    except ValueError:
        return None


def nettoyer_montant(texte):
    if not texte:
        return 0.0
    propre = texte.replace("DH", "").replace(" ", "").replace("\xa0", "").replace(",", ".").strip()
    try:
        return float(propre)
    except ValueError:
        return 0.0


# ----------------------------------------------------------------------
# Liste des offres (filtre « DCE disponible »)
# ----------------------------------------------------------------------
def recuperer_urls_offres(page, limite=5):
    print(f"🔍 Scan des marchés avec DCE disponible : {URL_LISTE_DCE}")
    page.goto(URL_LISTE_DCE, wait_until="domcontentloaded", timeout=60000)

    # Attendre que la liste soit chargée (le site est lent en ce moment)
    try:
        page.locator("a[href*='/marches/']").first.wait_for(state="attached", timeout=30000)
    except TimeoutError:
        pass

    _fermer_popups(page)
    page.wait_for_timeout(2000)
    print(f"📍 URL : {page.url}")

    liens_locator = page.locator("a[href*='/marches/']")
    urls_trouvees = []

    for i in range(liens_locator.count()):
        href = liens_locator.nth(i).get_attribute("href")
        # On ne garde que les vraies pages d'offres : /marches/<numéro>-<titre>
        if (
            href
            and "https://marchefacile.ma/marches/" in href
            and re.search(r"/marches/\d+", href)
            and href not in urls_trouvees
        ):
            urls_trouvees.append(href)

    print(f"✅ {len(urls_trouvees)} offres détectées.")
    if not urls_trouvees:
        _sauvegarder_debug(page, "liste_marches", "liste_vide")
    return urls_trouvees[:limite]


# ----------------------------------------------------------------------
# Métadonnées d'une offre
# ----------------------------------------------------------------------
def extraire_metadata_offre(page):
    print("🔍 Extraction des métadonnées en cours...")
    try:
        reference_id = page.locator("xpath=//*[normalize-space() ='Référence']/following-sibling::*[1]").first.text_content()
        estimation_texte = page.locator("xpath=//*[normalize-space() ='Estimation']/following-sibling::*[1]").first.text_content()
        caution_texte = page.locator("xpath=//*[normalize-space() ='Caution provisoire']/following-sibling::*[1]").first.text_content()
        title = page.locator("#market-title").text_content()
        lieu_texte = page.locator("xpath=//*[normalize-space()=\"Lieu d'exécution\"]/following-sibling::*[1]").first.text_content()
        date_limite = page.locator("xpath=//*[normalize-space()='Date limite']/following-sibling::*[1]").first.text_content()
        categories_elements = page.locator(".flex.flex-wrap.gap-2 > *").all_text_contents()

        return {
            "reference_id": reference_id.strip(),
            "title": title.strip() if title else "offre_sans_nom",
            "lieu_execution": lieu_texte.strip().upper() if lieu_texte else "",
            "date_limite": parser_date_limite(date_limite),
            "estimation_mad": nettoyer_montant(estimation_texte),
            "caution_mad": nettoyer_montant(caution_texte),
            "sous_categories": [cat.strip() for cat in categories_elements if cat.strip()],
        }
    except Exception as e:
        print(f"❌ Impossible d'extraire les métadonnées : {e}")
        return {
            "reference_id": f"ERREUR-{int(time.time())}",
            "title": "offre_en_erreur",
            "lieu_execution": "",
            "estimation_mad": 0.0,
            "date_limite": None,
            "caution_mad": 0.0,
            "sous_categories": [],
        }


# ----------------------------------------------------------------------
# Téléchargement du DCE
# ----------------------------------------------------------------------
def _sauvegarder_debug(page, reference_id: str, suffixe: str):
    """Sauvegarde une capture d'écran + le HTML pour comprendre ce que voit le scraper."""
    dossier = settings.DOSSIER_TELECHARGEMENT
    os.makedirs(dossier, exist_ok=True)
    base = os.path.join(dossier, f"debug_{suffixe}_{_ref_safe(reference_id)}")
    try:
        page.screenshot(path=f"{base}.png", full_page=True)
        with open(f"{base}.html", "w", encoding="utf-8") as f:
            f.write(page.content())
        print(f"📸 Debug sauvegardé : {base}.png / .html")
    except Exception as e:
        print(f"⚠️ Impossible de sauvegarder le debug : {e}")


def _enregistrer_download(download):
    dossier = settings.DOSSIER_TELECHARGEMENT
    os.makedirs(dossier, exist_ok=True)
    chemin_final = os.path.join(dossier, download.suggested_filename)
    download.save_as(chemin_final)
    return chemin_final, download.suggested_filename


def _remplir_formulaire_et_telecharger(page, reference_id: str):
    """Plan B - portail officiel : ouvre le formulaire, le remplit et télécharge le ZIP."""
    bouton_dossier = page.locator("a[href*='EntrepriseDemandeTelechargementDce']").first
    try:
        bouton_dossier.wait_for(state="visible", timeout=15000)
    except TimeoutError:
        _sauvegarder_debug(page, reference_id, "portail")
        print("⚠️ Lien DCE introuvable sur le portail officiel.")
        return None

    bouton_dossier.click()
    page.wait_for_load_state("domcontentloaded")

    print("📝 Remplissage du formulaire du portail officiel...")
    prefix = "#ctl0_CONTENU_PAGE_EntrepriseFormulaireDemande_"
    try:
        page.locator(f"{prefix}nom").fill(_param("DCE_NOM", "Moulim"))
        page.locator(f"{prefix}prenom").fill(_param("DCE_PRENOM", "Anass"))
        page.locator(f"{prefix}email").fill(_param("DCE_EMAIL"))
        page.locator(f"{prefix}raisonSocial").fill(_param("DCE_RAISON_SOCIALE", "Projet Universitaire"))
        page.locator(f"{prefix}accepterConditions").check()
        page.locator("#ctl0_CONTENU_PAGE_validateButton").click()
        page.wait_for_load_state("domcontentloaded")

        bouton_telecharger = page.locator("#ctl0_CONTENU_PAGE_EntrepriseDownloadDce_completeDownload")
        bouton_telecharger.wait_for(state="visible", timeout=30000)
        with page.expect_download(timeout=120000) as download_info:
            bouton_telecharger.click()
        return _enregistrer_download(download_info.value)
    except TimeoutError as e:
        _sauvegarder_debug(page, reference_id, "formulaire")
        print(f"⚠️ Échec pendant le formulaire/téléchargement : {e}")
        return None


def telecharger_dce_portail_officiel(page, reference_id: str):
    """
    Parcours :
      3) (optionnel) clic sur « Voir détails complet »
      4) clic sur « Télécharger le DCE (copie MarchéFacile) » -> téléchargement direct
      Plan B) lien « Voir sur le portail officiel » -> formulaire du portail
    Retourne (chemin_final, nom_fichier) en cas de succès, ou None en cas d'échec.
    """
    _fermer_popups(page)

    # Étape 3 : « Voir détails complet » (si présent sur la page)
    details = page.locator("a, button").filter(
        has_text=re.compile(r"Voir détails? complets?", re.I)
    ).first
    try:
        details.wait_for(state="visible", timeout=5000)
        details.click()
        page.wait_for_load_state("domcontentloaded")
    except TimeoutError:
        pass  # déjà sur la page de détails

    # Étape 4 : « Télécharger le DCE (copie MarchéFacile) »
    bouton_dce = page.locator("a, button").filter(
        has_text=re.compile(r"Télécharger le DCE", re.I)
    ).first
    lien_portail = page.locator("a:has-text('Voir sur le portail officiel')").first
    un_des_deux = bouton_dce.or_(lien_portail).first

    try:
        un_des_deux.wait_for(state="visible", timeout=15000)
    except TimeoutError:
        _sauvegarder_debug(page, reference_id, "bouton")
        print("⚠️ Aucun bouton DCE trouvé (ni 'Télécharger le DCE' ni 'Voir sur le portail officiel').")
        return None

    # Cas principal : copie MarchéFacile
    if bouton_dce.is_visible():
        print("🔗 Bouton 'Télécharger le DCE' trouvé.")
        try:
            with page.expect_download(timeout=120000) as dl:
                bouton_dce.click()
            return _enregistrer_download(dl.value)
        except TimeoutError:
            print(f"ℹ️ Pas de téléchargement direct. URL actuelle : {page.url}")
            if "marchefacile.ma" not in page.url:
                return _remplir_formulaire_et_telecharger(page, reference_id)
            _sauvegarder_debug(page, reference_id, "clic_dce")
            return None

    # Plan B : portail officiel (désactivé par défaut)
    if not PLAN_B_ACTIF:
        print(f"⏭️ Pas de copie MarchéFacile pour {reference_id} (portail officiel désactivé). Offre ignorée.")
        return None

    url_officielle = lien_portail.get_attribute("href")
    print(f"🔗 Redirection vers le portail officiel : {url_officielle}")
    page.goto(url_officielle, wait_until="domcontentloaded")
    return _remplir_formulaire_et_telecharger(page, reference_id)
