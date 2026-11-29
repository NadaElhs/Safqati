import os
from dotenv import load_dotenv

load_dotenv()  # Charge automatiquement les variables de votre .env local

class Settings:
    # Base de données & Celery (lus depuis docker-compose.yml)
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql://admin:secretpassword@db:5432/marchespublics"
    )
    CELERY_BROKER_URL: str = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0")
    CELERY_RESULT_BACKEND: str = os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/0")

    # Scraping MarcheFacile (lus UNIQUEMENT depuis .env)
    URL_LOGIN: str = "https://marchefacile.ma/connexion"
    URL_RECHERCHE: str = "https://marchefacile.ma/marches"
    MARCHEFACILE_EMAIL: str = os.getenv("MARCHEFACILE_EMAIL", "")
    MARCHEFACILE_PASSWORD: str = os.getenv("MARCHEFACILE_PASSWORD", "")

    # Dossier de téléchargement (monté en volume dans Docker)
    DOSSIER_TELECHARGEMENT: str = os.getenv(
        "DOSSIER_TELECHARGEMENT",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "dce_telecharges"),
    )

    # Authentification JWT
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev_secret_key_temporaire")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Stockage Cloud MinIO (S3)
    MINIO_ENDPOINT: str = os.getenv("MINIO_ENDPOINT", "http://minio:9000")
    MINIO_ACCESS_KEY: str = os.getenv("MINIO_ACCESS_KEY", "admin")
    MINIO_SECRET_KEY: str = os.getenv("MINIO_SECRET_KEY", "secretpassword")
    MINIO_BUCKET: str = os.getenv("MINIO_BUCKET", "dce-files")

    # Extraction IA / LLM (Binôme 3)
    OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b")

settings = Settings()
os.makedirs(settings.DOSSIER_TELECHARGEMENT, exist_ok=True)
