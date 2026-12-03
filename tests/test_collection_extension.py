from coopmary.core import Store
from coopmary.marketplace import parse_profile,public_links,collect_marketplace
from coopmary.institutions import links

BASE='https://coopmarketplace.ma/cooperatives'
PROFILE='https://coopmarketplace.ma/cooperative/bio-or/57'
HTML='<main><h1>BIO OR</h1><div>Région <b>Oriental</b></div><div>Secteur <b>Agriculture</b></div><h2>Histoire de vie de la coopérative</h2><p>Fondée à Oujda</p><h2>Nous contacter</h2><p>Adresse</p><p>oujda</p></main>'

def test_marketplace_requires_labelled_region():
    assert parse_profile(HTML,PROFILE)['province']=='Oujda-Angad'
    assert parse_profile(HTML.replace('Oriental','Fès-Meknès'),PROFILE) is None
    import pytest
    with pytest.raises(ValueError): parse_profile('<h1>Other</h1><p>oriental</p>',PROFILE)

def test_public_links_no_id_guess_or_external():
    body='<a href="/cooperative/bio-or/57">BIO OR</a><a href="/secteur/artisanat/6">Artisanat</a><a href="https://other.example/cooperative/x/9">Other</a><a href="/cooperatives?page=2">2</a><a href="/cooperative/unknown">x</a>'
    got=list(public_links(body,BASE))
    assert ('profile',PROFILE) in got and len(got)==3

def test_collect_repeated_profiles_preserve_observations():
    class Fake:
        def get(self,u):
            if u==BASE: return '<a href="/cooperative/bio-or/57">BIO OR</a>',u
            return HTML,u
    db=Store('sqlite:///:memory:'); src={'url':BASE,'verified_profiles':[PROFILE]}
    collect_marketplace(db,Fake(),src); collect_marketplace(db,Fake(),src)
    assert len(db.rows('cooperatives'))==1 and len(db.rows('directory_listings'))==1
    assert db.rows('directory_listings')[0]['institution']=='coopmarketplace'

def test_dynamic_catalog_reports_partial_and_checks_seed_live():
    class Fake:
        def get(self,u):
            return ('<div>Catalogue</div>' if u==BASE else HTML),u
    db=Store('sqlite:///:memory:'); collect_marketplace(db,Fake(),{'url':BASE,'verified_profiles':[PROFILE]})
    assert len(db.rows('cooperatives'))==1
    assert any('couverture partielle' in x['error'] for x in db.rows('issues'))

def test_media_filtered_not_pdf():
    h='<a href="/image.jpg">coopérative</a><a href="/report.pdf">coopérative</a>'
    assert list(links(h,'https://example.org/',r'cooperative'))==[('https://example.org/report.pdf','coopérative')]
