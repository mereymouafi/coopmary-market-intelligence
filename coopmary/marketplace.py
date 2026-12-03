"""Collect public CoopMarketplace profiles; never infer Oriental from search results."""
import logging,re
from urllib.parse import urlsplit,urljoin,urlunsplit
from .core import soup,norm,fold
from .institutions import host_allowed
from .expansion import register,PROVINCES

LOG=logging.getLogger('coopmary')
PROFILE=re.compile(r'/cooperative/[^/]+/\d+/?$',re.I)
SECTOR=re.compile(r'/secteur/[^/]+/\d+/?$',re.I)

def public_links(body,url):
    for a in soup(body).select('a[href]'):
        u=urljoin(url,a['href']); p=urlsplit(u)
        if not host_allowed(u,url): continue
        u=urlunsplit((p.scheme,p.netloc,p.path,p.query,''))
        if PROFILE.fullmatch(p.path): yield 'profile',u
        elif SECTOR.fullmatch(p.path): yield 'catalog',u
        elif p.path.rstrip('/')=='/cooperatives' and p.query and (a.get('rel')==['next'] or re.search(r'(?:^|&)page=\d+(?:&|$)',p.query)):
            yield 'catalog',u

def parse_profile(body,url):
    s=soup(body)
    for tag in s.select('script,style,nav,footer,header,form,aside'): tag.decompose()
    h=s.find('h1')
    if not h: raise ValueError('Titre de fiche absent')
    name=norm(h.get_text(' ',strip=True))
    lines=[norm(x) for x in s.stripped_strings]
    # Read the labelled region and sector in the profile, not global filters/footer.
    try: start=lines.index(name)
    except ValueError: raise ValueError('Titre de fiche non localisé')
    head=' '.join(lines[start:start+18]); m=re.search(r'\bRégion\s*:?\s*(.*?)\s+Secteur\s*:?\s*(.*?)(?=\s+(?:Histoire de vie|Produits|Contact|Certificats)|$)',head,re.I)
    if not m: raise ValueError('Région ou secteur explicite absent')
    if fold(m[1]) not in ('oriental',"l'oriental",'region de l’oriental'): return None
    sector=norm(m[2])[:100]; city=''; province=''; address=''
    for i,line in enumerate(lines):
        if fold(line)=='adresse' and i+1<len(lines): address=lines[i+1]; break
    for p in PROVINCES:
        alias='oujda' if p=='Oujda-Angad' else p
        if re.search(r'\b'+re.escape(fold(alias))+r'\b',fold(address)):
            province=p; break
    # Do not turn a street address or province into a guessed city.
    if fold(address) in [fold(p) for p in PROVINCES]+['oujda']: city=address
    return dict(name=name,city=city,province=province,sector=sector,product='',profile_url=url)

def collect_marketplace(store,fetch,src,max_coverage=False):
    base=src['url']; catalogs=[base]; profiles=list(src.get('verified_profiles',[])); seen=set(); seen_profiles=set(); catalog_count=0; saved=0; outside=0; discovered=0
    # Follow actual links, never enumerate guessed IDs or undocumented endpoints.
    cap=80 if max_coverage else 20; profile_cap=1500 if max_coverage else 120
    while catalogs and catalog_count<cap:
        u=catalogs.pop(0)
        if u in seen: continue
        seen.add(u); catalog_count+=1
        try:
            body,actual=fetch.get(u)
            if not host_allowed(actual,base): raise ValueError('Redirection hors catalogue')
            for kind,v in public_links(body,actual):
                if kind=='profile': profiles.append(v); discovered+=1
                elif v not in seen and v not in catalogs: catalogs.append(v)
        except Exception as e: store.issue('coopmarketplace',u,type(e).__name__+': '+str(e)[:180])
    if not discovered: store.issue('coopmarketplace',base,'Catalogue dynamique ou liens HTML absents : couverture partielle; profils publics connus seulement')
    for u in profiles:
        if not host_allowed(u,base) or not PROFILE.fullmatch(urlsplit(u).path): continue
        # ID is stable across www aliases and locale variants; only public French URL paths accepted.
        key=urlsplit(u).path.rstrip('/').split('/')[-1]
        if key in seen_profiles: continue
        if len(seen_profiles)>=profile_cap:
            store.issue('coopmarketplace',base,'Limite de profils atteinte; couverture partielle'); break
        seen_profiles.add(key)
        try:
            body,actual=fetch.get(u)
            if not host_allowed(actual,base) or not PROFILE.fullmatch(urlsplit(actual).path): raise ValueError('Redirection hors fiche publique')
            row=parse_profile(body,actual)
            if row is None: outside+=1; continue
            register(store,'coopmarketplace',row); saved+=1
        except Exception as e: store.issue('coopmarketplace',u,type(e).__name__+': '+str(e)[:180])
    if catalogs: store.issue('coopmarketplace',base,'Limite de pages catalogue atteinte')
    LOG.info('CoopMarketplace : %s pages catalogue, %s profils examinés, %s fiches Oriental enregistrées, %s hors région',catalog_count,len(seen_profiles),saved,outside)
