from pydantic import BaseModel, ConfigDict
from typing import List, Optional
from uuid import UUID
from datetime import datetime
from decimal import Decimal

# 1. SCHÉMA D'ENTRÉE (Ce que le client envoie pour s'inscrire)
class CompanyAccountCreate(BaseModel):
    email: str
    mot_de_passe: str        # En clair à l'entrée (sera haché dans services/)
    raison_sociale: str
    ice: str

# 2. SCHÉMA DE SORTIE (Ce que l'API renvoie au frontend)
class CompanyAccountResponse(BaseModel):
    id_compte: UUID
    email: str
    raison_sociale: str
    ice: str
    date_inscription: datetime
    # Remarquez que 'mot_de_passe_hash' n'est PAS ici -> Sécurité garantie !

    model_config = ConfigDict(from_attributes=True)

# 3. SCHÉMA POUR LE PROFIL DE SCORING
class CompanyProfileUpdate(BaseModel):
    zones_intervention: List[str] = []
    plafond_estimation_mad: Optional[Decimal] = None
    plafond_caution_mad: Optional[Decimal] = None
    sous_categories_acceptees: List[str] = []
    
class CompanyProfileResponse(BaseModel):
    zones_intervention: List[str] = []
    plafond_estimation_mad: Optional[Decimal] = None
    plafond_caution_mad: Optional[Decimal] = None
    sous_categories_acceptees: List[str] = []

    model_config = ConfigDict(from_attributes=True)