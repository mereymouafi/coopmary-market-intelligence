import io
import pandas as pd
from coopmary.onssa import onssa_rows,parse_onssa
from coopmary.core import Store,TABLES
from coopmary.quality import curate

def row(province='GUERCIF',name='COOPÉRATIVE AGRICOLE TEST',auth='HFO.44.58.16',address='TADDAT CENTRE GUERCIF'):
    return ["l'Oriental",'SCPV Guercif',province,name,address,'Huiles',auth,'02/11/2016','Autorisation']

def test_actual_nine_column_schema():
    rows=list(onssa_rows([row(),row('JERRADA'),row('OUJDA\nANGAD'),row(name='ENTREPRISE TEST')]))
    assert [x['province'] for x in rows]==['Guercif','Jerada','Oujda-Angad']
    assert rows[0]['address']=='TADDAT CENTRE GUERCIF' and rows[0]['auth']=='HFO.44.58.16'

def test_pdf_and_idempotence():
    import pytest; pytest.importorskip("reportlab")
    from reportlab.platypus import SimpleDocTemplate,Table,TableStyle
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape,A4
    rows=[row(),row(auth='CSTT.44.58.16'),row('BERKANE',auth='HFO.46.75.17',address='BERKANE')]
    b=io.BytesIO(); t=Table(rows,colWidths=[57,75,48,135,125,40,80,63,60]);t.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.5,colors.black),('FONTSIZE',(0,0),(-1,-1),7)]));SimpleDocTemplate(b,pagesize=landscape(A4),leftMargin=15,rightMargin=15).build([t]);
    db=Store('sqlite:///:memory:');url='https://www.onssa.gov.ma/test.pdf'
    for _ in range(2): assert parse_onssa(db,b.getvalue(),url,'Fixture')==3
    assert len(db.rows('institutional_table_rows'))==3
    assert len(db.rows('cooperatives'))==2
    assert len(db.rows('directory_listings'))==2
    clean,_=curate('cooperatives',pd.DataFrame(db.rows('cooperatives'),columns=['id',*TABLES['cooperatives']]))
    assert len(clean)==2
