"""Extract bounded regional rows from official CSV/XLSX files, without interpreting unknown columns."""
import csv, io, json, re, zipfile
from .core import norm, fold, uid, provenance
from .institutions import REGION

def table_rows(raw, title, regional=False, _depth=0):
    # National sheets must explicitly name a region/province; regional-source sheets
    # are retained as candidates, not treated as regional numerical facts.
    def selected(rows,sheet):
        for i,row in enumerate(rows,1):
            if i>20000: break
            values=[norm(str(v))[:500] if v is not None else '' for v in list(row)[:80]]
            if not any(values): continue
            if REGION.search(fold(' '.join(values))) or (regional and any(re.search(r'\d',v) for v in values)):
                yield sheet,i,values
    if raw.startswith(b'PK'):
        from openpyxl import load_workbook
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist())>3000 or sum(x.file_size for x in z.infolist())>120_000_000: raise ValueError('Archive trop volumineuse')
            if any(x.flag_bits & 1 for x in z.infolist()): raise ValueError('Archive chiffrée refusée')
            if '[Content_Types].xml' not in z.namelist():
                if _depth: raise ValueError('Archive imbriquée refusée')
                members=[x for x in z.infolist() if not x.is_dir() and x.filename.lower().endswith(('.xls','.xlsx','.csv'))]
                if not members: raise ValueError('Archive sans tableur compatible')
                if len(members)>30: raise ValueError('Trop de tableurs dans l’archive')
                for member in members:
                    if member.file_size>40_000_000: raise ValueError('Tableur archivé trop volumineux')
                    for sheet,i,values in table_rows(z.read(member),title,regional,_depth+1):
                        yield f'{member.filename} / {sheet}',i,values
                return
        wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
        try:
            for sh in wb.worksheets[:60]: yield from selected(sh.iter_rows(max_col=min(sh.max_column or 80,80),max_row=min(sh.max_row or 20000,20000),values_only=True),sh.title)
        finally: wb.close()
    elif raw.startswith(bytes.fromhex('D0CF11E0A1B11AE1')):
        import xlrd
        wb=xlrd.open_workbook(file_contents=raw,on_demand=True)
        try:
            for name in wb.sheet_names()[:60]:
                sh=wb.sheet_by_name(name)
                yield from selected((sh.row_values(i,0,min(sh.ncols,80)) for i in range(min(sh.nrows,20000))),name)
                wb.unload_sheet(name)
        finally: wb.release_resources()
    else:
        if b'\x00' in raw or raw.lstrip().startswith(b'<'): raise ValueError('Fichier non CSV')
        t=raw.decode('utf-8-sig',errors='strict'); dialect=csv.Sniffer().sniff(t[:8192],delimiters=';,\t')
        yield from selected(csv.reader(io.StringIO(t),dialect),'CSV')

def save_rows(store,src,url,title,raw):
    n=0
    for sheet,i,values in table_rows(raw,title,src['scope']=='Oriental'):
        if n>=5000: break
        payload=json.dumps(values,ensure_ascii=False)
        store.put('institutional_table_rows',uid(src['key'],url,sheet,i,payload),dict(institution=src['key'],title=title,scope=src['scope'],sheet=sheet,row_number=str(i),row_json=payload,review_status='ligne_source_a_interpreter',**provenance(url,'institutional_tabular')))
        n+=1
    return n
