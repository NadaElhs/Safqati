import os
import boto3
from botocore.exceptions import ClientError
from config import settings
import uuid


def get_minio_client():
    return boto3.client(
        "s3",
        endpoint_url=settings.MINIO_ENDPOINT,
        aws_access_key_id=settings.MINIO_ACCESS_KEY,
        aws_secret_access_key=settings.MINIO_SECRET_KEY,
    )


def verifier_ou_creer_bucket(client):
    try:
        client.head_bucket(Bucket=settings.MINIO_BUCKET)
    except ClientError:
        client.create_bucket(Bucket=settings.MINIO_BUCKET)
        print(f"🪣 Bucket MinIO '{settings.MINIO_BUCKET}' créé.")


def uploader_dce_vers_minio(
    chemin_local: str,
    nom_objet: str
) -> str:

    client = get_minio_client()
    verifier_ou_creer_bucket(client)

    # Générer un identifiant unique pour le document
    identifiant = str(uuid.uuid4())

    # Construire une clé unique dans MinIO
    nom_fichier = os.path.basename(nom_objet)
    cle_objet = f"{identifiant}/{nom_fichier}"

    # Envoyer le fichier vers MinIO
    client.upload_file(
        chemin_local,
        settings.MINIO_BUCKET,
        cle_objet
    )

    chemin_s3 = f"{settings.MINIO_BUCKET}/{cle_objet}"

    print(f"Fichier envoyé sur MinIO : {chemin_s3}")

    # Supprimer le fichier temporaire local
    if os.path.exists(chemin_local):
        os.remove(chemin_local)

    return chemin_s3


def telecharger_dce_depuis_minio(
    chemin_s3: str,
    dossier_destination: str = "/tmp"
) -> str:

    client = get_minio_client()

    # Séparer le bucket et la clé de l'objet
    bucket, cle_objet = chemin_s3.split("/", 1)

    # Récupérer uniquement le nom du fichier
    nom_fichier = os.path.basename(cle_objet)

    # Créer le dossier de destination
    os.makedirs(dossier_destination, exist_ok=True)

    chemin_local = os.path.join(
        dossier_destination,
        nom_fichier
    )

    # Télécharger le document
    client.download_file(
        bucket,
        cle_objet,
        chemin_local
    )

    return chemin_local
