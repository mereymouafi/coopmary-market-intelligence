import pandas as pd
import io
from coopmary.core import Store, TABLES, provenance
from coopmary.quality import curate, stats_errors, province_for, run_quality
from coopmary.tabular import table_rows
from coopmary.institutions import extract_indicators

def frame(name,rows): return pd.DataFrame(rows,columns=['id',*TABLES[name]])
def profile(i,url,**kw): return dict(id=i,name='Coopérative Amal',city='Oujda',region='Oriental',sector='AGRICULTURE',profile_url=url,website_url='',**provenance(url),**kw)

def test_exact_dedup_and_missing_keep():
    a=profile('1','https://example.org/amal'); b=profile('2','https://example.org/amal/'); c=profile('3','https://example.net/amal');
    clean,flags=curate('cooperatives',frame('cooperatives',[a,b,c]))
    assert list(clean.id)==['1','3']; assert clean.iloc[0].website_url==''; assert clean.iloc[0].sector=='Agriculture'; assert any(f['severity']=='duplicate' for f in flags); assert sum(f['severity']=='possible_duplicate' for f in flags)==2

def test_missing_scope_excluded():
    a=profile('1','https://example.org/amal');a['region']='';clean,flags=curate('cooperatives',frame('cooperatives',[a])); assert clean.empty

def test_ai_excluded_not_deleted_and_quality_persisted():
    db=Store('sqlite:///:memory:'); db.put('needs','one',dict(category='gestion',evidence='Difficultés',publication_year=2015,**provenance('https://example.org','ai')))
    counts=run_quality(db); assert counts['needs']['analytics']==0 and len(db.rows('needs'))==1; assert db.rows('quality_runs') and db.rows('quality_flags')

def test_snapshot_preserves_old_and_new():
    db=Store('sqlite:///:memory:'); a=profile('1','https://example.org/amal'); db.put('cooperatives','1',a); db.put('cooperatives','1',a); a['city']='Nador'; db.put('cooperatives','1',a)
    assert len(db.rows('cooperatives'))==1 and len(db.rows('record_history'))==2

def test_statistics_missing_total_and_bad_values():
    assert stats_errors([{'dimension':'region','label':'TOTAL','cooperatives':-1,'members':0,'women_cooperatives':0,'women_members':0}])

def test_province_no_guessing():
    assert province_for({'city':'Oujda','id':'1'},[])=='Oujda-Angad'; assert province_for({'city':'unknown','id':'1'},[])==''
    assert province_for({'city':'Oujda','id':'1'},[{'cooperative_id':'1','province':'Nador'}])==''

def test_csv_regional_only():
    rows=list(table_rows('Région;Effectif\nOriental;12\nRabat;34\n'.encode(),'test'))
    assert rows==[('CSV',2,['Oriental','12'])]

def test_xlsx_regional_only():
    from openpyxl import Workbook
    w=Workbook();w.active.append(['Région','Valeur']);w.active.append(['Nador',11]);w.active.append(['Rabat',99]);b=io.BytesIO();w.save(b)
    assert list(table_rows(b.getvalue(),'Test'))[0][2]==['Nador','11']

def test_official_hcp_population():
    db=Store('sqlite:///:memory:');extract_indicators(db,{'key':'hcp','scope':'Oriental'},'https://www.hcp.ma/region-oriental/','La population légale de la région de l’Oriental a atteint 2.294.665 habitants au 1er septembre 2024.'); assert db.rows('institutional_indicators')[0]['value']==2294665

def test_official_odco_changed_wording():
    db=Store('sqlite:///:memory:');extract_indicators(db,{'key':'odco','scope':'Maroc'},'https://www.odco.gov.ma/','À la mi-juin 2026, le nombre de coopératives inscrites au Registre Central est passé de 65 315 à 69 193, regroupant 825 754 adhérents');assert len(db.rows('institutional_indicators'))==2

def test_price_mixed_amounts_period_unknown():
    raw=frame('prices',[dict(id='1',competitor='X',offer='Pack',amount=990,currency='MAD',billing_period='annual',evidence='990 DH et 300 DH/an',**provenance('https://example.org'))]);result,_=curate('prices',raw); assert result.iloc[0].billing_period=='unknown'

def test_onssa_explicit_legal_form_and_region():
    from coopmary.onssa import onssa_rows
    a=["l'Oriental",'SCPVOV Oujda-Angad','COOPERATIVE TEST','Zone X, BERKANE','Miel','PAC.45.290.24','10/05/2024','Autorisation','Délivrée']
    b=a.copy();b[2]='Entreprise X';c=a.copy();c[0]='Rabat'
    rows=list(onssa_rows([a,b,c]));assert len(rows)==1 and rows[0]['province']=='Berkane' and rows[0]['city']==''
