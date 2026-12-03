# Coopmary — Validation hors ligne

Installation : extraire le ZIP à la racine du projet, puis exécuter :
` .\.venv\Scripts\python.exe -m coopmary.validate_collected `

Entrées : data/cleaned et data/quality_reports (déjà produits par preprocessing).
Sorties : data/validated. Aucune requête HTTP, modification SQL ou suppression de données.
Les sorties sont régénérées à chaque exécution. Le code utilise pandas déjà installé.

- prospect_groups.csv : groupes provisoires de prospection (pas un registre juridique).
- prospect_membership.csv : lien de chaque observation d'origine vers son groupe.
- duplicate_review.csv : les 223 paires candidates et les preuves disponibles.
- indicator_facts_review.csv : cohérence interne avec les observations sources.
- validation_checks.csv : contrôles structurels, références et sommes ODCO.
- institutional_rows_review.csv : structure JSON et statut d'utilisation.
- prices_review.csv et needs_review.csv : restrictions d'utilisation avant vérification.
- validation_summary.json : résumé des résultats.

Les adresses ONSSA identiques et noms normalisés identiques permettent seulement un
regroupement provisoire de paires disjointes sans conflit de province. Aucun regroupement
sur simple nom ni sur URL de page PDF. Les identités légales restent non vérifiées.
Les données de prix et les tableaux institutionnels ne sont pas encore validés sur le fond.
Les données originales restent inchangées. Le tableau de bord n'est pas modifié.
