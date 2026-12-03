"""Explicitly supplied local reports, with page-level evidence and no external AI calls."""
import csv
from pathlib import Path
from urllib.parse import urlsplit
from pypdf import PdfReader
from .core import ROOT, uid, provenance
from .parsers import extract_needs

def import_reports(store, manifest=None):
    path=Path(manifest) if manifest else ROOT/'data/inputs/reports.csv'
    with path.open(encoding='utf-8-sig') as f:
        for item in csv.DictReader(f):
            if item.get('approved','').strip().lower()!='yes': continue
            source=item.get('source_url','').strip()
            try:
                if urlsplit(source).scheme not in ('https','http') or not urlsplit(source).hostname: raise ValueError('URL publique de provenance requise')
                root=path.resolve().parent
                pdf=(root/item['filename']).resolve()
                if not pdf.is_relative_to(root) or pdf.suffix.lower()!='.pdf': raise ValueError('PDF local dans le dossier du manifeste requis')
                if pdf.stat().st_size>30_000_000: raise ValueError('PDF supérieur à 30 Mo')
                reader=PdfReader(pdf)
                if len(reader.pages)>300: raise ValueError('PDF supérieur à 300 pages')
                count=0; has_text=False
                for n,page in enumerate(reader.pages,1):
                    content=page.extract_text() or ''
                    has_text=has_text or bool(content.strip())
                    page_url=source.split('#')[0]+f'#page={n}'
                    for row in extract_needs(content):
                        store.put('needs',uid(page_url,row['category'],row['evidence']),{**row,'scope':item.get('scope'),'publication_year':int(item['year']) if item.get('year') else None,'source_name':item.get('name'),**provenance(page_url,'local_pdf')}); count+=1
                if not count: store.issue('reports',source,'Aucun texte extractible (PDF scanné?)' if not has_text else 'Aucune mention candidate détectée')
            except Exception as e: store.issue('reports',source,e)
