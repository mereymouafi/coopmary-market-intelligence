import csv, json, logging, os, re
from urllib.parse import urlsplit, parse_qs, urlencode, urlunsplit
import requests
from .core import ROOT, uid, canonical, fold, now, provenance, main_text
from .parsers import profile_links, next_page, parse_profile, audit, extract_needs, parse_competitor, parse_stats
from .enrichment import enrich
LOG=logging.getLogger('coopmary')

def set_page(url,page):
    p=urlsplit(url); q=parse_qs(p.query); q['page']=[str(page)]; return urlunsplit((p.scheme,p.netloc,p.path,urlencode(q,doseq=True),''))

def collect_coops(store,fetch,config,max_profiles,resume=False):
    start=config['url']; seen=set(); page=start; done=0
    existing={r['id'] for r in store.rows('cooperatives') if r['method']=='live'} if resume else set()
    pages_seen=set()
    for i in range(1,config['page_limit']+1):
        if not page or done>=max_profiles: break
        if canonical(page) in pages_seen: page=None; break
        pages_seen.add(canonical(page))
        try: html,actual=fetch.get(page); links=profile_links(html,actual)
        except Exception as e: store.issue('cooperatives',page,e); break
        new={k:v for k,v in links.items() if k not in seen}
        if not new:
            if i==1: store.issue('cooperatives',page,'Aucun lien de fiche; vérifier HTML/JS et autorisations')
            page=None; break
        LOG.info('Page %s: %s fiches nouvelles',i,len(new)); seen.update(new)
        for profile,name in new.items():
            if done>=max_profiles: break
            if uid(canonical(profile)) in existing: continue
            done+=1
            try:
                body,url=fetch.get(profile); row=parse_profile(body,url)
                if not row['region'] or fold(row['region']) not in ("l'oriental",'oriental','orient'):
                    store.issue('cooperatives',profile,'Région absente ou différente du périmètre; fiche à vérifier'); continue
                store.put('cooperatives',uid(canonical(profile)),{**row,**provenance(url)})
            except Exception as e: store.issue('cooperatives',profile,e)
        # Explicit links preferred; known page parameter is bounded, stops on repeat.
        page=next_page(html,actual) or set_page(start,i+1)
    if page and (done>=max_profiles or len(pages_seen)>=config['page_limit']): store.issue('cooperatives',start,'Couverture partielle : limite de collecte atteinte')
    LOG.info('Fiches visitées: %s. Annuaire partiel; aucun objectif de couverture garantie.',done)

def collect_stats(store,fetch,sources):
    for url in sources:
        try:
            body,actual=fetch.get(url); rows=parse_stats(body)
            if not rows: raise ValueError('Tableaux non détectés; vérifier le HTML')
            from .quality import stats_errors
            errors=stats_errors(rows)
            if errors: raise ValueError('Tableau ODCO incohérent : '+'; '.join(errors))
            for row in rows: store.put('statistics',uid(row['dimension'],row['label']),{**row,**provenance(actual)})
        except Exception as e: store.issue('statistics',url,e)

def verified_urls():
    path=ROOT/'data/inputs/verified_websites.csv'
    with path.open(encoding='utf-8-sig') as f:
        return {r['cooperative_id']:r['website_url'] for r in csv.DictReader(f) if r.get('verified','').lower()=='yes' and r.get('website_url') and r.get('cooperative_id')}

def discover(store, limit=20):
    """Find candidate links; never promote them to verified official websites."""
    from tavily import TavilyClient
    from urllib.parse import unquote
    import time
    key = os.getenv('TAVILY_API_KEY')
    if not key:
        raise ValueError('TAVILY_API_KEY is missing')
    client = TavilyClient(api_key=key)
    directories = ('topcoopservice.com', 'maghrebproducts.com', 'coopmarketplace.ma', 'annuaire-gratuit.ma', 'kerix.net', 'telecontact.ma', 'coopmaroc.com')
    blocked = ('wikipedia.org', 'scribd.com', 'dokumen.pub', 'meteo33.fr', 'hespress.com', 'yabiladi.com', 'linkedin.com')
    generic = set('cooperative cooperatives coop agricole agricoles agriculture maroc morocco des de du la le les et el al تعاونية التعاونية الفلاحية المغرب'.split())
    def tokens(value):
        return set(re.findall(r'[^\W_]+', fold(value)))
    def on_domain(host, domains):
        return any(host == d or host.endswith('.' + d) for d in domains)
    def classify(url):
        p = urlsplit(url)
        host = (p.hostname or '').lower()
        path = p.path.lower().strip('/')
        if p.scheme not in ('http', 'https') or not host or p.username or p.password:
            return None
        if on_domain(host, blocked) or path.endswith(('.pdf', '.docx', '.xlsx')):
            return None
        if on_domain(host, ('facebook.com', 'instagram.com')):
            parts = path.split('/')
            if not path or any(x in parts for x in ('reel','reels','posts','videos','groups','watch','p','stories','share','photos')):
                return None
            return 'social_profile'
        if on_domain(host, directories):
            return 'directory_listing' if path else None
        if host.endswith('.gov.ma') or host.endswith('.ac.ma'):
            return None
        return 'possible_website'
    accepted = 0
    requests_made = 0
    attempts={r['cooperative_id']:r for r in store.rows('discovery_attempts')}
    eligible=[r for r in store.rows('cooperatives') if r.get('method') not in ('synthetic_fixture','demo','fixture')]
    eligible.sort(key=lambda r: (attempts.get(r['id'],{}).get('collected_at') or '',r['id']))
    for row in eligible[:limit]:
        name = row['name']; city = row.get('city') or ''
        distinct = tokens(name) - generic
        city_tokens = tokens(city)
        if not distinct:
            LOG.info('Skipped ambiguous name: %s', name)
            store.put('discovery_attempts',row['id'],dict(cooperative_id=row['id'],name=name,status='nom_ambigu',**provenance(row['profile_url'],'tavily_targeted')))
            continue
        queries = [
            (f'"{name}" {city} Maroc site officiel', {'exclude_domains': list(directories + blocked + ('facebook.com','instagram.com'))}),
            (f'"{name}" {city} Maroc', {'include_domains': ['facebook.com']}),
            (f'"{name}" {city} Maroc', {'include_domains': ['instagram.com']}),
            (f'"{name}" {city} Maroc', {'include_domains': list(directories[:-1])}),
        ]
        for query, options in queries:
            try:
                requests_made += 1
                response = client.search(query=query, search_depth='basic', auto_parameters=False,
                    max_results=5, include_answer=False, include_raw_content=False, **options)
                for hit in response.get('results', []):
                    url = hit.get('url') or ''
                    kind = classify(url)
                    if not kind:
                        continue
                    title = hit.get('title') or ''
                    identity_tokens = tokens(title + ' ' + unquote(url))
                    evidence_tokens = identity_tokens | tokens(hit.get('content') or '')
                    # Require distinctive name evidence in the title/URL, not merely in the snippet.
                    if not distinct.issubset(identity_tokens):
                        continue
                    city_match = bool(city_tokens) and city_tokens.issubset(evidence_tokens)
                    # A single-word name can match unrelated businesses; require context.
                    if len(distinct) == 1 and not city_match:
                        continue
                    status = kind + ('_review_city_match' if city_match else '_review_city_unknown')
                    store.put('website_candidates', uid(row['id'], canonical(url)), dict(
                        cooperative_id=row['id'], name=name, candidate_url=url, title=title,
                        review_status=status, **provenance(url, 'tavily_targeted')))
                    accepted += 1
                time.sleep(1.2)
            except Exception as e:
                store.issue('discover', row['profile_url'], type(e).__name__)
                LOG.warning('Discovery stopped to avoid repeated API errors or credit usage.')
                return
        store.put('discovery_attempts',row['id'],dict(cooperative_id=row['id'],name=name,status='recherche_terminee_non_verifiee',**provenance(row['profile_url'],'tavily_targeted')))
        LOG.info('Discovery checked: %s', name)
    LOG.info('Tavily requests: %s | Candidate matches: %s (not verified)', requests_made, accepted)

def digital(store,fetch,limit=None,resume=False):
    verified=verified_urls()
    previous={r['cooperative_id']:r for r in store.rows('digital_audits')} if resume else {}
    attempted=0
    for row in store.rows('cooperatives'):
        if row['method']=='synthetic_fixture': continue
        if limit is not None and attempted>=limit: break
        website=verified.get(row['id']) or row.get('website_url')
        old=previous.get(row['id'],{})
        if old.get('status')=='audited_homepage' and old.get('website_url')==website: continue
        attempted+=1
        base=dict(cooperative_id=row['id'],name=row['name'],website_url=website,**provenance(website or row['profile_url']))
        if not website:
            store.put('digital_audits',row['id'],{**base,'status':'unknown_no_verified_website'}); continue
        try:
            body,url=fetch.get(website); store.put('digital_audits',row['id'],{**base,**provenance(url),**audit(body,url)})
        except Exception as e:
            store.put('digital_audits',row['id'],{**base,'status':'fetch_failed_or_blocked'}); store.issue('digital',website,e)

def needs(store,fetch,sources,use_ai=False):
    for src in sources:
        try:
            body,url=fetch.get(src['url']); content=main_text(body)
            results=extract_needs(content)
            # Optional AI only on public institutional/academic text approved by user.
            if use_ai and not src.get('ai_allowed',False):
                LOG.info('IA ignorée : source non approuvée (%s)',url)
            if use_ai and src.get('ai_allowed',False):
                try: results+=enrich(content)
                except Exception as e: store.issue('ai',url,type(e).__name__)
            if not results: store.issue('needs',url,'Aucune mention candidate détectée; contrôle manuel recommandé')
            unique={}
            for row in results: unique.setdefault((row['category'],row['evidence']),row)
            for row in unique.values():
                store.put('needs',uid(url,row['category'],row['evidence']),{**row,'scope':src['scope'],'publication_year':src.get('year'),'source_name':src['name'],**provenance(url,'ai' if row['review_status']=='candidate_ai' else 'rule_based')})
        except Exception as e: store.issue('needs',src['url'],e)

def competitors(store,fetch,sources):
    for src in sources:
        try:
            body,url=fetch.get(src['url']); services,prices=parse_competitor(body)
            if not services and not prices: store.issue('competitors',url,'Aucun service ou tarif détecté; contrôle manuel recommandé')
            store.put('competitors',uid(src['name']),dict(name=src['name'],kind=src['kind'],scope=src['scope'],services=services,**provenance(url)))
            for row in prices: store.put('prices',uid(src['name'],row['offer'],row['amount'],row['evidence']),dict(competitor=src['name'],**row,**provenance(url)))
        except Exception as e: store.issue('competitors',src['url'],e)
