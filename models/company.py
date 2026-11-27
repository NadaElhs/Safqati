import uuid
import datetime
from sqlalchemy import Column, String, Numeric, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from database import Base

class CompanyAccount(Base):
    __tablename__ = "company_account"

    id_compte = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, unique=True, nullable=False)
    mot_de_passe_hash = Column(String, nullable=False)
    raison_sociale = Column(String, unique=True, nullable=False)
    ice = Column(String, unique=True, nullable=False)
    date_inscription = Column(DateTime, default=datetime.datetime.utcnow)

    profil = relationship("Company", back_populates="compte", uselist=False, cascade="all, delete-orphan")
    


class Company(Base):
    __tablename__ = "company"

    id_profil = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    id_compte = Column(UUID(as_uuid=True), ForeignKey("company_account.id_compte"), unique=True, nullable=False)

    zones_intervention = Column(JSONB, default=list)
    plafond_estimation_mad = Column(Numeric(15, 2), nullable=True)
    plafond_caution_mad = Column(Numeric(15, 2), nullable=True)
    sous_categories_acceptees = Column(JSONB, default=list)

    compte = relationship("CompanyAccount", back_populates="profil")
    alertes = relationship("Alert", back_populates="compte", cascade="all, delete-orphan")