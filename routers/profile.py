from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import CompanyAccount, Company
from schemas.company import CompanyProfileUpdate, CompanyProfileResponse
from routers.auth import get_current_user

router = APIRouter(prefix="/api/profile", tags=["Profil Entreprise"])


@router.get("", response_model=CompanyProfileResponse)
def get_my_profile(
    db: Session = Depends(get_db),
    current_user: CompanyAccount = Depends(get_current_user),
):
    profil = db.query(Company).filter(Company.id_compte == current_user.id_compte).first()
    if not profil:
        raise HTTPException(status_code=404, detail="Profil introuvable.")
    return profil


@router.put("", response_model=CompanyProfileResponse)
def update_my_profile(
    payload: CompanyProfileUpdate,
    db: Session = Depends(get_db),
    current_user: CompanyAccount = Depends(get_current_user),
):
    profil = db.query(Company).filter(Company.id_compte == current_user.id_compte).first()
    if not profil:
        # Première configuration : on insère la ligne dans la table company
        profil = Company(id_compte=current_user.id_compte)
        db.add(profil)

    profil.zones_intervention = payload.zones_intervention
    profil.plafond_estimation_mad = payload.plafond_estimation_mad
    profil.plafond_caution_mad = payload.plafond_caution_mad
    profil.sous_categories_acceptees = payload.sous_categories_acceptees

    db.commit()
    db.refresh(profil)
    return profil