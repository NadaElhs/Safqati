def verifier_compatibilite_offre(offre, profil):
    plafond_estimation = profil.plafond_estimation_mad
    plafond_caution = profil.plafond_caution_mad
    zones_profil = [zone.upper() for zone in (profil.zones_intervention or [])]
    mots_cles_profil = [mot.lower() for mot in (profil.sous_categories_acceptees or [])]

    plafond_estimation_offre = offre.estimation_mad or 0
    plafond_caution_offre = offre.caution_mad or 0
    zones_offre = offre.lieu_execution or ""
    mots_cles_offre = offre.sous_categories or []

    # 1. Filtre Financier : Estimation
    if plafond_estimation and plafond_estimation > 0 and plafond_estimation_offre > plafond_estimation:
        return False, f"Budget trop élevé ({plafond_estimation_offre} > {plafond_estimation} MAD)"

    # 2. Filtre Financier : Caution provisoire
    if plafond_caution and plafond_caution > 0 and plafond_caution_offre > plafond_caution:
        return False, f"Caution trop élevée ({plafond_caution_offre} > {plafond_caution} MAD)"

    # 3. Filtre Géographique
    lieu_offre = zones_offre.upper()
    if zones_profil and lieu_offre and lieu_offre not in zones_profil:
        return False, f"Hors zone ({lieu_offre})"

    # 4. Filtre Métier (Fuzzy Matching)
    if mots_cles_profil:
        sous_categories_scrapees = [cat.lower() for cat in mots_cles_offre]
        match_trouve = any(
            mot_cle in cat_scrapee
            for cat_scrapee in sous_categories_scrapees
            for mot_cle in mots_cles_profil
        )
        if not match_trouve:
            return False, "Sous-catégories non pertinentes"

    return True, "Validé"