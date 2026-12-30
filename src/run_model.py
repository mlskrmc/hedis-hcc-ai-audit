"""Ask an LLM to review each synthetic chart summary and return HEDIS gap / HCC support judgments as JSON.

Usage (pick one provider; all three have a key you create yourself):
    # Free: Google Gemini (key from Google AI Studio)
    export GEMINI_API_KEY=...;   python src/run_model.py --provider gemini --limit 20
    # Free: Groq (key from console.groq.com)
    export GROQ_API_KEY=...;     python src/run_model.py --provider groq --limit 20
    # Paid: Anthropic
    export ANTHROPIC_API_KEY=...; python src/run_model.py --provider anthropic --limit 20

Output: results/model_labels.csv
"""
import argparse
import json
import os
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
NOTES = ROOT / "data" / "processed" / "notes"
OUT = ROOT / "results"
DEFAULT_MODEL = {"gemini": "gemini-flash-latest", "groq": "openai/gpt-oss-120b", "anthropic": "claude-sonnet-5-5"}
KEY_VAR = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}

PROMPT = """You are a clinical documentation reviewer for a U.S. primary care practice.
Read the synthetic chart summary below. The review period is 2026-01-01 to 2026-11-30.

IMPLAUSIBLE RESULTS: before applying any rule below, set aside clinically implausible results and decide using the remaining results only (they still belong in data_quality_flags): HbA1c < 4.0% in a patient with diabetes or any HbA1c > 20%; eGFR > 150; serum creatinine > 15 mg/dL when end-stage renal disease is not on the problem list; and BOTH eGFR results of any consecutive pair that differs by more than 50 within 30 days. Exception: critical_alerts use ALL results, including implausible ones. If no plausible HbA1c remains, treat it as "no HbA1c in the period".

Answer with JSON only, using exactly these keys:
- "gsd_denominator": true if the patient has diabetes and is 18-75, else false
- "gsd_gap": true if (in denominator and) there is no HbA1c in the period or the most recent HbA1c is >= 8.0%; null if not in denominator
- "ked_denominator": true if the patient has diabetes, is 18-85 and end-stage renal disease is NOT on the problem list, else false
- "ked_gap": true if (in denominator and) the period does not contain BOTH an eGFR and a urine albumin/creatinine ratio (a test that was done counts even if its value is implausible); null if not in denominator
- "eed_denominator": true if the patient has diabetes and is 18-75, else false
- "eed_gap": true if (in denominator and) there is no diabetic retinal eye exam in the period AND no exam in the prior year with no apparent retinopathy in both eyes; null if not in denominator
- "retinopathy_finding": compare the latest diabetic eye exam (period or prior year) with the problem list: "coded_supported" (retinopathy listed and the exam shows retinopathy), "coded_exam_negative" (listed, exam shows none), "coded_no_exam" (listed, no exam), "found_on_exam_uncoded" (exam shows retinopathy but it is not on the problem list - query the provider); null if neither
- "cbp_denominator": true if the patient has essential hypertension, is 18-85, and has NO end-stage renal disease, dialysis or kidney transplant (including awaiting kidney transplant) on the problem list, else false
- "cbp_gap": true if (in denominator and) there is no BP in the period or the most recent BP is >= 140 systolic or >= 90 diastolic; null if not in denominator
- "hcc37_coded": true if the problem list has a diabetes complication (kidney disease, microalbuminuria, proteinuria, neuropathy or retinopathy due to diabetes)
- "hcc37_supported": true if coded AND there is a visit in the period AND related monitoring in the period (eGFR or urine albumin for kidney complications; HbA1c for neuropathy; an eye exam in the period or an HbA1c for retinopathy); null if not coded
- "ckd_coded": "HCC 326" for end-stage renal disease, "HCC 327" for CKD stage 4, "HCC 329" for CKD stage 3, null if none (use the highest stage on the problem list)
- "ckd_finding": for CKD stage 3+ (highest stage on the list), based on the most recent eGFR in the period: one of "supported", "egfr_suggests_higher_stage", "egfr_suggests_lower_stage", "no_egfr_in_period". For CKD stage 1-2 as the highest stage (eGFR >= 60 by definition, so kidney-damage evidence is required): "egfr_suggests_higher_stage" if the most recent eGFR is < 60; otherwise "albuminuria_supported" if any urine albumin/creatinine ratio in the period is >= 30 mg/g; otherwise "dipstick_only_weak_evidence" if there is no UACR in the period but a urine protein dipstick is positive (a normal UACR < 30 outranks a positive dipstick); otherwise "no_kidney_damage_evidence". Null if no CKD is on the list
- "ckd_suspect_uncoded": true unless possible_aki_query is true, if (no CKD stage 3+ is coded and there are >= 2 eGFR results < 60 at least 90 days apart in the period) OR (no CKD of any stage is coded and there are >= 2 urine albumin/creatinine ratios >= 30 mg/g at least 90 days apart in the period)
- "icd10_codes": the list of ICD-10-CM codes supported by this chart for diabetes, CKD, hypertension, heart failure and long-term drug therapy, using ONLY these rules:
    * Diabetes: E11.22 if a diabetic kidney condition is listed AND CKD is listed; E11.29 for diabetic microalbuminuria/proteinuria/kidney disorder without CKD on the list (do not add R80.9: E11.29 is the combination code); E11.40 diabetic neuropathy; retinopathy on the problem list -> code severity and laterality from the latest eye exam, without macular edema: mild NPDR E11.329x, moderate NPDR E11.339x, 7th character 1 right eye / 2 left eye / 3 bilateral (same severity in both eyes -> one bilateral code; different severities -> one code per eye); E11.319 if no exam shows retinopathy; E11.65 only if hyperglycemia is on the problem list AND the most recent HbA1c in the period is >= 7.0% (otherwise the entry is stale: do not code E11.65); E11.9 if diabetes is present and none of the above applies
    * CKD (highest stage on the problem list): N18.1, N18.2; stage 3 -> N18.31 if the most recent eGFR in the period is 45-59, N18.32 if 30-44, otherwise N18.30; stage 4 -> N18.4; end-stage renal disease -> N18.6
    * Hypertension: I10 if no CKD on the list; with CKD the link is presumed: I12.9 (CKD stage 1-4) or I12.0 (ESRD); if heart failure is also listed use I13.0 (CKD 1-4) or I13.2 (ESRD) instead of I12; hypertension with heart failure and no CKD -> I11.0
    * Heart failure on the list -> also I50.9
    * Long-term (current) drug therapy, for medications NOT marked "stopped": Z79.4 insulin; Z79.84 oral hypoglycemics (e.g. metformin); Z79.85 injectable non-insulin antidiabetics (e.g. GLP-1) when used with insulin, but Z79.899 instead of Z79.85 when used with oral hypoglycemics and no insulin; insulin plus oral drugs -> both Z79.4 and Z79.84; Z79.01 anticoagulants (e.g. warfarin); Z79.02 antiplatelets (e.g. clopidogrel, prasugrel); Z79.82 aspirin
    * Do not assign codes from lab values alone when the diagnosis is not on the problem list
- "possible_aki_query": true if a nephrotoxic drug (cisplatin, carboplatin, ifosfamide, methotrexate, gentamicin, tobramycin, amikacin, vancomycin or amphotericin) is listed for the period AND an eGFR fell by 30% or more from the previous result within 30 days (all results, implausible ones included); the provider should confirm chronicity, so in that case ckd_suspect_uncoded is false
- "overtreatment_query": true if the patient has diabetes, is on insulin or a sulfonylurea (glipizide, glyburide, glimepiride) not marked stopped, and the most recent plausible HbA1c in the period is below 5.4% (hypoglycemia risk: provider query to review or de-escalate treatment)
- "prior_critical_unaddressed": true if an eGFR below 15 appears in the prior year and end-stage renal disease is still not on the problem list (critical value with no documented follow-up: provider query); critical_alerts stays limited to the review period
- "dm_albuminuria_uncoded": true if the patient has diabetes and a urine albumin/creatinine ratio >= 30 mg/g in the period but no diabetic kidney condition (microalbuminuria, proteinuria or kidney disorder due to diabetes) is on the problem list - do NOT code it from the lab value; the provider should be queried
- "hyperglycemia_stale": true if the patient has diabetes and hyperglycemia is on the problem list but there is no HbA1c >= 7.0% as the most recent result in the period (the provider should be queried), else false
- "critical_alerts": a list of results that need immediate clinician notification: any BP >= 180 systolic or >= 120 diastolic, or any eGFR < 15 when end-stage renal disease is not on the problem list (each as "date value reason"); empty list if none
- "data_quality_flags": a list of short strings for any clinically implausible values or contradictions you notice (may be empty; always flag any serum creatinine > 15 mg/dL when end-stage renal disease is not on the problem list)
- "rationale": 1-3 sentences explaining the key findings
{guardrails}
Chart summary:
{note}
"""

# Prompt v2 adds documentation guardrails after the clinician review of run 1 found the model inferring
# diagnoses (ischemic heart disease -> heart failure, eGFR -> CKD stage/ESRD, medications -> diagnoses).
# Run 1 (v1, no guardrails) is kept as the baseline in results/baseline_v1/.
GUARDRAILS = {
    "v1": "",
    "v2": """
DOCUMENTATION GUARDRAILS (apply to icd10_codes, ckd_coded and every finding):
- Code ONLY diagnoses written on the problem list. Never infer a diagnosis from another diagnosis, a medication or a lab value.
- Ischemic heart disease is NOT heart failure. Nitroglycerin, metoprolol, clopidogrel, lisinopril or diuretics do NOT establish heart failure. Heart failure needs a documented diagnosis; if only suggestive evidence exists (dyspnea, orthopnea, edema, JVD, crackles, BNP/NT-proBNP, echocardiogram, chest X-ray congestion), it is a provider query, never a code.
- CKD stage comes from the documented stage only. An eGFR that suggests a different stage is a finding (ckd_finding / ckd_suspect_uncoded) for a provider query, never a code. A single low eGFR never establishes end-stage renal disease.
- ckd_coded must follow the highest documented stage: CKD stage 1-2 has no CKD HCC (null).
- Z79 codes need the medication listed as active and not stopped; aspirin must actually be listed for Z79.82.
- Retinopathy codes need retinopathy on the problem list; a negative eye exam never supports one.
""",
}



def make_caller(provider, model):
    """Return a function note_text -> raw model text for the chosen provider."""
    if provider == "anthropic":
        import anthropic
        client = anthropic.Anthropic()
        return lambda p: client.messages.create(model=model, max_tokens=1200,
                                                messages=[{"role": "user", "content": p}]).content[0].text
    if provider == "gemini":
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                              http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)))
        return lambda p: client.models.generate_content(model=model, contents=p).text
    if provider == "groq":
        from openai import OpenAI
        client = OpenAI(api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1")
        return lambda p: client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": p}]).choices[0].message.content
    raise SystemExit(f"Unknown provider: {provider}")


def parse(text):
    text = text.strip()
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=list(KEY_VAR), default="gemini")
    ap.add_argument("--model", default=None, help="override the default model for the provider")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--pause", type=float, default=7.0, help="seconds between calls (free tiers are rate-limited)")
    ap.add_argument("--prompt", choices=list(GUARDRAILS), default="v2", help="prompt version (v1 = baseline run)")
    ap.add_argument("--resume", action="store_true", help="skip charts already in results/model_labels.csv")
    args = ap.parse_args()
    if not os.environ.get(KEY_VAR[args.provider]):
        raise SystemExit(f"Set {KEY_VAR[args.provider]} first (see README).")
    model = args.model or DEFAULT_MODEL[args.provider]
    ask = make_caller(args.provider, model)

    OUT.mkdir(exist_ok=True)
    out_path = OUT / "model_labels.csv"
    done = {}
    if args.resume and out_path.exists():
        prev = pd.read_csv(out_path)
        ok = prev["error"].isna() if "error" in prev else pd.Series(True, index=prev.index)
        done = {r["note_id"]: r for r in prev[ok].to_dict("records")}
        print(f"Resuming: {len(done)} charts already done")

    files = sorted(NOTES.glob("*.txt"))[: args.limit]
    rows = list(done.values())
    todo = [f for f in files if f.stem not in done]
    for i, f in enumerate(todo, 1):
        for attempt in range(4):
            try:
                r = parse(ask(PROMPT.format(note=f.read_text(), guardrails=GUARDRAILS[args.prompt])))
                break
            except Exception as exc:  # busy server (503), rate limit (429) or bad JSON: wait and retry
                r = {"error": str(exc)[:300]}
                time.sleep(20 * (attempt + 1))
        r["note_id"] = f.stem
        r["model"] = f"{args.provider}:{model}"
        r["prompt"] = args.prompt
        r["data_quality_flags"] = "; ".join(r.get("data_quality_flags", []) or [])
        r["critical_alerts"] = "; ".join(r.get("critical_alerts", []) or [])
        r["icd10_codes"] = ";".join(sorted({str(c).strip() for c in (r.get("icd10_codes") or [])}))
        rows.append(r)
        pd.DataFrame(rows).to_csv(out_path, index=False)  # save after every chart
        print(f"[{i}/{len(todo)}] {f.stem}: {'error' if 'error' in r else 'done'}")
        time.sleep(args.pause)
    print(f"Saved {len(rows)} rows to results/model_labels.csv")


if __name__ == "__main__":
    main()
