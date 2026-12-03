"""Small, sourced snapshot from web research, not a live crawl. Never treated as a census."""
from .core import uid
DATE='2026-12-02'
def load_seed(store):
    def put(table,key,row,url): store.put(table,key,{**row,'source_url':url,'collected_at':DATE,'method':'manual_web_snapshot'})
    for name,city,sector,slug in [
        ('Coopérative Sidi Bouamama','Oujda','Plantes aromatiques et médicinales','sidi-bouamama'),
        ('Coopérative Detec Oriental','Oujda','Artisanat','detec-oriental'),
        ('Coopérative Alyakouta','Oujda','Artisanat','cooperative-alyakouta'),
        ('Coopérative Dghala','Driouch','Plantes aromatiques et médicinales','taaaony-dghal'),
        ('Coopérative Al ikram oujda','Oujda','Artisanat','alikramoujda'),
        ('Coopérative Raneem','Oujda','Art et culture','cooperative-raneem')]:
        url='https://coopmaroc.com/fr/cooperative/'+slug
        put('cooperatives',uid(url),dict(name=name,city=city,sector=sector,region="L'Oriental",profile_url=url,contact_status='not_collected'),url)
    url='https://www.odco.gov.ma/statistiques-odco/'
    for label,n,m,w,wm in [("L'Oriental",9115,99707,629,4647),('Marrakech-Safi',6671,100764,933,8642),('Fès-Meknès',6616,65881,761,6804),('Souss-Massa',6225,71663,1154,15755),('Drâa-Tafilalet',6198,80872,590,8573),('Casablanca-Settat',6033,100957,686,4571),('Tanger-Tétouan-Al Hoceima',5918,64172,599,5304),('Rabat-Salé-Kénitra',5448,68606,525,3629),('Béni Mellal-Khénifra',5140,83944,576,5092),('Laâyoune-Sakia El Hamra',3893,24441,888,5870),('Guelmim-Oued Noun',3464,23982,582,4230),('Dakhla-Oued Ed Dahab',594,3980,104,616),('TOTAL',65315,788969,8027,73733)]:
        put('statistics',uid('region',label),dict(dimension='region',label=label,cooperatives=n,members=m,women_cooperatives=w,women_members=wm),url)
    for name,kind,services,url in [('Centre TAWSNA','direct',['formation','qualite','marketing','gestion'],'https://centretawsna.com/'),('Cooprise','direct',['financement','creation_web','ecommerce','formation'],'https://cooprise.ma/pages/faq.php'),('MADI WEB','indirect',['creation_web','ecommerce','data'],'https://madiweb.ma/regions/oriental/'),('StudioWeb','indirect',['creation_web','ecommerce'],'https://studioweb.ma/tarifs')]:
        put('competitors',uid(name),dict(name=name,kind=kind,scope='Maroc',services=services),url)
    for name,url,typ,offers in [('MADI WEB','https://madiweb.ma/regions/oriental/','promotional_snapshot',[('Présence',790),('Business',1490),('Réservation',2490),('Boutique',2990)]),('StudioWeb','https://studioweb.ma/tarifs','starting_at',[('Essentiel',2990),('Business',4990)])]:
        for offer,amount in offers: put('prices',uid(name,offer,amount),dict(competitor=name,offer=offer,amount=amount,currency='MAD',price_type=typ,billing_period='project',tax_status='unknown',evidence='Prix public relevé; périmètre et conditions à revérifier.'),url)
    url='https://ijias.issr-journals.org/abstract.php?article=IJIAS-15-081-07'
    for category,paraphrase in [('financement','Contraintes de financement dans les quatre coopératives étudiées.'),('gestion_administrative','Difficultés de gestion financière et comptable dans cet échantillon.'),('commercialisation','Problèmes de communication et d’accès aux débouchés.'),('digitalisation','Retard technologique observé dans cet échantillon.')]:
        put('needs',uid(url,category),dict(category=category,evidence=paraphrase,scope='Maroc – échantillon de 4 coopératives',publication_year=2015,source_name='Étude IJIAS – outils de gestion',review_status='manual_paraphrase_historical'),url)
