from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List
from routers.auth import get_current_user
from database import get_db
from models import Tender , CompanyAccount , TenderDocuments
from schemas import TenderResponse
from services.celery_worker import tache_scraping_asynchrone


router = APIRouter(prefix="/api", tags=["Offres & Scraping"])


@router.post("/lancer-extraction")
def declencher_extraction(current_user: CompanyAccount = Depends(get_current_user)):
    tache = tache_scraping_asynchrone.delay()
    return {
        "message": "Scraping lancé en arrière-plan",
        "task_id": tache.id,
    }


@router.get("/Afficher-mes-offres", response_model=List[TenderResponse])
def get_offers(
    db: Session = Depends(get_db),
    current_user: CompanyAccount = Depends(get_current_user)
):
    return (
        db.query(Tender)
        .join(TenderDocuments, Tender.reference_id == TenderDocuments.reference_offre)
        .order_by(Tender.date_extraction.desc())
        .all()
    )