"""Offline validation of Coopmary preprocessed exports (no network or DB writes)."""
import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from collections import Counter
import pandas as pd

PROVINCES = {"Oujda-Angad","Berkane","Nador","Driouch","Taourirt","Jerada","Guercif","Figuig"}

def norm(value):
    text = "".join(ch for ch in unicodedata.normalize("NFKD", str(value).casefold())
                   if not unicodedata.combining(ch))
    return " ".join(re.findall(r"\w+", text))

def onssa_address(record):
    if "onssa.gov.ma/" not in record["source_url"].lower():
        return ""
    match = re.search(r"Adresse ONSSA\s*:\s*(.+)$", record["description"], re.I)
    return norm(match.group(1)) if match else ""

def run(root):
    root = Path(root)
    source = root / "cleaned"
    reports = root / "quality_reports"
    out = root / "validated"
    def read(name, folder=source):
        return pd.read_csv(folder / (name + ".csv"), dtype=str, keep_default_na=False)
    coops = read("cooperatives")
    pairs = read("duplicate_candidates", reports)
    directory = read("directory_listings")
    digital = read("digital_audits")
    websites = read("website_candidates")
    facts = read("indicator_facts")
    indicators = read("institutional_indicators")
    tables = read("institutional_table_rows")
    prices = read("prices")
    needs = read("needs")
    stats = read("statistics")
    checks = []
    def check(name, passed, detail):
        checks.append({"check":name,"passed":bool(passed),"detail":str(detail)})
    for name,df in [("cooperatives",coops),("directory",directory),("digital",digital),
                    ("websites",websites),("indicators",indicators),("tables",tables),
                    ("prices",prices),("needs",needs),("statistics",stats)]:
        check(name+"_ids_unique",df.id.ne("").all() and df.id.is_unique,len(df))
    ids = set(coops.id)
    for name,df in [("directory",directory),("digital",digital),("websites",websites)]:
        missing = df.cooperative_id.ne("") & ~df.cooperative_id.isin(ids)
        check(name+"_references",not missing.any(),int(missing.sum()))
    valid_pairs = pairs.id_a.isin(ids)&pairs.id_b.isin(ids)&pairs.id_a.ne(pairs.id_b)
    check("duplicate_pair_references",valid_pairs.all(),int((~valid_pairs).sum()))
    check("province_vocabulary",coops.province_normalized.map(lambda x:x=="" or x in PROVINCES).all(),"Unknowns retained")
    if not all(x["passed"] for x in checks):
        raise ValueError("Invalid inputs; no outputs written: "+json.dumps(checks,ensure_ascii=False))
    ix = coops.set_index("id")
    queue = []
    edges = []
    for p in pairs.to_dict("records"):
        a,b = ix.loc[p["id_a"]],ix.loc[p["id_b"]]
        aa,ab = onssa_address(a),onssa_address(b)
        same_name = bool(a.name_normalized and a.name_normalized==b.name_normalized)
        conflict = bool(a.province_normalized and b.province_normalized and a.province_normalized!=b.province_normalized)
        address_match = bool(aa and aa==ab and len(aa)>=12)
        if conflict:
            tier="conflit_province"
        elif same_name and address_match:
            tier="nom_adresse_onssa_identiques"
            edges.append((p["id_a"],p["id_b"]))
        elif same_name and a.province_normalized and a.province_normalized==b.province_normalized:
            tier="nom_province_identiques"
        else:
            tier="preuve_insuffisante"
        queue.append({**p,"priority":tier,"address_match":address_match,
                      "address_a":aa,"address_b":ab,"source_a":a.source_url,"source_b":b.source_url,
                      "decision":"a_verifier_juridiquement"})
    # Only disjoint strong pairs are grouped: no transitive or conflicting merges.
    degrees=Counter(x for edge in edges for x in edge)
    groups={i:[i] for i in ids}
    grouped=0
    for a,b in edges:
        if degrees[a]==degrees[b]==1:
            group=sorted([a,b])
            groups[a]=groups[b]=group
            grouped+=1
    membership=[]
    prospects=[]
    # Select representative by completeness, not by asserted legal identity.
    for members in sorted({tuple(v) for v in groups.values()}):
        gid=hashlib.sha256("|".join(members).encode()).hexdigest()[:24]
        rows=ix.loc[list(members)]
        rep=max(members,key=lambda i:(sum(bool(ix.loc[i,k]) for k in ["city","province_normalized","sector_normalized","description"]),i))
        r=ix.loc[rep]
        status="groupe_provisoire_nom_adresse" if len(members)>1 else "observation_non_confirmee"
        for i in members:
            membership.append({"prospect_group_id":gid,"cooperative_id":i,"group_status":status})
        prospects.append({"prospect_group_id":gid,"representative_id":rep,"name":r["name"],
                          "province_candidate":r["province_normalized"],"sector_candidate":r["sector_normalized"],
                          "source_record_count":len(members),"source_record_ids":json.dumps(list(members)),
                          "source_urls":json.dumps(sorted(set(rows.source_url)),ensure_ascii=False),
                          "group_status":status,"identity_verified":False})
    check("membership_preserves_all_records",len(membership)==len(ids) and len({r["cooperative_id"] for r in membership})==len(ids),len(membership))
    # Validate structure of source-backed facts; never imply independent external verification.
    fact_rows=[]
    ind=indicators.set_index("id")
    for f in facts.to_dict("records"):
        try:
            refs=json.loads(f["source_ids"])
            urls=json.loads(f["source_urls"])
            evidence=json.loads(f["evidence"])
            ok=bool(refs and urls and evidence) and all(
                i in ind.index and all(str(ind.loc[i,k])==str(f[k]) for k in
                ["institution","indicator","scope","reference_period","unit"])
                and float(ind.loc[i,"value"])==float(f["value"])
                and ind.loc[i,"source_url"] in urls for i in refs)
        except (ValueError,TypeError,KeyError):
            ok=False
        fact_rows.append({**f,"internal_validation":"source_coherente_a_verifier" if ok else "incoherence_a_revoir"})
    check("indicator_source_consistency",all(r["internal_validation"]=="source_coherente_a_verifier" for r in fact_rows),len(fact_rows))
    def valid_json(row):
        try:
            value=json.loads(row["row_json"])
            if row["institution"]=="onssa":
                return isinstance(value,dict) and {"name","auth","province","product"}.issubset(value)
            return isinstance(value,list)
        except (ValueError,TypeError): return False
    valid_rows=tables.apply(valid_json,axis=1)
    check("institutional_row_json",valid_rows.all(),int(valid_rows.sum()))
    # Recompute ODCO checks directly from component sums and reported total rows.
    def number(s):
        return pd.to_numeric(s,errors="coerce")
    for dim in ("region","sector"):
        subset=stats[stats.dimension==dim]
        # Identify the totals via the existing explicit total rows.
        for field in ("cooperatives","members","women_cooperatives","women_members"):
            values=number(subset[field])
            # Compare each dimension to its explicit reported total.
            reported=number(subset.loc[subset.label.str.strip().str.upper().eq("TOTAL"),field])
            if len(reported)==1 and pd.notna(reported.iloc[0]):
                target=float(reported.iloc[0])
                actual=float(values.sum())
                total_rows=subset.label.str.contains(r"(?i)^\s*total\b",regex=True)
                if total_rows.any(): actual=float(values[~total_rows].sum())
                check("odco_"+dim+"_"+field,values.notna().all() and actual==target,
                      f"{actual:g} / {target:g}")
            else: check("odco_"+dim+"_"+field,False,"Missing reported total")
    out.mkdir(parents=True,exist_ok=True)
    def write(name,rows):
        df=rows if isinstance(rows,pd.DataFrame) else pd.DataFrame(rows)
        df.to_csv(out/(name+".csv"),index=False,encoding="utf-8-sig")
    write("duplicate_review",pd.DataFrame(queue))
    write("prospect_groups",prospects)
    write("prospect_membership",membership)
    write("indicator_facts_review",fact_rows)
    write("validation_checks",checks)
    write("prices_review",prices.assign(usage="exclure_des_comparaisons_tarifaires_avant_verification"))
    write("needs_review",needs.assign(usage=needs.analysis_status.map(lambda s:"exclure" if s=="ia_exclue" else "hypothese_documentaire_non_enquete")))
    write("institutional_rows_review",tables.assign(usage="contexte_ou_candidat_non_valide",structure_valid=valid_rows))
    summary={
        "original_cooperative_records":len(coops),
        "provisional_prospect_groups":len(prospects),
        "strong_disjoint_pairs_grouped_provisionally":grouped,
        "duplicate_review_by_priority":dict(Counter(r["priority"] for r in queue)),
        "duplicate_pairs_still_requiring_legal_identity_review":len(queue),
        "unknown_province_records":int(coops.province_normalized.eq("").sum()),
        "unknown_sector_records":int(coops.sector_normalized.eq("").sum()),
        "verified_legal_identity_count":None,
        "digital_audits":len(digital),
        "unlinked_directory_observations":int(directory.cooperative_id.eq("").sum()),
        "structural_checks_passed":sum(x["passed"] for x in checks),
        "structural_checks_total":len(checks),
        "indicator_facts":len(facts),
        "institutional_rows":len(tables),
        "prices_excluded_pending_review":len(prices),
        "limitations":["No legal identity or geographic verification; groups are provisional.",
                       "No data deletion, network access or original database changes.",
                       "Institutional rows and prices require semantic/source review; no external verification.",
                       "ODCO reference period remains unspecified; no representative sampling claim.",
                       "Dashboard integration and final analytical validation pending."]
    }
    (out/"validation_summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    return summary

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir",default="data")
    args=parser.parse_args()
    result=run(args.data_dir)
    raise SystemExit(0 if result["structural_checks_passed"]==result["structural_checks_total"] else 1)
