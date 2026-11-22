from datetime import datetime, timedelta, timezone
import bcrypt
import jwt
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from config import settings
from models import CompanyAccount, Company
from schemas.company import CompanyAccountCreate


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(mot_de_passe.encode("utf-8"), salt).decode("utf-8")


def verifier_mot_de_passe(mot_de_passe_clair: str, mot_de_passe_hash: str) -> bool:
    return bcrypt.checkpw(
        mot_de_passe_clair.encode("utf-8"),
        mot_de_passe_hash.encode("utf-8"),
    )


def creer_access_token(id_compte: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(id_compte), "exp": expire}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def inscrire_entreprise(db: Session, data: CompanyAccountCreate) -> CompanyAccount:
    # 1. Vérifier que l'email ou l'ICE n'existe pas déjà
    existe = db.query(CompanyAccount).filter(
        (CompanyAccount.email == data.email) |
        (CompanyAccount.ice == data.ice) |
        (CompanyAccount.raison_sociale == data.raison_sociale)
    ).first()
    if existe:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Un compte avec cet email, cet ICE ou cette raison sociale existe déjà."
        )

    # 2. Créer le compte avec le mot de passe haché
    nouveau_compte = CompanyAccount(
        email=data.email,
        mot_de_passe_hash=hacher_mot_de_passe(data.mot_de_passe),
        raison_sociale=data.raison_sociale,
        ice=data.ice,
    )
    db.add(nouveau_compte)
    db.flush()  # Génère l'id_compte sans encore valider définitivement
    db.commit()
    db.refresh(nouveau_compte)
    return nouveau_compte


def authentifier_entreprise(db: Session, email: str, mot_de_passe: str) -> str:
    compte = db.query(CompanyAccount).filter(CompanyAccount.email == email).first()
    if not compte or not verifier_mot_de_passe(mot_de_passe, compte.mot_de_passe_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email ou mot de passe incorrect."
        )
    return creer_access_token(str(compte.id_compte))