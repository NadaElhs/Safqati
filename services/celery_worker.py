from celery import Celery
from playwright.sync_api import sync_playwright
from sqlalchemy import select
from config import settings
from database import SessionLocal
from models import Company, Tender, TenderDocuments, Alert
from models.tender import StatutDCE
from services.extraction_service import analyser_dce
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


@celery_app.task
def tache_scraping_asynchrone():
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
                args=["--disable-blink-features=AutomationControlled"],
            )
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
                locale="fr-FR",
                timezone_id="Africa/Casablanca",
                extra_http_headers={"Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7"},
            )
            context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            page = context.new_page()

            print("🔐 Authentification...")
            page.goto(settings.URL_LOGIN)
            page.fill("input[id='email']", settings.MARCHEFACILE_EMAIL)
            page.fill("input[id='password']", settings.MARCHEFACILE_PASSWORD)
            page.locator("#contenu").get_by_role("button", name="Se connecter").click()
            page.wait_for_timeout(3000)

            urls_offres = recuperer_urls_offres(page, limite=10)
            if not urls_offres:
                print("⚠️ Aucune offre trouvée à scraper.")
                browser.close()
                return

            for index, url_offre in enumerate(urls_offres):
                print(f"\n[{index + 1}/{len(urls_offres)}] 🌐 Navigation vers : {url_offre}")
                try:
                    page.goto(url_offre)
                    page.wait_for_timeout(3000)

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


@celery_app.task
def tache_analyser_dce(reference_offre: str) -> str:
    """Tâche Celery (Binôme 3) : analyse un DCE précis identifié par reference_offre."""
    db = SessionLocal()
    try:
        dce = db.scalars(
            select(TenderDocuments)
            .where(TenderDocuments.reference_offre == reference_offre)
            .with_for_update(skip_locked=True)
            .limit(1)
        ).first()
        if dce is None:
            return f"DCE introuvable ou verrouillé pour {reference_offre}"
        if dce.status == StatutDCE.A_PARSER.value:
            return f"DCE {reference_offre} encore en statut A_PARSER"
        analyser_dce(db, dce)
        return f"DCE {reference_offre} -> {dce.status}"
    finally:
        db.close()


@celery_app.task
def tache_analyser_dce_en_attente() -> int:
    """Tâche Celery (Binôme 3) : traite tous les DCE ayant le statut A_ANALYSER."""
    traites = 0
    while True:
        db = SessionLocal()
        try:
            dce = db.scalars(
                select(TenderDocuments)
                .where(TenderDocuments.status == StatutDCE.A_ANALYSER.value)
                .order_by(TenderDocuments.date_telechargement)
                .with_for_update(skip_locked=True)
                .limit(1)
            ).first()
            if dce is None:
                break
            analyser_dce(db, dce)
            traites += 1
        finally:
            db.close()
    return traites
