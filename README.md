# Coopmary Market Intelligence — v2

Projet Python pour l'étude de marché de Coopmary Consulting. Première cible : Oujda et la région de l'Oriental. Le projet est un **MVP complet exécutable localement**, pas une collecte exhaustive déjà réalisée.

## Démarrage rapide (Windows / PowerShell)

Prérequis : Python 3.10 à 3.12, connexion Internet pour la collecte et l'installation. Pas de GPU, de Docker ni de clé API nécessaire pour les quatre pipelines de base.

```powershell
cd coopmary-market-intelligence
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe main.py demo
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Vérifier la version avec `python --version`. Python 3.10 est pris en charge par le code et les plages de dépendances; les tests de livraison ont utilisé Python 3.13. L'activation du venv n'est pas nécessaire avec les commandes ci-dessus. Le navigateur ouvre normalement http://localhost:8501. Choisir **Démo / snapshot** dans le menu latéral. Le fichier de démo contient un petit relevé sourcé et des fixtures synthétiques explicitement marquées, masquées par défaut dans le dashboard.

## Lancer une collecte réelle

Après avoir vérifié les conditions d'utilisation de chaque source dans `config/sources.json` :

```powershell
.\.venv\Scripts\python.exe main.py cooperatives --max-profiles 10
.\.venv\Scripts\python.exe main.py statistics
.\.venv\Scripts\python.exe main.py digital
.\.venv\Scripts\python.exe main.py needs
.\.venv\Scripts\python.exe main.py competitors
```

Commencer par 10 fiches pour vérifier les sélecteurs. Puis, si autorisé, lancer :

```powershell
.\.venv\Scripts\python.exe main.py all --max-profiles 120
.\.venv\Scripts\python.exe main.py export
```

Les commandes réelles exportent vers `data/processed/`; la démo exporte séparément vers `data/demo_exports/`. Choisir **Données de collecte** dans le dashboard. La base par défaut est SQLite (`data/coopmary.db`). Aucun compte de base de données requis. Les sorties CSV sont remplacées lors de chaque export; conserver une copie datée pour l'historique. Le mode `demo` écrit dans `data/demo.db`, et refuse `--db` pour éviter toute confusion. Pour importer uniquement le petit relevé web initial dans la base réelle, `main.py seed` (facultatif; à faire avant toute collecte pour ne pas écraser des fiches enrichies).

## Architecture

```text
Sources publiques + URL vérifiées manuellement
                    |
  1. Annuaire   2. Audit   3. Besoins   4. Concurrents
                    |
  HTTP sécurisé / robots.txt / délais / erreurs journalisées
                    |
  BeautifulSoup / extraction structurée / règles et validation
                    |
  Enrichissement IA facultatif (Gemini, besoins uniquement)
                    |
  SQLite ou PostgreSQL / upsert / provenance / exports CSV
                    |
               Dashboard Streamlit
```

- **Recensement :** Coop Maroc, filtre régional `region=orient`. Pagination bornée et arrêt sur répétition, lecture des fiches publiques; les fiches sans région cohérente sont journalisées pour contrôle. ODCO pour les statistiques agrégées. Annuaire ≠ registre exhaustif. Le paramètre de pagination est une hypothèse technique à valider sur le site actuel.
- **Présence digitale :** contrôle de la page d'accueil d'un site confirmé; HTTPS, viewport, titre, description, signaux catalogue, panier, WhatsApp, liens sociaux. Ni un audit SEO complet ni une mesure de la fréquence de publication. Les sites non identifiés restent inconnus.
- **Besoins :** extraction de phrases candidates avec catégories (gestion, commercialisation, financement, etc.), source et année. Une mention n'est pas une mesure de prévalence. Les anciens travaux sont identifiés par leur année.
- **Concurrents :** classification par mots-clés, extraction de prix MAD, contexte, périodicité et TVA lorsqu'explicites. Les prix sont des candidats à valider (promotions, anciens tarifs, citations répétées, offres hétérogènes). Distinguer concurrents directs, indirects, institutionnels et projets non confirmés.

### Identifier les sites web des coopératives

Les coordonnées sur Coop Maroc sont parfois réservées aux abonnés. Ce projet ne se connecte pas, ne contourne pas les restrictions et ne récupère pas les téléphones ou e-mails privés. Pour enrichir le dataset : rechercher manuellement le site officiel d'une coopérative ou utiliser facultativement l'API Brave Search (clé et coûts éventuels).

```powershell
.\.venv\Scripts\python.exe main.py discover --search-limit 10
```

Examiner `website_candidates.csv`, vérifier l'identité du site et recopier l'identifiant (`cooperative_id`) ainsi que l'URL confirmée dans `data/inputs/verified_websites.csv` avec `verified=yes`. Exemple de format (identifiant fictif) :

```csv
cooperative_id,website_url,verified
id_fictif,https://example.org/,yes
```

Puis relancer `main.py digital`. Le projet ne scrape pas Facebook, Instagram, LinkedIn ou Google Maps. Pour de telles données utiliser des API autorisées ou une vérification manuelle.

### AI enrichment (optionnel)

Par défaut, le projet fonctionne sans IA, avec des règles FR/AR. Pour activer Gemini, renseigner `GEMINI_API_KEY` et `GEMINI_MODEL` (nom exact d'un modèle disponible dans votre compte) dans `.env`, puis :

```powershell
.\.venv\Scripts\python.exe main.py needs --ai
```

Seuls les textes des sources publiques de la catégorie `needs` avec `"ai_allowed": true` ajouté manuellement dans `config/sources.json` sont envoyés (maximum 18 000 caractères par source). Vérifier les conditions de réutilisation et l'absence de données personnelles avant d'activer l'option. Le JSON est validé via Pydantic et chaque citation doit se retrouver exactement dans le texte. La validation humaine reste indispensable; si l'API échoue, les règles locales restent utilisables. Aucun RAG, fine-tuning ni GPU nécessaire. Clé jamais stockée dans les résultats.

### PostgreSQL facultatif

Installer Docker Desktop si souhaité. Ajouter `POSTGRES_PASSWORD=...` dans `.env`, puis `docker compose up -d postgres`. Modifier `DATABASE_URL` avec `postgresql+psycopg://coopmary:...@localhost:5432/coopmary`. Encoder les caractères spéciaux du mot de passe dans l'URL. Les tables sont créées automatiquement; PostgreSQL n'a pas été testé en exécution dans l'environnement de livraison.

### Qualité, limites, confidentialité

- Les collectes HTTP sont séquentielles, espacées, limitées, avec vérification de robots.txt, refus des adresses privées, délais et arrêt en cas de refus. Vérifier également les conditions d'utilisation : robots.txt n'est pas une autorisation juridique.
- `--save-raw` conserve le HTML et son empreinte dans `data/raw/` uniquement si explicitement activé. Ne pas activer si les droits de réutilisation ou la présence de données personnelles sont incertains. Ne pas publier le contenu brut.
- Pas de contournement de CAPTCHA, connexion, restrictions, accès par proxy, ou collecte de coordonnées réservées. Respecter la loi 09-08 et les conditions de traitement des données.
- Pas de navigateur JS automatique : si le site requiert du JavaScript, les erreurs indiquent les limites; examiner manuellement ou utiliser une API autorisée. Les sélecteurs HTML peuvent changer.
- Les sources de besoins distantes sont HTML; les PDF locaux approuvés sont pris en charge par `main.py reports`. Pas de téléchargement PDF automatique ni OCR.
- Pas de mesure des budgets privés, du besoin réel ni de la volonté de payer : compléter avec des entretiens et questionnaires terrain. Le nombre de mentions n'est pas un sondage représentatif.
- Les pages peuvent changer et certaines sources peuvent refuser le scraping. `issues.csv` et les logs rendent les échecs visibles. Les résultats live ne sont pas vérifiés à la livraison (pas d'accès réseau direct depuis le conteneur).
- Les 16 tests automatisés portent sur des fixtures locales et SQLite, pas sur la disponibilité des sites, le dashboard Streamlit, l'API Gemini, l'API Brave ou PostgreSQL.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Fichiers utiles

- `config/sources.json` : sources à contrôler et compléter.
- `coopmary/core.py` : réseau, base et exports.
- `coopmary/parsers.py` : extracteurs purs.
- `coopmary/pipelines.py` : orchestration des quatre pipelines.
- `coopmary/enrichment.py` : Gemini optionnel.
- `dashboard.py` : dashboard.
- `docs/SOURCES.md` : provenance du relevé initial et limites.
- `docs/DATA_DICTIONARY.md` : structure des données.

## Nouveautés v2

- Reprendre une collecte : `python main.py cooperatives --max-profiles 20 --resume` (20 nouveaux profils tentés au maximum).
- Reprendre les audits : `python main.py digital --max-audits 20 --resume`.
- Arrêt des requêtes vers un hôte après refus ou limitation HTTP 401/403/429/503; pas de contournement.
- Rapport JSON horodaté par commande dans `data/runs/`, avec compteurs et erreurs. Un statut `completed` signifie que la fonction a terminé, non que toutes les sources ont été collectées.
- Pour importer un rapport PDF public dont la réutilisation est autorisée, placer le PDF dans `data/inputs/`, puis compléter `reports.csv` (filename,name,source_url,scope,year,approved). Mettre `approved=yes` uniquement après vérification des droits. Lancer `python main.py reports`. Les mentions extraites conservent le lien source et le numéro de page.
- La collecte live, les API, Streamlit et PostgreSQL n’ont pas été testés dans cet environnement. La résolution DNS externe était indisponible.
