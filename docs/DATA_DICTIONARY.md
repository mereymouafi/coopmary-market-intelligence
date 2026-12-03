# Dictionnaire des données

Toutes les tables contiennent `id`, `source_url`, `collected_at`, `method`. Les champs inconnus restent NULL (vides dans CSV). Les identifiants de coopératives sont dérivés de l'URL canonique de la fiche : des doublons provenant de sources différentes nécessiteraient un rapprochement manuel.

| Table | Champs essentiels | Interprétation |
|---|---|---|
| cooperatives | name, city, region, sector, description, profile_url, website_url, contact_status | Fiche publique; website_url nullable, coordonnées non collectées. |
| digital_audits | cooperative_id, status, https, mobile_viewport, title_present, meta_description, catalog_signal, commerce_signal, whatsapp_signal, social_links | Signaux observés sur une page; non observé ne signifie pas absent. |
| needs | category, evidence, scope, publication_year, source_name, review_status | Candidats à vérifier, et non besoins confirmés de chaque coopérative. |
| competitors | name, kind, scope, services | Services repérés par mots-clés, liste JSON. |
| prices | competitor, offer, amount, currency, price_type, billing_period, tax_status, evidence | Prix affichés candidats, à comparer seulement après vérification. |
| statistics | dimension, label, cooperatives, members, women_cooperatives, women_members | Agrégats ODCO; TOTAL est une ligne agrégée et non une région. |
| website_candidates | cooperative_id, candidate_url, title, review_status | Résultat de recherche à confirmer manuellement. |
| issues | pipeline, source_url, error | Erreurs et limitations de collecte, conservées pour audit. |

`method`: `live`, `rule_based`, `ai`, `brave_api`, `manual_web_snapshot`, `synthetic_fixture`. Un `synthetic_fixture` doit être exclu de toute étude réelle. `candidate_ai` et `candidate_rule_based` ne sont pas des labels validés.
