# L'image officielle de Playwright (inclut Python, Chromium et toutes les dépendances système)
FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy

# Tesseract avec toutes les langues
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-fra tesseract-ocr-ara tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# On copie le fichier des dépendances
COPY requirements.txt .

# On installe vos librairies (FastAPI, SQLAlchemy, Celery...)
RUN pip install --no-cache-dir --default-timeout=1000 --retries 10 -r requirements.txt

# On copie le reste du code de votre application
COPY . .
