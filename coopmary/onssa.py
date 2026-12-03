"""Extract traceable cooperative establishments from ONSSA authorisation tables."""
import io, re, json, logging
from .core import norm, fold, uid, provenance
from .quality import CITY_PROVINCE

PROVINCE_ALIASES = {**CITY_PROVINCE, 'oujda angad':'Oujda-Angad', 'jerrada':'Jerada', 'taourirte':'Taourirt'}
AUTH = re.compile(r'[A-Z0-9]+(?:\.[A-Z0-9]+){2,5}', re.I)
DATE = re.compile(r'\d{1,2}/\d{1,2}/\d{4}')


def onssa_rows(table):
    for row in table:
        if len(row)!=9: continue
        cells=[norm(x) for x in row]
        region,service=cells[:2]
        if fold(region).replace('’',"'") not in ("l'oriental",'oriental'): continue
        # Actual Sept 2026 schema: region, service, province, establishment,
        # address, activity, authorisation number, date, type.
        if AUTH.fullmatch(cells[6]) and DATE.fullmatch(cells[7]):
            _,_,province_raw,name,address,activity,auth,date,kind=cells
            province=PROVINCE_ALIASES.get(re.sub(r'\s*-\s*','-',fold(province_raw)),'')
            status=''
        # Older layout supported only if its number and date positions match.
        elif AUTH.fullmatch(cells[5]) and DATE.fullmatch(cells[6]):
            _,_,name,address,activity,auth,date,kind,status=cells
            province=''
            match=re.search(r'\bprovince\s+(?:de\s+|d[’\'])?([\w-]+)',fold(address))
            if not match: match=re.search(r'([\w-]+)\s*$',fold(address))
            if match: province=PROVINCE_ALIASES.get(match[1],'')
            province_raw=province
        else: continue
        if not re.match(r'^(?:cooperative|تعاونية)\b',fold(name)) or len(name)<13: continue
        yield dict(name=name,province=province,province_raw=province_raw,city='',address=address,product=activity,sector='',auth=auth,date=date,kind=kind,status=status,region=region,service=service)


def _save_candidate(store,r,url,page):
    # Preserve distinct locations and source rows; no automatic cross-source merge.
    # Addresses that differ may still represent the same cooperative; flag for review.
    key=uid('onssa',r['name'],r['province'] or r['province_raw'],r['address'])
    listing_id=uid('onssa_candidate',key)
    page_url=url+'#page='+str(page)
    prov=provenance(page_url,'onssa_table')
    # Do not overwrite business details previously entered for this candidate.
    prior=next((x for x in store.rows('cooperatives') if x['id']==key),None)
    if prior is None:
        store.put('cooperatives',key,dict(name=r['name'],city='',region="L'Oriental",sector='',description='Province : '+r['province']+' ; Adresse ONSSA : '+r['address'],profile_url=page_url,website_url='',contact_status='not_collected',**prov))
    prior_listing=next((x for x in store.rows('directory_listings') if x['id']==listing_id),None)
    if prior_listing is None:
        store.put('directory_listings',listing_id,dict(institution='onssa',name=r['name'],city='',province=r['province'],region="L'Oriental",sector='',product=r['product'],profile_url=page_url,cooperative_id=key,review_status='etablissement_onssa_identite_a_verifier',**prov))
    return key


def parse_onssa(store,content,url,title):
    import pdfplumber
    count=0; candidates=set(); seen=set()
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for i,page in enumerate(pdf.pages[:500],1):
            text=fold(page.extract_text() or '')
            if 'oriental' not in text or not ('cooperative' in text or 'تعاونية' in text): continue
            for table in page.extract_tables():
                for r in onssa_rows(table):
                    payload=json.dumps(r,ensure_ascii=False,sort_keys=True)
                    row_id=uid('onssa',url,r['auth'],payload)
                    if row_id in seen: continue
                    seen.add(row_id)
                    store.put('institutional_table_rows',row_id,dict(institution='onssa',title=title,scope='Oriental',sheet='PDF page '+str(i),row_number='',row_json=payload,review_status='autorisation_historique_a_verifier',**provenance(url+'#page='+str(i),'institutional_tabular')))
                    candidates.add(_save_candidate(store,r,url,i)); count+=1
        if len(pdf.pages)>500: store.issue('institutional_onssa',url,'PDF partiel : limite 500 pages')
    logging.getLogger(__name__).info('ONSSA : %s lignes sanitaires, %s candidats nom/province/adresse (identités à vérifier)',count,len(candidates))
    return count
