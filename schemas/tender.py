from pydantic import BaseModel, ConfigDict
from typing import List, Optional
from datetime import datetime
from decimal import Decimal

class TenderResponse(BaseModel):
    reference_id: str
    titre: str
    url_source: str
    lieu_execution: Optional[str] = None
    estimation_mad: Optional[Decimal] = None
    caution_mad: Optional[Decimal] = None
    sous_categories: List[str] = []
    date_limite: Optional[datetime] = None
    date_extraction: datetime

    # TRÈS IMPORTANT : Autorise Pydantic à lire un objet SQLAlchemy (table DB)
    # et à le convertir automatiquement en JSON.
    model_config = ConfigDict(from_attributes=True)