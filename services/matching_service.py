from models import Alert
from services.scoring_services import verifier_compatibilite_offre


def matcher_offre(db, nouvelle_offre, profils_clients):

    alertes_a_notifier = []
    telechargement_requis = False

    for profil_client in profils_clients:

        est_valide, raison = verifier_compatibilite_offre(
            nouvelle_offre, profil_client
        )

        if est_valide:

            print(f"✅ [Profil: {profil_client.id_profil}] MATCH !")

            telechargement_requis = True

            alerte = (
                db.query(Alert)
                .filter(
                    Alert.id_profil == profil_client.id_profil,
                    Alert.reference_offre == nouvelle_offre.reference_id
                )
                .first()
            )

            if not alerte:
                alerte = Alert(
                    id_profil=profil_client.id_profil,
                    reference_offre=nouvelle_offre.reference_id,
                    motif_validation=raison,
                    email_envoye=False
                )

                db.add(alerte)
                db.flush()

            if not alerte.email_envoye:

                compte = (
                    getattr(profil_client, "compte", None)
                    or getattr(profil_client, "account", None)
                )

                email_destinataire = getattr(compte, "email", None)

                if email_destinataire:
                    alertes_a_notifier.append({
                        "alerte": alerte,
                        "email": email_destinataire,
                        "titre": nouvelle_offre.titre,
                        "reference_id": nouvelle_offre.reference_id,
                        "url_source": nouvelle_offre.url_source
                    })

        else:
            print(
                f"❌ [Profil: {profil_client.id_profil}] "
                f"Rejeté ({raison})"
            )

    return telechargement_requis, alertes_a_notifier