import json

import ollama

from config import settings
from schemas.extraction import DonneesExtraitesLLM

CONSIGNE = """Tu es un assistant qui extrait des informations d'un cahier des charges de marche public marocain (en francais et/ou en arabe).

Regles strictes :
- Reponds uniquement avec un JSON qui respecte le schema fourni.
- Les montants sont des nombres, sans espaces ni devise (1 200 000,00 ou 1.250.000,00 devient 1200000 ou 1250000).
- N'invente jamais une valeur. Si une information n'est pas dans le texte, mets null.
- N'effectue aucun calcul : recopie les valeurs ecrites dans le texte. Si la caution definitive est donnee en pourcentage, remplis caution_definitive_pourcentage et mets caution_definitive_montant a null (et inversement).
- budget_estime : le montant estimatif du marche ("montant estimatif", "estimation du maitre d'ouvrage", "التقدير المالي", "تقدير صاحب المشروع").
- caution_provisoire : "caution provisoire", "cautionnement provisoire", "الكفالة المؤقتة".
- Caution definitive : "caution definitive", "cautionnement definitif", "الكفالة النهائية".
- Delai d'execution : donne le nombre et l'unite ("jours", "semaines" ou "mois") tels qu'ecrits dans le texte, sans convertir ("أجل التنفيذ", "أجل التسليم" : يوما/أيام -> "jours", أسبوع/أسابيع -> "semaines", شهر/شهرا/أشهر -> "mois"). Ne prends pas le delai de garantie ("الضمان" ou "delai de garantie") ou de paiement.
- Ne confonds pas la caution provisoire, la caution definitive et le budget du marche.
- La devise est un code : "dirhams", "DH", "MAD", "درهم" ou "دراهم" donnent "MAD" ; "euros", "أورو" ou "يورو" donnent "EUR"."""

EXEMPLE_TEXTE = """## Article 7 : Estimation et garanties
L'estimation des travaux etablie par le maitre d'ouvrage s'eleve a 4 000 000,00 DH TTC.
Le delai de realisation est de dix-huit (18) mois.
Le cautionnement provisoire est fixe a 50 000,00 DH.
Le cautionnement definitif est egal a 3 % du montant initial du marche."""

EXEMPLE_JSON = {
    "budget_estime": 4000000,
    "devise": "MAD",
    "delai_valeur": 18,
    "delai_unite": "mois",
    "caution_provisoire": 50000,
    "caution_definitive_pourcentage": 3,
    "caution_definitive_montant": None,
}


def get_ollama_client() -> ollama.Client:
    return ollama.Client(host=settings.OLLAMA_HOST)


def verifier_sante_ollama() -> None:
    get_ollama_client().list()


def appeler_llm(texte: str) -> str:
    client = get_ollama_client()
    reponse = client.chat(
        model=settings.OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": CONSIGNE},
            {"role": "user", "content": f"Voici un extrait du cahier des charges :\n\n{EXEMPLE_TEXTE}"},
            {"role": "assistant", "content": json.dumps(EXEMPLE_JSON)},
            {"role": "user", "content": f"Voici un extrait du cahier des charges :\n\n{texte}"},
        ],
        format=DonneesExtraitesLLM.model_json_schema(),
        options={"temperature": 0, "num_ctx": 8192},
    )
    return reponse["message"]["content"]
