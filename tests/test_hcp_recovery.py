import pytest
from coopmary.core import Fetcher, Store
from coopmary.institutions import parse_pdf


def mocked_fetch(mapping):
    f=Fetcher(); calls=[]
    def request(url,limit):
        calls.append(url)
        return mapping[url]
    f._request=request
    return f,calls


def test_robots_http_to_https_and_relative_redirect_respects_disallow():
    f,calls=mocked_fetch({
        'http://www.hcp.ma/robots.txt': (301,'https://www.hcp.ma/robots.txt',None),
        'https://www.hcp.ma/robots.txt': (302,'/rules.txt',None),
        'https://www.hcp.ma/rules.txt': (200,'User-agent: *\nDisallow: /private\nCrawl-delay: 5','text/plain')})
    f.allowed('http://www.hcp.ma/region-oriental/'); assert f.delay>=5
    with pytest.raises(PermissionError,match='interdit'): f.allowed('http://www.hcp.ma/private')
    assert len(calls)==3


def test_robots_html_rejected():
    f,_=mocked_fetch({'https://www.hcp.ma/robots.txt':(302,'/home',None),'https://www.hcp.ma/home':(200,'<html>Accueil</html>','text/html')})
    with pytest.raises(PermissionError): f.allowed('https://www.hcp.ma/region-oriental/')


def test_robots_redirect_loop_rejected():
    f,_=mocked_fetch({'https://www.hcp.ma/robots.txt':(302,'/rules',None),'https://www.hcp.ma/rules':(302,'/robots.txt',None)})
    with pytest.raises(PermissionError): f.allowed('https://www.hcp.ma/region-oriental/')


def test_robots_forbidden_rejected():
    f,_=mocked_fetch({'https://www.hcp.ma/robots.txt':(302,'/rules',None),'https://www.hcp.ma/rules':(403,'',None)})
    with pytest.raises(PermissionError): f.allowed('https://www.hcp.ma/region-oriental/')


def test_pdf_extended_reads_beyond_300(monkeypatch):
    import pypdf
    import coopmary.institutions as inst
    class Page:
        def extract_text(self): return 'coopératives'
    class Reader:
        pages=[Page() for _ in range(301)]
    class Fake:
        def get_binary(self,url): return b'%PDF',url,'application/pdf'
    monkeypatch.setattr(pypdf,'PdfReader',lambda *_:Reader())
    seen=[]; monkeypatch.setattr(inst,'add_evidence',lambda *args:seen.append(args[-1]))
    db=Store('sqlite:///:memory:'); src={'key':'hcp','scope':'Oriental','url':'https://www.hcp.ma/'}
    parse_pdf(db,Fake(),src,'https://www.hcp.ma/report.pdf','Report',page_limit=1000)
    assert seen[-1]==301 and not db.rows('issues')
    seen.clear(); parse_pdf(db,Fake(),src,'https://www.hcp.ma/report.pdf','Report')
    assert seen[-1]==300 and db.rows('issues')
