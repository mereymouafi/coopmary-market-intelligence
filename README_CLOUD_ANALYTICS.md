# Coopmary — instantané analytique PostgreSQL

Prérequis : migration SQLite terminée, DATABASE_URL PostgreSQL psycopg dans .env, tous les exports analytiques locaux disponibles. Ne jamais publier .env.

Depuis le dossier du projet, fermer Streamlit et lancer :

```powershell
.\.venv\Scripts\python.exe -m coopmary.cloud_analytics
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

La migration publie 58 fichiers texte CSV/JSON/Markdown dans `coopmary_analytics.snapshot_files`, un schéma privé avec RLS et droits révoqués pour les rôles API. Les fichiers sont des instantanés, non des tables relationnelles par jeu de données. Les tables originales et fichiers locaux restent intacts. La publication remplace uniquement l'instantané analytique précédent, de façon transactionnelle. Les identifiants coopératives et certains compteurs sont comparés aux tables PostgreSQL ; les contenus texte (UTF-8, fins de ligne normalisées) sont vérifiés par SHA-256 avant validation de la transaction. Ne pas lancer une collecte pendant la publication.

Les onglets Analyse validée et Simulation financière lisent désormais PostgreSQL si DATABASE_URL est configurée, sans retour silencieux vers les fichiers locaux. Les hypothèses financières sont celles du dernier calcul local publié ; les modifications dans l'interface restent propres à la session et exportables. La simulation est illustrative. Les anciennes sections continuent à lire les tables opérationnelles. Les données analytiques ne sont pas mises à jour automatiquement par une nouvelle collecte : il faut relancer préparation, validation, EDA et finance sur les exports locaux, puis republier. Les tests de cohérence ne garantissent pas une vérification juridique ni une égalité de chaque champ de la base opérationnelle.

Testé localement sur les exports fournis (58 fichiers, 401 groupes, 25 contrôles, scénarios reproductibles), compilation Python réussie. Exécution SQL réelle et interface Streamlit à vérifier dans votre environnement.
