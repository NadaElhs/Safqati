import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from models import CompanyAccount
from schemas.company import CompanyAccountCreate, CompanyAccountResponse
from schemas.auth import LoginRequest, TokenResponse
from services import auth_service

router = APIRouter(prefix="/api/auth", tags=["Authentification"])
security = HTTPBearer()


@router.post("/register", response_model=CompanyAccountResponse, status_code=status.HTTP_201_CREATED)
def register(payload: CompanyAccountCreate, db: Session = Depends(get_db)):
    return auth_service.inscrire_entreprise(db, payload)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    token = auth_service.authentifier_entreprise(db, payload.email, payload.mot_de_passe)
    return {"access_token": token, "token_type": "bearer"}


# Dépendance réutilisable pour protéger vos autres routes
def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> CompanyAccount:
    token = credentials.credentials
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        id_compte = payload.get("sub")
        if not id_compte:
            raise HTTPException(status_code=401, detail="Token invalide.")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expirée, veuillez vous reconnecter.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Token invalide.")

    compte = db.query(CompanyAccount).filter(CompanyAccount.id_compte == id_compte).first()
    if not compte:
        raise HTTPException(status_code=401, detail="Compte introuvable.")
    return compte