"""Simulation hors ligne; les hypotheses ne sont pas des observations de marche."""
import argparse, json, math, csv
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def number(x):
    if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or x<0:
        raise ValueError('Valeurs numériques finies et positives ou nulles requises.')
    return float(x)

def simulate(a):
    fixed=sum(number(v) for v in a['charges_fixes_mensuelles'].values())
    initial=number(a['investissement_initial']); cash0=number(a['tresorerie_initiale'])
    services=a['services']; factors=a['coefficients_mensuels']; scenarios=a['scenarios']
    if a.get('devise')!='MAD' or len(factors)!=12 or not services or not scenarios or not str(a.get('statut','')).strip():
        raise ValueError('Configuration incomplète: MAD, 12 mois, services, scénarios et statut requis.')
    if len({s['nom'] for s in services})!=len(services): raise ValueError('Noms de services non uniques.')
    base=[]
    for s in services:
        p=number(s['prix_ht']); c=number(s['cout_variable_unitaire']); v=number(s['volume_mensuel'])
        base.append((s['nom'],p,c,v))
    monthly=[]; details=[]; yearly=[]
    for name,m in scenarios.items():
        mult=number(m); cash=cash0-initial; total_rev=total_var=total_volume=0; min_cash=cash
        for month,f in enumerate(factors,1):
            factor=number(f)*mult; rev=var=volume=0
            for service,p,c,v in base:
                q=v*factor # equivalent expected prestations, not literal client counts
                rev+=q*p; var+=q*c; volume+=q
                details.append(dict(scenario=name,mois=month,service=service,volume_equivalent=q,ca_ht_mad=q*p,cout_variable_mad=q*c,contribution_mad=q*(p-c)))
            net=rev-var-fixed; cash+=net; min_cash=min(min_cash,cash)
            total_rev+=rev; total_var+=var; total_volume+=volume
            monthly.append(dict(scenario=name,mois=month,volume_equivalent=volume,ca_ht_mad=rev,cout_variable_mad=var,charges_fixes_mad=fixed,solde_exploitation_mad=net,tresorerie_fin_mad=cash))
        contribution=total_rev-total_var; margin=contribution/total_rev if total_rev else 0
        yearly.append(dict(scenario=name,ca_annuel_ht_mad=total_rev,couts_variables_annuels_mad=total_var,charges_fixes_annuelles_mad=12*fixed,solde_exploitation_annuel_mad=contribution-12*fixed,investissement_initial_mad=initial,tresorerie_finale_mad=cash,tresorerie_minimale_mad=min_cash,besoin_financement_complementaire_mad=max(0,-min_cash),seuil_ca_mensuel_ht_mad=fixed/margin if margin>0 else None))
    return monthly,details,yearly

def write_csv(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader()
        for r in rows: writer.writerow({k:round(v,2) if isinstance(v,float) else v for k,v in r.items()})

def run(data, assumptions):
    summary=json.loads((data/'eda'/'eda_summary.json').read_text(encoding='utf-8-sig'))
    a=json.loads(assumptions.read_text(encoding='utf-8-sig')); monthly,details,yearly=simulate(a)
    out=data/'finance'; out.mkdir(parents=True,exist_ok=True)
    for name,rows in [('scenarios_mensuels',monthly),('services_mensuels',details),('scenarios_annuels',yearly)]: write_csv(out/(name+'.csv'),rows)
    (out/'hypotheses_utilisees.json').write_text(json.dumps(a,ensure_ascii=False,indent=2),encoding='utf-8')
    context={k:summary[k] for k in ['odco_oriental_cooperatives','odco_periode_table','groupes_provisoires','groupes_province_candidate','prix_exclus_comparaisons','indices_documentaires_besoins']}
    limits=['Simulation illustrative, aucune prévision validée. Les volumes sont des équivalents de prestations, non des clients uniques.','Aucune extrapolation de demande à partir des prospects ou du total ODCO.','Prix, coûts et volumes saisis comme hypothèses, non issus des tarifs exclus.','Encaissements et décaissements supposés immédiats; hors TVA, impôts, dette, amortissements, impayés et charges non saisies.','Seuil de CA mensuel au mix constant de services; non défini si contribution non positive.']
    report={'statut':a['statut'],'contexte_observe':context,'scenarios':yearly,'limites':limits}
    (out/'finance_summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# Coopmary — Simulation économique et financière', '', '**'+a['statut']+'**','','## Contexte observé','']+[f'- {k}: {v}' for k,v in context.items()]+['','## Scénarios (MAD HT, 12 mois)','', '| Scénario | CA annuel | Solde exploitation | Trésorerie finale | Seuil CA mensuel |','|---|---:|---:|---:|---:|']
    for r in yearly:
        threshold='Non défini' if r['seuil_ca_mensuel_ht_mad'] is None else f"{r['seuil_ca_mensuel_ht_mad']:.2f}"
        lines.append(f"| {r['scenario']} | {r['ca_annuel_ht_mad']:.2f} | {r['solde_exploitation_annuel_mad']:.2f} | {r['tresorerie_finale_mad']:.2f} | {threshold} |")
    lines+=['','## Limites','']+['- '+l for l in limits]
    (out/'rapport_financier.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--data',type=Path,default=ROOT/'data'); p.add_argument('--assumptions',type=Path,default=ROOT/'config'/'financial_assumptions.json'); args=p.parse_args()
    print(json.dumps(run(args.data,args.assumptions),ensure_ascii=False,indent=2))
