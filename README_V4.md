# Coopmary Market Intelligence — V4 Oriental / qualité et collecte étendue

Mise à niveau **V2/V3** : ne remplacez pas votre projet entier. Le ZIP contient le code uniquement. Il n'inclut ni `.env`, ni données, ni `.venv`, ni `config/sources.json`. Conservez SQLite avant de migrer vers Supabase.

## Installation PowerShell

Arrêtez Streamlit avec Ctrl+C. Dans le dossier du projet actuel, après avoir téléchargé le ZIP dans Downloads :

```powershell
$backup = "..\coopmary-backup-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
robocopy . $backup /E /XD .venv __pycache__ .git .pytest_cache /XF *.pyc
if ($LASTEXITCODE -ge 8) { throw "Sauvegarde échouée : ne pas continuer" }
Expand-Archive -Path "$HOME\Downloads\Coopmary_Oriental_V4_Upgrade.zip" -DestinationPath . -Force
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py export
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Le backup contient vos secrets : ne le partagez pas. `export` crée les tables manquantes, effectue les contrôles qualité, et exporte sans requête Internet. Ne lancez pas les commandes `seed` ou `demo` sur la base d'étude. Ne configurez pas Supabase maintenant. Un seul processus de collecte à la fois.

## Utilisation

Dans la barre latérale, gardez **Couverture étendue — priorité Oriental** cochée, sélectionnez les sources voulues, cliquez sur **Actualiser les sources sélectionnées**. Le chargement initial ne collecte rien : il affiche les données stockées. La recherche Tavily est facultative, non présélectionnée. Gemini n'est pas appelé par le dashboard V4, et les anciennes lignes `method=ai` sont exclues des vues analytiques. Les données sources originales sont conservées, y compris les anciennes extractions IA. La commande CLI `--ai` existe encore pour compatibilité, mais ne l'utilisez pas pour votre collecte officielle.

Commande équivalente pour collecter tout le périmètre configuré, hors Tavily et Gemini :

```powershell
.\.venv\Scripts\python.exe main.py all --max-coverage
```

Pour refaire les contrôles seuls : `python main.py quality`. Le mode étendu augmente les plafonds à 250 pages pour chaque annuaire paginé, 10 000 profils pour CoopMaroc et audits, 100 pages HTML et 30 documents par point de départ institutionnel. Ces plafonds ne garantissent pas l'exhaustivité. Le collecteur s'arrête lorsque les pages se répètent, selon les liens disponibles, en cas de refus ou lorsqu'une limite est atteinte. Le dashboard borne chaque sous-processus à deux heures ; des collectes partielles peuvent être reprises via des sources sélectionnées. Les limites de taille (24 Mo par fichier téléchargé), de PDF (300 pages texte ; ONSSA 500 pages), de tableur (60 feuilles, 20 000 lignes par feuille, 80 colonnes, 5 000 lignes candidates par fichier) protègent votre ordinateur et les sites. Les archives ZIP génériques, anciens formats XLS, PDF scannés et sites nécessitant JavaScript ou accès restreint ne sont pas automatiquement interprétés. Vérifiez les autorisations et conditions de réutilisation de chaque source ; désactivez celles non autorisées dans la configuration. Les requêtes respectent le mécanisme robots.txt existant. Pas de contournement d'accès.

## Sources et données

- ODCO : statistiques régionales/sectorielles, annonces datées du registre. Deux populations de périodes différentes ne sont jamais additionnées. Le tableau doit avoir des totaux cohérents avant d'être utilisé ; année de référence non renseignée reste inconnue.
- HCP : publications régionales (y compris le catalogue Oriental), données démographiques et emploi si le texte correspond à des règles explicites, PDF et liens Excel/CSV. Les lignes tabulaires brutes sont candidates et consultables par source ; leurs en-têtes/unités/périodes doivent être contrôlés avant transformation en indicateurs. Les fichiers Excel nationaux en ZIP générique peuvent rester au stade catalogue. Aucune ventilation officielle complète par province n'est prétendue.
- MEF, MTAESS : publications économiques et financières, programmes MOAZARA, extraits régionaux candidats. Les appels à projets ne sont pas assimilés à des financements ouverts. 
- ONSSA : en plus du catalogue, un document officiel daté de mai 2025 est configuré comme source historique. Lecture ciblée des tableaux à neuf colonnes avec région Oriental et dénomination explicitement coopérative, date et numéro d'autorisation. La date d'autorisation ne prouve pas la validité actuelle. Le service de contrôle provincial n'est pas automatiquement la province de l'établissement ; une province incertaine reste vide. Ne comptez pas ces fiches comme un registre exhaustif. 
- CoopMaroc, Top Coop Service, Terroir de l'Oriental : prospects et produits ; annuaires non exhaustifs et non équivalents à un registre officiel. Les rapprochements de nom ne suffisent pas pour fusionner des coopératives. Une fiche reste une piste commerciale, pas un client.
- Open Data Maroc et Marchés publics : découverte de documents/liens accessibles, pas encore un extracteur exhaustif CKAN, ni une base d'appels d'offres actifs vérifiés.
- Concurrence et besoins : prix et passages candidats avec URL. Le questionnaire proposé n'est jamais une source de données ni une preuve de demande.

## Prétraitement et qualité

Les vues analytiques appliquent des règles Python sans IA : doublons exacts de fiche + nom, prix identiques, passages répétés ; signalement des noms comparables ; normalisation de catégories connues, espaces et localisation selon correspondance explicite ; validation des effectifs ODCO (12 régions, sous-totaux, sommes, totaux des deux dimensions) ; validation des montants et indicateurs ; signalement des périodes ambiguës, des études anciennes et des champs manquants. Une valeur manquante n'est jamais remplacée par une estimation ; les fiches exploitables sont conservées. Les prix restent candidats, y compris les périodicités détectées ; aucun prix non vérifié ne devient un tarif Coopmary. Les anomalies sont enregistrées dans `quality_flags`, les synthèses dans `quality_runs`. L'onglet « Qualité des données » montre aussi les contrôles courants et la complétude. Les exports CSV de la base restent les observations originales (avec protection Excel), tandis que les tableaux exportés du dashboard sont les vues analytiques. Aucun nettoyage destructif.

Les dix onglets du dashboard préservent les fonctionnalités V3, dont Analyse de l'Oriental et Analyse par source. Les graphiques territoriaux de prospection décrivent les fiches, pas le marché officiel ; les sources institutionnelles et annuaires restent distincts. Les anciennes observations modifiées de certaines tables principales sont archivées dans `record_history` avec date et provenance. L'historique commence à l'installation de V4 pour les nouvelles écritures, et récupère une observation antérieure lors de sa première mise à jour ; ce n'est pas une reconstruction historique des anciens états déjà écrasés, ni une archive complète des documents téléchargés. Les modifications non détectées, cessations et suppressions sur les sites restent à vérifier. L'historique et les tables de qualité peuvent consommer de l'espace ; prévoir sauvegardes et gestion de rétention avant production.

## Tests et limites de livraison

34 tests automatisés hors connexion ont réussi, et les 38 lignes ODCO du terminal de l'utilisateur passent les contrôles de cohérence. Vérification de syntaxe réussie. La collecte complète en direct, les droits de réutilisation, les nouvelles structures HTML/PDF de chaque site, les performances à grande échelle, le navigateur Streamlit et la migration PostgreSQL distante n'ont pas été testés dans cet environnement. Les collecteurs ont des règles explicites et des limites ; certaines sources restent au stade de documentation/candidats. La version est un upgrade local fonctionnel testé hors ligne, pas une certification d'exhaustivité. Supabase et partage privé restent des étapes distinctes. Le script `migrate_cloud.py` utilise les nouvelles tables automatiquement via `TABLES` ; gardez une copie SQLite avant transfert.
