from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SourceChamp(BaseModel):
    fichier: str | None = Field(None, description="Fichier source dans le DCE (ex: 02_RC/RC.pdf)")
    page: int | None = Field(None, description="Numéro de page dans le fichier source")
    extrait: str = Field(..., description="Extrait exact du texte justifiant la valeur")


class DonneesExtraitesLLM(BaseModel):
    """Schéma strict envoyé au LLM (sans sources, calculées de façon déterministe)."""

    budget_estime: float | None = Field(
        None, description="Montant estime du marche, en nombre (ex: 1200000)"
    )
    devise: str | None = Field(None, description="Devise du budget, ex: MAD")
    delai_valeur: int | None = Field(
        None, description="Nombre du delai d'execution, ex: 6"
    )
    delai_unite: Literal["jours", "semaines", "mois"] | None = Field(
        None, description="Unite du delai d'execution"
    )
    caution_provisoire: float | None = Field(
        None, description="Montant de la caution provisoire, en nombre"
    )
    caution_definitive_pourcentage: float | None = Field(
        None, description="Caution definitive en pourcentage, ex: 3"
    )
    caution_definitive_montant: float | None = Field(
        None, description="Caution definitive si donnee en montant, en nombre"
    )

    def delai_en_jours(self) -> int | None:
        if self.delai_valeur is None or self.delai_unite is None:
            return None
        facteur = {"jours": 1, "semaines": 7, "mois": 30}[self.delai_unite]
        return self.delai_valeur * facteur


class DonneesExtraites(DonneesExtraitesLLM):
    sources: dict[str, SourceChamp] = Field(
        default_factory=dict,
        description="Traçabilité par champ : numéro de page et extrait source",
    )


class TexteIn(BaseModel):
    texte: str = Field(..., min_length=1, description="Texte Markdown du cahier des charges")


class TenderAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_dce: UUID
    reference_offre: str
    nom_fichier: str
    status: str
    donnees_extraites: Optional[DonneesExtraites | dict] = None
    message_erreur: Optional[str] = None
    date_maj: Optional[datetime] = None


class FacteurGoNoGo(BaseModel):
    critere: str
    impact: Literal["positif", "negatif", "neutre"]
    detail: str
    page_source: int | None = None


class GoNoGoResponse(BaseModel):
    reference_offre: str
    score: int = Field(..., ge=0, le=100)
    decision: Literal["GO", "A_ETUDIER", "NO_GO"]
    facteurs: list[FacteurGoNoGo]
    donnees_extraites: DonneesExtraites
