"""Bounded, source-separated collection of public institutional evidence.
No survey responses are generated. Numeric candidates not matched by explicit rules
are kept as document links/evidence rather than turned into statistics.
"""
import io
import json
import re
from urllib.parse import urljoin, urlsplit
from .core import ROOT, canonical, fold, norm, now, provenance, soup, uid, main_text

REGION = re.compile(r'\boriental\b|\boujda\b|\bberkane\b|\bnador\b|\bdriouch\b|\btaourirt\b|\bjerada\b|\bguercif\b|\bfiguig\b|جهة الشرق', re.I)
TOPICS = {'cooperatives':r'cooperativ|تعاوني', 'emploi':r'chomage|taux d.emploi|taux d.activite', 'economie':r'\bpib\b|etablissements economiques|valeur ajoutee', 'financement':r'financement|subvention|moazara|investissement', 'marches_publics':r'marches publics|appel d.offres|appel a projets', 'artisanat':r'artisanat|produits du terroir'}

def config():
    return json.loads((ROOT/'config/institutional_sources.json').read_text(encoding='utf-8'))

def title_of(body):
    s=soup(body); h=s.find('h1') or s.title
    return norm(h.get_text(' ',strip=True))[:250] if h else ''

def host_allowed(url,seed):
    a=urlsplit(url); b=urlsplit(seed)
    return a.scheme in ('https','http') and bool(a.hostname) and a.hostname.removeprefix('www.')==b.hostname.removeprefix('www.') and not a.username and not a.password

def links(body,url,pattern):
    for a in soup(body).select('a[href]'):
        target=canonical(urljoin(url,a['href'])); label=norm(a.get_text(' ',strip=True) or a.get('title') or a.get('aria-label'))
        if urlsplit(target).path.lower().endswith(('.jpg','.jpeg','.png','.gif','.svg','.webp','.ico','.mp4','.mp3')): continue
        if target!=canonical(url) and host_allowed(target,url) and len(label)>=5 and re.search(pattern,fold(label),re.I):
            yield target,label[:250]

def dtype(url):
    path=urlsplit(url).path.lower()
    if path.endswith('.pdf') or re.search(r'/file/\d+/?$',path): return 'PDF ou fichier'
    if path.endswith(('.xls','.xlsx','.csv','.zip')): return 'Fichier de données'
    return 'Page HTML'

def document(store,src,url,title,parent='',status='lien_identifie'):
    key=src['key']
    store.put('institutional_documents',uid(key,canonical(url)),dict(institution=key,title=title,scope=src['scope'],document_type=dtype(url),publication_date='',reference_period='',review_status=status,parent_url=parent,**provenance(url,'institutional_catalog')))

def add_indicator(store,src,url,indicator,period,value,unit,evidence,scope=None):
    value=float(re.sub(r'[\s\u00a0\u202f]','',str(value)).replace(',','.'))
    scope=scope or src['scope']
    store.put('institutional_indicators',uid(src['key'],url,indicator,period,scope,value),dict(institution=src['key'],indicator=indicator,scope=scope,reference_period=period,value=value,unit=unit,evidence=norm(evidence)[:240],review_status='extrait_regle_explicite',**provenance(url,'institutional_rule')))

def extract_indicators(store,src,url,content):
    t=norm(content)
    if src['key']=='odco':
        pat=r'(?:à fin juin 2026|à la mi-juin 2026)[^.!?]{0,120}?([0-9][0-9\s\u00a0\u202f]+)\s+coopératives[^.!?]{0,120}?([0-9][0-9\s\u00a0\u202f]+)\s+(?:coopératrices et coopérateurs|adhérents)'
        for m in re.finditer(pat,t,re.I):
            add_indicator(store,src,url,'Coopératives inscrites au registre central','Juin 2026',m[1],'coopératives',m[0],'Maroc')
            add_indicator(store,src,url,'Adhérents au registre central','Juin 2026',m[2],'adhérents',m[0],'Maroc')
    if src['key']=='odco':
        for m in re.finditer(r'À la mi-juin 2026, le nombre de coopératives inscrites au Registre Central est passé de [0-9\s]+ à ([0-9\s]+), regroupant ([0-9\s]+) adhérents',t,re.I):
            add_indicator(store,src,url,'Coopératives inscrites au registre central','Juin 2026',m[1],'coopératives',m[0],'Maroc')
            add_indicator(store,src,url,'Adhérents au registre central','Juin 2026',m[2],'adhérents',m[0],'Maroc')
    if src['key']=='hcp' and src['scope']=='Oriental':
        for m in re.finditer(r'population légale de la région de l[’\']Oriental a atteint ([0-9.\s]+) habitants au 1er septembre 2024',t,re.I):
            add_indicator(store,src,url,'Population légale','1 septembre 2024',m[1].replace('.',''),'habitants',m[0])
        for m in re.finditer(r"Le taux d[’']activité a stagné,?\s+entre\s+(20\d{2})\s+et\s+(20\d{2}),?\s+à\s+(\d+[,.]\d+)\s*%",t,re.I):
            for period in (m[1],m[2]): add_indicator(store,src,url,'Taux d’activité',period,m[3],'%',m[0])
        for m in re.finditer(r"Le taux d[’']emploi au niveau de la région est passé de\s+(\d+[,.]\d+)\s*%\s+en\s+(20\d{2})\s+à\s+(\d+[,.]\d+)\s*%\s+en\s+(20\d{2})",t,re.I):
            for period,val in ((m[2],m[1]),(m[4],m[3])): add_indicator(store,src,url,'Taux d’emploi',period,val,'%',m[0])
    if src['key']=='mtaess' and 'programme-moazara' in url:
        for m in re.finditer(r'(20\d{2}) a permis de financer[^.!?]{0,350}?(\d+) projets? (?:en partenariat )?avec (?:le )?Conseil (?:de (?:la )?Région\s*|de la Région\s*)?de\s+l[’\']Oriental',t,re.I):
            add_indicator(store,src,url,'MOAZARA — projets avec le Conseil de l’Oriental',m[1],m[2],'projets',m[0],'Oriental')

def add_evidence(store,src,url,title,content,page=''):
    # Only short passages; regional evidence is not inferred from national text.
    flat=norm(content); folded=fold(flat)
    if src['scope']!='Oriental' and not REGION.search(folded): return 0
    n=0
    for topic,pattern in TOPICS.items():
        m=re.search(pattern,folded)
        if not m: continue
        start=max(0,m.start()-90); end=min(len(flat),m.end()+120)
        snippet=flat[start:end]
        # For national documents require locality in the same short excerpt.
        if src['scope']!='Oriental' and not REGION.search(fold(snippet)): continue
        store.put('institutional_evidence',uid(src['key'],url,page,topic,snippet),dict(institution=src['key'],title=title,scope='Oriental' if src['scope']=='Oriental' else 'Maroc — mention régionale',topic=topic,page=str(page),evidence=snippet,review_status='passage_candidat_a_verifier',**provenance(url,'institutional_candidate')))
        n+=1
    return n

def parse_pdf(store,fetch,src,url,title,page_limit=300,byte_limit=None,extract_tables=False):
    from pypdf import PdfReader
    content,actual,ctype=fetch.get_binary(url,limit=byte_limit) if byte_limit is not None else fetch.get_binary(url)
    if not host_allowed(actual,src['url']): raise ValueError('Redirection hors institution')
    if not content.startswith(b'%PDF'):
        from .tabular import save_rows
        count=save_rows(store,src,actual,title,content)
        document(store,src,actual,title,status='tableur_lignes_candidates' if count else 'tableur_aucune_ligne_regionale')
        return
    if src['key']=='onssa' and 'AUTORISES' in url.upper():
        from .onssa import parse_onssa
        count=parse_onssa(store,content,actual,title)
        if not count: store.issue('institutional_onssa',actual,'Aucune coopérative structurée extraite : format ou périmètre à vérifier')
    reader=PdfReader(io.BytesIO(content)); total=len(reader.pages)
    candidate_pages=[]
    for i,page in enumerate(reader.pages[:page_limit],1):
        try: txt=page.extract_text() or ''
        except Exception as exc:
            if not extract_tables: raise
            store.issue('institutional_'+src['key'],actual,f'Page {i}: {type(exc).__name__}; extraction partielle')
            continue
        if extract_tables and src['key']=='hcp' and len(candidate_pages)<24:
            folded=fold(txt)
            if re.search(r'cooperativ|artisanat|chomage|taux d.emploi|population|etablissements economiques|pauvrete|valeur ajoutee',folded) and (src['scope']=='Oriental' or REGION.search(folded)):
                candidate_pages.append(i)
        if txt:
            add_evidence(store,src,actual,title,txt,i)
            extract_indicators(store,src,actual,txt)
    if extract_tables and candidate_pages:
        from .recovery import extract_pdf_tables
        extract_pdf_tables(store,src,actual,title,content,candidate_pages)
    document(store,src,actual,title,status='pdf_texte_extrait_candidats' if total<=page_limit else f'pdf_partiel_{page_limit}_pages')
    if total>page_limit: store.issue('institutional_'+src['key'],actual,f'PDF partiel : limite {page_limit} pages sur {total}')

def collect_institutional(store,fetch,key=None,pdf_limit=3,max_coverage=False):
    fetched_files=set()
    for src in config()['sources']:
        if not src.get('enabled',True) or (key and src['key']!=key): continue
        seed=src['url']; seen=set(); queue=[(seed,'',0,'')]; pdfs=0; html_pages=0
        page_limit=100 if max_coverage else 26
        attempted=0; skipped_files=0
        while queue and attempted<page_limit+pdf_limit:
            url,label,depth,parent=queue.pop(0)
            if url in seen: continue
            seen.add(url); attempted+=1
            if dtype(url) in ('PDF ou fichier','Fichier de données'):
                if (src['key'],url) in fetched_files: continue
                if pdfs>=pdf_limit: skipped_files+=1; continue
                pdfs+=1
                try:
                    parse_pdf(store,fetch,src,url,label or 'Document PDF',page_limit=1000 if max_coverage else 300)
                    fetched_files.add((src['key'],url))
                except Exception as e: store.issue('institutional_'+src['key'],url,type(e).__name__+': '+str(e)[:200])
                continue
            if html_pages>=page_limit: continue
            try:
                body,actual=fetch.get(url)
                if not host_allowed(actual,seed): raise ValueError('Redirection hors institution')
                html_pages+=1; title=label or title_of(body) or src['key']; txt=main_text(body)
                document(store,src,actual,title,parent,'page_lue')
                extract_indicators(store,src,actual,txt)
                # Extract evidence from relevant sentences or paragraph text, not a whole-page claim.
                for paragraph in soup(body).select('p,li'):
                    p=norm(paragraph.get_text(' ',strip=True))
                    if 40<=len(p)<=3000 and (REGION.search(fold(p)) or src['scope']=='Oriental'):
                        add_evidence(store,src,actual,title,p)
                pattern=fold(src['topics'])
                count=0
                for target,name in links(body,actual,pattern):
                    if count>=(300 if max_coverage else 100): break
                    count+=1; document(store,src,target,name,actual)
                    if target not in seen and (dtype(target)!='Page HTML' or depth<src['depth']): queue.append((target,name,depth+1,actual))
                if src['key']=='opendata' and '/dataset/' in urlsplit(actual).path:
                    for a in soup(body).select('a[href]'):
                        target=urljoin(actual,a['href']); path=urlsplit(target).path.lower()
                        if host_allowed(target,seed) and '/resource/' in path and path.endswith(('.csv','.xlsx','.xls','.pdf')):
                            document(store,src,target,norm(a.get_text(' ',strip=True)) or title,actual)
                            if target not in seen: queue.append((target,title,depth+1,actual))
                # PDF links from a relevant article often use generic labels; retain them separately.
                if depth>0 or max_coverage:
                    for target,name in links(body,actual,r'pdf|telecharger|document|rapport|annuaire|note'):
                        if dtype(target)!='Page HTML':
                            document(store,src,target,name,actual)
                            if target not in seen: queue.append((target,name,depth+1,actual))
            except Exception as e: store.issue('institutional_'+src['key'],url,type(e).__name__+': '+str(e)[:200])
        if skipped_files: store.issue('institutional_'+src['key'],seed,'Fichiers non lus : plafond par catalogue atteint')
        if queue: store.issue('institutional_'+src['key'],seed,'Catalogue partiel : limite de pages HTML')
