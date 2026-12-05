# Image officielle Playwright : Python, Chromium et dépendances système
FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy

WORKDIR /app

# Installation des dépendances système du module B (OCR)
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-fra \
    tesseract-ocr-ara \
    tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Copie du fichier des dépendances Python
COPY requirements.txt .

# Installation des bibliothèques Python (Modules A et B)
RUN pip install --no-cache-dir --default-timeout=1000 --retries 10 -r requirements.txt

# Copie du code source de l'application
COPY . .