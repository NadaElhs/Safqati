import os
import boto3
from botocore.exceptions import ClientError
from config import settings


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


def uploader_dce_vers_minio(chemin_local: str, nom_objet: str) -> str:
    """
    Envoie un fichier .zip local vers MinIO, supprime la copie locale temporaire,
    et retourne le chemin S3 sous la forme 'bucket/nom_fichier.zip'.
    """
    client = get_minio_client()
    verifier_ou_creer_bucket(client)

    client.upload_file(chemin_local, settings.MINIO_BUCKET, nom_objet)
    print(f"☁️ Fichier envoyé sur MinIO : {settings.MINIO_BUCKET}/{nom_objet}")

    # Nettoyage du fichier temporaire local pour ne pas saturer le disque
    if os.path.exists(chemin_local):
        os.remove(chemin_local)

    return f"{settings.MINIO_BUCKET}/{nom_objet}"


def telecharger_dce_depuis_minio(chemin_s3: str, dossier_destination: str = "/tmp") -> str:
    """
    Fonction utilitaire pour le Binôme 2 : télécharge le .zip depuis MinIO
    pour le décompresser et le parser.
    """
    client = get_minio_client()
    bucket, nom_objet = chemin_s3.split("/", 1)
    chemin_local = os.path.join(dossier_destination, nom_objet)
    client.download_file(bucket, nom_objet, chemin_local)
    return chemin_local
