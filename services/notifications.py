import smtplib
from email.message import EmailMessage
from config import settings


def envoyer_alerte_email(destinataire: str, offre_titre: str, reference_id: str, url_source: str) -> bool:
    if not settings.SMTP_USER or not settings.SMTP_PASSWORD or not destinataire:
        return False

    msg = EmailMessage()
    msg["Subject"] = f"[Nouvelle offre compatible] {reference_id} - {offre_titre}"
    msg["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_USER}>"
    msg["To"] = destinataire

    
    corps = (
        f"Bonjour,\n\n"
        f"Un appel d'offres correspondant à votre profil d'entreprise a été détecté :\n\n"
        f"- Référence : {reference_id}\n"
        f"- Titre : {offre_titre}\n"
        f"- Lien source : {url_source}\n\n"
        f"Connectez-vous à votre tableau de bord pour consulter les détails et les documents (DCE).\n"
    )
    msg.set_content(corps)

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        server.starttls()
        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(msg)

    return True