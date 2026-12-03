"""Shared HTTP, provenance, database and export utilities."""
import csv, hashlib, ipaddress, json, logging, os, re, socket, time, unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlunsplit
from urllib.robotparser import RobotFileParser
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
LOG = logging.getLogger('coopmary')
TABLES = {
 'cooperatives': ['name','city','region','sector','description','profile_url','website_url','contact_status','source_url','collected_at','method'],
 'digital_audits': ['cooperative_id','name','website_url','status','https','mobile_viewport','title_present','meta_description','catalog_signal','commerce_signal','whatsapp_signal','social_links','source_url','collected_at','method'],
 'needs': ['category','evidence','scope','publication_year','source_name','review_status','source_url','collected_at','method'],
 'competitors': ['name','kind','scope','services','source_url','collected_at','method'],
 'prices': ['competitor','offer','amount','currency','price_type','billing_period','tax_status','evidence','source_url','collected_at','method'],
 'statistics': ['dimension','label','cooperatives','members','women_cooperatives','women_members','source_url','collected_at','method'],
 'website_candidates': ['cooperative_id','name','candidate_url','title','review_status','source_url','collected_at','method'],
 'institutional_documents': ['institution','title','scope','document_type','publication_date','reference_period','review_status','parent_url','source_url','collected_at','method'],
 'institutional_indicators': ['institution','indicator','scope','reference_period','value','unit','evidence','review_status','source_url','collected_at','method'],
 'institutional_evidence': ['institution','title','scope','topic','page','evidence','review_status','source_url','collected_at','method'],
 'directory_listings': ['institution','name','city','province','region','sector','product','profile_url','cooperative_id','review_status','source_url','collected_at','method'],
 'discovery_attempts': ['cooperative_id','name','status','source_url','collected_at','method'],
 'record_history': ['table_name','record_id','record_json','source_url','collected_at','method'],
 'quality_runs': ['summary_json','collected_at','method'],
 'quality_flags': ['run_id','table_name','record_id','field','reason','severity','source_url','collected_at','method'],
 'institutional_table_rows': ['institution','title','scope','sheet','row_number','row_json','review_status','source_url','collected_at','method'],
 'issues': ['pipeline','source_url','error','collected_at','method']
}
NUMERIC = {'value','amount','cooperatives','members','women_cooperatives','women_members','publication_year'}

def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def norm(s): return ' '.join(str(s or '').split())
def fold(s): return ''.join(c for c in unicodedata.normalize('NFKD', norm(s).lower()) if not unicodedata.combining(c))
def uid(*parts): return hashlib.sha256('|'.join(fold(p) for p in parts).encode()).hexdigest()[:24]
def canonical(url):
    p = urlsplit(url); return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip('/') or '/', p.query, ''))
def soup(html): return BeautifulSoup(html, 'html.parser')
def main_text(html):
    s = soup(html)
    for tag in s.select('script,style,nav,footer,header,form,noscript,aside'): tag.decompose()
    root = s.select_one('article') or s.select_one('main') or s.body or s
    return root.get_text('\n', strip=True)

def checked_url(url):
    p = urlsplit(url)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.port not in (None,80,443):
        raise ValueError('URL HTTP(S) publique requise')
    for result in socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme=='https' else 80), type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(result[4][0]).is_global: raise ValueError('Adresse réseau non publique refusée')
    return url

class Fetcher:
    def __init__(self, delay=None, save_raw=False):
        self.save_raw=save_raw
        self.delay=max(1.0,float(delay if delay is not None else os.getenv('REQUEST_DELAY','2.5')))
        self.agent=os.getenv('SCRAPER_USER_AGENT','CoopmaryResearchBot/1.0')
        self.session=requests.Session(); self.session.headers.update({'User-Agent':self.agent,'Accept':'text/html,application/xhtml+xml,text/plain,*/*;q=0.5'})
        self.robots={}; self.last={}; self.blocked=set(); self.request_count=0
        # Retry only connection/read failures; never retry forbidden or rate-limited responses.
        self.session.mount('https://', HTTPAdapter(max_retries=Retry(total=1, connect=1, read=0, status=0, redirect=0, backoff_factor=1)))
        self.session.mount('http://', HTTPAdapter(max_retries=Retry(total=1, connect=1, read=0, status=0, redirect=0, backoff_factor=1)))
    def _request(self,url,limit=4_000_000,binary=False):
        checked_url(url); host=urlsplit(url).netloc
        if host in self.blocked: raise PermissionError('Hôte suspendu pour cette exécution')
        time.sleep(max(0,self.delay-(time.monotonic()-self.last.get(host,0))))
        self.last[host]=time.monotonic()
        self.request_count+=1
        with self.session.get(url,timeout=(8,20),allow_redirects=False,stream=True) as r:
            if r.status_code in (301,302,303,307,308): return r.status_code,r.headers.get('Location',''),None
            if r.status_code in (401,403,429,503): self.blocked.add(host)
            if r.status_code != 200: return r.status_code,'',None
            chunks=[]; size=0
            for chunk in r.iter_content(65536):
                size+=len(chunk)
                if size>limit: raise ValueError('Réponse trop volumineuse')
                chunks.append(chunk)
            raw=b''.join(chunks)
            if binary: return 200,raw,r.headers.get('Content-Type','')
            if r.encoding and r.encoding.lower() not in ('iso-8859-1','ascii'):
                raw=raw.decode(r.encoding,errors='replace')
            else: raw=raw.decode('utf-8',errors='replace')
            return 200,raw,r.headers.get('Content-Type','')
    def allowed(self,url):
        p=urlsplit(url); origin=f'{p.scheme}://{p.netloc}'
        if origin not in self.robots:
            # Resolve robots.txt redirects explicitly; _request validates public URLs,
            # enforces delays and refuses blocked hosts on every hop.
            robots_url=origin+'/robots.txt'; visited=set()
            for hop in range(6):
                if robots_url in visited:
                    raise PermissionError('Boucle de redirections robots.txt; arrêt prudent')
                visited.add(robots_url)
                status,body,ctype=self._request(robots_url,500_000)
                if status not in (301,302,303,307,308): break
                if not body or hop==5:
                    raise PermissionError('Redirections robots.txt non résolues; arrêt prudent')
                target=urljoin(robots_url,body)
                if urlsplit(robots_url).scheme=='https' and urlsplit(target).scheme!='https':
                    raise PermissionError('Redirection robots.txt HTTPS non sûre; arrêt prudent')
                robots_url=target
            if status in (404,410) and len(visited)==1: self.robots[origin]=None
            elif status==200:
                if not isinstance(body,str) or 'html' in (ctype or '').lower() or re.search(r'<(?:!doctype\s+html|html\b|head\b|body\b)',body,re.I):
                    raise PermissionError('robots.txt ne contient pas un fichier de règles lisible; arrêt prudent')
                rp=RobotFileParser(); rp.parse(body.lstrip('\ufeff').splitlines()); self.robots[origin]=rp
            else: raise PermissionError(f'robots.txt indisponible ({status}); arrêt prudent')
        rp=self.robots[origin]
        if rp and not rp.can_fetch(self.agent,url): raise PermissionError('robots.txt interdit cette URL')
        if rp:
            delay=rp.crawl_delay(self.agent) or rp.crawl_delay('*') or 0
            rate=rp.request_rate(self.agent) or rp.request_rate('*')
            self.delay=max(self.delay,delay,rate.seconds/rate.requests if rate and rate.requests else 0)
    def get(self,url):
        for _ in range(5):
            checked_url(url); self.allowed(url)
            status,body,ctype=self._request(url)
            if status in (301,302,303,307,308) and body:
                url=urljoin(url,body); continue
            if status!=200: raise RuntimeError(f'HTTP {status}; pas de contournement ni relance forcée')
            if 'html' not in (ctype or '').lower() and 'text/plain' not in (ctype or '').lower(): raise ValueError('Format non HTML')
            if self.save_raw:
                folder=ROOT/'data/raw'; folder.mkdir(parents=True,exist_ok=True)
                key=uid(url)
                (folder/f'{key}.html').write_text(body,encoding='utf-8')
                (folder/f'{key}.json').write_text(json.dumps({'url':url,'collected_at':now(),'sha256':hashlib.sha256(body.encode()).hexdigest()},ensure_ascii=False,indent=2),encoding='utf-8')
            return body,url
        raise RuntimeError('Trop de redirections')

    def get_binary(self,url,limit=24_000_000):
        for _ in range(5):
            checked_url(url); self.allowed(url)
            status,body,ctype=self._request(url,limit,binary=True)
            if status in (301,302,303,307,308) and body:
                url=urljoin(url,body); continue
            if status!=200: raise RuntimeError(f'HTTP {status}')
            return body,url,ctype
        raise RuntimeError('Trop de redirections')

class Store:
    def __init__(self,url=None):
        self.url=url or os.getenv('DATABASE_URL','sqlite:///data/coopmary.db')
        if self.url.startswith('sqlite:///') and self.url!='sqlite:///:memory:':
            p=Path(self.url.removeprefix('sqlite:///')); p=p if p.is_absolute() else ROOT/p; p.parent.mkdir(parents=True,exist_ok=True); self.url='sqlite:///'+str(p)
        self.engine=create_engine(self.url)
        self.issue_count=0
        with self.engine.begin() as c:
            for name,fields in TABLES.items():
                cols=', '.join(f'"{x}" '+('DOUBLE PRECISION' if x in ('amount','value') else 'INTEGER' if x in NUMERIC else 'TEXT') for x in fields)
                c.execute(text(f'CREATE TABLE IF NOT EXISTS {name} (id TEXT PRIMARY KEY, {cols})'))
                if self.url.startswith(('postgresql://','postgresql+')):
                    c.execute(text(f'ALTER TABLE {name} ENABLE ROW LEVEL SECURITY'))
    def put(self,table,key,row):
        fields=['id']+TABLES[table]; vals={'id':key,**{k:row.get(k) for k in TABLES[table]}}
        vals={k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in vals.items()}
        names=', '.join('"'+k+'"' for k in fields); params=', '.join(':'+k for k in fields)
        updates=', '.join(f'"{k}"=excluded."{k}"' for k in fields[1:])
        with self.engine.begin() as c:
            if table in ('statistics','institutional_indicators','cooperatives','prices','needs','institutional_documents','directory_listings'):
                old=c.execute(text(f'SELECT * FROM {table} WHERE id=:id'),{'id':key}).mappings().first()
                for record in ([dict(old)] if old else [])+[vals]:
                    payload={k:v for k,v in record.items() if k!='collected_at'}
                    # Content hash (including provenance) rather than refresh timestamp.
                    content=json.dumps(payload,sort_keys=True,ensure_ascii=False,default=str)
                    hid=hashlib.sha256((table+'|'+content).encode()).hexdigest()[:24]
                    c.execute(text('INSERT INTO record_history (id,table_name,record_id,record_json,source_url,collected_at,method) VALUES (:id,:table_name,:record_id,:record_json,:source_url,:collected_at,:method) ON CONFLICT (id) DO NOTHING'),dict(id=hid,table_name=table,record_id=key,record_json=json.dumps(record,ensure_ascii=False,default=str),source_url=record.get('source_url'),collected_at=record.get('collected_at') or now(),method=record.get('method') or 'archive'))
            c.execute(text(f'INSERT INTO {table} ({names}) VALUES ({params}) ON CONFLICT (id) DO UPDATE SET {updates}'),vals)
    def rows(self,table):
        assert table in TABLES
        with self.engine.connect() as c: return [dict(r) for r in c.execute(text(f'SELECT * FROM {table} ORDER BY id')).mappings()]
    def issue(self,pipeline,url,error):
        self.issue_count+=1
        LOG.warning('%s | %s | %s',pipeline,url,error)
        self.put('issues',uid(pipeline,url,str(error)),dict(pipeline=pipeline,source_url=url,error=str(error)[:1000],collected_at=now(),method='live'))
    def export(self, folder=None):
        out=Path(folder) if folder else ROOT/'data/processed'; out.mkdir(exist_ok=True,parents=True)
        for table,fields in TABLES.items():
            with (out/f'{table}.csv').open('w',encoding='utf-8-sig',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=['id']+fields); writer.writeheader()
                for row in self.rows(table):
                    # Excel formula injection protection for untrusted text.
                    writer.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in row.items()})
        return out

def provenance(url,method='live'): return dict(source_url=url,collected_at=now(),method=method)
