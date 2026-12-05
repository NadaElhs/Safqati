from models.company import Company
from models.tender import Tender, TenderDocuments
from schemas.extraction import DonneesExtraites, FacteurGoNoGo, GoNoGoResponse


def _page_de(donnees: DonneesExtraites, champ: str) -> int | None:
    src = donnees.sources.get(champ)
    return src.page if src else None


def _evaluer_plafond(
    critere: str,
    valeur_dce: float | None,
    plafond: float | None,
    poids: int,
    page_source: int | None,
) -> tuple[int, bool, FacteurGoNoGo]:
    """Évalue un critère financier (budget ou caution) face au plafond de la PME."""
    if valeur_dce is None:
        return poids // 2, False, FacteurGoNoGo(
            critere=critere,
            impact="neutre",
            detail=f"{critere} non trouvé dans le DCE (vérification manuelle requise)",
            page_source=page_source,
        )

    if plafond is None or plafond <= 0:
        return poids, False, FacteurGoNoGo(
            critere=critere,
            impact="neutre",
            detail=f"{critere} détecté : {valeur_dce:,.0f} MAD (aucun plafond configuré dans le profil)",
            page_source=page_source,
        )

    if valeur_dce <= plafond:
        return poids, False, FacteurGoNoGo(
            critere=critere,
            impact="positif",
            detail=f"{valeur_dce:,.0f} MAD ≤ plafond entreprise ({plafond:,.0f} MAD)",
            page_source=page_source,
        )

    return 0, True, FacteurGoNoGo(
        critere=critere,
        impact="negatif",
        detail=f"{valeur_dce:,.0f} MAD > plafond entreprise ({plafond:,.0f} MAD)",
        page_source=page_source,
    )


def calculer_gonogo(
    tender: Tender | None,
    dce: TenderDocuments,
    profil: Company,
) -> GoNoGoResponse:
    """Croise les données extraites du DCE avec le profil de la PME pour calculer le Go/No-Go."""
    donnees = DonneesExtraites.model_validate(dce.donnees_extraites or {})
    facteurs: list[FacteurGoNoGo] = []
    score = 0
    bloquant = False

    budget = donnees.budget_estime
    if budget is None and tender and tender.estimation_mad is not None:
        budget = float(tender.estimation_mad)
    plafond_budget = float(profil.plafond_estimation_mad) if profil.plafond_estimation_mad is not None else None
    pts_budget, bloq_budget, f_budget = _evaluer_plafond(
        "Budget estimé", budget, plafond_budget, 35, _page_de(donnees, "budget_estime")
    )
    score += pts_budget
    bloquant = bloquant or bloq_budget
    facteurs.append(f_budget)

    caution = donnees.caution_provisoire
    if caution is None and tender and tender.caution_mad is not None:
        caution = float(tender.caution_mad)
    plafond_caution = float(profil.plafond_caution_mad) if profil.plafond_caution_mad is not None else None
    pts_caution, bloq_caution, f_caution = _evaluer_plafond(
        "Caution provisoire", caution, plafond_caution, 30, _page_de(donnees, "caution_provisoire")
    )
    score += pts_caution
    bloquant = bloquant or bloq_caution
    facteurs.append(f_caution)

    zones_profil = [z.upper() for z in (profil.zones_intervention or [])]
    lieu = (tender.lieu_execution or "").upper() if tender else ""
    if zones_profil and lieu:
        if any(z in lieu or lieu in z for z in zones_profil):
            score += 20
            facteurs.append(FacteurGoNoGo(
                critere="Zone d'intervention",
                impact="positif",
                detail=f"Lieu '{lieu}' couvert par les zones de la PME",
            ))
        else:
            facteurs.append(FacteurGoNoGo(
                critere="Zone d'intervention",
                impact="negatif",
                detail=f"Lieu '{lieu}' hors des zones configurées ({', '.join(zones_profil)})",
            ))
    else:
        score += 15
        facteurs.append(FacteurGoNoGo(
            critere="Zone d'intervention",
            impact="neutre",
            detail="Zone non restreinte ou non précisée",
        ))

    mots_profil = [m.lower() for m in (profil.sous_categories_acceptees or [])]
    cats_offre = [c.lower() for c in ((tender.sous_categories or []) if tender else [])]
    if mots_profil and cats_offre:
        if any(m in cat for cat in cats_offre for m in mots_profil):
            score += 15
            facteurs.append(FacteurGoNoGo(
                critere="Domaine d'activité",
                impact="positif",
                detail="Correspondance trouvée avec les sous-catégories de la PME",
            ))
        else:
            facteurs.append(FacteurGoNoGo(
                critere="Domaine d'activité",
                impact="negatif",
                detail="Aucune correspondance directe avec les sous-catégories configurées",
            ))
    else:
        score += 10
        facteurs.append(FacteurGoNoGo(
            critere="Domaine d'activité",
            impact="neutre",
            detail="Sous-catégories non renseignées pour comparaison",
        ))

    if donnees.delai_valeur is not None and donnees.delai_unite is not None:
        facteurs.append(FacteurGoNoGo(
            critere="Délai d'exécution",
            impact="neutre",
            detail=f"Délai extrait : {donnees.delai_valeur} {donnees.delai_unite}",
            page_source=_page_de(donnees, "delai"),
        ))

    if bloquant or score < 40:
        decision = "NO_GO"
    elif score >= 70:
        decision = "GO"
    else:
        decision = "A_ETUDIER"

    return GoNoGoResponse(
        reference_offre=dce.reference_offre,
        score=min(100, max(0, score)),
        decision=decision,
        facteurs=facteurs,
        donnees_extraites=donnees,
    )
