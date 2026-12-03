from pathlib import Path
from coopmary.core import Store, Fetcher, uid, canonical, provenance
from coopmary.parsers import parse_profile, audit
from coopmary.pipelines import collect_coops, digital, needs
from coopmary.reports import import_reports
from pypdf import PdfWriter

D=Path(__file__).parent/'fixtures'

def test_empty_field_not_next_label():
    row=parse_profile('<main><h1>Test</h1><dl><dt>Ville</dt><dd></dd><dt>Région</dt><dd>Oriental</dd></dl></main>','https://example.org/test')
    assert row['city'] is None and row['region']=='Oriental'

def test_resume_profiles():
    url='https://example.org/cooperative/test'; s=Store('sqlite:///:memory:')
    s.put('cooperatives',uid(canonical(url)),{'name':'Test',**provenance(url)})
    class Fake:
        def get(self,u):
            assert '/cooperative/' not in u
            return '<a href="/cooperative/test">Test</a>',u
    collect_coops(s,Fake(),{'url':'https://example.org/directory','page_limit':2},10,True)
    assert len(s.rows('cooperatives'))==1 and not s.rows('issues')

def test_resume_digital():
    s=Store('sqlite:///:memory:'); u='https://example.org/'
    s.put('cooperatives','1',{'name':'Test','website_url':u,**provenance(u)})
    s.put('digital_audits','1',{'cooperative_id':'1','website_url':u,'status':'audited_homepage',**provenance(u)})
    class NoFetch:
        def get(self,u): raise AssertionError('should skip')
    digital(s,NoFetch(),resume=True); assert not s.rows('issues')

def test_unapproved_ai_not_called(monkeypatch):
    s=Store('sqlite:///:memory:')
    class Fake:
        def get(self,u): return '<main>Les coopératives ont des difficultés de financement.</main>',u
    def fail(_): raise AssertionError('AI not approved')
    monkeypatch.setattr('coopmary.pipelines.enrich',fail)
    needs(s,Fake(),[{'url':'https://example.org/report','scope':'Maroc','name':'Test'}],True)
    assert len(s.rows('needs'))==1 and not s.rows('issues')

def test_export_separation(tmp_path):
    s=Store('sqlite:///:memory:'); s.put('cooperatives','1',{'name':'Live'})
    s.export(tmp_path/'live'); s.put('cooperatives','2',{'name':'Demo'}); s.export(tmp_path/'demo')
    assert 'Demo' not in (tmp_path/'live/cooperatives.csv').read_text(encoding='utf-8-sig')

def test_pdf_blank_report(tmp_path):
    writer=PdfWriter(); writer.add_blank_page(width=100,height=100); writer.write(tmp_path/'blank.pdf')
    manifest=tmp_path/'reports.csv'; manifest.write_text('filename,name,source_url,scope,year,approved\nblank.pdf,Test,https://example.org/a.pdf,Maroc,2025,yes\n')
    s=Store('sqlite:///:memory:'); import_reports(s,manifest)
    assert not s.rows('needs') and 'PDF scanné' in s.rows('issues')[0]['error']

def test_issue_counter_repeats():
    s=Store('sqlite:///:memory:'); s.issue('a','x','error'); s.issue('a','x','error')
    assert s.issue_count==2 and len(s.rows('issues'))==1
