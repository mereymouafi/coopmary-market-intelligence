# Coopmary — EDA (hors ligne)

Après `python -m coopmary.preprocessing` et `python -m coopmary.validate_collected`, exécuter :

```powershell
.\.venv\Scripts\python.exe -m coopmary.eda
```

Le module utilise pandas déjà installé. Il lit `data/cleaned` et `data/validated`, et écrit 17 tableaux CSV, un résumé JSON et un rapport Markdown dans `data/eda`. Les entrées, la base SQLite, les collecteurs et le tableau de bord ne sont pas modifiés. Aucun accès réseau. Les sorties EDA sont régénérées à chaque exécution.

Les décomptes des prospects utilisent les groupes provisoires, non les observations sources. Les statistiques ODCO sont distinctes des groupes, et les secteurs ODCO sont nationaux. La période du tableau ODCO n'est pas renseignée. Les données numériques inconnues, les indices documentaires, les acteurs non confirmés et les prix non vérifiés sont conservés avec leurs limites. Le rapport ne mesure pas la demande réelle ni la rentabilité.

Testé hors ligne sur l'archive validée fournie (411 observations, 401 groupes, 25 contrôles structurels réussis). L'intégration Streamlit et les scénarios financiers restent à réaliser. Les données et secrets ne sont pas inclus dans ce patch.
