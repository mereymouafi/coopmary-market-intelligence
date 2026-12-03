"""EDA offline, sans modification des données collectées ou validées."""
import argparse
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROVINCES = ['Oujda-Angad','Berkane','Nador','Driouch','Taourirt','Jerada','Guercif','Figuig']
UNKNOWN = 'Non renseigné'


def run(data: Path):
    def read(folder, name):
        return pd.read_csv(data / folder / (name + '.csv'), dtype=str, keep_default_na=False, encoding='utf-8-sig')
    g = read('validated','prospect_groups')
    c = read('cleaned','cooperatives')
    m = read('validated','prospect_membership')
    checks = read('validated','validation_checks')
    if checks.empty or not checks['passed'].str.lower().eq('true').all():
        raise ValueError('Les contrôles structurels doivent être réussis avant EDA.')
    if not g.prospect_group_id.is_unique or not c.id.is_unique or not m.cooperative_id.is_unique or set(m.cooperative_id) != set(c.id) or set(m.prospect_group_id) != set(g.prospect_group_id):
        raise ValueError('Incohérence entre les groupes et les observations sources.')
    if g.empty or c.empty:
        raise ValueError('Aucune observation à analyser.')
    n=len(g); nr=len(c)
    tables={}
    def counts(values, name, denom=None):
        v=values.replace('',UNKNOWN).value_counts().rename_axis(name).reset_index(name='nombre')
        v['part_pct']=(100*v.nombre/(len(values) if denom is None else denom)).round(2) if len(values) else 0
        return v
    province=g.province_candidate.where(g.province_candidate.isin(PROVINCES), UNKNOWN)
    sector=g.sector_candidate.replace('',UNKNOWN)
    tables['prospects_par_province']=counts(province,'province_candidate')
    tables['prospects_par_secteur']=counts(sector,'secteur_candidate')
    cross=pd.crosstab(province.rename('province_candidate'),sector.rename('secteur_candidate')).reset_index()
    tables['prospects_province_secteur']=cross
    tables['observations_par_methode']=counts(c.method,'methode')
    d=read('cleaned','digital_audits')
    tables['statut_numerique_observations']=counts(c.digital_status,'statut')
    # Un audit est un constat de collecte, pas une preuve d'absence de site.
    audit_groups=m.loc[m.cooperative_id.isin(d.cooperative_id),'prospect_group_id'].nunique()
    tables['couverture_audits_groupes']=pd.DataFrame({'statut':['Au moins un audit','Aucun audit'],'nombre':[audit_groups,n-audit_groups]})
    stats=read('cleaned','statistics')
    for col in ('cooperatives','members','women_cooperatives','women_members'):
        stats[col]=pd.to_numeric(stats[col],errors='raise')
    reg=stats.loc[(stats.dimension=='region') & (stats.label!='TOTAL')].copy()
    sec=stats.loc[(stats.dimension=='sector') & (stats.label!='TOTAL')].copy()
    total=stats.loc[(stats.dimension=='region') & (stats.label=='TOTAL')]
    oriental=reg.loc[reg.label.str.contains('Oriental',case=False,regex=False)]
    if len(total)!=1 or len(oriental)!=1: raise ValueError('Total ODCO ou Oriental ambigu.')
    total=total.iloc[0]; ori=oriental.iloc[0]
    for key,df in [('odco_regions',reg),('odco_secteurs_nationaux',sec)]:
        df['part_cooperatives_nationales_pct']=(100*df.cooperatives/total.cooperatives).round(2)
        tables[key]=df.sort_values('cooperatives',ascending=False)
    facts=read('validated','indicator_facts_review')
    tables['indicateurs_sources']=facts
    needs=read('validated','needs_review'); eligible=needs.loc[needs.usage=='hypothese_documentaire_non_enquete'].copy()
    tables['besoins_indices_documentaires']=eligible
    tables['besoins_par_categorie']=counts(eligible.category,'categorie')
    competitors=read('cleaned','competitors')
    tables['acteurs_reperes']=competitors
    tables['acteurs_par_type']=counts(competitors.kind,'type')
    prices=read('validated','prices_review')
    tables['prix_statuts_verification']=counts(prices.analysis_status,'statut')
    rows=read('validated','institutional_rows_review')
    tables['lignes_institutionnelles_categories']=counts(rows.analysis_category,'categorie')
    tables['lignes_institutionnelles_sources']=counts(rows.institution,'institution')
    dup=read('validated','duplicate_review')
    tables['doublons_priorites']=counts(dup.priority,'priorite')
    summary={
        'observations_cooperatives':nr,'groupes_provisoires':n,
        'groupes_province_candidate':int((province!=UNKNOWN).sum()),'groupes_province_inconnue':int((province==UNKNOWN).sum()),
        'groupes_secteur_renseigne':int((sector!=UNKNOWN).sum()),'groupes_secteur_inconnu':int((sector==UNKNOWN).sum()),
        'audits_observations':len(d),'groupes_avec_audit':int(audit_groups),'groupes_sans_audit':int(n-audit_groups),
        'observations_sans_site_verifie':int(c.digital_status.eq('unknown_no_verified_website').sum()),
        'odco_oriental_cooperatives':int(ori.cooperatives),'odco_oriental_adherents':int(ori.members),
        'odco_oriental_cooperatives_feminines':int(ori.women_cooperatives),'odco_oriental_adherents_cooperatives_feminines':int(ori.women_members),
        'odco_maroc_cooperatives_table':int(total.cooperatives),'odco_part_oriental_pct':round(100*int(ori.cooperatives)/int(total.cooperatives),2),
        'odco_periode_table':'Non renseignée','indices_documentaires_besoins':len(eligible),'besoins_exclus':len(needs)-len(eligible),
        'acteurs_reperes':len(competitors),'prix_exclus_comparaisons':len(prices),'lignes_institutionnelles_candidates':len(rows),
        'indicateurs_sources':len(facts),'controles_structurels_reussis':len(checks),
        'limites':['Groupes de prospects provisoires, non représentatifs et sans vérification juridique ou géographique.', 'Les données ODCO par région et secteur sont nationales pour la dimension secteur; période du tableau non renseignée.', 'Un site non vérifié ne signifie pas absence de site.', 'Indices documentaires distincts des réponses à une enquête; aucun taux de demande.', 'Prix non vérifiés exclus de toute comparaison et estimation de revenu.', 'Lignes institutionnelles candidates: interprétation des colonnes, unités et périodes nécessaire.']}
    out=data/'eda'; out.mkdir(parents=True,exist_ok=True)
    for name,df in tables.items(): df.to_csv(out/(name+'.csv'),index=False,encoding='utf-8-sig')
    (out/'eda_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    def lines(df,col): return '\n'.join(f'- {r[col]} : {r["nombre"]} ({r["part_pct"]:.2f} %)' for _,r in df.iterrows())
    report=f'''# Coopmary — Analyse exploratoire des données

## Périmètre
{nr} observations, {n} groupes provisoires. {len(checks)} contrôles structurels réussis. Aucun accès réseau ni modification des sources.

## Prospection géographique (groupes, non marché total)
{lines(tables['prospects_par_province'],'province_candidate')}

## Segments observés
{lines(tables['prospects_par_secteur'],'secteur_candidate')}

## Marché ODCO (période du tableau non renseignée)
Oriental : {ori.cooperatives} coopératives, {ori.members} adhérents, {ori.women_cooperatives} coopératives féminines. Part des coopératives nationales du même tableau : {summary['odco_part_oriental_pct']} %. Les secteurs ODCO sont nationaux; ne pas les attribuer à l'Oriental. Les indicateurs datés sont conservés séparément avec leurs URL et preuves.

## Présence numérique
{len(d)} audits d'observations; {audit_groups} groupes avec au moins un audit. Un site non vérifié n'est pas un site absent.

## Besoins et concurrence
{len(eligible)} indices documentaires (pas des réponses d'enquête); {len(needs)-len(eligible)} exclus. {len(competitors)} acteurs repérés, y compris organismes et projets non confirmés. {len(prices)} prix exclus des comparaisons tant que non vérifiés.

## Contexte institutionnel
{lines(tables['lignes_institutionnelles_categories'],'categorie')}

## Pistes à tester
- Prioriser les zones avec des prospects identifiés pour une première campagne de contact, et vérifier les coordonnées et identités.
- Tester les besoins administratifs, marketing, formation et digitalisation par questionnaire et entretiens, sans présumer de la demande.
- Vérifier les tarifs auprès des prestataires et construire ensuite des scénarios de coûts et recettes à partir d'hypothèses explicites.

## Limites
'''+ '\n'.join('- '+x for x in summary['limites'])+'\n'
    (out/'rapport_eda.md').write_text(report,encoding='utf-8')
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='EDA Coopmary hors ligne')
    parser.add_argument('--data-dir',type=Path,default=ROOT/'data')
    args=parser.parse_args()
    print(json.dumps(run(args.data_dir),ensure_ascii=False,indent=2))
