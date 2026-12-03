# Coopmary — Extension de collecte (Oriental)

Patch basé sur le code source transmis le 3 décembre 2026. Extraire à la racine du projet. Aucun fichier `.env`, base SQLite, export, donnée brute, environnement virtuel ou fichier d'entrée n'est inclus. Aucun nouveau package requis. Les contrôles de collecte et l'historique existants restent actifs.

## Commandes PowerShell (une à la fois)

```powershell
.\.venv\Scripts\python.exe main.py coopmarketplace --max-coverage
.\.venv\Scripts\python.exe main.py agence_oriental --max-coverage
.\.venv\Scripts\python.exe main.py chambre_artisanat --max-coverage
.\.venv\Scripts\python.exe main.py opendata --max-coverage
```

Le collecteur CoopMarketplace part des liens publics effectivement repérés et de neuf URL de fiches publiquement indexées. Il vérifie en direct le libellé Région de chaque fiche. Les fiches hors Oriental et sans région explicite ne sont pas ajoutées. Aucune URL d'API non documentée ni identifiant deviné. Si le catalogue est dynamique, les liens HTML peuvent être insuffisants; le rapport signale cette limite. La liste `verified_profiles` dans `config/institutional_sources.json` contient des URL repérées, pas des identités juridiquement vérifiées. Les nouveaux enregistrements utilisent la logique existante `register`, sans fusion intersource. Les prix de produits ne sont pas importés comme tarifs de prestataires.

Les nouvelles entrées institutionnelles incluent l'Agence de l'Oriental et les pages officielles de la Chambre d'Artisanat. La Chambre fournit des informations institutionnelles, pas un annuaire nominatif confirmé. Open Data recherche désormais des catalogues thématiques et des liens publics de ressources. HCP dispose d'un point d'entrée direct supplémentaire vers un annuaire régional ; l'extraction structurée des tableaux HCP n'est pas encore résolue. Les médias non documentaires sont ignorés lors de la découverte de liens.

Les sources restent soumises aux contrôles robots.txt, délais et limites existants. Sijil Coop n'est pas interrogé : aucun accès public en masse n'a été confirmé. Les collecteurs Finances, Marchés publics, TopCoop et MTAESS existants ne sont pas réparés par cette extension. Ne pas utiliser `all` avant de vérifier les nouvelles collectes.

## Vérification

50 tests unitaires passés sur Python 3.13 dans l'environnement de développement, avec un CSV vide temporaire `data/inputs/verified_websites.csv` nécessaire aux tests existants et non inclus dans le patch. Compilation et CLI vérifiées. Aucun test réseau de bout en bout sur l'environnement Windows de l'utilisateur ; les résultats réels dépendent de l'accès et de la structure HTML. Aucun nombre de nouvelles coopératives garanti. Le tableau de bord inclut les nouveaux choix de sources, mais n'a pas fait l'objet d'un test visuel.
