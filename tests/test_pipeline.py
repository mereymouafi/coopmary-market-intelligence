from pathlib import Path
from coopmary.core import Store, uid
from coopmary.parsers import *
from coopmary.pipelines import set_page, collect_coops, digital
from coopmary.seed import load_seed
D=Path(__file__).parent/'fixtures'

def test_profile():
    r=parse_profile((D/'profile.html').read_text(),'https://example.org/cooperative/demo')
    assert r['city']=='Oujda' and r['sector']=='Agriculture' and r['region']=="L'Oriental"
    assert r['contact_status']=='restricted' and r['website_url'] is None
    assert r['description']=='Production de miel.'

def test_listing():
    html='<a href="/fr/cooperative/test"><h3>Test</h3></a><a href="/fr/cooperative/test"><img></a><a href="/fr/cooperatives?page=2" rel="next">Suivant</a>'
    u='https://coopmaroc.com/fr/cooperatives?region=orient'
    assert profile_links(html,u)=={'https://coopmaroc.com/fr/cooperative/test':'Test'}
    assert next_page(html,u).endswith('page=2')
    assert 'region=orient' in set_page(u,3)

def test_audit():
    r=audit((D/'website.html').read_text(),'https://example.org')
    assert r['commerce_signal']=='observed' and r['mobile_viewport']=='observed'
    assert audit('<h1>Bonjour</h1>','https://example.org')['commerce_signal']=='not_observed_on_page'

def test_needs():
    rows=extract_needs((D/'needs.txt').read_text())
    assert {'financement','commercialisation','digitalisation','formation'}=={x['category'] for x in rows}

def test_prices():
    services,prices=parse_competitor((D/'competitor.html').read_text())
    assert 'creation_web' in services and 'formation' in services
    assert {p['amount'] for p in prices}=={2990,250}
    assert any(p['price_type']=='starting_at' and p['tax_status']=='HT' for p in prices)
    assert any(p['billing_period']=='monthly' for p in prices)

def test_stats():
    rows=parse_stats('<table><tr><th>Région</th><th>Coopératives</th></tr><tr><td>Oriental</td><td>9 115</td><td>99 707</td><td>629</td><td>4 647</td></tr></table>')
    assert rows[0]['cooperatives']==9115

def test_store():
    s=Store('sqlite:///:memory:'); load_seed(s); load_seed(s)
    assert len(s.rows('cooperatives'))==6 and len(s.rows('prices'))==6

def test_pipeline_no_site():
    s=Store('sqlite:///:memory:'); load_seed(s)
    class NoFetch:
        def get(self,url): raise AssertionError('should not fetch unverified site')
    digital(s,NoFetch()); assert all(r['status']=='unknown_no_verified_website' for r in s.rows('digital_audits'))

def test_collect_dedup():
    class Fake:
        def get(self,url):
            if '/cooperative/' in url: return (D/'profile.html').read_text(),url
            return '<a href="/fr/cooperative/test"><h3>Test</h3></a>',url
    s=Store('sqlite:///:memory:'); collect_coops(s,Fake(),{'url':'https://coopmaroc.com/fr/cooperatives?region=orient','page_limit':4},100)
    assert len(s.rows('cooperatives'))==1
