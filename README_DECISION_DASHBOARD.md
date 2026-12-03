# Coopmary — Intégration analytique

Ce correctif conserve les dix onglets existants et ajoute **Analyse validée** et **Simulation financière**. Il ne contient aucune donnée collectée, aucun identifiant ni aucune clé API.

1. Extraire le ZIP à la racine du projet.
2. Exécuter `.\.venv\Scripts\python.exe -m streamlit run dashboard.py`.
3. Ouvrir les deux nouveaux onglets. Les données sont lues depuis `data/validated` et `data/eda`. La simulation utilise `config/financial_assumptions.json` (ou son exemple) et les hypothèses éditées en session. Exporter le JSON si vous souhaitez conserver ces hypothèses, puis remplacer le fichier de configuration local après vérification.

Après une future collecte, recalculer les instantanés hors ligne, dans cet ordre :

```powershell
.\.venv\Scripts\python.exe -m coopmary.preprocessing
.\.venv\Scripts\python.exe -m coopmary.validate_collected
.\.venv\Scripts\python.exe -m coopmary.eda
.\.venv\Scripts\python.exe -m coopmary.finance
```

Les dates de modification des fichiers donnent un avertissement indicatif d'obsolescence; elles ne constituent pas une garantie de provenance. Les analyses locales ne sont pas affichées quand DATABASE_URL pointe vers PostgreSQL, pour éviter de mélanger des instantanés locaux avec la base partagée. La migration des tables analytiques reste à réaliser. Les modifications financières sont propres à la session et ne sont pas enregistrées automatiquement. Les données originales restent intactes.

Vérifications effectuées : compilation Python, lecture de l'instantané réel (401 groupes, 25 contrôles), reproduction des trois soldes d'exploitation, export CSV sécurisé. Streamlit n'est pas disponible dans l'environnement de vérification : le rendu navigateur reste à tester sur le poste local.
