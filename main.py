import argparse, json, logging, time, uuid
from coopmary.core import ROOT, Store, Fetcher, TABLES, now
from coopmary import pipelines as p

def main():
    parser=argparse.ArgumentParser(description='Coopmary Market Intelligence v3 — Oriental')
    parser.add_argument('command',choices=['demo','seed','cooperatives','statistics','digital','discover','needs','competitors','reports','all','export','expand','topcoop','terroir','coopmarketplace','institutional','hcp','finances','mtaess','odco_news','onssa','opendata','procurement','agence_oriental','chambre_artisanat','final_collection','quality'])
    parser.add_argument('--max-profiles',type=int,default=120)
    parser.add_argument('--search-limit',type=int,default=20)
    parser.add_argument('--max-audits',type=int,default=120)
    parser.add_argument('--resume',action='store_true',help='Ignorer les profils live et audits réussis déjà enregistrés')
    parser.add_argument('--ai',action='store_true',help='IA facultative, uniquement pour les sources marquées ai_allowed=true')
    parser.add_argument('--save-raw',action='store_true')
    parser.add_argument('--db',default=None)
    parser.add_argument('--pdf-limit',type=int,default=3,help='Nombre maximum de PDF lus par page catalogue institutionnelle (0 = liens seulement)')
    parser.add_argument('--max-coverage',action='store_true',help='Couverture étendue, limites prudentes par exécution')
    args=parser.parse_args(); logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    if min(args.max_profiles,args.search_limit,args.max_audits)<1: parser.error('Limites positives requises')
    if args.command=='demo' and args.db: parser.error('Démo isolée : --db interdit')
    store=Store('sqlite:///data/demo.db' if args.command=='demo' else args.db)
    config=json.loads((ROOT/'config/sources.json').read_text(encoding='utf-8'))
    if args.max_coverage:
        config['directory']['page_limit']=max(250,config['directory']['page_limit'])
        args.max_profiles=max(args.max_profiles,10000); args.max_audits=max(args.max_audits,10000); args.pdf_limit=max(args.pdf_limit,30)
    run_id=uuid.uuid4().hex[:12]; start=now(); timer=time.monotonic(); results=[]; fetch=None
    run=args.command
    def step(name,fn):
        before={t:len(store.rows(t)) for t in TABLES}; err=None; issues_before=store.issue_count
        try: fn()
        except Exception as e: err=type(e).__name__; store.issue(name,'local',e)
        after={t:len(store.rows(t)) for t in TABLES}
        results.append({'pipeline':name,'status':'error' if err else 'review_issues' if store.issue_count>issues_before else 'completed','new_rows':{t:after[t]-before[t] for t in TABLES},'error':err,'issues_this_run':store.issue_count-issues_before})
    if run in ('demo','seed'):
        from coopmary.seed import load_seed
        step('seed',lambda:load_seed(store))
        if run=='demo':
            from coopmary.demo import run_demo
            step('demo',lambda:run_demo(store))
    elif run not in ('export','quality'):
        fetch=Fetcher(save_raw=args.save_raw)
        if run in ('all','cooperatives'): step('cooperatives',lambda:p.collect_coops(store,fetch,config['directory'],args.max_profiles,args.resume))
        if run in ('all','statistics'): step('statistics',lambda:p.collect_stats(store,fetch,config['statistics']))
        if run in ('all','digital'): step('digital',lambda:p.digital(store,fetch,args.max_audits,args.resume))
        if run in ('all','needs'): step('needs',lambda:p.needs(store,fetch,config['needs'],args.ai))
        if run in ('all','competitors'): step('competitors',lambda:p.competitors(store,fetch,config['competitors']))
        if run in ('all','reports'):
            from coopmary.reports import import_reports
            step('reports',lambda:import_reports(store))
        if run=='final_collection':
            from coopmary.recovery import final_collection
            step('final_collection',lambda:final_collection(store,fetch))
        if run=='discover': step('discover',lambda:p.discover(store,args.search_limit))
        if run in ('all','expand','topcoop','terroir','coopmarketplace'):
            from coopmary.expansion import collect_directories
            step('expand' if run in ('all','expand') else run,lambda:collect_directories(store,fetch,None if run in ('all','expand') else run, max_coverage=args.max_coverage))
        if run in ('all','institutional','hcp','finances','mtaess','odco_news','onssa','opendata','procurement','agence_oriental','chambre_artisanat'):
            from coopmary.institutions import collect_institutional
            source=None if run in ('all','institutional') else 'odco' if run=='odco_news' else run
            step('institutional' if source is None else run,lambda:collect_institutional(store,fetch,source,max(0,args.pdf_limit),max_coverage=args.max_coverage))
    if run not in ('seed','demo'):
        from coopmary.quality import run_quality
        step('quality',lambda:run_quality(store))
    folder=ROOT/'data'/('demo_exports' if run=='demo' else 'processed')
    print('Exports:',store.export(folder))
    counts={t:len(store.rows(t)) for t in TABLES}
    for table,count in counts.items(): print(f'{table}: {count}')
    report={'run_id':run_id,'command':run,'started_at':start,'finished_at':now(),'duration_seconds':round(time.monotonic()-timer,2),'http_requests':fetch.request_count if fetch else 0,'pipelines':results,'total_rows':counts,'note':'Completed means function returned; not proof of source coverage. Review issues.csv.'}
    runs=ROOT/'data'/'runs'; runs.mkdir(parents=True,exist_ok=True); path=runs/f'{run_id}.json'; path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8'); print('Rapport:',path)
    if store.url.startswith(('postgresql://','postgresql+')):
        from sqlalchemy import text
        with store.engine.begin() as conn:
            conn.execute(text('CREATE TABLE IF NOT EXISTS collection_runs (id TEXT PRIMARY KEY, finished_at TEXT, report_json TEXT NOT NULL)'))
            conn.execute(text('ALTER TABLE collection_runs ENABLE ROW LEVEL SECURITY'))
            conn.execute(text('INSERT INTO collection_runs (id, finished_at, report_json) VALUES (:id, :finished_at, :report_json) ON CONFLICT (id) DO NOTHING'),{'id':run_id,'finished_at':report['finished_at'],'report_json':json.dumps(report,ensure_ascii=False)})
    if counts['issues']: print('Consulter issues.csv : collecte partielle ou erreurs possibles.')
    return int(any(r['status']=='error' for r in results))

if __name__=='__main__': raise SystemExit(main())
