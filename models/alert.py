import uuid
import datetime
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from database import Base
from sqlalchemy import UniqueConstraint

class Alert(Base):
    __tablename__ = "alert"

    id_alerte = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    id_profil = Column(UUID(as_uuid=True), ForeignKey("company.id_profil"), nullable=False)
    reference_offre = Column(String, ForeignKey("tender.reference_id"), nullable=False)
    
    date_creation = Column(DateTime, default=datetime.datetime.utcnow)
    est_lu = Column(Boolean, default=False)
    motif_validation = Column(String, nullable=True)
    email_envoye = Column(Boolean, default=False, nullable=False)
    date_envoi_email = Column(DateTime(timezone=True), nullable=True)

    compte = relationship("Company", back_populates="alertes")
    offre = relationship("Tender", back_populates="alertes")
    __table_args__ = (
    UniqueConstraint(
        "id_profil",
        "reference_offre",
        name="uq_alert_profil_offre"
    ),
)