# Passe finale de collecte (Coopmary)

Extraire le ZIP à la racine du projet, après sauvegarde du code. Installer xlrd :

    .\.venv\Scripts\python.exe -m pip install "xlrd>=2.0.1,<3"
    .\.venv\Scripts\python.exe main.py final_collection

Cette passe cible jusqu'à 8 documents HCP, avec une limite de téléchargement de 64 Mo par fichier, lecture du texte jusqu'à 500 pages et tableaux candidats sur 24 pages ciblées au plus. Les fichiers XLS, XLSX et ZIP de tableurs sont traités en mémoire, avec limites de taille et de lignes. Les pages MTAESS (MOAZARA), Finances et marchés publics font l'objet d'une seule tentative ciblée par source. Les protections robots.txt et les refus HTTP sont conservés. La commande existante de qualité et les exports s'exécutent à la fin. Aucune suppression ou migration de base. Les anciens incidents sont conservés. Les tableaux sont des candidats à interpréter, non des indicateurs validés. La couverture des catalogues dynamiques, du registre Sijil Coop et des sources bloquées reste partielle ou non confirmée. Pas de contournement ni de nouvelle boucle de scraping. La collecte en direct n'a pas été testée dans cet environnement. Le lecteur XLS dépend de xlrd, absent de l'environnement de test.
