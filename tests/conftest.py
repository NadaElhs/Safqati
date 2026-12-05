import importlib.util
import os
import sys
from pathlib import Path

ROOT_DIR = str(Path(__file__).resolve().parent.parent)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

# SQLAlchemy 2.1 utilise 'psycopg' (v3) par défaut pour 'postgresql://'.
# Si seul 'psycopg2' est installé dans l'environnement local de test, on force le pilote psycopg2.
if importlib.util.find_spec("psycopg") is None:
    os.environ.setdefault(
        "DATABASE_URL",
        "postgresql+psycopg2://admin:secretpassword@db:5432/marchespublics",
    )
