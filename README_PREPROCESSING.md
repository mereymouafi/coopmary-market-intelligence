# Coopmary — prétraitement hors ligne (phase 1)

Depuis la racine du projet, exécuter :

```powershell
.\.venv\Scripts\python.exe -m coopmary.preprocessing
```

Entrée : `data/processed/*.csv`. Sorties : `data/cleaned/` (copies enrichies) et `data/quality_reports/` (profil par colonne, candidats doublons, anomalies, contrôles statistiques, résumé JSON). Aucun accès réseau, aucune modification de SQLite ou des fichiers sources. Les sorties de prétraitement sont régénérées à chaque exécution; ne pas modifier manuellement ces fichiers pour enregistrer les décisions de revue.

- Les 411 identifiants de coopératives sont conservés. Les provinces sont des candidats issus de la ville déclarée, des fiches associées ou d'une mention explicite de province. Les cas contradictoires restent non résolus. Les secteurs sont harmonisés par dictionnaire exact.
- Les rapprochements par nom normalisé (ou similarité textuelle élevée) ne constituent pas une preuve d'identité. Vérifier chaque paire, notamment avec adresse ou immatriculation. Aucune fusion automatique; la liste n'est pas exhaustive, notamment en cas de translittération.
- Les indicateurs identiques sont regroupés par institution, libellé, périmètre, période, unité et valeur numérique. Les valeurs divergentes sont signalées. Les identifiants et liens sources restent disponibles. Les données ODCO sans période ne sont pas assimilées aux chiffres de juin 2026.
- Les données tarifaires restent des candidats; les investissements, comparaisons et périodicités ambiguës sont signalés. Les besoins documentaires ne représentent pas des réponses d'enquête. Les candidats IA sont marqués exclus.
- Les lignes institutionnelles sont catégorisées par titre/source, mais pas encore interprétées comme indicateurs validés. Les données de construction restent disponibles comme contexte.
- Les audits sans site vérifié ne signifient pas absence de site. Les 130 fiches sans audit restent distinctes.
- Les drapeaux historiques sont conservés; une table du dernier run est exportée séparément. Les nouvelles anomalies de prétraitement ne remplacent pas les anciens drapeaux.

Le tableau de bord et la base SQLite restent inchangés. L'intégration des sorties, la résolution des doublons et la validation métier constituent la prochaine étape.

Le résumé de l'exécution sur l'export fourni est livré dans `profiling_reference_summary.json` (agrégats uniquement). Les rapports contenant des noms et des identifiants sont générés localement, pas distribués dans ce patch.
