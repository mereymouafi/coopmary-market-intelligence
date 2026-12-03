from coopmary.core import Store
from coopmary.expansion import topcoop

BASE='https://topcoopservice.com/index.php/'
INDEX=BASE+'single-location/oriental/'
PAGE2=INDEX+'page/2/'
GOOD=BASE+'directory/coop-a/'
BAD=BASE+'directory/coop-b/'
class FakeFetch:
    def __init__(self, missing=True): self.calls=[]; self.missing=missing
    def get(self,url):
        self.calls.append(url)
        if url==INDEX: return '<h2><a href="'+GOOD+'">Coop A</a></h2><h2><a href="'+BAD+'">Coop B</a></h2><a href="'+PAGE2+'">2</a>',url
        if url==PAGE2: return '<h2><a href="'+GOOD+'">Coop A</a></h2>',url
        if url==GOOD or (url==BAD and not self.missing): return '<main>située à Berkane</main>',url
        if url==BAD: raise RuntimeError('HTTP 404; pas de contournement ni relance forcée')
        raise AssertionError(url)

def test_preserve_paths_and_404_candidate_then_recover():
    db=Store('sqlite:///:memory:'); f=FakeFetch()
    topcoop(db,f,{'url':INDEX})
    assert f.calls==[INDEX,GOOD,BAD,PAGE2]
    assert len(db.rows('cooperatives'))==1
    bad=next(r for r in db.rows('directory_listings') if r['name']=='Coop B')
    assert bad['source_url']==INDEX and bad['profile_url']==BAD and not bad['cooperative_id'] and bad['review_status']=='fiche_indisponible_404_a_verifier'
    topcoop(db,FakeFetch(),{'url':INDEX})
    assert len(db.rows('directory_listings'))==2 and len(db.rows('cooperatives'))==1
    topcoop(db,FakeFetch(False),{'url':INDEX,'retry_404_days':0})
    assert len(db.rows('directory_listings'))==2 and len(db.rows('cooperatives'))==2
    topcoop(db,FakeFetch(),{'url':INDEX})
    assert len(db.rows('cooperatives'))==2 and all(r['cooperative_id'] for r in db.rows('directory_listings'))


def test_recent_404_not_retried():
    db=Store('sqlite:///:memory:'); f=FakeFetch()
    topcoop(db,f,{'url':INDEX})
    again=FakeFetch(); topcoop(db,again,{'url':INDEX})
    assert BAD not in again.calls and GOOD in again.calls
    assert len(db.rows('directory_listings'))==2
    assert len(db.rows('cooperatives'))==1


def test_listing_only_never_requests_details(monkeypatch):
    monkeypatch.setenv('TOPCOOP_LISTINGS_ONLY','1')
    db=Store('sqlite:///:memory:'); f=FakeFetch()
    topcoop(db,f,{'url':INDEX})
    assert f.calls==[INDEX,PAGE2]
    assert len(db.rows('directory_listings'))==2
    assert not db.rows('cooperatives')
    assert all(r['review_status']=='fiche_annuaire_seul_a_verifier' for r in db.rows('directory_listings'))
    assert not db.rows('issues')


def test_map_pagination_uses_public_list_and_deduplicates(monkeypatch):
    monkeypatch.setenv('TOPCOOP_LISTINGS_ONLY','1')
    class MapFetch:
        def __init__(self): self.calls=[]
        def get(self,url):
            self.calls.append(url)
            if url==INDEX:
                return f'<h2><a href="{GOOD}">Coop A</a></h2><a href="{PAGE2}?view=map">2 map</a><a href="{PAGE2}">2 list</a>',url
            if url==PAGE2:
                return f'<h2><a href="{BAD}">Coop B</a></h2>',url
            raise AssertionError(url)
    db=Store('sqlite:///:memory:'); f=MapFetch()
    topcoop(db,f,{'url':INDEX})
    assert f.calls==[INDEX,PAGE2]
    assert len(db.rows('directory_listings'))==2
    assert not db.rows('issues')
