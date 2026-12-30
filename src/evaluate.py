"""Compare model judgments with the rule-based gold labels and build the clinician review sheet.

Usage: python src/evaluate.py
Inputs : data/processed/gold_labels.csv, results/model_labels.csv
Outputs: results/metrics.csv, results/disagreements.csv, review/clinician_review_sheet.csv
"""
from pathlib import Path

import pandas as pd

from coding import hccs, hcc_hierarchy

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["gsd_gap", "cbp_gap", "hcc37_supported", "ckd_coded", "ckd_finding", "ckd_suspect_uncoded", "dq_any", "alert_critical", "hyperglycemia_stale", "ked_gap", "eed_gap", "retinopathy_finding", "dm_albuminuria_uncoded", "possible_aki_query", "overtreatment_query", "prior_critical_unaddressed"]


def norm(v):
    if pd.isna(v) or v == "":
        return None
    if isinstance(v, str) and v.lower() in ("true", "false"):
        return v.lower() == "true"
    return v


def main():
    gold = pd.read_csv(ROOT / "data/processed/gold_labels.csv")
    model = pd.read_csv(ROOT / "results/model_labels.csv")
    model["dq_any"] = model["data_quality_flags"].fillna("").astype(str).str.strip().ne("")
    model["alert_critical"] = model["critical_alerts"].fillna("").astype(str).str.strip().ne("")
    df = gold.merge(model, on="note_id", suffixes=("_gold", "_model"))

    metrics, diffs = [], []
    for f in FIELDS:
        if f not in model.columns:  # field added after this run's prompt version
            continue
        g = df[f"{f}_gold"].map(norm)
        m = df[f"{f}_model"].map(norm)
        scored = g.notna() | m.notna()
        agree = (g == m) | (g.isna() & m.isna())
        metrics.append({"field": f, "cases": int(scored.sum()),
                        "agreement": round(agree[scored].mean(), 3) if scored.any() else None})
        for i in df.index[scored & ~agree]:
            diffs.append({"note_id": df.at[i, "note_id"], "field": f, "gold": g[i], "model": m[i],
                          "model_rationale": df.at[i, "rationale"] if "rationale" in df else None})

    # ICD-10 and HCC code-level comparison
    def split(v):
        return set() if pd.isna(v) or v == "" else {c.strip() for c in str(v).split(";") if c.strip()}
    code_rows, exact, hcc_exact = [], 0, 0
    if "icd10_codes" in df:
        for _, r in df.iterrows():
            gold_c, model_c = split(r["expected_icd10"]), split(r["icd10_codes"])
            exact += gold_c == model_c
            hcc_exact += set(hccs(gold_c)) == set(hccs(model_c))
            for c in gold_c - model_c:
                code_rows.append({"note_id": r["note_id"], "code": c, "error": "missed (model left it out)"})
            for c in model_c - gold_c:
                code_rows.append({"note_id": r["note_id"], "code": c, "error": "extra (model added it)"})
        metrics.append({"field": "icd10_exact_match", "cases": len(df), "agreement": round(exact / len(df), 3)})
        metrics.append({"field": "hcc_exact_match", "cases": len(df), "agreement": round(hcc_exact / len(df), 3)})
        extra = [(r["note_id"], h) for _, r in df.iterrows()
                 for h in set(hcc_hierarchy(hccs(split(r["icd10_codes"])))) - set(hcc_hierarchy(hccs(split(r["expected_icd10"]))))]
        metrics.append({"field": "unsupported_hccs_added_after_v28_hierarchy (count)", "cases": len({n for n, _ in extra}),
                        "agreement": len(extra)})

    out = ROOT / "results"
    pd.DataFrame(code_rows, columns=["note_id", "code", "error"]).to_csv(out / "code_errors.csv", index=False)
    pd.DataFrame(metrics).to_csv(out / "metrics.csv", index=False)
    pd.DataFrame(diffs, columns=["note_id", "field", "gold", "model", "model_rationale"]).to_csv(
        out / "disagreements.csv", index=False)

    # Clinician review sheet: every disagreement first, then a random fill-up to 20 cases.
    ids = list(dict.fromkeys(d["note_id"] for d in diffs))
    rest = df[~df.note_id.isin(ids)].sample(frac=1, random_state=7).note_id.tolist()
    sample = (ids + rest)[:20]
    sheet = pd.DataFrame({
        "note_id": sample,
        "reviewer_agrees_with_model (Y/N)": "",
        "reviewer_agrees_with_rule (Y/N)": "",
        "error_type (missed gap / false gap / wrong HCC / wrong stage / data issue / other)": "",
        "clinical_comment": "",
    })
    (ROOT / "review").mkdir(exist_ok=True)
    sheet.to_csv(ROOT / "review/clinician_review_sheet.csv", index=False)
    print(pd.DataFrame(metrics).to_string(index=False))
    print(f"{len(diffs)} disagreements; review sheet with {len(sample)} cases written.")


if __name__ == "__main__":
    main()
