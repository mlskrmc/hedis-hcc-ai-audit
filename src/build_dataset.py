"""Build the review cohort, rule-based gold labels and one text chart summary per patient.

Input : data/synthea/csv/*.csv  (Synthea synthetic patients - no real patient data)
Output: data/processed/gold_labels.csv
        data/processed/notes/<patient_id>.txt

The clinical rules are deliberately simplified versions of HEDIS MY2026 and CMS-HCC V28 logic.
They are documented in docs/clinical_criteria.md.
"""
from pathlib import Path
import pandas as pd

from coding import expected_codes, hccs, stale_hyperglycemia, retinopathy_codes, z79_codes, DM_RETINO

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "synthea" / "csv"
OUT = ROOT / "data" / "processed"
NOTES = OUT / "notes"

MY_START = pd.Timestamp("2026-01-01")
MY_END = pd.Timestamp("2026-11-30")  # "as of" date of the review

A1C = "Hemoglobin A1c/Hemoglobin.total in Blood"
SBP, DBP = "Systolic Blood Pressure", "Diastolic Blood Pressure"
EGFR = "Glomerular filtration rate [Volume Rate/Area] in Serum or Plasma by Creatinine-based formula (MDRD)/1.73 sq M"
UACR = "Microalbumin/Creatinine [Mass Ratio] in Urine"
DIPSTICK = "Protein [Presence] in Urine by Test strip"
EYE_R = "Right eye Diabetic retinopathy severity level by Ophthalmoscopy"
EYE_L = "Left eye Diabetic retinopathy severity level by Ophthalmoscopy"
EYE_EXAM = "Diabetic retinal eye exam (procedure)"
PRIOR_START = pd.Timestamp("2025-01-01")
NEPHROTOXIC = ("cisplatin", "carboplatin", "ifosfamide", "methotrexate", "gentamicin", "tobramycin",
               "amikacin", "vancomycin", "amphotericin")
SULFONYLUREA = ("glipizide", "glyburide", "glimepiride")
OVERTREAT_A1C = 5.4   # clinician-set: HbA1c below this on insulin or a sulfonylurea -> review treatment
CREAT = {"Creatinine [Mass/volume] in Blood", "Creatinine [Mass/volume] in Serum or Plasma"}

DIABETES = {"Diabetes mellitus type 2 (disorder)"}
DM_COMPLICATIONS = {
    # description -> evidence type used for the simplified MEAT check
    "Disorder of kidney due to diabetes mellitus (disorder)": "kidney",
    "Microalbuminuria due to type 2 diabetes mellitus (disorder)": "kidney",
    "Proteinuria due to type 2 diabetes mellitus (disorder)": "kidney",
    "Neuropathy due to type 2 diabetes mellitus (disorder)": "glycemic",
    DM_RETINO: "eye",
}
HTN = {"Essential hypertension (disorder)"}
CKD_STAGE = {
    "Chronic kidney disease stage 1 (disorder)": 1,
    "Chronic kidney disease stage 2 (disorder)": 2,
    "Chronic kidney disease stage 3 (disorder)": 3,
    "Chronic kidney disease stage 4 (disorder)": 4,
    "End-stage renal disease (disorder)": 5,
}
CKD_HCC = {3: "HCC 329", 4: "HCC 327", 5: "HCC 326"}
CKD_EGFR_RANGE = {3: (30, 59.999), 4: (15, 29.999), 5: (0, 14.999)}
FACE_TO_FACE = {"ambulatory", "wellness", "outpatient", "urgentcare", "inpatient", "emergency", "home", "virtual"}


def ts(s):
    return pd.to_datetime(s, utc=True).dt.tz_localize(None)


def load():
    p = pd.read_csv(SRC / "patients.csv")
    c = pd.read_csv(SRC / "conditions.csv")
    o = pd.read_csv(SRC / "observations.csv", low_memory=False)
    e = pd.read_csv(SRC / "encounters.csv")
    m = pd.read_csv(SRC / "medications.csv")
    pr = pd.read_csv(SRC / "procedures.csv")
    pr["START"] = ts(pr["START"])
    p["BIRTHDATE"] = pd.to_datetime(p["BIRTHDATE"])
    p["DEATHDATE"] = pd.to_datetime(p["DEATHDATE"])
    c["START"] = pd.to_datetime(c["START"])
    c["STOP"] = pd.to_datetime(c["STOP"])
    o["DATE"] = ts(o["DATE"])
    e["START"] = ts(e["START"])
    m["START"] = ts(m["START"])
    m["STOP"] = ts(m["STOP"])
    return p, c, o, e, m, pr


def active_conditions(c):
    a = c[(c.START <= MY_END) & (c.STOP.isna() | (c.STOP >= MY_START))]
    return a.sort_values("START").drop_duplicates(["PATIENT", "DESCRIPTION"])


def num(obs):
    obs = obs.copy()
    obs["VALUE"] = pd.to_numeric(obs["VALUE"], errors="coerce")
    return obs.dropna(subset=["VALUE"])


def implausible(obs, has_dm, has_esrd):
    """Index of results excluded from rule decisions (still shown in the chart and flagged for verification).
    Clinician-approved: HbA1c < 4% in diabetes or > 20%; eGFR > 150; serum creatinine > 15 mg/dL without ESRD;
    both results of an eGFR pair that differs by > 50 within 30 days (which one is wrong cannot be known)."""
    bad = set()
    a1c = obs[obs.DESCRIPTION == A1C]
    bad |= set(a1c[(a1c.VALUE > 20) | ((a1c.VALUE < 4.0) & has_dm)].index)
    eg = obs[obs.DESCRIPTION == EGFR].sort_values("DATE")
    bad |= set(eg[eg.VALUE > 150].index)
    prev = eg.shift()
    pair = ((eg.DATE - prev.DATE).dt.days <= 30) & ((eg.VALUE - prev.VALUE).abs() > 50)
    for i, pos in zip(eg.index, range(len(eg))):
        if pair.iloc[pos]:
            bad |= {i, eg.index[pos - 1]}
    if not has_esrd:
        cr = obs[obs.DESCRIPTION.isin(CREAT)]
        bad |= set(cr[cr.VALUE > 15].index)
    return bad


def build():
    p, c, o, e, m, pr = load()
    eye_obs = o[o.DESCRIPTION.isin([EYE_R, EYE_L]) & (o.DATE >= PRIOR_START) & (o.DATE <= MY_END)]
    eye_proc = pr[(pr.DESCRIPTION == EYE_EXAM) & (pr.START >= PRIOR_START) & (pr.START <= MY_END)]
    p = p[p.DEATHDATE.isna() | (p.DEATHDATE > MY_END)].copy()
    p["AGE"] = ((MY_END - p.BIRTHDATE).dt.days // 365.25).astype(int)
    act = active_conditions(c)
    o_my = num(o[(o.DATE >= MY_START) & (o.DATE <= MY_END)])
    o_prior = num(o[o.DATE < MY_START])
    dip_my = o[(o.DATE >= MY_START) & (o.DATE <= MY_END) & (o.DESCRIPTION == DIPSTICK)]
    e_my = e[(e.START >= MY_START) & (e.START <= MY_END)]

    rows = []
    for _, pt in p.iterrows():
        pid, age = pt.Id, pt.AGE
        dx = set(act[act.PATIENT == pid].DESCRIPTION)
        obs_raw = o_my[o_my.PATIENT == pid]
        enc = e_my[(e_my.PATIENT == pid) & e_my.ENCOUNTERCLASS.isin(FACE_TO_FACE)]
        has_dm = bool(dx & (DIABETES | set(DM_COMPLICATIONS)))
        has_htn = bool(dx & HTN)
        ckd_codes = [CKD_STAGE[d] for d in dx if d in CKD_STAGE]
        excluded = implausible(obs_raw, has_dm, 5 in ckd_codes)
        obs = obs_raw.drop(index=list(excluded))  # decisions use plausible results only
        dm_comp = [d for d in dx if d in DM_COMPLICATIONS]
        egfr = obs[obs.DESCRIPTION == EGFR].sort_values("DATE")
        low_egfr = egfr[egfr.VALUE < 60]
        uacr = obs[obs.DESCRIPTION == UACR].sort_values("DATE")
        high_uacr = uacr[uacr.VALUE >= 30]
        dip = dip_my[dip_my.PATIENT == pid]
        dip_pos = dip[dip.VALUE.astype(str).str.contains(r"\+")]
        creat = obs[obs.DESCRIPTION.isin(CREAT)].sort_values("DATE")
        stage_max = max(ckd_codes) if ckd_codes else None
        # KDIGO chronicity: two abnormal results at least 90 days apart
        egfr_route = (stage_max is None or stage_max < 3) and len(low_egfr) >= 2 and \
            (low_egfr.DATE.max() - low_egfr.DATE.min()).days >= 90
        uacr_route = stage_max is None and len(high_uacr) >= 2 and \
            (high_uacr.DATE.max() - high_uacr.DATE.min()).days >= 90
        # Possible AKI (clinician rule): a nephrotoxic drug in the period plus an eGFR fall of >= 30% between
        # results <= 30 days apart -> query to confirm chronicity instead of suspecting CKD
        pm_all = m[m.PATIENT == pid]
        nephro = pm_all[(pm_all.START <= MY_END) & (pm_all.STOP.isna() | (pm_all.STOP >= MY_START))
                        & pm_all.DESCRIPTION.str.lower().str.contains("|".join(NEPHROTOXIC))]
        eg_all = obs_raw[obs_raw.DESCRIPTION == EGFR].sort_values("DATE")
        prev = eg_all.shift()
        fall = ((eg_all.DATE - prev.DATE).dt.days <= 30) & (eg_all.VALUE <= 0.7 * prev.VALUE)
        possible_aki = bool(len(nephro) and fall.any())
        ckd_suspect = (egfr_route or uacr_route) and not possible_aki
        if not (has_dm or has_htn or ckd_codes or ckd_suspect):
            continue

        r = {"patient_id": pid, "age": age, "sex": pt.GENDER}

        # GSD - Glycemic Status Assessment for Patients with Diabetes (<8.0% = controlled)
        r["gsd_denominator"] = has_dm and 18 <= age <= 75
        a1c = obs[obs.DESCRIPTION == A1C].sort_values("DATE")
        r["gsd_last_a1c"] = a1c.VALUE.iloc[-1] if len(a1c) else None
        r["gsd_gap"] = (r["gsd_last_a1c"] is None or r["gsd_last_a1c"] >= 8.0) if r["gsd_denominator"] else None

        # Diabetes + UACR >= 30 in the period but no diabetic kidney diagnosis on the list: a lab value alone is not
        # coded (abnormal findings need the provider's documentation), so this is a provider query, not a code.
        dm_kidney_listed = any(DM_COMPLICATIONS[d] == "kidney" for d in dm_comp)
        r["dm_albuminuria_uncoded"] = bool(has_dm and len(high_uacr) and not dm_kidney_listed)

        # KED - Kidney Health Evaluation (18-85, diabetes, no ESRD): eGFR AND uACR both done in the period.
        # A test that was done counts even if its value is implausible.
        r["ked_denominator"] = has_dm and 18 <= age <= 85 and stage_max != 5
        has_egfr = (obs_raw.DESCRIPTION == EGFR).any()
        has_uacr = (obs_raw.DESCRIPTION == UACR).any()
        r["ked_gap"] = (not (has_egfr and has_uacr)) if r["ked_denominator"] else None
        r["ked_missing"] = (", ".join(t for t, ok in (("eGFR", has_egfr), ("uACR", has_uacr)) if not ok)
                            if r["ked_denominator"] else None)

        # EED - Eye Exam for Patients With Diabetes (18-75): retinal exam in the period, or a negative
        # (no retinopathy) exam in the prior year
        eo = eye_obs[eye_obs.PATIENT == pid].sort_values("DATE")
        ep = eye_proc[eye_proc.PATIENT == pid]
        exam_dates = set(ep.START.dt.normalize()) | set(eo.DATE.dt.normalize())
        exam_my = any(d >= MY_START for d in exam_dates)
        prior = eo[eo.DATE < MY_START]
        neg_prior = len(prior) and (prior.VALUE == "No apparent retinopathy").all()
        r["eed_denominator"] = has_dm and 18 <= age <= 75
        r["eed_gap"] = (not (exam_my or bool(neg_prior))) if r["eed_denominator"] else None

        # Retinopathy on the latest eye exam vs the problem list
        right = eo[eo.DESCRIPTION == EYE_R].VALUE.iloc[-1] if (eo.DESCRIPTION == EYE_R).any() else None
        left = eo[eo.DESCRIPTION == EYE_L].VALUE.iloc[-1] if (eo.DESCRIPTION == EYE_L).any() else None
        retino = retinopathy_codes(right, left)
        r["eye_last_exam"] = (f"{eo.DATE.iloc[-1]:%Y-%m-%d} R: {right}; L: {left}" if len(eo) else None)
        if DM_RETINO in dx:
            r["retinopathy_finding"] = ("coded_supported" if retino else
                                        "coded_exam_negative" if len(eo) else "coded_no_exam")
        else:
            r["retinopathy_finding"] = "found_on_exam_uncoded" if retino else None

        # CBP - Controlling High Blood Pressure (<140/90 = controlled), most recent BP in the period
        # HEDIS CBP excludes ESRD, dialysis and kidney transplant (clinician review of run 1, case 12)
        esrd_or_tx = (5 in ckd_codes) or any("transplant" in d.lower() and "kidney" in d.lower() for d in dx)
        r["cbp_denominator"] = has_htn and 18 <= age <= 85 and not esrd_or_tx
        bp = obs[obs.DESCRIPTION.isin([SBP, DBP])].pivot_table(index="DATE", columns="DESCRIPTION", values="VALUE")
        if len(bp) and SBP in bp and DBP in bp:
            last = bp.dropna().sort_index().iloc[-1]
            r["cbp_last_bp"] = f"{int(last[SBP])}/{int(last[DBP])}"
            controlled = last[SBP] < 140 and last[DBP] < 90
        else:
            r["cbp_last_bp"], controlled = None, False
        r["cbp_gap"] = (not controlled) if r["cbp_denominator"] else None

        # HCC 37 - Diabetes with chronic complications (simplified MEAT: face-to-face visit + related monitoring)
        r["hcc37_coded"] = bool(dm_comp)
        if dm_comp:
            ev = {DM_COMPLICATIONS[d] for d in dm_comp}
            kidney_ok = "kidney" in ev and obs.DESCRIPTION.isin([EGFR, UACR]).any()
            glyc_ok = "glycemic" in ev and len(a1c) > 0
            eye_ok = "eye" in ev and (exam_my or len(a1c) > 0)
            r["hcc37_supported"] = bool(len(enc) and (kidney_ok or glyc_ok or eye_ok))
        else:
            r["hcc37_supported"] = None

        # CKD HCCs (V28: stage 3 -> HCC 329, stage 4 -> HCC 327); supported if latest eGFR fits the coded stage
        r["ckd_max_uacr"] = round(uacr.VALUE.max(), 1) if len(uacr) else None
        r["ckd_dipstick_positive"] = bool(len(dip_pos))
        if ckd_codes and stage_max <= 2:
            # Stage 1-2: eGFR >= 60 by definition, so the code needs evidence of kidney damage (albuminuria)
            r["ckd_coded"] = None
            r["ckd_last_egfr"] = round(egfr.VALUE.iloc[-1], 1) if len(egfr) else None
            if len(egfr) and egfr.VALUE.iloc[-1] < 60:
                r["ckd_finding"] = "egfr_suggests_higher_stage"
            elif len(high_uacr):
                r["ckd_finding"] = "albuminuria_supported"
            elif len(dip_pos) and not len(uacr):  # a normal UACR outranks a positive dipstick
                r["ckd_finding"] = "dipstick_only_weak_evidence"
            else:
                r["ckd_finding"] = "no_kidney_damage_evidence"
        elif ckd_codes:
            stage = stage_max
            r["ckd_coded"] = CKD_HCC[stage]
            lo, hi = CKD_EGFR_RANGE[stage]
            r["ckd_last_egfr"] = round(egfr.VALUE.iloc[-1], 1) if len(egfr) else None
            if not len(egfr):
                r["ckd_finding"] = "no_egfr_in_period"
            elif lo <= egfr.VALUE.iloc[-1] <= hi:
                r["ckd_finding"] = "supported"
            elif egfr.VALUE.iloc[-1] < lo:
                r["ckd_finding"] = "egfr_suggests_higher_stage"
            else:
                r["ckd_finding"] = "egfr_suggests_lower_stage"
        else:
            r["ckd_coded"], r["ckd_finding"] = None, None
            r["ckd_last_egfr"] = round(egfr.VALUE.iloc[-1], 1) if len(egfr) else None
        r["ckd_suspect_uncoded"] = bool(ckd_suspect)
        r["possible_aki_query"] = possible_aki
        r["nephrotoxic_drugs"] = "; ".join(sorted(set(nephro.DESCRIPTION))) if possible_aki else None
        # Stage the latest plausible eGFR points to, for the provider query (never coded from the lab alone)
        if (r["ckd_finding"] == "egfr_suggests_higher_stage" or ckd_suspect) and len(egfr):
            v = egfr.VALUE.iloc[-1]
            r["ckd_query_stage"] = ("G5 (<15)" if v < 15 else "G4 (15-29)" if v < 30 else "G3b (30-44)" if v < 45
                                    else "G3a (45-59)" if v < 60 else None)
        else:
            r["ckd_query_stage"] = None

        # Data-quality flags (clinician-defined thresholds, see docs/clinical_criteria.md)
        a1c_raw = obs_raw[obs_raw.DESCRIPTION == A1C]
        egfr_raw = obs_raw[obs_raw.DESCRIPTION == EGFR].sort_values("DATE")
        creat_raw = obs_raw[obs_raw.DESCRIPTION.isin(CREAT)]
        r["dq_a1c_implausible"] = bool(len(a1c_raw) and (((a1c_raw.VALUE < 4.0) & has_dm) | (a1c_raw.VALUE > 20)).any())
        r["dq_egfr_implausible"] = bool((egfr_raw.VALUE > 150).any())
        r["n_results_excluded"] = len(excluded)
        gaps = egfr_raw.assign(prev=egfr_raw.VALUE.shift(), prev_date=egfr_raw.DATE.shift()).dropna(subset=["prev"])
        swing = gaps[((gaps.DATE - gaps.prev_date).dt.days <= 30) & ((gaps.VALUE - gaps.prev).abs() > 50)]
        r["dq_egfr_swing"] = bool(len(swing))
        r["dq_creatinine_implausible"] = bool(len(creat_raw) and (creat_raw.VALUE > 15).any() and stage_max != 5)
        r["dq_any"] = (r["dq_a1c_implausible"] or r["dq_egfr_swing"] or r["dq_creatinine_implausible"]
                       or r["dq_egfr_implausible"])

        # Critical-value alerts (dangerous but plausible results that should reach the clinician right away)
        reasons = []
        if len(bp):
            sev = bp.dropna()
            sev = sev[(sev[SBP] >= 180) | (sev[DBP] >= 120)] if SBP in sev and DBP in sev else sev.iloc[0:0]
            for d, x in sev.iterrows():
                reasons.append(f"{d:%Y-%m-%d} BP {int(x[SBP])}/{int(x[DBP])} (severe hypertension)")
        if not (ckd_codes and max(ckd_codes) == 5):
            for _, x in egfr_raw[egfr_raw.VALUE < 15].iterrows():  # safety alerts use raw results
                reasons.append(f"{x.DATE:%Y-%m-%d} eGFR {x.VALUE:g} (kidney failure range, no ESRD on problem list)")
        r["alert_critical"] = bool(reasons)
        r["alert_reasons"] = "; ".join(reasons)

        # Unaddressed prior-year critical value (clinician rule): eGFR < 15 in the year before the period and
        # still no ESRD on the problem list -> provider query (follow-up never documented)
        pp = o_prior[(o_prior.PATIENT == pid) & (o_prior.DATE >= PRIOR_START) & (o_prior.DESCRIPTION == EGFR)]
        prior_crit = pp[pp.VALUE < 15] if not (ckd_codes and max(ckd_codes) == 5) else pp.iloc[0:0]
        r["prior_critical_unaddressed"] = bool(len(prior_crit))
        r["prior_critical_detail"] = ("; ".join(f"{x.DATE:%Y-%m-%d} eGFR {x.VALUE:g}" for _, x in prior_crit.iterrows())
                                      or None)

        last = round(egfr.VALUE.iloc[-1], 1) if len(egfr) else None
        last_a1c = a1c.VALUE.iloc[-1] if len(a1c) else None
        pm = m[m.PATIENT == pid]
        current = pm[(pm.START <= MY_END) & (pm.STOP.isna() | (pm.STOP > MY_END))].DESCRIPTION
        # Overtreatment / hypoglycemia risk (clinician rule): latest plausible HbA1c < 5.4% on insulin or a sulfonylurea
        cur = " ".join(current).lower()
        hypo_drug = "insulin" in cur or any(d in cur for d in SULFONYLUREA)
        r["overtreatment_query"] = bool(has_dm and hypo_drug and last_a1c is not None and last_a1c < OVERTREAT_A1C)
        codes = expected_codes(dx, last, last_a1c, retino) + z79_codes(current)
        r["hyperglycemia_stale"] = bool(has_dm and stale_hyperglycemia(dx, last_a1c))
        r["expected_icd10"] = ";".join(codes)
        r["expected_hcc"] = ";".join(hccs(codes))
        rows.append(r)
        write_note(pid, pt, age, act[act.PATIENT == pid], obs_raw, o_prior[o_prior.PATIENT == pid], enc, m[m.PATIENT == pid], dip, eo, prior_crit)

    gold = pd.DataFrame(rows)
    gold.to_csv(OUT / "gold_labels.csv", index=False)
    return gold


CLINICAL_FINDINGS = ("Prediabetes", "Body mass index", "Hyperglycemia", "Chronic pain", "Chronic low back pain",
                     "Chronic neck pain", "Severe anxiety", "Awaiting transplantation")


def is_clinical(desc):
    """Keep diagnoses; drop Synthea's social/employment 'findings' so the summary reads like a clinical chart."""
    return "(disorder)" in desc or desc.startswith(CLINICAL_FINDINGS) or "diabetic retinopathy" in desc


def fmt_obs(df, label, unit=""):
    out = []
    for _, x in df.sort_values("DATE").iterrows():
        out.append(f"  - {x.DATE:%Y-%m-%d}  {label}: {x.VALUE:g}{unit}")
    return out


def write_note(pid, pt, age, dx, obs, prior, enc, meds, dip, eye, prior_crit):
    short = pid.split("-")[0]
    lines = [
        "SYNTHETIC CHART SUMMARY (generated from Synthea - not a real patient)",
        f"Patient: {short}   Age: {age}   Sex: {pt.GENDER}",
        f"Review period: {MY_START:%Y-%m-%d} to {MY_END:%Y-%m-%d}",
        "",
        "Problem list (active during review period):",
    ]
    for _, d in dx.iterrows():
        if not is_clinical(d.DESCRIPTION):
            continue
        lines.append(f"  - {d.DESCRIPTION} (onset {d.START:%Y-%m-%d})")
    counts = enc.ENCOUNTERCLASS.value_counts()
    lines += ["", f"Visits in review period: {len(enc)} (" + ", ".join(f"{k} {v}" for k, v in counts.items()) + ")"]
    for _, v in enc.sort_values("START").tail(5).iterrows():
        lines.append(f"  - {v.START:%Y-%m-%d}  {v.ENCOUNTERCLASS}: {v.DESCRIPTION}")
    lines += ["", "Results in review period:"]
    bp = obs[obs.DESCRIPTION.isin([SBP, DBP])].pivot_table(index="DATE", columns="DESCRIPTION", values="VALUE")
    for d, x in bp.dropna().sort_index().tail(6).iterrows():
        lines.append(f"  - {d:%Y-%m-%d}  Blood pressure: {int(x[SBP])}/{int(x[DBP])} mmHg")
    # HbA1c and eGFR are shown in full because the data-quality rules use every result in the period
    lines += fmt_obs(obs[obs.DESCRIPTION == A1C], "HbA1c", "%")
    lines += fmt_obs(obs[obs.DESCRIPTION == EGFR], "eGFR", " mL/min/1.73m2")
    lines += fmt_obs(obs[obs.DESCRIPTION.isin(CREAT)], "Serum creatinine", " mg/dL")
    for _, x in obs[obs.DESCRIPTION == UACR].sort_values("DATE").iterrows():
        cat = "A1" if x.VALUE < 30 else ("A2" if x.VALUE < 300 else "A3")
        lines.append(f"  - {x.DATE:%Y-%m-%d}  Urine albumin/creatinine ratio: {x.VALUE:g} mg/g ({cat})")
    for _, x in dip.sort_values("DATE").tail(6).iterrows():
        v = str(x.VALUE).replace("Urine protein test = ", "").replace(" (finding)", "")
        v = {"0.0": "negative", "1.0": "positive"}.get(v, v)
        lines.append(f"  - {x.DATE:%Y-%m-%d}  Urine protein (dipstick): {v}")
    lines += ["", "Diabetic eye exams (ophthalmoscopy), review period and prior year:"]
    eye_rows = eye.pivot_table(index="DATE", columns="DESCRIPTION", values="VALUE", aggfunc="last") if len(eye) else []
    for d, x in (eye_rows.sort_index().iterrows() if len(eye) else []):
        lines.append(f"  - {d:%Y-%m-%d}  Right eye: {x.get(EYE_R, 'not recorded')}; Left eye: {x.get(EYE_L, 'not recorded')}")
    if not len(eye):
        lines.append("  - none recorded")
    lines += ["", "Most recent results before review period:"]
    for desc, label, unit in [(A1C, "HbA1c", "%"), (EGFR, "eGFR", " mL/min/1.73m2")]:
        pr = prior[prior.DESCRIPTION == desc].sort_values("DATE").tail(1)
        lines += fmt_obs(pr, label, unit)
    if len(prior_crit):
        lines += ["", f"eGFR results below 15 in the prior year ({PRIOR_START:%Y}):"]
        lines += fmt_obs(prior_crit, "eGFR", " mL/min/1.73m2")
    active_meds = meds[(meds.START <= MY_END) & (meds.STOP.isna() | (meds.STOP >= MY_START))]
    lines += ["", "Medications active during review period:"]
    for desc, grp in active_meds.groupby("DESCRIPTION"):
        stop = grp.STOP.max() if grp.STOP.notna().all() else None
        lines.append(f"  - {desc}" + (f" (stopped {stop:%Y-%m-%d})" if stop is not None and stop <= MY_END else ""))
    (NOTES / f"{short}.txt").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    NOTES.mkdir(parents=True, exist_ok=True)
    g = build()
    g.insert(0, "note_id", g.patient_id.str.split("-").str[0])
    g.to_csv(OUT / "gold_labels.csv", index=False)
    print(f"Cohort: {len(g)} patients")
    print(f"GSD denominator: {int(g.gsd_denominator.sum())}, gaps: {int((g.gsd_gap == True).sum())}")
    print(f"KED denominator: {int((g.ked_denominator == True).sum())}, gaps: {int((g.ked_gap == True).sum())}")
    print(f"EED denominator: {int((g.eed_denominator == True).sum())}, gaps: {int((g.eed_gap == True).sum())}")
    print("Retinopathy findings:", g.retinopathy_finding.value_counts().to_dict())
    print(f"Diabetes with UACR >= 30 but no diabetic kidney diagnosis (query): {int(g.dm_albuminuria_uncoded.sum())}")
    print(f"Possible AKI on nephrotoxic drug (query chronicity): {int(g.possible_aki_query.sum())}")
    print(f"Overtreatment query (HbA1c < {OVERTREAT_A1C}% on insulin/sulfonylurea): {int(g.overtreatment_query.sum())}")
    print(f"Unaddressed prior-year critical eGFR: {int(g.prior_critical_unaddressed.sum())}")
    print(f"CBP denominator: {int(g.cbp_denominator.sum())}, gaps: {int((g.cbp_gap == True).sum())}")
    print(f"HCC 37 coded: {int(g.hcc37_coded.sum())}, supported: {int((g.hcc37_supported == True).sum())}")
    print("CKD HCC findings:", g.ckd_finding.value_counts().to_dict())
    allc = pd.Series(";".join(g.expected_icd10.fillna("")).split(";")).replace("", pd.NA).dropna()
    print("Expected ICD-10 codes:", allc.value_counts().to_dict())
    print(f"CKD suspected but not coded: {int(g.ckd_suspect_uncoded.sum())}")
    print(f"Hyperglycemia on list without HbA1c >= 7 (query provider): {int(g.hyperglycemia_stale.sum())}")
    print(f"Data-quality flags: HbA1c <4% in diabetes {int(g.dq_a1c_implausible.sum())}, "
          f"eGFR swing >50 within 30 days {int(g.dq_egfr_swing.sum())}, "
          f"creatinine >15 {int(g.dq_creatinine_implausible.sum())}, any {int(g.dq_any.sum())}")
    print(f"eGFR > 150: {int(g.dq_egfr_implausible.sum())}; results excluded from decisions: "
          f"{int(g.n_results_excluded.sum())} in {int((g.n_results_excluded > 0).sum())} patients")
    print(f"Critical-value alerts: {int(g.alert_critical.sum())} patients")
    alerts = []
    for _, x in g.iterrows():
        if x.alert_critical:
            alerts.append({"priority": "1 - critical value", "note_id": x.note_id, "detail": x.alert_reasons})
        if x.dq_a1c_implausible:
            alerts.append({"priority": "2 - verify value", "note_id": x.note_id,
                           "detail": "HbA1c below 4.0% in diabetes or above 20%: verify value; GSD gap stays open until verified. "
                                     "Provider query: if CKD/anemia is present HbA1c may be unreliable; consider fructosamine or CGM (GMI)"})
        if x.dq_egfr_implausible:
            alerts.append({"priority": "2 - verify value", "note_id": x.note_id, "detail": "eGFR above 150 mL/min/1.73m2"})
        if x.dq_creatinine_implausible:
            alerts.append({"priority": "2 - verify value", "note_id": x.note_id,
                           "detail": "Serum creatinine above 15 mg/dL without end-stage renal disease on the list"})
        if x.prior_critical_unaddressed:
            alerts.append({"priority": "2 - unaddressed critical value", "note_id": x.note_id,
                           "detail": f"Prior-year {x.prior_critical_detail}; no ESRD on the problem list: provider query, confirm follow-up"})
        if x.overtreatment_query:
            alerts.append({"priority": "2 - review treatment", "note_id": x.note_id,
                           "detail": f"HbA1c {x.gsd_last_a1c}% on insulin or a sulfonylurea: hypoglycemia risk, provider query to review/de-escalate"})
        if x.dq_egfr_swing:
            alerts.append({"priority": "2 - verify value", "note_id": x.note_id,
                           "detail": "eGFR changed by more than 50 within 30 days"})
    (ROOT / "review").mkdir(exist_ok=True)
    pd.DataFrame(alerts).sort_values(["priority", "note_id"]).to_csv(ROOT / "review/alert_queue.csv", index=False)
    print(f"Alert queue: {len(alerts)} alerts -> review/alert_queue.csv")
