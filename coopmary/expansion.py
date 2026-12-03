"""Additional Oriental directories: source listings and conservative matching."""
import re, os, logging
from datetime import datetime, timezone, timedelta
from urllib.parse import urljoin,urlsplit,urlunsplit,unquote,parse_qsl,urlencode
from .core import canonical, fold, norm, soup, uid, provenance, main_text
from .institutions import config
PROVINCES=('Oujda-Angad','Berkane','Nador','Taourirt','Jerada','Guercif','Figuig','Driouch')

def clean_name(name):
    return re.sub(r'[^\w]+',' ',re.sub(r'^(?:cooperative|تعاونية)\s*[:\-]?\s*','',fold(name))).strip()

def register(store,source,row):
    url=row['profile_url']; evidence_url=row.get('source_url') or url; name=row['name']; city=row.get('city') or ''; province=row.get('province') or ''
    listing_id=uid(source,canonical(url),name)
    prior=next((r for r in store.rows('directory_listings') if r['id']==listing_id),None)
    # A source URL already recorded is stable; cross-source exact name+city is only a candidate match.
    # Keep observations separate to avoid erasing original directory provenance.
    existing=store.rows('cooperatives')
    same=[r for r in existing if canonical(r.get('profile_url') or '')==canonical(url) and clean_name(r.get('name'))==clean_name(name)]
    possible=[r for r in existing if clean_name(r.get('name'))==clean_name(name) and r.get('city') and city and fold(r['city'])==fold(city)]
    if prior and prior.get('cooperative_id'): cid=prior['cooperative_id']; status=prior['review_status']
    elif same: cid=same[0]['id']; status='meme_fiche'
    else:
        cid=uid(canonical(url),name); status='rapprochement_nom_ville_a_verifier' if possible else 'fiche_annuaire_a_verifier'
        store.put('cooperatives',cid,dict(name=name,city=city,region="L'Oriental",sector=row.get('sector') or '',description=('Province : '+province+' ; ' if province else '')+(row.get('product') or ''),profile_url=url,website_url='',contact_status='not_collected',**provenance(evidence_url,'directory_live')))
    store.put('directory_listings',listing_id,dict(institution=source,name=name,city=city,province=province,region="L'Oriental",sector=row.get('sector') or '',product=row.get('product') or '',profile_url=url,cooperative_id=cid,review_status=status,**provenance(evidence_url,'directory_live')))

def request_url(base, href):
    # Preserve the original path (including its trailing slash and escaping).
    p=urlsplit(urljoin(base,href))
    return urlunsplit((p.scheme,p.netloc,p.path,p.query,''))


def listing_page_url(base, href):
    """Use the public HTML list, not the map presentation, for pagination."""
    p=urlsplit(request_url(base,href))
    q=parse_qsl(p.query,keep_blank_values=True)
    if not any(k=='view' and v.lower()=='map' for k,v in q):
        return request_url(base,href)
    q=[(k,v) for k,v in q if not (k=='view' and v.lower()=='map')]
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(q),''))


def top_links(body,url):
    out={}; identities=set()
    for a in soup(body).select('a[href]'):
        u=request_url(url,a['href']); name=norm(a.get_text(' ',strip=True))
        if urlsplit(u).scheme in ('http','https') and urlsplit(u).hostname==urlsplit(url).hostname and re.fullmatch(r'/index.php/directory/[^/]+/?',urlsplit(u).path) and (a.find_parent(['h2','h3','h4']) or a.find(['h2','h3','h4'])) and name:
            key=canonical(u)
            if key not in identities:
                identities.add(key); out[u]=name
    return out


def retain_missing_profile(store,profile,name,index_url,status="fiche_indisponible_404_a_verifier"):
    """A visible listing is evidence of a candidate, not a verified profile."""
    key=uid('topcoop',canonical(profile),name)
    prior=next((r for r in store.rows('directory_listings') if r['id']==key),None)
    # A missing detail page must not erase a previously collected profile.
    if prior and (prior.get('cooperative_id') or (prior.get('review_status')=='fiche_indisponible_404_a_verifier' and status!='fiche_indisponible_404_a_verifier')): return
    store.put('directory_listings',key,dict(institution='topcoop',name=name,city='',province='',region="L'Oriental",sector='',product='',profile_url=profile,cooperative_id=None,review_status=status,**provenance(index_url,'directory_live')))


def top_profile(body,url,name):
    s=soup(body); content=main_text(body)
    # A directory's regional index establishes source scope; city only if explicitly stated.
    match=re.search(r'(?:basée? à|située? à|based in)\s+([^.,;\n]+)',content,re.I)
    city=norm(match.group(1))[:100] if match else ''
    province=next((p for p in PROVINCES if fold(p) in fold(city)), '')
    sector=''
    for a in s.select('a[href]'):
        if re.search(r'/single-category/',a['href']) and a.get_text(' ',strip=True):
            sector=norm(a.get_text(' ',strip=True))[:120]; break
    return dict(name=name,city=city,province=province,sector=sector,profile_url=url)

def _request_identity(url):
    # Compare the actual request path, not a canonical URL that drops the slash.
    return re.sub(r'%[0-9a-fA-F]{2}',lambda m:m.group(0).upper(),request_url(url,url))


def _recent_404s(store,days):
    if days<=0: return set()
    cutoff=datetime.now(timezone.utc)-timedelta(days=days)
    out=set()
    for r in store.rows('issues'):
        if r.get('pipeline')!='topcoop' or not str(r.get('error','')).startswith('RuntimeError: HTTP 404;'): continue
        try:
            stamp=datetime.fromisoformat(str(r.get('collected_at','')).replace('Z','+00:00'))
            if stamp.tzinfo is None: stamp=stamp.replace(tzinfo=timezone.utc)
            if stamp>=cutoff: out.add(_request_identity(r['source_url']))
        except (ValueError,TypeError,KeyError): continue
    return out


def topcoop(store,fetch,src):
    log=logging.getLogger('coopmary')
    listing_only=src.get('listing_only',False) or os.getenv('TOPCOOP_LISTINGS_ONLY','').lower() in ('1','true','yes','on')
    blocked=_recent_404s(store,max(0,int(src.get('retry_404_days',30))))
    skipped=0; candidates=0; detailed=0
    start=listing_page_url(src['url'],src['url']); pending=[start]; seen_pages=set(); seen_profiles=set()
    while pending and len(seen_pages)<src.get('max_pages',20):
        url=pending.pop(0); page_key=canonical(url)
        if page_key in seen_pages: continue
        seen_pages.add(page_key)
        try:
            body,actual=fetch.get(url); profiles=top_links(body,actual)
            if not profiles: raise ValueError('Aucune fiche détectée; structure ou accès à vérifier')
            for p,name in profiles.items():
                key=canonical(p)
                if key in seen_profiles: continue
                seen_profiles.add(key)
                if _request_identity(p) in blocked:
                    retain_missing_profile(store,p,name,actual)
                    skipped+=1; candidates+=1
                    continue
                if listing_only:
                    retain_missing_profile(store,p,name,actual,'fiche_annuaire_seul_a_verifier')
                    candidates+=1
                    continue
                try:
                    content,profile=fetch.get(p)
                    row=top_profile(content,p,name); row['source_url']=profile
                    register(store,'topcoop',row)
                    detailed+=1
                except Exception as e:
                    store.issue('topcoop',p,type(e).__name__+': '+str(e)[:150])
                    if isinstance(e,RuntimeError) and str(e).startswith('HTTP 404;'):
                        blocked.add(_request_identity(p))
                        retain_missing_profile(store,p,name,actual)
                    else:
                        retain_missing_profile(store,p,name,actual,'fiche_detail_non_collectee_a_verifier')
                    candidates+=1
            for a in soup(body).select('a[href]'):
                u=listing_page_url(actual,a['href']); key=canonical(u)
                if urlsplit(u).scheme in ('http','https') and urlsplit(u).hostname==urlsplit(start).hostname and re.fullmatch(r'/index.php/single-location/oriental/page/\d+/?',urlsplit(u).path) and key not in seen_pages and key not in {canonical(x) for x in pending}: pending.append(u)
        except Exception as e: store.issue('topcoop',url,type(e).__name__+': '+str(e)[:150])
    if pending: store.issue('topcoop',start,'Pagination partielle : limite configurée')
    log.info('TopCoop : %s pages, %s liens repérés, %s détails collectés, %s observations candidates, %s liens 404 récents non retentés',len(seen_pages),len(seen_profiles),detailed,candidates,skipped)

def terroir_rows(body,url):
    s=soup(body); lines=s.get_text('\n',strip=True).splitlines()
    anchors={clean_name(a.get_text(' ',strip=True)):urljoin(url,a['href']) for a in s.select('a[href]') if re.match(r'^coopérative\b',norm(a.get_text(' ',strip=True)),re.I)}
    # Exclude GIE (different legal form). The index explicitly labels province and product.
    for i,line in enumerate(lines):
        m=re.match(r'^coopérative\s*[:–-]?\s*(.+)$',norm(line),re.I)
        if not m: continue
        name='Coopérative '+m[1]; block=[]
        for l in lines[i+1:i+12]:
            if re.match(r'^(coopérative|GIE)\b',norm(l),re.I): break
            block.append(l)
        text='\n'.join(block)
        p=re.search(r'(?:Province|Préfecture)\s*:\s*([^\n]+)',text,re.I)
        product=re.search(r'Produit\s*:\s*([^\n]+)',text,re.I)
        if not p: continue
        province=norm(p[1]); province='Oujda-Angad' if fold(province)=='oujda' else province
        if fold(province) not in [fold(v) for v in PROVINCES]: continue
        profile=anchors.get(clean_name(name),url)
        if urlsplit(profile).hostname!=urlsplit(url).hostname: profile=url
        yield dict(name=name,province=province,city='',sector='',product=norm(product[1]) if product else '',profile_url=profile)

def collect_directories(store,fetch,key=None,max_coverage=False):
    for src in config()['directories']:
        if not src.get('enabled') or (key and src['key']!=key): continue
        if src['key']=='topcoop': topcoop(store,fetch,{**src,'max_pages':max(src.get('max_pages',20),250)} if max_coverage else src)
        elif src['key']=='coopmarketplace':
            from .marketplace import collect_marketplace
            collect_marketplace(store,fetch,src,max_coverage)
        elif src['key']=='terroir':
            try:
                body,url=fetch.get(src['url']); rows=list(terroir_rows(body,url))
                if not rows: raise ValueError('Aucune fiche structurée détectée')
                for row in rows: register(store,'terroir',row)
            except Exception as e: store.issue('terroir',src['url'],type(e).__name__+': '+str(e)[:150])
