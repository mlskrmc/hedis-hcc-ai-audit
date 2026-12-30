"""Expected ICD-10-CM codes and CMS-HCC V28 categories from a synthetic problem list (simplified, reviewer-approved).

Rules (see docs/clinical_criteria.md):
- Diabetes: E11.22 if diabetic kidney disease with documented CKD; E11.29 for other diabetic kidney complications
  (microalbuminuria/proteinuria) without CKD; E11.40 neuropathy; E11.3x retinopathy with severity and laterality from the latest eye exam
  (E11.329x mild / E11.339x moderate NPDR; 1 right, 2 left, 3 bilateral; E11.319 when no positive exam);
  E11.65 only when hyperglycemia is on the problem list AND the most recent HbA1c in the period is >= 7.0%
  (supporting evidence); otherwise the hyperglycemia entry is treated as stale (query the provider);
  E11.9 when no complication code applies.
- CKD (highest documented stage): N18.1, N18.2; stage 3 split by the most recent eGFR in the period
  (45-59 -> N18.31 / 3a, 30-44 -> N18.32 / 3b, otherwise N18.30); N18.4; ESRD N18.6.
- Hypertension: I10 without CKD; with CKD the link is presumed (ICD-10-CM I.C.9.a.2):
  I12.9 (CKD 1-4) / I12.0 (ESRD); with heart failure as well, I13.0 (CKD 1-4) / I13.2 (ESRD).
  Hypertension with heart failure and no CKD: I11.0. Heart failure adds I50.9.
"""

HCC_MAP = {
    "E11.22": "HCC 37", "E11.29": "HCC 37", "E11.40": "HCC 37", "E11.329": "HCC 37",
    "E11.65": "HCC 38", "E11.9": "HCC 38",
    "N18.30": "HCC 329", "N18.31": "HCC 329", "N18.32": "HCC 328", "N18.4": "HCC 327", "N18.6": "HCC 326",
    "I50.9": "HCC 226",
}

DM = "Diabetes mellitus type 2 (disorder)"
DM_KIDNEY = {"Disorder of kidney due to diabetes mellitus (disorder)",
             "Microalbuminuria due to type 2 diabetes mellitus (disorder)",
             "Proteinuria due to type 2 diabetes mellitus (disorder)"}
DM_NEURO = "Neuropathy due to type 2 diabetes mellitus (disorder)"
DM_RETINO = "Nonproliferative diabetic retinopathy due to type II diabetes mellitus"  # Synthea has no "(disorder)" here
HYPERGLYCEMIA = "Hyperglycemia (disorder)"
HTN = "Essential hypertension (disorder)"
HF = "Chronic congestive heart failure (disorder)"
CKD = {"Chronic kidney disease stage 1 (disorder)": 1, "Chronic kidney disease stage 2 (disorder)": 2,
       "Chronic kidney disease stage 3 (disorder)": 3, "Chronic kidney disease stage 4 (disorder)": 4,
       "End-stage renal disease (disorder)": 5}


def ckd_code(stage, last_egfr):
    if stage == 3:
        if last_egfr is not None and 45 <= last_egfr < 60:
            return "N18.31"
        if last_egfr is not None and 30 <= last_egfr < 45:
            return "N18.32"
        return "N18.30"
    return {1: "N18.1", 2: "N18.2", 4: "N18.4", 5: "N18.6"}[stage]


RETINO_SEVERITY = {"Mild non-proliferative retinopathy": ("E11.329", 1),
                   "Moderate non-proliferative retinopathy": ("E11.339", 2)}


def retinopathy_codes(right, left):
    """Laterality-specific E11.3x codes from the latest eye exam (severity text per eye, or None).
    Macular edema is not recorded in the data, so 'without macular edema' is used. Different severities
    in the two eyes are coded separately (7th character 1 = right, 2 = left, 3 = bilateral)."""
    r, l = RETINO_SEVERITY.get(right), RETINO_SEVERITY.get(left)
    if r and l and r[0] == l[0]:
        return [r[0] + "3"]
    return [x[0] + side for x, side in ((r, "1"), (l, "2")) if x]


def expected_codes(dx, last_egfr, last_a1c=None, retino=None):
    """retino: E11.3x codes from the latest eye exam, used when retinopathy is on the problem list."""
    """dx: active problem-list descriptions; last_egfr / last_a1c: most recent results in the period or None."""
    codes = []
    stages = [CKD[d] for d in dx if d in CKD]
    stage = max(stages) if stages else None
    has_dm = DM in dx or bool(dx & DM_KIDNEY) or DM_NEURO in dx or DM_RETINO in dx

    if has_dm:
        dm_codes = []
        if dx & DM_KIDNEY:
            dm_codes.append("E11.22" if stage else "E11.29")
        if DM_NEURO in dx:
            dm_codes.append("E11.40")
        if DM_RETINO in dx:
            dm_codes += retino or ["E11.319"]  # no positive exam to specify severity/eye
        if HYPERGLYCEMIA in dx and last_a1c is not None and last_a1c >= 7.0:
            dm_codes.append("E11.65")
        codes += dm_codes or ["E11.9"]

    if stage:
        codes.append(ckd_code(stage, last_egfr))

    htn, hf = HTN in dx, HF in dx
    if htn and stage:
        if hf:
            codes.append("I13.2" if stage == 5 else "I13.0")
        else:
            codes.append("I12.0" if stage == 5 else "I12.9")
    elif htn:
        codes.append("I11.0" if hf else "I10")
    if hf:
        codes.append("I50.9")
    return sorted(set(codes))


def hccs(codes):
    return sorted({HCC_MAP.get(c, "HCC 37" if c.startswith("E11.3") else None) for c in codes} - {None})


def stale_hyperglycemia(dx, last_a1c):
    """Hyperglycemia on the problem list without a recent HbA1c >= 7.0% to support it."""
    return HYPERGLYCEMIA in dx and (last_a1c is None or last_a1c < 7.0)


# Long-term (current) drug therapy Z79 codes (ICD-10-CM Official Guidelines FY2027, I.C.4.a.3 for diabetes drugs).
# "Current" = a medication not stopped by the end of the review period.
ORAL_HYPOGLYCEMIC = ("metformin", "glipizide", "glyburide", "glimepiride", "sitagliptin", "linagliptin",
                     "pioglitazone", "empagliflozin", "dapagliflozin", "canagliflozin")
INJECTABLE_NON_INSULIN = ("liraglutide", "semaglutide", "dulaglutide", "exenatide", "tirzepatide")
ANTICOAGULANT = ("warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban", "enoxaparin")
ANTIPLATELET = ("clopidogrel", "prasugrel", "ticagrelor")


def z79_codes(current_meds):
    """current_meds: descriptions of medications still active at the end of the review period."""
    text = " ".join(current_meds).lower()
    has = lambda names: any(n in text for n in names)
    insulin, oral, inj = "insulin" in text, has(ORAL_HYPOGLYCEMIC), has(INJECTABLE_NON_INSULIN)
    codes = []
    if insulin:
        codes.append("Z79.4")
    if oral:
        codes.append("Z79.84")
    if inj:
        # insulin + injectable non-insulin -> Z79.4 + Z79.85; oral + injectable non-insulin -> Z79.84 + Z79.899
        codes.append("Z79.899" if oral and not insulin else "Z79.85")
    if has(ANTICOAGULANT):
        codes.append("Z79.01")
    if has(ANTIPLATELET):
        codes.append("Z79.02")
    if "aspirin" in text:
        codes.append("Z79.82")
    return codes


# CMS-HCC V28 hierarchies used here: within a group only the most severe HCC counts for payment.
HIERARCHIES = [["HCC 37", "HCC 38"], ["HCC 326", "HCC 327", "HCC 328", "HCC 329"]]


def hcc_hierarchy(hcc_list):
    s = set(hcc_list)
    for grp in HIERARCHIES:
        present = [h for h in grp if h in s]
        for h in present[1:]:
            s.discard(h)
    return sorted(s)
