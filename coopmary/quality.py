"""Deterministic analytics layer; raw records are never deleted or imputed."""
import json, re, math
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
import pandas as pd
from .core import fold, norm, uid, now, TABLES

MISSING={'','n/a','na','null','none','nan','non renseigne','non renseignee','non disponible','inconnu','-','—'}
EXCLUDED={'ai','synthetic_fixture','demo','fixture'}
PROVINCES=('Oujda-Angad','Berkane','Nador','Driouch','Taourirt','Jerada','Guercif','Figuig')
CITY_PROVINCE={fold(p):p for p in PROVINCES}|{'oujda':'Oujda-Angad','angad':'Oujda-Angad','ahfir':'Berkane','saidia':'Berkane','zaio':'Nador','selouane':'Nador','bni ansar':'Nador','beni ansar':'Nador','el aioun sidi mellouk':'Taourirt','bouarfa':'Figuig','ain beni mathar':'Jerada','midar':'Driouch'}
SECTORS={'agriculture':'Agriculture','agriculture et elevage':'Agriculture','artisanat':'Artisanat','tourisme':'Tourisme','peche maritime':'Pêche maritime','prestation de services':'Services','services':'Services','commerce de detail':'Commerce de détail','commercants detaillants':'Commerce de détail','denrees alimentaires':'Denrées alimentaires','plantes aromatiques et medicinales':'Plantes aromatiques et médicinales'}

def clean(v):
    if v is None or (not isinstance(v,(list,dict)) and pd.isna(v)): return ''
    v=norm(v)
    return '' if fold(v) in MISSING else v

def name_key(v):
    return re.sub(r'[^\w]+',' ',re.sub(r'^(?:cooperative|تعاونية)\s*[:\-]?\s*','',fold(clean(v)))).strip()

def url_key(v):
    p=urlsplit(clean(v)); return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip('/') or '/',p.query,'')) if p.scheme in ('http','https') and p.hostname else ''

def numeric(v):
    try:
        x=float(v); return x if math.isfinite(x) else None
    except (ValueError,TypeError): return None

COUNTS=('cooperatives','members','women_cooperatives','women_members')
def stats_errors(rows):
    """Check the two ODCO breakdowns independently, without summing both totals."""
    errors=[]; totals={}
    for dim in ('region','sector'):
        rr=[r for r in rows if r.get('dimension')==dim]
        if not rr: errors.append(dim+': tableau absent'); continue
        detail=[r for r in rr if fold(r.get('label'))!='total']; total=[r for r in rr if fold(r.get('label'))=='total']
        if len(total)!=1: errors.append(dim+': total absent ou multiple'); continue
        if dim=='region' and len(detail)!=12: errors.append('region: 12 lignes attendues')
        if len({fold(r.get('label')) for r in detail})!=len(detail): errors.append(dim+': libellés dupliqués')
        ok=True
        for r in rr:
            v=[numeric(r.get(k)) for k in COUNTS]
            if any(x is None or x<0 or not x.is_integer() for x in v): errors.append(dim+': effectif invalide'); ok=False; continue
            if v[2]>v[0] or v[3]>v[1]: errors.append(dim+': sous-total supérieur au total'); ok=False
        if ok:
            totals[dim]=[numeric(total[0][k]) for k in COUNTS]
            for k in COUNTS:
                if sum(numeric(r[k]) for r in detail)!=numeric(total[0][k]): errors.append(dim+': somme incohérente '+k)
    if len(totals)==2 and totals['region']!=totals['sector']: errors.append('Totaux région/secteur différents')
    return sorted(set(errors))

def curate(name, frame):
    """Returns cleaned rows and review flags. Only exact duplicate observations are suppressed."""
    df=frame.copy(); flags=[]
    def flag(row,reason,field='',severity='review'):
        flags.append(dict(table_name=name,record_id=str(row.get('id','')),field=field,reason=reason,severity=severity,source_url=clean(row.get('source_url')),method='quality_rule',collected_at=now()))
    keep=[]; seen=set(); groups=defaultdict(list)
    for r in df.to_dict('records'):
        if clean(r.get('method')) in EXCLUDED:
            flag(r,'IA ou démonstration exclue des analyses','method','excluded'); continue
        if name=='cooperatives':
            for k in ('name','city','region','sector','website_url','profile_url'):
                r[k]=clean(r.get(k));
                if not r[k]: flag(r,'Information non renseignée',k,'missing')
            if not r['name'] or not url_key(r['source_url']): flag(r,'Identité ou provenance absente','name','excluded'); continue
            if fold(r['region']) not in ('oriental',"l'oriental",'orient'):
                flag(r,'Périmètre Oriental non confirmé','region','excluded'); continue
            r['region']="L'Oriental"; r['city']=r['city'].strip(); r['sector']=SECTORS.get(fold(r['sector']),r['sector'])
            # ONSSA links point to a shared PDF, not an individual cooperative page.
            # Its deterministic name/province/address ID distinguishes locations.
            key=('onssa:'+str(r['id']),name_key(r['name'])) if r.get('method')=='onssa_table' else (url_key(r['profile_url']),name_key(r['name']))
            if key[0] and key in seen: flag(r,'Même fiche publique et même nom','profile_url','duplicate'); continue
            if key[0]: seen.add(key)
            if name_key(r['name']): groups[name_key(r['name'])].append(r)
        elif name=='prices':
            v=numeric(r.get('amount'))
            if v is None or v<=0 or clean(r.get('currency'))!='MAD': flag(r,'Montant ou devise invalide','amount','excluded'); continue
            e=clean(r.get('evidence')); period=clean(r.get('billing_period'))
            # If several amounts share the evidence, periodicity cannot be reliably attributed.
            from .parsers import PRICE
            if len(list(PRICE.finditer(e)))!=1:
                r['billing_period']='unknown'; flag(r,'Périodicité non attribuable avec certitude','billing_period')
            elif period not in ('monthly','annual','one_time','unknown'):
                r['billing_period']='unknown'
            key=(fold(r.get('competitor')),fold(r.get('offer')),v,r['billing_period'],fold(r.get('tax_status')),url_key(r.get('source_url')))
            if key in seen: flag(r,'Tarif identique dans la même source','amount','duplicate'); continue
            seen.add(key); flag(r,'Tarif candidat ; vérifier offre, périodicité et TVA','amount')
        elif name=='needs':
            if not clean(r.get('evidence')) or not url_key(r.get('source_url')): flag(r,'Preuve ou source absente','evidence','excluded'); continue
            key=(url_key(r.get('source_url')),fold(r.get('category')),fold(r.get('evidence')))
            if key in seen: flag(r,'Même passage et catégorie','evidence','duplicate'); continue
            seen.add(key)
            yr=numeric(r.get('publication_year'))
            if yr is None: flag(r,'Année non renseignée','publication_year','missing')
            elif yr<datetime.now(timezone.utc).year-5: flag(r,'Étude ancienne : ne pas assimiler aux besoins actuels','publication_year')
        elif name=='institutional_indicators':
            v=numeric(r.get('value')); unit=clean(r.get('unit')); period=clean(r.get('reference_period'))
            if v is None or v<0 or (unit=='%' and v>100) or not period or not url_key(r.get('source_url')):
                flag(r,'Valeur, unité, période ou source invalide','value','excluded'); continue
            if not clean(r.get('evidence')): flag(r,'Preuve absente','evidence','excluded'); continue
        keep.append(r)
    for group in groups.values():
        if len(group)>1:
            for r in group: flag(r,'Nom comparable dans plusieurs fiches : identité à confirmer (ville et registre)','name','possible_duplicate')
    result=pd.DataFrame(keep,columns=df.columns)
    if name=='statistics' and len(result):
        errs=stats_errors(result.to_dict('records'))
        for e in errs: flag({'id':'','source_url':result.iloc[0].get('source_url')},e,'cooperatives','excluded')
        if errs: result=result.iloc[:0]
    return result,flags

def province_for(row, listings):
    explicit={clean(r.get('province')) for r in listings if r.get('cooperative_id')==row.get('id') and clean(r.get('province')) in PROVINCES}
    city= CITY_PROVINCE.get(fold(clean(row.get('city'))))
    if city: explicit.add(city)
    return next(iter(explicit)) if len(explicit)==1 else ''

def run_quality(store):
    """Persist a reproducible run summary and flags; never modify the raw tables."""
    stamp=now(); run=uid('quality',stamp); counts={}; flags=[]
    for name in ('cooperatives','statistics','needs','prices','institutional_indicators'):
        raw=store.rows(name); curated,ff=curate(name,pd.DataFrame(raw,columns=['id',*TABLES[name]])); flags+=ff
        counts[name]={'raw':len(raw),'analytics':len(curated),'flags':len(ff)}
    for f in flags:
        store.put('quality_flags',uid(run,f['table_name'],f['record_id'],f['field'],f['reason']),dict(f,run_id=run))
    store.put('quality_runs',run,dict(summary_json=json.dumps(counts,ensure_ascii=False),collected_at=stamp,method='quality_rule'))
    return counts
