"""Publish a coherent analytical snapshot in a private PostgreSQL schema."""
import hashlib
import json
from pathlib import Path, PurePosixPath
from sqlalchemy import text

STAGES = ('cleaned', 'quality_reports', 'validated', 'eda', 'finance')
TABLE = 'coopmary_analytics.snapshot_files'
EXPECTED = {
    'cleaned': 'competitors cooperatives digital_audits directory_listings discovery_attempts indicator_facts institutional_documents institutional_evidence institutional_indicators institutional_table_rows issues needs prices quality_flags quality_flags_latest quality_runs record_history statistics website_candidates',
    'quality_reports': 'column_profile duplicate_candidates preprocessing_flags statistics_checks',
    'validated': 'duplicate_review indicator_facts_review institutional_rows_review needs_review prices_review prospect_groups prospect_membership validation_checks',
    'eda': 'acteurs_par_type acteurs_reperes besoins_indices_documentaires besoins_par_categorie couverture_audits_groupes doublons_priorites indicateurs_sources lignes_institutionnelles_categories lignes_institutionnelles_sources observations_par_methode odco_regions odco_secteurs_nationaux prix_statuts_verification prospects_par_province prospects_par_secteur prospects_province_secteur statut_numerique_observations',
    'finance': 'scenarios_annuels scenarios_mensuels services_mensuels',
}
EXTRA = {'quality_reports': ['preprocessing_summary.json'], 'validated': ['validation_summary.json'], 'eda': ['eda_summary.json','rapport_eda.md'], 'finance': ['finance_summary.json','hypotheses_utilisees.json','rapport_financier.md']}

def expected_paths(stages=STAGES):
    return sorted(f'{stage}/{name}' for stage in stages for name in [*(x+'.csv' for x in EXPECTED[stage].split()), *EXTRA.get(stage,[])])

def digest(content):
    return hashlib.sha256(content.encode('utf-8')).hexdigest()

class SnapshotPath:
    """Read-only path facade so local and cloud displays use identical parsers."""
    def __init__(self, files, path='', published_at=None):
        self.files, self.path, self.published_at = files, path, published_at
    def __truediv__(self, name):
        return SnapshotPath(self.files, str(PurePosixPath(self.path)/name), self.published_at)
    def exists(self):
        return self.path in self.files
    def read_text(self, encoding='utf-8'):
        if not self.exists(): raise FileNotFoundError(self.path)
        return self.files[self.path]
    def read_bytes(self):
        return self.read_text().encode('utf-8')

def collect(data):
    files = {name: (data/name).read_text(encoding='utf-8-sig') for name in expected_paths()}
    for name, content in files.items():
        if not content.strip() or '\x00' in content: raise ValueError(f'Invalid text file: {name}')
        if name.endswith('.json'): json.loads(content)
    return files

def publish(engine, files):
    if engine.dialect.name != 'postgresql': raise ValueError('PostgreSQL required')
    if set(files) != set(expected_paths()): raise ValueError('Incomplete snapshot')
    # Verify source counts against current cloud data; no write to original tables.
    import pandas as pd
    from io import StringIO
    from coopmary.decision_dashboard import load_snapshot
    from coopmary.finance import simulate
    s,v,g = load_snapshot(SnapshotPath(files))
    simulate(json.loads(files['finance/hypotheses_utilisees.json']))
    finance=json.loads(files['finance/finance_summary.json'])
    if any(s.get(k)!=val for k,val in finance['contexte_observe'].items()): raise ValueError('Finance and EDA contexts differ')
    raw = pd.read_csv(StringIO(files['cleaned/cooperatives.csv']),dtype=str,keep_default_na=False)
    with engine.begin() as conn:
        if set(raw.id) != set(conn.execute(text('SELECT id FROM public.cooperatives')).scalars()):
            raise ValueError('Cooperative IDs differ between cloud and analytical snapshot')
        for table, key in [('digital_audits','digital_audits'),('institutional_table_rows','institutional_rows'),('prices','prices_excluded_pending_review')]:
            count=conn.execute(text(f'SELECT count(*) FROM public.{table}')).scalar_one()
            if count!=v[key]: raise ValueError(f'Cloud count mismatch: {table}')
        conn.execute(text('CREATE SCHEMA IF NOT EXISTS coopmary_analytics'))
        conn.execute(text('REVOKE ALL ON SCHEMA coopmary_analytics FROM PUBLIC, anon, authenticated, service_role'))
        conn.execute(text(f'CREATE TABLE IF NOT EXISTS {TABLE} (path TEXT PRIMARY KEY, content TEXT NOT NULL, sha256 TEXT NOT NULL, published_at TIMESTAMPTZ NOT NULL DEFAULT transaction_timestamp())'))
        conn.execute(text(f'REVOKE ALL ON TABLE {TABLE} FROM PUBLIC, anon, authenticated, service_role'))
        conn.execute(text(f'ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY'))
        conn.execute(text(f'DELETE FROM {TABLE}'))
        conn.execute(text(f'INSERT INTO {TABLE} (path,content,sha256) VALUES (:path,:content,:sha256)'), [{'path':p,'content':c,'sha256':digest(c)} for p,c in files.items()])
        records=conn.execute(text(f'SELECT path,content,sha256 FROM {TABLE}')).mappings().all()
        if {r['path']:r['sha256'] for r in records}!={p:digest(c) for p,c in files.items()} or any(digest(r['content'])!=r['sha256'] for r in records):
            raise ValueError('Cloud checksum verification failed')
    return len(files),len(g)

def read_snapshot(engine, stages):
    paths=expected_paths(stages)
    # Fixed list of paths, parameterized, all from one SQL statement/transaction snapshot.
    from sqlalchemy import bindparam
    stmt=text(f'SELECT path,content,sha256,published_at FROM {TABLE} WHERE path IN :paths').bindparams(bindparam('paths',expanding=True))
    with engine.connect() as conn:
        rows=conn.execute(stmt, {'paths':paths}).mappings().all()
    if set(r['path'] for r in rows)!=set(paths) or any(digest(r['content'])!=r['sha256'] for r in rows) or len({r['published_at'] for r in rows})!=1:
        raise ValueError('Cloud snapshot missing or inconsistent')
    return SnapshotPath({r['path']:r['content'] for r in rows},published_at=rows[0]['published_at'])

if __name__=='__main__':
    import os
    from dotenv import load_dotenv
    from sqlalchemy import create_engine
    root=Path(__file__).resolve().parents[1]
    load_dotenv(root/'.env',override=True)
    engine=None
    try:
        url=os.environ['DATABASE_URL']
        if not url.startswith('postgresql+psycopg://'): raise ValueError('PostgreSQL URL required')
        engine=create_engine(url,connect_args={'connect_timeout':15},hide_parameters=True)
        files=collect(root/'data')
        total,groups=publish(engine,files)
        for stage in STAGES: print(f'{stage}: {sum(p.startswith(stage+"/") for p in files)} files verified')
        print(f'SUCCESS: {total} analytical files verified; {groups} provisional prospect groups.')
    except FileNotFoundError as e:
        raise SystemExit('Migration cancelled: required analytical file missing: '+Path(e.filename or str(e)).name) from None
    except Exception as e:
        raise SystemExit(f'Analytics migration failed ({type(e).__name__}). Transaction rolled back if not committed; local files unchanged.') from None
    finally:
        if engine is not None: engine.dispose()
