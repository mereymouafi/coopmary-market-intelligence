# Coopmary — mise à niveau V3 (Oriental)

**Installation sur le projet V2 existant.** Ce ZIP est un patch, pas une nouvelle base. Fermez Streamlit, faites une copie du dossier de votre projet, puis extrayez le contenu du ZIP dans `coopmary-market-intelligence`. Acceptez le remplacement des fichiers inclus. Ne supprimez pas `.env`, `config/sources.json`, `data/` ni `.venv`. Le nouveau fichier `config/institutional_sources.json` est indépendant du fichier de sources actuel. Votre questionnaire n'est pas une source de données ; aucun résultat d'enquête n'est généré.

Depuis PowerShell dans le dossier du projet :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py export
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Conservez `DATABASE_URL=sqlite:///data/coopmary.db` (ou la configuration SQLite locale déjà utilisée) avant migration vers Supabase. Vérifiez que les nombres de lignes existants sont conservés après `export`. Ce dernier initialise aussi les nouvelles tables, sans collecte réseau. Ne lancez pas `seed` ou `demo` sur la base de production.

Dans le menu de gauche, **Actualiser les sources sélectionnées** permet de relancer les collecteurs. Les sources principales sont présélectionnées. La recherche Tavily reste facultative, pour protéger le quota gratuit ; elle privilégie désormais les fiches jamais recherchées ou les plus anciennes. Gemini reste facultatif et limité aux sources approuvées dans votre configuration existante. Les neuf onglets du dashboard sont conservés. Consultez notamment `Analyse de l’Oriental` et `Analyse par source`.

## Ce que collecte le patch

- CoopMaroc : pipeline existant, pages publiques selon la configuration d'origine.
- Top Coop Service : parcours des liens de pagination de l'Oriental (maximum 20 pages), lecture des fiches ; noms, localisation explicitement décrite, catégorie si détectée.
- Terroir de l'Oriental : noms, provinces et produits ; les GIE ne sont pas assimilés à des coopératives. Pas de collecte des numéros personnels. Les fiches de plusieurs annuaires restent traçables. Le rapprochement exact nom+ville est un candidat à vérifier, pas une preuve d'identité.
- HCP : catalogue régional, notes socioéconomiques, extraction ciblée de taux d'activité et d'emploi quand la formulation correspond aux règles ; autres chiffres en passages candidats.
- ODCO : tableau régional/sectoriel existant et observations nationales datées issues de l'annonce Sijil Coop. Ne jamais mélanger le total daté de juin 2026 et le tableau sans année de référence enregistrée.
- Ministère Artisanat & ESS : catalogue d'annonces, MOAZARA et chiffres de projets avec l'Oriental extraits selon les formulations explicites. Les dates limites et l'éligibilité doivent être confirmées sur la publication originale.
- Ministère des Finances : catalogue de publications et extraits régionaux de PDF (pas une base chiffrée exhaustive des finances publiques).
- ONSSA : catalogue de listes et extraits PDF candidats ; pas de déduction automatique d'un agrément valide, pas de liste complète de prospects ONSSA.
- Open Data Maroc et marchés publics : découverte de liens publics pertinents si accessibles ; pas encore d'API CKAN confirmée ni d'extracteur de consultations en cours. Une page accessible ne prouve pas que les données sont disponibles.
- Les besoins, la concurrence, les tarifs et les audits existants sont préservés.

## Limites et qualité

Les nouveaux collecteurs utilisent des requêtes HTTP publiques bornées, vérifient robots.txt et suspendent les accès refusés ou limités. Vérifiez également les conditions de réutilisation de chaque source ; désactivez une source non autorisée dans le nouveau fichier de configuration. Les PDF sont limités à trois fichiers par page catalogue et 300 pages par document (24 Mo maximum), sans OCR. Certains liens ne peuvent pas être lus, notamment les documents trop volumineux, les pages JavaScript et les formats non reconnus. Les fichiers Excel/CSV sont catalogués mais pas automatiquement importés. Les extraits ne sont pas des statistiques validées ; les chiffres explicitement extraits sont accompagnés de la période et du lien. Le nombre de profils n'est pas un nombre garanti d'organisations uniques. Les anciens enregistrements sont conservés ; les suppressions dans les sources et les changements de statut nécessitent validation. Les données historiques intégrales ne sont pas archivées. Les données de l'enquête et la demande commerciale réelle ne sont pas inventées.

## Stockage et déploiement (ultérieurement)

Le stockage local SQLite est conservé. `migrate_cloud.py` inclut les nouvelles tables et sauvegarde la base locale avant transfert. Une fois la collecte locale terminée, configurez une URL PostgreSQL Supabase Session Pooler dans `.env`, exécutez le script de migration, puis vérifiez les comptes de lignes. Le dashboard lit PostgreSQL si configuré. Les secrets ne doivent pas être mis dans Git ; la version en ligne doit être privée et les accès attribués explicitement à votre partenaire. Ne transmettez pas le mot de passe de base ou les clés API. La migration réelle, le déploiement Streamlit et l'accès partenaire ne sont pas effectués par ce ZIP.

## Tests

`python -m pytest -q` depuis le projet. Tests hors connexion de syntaxe, parseurs, conservation de données, extraction ciblée et rapprochement. Les pages HTML de production peuvent évoluer ; la collecte complète et l'interface Streamlit doivent encore être testées avec Internet sur votre machine.
