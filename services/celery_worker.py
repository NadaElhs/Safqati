import os

from celery import Celery
from playwright.sync_api import sync_playwright, TimeoutError
from config import settings
from database import SessionLocal
from models import Company, Tender, TenderDocuments, Alert
from services.scraper_service import (
    recuperer_urls_offres,
    extraire_metadata_offre,
    telecharger_dce_portail_officiel,
)
from services.scoring_services import verifier_compatibilite_offre
from services.storage_service import uploader_dce_vers_minio

celery_app = Celery(
    "worker",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

LOCK_KEY = "lock:tache_scraping_asynchrone"
LOCK_TTL_SECONDS = 1800  # 30 min max, au cas où le worker serait tué en cours de route


# ----------------------------------------------------------------------
# Verrou Redis : empêche plusieurs scrapings (donc plusieurs Chromium) en parallèle
# ----------------------------------------------------------------------
def _acquerir_verrou():
    """Retourne (verrou_obtenu, client_redis). Si Redis est indisponible, on continue sans verrou."""
    try:
        import redis
        client = redis.Redis.from_url(settings.CELERY_BROKER_URL)
        obtenu = client.set(LOCK_KEY, "1", nx=True, ex=LOCK_TTL_SECONDS)
        return bool(obtenu), client
    except Exception as e:
        print(f"⚠️ Verrou Redis indisponible ({e}), on continue sans verrou.")
        return True, None


# ----------------------------------------------------------------------
# Connexion au site
# ----------------------------------------------------------------------
def _se_connecter(page):
    print("🔐 Authentification...")
    page.goto(settings.URL_LOGIN, wait_until="domcontentloaded", timeout=60000)
    page.locator("input[id='email']").wait_for(state="visible", timeout=30000)
    page.fill("input[id='email']", settings.MARCHEFACILE_EMAIL)
    page.fill("input[id='password']", settings.MARCHEFACILE_PASSWORD)

    # no_wait_after : on ne bloque pas sur la navigation déclenchée par le clic
    page.locator("#contenu").get_by_role("button", name="Se connecter").click(no_wait_after=True)

    try:
        page.wait_for_url(lambda url: "/connexion" not in url, timeout=30000)
        print("✅ Connecté.")
    except TimeoutError:
        print("⚠️ Toujours sur la page de connexion : identifiants refusés ? (capture sauvegardée)")
        try:
            dossier = settings.DOSSIER_TELECHARGEMENT
            os.makedirs(dossier, exist_ok=True)
            page.screenshot(path=os.path.join(dossier, "debug_login.png"), full_page=True)
        except Exception:
            pass


# ----------------------------------------------------------------------
# Tâche principale
# ----------------------------------------------------------------------
@celery_app.task
def tache_scraping_asynchrone():
    verrou_obtenu, client_redis = _acquerir_verrou()
    if not verrou_obtenu:
        print("⏭️ Un scraping est déjà en cours. Tâche ignorée.")
        return

    db = SessionLocal()
    try:
        profils_clients = db.query(Company).all()
        if not profils_clients:
            print("Aucun profil client en base. Fin de tâche.")
            return

        print(f"{len(profils_clients)} profils chargés depuis DB.")

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                ],
            )
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
                locale="fr-FR",
                timezone_id="Africa/Casablanca",
                extra_http_headers={"Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7"},
                accept_downloads=True,
            )
            context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

            # Timeouts plus larges + on ne charge pas images/polices/médias (page beaucoup plus rapide)
            context.set_default_timeout(45000)
            context.set_default_navigation_timeout(60000)
            context.route(
                "**/*",
                lambda route: route.abort()
                if route.request.resource_type in ("image", "font", "media")
                else route.continue_(),
            )

            page = context.new_page()

            _se_connecter(page)

            urls_offres = recuperer_urls_offres(page, limite=10)
            if not urls_offres:
                print("⚠️ Aucune offre trouvée à scraper.")
                browser.close()
                return

            for index, url_offre in enumerate(urls_offres):
                print(f"\n[{index + 1}/{len(urls_offres)}] 🌐 Navigation vers : {url_offre}")
                try:
                    page.goto(url_offre, wait_until="domcontentloaded", timeout=60000)
                    try:
                        page.wait_for_selector("#market-title", timeout=30000)
                    except TimeoutError:
                        print("⚠️ Titre de l'offre non trouvé, on tente quand même l'extraction.")

                    offre_extraite = extraire_metadata_offre(page)
                    nouvelle_offre = Tender(
                        reference_id=offre_extraite["reference_id"],
                        titre=offre_extraite["title"],
                        url_source=url_offre,
                        date_limite=offre_extraite["date_limite"],
                        lieu_execution=offre_extraite["lieu_execution"],
                        estimation_mad=offre_extraite["estimation_mad"],
                        caution_mad=offre_extraite["caution_mad"],
                        sous_categories=offre_extraite["sous_categories"],
                    )
                    db.merge(nouvelle_offre)

                    telechargement_requis = False
                    for profil_client in profils_clients:
                        est_valide, raison = verifier_compatibilite_offre(nouvelle_offre, profil_client)
                        if est_valide:
                            print(f"   ✅ [Profil: {profil_client.id_profil}] MATCH !")
                            telechargement_requis = True
                            db.add(Alert(
                                id_profil=profil_client.id_profil,
                                reference_offre=nouvelle_offre.reference_id,
                                motif_validation=raison,
                            ))
                        else:
                            print(f"   ❌ [Profil: {profil_client.id_profil}] Rejeté ({raison})")

                    if not telechargement_requis:
                        print(f"⏭️ Aucun match pour {nouvelle_offre.reference_id}. Annulation (rollback).")
                        db.rollback()
                        continue

                    resultat_dce = telecharger_dce_portail_officiel(page, nouvelle_offre.reference_id)

                    if resultat_dce:
                        chemin_temporaire, nom_fichier = resultat_dce
                        chemin_minio = uploader_dce_vers_minio(chemin_temporaire, nom_fichier)

                        db.merge(TenderDocuments(
                            reference_offre=nouvelle_offre.reference_id,
                            chemin_local_zip=chemin_minio,
                            nom_fichier=nom_fichier,
                        ))
                        db.commit()  # Sauvegarde atomique : Tender + Alert(s) + TenderDocuments
                        print(f"🎉 Succès : {nom_fichier} stocké sur MinIO ({chemin_minio}) !")
                    else:
                        print(f"⚠️ Échec du téléchargement DCE pour {nouvelle_offre.reference_id}. Annulation (rollback).")
                        db.rollback()
                except Exception as e:
                    db.rollback()
                    print(f"❌ Erreur sur {url_offre} : {e}")

            browser.close()
            print("\n✅ Extraction terminée.")
    except Exception as e:
        print(f"❌ Erreur globale Celery : {e}")
    finally:
        db.close()
        if client_redis is not None:
            try:
                client_redis.delete(LOCK_KEY)
            except Exception:
                pass
        # Binôme 2 : le scraping est fini, on met le parsing en file (non bloquant)
        try:
            tache_parsing_asynchrone.delay()
        except Exception as e:
            print(f"⚠️ Impossible de lancer le parsing : {e}")


# ----------------------------------------------------------------------
# Binôme 2 : parsing des DCE (ZIP MinIO -> Markdown -> tender_documents)
# ----------------------------------------------------------------------
@celery_app.task(time_limit=3 * 3600, soft_time_limit=3 * 3600 - 60)
def tache_parsing_asynchrone():
    # Import ici : Docling/Tesseract ne sont chargés que quand cette tâche tourne
    from services.parser_service import traiter_en_attente
    return traiter_en_attente()
