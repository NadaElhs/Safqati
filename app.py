from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from database import engine, Base
import models  # Assure que toutes les tables sont enregistrées avant create_all
from routers import tenders_router, auth_router, profile_router, analysis_router
# from routers import auth_router  # <-- Prêt pour votre code d'authentification

# Initialisation des tables en base de données
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Platform_IA API")

# Autoriser votre interface HTML/JS à communiquer avec l'API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Branchement des routers
app.include_router(tenders_router)
app.include_router(auth_router)  
app.include_router(profile_router)
app.include_router(analysis_router)

app.mount("/static", StaticFiles(directory="frontend"), name="static")

# Optionnel : servir votre interface web directement sur http://localhost:8000
@app.get("/")
def afficher_interface():
    return FileResponse("frontend/index.html")

@app.get("/login")
def page_login():
    return FileResponse("frontend/login.html")

@app.get("/profil")
def page_profil():
    return FileResponse("frontend/profil.html")