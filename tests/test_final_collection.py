import io, zipfile
from coopmary.core import Store, provenance
from coopmary.tabular import table_rows
from coopmary.recovery import recovery_targets, final_collection

def test_zip_csv_candidates():
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        z.writestr('table.csv','Province;Nombre\nOujda;42\nRabat;10\n')
    assert list(table_rows(b.getvalue(),'test'))==[('table.csv / CSV',2,['Oujda','42'])]

def test_recovery_bounded_preserves_data(monkeypatch):
    from coopmary import recovery as r
    db=Store('sqlite:///:memory:')
    db.put('cooperatives','existing',{'name':'Existing',**provenance('https://example.org')})
    calls=[]
    def parser(store,fetch,src,url,title,**kwargs):
        calls.append(url)
        assert kwargs['byte_limit']==64000000 and kwargs['extract_tables']
    monkeypatch.setattr(r,'parse_pdf',parser)
    class Fake:
        def get(self,url): raise PermissionError('robots unavailable')
    final_collection(db,Fake())
    assert len(calls)==5 and len(db.rows('cooperatives'))==1
    assert len(db.rows('issues'))==3
    assert len(recovery_targets(db))<=8
