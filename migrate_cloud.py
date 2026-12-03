"""Copy existing local SQLite results to PostgreSQL without overwriting cloud rows."""
import sqlite3
import json
import os
from pathlib import Path
from sqlalchemy import text
from coopmary.core import ROOT, TABLES, Store


def copy_rows(source, target):
    counts = {}
    with target.engine.begin() as conn:
        for table, fields in TABLES.items():
            cols = ['id', *fields]
            names = ', '.join(f'"{c}"' for c in cols)
            params = ', '.join(':'+c for c in cols)
            if not source.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?',('table',table)).fetchone():
                counts[table]=(0, len(list(conn.execute(text(f'SELECT id FROM {table}')))))
                continue
            rows = [dict(r) for r in source.execute(f'SELECT {names} FROM {table}')] 
            if rows:
                conn.execute(text(f'INSERT INTO {table} ({names}) VALUES ({params}) ON CONFLICT (id) DO NOTHING'), rows)
            target_ids = set(conn.execute(text(f'SELECT id FROM {table}')).scalars())
            if any(r['id'] not in target_ids for r in rows):
                raise RuntimeError('Migration incomplete: '+table)
            counts[table] = (len(rows), len(target_ids))
    return counts


def main():
    path = ROOT / 'data' / 'coopmary.db'
    url = os.getenv('DATABASE_URL', '')
    if not path.is_file():
        raise SystemExit('Local data/coopmary.db not found. Migration cancelled.')
    if not url.startswith('postgresql+psycopg://'):
        raise SystemExit('Set DATABASE_URL to a PostgreSQL psycopg connection string in .env. Migration cancelled.')
    backup_dir = ROOT / 'backups'
    backup_dir.mkdir(exist_ok=True)
    from datetime import datetime, timezone
    backup = backup_dir / ('coopmary-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.db')
    source = sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)
    source.row_factory = sqlite3.Row
    try:
        with sqlite3.connect(backup) as dest:
            source.backup(dest)
        # Supabase: prevent public Data API access; direct server connection remains available.
        target = Store(url)
        with target.engine.begin() as conn:
            for table in TABLES:
                conn.execute(text(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY'))
            conn.execute(text('CREATE TABLE IF NOT EXISTS collection_runs (id TEXT PRIMARY KEY, finished_at TEXT, report_json TEXT NOT NULL)'))
            conn.execute(text('ALTER TABLE collection_runs ENABLE ROW LEVEL SECURITY'))
        counts = copy_rows(source, target)
        imported = 0
        with target.engine.begin() as conn:
            for report_path in (ROOT / 'data' / 'runs').glob('*.json'):
                try:
                    r = json.loads(report_path.read_text(encoding='utf-8'))
                    if not r.get('run_id'):
                        continue
                except (OSError, ValueError):
                    continue
                conn.execute(text('INSERT INTO collection_runs (id, finished_at, report_json) VALUES (:id, :finished_at, :report_json) ON CONFLICT (id) DO NOTHING'), {'id':r['run_id'],'finished_at':r.get('finished_at',''),'report_json':json.dumps(r,ensure_ascii=False)})
                imported += 1
        print(f'Local run reports processed: {imported}')
        for table, (local, remote) in counts.items():
            print(f'{table}: local {local}, cloud {remote}')
        print('Migration finished. Local backup:', backup)
    except Exception as e:
        # Do not print a connection URL or secret from database driver errors.
        raise SystemExit(f'Migration failed ({type(e).__name__}). Local database unchanged; check connection and permissions.') from None
    finally:
        source.close()


if __name__ == '__main__':
    main()
