# Coopmary — Simulation financière

Les montants du fichier `config/financial_assumptions.example.json` sont **fictifs**, uniquement pour tester le modèle. Ils ne proviennent pas du marché ou des tarifs collectés. Copier ce fichier vers `config/financial_assumptions.json` sans écraser les hypothèses personnalisées. Modifier les montants avec votre partenaire (prix HT, coûts, rémunérations, local, trésorerie, volumes de prestations). Les coefficients mensuels et multiplicateurs sont également des hypothèses.

`python -m coopmary.finance` lit le résumé EDA et les hypothèses; écrit uniquement dans `data/finance`. Aucun réseau, aucune optimisation, aucune modification de SQLite. Les résultats sont simulés, hors fiscalité et délais de paiement. Les volumes fractionnaires représentent des équivalents de prestations, non des clients uniques. Le seuil de CA est calculé à mix constant. Les données de l'enquête et les devis vérifiés devront servir à calibrer les hypothèses.

Sorties: scénarios mensuels, détails services, scénarios annuels, hypothèses utilisées, résumé JSON, rapport Markdown. Aucune intégration au dashboard à ce stade.
