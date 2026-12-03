"""One bounded final recovery pass. No schema changes, deletion or identity merging."""
import io, json, logging, re
from urllib.parse import urlsplit
from .core import norm, fold, uid, provenance, soup, main_text
from .institutions import config, dtype, document, parse_pdf, add_evidence, extract_indicators, host_allowed, title_of, REGION
LOG=logging.getLogger('coopmary')
HCP_PRIORITY=[
 ('https://www.hcp.ma/region-oriental/docs/AHMesfichiers/ASR2024%20Version%20Finale.pdf','Annuaire statistique régional 2024'),
 ('https://www.hcp.ma/region-oriental/docs/AHMesfichiers/ASR2022.pdf','Annuaire statistique régional 2022'),
 ('https://www.hcp.ma/region-oriental/docs/AAIndicateursPauvrete/Oriental_Cartographie%20de%20la%20pauvrete%20multidimensionnelle%202014_2024.xls','Cartographie de la pauvreté multidimensionnelle 2014–2024'),
 ('https://www.hcp.ma/region-oriental/docs/ASR2020/ASR2021.pdf','Annuaire statistique régional 2021'),
 ('https://www.hcp.ma/region-oriental/docs/ASR2020/ASR2020.pdf','Annuaire statistique régional 2020'),
]
HCP_ROOT='https://www.hcp.ma/'

def extract_pdf_tables(store,src,url,title,raw,pages):
    """Retain raw candidate cells with provenance, never infer metric/unit."""
    import pdfplumber
    try:
        with pdfplumber.open(io.BytesIO(raw)) as pdf:
            count=0
            for number in pages[:24]:
                if number>len(pdf.pages): continue
                page=pdf.pages[number-1]
                try:
                    # Avoid expensive table detection on unusually complex pages.
                    if len(page.chars)>30000 or len(page.edges)>10000: continue
                    for table_no,table in enumerate(page.extract_tables()[:20],1):
                        sheet=f'PDF page {number} / tableau {table_no}'
                        for row_no,row in enumerate(table[:300],1):
                            values=[norm(v)[:500] for v in row[:80]]
                            if not any(values) or (src['scope']!='Oriental' and not REGION.search(fold(' '.join(values)))): continue
                            payload=json.dumps(values,ensure_ascii=False)
                            store.put('institutional_table_rows',uid(src['key'],url,sheet,row_no,payload),dict(institution=src['key'],title=title,scope=src['scope'],sheet=sheet,row_number=str(row_no),row_json=payload,review_status='ligne_source_a_interpreter',**provenance(url,'institutional_pdf_table_candidate')))
                            count+=1
                            if count>=3000: return count
                except Exception as exc:
                    store.issue('institutional_hcp',url,f'Tableaux PDF page {number}: {type(exc).__name__}; extraction partielle')
                finally: page.close()
            LOG.info('HCP tableaux PDF candidats: %s lignes, %s pages ciblées',count,len(pages))
            return count
    except Exception as exc:
        store.issue('institutional_hcp',url,f'Tableaux PDF: {type(exc).__name__}; texte conservé si disponible')
        return 0

def recovery_targets(store,limit=8):
    # Regional yearbooks are revisited once to try table extraction. Add only
    # failed national files with relevant known document labels; never guess URLs.
    results=[(url,title,'Oriental') for url,title in HCP_PRIORITY]
    seen={r[0] for r in results}
    failed={r['source_url'] for r in store.rows('issues') if r['pipeline']=='institutional_hcp' and any(x in (r['error'] or '') for x in ('Fichier non CSV','Archive non XLSX','Réponse trop volumineuse'))}
    for row in store.rows('institutional_documents'):
        url=row['source_url']; title=row['title'] or 'Document HCP'
        if row['institution']!='hcp' or url not in failed or url in seen or not host_allowed(url,HCP_ROOT) or dtype(url)=='Page HTML': continue
        if not re.search(r'cooperativ|artisanat|emploi|pauvrete|population|etablissements economiques|comptes regionaux',fold(title)): continue
        scope='Oriental' if '/region-oriental/' in urlsplit(url).path else 'Maroc'
        results.append((url,title,scope)); seen.add(url)
        if len(results)>=limit: break
    return results[:limit]

def final_collection(store,fetch):
    targets=recovery_targets(store)
    for url,title,scope in targets:
        src={'key':'hcp','url':HCP_ROOT,'scope':scope}
        try:
            LOG.info('Récupération ciblée HCP : %s',title)
            parse_pdf(store,fetch,src,url,title,page_limit=500,byte_limit=64_000_000,extract_tables=True)
        except Exception as exc:
            store.issue('institutional_hcp',url,type(exc).__name__+': '+str(exc)[:200])
    # A single official entry point per source, no deep crawl or repeated retries.
    for key in ('mtaess','finances','procurement'):
        sources=[s for s in config()['sources'] if s['key']==key and s.get('enabled',True)]
        if not sources: continue
        src=next((s for s in sources if 'programme-moazara' in s['url']),sources[0])
        url=src['url']
        try:
            body,actual=fetch.get(url)
            if not host_allowed(actual,url): raise ValueError('Redirection hors institution')
            title=title_of(body) or key
            document(store,src,actual,title,status='page_lue')
            extract_indicators(store,src,actual,main_text(body))
            for p in soup(body).select('p,li'):
                txt=norm(p.get_text(' ',strip=True))
                if 40<=len(txt)<=3000: add_evidence(store,src,actual,title,txt)
            LOG.info('%s : page officielle accessible; couverture limitée à cette page',key)
        except Exception as exc:
            store.issue('institutional_'+key,url,type(exc).__name__+': '+str(exc)[:200])
    LOG.info('Fin de la passe ciblée : %s fichiers HCP et 3 points d’accès institutionnels au maximum. Les sources inaccessibles restent documentées.',len(targets))
