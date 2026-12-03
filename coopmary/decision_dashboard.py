"""Read-only local analytical snapshot and editable financial simulation."""
import json
from io import StringIO
from copy import deepcopy
from pathlib import Path
import pandas as pd
from coopmary.finance import simulate


def read_csv(path):
    return pd.read_csv(StringIO(path.read_text(encoding='utf-8-sig')), keep_default_na=False)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def snapshot_is_stale(data):
    """Detect changed local inputs; not a content-level provenance guarantee."""
    stages = [('processed','cleaned','cooperatives.csv'),
              ('cleaned','validated','validation_summary.json'),
              ('validated','eda','eda_summary.json')]
    for source, dest, marker in stages:
        target = data / dest / marker
        if not target.is_file():
            return True
        upstream = list((data / source).glob('*.csv'))
        if not upstream or any(p.stat().st_mtime_ns > target.stat().st_mtime_ns for p in upstream):
            return True
    return False


def load_snapshot(data):
    summary = read_json(data/'eda'/'eda_summary.json')
    validation = read_json(data/'validated'/'validation_summary.json')
    groups = read_csv(data/'validated'/'prospect_groups.csv')
    if len(groups) != summary['groupes_provisoires'] or len(groups) != validation['provisional_prospect_groups']:
        raise ValueError('Instantanés EDA et validation incohérents.')
    if not groups.prospect_group_id.is_unique:
        raise ValueError('Identifiants de groupes non uniques.')
    if validation['structural_checks_passed'] != validation['structural_checks_total']:
        raise ValueError('Contrôles structurels incomplets.')
    return summary, validation, groups


def csv_bytes(df):
    # Prevent spreadsheet formula execution in downloadable text cells.
    safe = df.copy()
    for c in safe.select_dtypes(include=['object','string']).columns:
        safe[c] = safe[c].map(lambda x: "'"+x if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x)
    return safe.to_csv(index=False).encode('utf-8-sig')


def money(x):
    return 'Non défini' if x is None or pd.isna(x) else f'{x:,.0f} MAD'.replace(',', ' ')


def render_analysis(root, cloud=False, engine=None):
    import streamlit as st
    data = root/'data'
    st.header('Analyse exploratoire — données contrôlées')
    try:
        if cloud:
            from coopmary.cloud_analytics import read_snapshot
            data=read_snapshot(engine, ('validated','eda'))
            st.caption(f'Instantané PostgreSQL partagé — publié le {data.published_at} ; pas une analyse en temps réel.')
            st.info('Après une nouvelle collecte, republiez les résultats analytiques préparés hors ligne.')
        s, v, g = load_snapshot(data)
        if not cloud and snapshot_is_stale(data):
            st.warning('Instantané potentiellement ancien ou incomplet. Après une nouvelle collecte, relancez les modules de préparation, validation et EDA. Les résultats ci-dessous restent un instantané, pas les données live.')
        st.caption('Source : instantané partagé PostgreSQL.' if cloud else 'Source : fichiers locaux issus de la préparation et des contrôles structurels.')
        st.caption('Aucune vérification juridique ou géographique exhaustive.')
        a,b,c,d = st.columns(4)
        a.metric('Observations collectées',s['observations_cooperatives'])
        b.metric('Groupes de prospects provisoires',s['groupes_provisoires'])
        c.metric('Province candidate',s['groupes_province_candidate'])
        d.metric('Contrôles structurels',f"{v['structural_checks_passed']}/{v['structural_checks_total']}")
        a,b,c = st.columns(3)
        a.metric('Coopératives ODCO — Oriental',f"{s['odco_oriental_cooperatives']:,}".replace(',',' '))
        b.metric('Adhérents ODCO',f"{s['odco_oriental_adherents']:,}".replace(',',' '))
        c.metric('Coopératives féminines ODCO',s['odco_oriental_cooperatives_feminines'])
        st.info('ODCO : période du tableau non renseignée. Les groupes de prospects ne sont ni un échantillon représentatif ni des identités juridiques confirmées.')
        st.subheader('Prospection par province et secteur')
        for filename,label in [('prospects_par_province','province_candidate'),('prospects_par_secteur','secteur_candidate')]:
            t=read_csv(data/'eda'/(filename+'.csv'))
            st.bar_chart(t.set_index(label)['nombre'], horizontal=True)
        st.caption('Les catégories non renseignées sont conservées ; les secteurs du tableau national ODCO ne sont pas assimilés à ceux de l’Oriental.')
        a,b=st.columns(2)
        province=a.multiselect('Province candidate',sorted(set(g.province_candidate)-{''}),key='decision_province')
        sector=b.multiselect('Secteur candidat',sorted(set(g.sector_candidate)-{''}),key='decision_sector')
        q=st.text_input('Rechercher un groupe',key='decision_query')
        sub=g.copy()
        if province: sub=sub[sub.province_candidate.isin(province)]
        if sector: sub=sub[sub.sector_candidate.isin(sector)]
        if q: sub=sub[sub.name.astype(str).str.contains(q,case=False,regex=False)]
        st.caption(f'{len(sub)} groupes correspondant aux filtres')
        st.dataframe(sub[['name','province_candidate','sector_candidate','source_record_count','group_status','source_urls']],hide_index=True,use_container_width=True)
        st.download_button('Exporter les groupes sélectionnés',csv_bytes(sub),'prospects_provisoires.csv','text/csv',key='decision_export')
        st.subheader('Présence digitale et besoins')
        a,b,c=st.columns(3)
        a.metric('Groupes avec audit',s['groupes_avec_audit'])
        b.metric('Groupes sans audit',s['groupes_sans_audit'])
        c.metric('Indices documentaires',s['indices_documentaires_besoins'])
        st.caption('Un site non vérifié ne signifie pas absence de site. Les indices documentaires ne mesurent pas la demande réelle.')
        st.dataframe(read_csv(data/'eda'/'besoins_par_categorie.csv'),hide_index=True,use_container_width=True)
        st.subheader('Concurrence et tarifs')
        st.metric('Acteurs repérés',s['acteurs_reperes'])
        st.warning(f"{s['prix_exclus_comparaisons']} observations de prix exclues des comparaisons et des hypothèses financières tant que non vérifiées.")
        st.dataframe(read_csv(data/'eda'/'acteurs_reperes.csv'),hide_index=True,use_container_width=True)
        st.subheader('Contexte économique et institutionnel')
        st.dataframe(read_csv(data/'eda'/'indicateurs_sources.csv'),hide_index=True,use_container_width=True)
        st.bar_chart(read_csv(data/'eda'/'lignes_institutionnelles_categories.csv').set_index('categorie')['nombre'],horizontal=True)
        st.caption('Lignes candidates : unités, colonnes, dates et périmètres à interpréter avant usage quantitatif.')
        with st.expander('Contrôles et doublons à examiner'):
            st.dataframe(read_csv(data/'validated'/'validation_checks.csv'),hide_index=True)
            st.dataframe(read_csv(data/'validated'/'duplicate_review.csv'),hide_index=True,use_container_width=True)
            st.caption('Les rapprochements restent provisoires ; aucune fusion juridique confirmée.')
        with st.expander('Limites méthodologiques'):
            for line in s['limites']: st.write('• '+line)
        report=data/'eda'/'rapport_eda.md'
        if report.exists(): st.download_button('Télécharger le rapport EDA',report.read_bytes(),'rapport_eda.md','text/markdown',key='decision_report')
    except Exception as exc:
        st.error('Instantané PostgreSQL indisponible : vérifier la migration analytique.' if cloud else 'Résultats analytiques absents ou incohérents. Relancez les trois modules hors ligne (préparation, validation, EDA).')
        st.caption(type(exc).__name__)


def render_finance(root, cloud=False, engine=None):
    import streamlit as st
    st.header('Simulation financière — 12 mois')
    st.warning('Hypothèses modifiables, non validées. Ce simulateur ne constitue pas une prévision de rentabilité. Les tarifs collectés non vérifiés ne sont pas utilisés.')
    if cloud:
        st.caption('Simulation de session uniquement ; aucune sauvegarde d’hypothèses partagée n’est encore configurée.')
    config=root/'config'/'financial_assumptions.json'
    if not config.exists(): config=root/'config'/'financial_assumptions.example.json'
    try:
        if cloud:
            from coopmary.cloud_analytics import read_snapshot
            snapshot=read_snapshot(engine, ('finance',))
            original=read_json(snapshot/'finance'/'hypotheses_utilisees.json')
            st.caption(f'Hypothèses partagées publiées le {snapshot.published_at}.')
        else:
            original=read_json(config)
        simulate(original)
    except Exception:
        st.error('Hypothèses financières PostgreSQL indisponibles.' if cloud else 'Configuration financière absente ou invalide.')
        return
    a=deepcopy(original)
    st.caption('Montants en MAD HT. Modifiez les hypothèses ci-dessous ; les calculs se mettent à jour sans modifier le fichier local.')
    with st.expander('Prix, volumes et coûts par service',expanded=True):
        for i, service in enumerate(a['services']):
            st.markdown('**'+service['nom']+'**')
            x,y,z=st.columns(3)
            service['prix_ht']=x.number_input('Prix HT',min_value=0.0,value=float(service['prix_ht']),step=100.0,key=f'fin_price_{i}')
            service['cout_variable_unitaire']=y.number_input('Coût variable unitaire',min_value=0.0,value=float(service['cout_variable_unitaire']),step=50.0,key=f'fin_cost_{i}')
            service['volume_mensuel']=z.number_input('Volume mensuel de prestations',min_value=0.0,value=float(service['volume_mensuel']),step=1.0,key=f'fin_vol_{i}')
    with st.expander('Charges fixes, investissement et trésorerie'):
        for i,(k,v) in enumerate(a['charges_fixes_mensuelles'].items()):
            a['charges_fixes_mensuelles'][k]=st.number_input(k.replace('_',' ').capitalize()+' / mois',min_value=0.0,value=float(v),step=100.0,key=f'fin_fixed_{i}')
        x,y=st.columns(2)
        a['investissement_initial']=x.number_input('Investissement initial',min_value=0.0,value=float(a['investissement_initial']),step=500.0,key='fin_initial')
        a['tresorerie_initiale']=y.number_input('Trésorerie initiale',min_value=0.0,value=float(a['tresorerie_initiale']),step=500.0,key='fin_cash')
    with st.expander('Scénarios et montée en charge'):
        for i,(k,v) in enumerate(a['scenarios'].items()):
            a['scenarios'][k]=st.number_input('Coefficient — '+k,min_value=0.0,value=float(v),step=0.1,key=f'fin_mult_{i}')
        for i,v in enumerate(a['coefficients_mensuels']):
            a['coefficients_mensuels'][i]=st.number_input(f'Mois {i+1} — coefficient',min_value=0.0,value=float(v),step=0.1,key=f'fin_month_{i}')
    a['statut']='HYPOTHESES DE SIMULATION NON VALIDEES'
    try:
        monthly,details,yearly=simulate(a)
    except (ValueError,KeyError,TypeError,OverflowError):
        st.error('Vérifiez les valeurs numériques saisies.')
        return
    annual=pd.DataFrame(yearly); month=pd.DataFrame(monthly)
    selected=st.selectbox('Scénario à examiner',annual.scenario.tolist(),key='fin_scenario')
    row=annual.loc[annual.scenario==selected].iloc[0]
    x,y,z=st.columns(3)
    x.metric('CA annuel HT simulé',money(row.ca_annuel_ht_mad))
    y.metric('Solde d’exploitation simulé',money(row.solde_exploitation_annuel_mad))
    z.metric('Seuil mensuel de CA HT',money(row.seuil_ca_mensuel_ht_mad))
    x,y,z=st.columns(3)
    x.metric('Trésorerie finale',money(row.tresorerie_finale_mad))
    y.metric('Trésorerie minimale',money(row.tresorerie_minimale_mad))
    z.metric('Financement complémentaire',money(row.besoin_financement_complementaire_mad))
    if row.besoin_financement_complementaire_mad>0: st.warning('Ce scénario nécessite un financement supplémentaire selon les hypothèses saisies.')
    st.subheader('Comparaison des scénarios')
    st.bar_chart(annual.set_index('scenario')[['ca_annuel_ht_mad','solde_exploitation_annuel_mad']])
    st.subheader('Évolution mensuelle de la trésorerie')
    st.line_chart(month.pivot(index='mois',columns='scenario',values='tresorerie_fin_mad'))
    st.dataframe(annual.round(2),hide_index=True,use_container_width=True)
    st.download_button('Exporter les hypothèses (JSON)',json.dumps(a,ensure_ascii=False,indent=2).encode('utf-8'),'financial_assumptions.json','application/json',key='fin_export_assumptions')
    st.download_button('Exporter les scénarios (CSV)',csv_bytes(annual.round(2)),'scenarios_annuels.csv','text/csv',key='fin_export_results')
    st.caption('Volumes = équivalents de prestations, non clients uniques. Encaissements et décaissements immédiats ; hors TVA, impôts, dette, amortissements, impayés et charges non saisies. Le seuil suppose un mix de services constant.')
