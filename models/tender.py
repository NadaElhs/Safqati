import enum
import uuid
import datetime
from sqlalchemy import Column, String, Boolean, Numeric, DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from database import Base


class StatutDCE(str, enum.Enum):
    A_PARSER = "A_PARSER"
    A_ANALYSER = "A_ANALYSER"
    TERMINE = "TERMINE"
    ERREUR = "ERREUR"

class Tender(Base):
    __tablename__ = "tender"

    reference_id = Column(String, primary_key=True)
    titre = Column(String, nullable=False)
    url_source = Column(String, nullable=False)
    lieu_execution = Column(String, nullable=True)
    estimation_mad = Column(Numeric(15, 2), nullable=True)
    caution_mad = Column(Numeric(15, 2), nullable=True)
    sous_categories = Column(JSONB, default=list)
    date_limite = Column(DateTime, nullable=True)
    date_extraction = Column(DateTime, default=datetime.datetime.utcnow)
    date_matching_global = Column(DateTime(timezone=True), nullable=True)

    alertes = relationship("Alert", back_populates="offre")
    dce = relationship("TenderDocuments", back_populates="offre", uselist=False)


class TenderDocuments(Base):
    __tablename__ = "tender_documents"

    id_dce = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reference_offre = Column(String, ForeignKey("tender.reference_id"), unique=True, nullable=False)

    chemin_local_zip = Column(String, nullable=False)
    nom_fichier = Column(String, nullable=False)
    date_telechargement = Column(DateTime, default=datetime.datetime.utcnow)
    status = Column(String, default=StatutDCE.A_PARSER.value, nullable=False, index=True)
    contenu_markdown = Column(Text, nullable=True)
    donnees_extraites = Column(JSONB, nullable=True)
    message_erreur = Column(Text, nullable=True)
    date_maj = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    offre = relationship("Tender", back_populates="dce")
