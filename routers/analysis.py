from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from database import get_db
from models import Company, CompanyAccount, Tender, TenderDocuments, Alert
from models.tender import StatutDCE
from routers.auth import get_current_user
from schemas.extraction import (
    DonneesExtraites,
    GoNoGoResponse,
    TenderAnalysisResponse,
    TexteIn,
)
from services.celery_worker import tache_analyser_dce, tache_analyser_dce_en_attente
from services.extraction_service import analyser_dce, extraire
from services.gonogo_service import calculer_gonogo
from services.llm_service import verifier_sante_ollama

router = APIRouter(prefix="/api", tags=["Analyse IA (Binôme 3)"])


def _dce_ou_404(
    db: Session,
    reference_offre: str,
    current_user: CompanyAccount
) -> TenderDocuments:

    dce = (
        db.query(TenderDocuments)
        .join(
            Alert,
            Alert.reference_offre == TenderDocuments.reference_offre
        )
        .join(
            Company,
            Company.id_profil == Alert.id_profil
        )
        .filter(
            TenderDocuments.reference_offre == reference_offre,
            Company.id_compte == current_user.id_compte
        )
        .first()
    )

    if dce is None:
        raise HTTPException(
            status_code=404,
            detail="DCE introuvable dans vos offres compatibles"
        )

    return dce

@router.get("/sante", summary="Vérifie l'API, PostgreSQL et Ollama")
def sante(db: Session = Depends(get_db)):
    etat = {"api": "ok"}
    try:
        db.execute(text("SELECT 1"))
        etat["base"] = "ok"
    except Exception as e:
        etat["base"] = f"erreur : {e}"
    try:
        verifier_sante_ollama()
        etat["ollama"] = "ok"
    except Exception as e:
        etat["ollama"] = f"erreur : {e}"
    return etat


@router.post(
    "/extraire",
    response_model=DonneesExtraites,
    summary="Extrait les entités d'un texte Markdown sans toucher la base",
)
def extraire_texte(
    corps: TexteIn,
    current_user: CompanyAccount = Depends(get_current_user),
):
    try:
        return extraire(corps.texte)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Modèle indisponible : {e}")


@router.get(
    "/tenders/{reference_offre:path}/analysis",
    response_model=TenderAnalysisResponse,
    summary="Retourne le statut et les entités extraites d'un DCE",
)
def lire_analyse_dce(
    reference_offre: str,
    db: Session = Depends(get_db),
    current_user: CompanyAccount = Depends(get_current_user),
):
    return _dce_ou_404(db, reference_offre, current_user)


@router.post(
    "/tenders/{reference_offre:path}/analyser",
    summary="Lance l'analyse IA d'un DCE (asynchrone via Celery par défaut)",
)
def lancer_analyse_dce(
    reference_offre: str,
    sync: bool = Query(False, description="Exécuter en synchrone au lieu de passer par Celery"),
    db: Session = Depends(get_db),
    current_user: CompanyAccount = Depends(get_current_user),
):
    dce = _dce_ou_404(db, reference_offre, current_user)
    if dce.status == StatutDCE.A_PARSER.value:
        raise HTTPException(
            status_code=409,
            detail="Le texte Markdown n'est pas encore prêt (statut A_PARSER)",
        )
    if sync:
        dce_mis_a_jour = analyser_dce(db, dce)
        return TenderAnalysisResponse.model_validate(dce_mis_a_jour)

    tache = tache_analyser_dce.delay(reference_offre)
    return {
        "message": "Analyse IA lancée en arrière-plan",
        "reference_offre": reference_offre,
        "task_id": tache.id,
    }


@router.post(
    "/tenders/analyser-en-attente",
    status_code=202,
    summary="Lance l'analyse IA des DCE de l'entreprise connectée"
)
def lancer_analyse_batch(
    current_user: CompanyAccount = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    profil = db.query(Company).filter(
        Company.id_compte == current_user.id_compte
    ).first()

    if not profil:
        raise HTTPException(
            status_code=404,
            detail="Profil entreprise introuvable"
        )

    dces = (
        db.query(TenderDocuments)
        .join(
            Alert,
            Alert.reference_offre == TenderDocuments.reference_offre
        )
        .filter(
            Alert.id_profil == profil.id_profil,
            TenderDocuments.status == StatutDCE.A_ANALYSER.value
        )
        .all()
    )

    if not dces:
        return {
            "message": "Aucun DCE en attente d'analyse",
            "nombre_dce": 0,
            "task_ids": []
        }

    task_ids = []

    for dce in dces:

        tache = tache_analyser_dce.delay(
            dce.reference_offre
        )

        task_ids.append(tache.id)

    return {
        "message": f"Analyse IA lancée pour {len(dces)} DCE",
        "nombre_dce": len(dces),
        "task_ids": task_ids
    }


@router.get(
    "/tenders/{reference_offre:path}/go-nogo",
    response_model=GoNoGoResponse,
    summary="Calcule le score Go/No-Go et les facteurs explicatifs pour l'entreprise connectée",
)
def evaluer_gonogo_dce(
    reference_offre: str,
    db: Session = Depends(get_db),
    current_user: CompanyAccount = Depends(get_current_user),
):
    dce = _dce_ou_404(db, reference_offre, current_user)
    if not dce.donnees_extraites:
        raise HTTPException(
            status_code=409,
            detail="Le DCE n'a pas encore été analysé (donnees_extraites vide)",
        )
    profil = db.query(Company).filter(Company.id_compte == current_user.id_compte).first()
    if not profil:
        raise HTTPException(
            status_code=404,
            detail="Profil entreprise introuvable. Configurez d'abord votre profil.",
        )
    tender = db.query(Tender).filter(Tender.reference_id == reference_offre).first()
    return calculer_gonogo(tender, dce, profil)
