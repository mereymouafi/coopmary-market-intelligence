from coopmary.core import Store
from coopmary.institutions import extract_indicators, add_evidence, links
from coopmary.expansion import terroir_rows, register, top_links


def test_odco_dated_numbers_are_separate_from_undated_totals():
    db=Store('sqlite:///:memory:')
    src={'key':'odco','scope':'Maroc'}
    url='https://www.odco.gov.ma/lancement/'
    passage='À fin juin 2026, le registre central comptait 69 193 coopératives, plus de quatre fois leur nombre de 2015, réunissant 825 754 coopératrices et coopérateurs, dont 280 772 femmes.'
    extract_indicators(db,src,url,passage)
    extract_indicators(db,src,url,passage)
    values={r['indicator']:r['value'] for r in db.rows('institutional_indicators')}
    assert values=={'Coopératives inscrites au registre central':69193,'Adhérents au registre central':825754}
    assert all(r['reference_period']=='Juin 2026' for r in db.rows('institutional_indicators'))
    assert not db.rows('statistics')


def test_hcp_uses_reference_year_and_regional_not_national_rate():
    db=Store('sqlite:///:memory:')
    extract_indicators(db,{'key':'hcp','scope':'Oriental'},'https://www.hcp.ma/region-oriental/', 'Le taux d’activité a stagné, entre 2024 et 2025, à 40,1%, inférieur à celui enregistré au niveau national (43,5%). Le taux d’emploi au niveau de la région est passé de 31,7% en 2024 à 31,2% en 2025, largement inférieur à celui enregistré au niveau national qui est de 37,8%.')
    values={(r['indicator'],r['reference_period']):r['value'] for r in db.rows('institutional_indicators')}
    assert values[('Taux d’emploi','2025')]==31.2
    assert values[('Taux d’activité','2024')]==40.1
    assert len(values)==4


def test_moazara_counts_not_national_budget():
    db=Store('sqlite:///:memory:')
    extract_indicators(db,{'key':'mtaess','scope':'Maroc'},'https://mtaess.gov.ma/programme-moazara/', 'La deuxième édition 2021 a permis de financer 135 projets, dont 21 projets en partenariat avec le Conseil de la Région de Casablanca –Settat et 14 projets avec le Conseil de l’Oriental, avec une enveloppe budgétaire globale de 5.680.000,00 dhs.')
    rows=db.rows('institutional_indicators')
    assert len(rows)==1 and rows[0]['value']==14 and rows[0]['scope']=='Oriental'


def test_terroir_province_not_city_and_repeat_import():
    db=Store('sqlite:///:memory:')
    rows=list(terroir_rows('<a href="/view/terroiroriental/coop/alamal">Coopérative : AL AMAL</a><p>تعاونية الأمل</p><p>Province : Driouch</p><p>Produit : Miel et dérivés</p><a href="/gie">GIE : X</a><p>Province : Driouch</p>', 'https://sites.google.com/view/terroiroriental/coop'))
    assert len(rows)==1 and rows[0]['city']=='' and rows[0]['province']=='Driouch'
    register(db,'terroir',rows[0]);register(db,'terroir',rows[0])
    assert len(db.rows('cooperatives'))==1 and len(db.rows('directory_listings'))==1


def test_topcoop_links_ignore_non_profile_and_external_urls():
    html='<h2><a href="/index.php/directory/coop-a/">Coop A</a></h2><h2><a href="https://example.com/index.php/directory/x/">Other</a></h2><a href="/index.php/single-location/oriental/page/2/">2</a>'
    assert top_links(html,'https://topcoopservice.com/index.php/single-location/oriental/')=={'https://topcoopservice.com/index.php/directory/coop-a/':'Coop A'}


def test_national_passage_does_not_imply_regional_need():
    db=Store('sqlite:///:memory:')
    assert add_evidence(db,{'key':'finances','scope':'Maroc'},'https://www.finances.gov.ma/','Rapport','Le financement est une mesure nationale.')==0
    assert not db.rows('institutional_evidence')
