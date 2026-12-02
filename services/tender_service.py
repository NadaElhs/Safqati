from models import Tender
from datetime import datetime, timezone


def necessite_matching_global(db, reference_id):

    offre = db.query(Tender).filter(
        Tender.reference_id == reference_id
    ).first()

    if offre is None:
        return True

    return offre.date_matching_global is None


def marquer_matching_global(offre):

    offre.date_matching_global = datetime.now(timezone.utc)