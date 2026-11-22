from pydantic import BaseModel, ConfigDict
from uuid import UUID
from datetime import datetime
from typing import Optional

# 1. ENTRÉE : Ce que le bouton "Marquer comme lu" a le droit d'envoyer
class AlertUpdate(BaseModel):
    est_lu: bool  # Si on envoie "oui" ou 123, Pydantic bloque et renvoie une erreur 422

# 2. SORTIE : Ce que l'API renvoie à l'interface web pour afficher l'alerte
class AlertResponse(BaseModel):
    id_alerte: UUID
    reference_offre: str
    date_creation: datetime
    est_lu: bool
    motif_validation: Optional[str] = None
    # On ne renvoie pas forcément id_compte si l'utilisateur est déjà connecté

    model_config = ConfigDict(from_attributes=True)