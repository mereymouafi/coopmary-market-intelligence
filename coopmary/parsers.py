"""Pure HTML parsers; testable without internet. Missing information stays null."""
import re
from urllib.parse import urljoin, urlsplit, parse_qs
from .core import soup, norm, fold, canonical, main_text

SOCIAL = ('facebook.com','instagram.com','linkedin.com','tiktok.com','youtube.com','x.com','twitter.com')

def same_host(a,b): return urlsplit(a).hostname==urlsplit(b).hostname

def profile_links(html,url):
    s=soup(html); found={}
    for a in s.select('a[href]'):
        u=canonical(urljoin(url,a['href']))
        if same_host(u,url) and re.search(r'/cooperative/[^/]+$',urlsplit(u).path):
            h=a.find(['h2','h3','h4']) or a.find_parent(['h2','h3','h4'])
            name=norm(h.get_text(' ',strip=True) if h else a.get_text(' ',strip=True))
            if name and name.lower() not in ('image','voir','voir plus') and (u not in found or h): found[u]=name
            elif u not in found: found[u]=None
    return found

def next_page(html,url):
    s=soup(html)
    for a in s.select('a[href],link[href]'):
        href=urljoin(url,a['href']); rel=a.get('rel',[])
        label=fold(a.get('aria-label') or a.get_text(' ',strip=True))
        if ('next' in rel or label in ('suivant','suivante','next','»','›','page suivante')) and same_host(href,url) and urlsplit(href).path==urlsplit(url).path:
            return href
    return None

def section(s,needle):
    for h in s.find_all(['h2','h3','h4']):
        if needle in fold(h.get_text(' ',strip=True)):
            items=[]
            # Standard heading + siblings; stop at next section.
            for n in h.next_siblings:
                if getattr(n,'name',None) in ('h1','h2','h3','h4'): break
                if getattr(n,'name',None): items.append(n)
            if items: return items
    return []

def parse_profile(html,url):
    s=soup(html); root=s.select_one('main') or s
    title=root.find('h1'); text=main_text(html)
    if not title or not norm(title.get_text(' ',strip=True)): raise ValueError('Titre de fiche absent')
    def field(label):
        # Works with dl/dt/dd and label/value layouts.
        for dt in root.find_all('dt'):
            if fold(dt.get_text(' ',strip=True)).rstrip(':').strip()==fold(label):
                dd=dt.find_next_sibling()
                if dd and dd.name=='dd': return norm(dd.get_text(' ',strip=True)) or None
                return None
        match=re.search(r'(?im)^[ \t]*'+label+r'(?:[ \t]*:[ \t]*|[ \t]*\n[ \t]*)([^\n]+)',text)
        value=norm(match.group(1)) if match else None
        if not value or fold(value).rstrip(':').strip() in ('ville','region','secteur','coordonnees','informations sur la cooperative'): return None
        return value
    description=norm(' '.join(n.get_text(' ',strip=True) for n in section(root,'a propos de la cooperative'))) or None
    restricted=bool(re.search(r'reservees? aux membres|membres abonnes|subscribed members',fold(text)))
    website=None
    if not restricted:
        for n in section(root,'coordonnees'):
            for a in n.select('a[href]'):
                href=urljoin(url,a['href']); host=urlsplit(href).hostname or ''
                if urlsplit(href).scheme in ('http','https') and not same_host(href,url) and not any(host==d or host.endswith('.'+d) for d in SOCIAL+('wa.me','whatsapp.com','google.com')) and ('site web' in fold(a.get_text(' ',strip=True)) or host in a.get_text(' ',strip=True)):
                    website=href; break
    return {'name':norm(title.get_text(' ',strip=True)), 'city':field('Ville'), 'region':field('Région'), 'sector':field('Secteur'), 'description':description,'profile_url':url,'website_url':website,'contact_status':'restricted' if restricted else 'not_collected'}

def audit(html,url):
    s=soup(html); root=s.select_one('main') or s.body or s; text=fold(root.get_text(' ',strip=True)); links=[urljoin(url,a['href']) for a in s.select('a[href]')]
    social=sorted(set(u for u in links if any((urlsplit(u).hostname or '')==d or (urlsplit(u).hostname or '').endswith('.'+d) for d in SOCIAL)))
    def signal(flag): return 'observed' if flag else 'not_observed_on_page'
    return dict(status='audited_homepage',https=str(urlsplit(url).scheme=='https').lower(),mobile_viewport=signal(bool(s.find('meta',attrs={'name':'viewport'}))),title_present=signal(bool(s.title and norm(s.title.get_text()))),meta_description=signal(bool(s.find('meta',attrs={'name':'description','content':True}))),catalog_signal=signal(bool(re.search(r'\bcatalogue\b|\bnos produits\b|\bproducts\b|منتجات',text))),commerce_signal=signal(bool(re.search(r'ajouter au panier|add to cart|\bcheckout\b|سلة التسوق',text) or any(re.search(r'/(cart|checkout|panier)(/|$)',urlsplit(u).path) for u in links))),whatsapp_signal=signal(any((urlsplit(u).hostname or '') in ('wa.me','api.whatsapp.com','www.whatsapp.com') for u in links)),social_links=social)

CATEGORIES={
 'financement':r'financ(?:ement|ier|ière)|crédit|trésorerie|تمويل|قروض',
 'commercialisation':r'commercialisation|débouchés|accès aux marchés|vente|تسويق',
 'gestion_administrative':r'gestion administrative|comptabilité|gestion comptable|gouvernance|تسيير',
 'digitalisation':r'digitalisation|numérique|technologique|رقمن',
 'formation':r'formation|compétences|qualification|تكوين',
 'production':r'équipements|matières premières|machines|production|إنتاج',
 'logistique':r'logistique|transport|désenclavement|livraison',
 'marches_publics':r'marchés publics|commande publique|appels d.offres'
}
CHALLENGE=r'difficult|contraint|obstacle|manque|faible|insuffis|problème|absence|retard|besoin|défi|صعوب|نقص|تحدي|حاج'
def extract_needs(content):
    results=[]; seen=set()
    for line in re.split(r'(?<=[.!?。])\s+|\n+',content):
        line=norm(line)
        if not 20<=len(line)<=1200 or not re.search(CHALLENGE,line,re.I): continue
        for category,pattern in CATEGORIES.items():
            if re.search(pattern,line,re.I) and (category,line) not in seen:
                results.append({'category':category,'evidence':line,'review_status':'candidate_rule_based'}); seen.add((category,line))
    return results

SERVICES={
 'creation_web':r'site[s]? (?:web|internet|vitrine)|création de site',
 'ecommerce':r'e[ -]?commerce|boutique[s]? en ligne',
 'marketing':r'marketing|réseaux sociaux|communication digitale|branding|identité visuelle',
 'formation':r'formation|renforcement des capacités',
 'gestion':r'gestion|comptabilité|organisation administrative',
 'marches_publics':r'marchés publics|commande publique|appels d.offres',
 'ia_automatisation':r'intelligence artificielle|chatbot|automatisation|agent[s]? ia',
 'financement':r'financement|levée de fonds|subvention',
 'qualite':r'certification|onssa|qhse|conformité',
 'data':r'dashboard|tableau[x]? de bord|business intelligence|analyse de données'
}
PRICE=re.compile(r'(?<![\d.,])(?P<value>\d{1,3}(?:[ \u00a0\u202f,.]\d{3})+|\d+)(?:[.,](?P<decimal>\d{1,2}))?\s*(?P<currency>MAD|DH|DHS|dirhams?)\b',re.I)

def parse_competitor(html):
    content=main_text(html); services=[k for k,v in SERVICES.items() if re.search(v,content,re.I)]
    s=soup(html)
    for tag in s.select('script,style,nav,header,footer,form,del,s,strike'): tag.decompose()
    root=s.select_one('main') or s.body or s
    offers=[]; seen=set(); heading=None
    for node in root.find_all(['h2','h3','h4','h5','p','span','div','td','li']):
        if node.name in ('h2','h3','h4','h5'): heading=norm(node.get_text(' ',strip=True))
        txt=norm(node.get_text(' ',strip=True))
        if not txt or len(txt)>230 or node.find(['p','div','li','td','h2','h3','h4','h5']): continue
        if node.find_parent(['p','li','td','h2','h3','h4','h5']) and node.name=='span': continue
        if re.search(r'au lieu de|\bfaq\b|prix barré',txt,re.I): continue
        for match in PRICE.finditer(txt):
            amount=float(re.sub(r'[\s,.]','',match['value'])+('.'+match['decimal'] if match['decimal'] else ''))
            ctx=txt
            if not heading or len(heading)>100: offer='À vérifier'
            else: offer=heading
            if (amount,offer) in seen: continue
            seen.add((amount,offer))
            offers.append(dict(offer=offer,amount=amount,currency='MAD',price_type='starting_at' if re.search(r'à partir|dès|à compter',ctx,re.I) else 'published_candidate',billing_period='monthly' if re.search(r'/mois|par mois|mensuel',ctx,re.I) else 'annual' if re.search(r'/an|par an|annuel',ctx,re.I) else 'unknown',tax_status='HT' if re.search(r'\bHT\b',ctx) else 'TTC' if re.search(r'\bTTC\b',ctx) else 'unknown',evidence=ctx))
    return services,offers

def parse_stats(html):
    rows=[]; s=soup(html)
    for table in s.find_all('table'):
        header=fold(table.get_text(' ',strip=True)[:180]); dim='region' if 'region' in header else 'sector' if 'secteur' in header else None
        if not dim: continue
        for tr in table.select('tr'):
            cells=[norm(td.get_text(' ',strip=True)) for td in tr.select('td')]
            if len(cells)!=5: continue
            try: nums=[int(re.sub(r'[\s,.]','',x)) for x in cells[1:]]
            except ValueError: continue
            rows.append(dict(dimension=dim,label=cells[0],cooperatives=nums[0],members=nums[1],women_cooperatives=nums[2],women_members=nums[3]))
    return rows
