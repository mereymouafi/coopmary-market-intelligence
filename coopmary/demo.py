from .core import ROOT, uid, provenance
from .parsers import audit, parse_profile, extract_needs, parse_competitor

def run_demo(store):
    # Synthetic examples exercise parsers. Clearly isolated in demo database.
    d=ROOT/'tests/fixtures'; url='https://example.org/cooperative/demo'
    row=parse_profile((d/'profile.html').read_text(encoding='utf-8'),url)
    key=uid(url); store.put('cooperatives',key,{**row,**provenance(url,'synthetic_fixture')})
    row=audit((d/'website.html').read_text(encoding='utf-8'),'https://example.org/'); store.put('digital_audits',key,{**row,'cooperative_id':key,'name':'Coopérative fictive','website_url':'https://example.org/',**provenance('https://example.org/','synthetic_fixture')})
    for r in extract_needs((d/'needs.txt').read_text(encoding='utf-8')): store.put('needs',uid('demo',r['category'],r['evidence']),{**r,'scope':'Fictif','source_name':'Test synthétique',**provenance('https://example.org/','synthetic_fixture')})
    services,prices=parse_competitor((d/'competitor.html').read_text(encoding='utf-8'))
    store.put('competitors','demo',{ 'name':'Agence fictive','kind':'demo','scope':'Fictif','services':services,**provenance('https://example.org/','synthetic_fixture')})
    for row in prices: store.put('prices',uid('demo',row['offer'],row['amount']),{**row,'competitor':'Agence fictive',**provenance('https://example.org/','synthetic_fixture')})
