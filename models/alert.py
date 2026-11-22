import uuid
import datetime
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from database import Base

class Alert(Base):
    __tablename__ = "alert"

    id_alerte = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    id_compte = Column(UUID(as_uuid=True), ForeignKey("company_account.id_compte"), nullable=False)
    reference_offre = Column(String, ForeignKey("tender.reference_id"), nullable=False)

    date_creation = Column(DateTime, default=datetime.datetime.utcnow)
    est_lu = Column(Boolean, default=False)
    motif_validation = Column(String, nullable=True)

    compte = relationship("CompanyAccount", back_populates="alertes")
    offre = relationship("Tender", back_populates="alertes")