"""Offline, non-destructive preprocessing of Coopmary CSV exports."""
import argparse, json, re, unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
from decimal import Decimal, InvalidOperation
import pandas as pd


def key(s):
    s = unicodedata.normalize('NFKD', str(s).casefold())
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[^\W_]+', s, re.UNICODE))


def namekey(s):
    return re.sub(r'^(?:cooperative|cooperatives|تعاونية)\s+', '', key(s)).strip()


PROVINCES = {key(x): x for x in ['Oujda-Angad','Berkane','Nador','Driouch','Taourirt','Jerada','Guercif','Figuig']}
PROVINCES.update({'oujda':'Oujda-Angad','barkane':'Berkane','berkane':'Berkane','taforalt':'Berkane','tafoghalt':'Berkane'})
SECTORS = {
 'agriculture':'Agriculture','arts crafts':'Artisanat','artisanat':'Artisanat','honey beekeeping':'Apiculture',
 'couscous food products':'Agroalimentaire','aromatic medicinal plants':'Plantes aromatiques et médicinales',
 'plantes aromatiques et medicinales':'Plantes aromatiques et médicinales','dates figs dried fruits':'Fruits secs',
 'olive oil':'Huile d’olive','saffron spices':'Épices','livestock':'Élevage','tourism':'Tourisme','tourisme':'Tourisme',
 'fishing':'Pêche','denrees alimentaires':'Agroalimentaire','produits alimentaires':'Agroalimentaire',
 'alphabetisation':'Alphabétisation','art et culture':'Art et culture','commerce electronique':'Commerce électronique',
 'traitement de dechets':'Traitement de déchets','commerce de detail':'Commerce de détail','argan':'Argan','habitat':'Habitat',
 'main d œuvre':'Main d’œuvre','centres de gestion':'Centres de gestion'}


def jsonstr(v): return json.dumps(v, ensure_ascii=False, sort_keys=True)


def run(source, output, reports):
    source, output, reports = map(Path,(source,output,reports))
    if source.resolve() in (output.resolve(),reports.resolve()) or output.resolve() == reports.resolve():
        raise ValueError('Les dossiers source, nettoyé et rapports doivent être distincts.')
    tables = {p.stem:pd.read_csv(p,dtype=str,keep_default_na=False,encoding='utf-8-sig') for p in sorted(source.glob('*.csv'))}
    required={'cooperatives','directory_listings','digital_audits','institutional_indicators','institutional_table_rows','prices','needs','statistics','quality_flags','quality_runs'}
    if required-tables.keys(): raise ValueError('CSV manquants: '+', '.join(sorted(required-tables.keys())))
    output.mkdir(parents=True,exist_ok=True); reports.mkdir(parents=True,exist_ok=True)
    profile=[]; issues=[]; out={k:v.copy() for k,v in tables.items()}
    def flag(table, rid, field, reason): issues.append(dict(table=table,record_id=rid,field=field,reason=reason))
    for n,d in tables.items():
        for col in d.columns:
            missing=int(d[col].str.strip().eq('').sum())
            profile.append(dict(table=n,column=col,rows=len(d),missing=missing,missing_pct=round(100*missing/max(1,len(d)),2),distinct_nonempty=int(d.loc[d[col].str.strip().ne(''),col].nunique())))
        if 'id' in d:
            for rid in d.loc[d.id.duplicated(False),'id'].unique(): flag(n,rid,'id','identifiant répété; aucune suppression automatique')
    c=out['cooperatives']; l=tables['directory_listings']; ids=set(c.id)
    byid=defaultdict(list)
    for r in l.to_dict('records'):
        if r['cooperative_id'] in ids: byid[r['cooperative_id']].append(r)
        elif r['cooperative_id']: flag('directory_listings',r['id'],'cooperative_id','référence sans fiche')
    aud=tables['digital_audits']; by_audit=defaultdict(list)
    for r in aud.to_dict('records'):
        if r['cooperative_id'] not in ids: flag('digital_audits',r['id'],'cooperative_id','référence sans fiche')
        else: by_audit[r['cooperative_id']].append(r['status'])
    records=[]
    for r in c.to_dict('records'):
        ev=[]; city=PROVINCES.get(key(r['city']))
        if city: ev.append((city,'ville déclarée'))
        for x in byid[r['id']]:
            p=PROVINCES.get(key(x['province']))
            if p: ev.append((p,'annuaire:'+x['id']))
        m=re.search(r'\bProvince\s*:\s*([^;\n]+)',r['description'],re.I)
        if m:
            p=PROVINCES.get(key(m.group(1)))
            if p: ev.append((p,'description: province explicite'))
        provinces=sorted(set(p for p,_ in ev))
        province=provinces[0] if len(provinces)==1 else ''
        geo='province_candidate' if province else 'conflit_province' if len(provinces)>1 else 'province_inconnue'
        if not province: flag('cooperatives',r['id'],'province',geo)
        sector=SECTORS.get(key(r['sector']),r['sector'].strip())
        if not sector: flag('cooperatives',r['id'],'sector','secteur inconnu')
        status=sorted(set(by_audit[r['id']]))
        records.append(dict(**r,name_normalized=namekey(r['name']),province_normalized=province,province_evidence=jsonstr(ev),geography_status=geo,sector_normalized=sector,identity_status='identite_non_confirmee',digital_status=status[0] if len(status)==1 else 'audit_absent' if not status else 'audit_conflit'))
    out['cooperatives']=pd.DataFrame(records)
    pairs=[]
    for a,b in combinations(records,2):
        x,y=a['name_normalized'],b['name_normalized']
        if not x or not y: continue
        pa,pb=a['province_normalized'],b['province_normalized']
        same=bool(pa and pa==pb); conflict=bool(pa and pb and pa!=pb)
        score=SequenceMatcher(None,x,y,autojunk=False).ratio() if x!=y and not conflict and len(x)>=8 and len(y)>=8 else float(x==y)
        if x==y or (same and score>=.90) or (not conflict and score>=.96):
            pairs.append(dict(id_a=a['id'],id_b=b['id'],name_a=a['name'],name_b=b['name'],province_a=pa,province_b=pb,similarity=round(score,4),reason='nom_normalise_identique' if x==y else 'nom_proche',province_status='conflit' if conflict else 'accord' if same else 'inconnue',decision='verification_manuelle'))
    paircols=['id_a','id_b','name_a','name_b','province_a','province_b','similarity','reason','province_status','decision']
    pd.DataFrame(pairs,columns=paircols).to_csv(reports/'duplicate_candidates.csv',index=False,encoding='utf-8-sig')
    # Consolidate facts, not entities. Keep original source IDs and all URLs.
    indicators=tables['institutional_indicators']; groups=defaultdict(list)
    for r in indicators.to_dict('records'):
        try:
            value=Decimal(r['value']); assert value.is_finite(); v=format(value.normalize(),'f')
        except (InvalidOperation,AssertionError): v=r['value'];flag('institutional_indicators',r['id'],'value','valeur non numérique')
        groups[tuple(r[k] for k in ('institution','indicator','scope','reference_period','unit'))].append((v,r))
    facts=[]
    for k,rs in groups.items():
        vals=sorted(set(v for v,_ in rs)); conflict=len(vals)>1
        for v in vals:
            subset=[r for vv,r in rs if vv==v]; facts.append(dict(zip(('institution','indicator','scope','reference_period','unit'),k),value=v,source_ids=jsonstr(sorted(r['id'] for r in subset)),source_urls=jsonstr(sorted(set(r['source_url'] for r in subset))),evidence=jsonstr(sorted(set(r['evidence'] for r in subset))),review_status='conflit_a_verifier' if conflict else 'valeur_source_a_valider',source_record_count=len(subset)))
    out['indicator_facts']=pd.DataFrame(facts)
    prices=out['prices']; classes=[]
    for r in prices.to_dict('records'):
        s=key(r['evidence']); status='tarif_candidat_a_verifier'
        if 'banque de projets' in key(r['competitor']): status='investissement_non_tarif'
        elif ('paiement unique' in s and r['billing_period']=='annual') or ('+' in r['evidence'] and r['billing_period']=='monthly'): status='periodicite_ambigue'
        elif 'agence traditionnelle' in s: status='comparaison_non_offre'
        elif r['billing_period']=='unknown': status='periodicite_inconnue'
        classes.append(status)
    prices['analysis_status']=classes
    needs=out['needs'];needs['analysis_status']=['ia_exclue' if x=='ai' else 'indice_documentaire_non_enquete' for x in needs.method]
    stats=out['statistics'];stats['reference_period_status']='periode_non_renseignee'; checks=[]
    for dim,group in stats.groupby('dimension'):
        total=group[group.label.str.upper()=='TOTAL']; part=group[group.label.str.upper()!='TOTAL']
        for field in ('cooperatives','members','women_cooperatives','women_members'):
            a=pd.to_numeric(part[field],errors='coerce'); b=pd.to_numeric(total[field],errors='coerce'); ok=len(b)==1 and a.notna().all() and b.notna().all() and a.sum()==b.iloc[0]
            checks.append(dict(dimension=dim,field=field,component_sum=int(a.sum()),reported_total=int(b.iloc[0]) if len(b)==1 and b.notna().all() else None,consistent=bool(ok)))
    tab=out['institutional_table_rows']; relevance=[]; scope=[]
    for r in tab.to_dict('records'):
        t=key(r['title']); inst=r['institution']; category='table_institutionnelle_a_interpreter'
        if inst=='onssa': category='autorisation_sanitaire_candidate'
        elif 'construction' in t: category='contexte_couts_construction'
        elif any(w in t for w in ('loyers','cautions','honoraires')): category='contexte_immobilier'
        elif 'pauvrete' in t: category='contexte_pauvrete'
        elif inst=='hcp' and 'annuaire' in t: category='statistiques_annuaire_a_interpreter'
        try:
            if not isinstance(json.loads(r['row_json']),list): raise ValueError()
        except (ValueError,TypeError): flag('institutional_table_rows',r['id'],'row_json','structure JSON invalide')
        relevance.append(category);scope.append('Oriental (titre)' if 'oriental' in t else 'périmètre à vérifier' if inst=='hcp' else r['scope'])
    tab['analysis_category']=relevance;tab['scope_candidate']=scope
    # Historical flags stay intact; separate latest run, do not claim resolution.
    runs=tables['quality_runs'].sort_values(['collected_at','id']); latest=runs.iloc[-1]['id'] if len(runs) else ''
    out['quality_flags_latest']=tables['quality_flags'][tables['quality_flags'].run_id==latest].copy()
    for n,d in out.items():d.to_csv(output/(n+'.csv'),index=False,encoding='utf-8-sig')
    pd.DataFrame(profile).to_csv(reports/'column_profile.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(issues,columns=['table','record_id','field','reason']).to_csv(reports/'preprocessing_flags.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(checks).to_csv(reports/'statistics_checks.csv',index=False,encoding='utf-8-sig')
    summary={'input_counts':{k:len(v) for k,v in tables.items()},'output_counts':{k:len(v) for k,v in out.items()},'province_candidates':int(out['cooperatives'].province_normalized.ne('').sum()),'province_status':out['cooperatives'].geography_status.value_counts().to_dict(),'sector_known':int(out['cooperatives'].sector_normalized.ne('').sum()),'duplicate_candidate_pairs':len(pairs),'records_in_duplicate_candidates':len({p[k] for p in pairs for k in ('id_a','id_b')}),'digital_status':out['cooperatives'].digital_status.value_counts().to_dict(),'price_status':prices.analysis_status.value_counts().to_dict(),'needs_status':needs.analysis_status.value_counts().to_dict(),'institutional_categories':tab.analysis_category.value_counts().to_dict(),'statistics_checks_passed':sum(x['consistent'] for x in checks),'statistics_checks_total':len(checks),'latest_quality_run':latest,'preprocessing_flags':len(issues),'limitations':['No automatic identity merges or geographic verification.','Institutional rows and prices remain candidates, not validated facts.','Source files and database unchanged; dashboard integration pending.']}
    (reports/'preprocessing_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,default=int),encoding='utf-8');return summary


def main():
    p=argparse.ArgumentParser();p.add_argument('--source',default='data/processed');p.add_argument('--output',default='data/cleaned');p.add_argument('--reports',default='data/quality_reports');a=p.parse_args();s=run(a.source,a.output,a.reports);print(json.dumps(s,ensure_ascii=False,indent=2,default=int))

if __name__=='__main__':main()
