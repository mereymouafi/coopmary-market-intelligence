"""Coopmary decision dashboard. Drop into the existing project root."""
from pathlib import Path
from datetime import datetime, timezone
import html
import json
import subprocess
import sys
import os
import threading
from urllib.parse import urlsplit
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
import pandas as pd
import streamlit as st
from coopmary.quality import curate, province_for

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data' / 'processed'
RUNS = ROOT / 'data' / 'runs'
load_dotenv(ROOT / '.env')
DB_URL = os.getenv('DATABASE_URL', '')
CLOUD = DB_URL.startswith(('postgresql://', 'postgresql+'))

@st.cache_resource
def cloud_engine():
    return create_engine(DB_URL, pool_pre_ping=True, pool_size=2, max_overflow=2,
                         connect_args={'connect_timeout': 15}, hide_parameters=True)

@st.cache_resource
def refresh_lock():
    return threading.Lock()
SCHEMA = {
    'cooperatives': 'id name city region sector description profile_url website_url contact_status source_url collected_at method',
    'digital_audits': 'id cooperative_id name website_url status https mobile_viewport title_present meta_description catalog_signal commerce_signal whatsapp_signal social_links source_url collected_at method',
    'website_candidates': 'id cooperative_id name candidate_url title review_status source_url collected_at method',
    'needs': 'id category evidence scope publication_year source_name review_status source_url collected_at method',
    'competitors': 'id name kind scope services source_url collected_at method',
    'prices': 'id competitor offer amount currency price_type billing_period tax_status evidence source_url collected_at method',
    'statistics': 'id dimension label cooperatives members women_cooperatives women_members source_url collected_at method',
    'issues': 'id pipeline source_url error collected_at method',
}
BASE_TABLES = tuple(SCHEMA)
SCHEMA.update({
 'institutional_documents':'id institution title scope document_type publication_date reference_period review_status parent_url source_url collected_at method',
 'institutional_indicators':'id institution indicator scope reference_period value unit evidence review_status source_url collected_at method',
 'institutional_evidence':'id institution title scope topic page evidence review_status source_url collected_at method',
 'directory_listings':'id institution name city province region sector product profile_url cooperative_id review_status source_url collected_at method',
 'discovery_attempts':'id cooperative_id name status source_url collected_at method',
 'institutional_table_rows':'id institution title scope sheet row_number row_json review_status source_url collected_at method',
 'quality_runs':'id summary_json collected_at method',
 'quality_flags':'id run_id table_name record_id field reason severity source_url collected_at method',
 'record_history':'id table_name record_id record_json source_url collected_at method',
})
NAMES = {'cooperatives':'Annuaire des coopératives','statistics':'Statistiques ODCO','needs':'Besoins documentés','competitors':'Concurrence et tarifs','digital':'Audit des sites connus','discover':'Recherche de présence digitale (Tavily)','topcoop':'Annuaire Top Coop — Oriental','terroir':'Terroir de l’Oriental','hcp':'HCP — données économiques et territoriales','finances':'Ministère des Finances — publications','mtaess':'Ministère Artisanat & ESS — programmes','odco_news':'ODCO — publications et registre','onssa':'ONSSA — listes sanitaires','opendata':'Open Data Maroc — catalogue','procurement':'Marchés publics — catalogue officiel','coopmarketplace':'CoopMarketplace — Oriental','agence_oriental':'Agence de l’Oriental','chambre_artisanat':'Chambre d’Artisanat — sources officielles'}
CATS = {'financement':'Financement','commercialisation':'Commercialisation','gestion_administrative':'Gestion administrative','digitalisation':'Digitalisation','formation':'Formation','production':'Production','logistique':'Logistique','marches_publics':'Marchés publics'}
LABELS = {'name':'Nom','city':'Ville','region':'Région','sector':'Secteur','description':'Description','profile_url':'Fiche publique','website_url':'Site web','contact_status':'Contact','source_url':'Source','collected_at':'Collecté le (UTC)','method':'Méthode','category':'Catégorie','evidence':'Élément de preuve','scope':'Périmètre','publication_year':'Année de publication','source_name':'Document','review_status':'Statut de validation','kind':'Type','services':'Services détectés','competitor':'Organisation','offer':'Offre','amount':'Montant','currency':'Devise','price_type':'Type de tarif','billing_period':'Périodicité détectée','tax_status':'TVA','label':'Libellé','cooperatives':'Coopératives','members':'Adhérents','women_cooperatives':'Coopératives féminines','women_members':'Adhérentes (coop. féminines)','candidate_url':'Lien candidat','title':'Titre','status':'Statut','pipeline':'Collecte','error':'Incident','cooperative_id':'Identifiant coopérative','https':'HTTPS','mobile_viewport':'Affichage mobile','meta_description':'Description SEO','catalog_signal':'Catalogue','commerce_signal':'Vente en ligne','whatsapp_signal':'WhatsApp','social_links':'Liens sociaux'}
LABELS.update({'institution':'Institution','province':'Province','product':'Produit','document_type':'Format','publication_date':'Date de publication','reference_period':'Période de référence','indicator':'Indicateur','value':'Valeur','unit':'Unité','topic':'Thème','page':'Page PDF','parent_url':'Page catalogue'})
NUMERIC = {'value','cooperatives','members','women_cooperatives','women_members','publication_year','amount'}

def cloud_error_code(exc):
    # Only allowlisted diagnostics; never display URL, SQL, exception text or secrets.
    original = getattr(exc, 'orig', exc)
    state = getattr(original, 'sqlstate', None)
    message = str(original).lower()
    if state == '28P01' or 'password authentication failed' in message:
        return 'AUTH_PASSWORD'
    if state == '42501' or 'permission denied' in message:
        return 'PERMISSION'
    if state == '42P01' or ('relation' in message and 'does not exist' in message):
        return 'TABLE_MISSING'
    if 'tenant or user not found' in message:
        return 'POOLER_USER'
    if 'timeout' in message or 'timed out' in message:
        return 'TIMEOUT'
    if 'could not translate host' in message or 'name resolution' in message:
        return 'DNS'
    if 'ssl' in message or 'certificate' in message:
        return 'TLS'
    if 'connection refused' in message or 'network is unreachable' in message:
        return 'NETWORK'
    if isinstance(exc, (TypeError, ValueError)):
        return 'TYPE_OR_VALUE'
    if isinstance(exc, ImportError):
        return 'DRIVER_IMPORT'
    if state and isinstance(state, str) and len(state) == 5 and state.isascii() and state.isalnum():
        return 'SQLSTATE_' + state
    return 'OTHER'


def cloud_frame(rows, cols):
    # Normalize scalar text values before pandas infers column types.
    return pd.DataFrame.from_records([
        {c: row[c] if c in NUMERIC else ('' if row[c] is None else str(row[c]))
         for c in cols} for row in rows
    ], columns=cols)


def read_table(name):
    cols = SCHEMA[name].split()
    if CLOUD:
        stage = 'connexion'
        try:
            with cloud_engine().connect() as conn:
                stage = 'requete'
                rows = conn.execute(text(f'SELECT * FROM public.{name} ORDER BY id')).mappings().all()
            stage = 'formatage'
            df = cloud_frame(rows, cols)
        except Exception as exc:
            code = cloud_error_code(exc)
            diagnostic = f'COOPMARY_DB | table={name} | etape={stage} | code={code}'
            print(diagnostic, flush=True)
            st.error('Base partagée indisponible. Aucune donnée de remplacement affichée.')
            st.code(diagnostic, language=None)
            st.stop()
    else:
        path = DATA / (name + '.csv')
        if not path.exists(): return pd.DataFrame(columns=cols)
        try:
            df = pd.read_csv(path, encoding='utf-8-sig', dtype=str, keep_default_na=False)
        except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeError):
            st.warning(f'Export {name} illisible : relancer la collecte concernée.')
            return pd.DataFrame(columns=cols)
    df = df.reindex(columns=cols, fill_value='')
    df = df[~df.method.isin(['synthetic_fixture','demo','fixture'])].copy()
    for col in set(cols) & NUMERIC:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    return df

def latest(df):
    dates = pd.to_datetime(df.collected_at, errors='coerce', utc=True)
    return dates.max().strftime('%d/%m/%Y %H:%M UTC') if dates.notna().any() else 'Non disponible'

def fmt(n):
    return '—' if pd.isna(n) else f'{int(n):,}'.replace(',', ' ')

def metric_value(row, key):
    return row.iloc[0][key] if not row.empty else float('nan')

def show_table(df, cols, key, export=True):
    frame = df.loc[:, [c for c in cols if c in df.columns]].rename(columns=LABELS)
    links = {LABELS[c]: st.column_config.LinkColumn(LABELS[c], display_text='Ouvrir') for c in ('source_url','profile_url','website_url','candidate_url') if c in cols}
    st.dataframe(frame, hide_index=True, use_container_width=True, column_config=links)
    if export and not frame.empty:
        safe = frame.apply(lambda s:s.map(lambda v:"'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v))
        st.download_button('Télécharger le tableau CSV',safe.to_csv(index=False).encode('utf-8-sig'),f'coopmary_{key}.csv','text/csv',key='export_'+key)

def local_reports():
    out=[]
    for p in sorted(RUNS.glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        try: out.append(json.loads(p.read_text(encoding='utf-8')))
        except (OSError,ValueError): continue
    return out

def load_reports():
    if not CLOUD:
        return local_reports()
    try:
        with cloud_engine().connect() as conn:
            records=conn.execute(text('SELECT report_json FROM collection_runs ORDER BY finished_at DESC')).scalars().all()
        return [json.loads(r) for r in records]
    except Exception:
        st.warning('Historique des collectes partagé indisponible.')
        return []

def save_reports(reports):
    if not CLOUD or not reports:
        return
    with cloud_engine().begin() as conn:
        for r in reports:
            conn.execute(text('INSERT INTO collection_runs (id, finished_at, report_json) VALUES (:id, :finished_at, :report_json) ON CONFLICT (id) DO NOTHING'), {'id':r['run_id'],'finished_at':r.get('finished_at',''),'report_json':json.dumps(r,ensure_ascii=False)})

def refresh(commands, max_coverage, limit):
    lock = refresh_lock()
    if not lock.acquire(blocking=False):
        return [('Actualisation', 'Une autre actualisation est déjà en cours.')]
    try:
        return _refresh(commands, max_coverage, limit)
    finally:
        lock.release()

def _refresh(commands, max_coverage, limit):
    # Fixed allowlist, no shell, existing virtual environment and database.
    results=[]
    for command in commands:
        before={p.name for p in RUNS.glob('*.json')}
        args=[sys.executable,str(ROOT/'main.py'),command]
        if command=='cooperatives': args+=['--max-profiles','10000']
        if command=='digital': args+=['--max-audits','10000']
        if command=='discover': args+=['--search-limit',str(limit)]
        if max_coverage: args+=['--max-coverage']
        with st.spinner('Actualisation : '+NAMES[command]+'…'):
            try:
                proc=subprocess.run(args,cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace',timeout=7200,check=False)
                reports=[r for r in local_reports() if str(r.get('run_id'))+'.json' not in before and r.get('command')==command]
                history_error=False
                try:
                    save_reports(reports)
                except Exception:
                    history_error=True
                steps=reports[0].get('pipelines',[]) if reports else []
                review=history_error or proc.returncode!=0 or not steps or any(s.get('status')!='completed' for s in steps)
                results.append((NAMES[command], 'À contrôler (collecte partielle possible)' if review else 'Exécution terminée'))
            except (OSError,subprocess.TimeoutExpired): results.append((NAMES[command],'Interrompue ; vérifier les données conservées'))
    return results

st.set_page_config(page_title='Coopmary | Intelligence de marché',page_icon='📊',layout='wide')

# COOPMARY_EXECUTIVE_DESIGN_V1
st.markdown('<style>\n:root { --cm-accent: #34D399; --cm-line: #303A43; --cm-panel: #1B2229; }\n[data-testid="stAppViewContainer"] .block-container {\n    max-width: 1500px; padding-top: 2.2rem; padding-bottom: 3rem;\n}\n[data-testid="stSidebar"] { border-right: 1px solid var(--cm-line); }\n[data-testid="stSidebar"] [data-testid="stSidebarContent"] { padding-top: .35rem; }\nh1 { font-size: clamp(1.65rem, 3vw, 2.45rem) !important; letter-spacing: -.045em; font-weight: 650 !important; }\nh2, h3 { letter-spacing: -.025em; font-weight: 600 !important; }\n[data-testid="stMetric"] {\n    background: var(--cm-panel); border: 1px solid var(--cm-line);\n    border-radius: 12px; padding: 17px 18px; min-height: 116px;\n    box-sizing: border-box;\n}\n[data-testid="stMetricLabel"] { opacity: .86; }\n[data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; font-size: clamp(1.3rem, 2.2vw, 2.05rem); font-weight: 650; letter-spacing: -.035em; }\n[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 12px; }\n[data-testid="stTabs"] [role="tablist"] { gap: .65rem; border-bottom: 1px solid var(--cm-line); }\n[data-testid="stTabs"] [role="tab"] { font-size: .86rem; }\n[data-testid="stTabs"] [role="tab"][aria-selected="true"] { color: var(--cm-accent); }\n[data-testid="stDataFrame"] { border-radius: 10px; }\n.cm-brand { color: #6EE7B7; font-size: .76rem; font-weight: 700; letter-spacing: .15em; text-transform: uppercase; margin-bottom: .65rem; }\n.cm-sidebrand { color: #F1F5F9; font-size: 1.1rem; font-weight: 650; letter-spacing: -.03em; margin-bottom: .35rem; }\n.cm-sidebrand span { color: #34D399; }\n.cm-preview { color: #A6B5B0; font-size: .73rem; margin-bottom: 1.2rem; }\n</style><div class="cm-brand">COOPMARY / OBSERVATOIRE</div>', unsafe_allow_html=True)
st.sidebar.markdown('<div class="cm-sidebrand"><span>◆</span> Coopmary Consulting</div><div class="cm-preview">OBSERVATOIRE · MAROC &amp; ORIENTAL</div>', unsafe_allow_html=True)

# COOPMARY_HIDE_TOOLBAR
st.markdown('<style>[data-testid=stToolbar], #MainMenu, [data-testid=stAppDeployButton] {display:none !important;}</style>', unsafe_allow_html=True)
st.title('Intelligence de marché')
st.caption('Observatoire des coopératives · Aide à la décision · Maroc et Oriental')
with st.sidebar:
    st.header('Actualisation des données')
    st.caption('Relance les collectes existantes. Une connexion Internet est nécessaire.')
    st.caption('Stockage : PostgreSQL partagé' if CLOUD else 'Stockage : exports locaux')
    selected=st.multiselect('Sources à actualiser',list(NAMES),default=['cooperatives','statistics','topcoop','terroir','hcp','finances','mtaess','odco_news','onssa','opendata','procurement','competitors','needs','digital'],format_func=NAMES.get)
    max_coverage=st.checkbox('Couverture étendue — priorité Oriental',value=True)
    st.caption('Collecte sans Gemini. Le mode étendu parcourt davantage de pages et documents ; les limites et autorisations des sites restent respectées.')
    limit=st.slider('Nombre de coopératives dont la présence digitale sera recherchée',1,20,5,disabled='discover' not in selected)
    if 'discover' in selected: st.caption('Utilise votre quota Tavily ; résultats non vérifiés.')
    refresh_allowed = not CLOUD or os.getenv('COOPMARY_ENABLE_REFRESH', '').lower() == 'true'
    if not refresh_allowed:
        st.info('Actualisation désactivée en mode partagé. Collecte et publication depuis le poste administrateur.')
    if st.button('Actualiser les sources sélectionnées',type='primary',disabled=not selected or not refresh_allowed,use_container_width=True) and refresh_allowed:
        ordered=[c for c in ['cooperatives','topcoop','terroir','coopmarketplace','agence_oriental','chambre_artisanat','statistics','odco_news','hcp','finances','mtaess','onssa','opendata','procurement','needs','competitors','discover','digital'] if c in selected]
        st.session_state['refresh_results']=refresh(ordered,max_coverage,limit)
        st.rerun()
    if st.button('Recharger les données',use_container_width=True): st.rerun()
    for label,result in st.session_state.get('refresh_results',[]):
        st.caption(f'{label} : {result}')
    st.caption('Les anciens enregistrements sont conservés par le collecteur. Une actualisation ne garantit ni exhaustivité ni disparition des fiches obsolètes.')

coops,audits,candidates,needs,comp,prices,stats,issues=[read_table(t) for t in BASE_TABLES]
inst_docs,inst_ind,inst_evidence,listings,attempts=[read_table(t) for t in ('institutional_documents','institutional_indicators','institutional_evidence','directory_listings','discovery_attempts')]
# Analytics use deterministic rules; original observations remain in storage.
raw_frames={'cooperatives':coops,'needs':needs,'prices':prices,'statistics':stats,'institutional_indicators':inst_ind}
quality_frames={}; quality_events=[]
for table,raw in raw_frames.items():
    quality_frames[table],events=curate(table,raw); quality_events.extend(events)
coops,needs,prices,stats,inst_ind=[quality_frames[t] for t in ('cooperatives','needs','prices','statistics','institutional_indicators')]
if not raw_frames['statistics'].empty and stats.empty:
    st.error('Tableau ODCO incohérent : indicateurs masqués. Consultez Qualité des données ; les lignes originales sont conservées.')
listing_records=listings.to_dict('records')
coops['province']=[province_for(r,listing_records) for r in coops.to_dict('records')]
inst_rows=read_table('institutional_table_rows')
quality_runs=read_table('quality_runs')
archived=read_table('record_history')
# Remove duplicate audit rows for duplicate prospect observations from headline counts.
audits=audits[audits.cooperative_id.isin(coops.id)].copy()
regions=stats[(stats.dimension=='region') & (stats.label.str.upper()!='TOTAL')].drop_duplicates('label')
sectors=stats[(stats.dimension=='sector') & (stats.label.str.upper()!='TOTAL')].drop_duplicates('label')
national=stats[(stats.dimension=='region') & (stats.label.str.upper()=='TOTAL')]
if national.empty: national=stats[(stats.dimension=='sector') & (stats.label.str.upper()=='TOTAL')]
orient=regions[regions.label.str.casefold().str.contains('oriental',regex=False)]
total=metric_value(national,'cooperatives'); local=metric_value(orient,'cooperatives')
coverage=len(coops)/local*100 if pd.notna(local) and local>0 else None
share=local/total*100 if pd.notna(local) and pd.notna(total) and total>0 else None
verified=audits[audits.status=='audited_homepage']
unknown=audits[audits.status=='unknown_no_verified_website']
latest_stats=latest(stats)
if stats.empty: st.warning('Aucune statistique disponible. Actualisez les statistiques ODCO.')
st.caption(f'Statistiques ODCO — dernière collecte : {latest_stats}. Année de référence non enregistrée par le collecteur.')
new_totals=inst_ind[(inst_ind.institution=='odco') & (inst_ind.indicator=='Coopératives inscrites au registre central')]
if not new_totals.empty:
    with st.expander('Autres effectifs officiels datés — ne pas mélanger les périodes'):
        show_table(new_totals,['reference_period','scope','value','unit','source_url'],'odco_dated_totals')
        st.caption('Le ratio Oriental/Maroc utilise uniquement le tableau ODCO cohérent, pas ces effectifs datés séparément.')
a,b,c,d=st.columns(4)
a.metric('Coopératives au Maroc',fmt(total)); b.metric('Coopératives en Oriental',fmt(local)); c.metric('Fiches de prospection',fmt(len(coops))); d.metric('Sites web audités',fmt(len(verified)))
st.caption('Population potentielle ≠ clients confirmés. Les fiches ci-dessus sont des observations du tableau de bord historique, pas des groupes dédupliqués. Consultez Analyse validée pour les groupes provisoires. Les données affichées proviennent de la base partagée ou des exports locaux, sans données de démonstration.')
tabs=st.tabs(['Vue stratégique','Marché & secteurs','Prospection','Besoins & offres','Concurrence & tarifs','Présence digitale','Sources & qualité','Analyse de l’Oriental','Analyse par source','Qualité des données','Analyse validée','Simulation financière'])

with tabs[0]:
    st.subheader('Panorama du marché')
    cm_left, cm_right = st.columns(2, gap='medium')
    with cm_left:
        with st.container(border=True):
            st.markdown('**Répartition régionale · Top 5**')
            st.caption('Effectifs ODCO du tableau national par région')
            cm_regions = regions.dropna(subset=['cooperatives']).nlargest(5, 'cooperatives')
            if not cm_regions.empty:
                st.bar_chart(cm_regions.set_index('label')['cooperatives'], horizontal=True, color='#34D399')
            else:
                st.caption('Données non disponibles.')
    with cm_right:
        with st.container(border=True):
            st.markdown('**Secteurs nationaux · Top 5**')
            st.caption('Effectifs ODCO par secteur — Maroc, pas uniquement Oriental')
            cm_sectors = sectors.dropna(subset=['cooperatives']).nlargest(5, 'cooperatives')
            if not cm_sectors.empty:
                st.bar_chart(cm_sectors.set_index('label')['cooperatives'], horizontal=True, color='#6EE7B7')
            else:
                st.caption('Données non disponibles.')
    st.caption('Deux ventilations du même marché national : ne pas additionner les effectifs. Année de référence non enregistrée par le collecteur.')
    st.subheader('Où concentrer les efforts commerciaux ?')
    x,y,z=st.columns(3)
    x.metric('Poids de l’Oriental dans le marché national',f'{share:.2f} %' if share is not None else '—')
    y.metric('Couverture de notre base de prospects',f'{coverage:.2f} %' if coverage is not None else '—')
    z.metric('Coopératives féminines ciblables en Oriental',fmt(metric_value(orient,'women_cooperatives')))
    st.caption('Notre base actuelle couvre une partie limitée du marché ; elle sera enrichie progressivement à partir de nouvelles sources. Couverture indicative = fiches collectées / effectif ODCO Oriental ; dates, périmètres et doublons inter-annuaires peuvent différer. Les coopératives féminines constituent un segment potentiel, non des clientes confirmées.')
    st.markdown('**Pistes de services à tester**')
    offers=[('Gestion administrative & marchés publics',['gestion_administrative','marches_publics'],'Proposer un diagnostic de gestion, puis un accompagnement adapté.'),('Marketing digital',['commercialisation'],'Tester un catalogue, une identité visuelle et une offre réseaux sociaux.'),('Formation',['formation','gestion_administrative'],'Interroger les responsables sur leurs besoins de formation.'),('Web, digitalisation & IA',['digitalisation','production','logistique'],'Tester la valeur d’un site vitrine ou d’un outil de gestion simple.')]
    for label,categories,action in offers:
        evidence=needs[needs.category.isin(categories)]
        with st.container(border=True):
            st.markdown('**'+label+'**')
            st.caption(f'{evidence.source_url.replace("",pd.NA).nunique()} source(s) documentaire(s) candidate(s) · Hypothèse à valider sur le terrain')
            st.write(action)
    st.subheader('Scénario de chiffre d’affaires — hypothèses modifiables')
    p,q,r=st.columns(3)
    prospects=p.number_input('Prospects contactés / mois',min_value=0,value=20,step=5)
    rate=q.number_input('Taux de conversion supposé (%)',min_value=0.0,max_value=100.0,value=10.0,step=1.0)
    price=r.number_input('Panier moyen supposé (MAD)',min_value=0,value=1500,step=100)
    st.metric('CA mensuel brut simulé',f'{prospects*rate/100*price:,.0f} MAD'.replace(',',' '))
    st.caption('Simulation illustrative, non prévision : hors coûts, taxes et impayés. Les valeurs ne sont pas des observations de marché.')

with tabs[1]:
    st.subheader('Répartition géographique')
    if not regions.empty: st.bar_chart(regions.sort_values('cooperatives',ascending=False).set_index('label')['cooperatives'],horizontal=True)
    show_table(regions.sort_values('cooperatives',ascending=False),['label','cooperatives','members','women_cooperatives','women_members','source_url'],'regions')
    st.subheader('Secteurs au niveau national')
    if not sectors.empty: st.bar_chart(sectors.nlargest(10,'cooperatives').set_index('label')['cooperatives'],horizontal=True)
    show_table(sectors.sort_values('cooperatives',ascending=False),['label','cooperatives','members','women_cooperatives','source_url'],'secteurs')
    st.info('Les tableaux nationaux par secteur et par région décrivent la même population. Ne pas les additionner. La répartition sectorielle propre à l’Oriental n’est pas disponible ici.')

with tabs[2]:
    st.subheader('Identifier des coopératives à contacter')
    x,y=st.columns(2)
    cities=x.multiselect('Villes',sorted(set(coops.city)-{''}))
    sector_filter=y.multiselect('Secteurs',sorted(set(coops.sector)-{''}))
    term=st.text_input('Rechercher une coopérative')
    subset=coops.copy()
    if cities: subset=subset[subset.city.isin(cities)]
    if sector_filter: subset=subset[subset.sector.isin(sector_filter)]
    if term: subset=subset[subset.name.str.contains(term,case=False,regex=False)]
    st.metric('Fiches correspondant aux filtres',len(subset))
    if not subset.empty: st.bar_chart(subset.city.replace('','Non renseignée').value_counts().head(12),horizontal=True)
    show_table(subset,['name','city','sector','description','profile_url','website_url','contact_status','collected_at'],'prospects')
    st.caption('Annuaire partiel ; les coordonnées non collectées ne sont pas inventées.')

with tabs[3]:
    st.subheader('Besoins documentés et idées d’offres')
    st.caption('Les mentions sont des candidats, pas des enquêtes clients. Plusieurs mentions peuvent provenir du même document.')
    x,y=st.columns(2)
    x.metric('Mentions candidates',len(needs)); y.metric('Sources distinctes',needs.source_url.replace('',pd.NA).nunique())
    filtered=needs.copy(); cat=st.multiselect('Catégories',sorted(set(needs.category)-{''}),format_func=lambda k:CATS.get(k,k))
    if cat: filtered=filtered[filtered.category.isin(cat)]
    count=filtered[filtered.source_url!=''].drop_duplicates(['category','source_url']).groupby('category').size().rename(index=CATS)
    if not count.empty: st.bar_chart(count,horizontal=True); st.caption('Nombre de sources distinctes par catégorie, pas nombre de coopératives affectées.')
    filtered=filtered.assign(category=filtered.category.map(lambda k:CATS.get(k,k)))
    show_table(filtered,['category','evidence','source_name','publication_year','scope','review_status','method','source_url'],'besoins')
    st.warning('Les résultats de 2015 restent des indices historiques, pas une mesure de la demande actuelle. Vérifier la pertinence avec des entretiens récents.')

with tabs[4]:
    st.subheader('Cartographie de la concurrence')
    st.caption('Organisations détectées, y compris institutions et projets non confirmés : elles ne sont pas toutes des concurrents commerciaux.')
    show_table(comp,['name','kind','scope','services','source_url','collected_at'],'concurrence')
    st.subheader('Tarifs publics détectés — à vérifier')
    x,y=st.columns(2)
    companies=x.multiselect('Organisations',sorted(set(prices.competitor)-{''}))
    periods=y.multiselect('Périodicité détectée',sorted(set(prices.billing_period)-{''}))
    p=prices.copy()
    if companies: p=p[p.competitor.isin(companies)]
    if periods: p=p[p.billing_period.isin(periods)]
    show_table(p,['competitor','offer','amount','currency','billing_period','tax_status','price_type','evidence','source_url','collected_at'],'tarifs')
    st.warning('Tarifs candidats : périodicité et périmètre peuvent être mal détectés. Ne pas calculer de moyenne globale ni comparer des abonnements à des projets sans validation.')

with tabs[5]:
    st.subheader('Diagnostic de présence digitale')
    x,y,z=st.columns(3)
    x.metric('Sites audités',len(verified)); y.metric('Site non vérifié',len(unknown)); z.metric('Liens candidats',len(candidates))
    st.info('Un site non vérifié ne signifie pas absence de site. Les annuaires tiers ne prouvent pas une présence officielle.')
    if not audits.empty:
        labels={'audited_homepage':'Page auditée','unknown_no_verified_website':'Site inconnu','fetch_failed_or_blocked':'Collecte échouée ou bloquée'}
        st.bar_chart(audits.status.map(lambda k:labels.get(k,k)).value_counts(),horizontal=True)
    show_table(audits,['name','status','website_url','mobile_viewport','meta_description','catalog_signal','commerce_signal','whatsapp_signal','collected_at'],'audits')
    st.subheader('Liens à vérifier')
    show_table(candidates,['name','title','candidate_url','review_status','collected_at'],'liens')

with tabs[6]:
    st.subheader('Fraîcheur et traçabilité')
    frames={'Annuaire':coops,'Statistiques ODCO':stats,'Besoins':needs,'Concurrence':comp,'Tarifs':prices,'Audits':audits,'Liens candidats':candidates,'Documents institutionnels':inst_docs,'Indicateurs institutionnels':inst_ind,'Passages candidats':inst_evidence,'Fiches des annuaires supplémentaires':listings,'Recherches digitales effectuées':attempts}
    st.dataframe(pd.DataFrame([{'Jeu de données':k,'Lignes':len(v),'Dernière collecte (UTC)':latest(v),'Sources distinctes':v.source_url.replace('',pd.NA).nunique()} for k,v in frames.items()]),hide_index=True,use_container_width=True)
    if pd.notna(total):
        for label,frame in [('régions',regions),('secteurs',sectors)]:
            s=frame.cooperatives.sum(min_count=1)
            if pd.notna(s):
                (st.success if s==total else st.warning)(f'Contrôle total {label} : {fmt(s)} / {fmt(total)}')
    st.caption('La date de collecte indique quand une ligne a été récupérée, pas quand sa valeur a été publiée. Les incidents peuvent dater d’une ancienne exécution.')
    show_table(issues,['pipeline','error','source_url','collected_at'],'incidents')
    reports=load_reports()[:15]
    if reports:
        st.subheader('Dernières exécutions')
        st.dataframe(pd.DataFrame([{'Collecte':r.get('command'),'Fin (UTC)':r.get('finished_at'),'Résultat':', '.join(s.get('status','?') for s in r.get('pipelines',[]))} for r in reports]),hide_index=True,use_container_width=True)
    st.markdown('[Source officielle : ODCO](https://www.odco.gov.ma/statistiques-odco/)')

# Dedicated regional view. All counts are derived from current local exports.
with tabs[7]:
    st.header('Analyse de l’Oriental')
    st.caption('Tableau de bord territorial · Marché, prospection, besoins et potentiel commercial')
    def regional_scope(series):
        return series.fillna('').astype(str).str.casefold().str.replace('’', "'", regex=False).str.strip().isin(["l'oriental",'oriental','orient','région de l\'oriental','region de l\'oriental'])
    local_coops=coops[regional_scope(coops.region)].drop_duplicates('id').copy()
    local_ids=set(local_coops.id)-{''}
    local_audits=audits[audits.cooperative_id.isin(local_ids)].sort_values('collected_at').drop_duplicates('cooperative_id',keep='last')
    local_candidates=candidates[candidates.cooperative_id.isin(local_ids)]
    local_needs=needs[regional_scope(needs.scope)]
    local_comp=comp[regional_scope(comp.scope)]
    local_prices=prices[prices.competitor.isin(local_comp.name)]
    local_members=metric_value(orient,'members')
    local_women=metric_value(orient,'women_cooperatives')
    local_women_members=metric_value(orient,'women_members')
    local_coverage=len(local_coops)/local*100 if pd.notna(local) and local>0 else None
    women_share=local_women/local*100 if pd.notna(local_women) and pd.notna(local) and local>0 else None
    regional_rank=int((regions.cooperatives>local).sum())+1 if pd.notna(local) else None
    st.subheader('1. Taille du marché régional — données officielles ODCO')
    a,b,c,d=st.columns(4)
    a.metric('Coopératives en Oriental',fmt(local))
    b.metric('Adhérents',fmt(local_members))
    c.metric('Coopératives féminines',fmt(local_women))
    d.metric('Rang national',f'{regional_rank} / {len(regions)}' if regional_rank is not None else '—')
    a,b,c,d=st.columns(4)
    a.metric('Poids national',f'{share:.2f} %' if share is not None else '—')
    b.metric('Part de coopératives féminines',f'{women_share:.2f} %' if women_share is not None else '—')
    c.metric('Adhérentes des coop. féminines',fmt(local_women_members))
    d.metric('Adhérents par coopérative',f'{local_members/local:.1f}' if pd.notna(local_members) and pd.notna(local) and local>0 else '—')
    st.caption(f'Dernière collecte de la ligne Oriental : {latest(orient)}. Année de référence non enregistrée. Population potentielle, non clientèle confirmée.')
    st.markdown('[Statistiques officielles ODCO](https://www.odco.gov.ma/statistiques-odco/) · [Fiche territoriale de l’Oriental – Banque de projets ODCO](https://banqueprojetsodco.ma/la-region-de-loriental/)')
    st.subheader('2. Où prospecter ? — répartition des fiches collectées')
    a,b,c=st.columns(3)
    a.metric('Coopératives identifiées',len(local_coops))
    b.metric('Couverture indicative de la région',f'{local_coverage:.2f} %' if local_coverage is not None else '—')
    c.metric('Villes / localités renseignées',local_coops.city.str.strip().replace('',pd.NA).nunique())
    st.caption(f'Dernière collecte de fiches : {latest(local_coops)}. Les effectifs ci-dessous décrivent uniquement notre annuaire partiel, pas toutes les coopératives de l’Oriental.')
    if local_coops.empty:
        st.info('Aucune fiche de l’Oriental disponible. Sélectionnez « Annuaire des coopératives » dans les sources à actualiser.')
    else:
        local_coops['city_group']=local_coops.city.str.strip().replace('','Non renseignée')
        local_coops['sector_group']=local_coops.sector.str.strip().replace('','Non renseigné')
        a,b=st.columns(2)
        for column,field,label in [(a,'city_group','Villes et localités'),(b,'sector_group','Secteurs d’activité')]:
            with column:
                st.markdown('**'+label+'**')
                counts=local_coops[field].value_counts().rename_axis(label).reset_index(name='Fiches')
                st.bar_chart(counts.head(15).set_index(label)['Fiches'],horizontal=True)
                counts['Part des fiches (%)']=(counts['Fiches']/len(local_coops)*100).round(2)
                st.dataframe(counts,hide_index=True,use_container_width=True)
        st.markdown('**Croisement ville × secteur — opportunités de prospection**')
        matrix=pd.crosstab(local_coops.city_group,local_coops.sector_group)
        st.dataframe(matrix,use_container_width=True)
        st.caption('Ce tableau permet de choisir les déplacements et campagnes de prospection à partir des contacts identifiés ; il ne mesure pas la demande réelle.')
    if not local_coops.empty:
        st.subheader('Répartition des prospects par province')
        st.bar_chart(local_coops.province.replace('','Non renseignée / conflit').value_counts(),horizontal=True)
    st.info('Les totaux officiels détaillés par province et par secteur de l’Oriental ne sont pas disponibles dans les exports actuels. Les graphiques de l’annuaire ne les remplacent pas.')
    st.subheader('3. Prospection ciblée et présence digitale')
    a,b=st.columns(2)
    city_choice=a.multiselect('Filtrer par ville / localité',sorted(set(local_coops.city.str.strip())-{''}),key='orient_city')
    sector_choice=b.multiselect('Filtrer par secteur',sorted(set(local_coops.sector.str.strip())-{''}),key='orient_sector')
    search=st.text_input('Rechercher un nom de coopérative',key='orient_search')
    selected_local=local_coops.copy()
    if city_choice: selected_local=selected_local[selected_local.city.str.strip().isin(city_choice)]
    if sector_choice: selected_local=selected_local[selected_local.sector.str.strip().isin(sector_choice)]
    if search: selected_local=selected_local[selected_local.name.str.contains(search,case=False,regex=False)]
    selected_ids=set(selected_local.id)-{''}
    selected_audits=local_audits[local_audits.cooperative_id.isin(selected_ids)]
    selected_candidates=local_candidates[local_candidates.cooperative_id.isin(selected_ids)]
    a,b,c,d=st.columns(4)
    a.metric('Fiches sélectionnées',len(selected_local))
    b.metric('Sites audités',selected_audits.status.eq('audited_homepage').sum())
    c.metric('Site non vérifié',selected_audits.status.eq('unknown_no_verified_website').sum())
    d.metric('Fiches avec liens candidats',selected_candidates.cooperative_id.nunique())
    if not selected_local.empty:
        status_labels={'audited_homepage':'Site audité','unknown_no_verified_website':'Site non vérifié','fetch_failed_or_blocked':'Audit bloqué ou échoué'}
        status_map=selected_audits.set_index('cooperative_id').status.to_dict()
        url_map=selected_audits.set_index('cooperative_id').website_url.to_dict()
        selected_local['status']=selected_local.id.map(status_map).fillna('Audit non effectué').map(lambda k:status_labels.get(k,k))
        selected_local['website_url']=selected_local.id.map(url_map).replace('',pd.NA).fillna(selected_local.website_url)
        show_table(selected_local,['name','city','sector','status','profile_url','website_url','contact_status','collected_at'],'orient_prospects')
        if not selected_candidates.empty:
            with st.expander('Liens candidats à vérifier pour cette sélection'):
                show_table(selected_candidates,['name','candidate_url','review_status','collected_at'],'orient_links')
    st.caption('Site non vérifié ≠ absence de site. Confirmer les besoins et les coordonnées avant toute proposition commerciale.')
    st.subheader('4. Besoins et concurrence dans l’Oriental')
    a,b,c=st.columns(3)
    a.metric('Mentions locales à valider',len(local_needs))
    b.metric('Sources locales distinctes',local_needs.source_url.replace('',pd.NA).nunique())
    c.metric('Organisations repérées localement',len(local_comp))
    if not local_needs.empty:
        show_table(local_needs.assign(category=local_needs.category.map(lambda k:CATS.get(k,k))),['category','evidence','source_name','publication_year','review_status','source_url'],'orient_needs')
    else: st.info('Aucun besoin local documenté dans les exports actuels. Les études nationales ne sont pas automatiquement attribuées à l’Oriental.')
    if not local_comp.empty:
        show_table(local_comp,['name','kind','services','source_url','collected_at'],'orient_comp')
    else: st.info('Aucune organisation explicitement classée Oriental dans les exports.')
    if not local_prices.empty:
        with st.expander('Tarifs candidats des organisations locales'):
            show_table(local_prices,['competitor','offer','amount','currency','billing_period','tax_status','evidence','source_url'],'orient_prices')
    st.caption('Mentions, organismes et tarifs à vérifier. Le périmètre régional ne prouve pas qu’une organisation est un concurrent direct ni que son tarif est réservé à l’Oriental.')
    st.subheader('5. Simulation financière du marché régional')
    st.caption('Hypothèses modifiables : calculez le chiffre d’affaires et la contribution mensuelle d’une campagne commerciale, sans confondre scénario et prévision.')
    a,b,c=st.columns(3)
    n=a.number_input('Prospects contactés par mois',min_value=0,value=20,step=5,key='orient_n')
    r=b.number_input('Conversion supposée (%)',min_value=0.0,max_value=100.0,value=10.0,step=1.0,key='orient_r')
    p=c.number_input('Panier moyen HT (MAD)',min_value=0,value=1500,step=100,key='orient_p')
    a,b=st.columns(2)
    v=a.number_input('Coût variable par client (MAD)',min_value=0,value=500,step=100,key='orient_v')
    f=b.number_input('Charges fixes mensuelles (MAD)',min_value=0,value=1000,step=100,key='orient_f')
    clients=n*r/100; ca=clients*p; contribution=ca-clients*v-f
    a,b,c=st.columns(3)
    a.metric('Clients estimés / mois',f'{clients:.1f}')
    b.metric('CA mensuel simulé HT',f'{ca:,.0f} MAD'.replace(',',' '))
    c.metric('Solde mensuel simulé',f'{contribution:,.0f} MAD'.replace(',',' '))
    if p>v:
        import math
        st.write(f'Seuil de couverture des charges fixes : **{math.ceil(f/(p-v))} client(s) par mois** avec ces hypothèses.')
    else: st.warning('Le prix ne couvre pas le coût variable : aucun seuil de rentabilité positif dans ce scénario.')
    if n>len(local_coops): st.warning('Le volume mensuel saisi dépasse le nombre actuel de fiches régionales ; prévoir de nouvelles sources ou campagnes.')
    st.caption('Solde = CA HT − coûts variables − charges fixes. Hors fiscalité, financement, impayés et autres charges non saisies. Aucun montant n’est un tarif de marché observé.')
    st.subheader('Sources institutionnelles — Oriental')
    regional_ind=inst_ind[inst_ind.scope.str.casefold()=='oriental']
    if not regional_ind.empty:
        show_table(regional_ind,['institution','indicator','reference_period','value','unit','source_url','collected_at'],'oriental_institutional')
    else: st.info('Aucun indicateur régional supplémentaire extrait. Actualisez HCP et Ministère Artisanat & ESS.')
    if not listings.empty:
        st.subheader('Annuaire étendu par province')
        scoped=listings[listings.province!='']
        if not scoped.empty: st.bar_chart(scoped.groupby(['province','institution']).size().unstack(fill_value=0),horizontal=True)
        st.caption('Fiches par source, pas des coopératives uniques. Les rapprochements de noms restent à vérifier.')
        show_table(listings,['institution','name','province','city','product','sector','review_status','profile_url','source_url'],'oriental_extended')
    st.subheader('6. Actions commerciales à tester')
    st.write('Utilisez la répartition de votre annuaire pour organiser les visites, puis validez les besoins auprès des responsables de coopératives.')
    st.table(pd.DataFrame([
        ('Gestion administrative & marchés publics','Vérifier les difficultés de gestion, comptabilité et accès aux appels d’offres.'),
        ('Marketing digital','Tester la demande de catalogues, visibilité et commercialisation.'),
        ('Formation','Interroger les responsables sur leurs compétences et besoins de formation.'),
        ('Web, digitalisation & IA','Vérifier les sites et processus existants avant de proposer une solution.')],columns=['Pôle Coopmary','Action terrain à valider']))
    st.caption('Ces actions sont des hypothèses commerciales, pas des besoins confirmés pour chaque coopérative.')
    st.info('Pour actualiser cette analyse : utilisez les sources dans le menu de gauche. Les indicateurs se recalculent à partir des données actualisées. Le collecteur existant conserve les anciennes fiches et peut ignorer les profils déjà collectés.')

# Analyse indépendante des sources, sans fusion des populations statistiques.
SOURCE_CATALOG = {
    'odco': ('ODCO — Office du Développement de la Coopération', ('odco.gov.ma', 'banqueprojetsodco.ma'), 'https://www.odco.gov.ma/statistiques-odco/', 'Effectifs officiels, répartition géographique et sectorielle, programmes coopératifs.'),
    'hcp': ('HCP — Haut-Commissariat au Plan', ('hcp.ma',), 'https://www.hcp.ma/region-oriental/', 'Indicateurs territoriaux, emploi, démographie et économie régionale.'),
    'finances': ('Ministère de l’Économie et des Finances', ('finances.gov.ma',), 'https://www.finances.gov.ma/', 'Conjoncture, finances publiques et investissement.'),
    'mtaess': ('Ministère du Tourisme, de l’Artisanat et de l’Économie Sociale et Solidaire', ('mtaess.gov.ma',), 'https://mtaess.gov.ma/', 'Programmes d’appui, artisanat, tourisme et économie sociale et solidaire.'),
    'opendata': ('Portail Open Data Maroc', ('data.gov.ma',), 'https://www.data.gov.ma/', 'Jeux de données ouverts et ressources structurées.'),
    'procurement': ('Portail Marocain des Marchés Publics', ('marchespublics.gov.ma',), 'https://www.marchespublics.gov.ma/', 'Appels d’offres et opportunités de marchés publics.'),
    'coopmaroc': ('CoopMaroc — Annuaire', ('coopmaroc.com',), 'https://coopmaroc.com/', 'Fiches de prospection. Annuaire non exhaustif.'),
    'ijias': ('IJIAS — Publications scientifiques', ('issr-journals.org',), 'https://ijias.issr-journals.org/', 'Études et difficultés documentées. Vérifier la période et la portée.'),
    'topcoop': ('Top Coop Service — Oriental', ('topcoopservice.com',), 'https://topcoopservice.com/index.php/single-location/oriental/', 'Annuaire régional non exhaustif.'),
    'terroir': ('Terroir de l’Oriental', (), 'https://sites.google.com/view/terroiroriental/coop%C3%A9ratives', 'Produits du terroir et provinces.'),
    'onssa': ('ONSSA — Sécurité sanitaire', ('onssa.gov.ma',), 'https://www.onssa.gov.ma/', 'Listes et documents sanitaires ; aucune certification déduite automatiquement.'),
    'coopmarketplace': ('CoopMarketplace — ODCO', ('coopmarketplace.ma',), 'https://coopmarketplace.ma/cooperatives', 'Fiches publiques de coopératives ; couverture non exhaustive.'),
    'agence_oriental': ('Agence de l’Oriental', ('oriental.ma',), 'https://www.oriental.ma/', 'Programmes territoriaux et publications.'),
    'chambre_artisanat': ('Chambre d’Artisanat — sources officielles', ('mda.gov.ma',), 'https://mtaess.gov.ma/fr/chambres-dartisanat/', 'Informations institutionnelles ; pas un registre nominatif.'),
    'tavily': ('Tavily — Recherche de liens', ('tavily.com',), '', 'Liens candidats, et non preuve de présence officielle.'),
}

def source_key(url):
    try:
        parsed = urlsplit(str(url).strip())
        host = (parsed.hostname or '').lower().rstrip('.') if parsed.scheme in ('https', 'http') else ''
    except ValueError:
        host = ''
    if not host:
        return 'unknown'
    if host=='sites.google.com' and parsed.path.startswith('/view/terroiroriental/'):
        return 'terroir'
    for key, (_, domains, _, _) in SOURCE_CATALOG.items():
        if any(host == d or host.endswith('.' + d) for d in domains):
            return key
    return 'domain:' + (host[4:] if host.startswith('www.') else host)

def source_label(key):
    if key in SOURCE_CATALOG:
        return SOURCE_CATALOG[key][0]
    return 'Source non renseignée' if key == 'unknown' else key.removeprefix('domain:')

def source_tables(frames, key, document=None):
    result = {}
    for name, df in frames.items():
        assigned = df['source_url'].map(source_key)
        if 'institution' in df.columns:
            assigned = df['institution'].where(df['institution'].isin(SOURCE_CATALOG), assigned)
        subset = df[assigned == key].copy()
        if document is not None:
            subset = subset[subset.source_url == document]
        result[name] = subset
    return result

with tabs[8]:
    st.header('Analyse par source')
    st.caption('Consultez les données de chaque organisme indépendamment. Les autres onglets restent inchangés.')
    source_frames = {'statistics':stats, 'cooperatives':coops, 'needs':needs, 'competitors':comp, 'prices':prices, 'digital_audits':audits, 'website_candidates':candidates, 'issues':issues,'institutional_documents':inst_docs,'institutional_indicators':inst_ind,'institutional_evidence':inst_evidence,'directory_listings':listings,'institutional_table_rows':inst_rows}
    source_names = {'statistics':'Statistiques', 'cooperatives':'Fiches de coopératives', 'needs':'Besoins documentés (candidats)', 'competitors':'Organisations', 'prices':'Tarifs candidats', 'digital_audits':'Audits digitaux', 'website_candidates':'Liens candidats', 'issues':'Incidents','institutional_documents':'Documents et publications','institutional_indicators':'Indicateurs extraits','institutional_evidence':'Passages à vérifier','directory_listings':'Fiches par annuaire','institutional_table_rows':'Lignes de fichiers officiels'}
    keys = set(SOURCE_CATALOG)
    for df in source_frames.values():
        keys.update(df.source_url.map(source_key).unique())
    keys = list(SOURCE_CATALOG) + sorted(keys - set(SOURCE_CATALOG), key=source_label)
    inventory = []
    for k in keys:
        fs = source_tables(source_frames, k)
        records = sum(len(f) for n,f in fs.items() if n != 'issues')
        combined = pd.concat([f[['collected_at']] for n,f in fs.items() if n != 'issues'], ignore_index=True)
        inventory.append({'Source':source_label(k),'Lignes collectées':records,'Dernière collecte (UTC)':latest(combined),'Incidents enregistrés':len(fs['issues']),'État':'Données disponibles' if records else 'Aucune donnée collectée'})
    with st.expander('Vue d’ensemble des sources et état de collecte', expanded=False):
        st.dataframe(pd.DataFrame(inventory), hide_index=True, use_container_width=True)
        st.caption('Les lignes comprennent des statistiques, des fiches et des mentions de nature différente. Leur nombre ne mesure pas la fiabilité ni la taille du marché.')
    k = st.selectbox('Choisir la source à analyser',keys,format_func=source_label,key='source_choice')
    st.subheader(source_label(k))
    if k in SOURCE_CATALOG:
        _,_,url,purpose = SOURCE_CATALOG[k]
        st.write(purpose)
        if url: st.markdown(f'[Consulter le site de référence]({url})')
    current = source_tables(source_frames,k)
    docs = sorted({u for f in current.values() for u in f.source_url if u})
    doc = st.selectbox('Document ou page à analyser', [None]+docs, format_func=lambda x: 'Toutes les pages de cette source' if x is None else x, key='source_document_'+k)
    fs = source_tables(source_frames,k,doc)
    combined = pd.concat([f[['collected_at','source_url']] for n,f in fs.items() if n != 'issues'],ignore_index=True)
    a,b,c=st.columns(3)
    a.metric('Lignes disponibles',len(combined)); b.metric('Pages sources distinctes',combined.source_url.replace('',pd.NA).nunique()); c.metric('Incidents enregistrés',len(fs['issues']))
    st.caption('Dernière collecte : '+latest(combined)+'. Date de collecte ≠ date de référence des chiffres.')
    if combined.empty:
        if k in ('hcp','finances','mtaess','opendata','procurement'):
            st.info('Aucune donnée collectée pour cette sélection. Sélectionnez la source dans le menu Actualisation. Un accès bloqué ou un format non reconnu peut empêcher la collecte.')
        else:
            st.info('Aucune donnée disponible pour cette sélection. Les anciennes collectes et les autres sources ne sont pas modifiées.')
    docs_rows=fs['institutional_documents']; ind_rows=fs['institutional_indicators']; evidence_rows=fs['institutional_evidence']; listing_rows=fs['directory_listings']
    if not ind_rows.empty:
        st.subheader('Indicateurs chiffrés extraits')
        st.caption('Règles explicites ; vérifiez le document, le périmètre et la période avant utilisation financière. Les observations contradictoires ne sont pas fusionnées.')
        for (indicator,scope,unit), group in ind_rows.groupby(['indicator','scope','unit']):
            st.markdown('**'+indicator+' — '+scope+' ('+unit+')**')
            if not group.reference_period.duplicated().any():
                st.bar_chart(group.sort_values('reference_period').set_index('reference_period')['value'])
            else: st.caption('Plusieurs sources ou valeurs pour une période : voir le tableau, sans agrégation.')
        show_table(ind_rows,['indicator','scope','reference_period','value','unit','evidence','review_status','source_url','collected_at'],'institution_indicators')
    if not docs_rows.empty:
        st.subheader('Publications et programmes repérés')
        st.caption('Un lien repéré n’est pas une publication analysée intégralement ni un financement encore ouvert.')
        show_table(docs_rows,['title','scope','document_type','review_status','source_url','collected_at'],'institution_documents')
    if not evidence_rows.empty:
        st.subheader('Éléments documentaires à contrôler')
        st.caption('Passages courts candidats, non indicateurs validés et non réponses au questionnaire.')
        show_table(evidence_rows,['title','scope','topic','page','evidence','review_status','source_url','collected_at'],'institution_evidence')
    if not listing_rows.empty:
        st.subheader('Fiches de l’annuaire régional')
        st.metric('Fiches repérées',len(listing_rows))
        if listing_rows.province.ne('').any(): st.bar_chart(listing_rows.province.replace('','Non renseignée').value_counts(),horizontal=True)
        show_table(listing_rows,['name','city','province','sector','product','review_status','profile_url','source_url','collected_at'],'institution_listings')
    if not fs['institutional_table_rows'].empty:
        st.subheader('Lignes de fichiers officiels — à interpréter')
        st.caption('Les cellules sont reproduites dans leur ordre d’origine ; aucun chiffre n’est attribué à un indicateur sans validation du tableau et de son unité.')
        show_table(fs['institutional_table_rows'],['title','scope','sheet','row_number','row_json','review_status','source_url','collected_at'],'source_tabular')
    ss = fs['statistics']
    if not ss.empty:
        st.subheader('Statistiques de cette source')
        if k == 'odco':
            # Avoid mixing multiple statistical pages or duplicate totals.
            for url, group in ss.groupby('source_url',dropna=False):
                st.caption(str(url))
                national_rows = group[(group.dimension=='region') & (group.label.str.upper()=='TOTAL')]
                if national_rows.empty: national_rows = group[(group.dimension=='sector') & (group.label.str.upper()=='TOTAL')]
                regional = group[(group.dimension=='region') & (group.label.str.upper()!='TOTAL')]
                orient_rows = regional[regional.label.str.casefold().str.contains('oriental',regex=False)]
                x,y,z=st.columns(3)
                x.metric('Coopératives — Maroc',fmt(metric_value(national_rows,'cooperatives')) if len(national_rows)==1 else '—')
                y.metric('Coopératives — Oriental',fmt(metric_value(orient_rows,'cooperatives')) if len(orient_rows)==1 else '—')
                z.metric('Adhérents — Oriental',fmt(metric_value(orient_rows,'members')) if len(orient_rows)==1 else '—')
                for dimension,title in [('region','Régions'),('sector','Secteurs nationaux')]:
                    chart = group[(group.dimension==dimension) & (group.label.str.upper()!='TOTAL')]
                    st.markdown('**'+title+'**')
                    if not chart.empty and not chart.label.duplicated().any():
                        st.bar_chart(chart.sort_values('cooperatives',ascending=False).set_index('label')['cooperatives'],horizontal=True)
                    elif chart.label.duplicated().any():
                        st.warning('Libellés multiples : graphique masqué pour éviter une agrégation ambiguë.')
            st.caption('Les totaux régionaux et sectoriels décrivent la même population : ne pas les additionner. Année de référence non renseignée dans le schéma actuel.')
        show_table(ss,['dimension','label','cooperatives','members','women_cooperatives','women_members','source_url','collected_at'],'source_statistics')
    sc=fs['cooperatives']
    if not sc.empty:
        st.subheader('Coopératives identifiées par cette source')
        st.metric('Fiches distinctes (identifiants)',sc.id.nunique())
        x,y=st.columns(2)
        x.bar_chart(sc.city.replace('','Non renseignée').value_counts().head(15),horizontal=True)
        y.bar_chart(sc.sector.replace('','Non renseigné').value_counts().head(15),horizontal=True)
        st.caption('Répartition des fiches collectées, pas de la population officielle. Un identifiant distinct ne garantit pas une coopérative unique entre annuaires.')
        show_table(sc,['name','city','region','sector','profile_url','website_url','source_url','collected_at'],'source_coops')
    sn=fs['needs']
    if not sn.empty:
        st.subheader('Besoins et difficultés documentés')
        mentions=sn[sn.source_url!=''].drop_duplicates(['category','source_url']).groupby('category').size().rename(index=CATS)
        if not mentions.empty: st.bar_chart(mentions,horizontal=True)
        st.caption('Nombre de documents distincts par catégorie, non nombre de coopératives concernées. Les mentions restent à valider.')
        show_table(sn.assign(category=sn.category.map(lambda x:CATS.get(x,x))),['category','evidence','scope','publication_year','source_name','review_status','method','source_url','collected_at'],'source_needs')
    for name,cols in [
        ('competitors',['name','kind','scope','services','source_url','collected_at']),
        ('prices',['competitor','offer','amount','currency','billing_period','tax_status','evidence','source_url','collected_at']),
        ('digital_audits',['name','status','website_url','source_url','collected_at']),
        ('website_candidates',['name','candidate_url','review_status','source_url','collected_at']),
        ('issues',['pipeline','error','source_url','collected_at'])]:
        if not fs[name].empty:
            st.subheader(source_names[name])
            show_table(fs[name],cols,'source_'+name)
    st.caption('Attribution fondée sur le domaine du champ source_url, non sur le lien candidat ni sur le nom de l’organisation. Les anciennes extractions Gemini sont exclues des analyses et restent archivées. Les boutons d’actualisation existants relancent les collecteurs par catégorie, pas par document.')

with tabs[9]:
    st.header('Qualité et fiabilité des données')
    st.caption('Contrôles déterministes, sans IA. Les données brutes ne sont jamais effacées. Les exclusions s’appliquent à la vue analytique uniquement.')
    f=pd.DataFrame(quality_events,columns=['table_name','record_id','field','reason','severity','source_url','method','collected_at'])
    a,b,c,d=st.columns(4)
    a.metric('Doublons exacts écartés',int((f.severity=='duplicate').sum()))
    b.metric('Fiches à rapprocher',f.loc[f.severity=='possible_duplicate','record_id'].nunique())
    c.metric('Champs non renseignés',int((f.severity=='missing').sum()))
    d.metric('Observations archivées',len(archived))
    st.dataframe(pd.DataFrame([{'Jeu de données':k,'Lignes brutes':len(v),'Lignes analysées':len(quality_frames[k]),'Écarts / alertes':int((f.table_name==k).sum())} for k,v in raw_frames.items()]),hide_index=True,use_container_width=True)
    st.subheader('Complétude de notre base de prospection')
    if not coops.empty:
        fields=['name','city','province','sector','website_url']
        completeness=pd.DataFrame({'Champ':[LABELS.get(k,k) for k in fields], 'Renseigné (%)':[round(coops[k].ne('').mean()*100,2) for k in fields]})
        st.bar_chart(completeness.set_index('Champ'),horizontal=True)
        st.caption('Site non renseigné ≠ absence de site. Les rapprochements de noms entre sources sont des candidats, pas des identités certaines.')
        st.subheader('Couverture des provinces (fiches, non population officielle)')
        st.bar_chart(coops.province.replace('','Non renseignée / conflit').value_counts(),horizontal=True)
        show_table(coops,['name','city','province','sector','source_url','profile_url'],'quality_provinces')
    st.subheader('Contrôles et anomalies')
    severity=st.multiselect('Type de contrôle',sorted(f.severity.unique()),key='quality_filter')
    show_table(f[f.severity.isin(severity)] if severity else f,['table_name','record_id','field','reason','severity','source_url'],'quality_flags_live')
    st.subheader('Historique des contrôles')
    if not quality_runs.empty:
        show_table(quality_runs.sort_values('collected_at',ascending=False).head(50),['collected_at','summary_json'],'quality_history')
    st.caption('Les valeurs publiées conservent leur période de référence si connue. Une date de collecte récente ne prouve pas que la donnée est récente. Les tarifs et extraits restent des candidats.')

# Portable executive snapshot: no external resources or API credentials.
def h(v): return html.escape(str(v))
rows=''.join(f'<tr><td>{h(k)}</td><td>{len(v)}</td><td>{h(latest(v))}</td></tr>' for k,v in frames.items())
region_rows=''.join(f'<tr><td>{h(r.label)}</td><td>{fmt(r.cooperatives)}</td></tr>' for r in regions.sort_values('cooperatives',ascending=False).itertuples())
report=f'''<!doctype html><html lang="fr"><meta charset="utf-8"><title>Coopmary — Synthèse</title><style>body{{font:16px Arial,sans-serif;max-width:920px;margin:40px auto;padding:20px;color:#182b42}}h1,h2{{color:#174679}}table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #ddd;padding:10px;text-align:left}}.kpi{{display:flex;gap:15px;flex-wrap:wrap}}.kpi div{{background:#eef4fa;padding:18px;flex:1}}</style><h1>Coopmary Consulting — Synthèse du marché</h1><p>Export du {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC')} · instantané non interactif</p><div class="kpi"><div>Maroc<br><h2>{fmt(total)}</h2></div><div>Oriental<br><h2>{fmt(local)}</h2></div><div>Prospects identifiés<br><h2>{len(coops)}</h2></div></div><p>Source ODCO, dernière collecte : {h(latest_stats)}. Année de référence non enregistrée. Population potentielle, non clientèle confirmée.</p><h2>Répartition régionale</h2><table><tr><th>Région</th><th>Coopératives</th></tr>{region_rows}</table><h2>Focus Oriental</h2><p>Adhérents : {fmt(local_members)} · Coopératives féminines : {fmt(local_women)} · Fiches régionales : {len(local_coops)}. L’annuaire est partiel et les données ne mesurent pas la demande confirmée.</p><h2>État des données</h2><table><tr><th>Jeu de données</th><th>Lignes</th><th>Dernière collecte</th></tr>{rows}</table><h2>Pistes à tester</h2><p>Gestion administrative, marketing digital, formation et transformation numérique. Confirmer la demande et la disposition à payer par des entretiens. Les besoins et les tarifs extraits restent candidats ; une absence de site vérifié n'est pas une absence de site.</p><p><a href="https://www.odco.gov.ma/statistiques-odco/">Source officielle ODCO</a></p></html>'''
with st.sidebar:
    st.divider()
    st.download_button('Partager la synthèse HTML',report.encode('utf-8'),'Coopmary_Synthese.html','text/html',use_container_width=True)
    st.caption('Fichier à envoyer par e-mail : instantané, non actualisable sans le tableau de bord.')

# Résultats analytiques locaux, séparés des observations historiques.
from coopmary.decision_dashboard import render_analysis, render_finance
with tabs[10]:
    render_analysis(ROOT, CLOUD, cloud_engine() if CLOUD else None)
with tabs[11]:
    render_finance(ROOT, CLOUD, cloud_engine() if CLOUD else None)
