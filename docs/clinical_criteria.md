# Clinical criteria (simplified)

Review period: 2026-01-01 to 2026-11-30 ("as of" review date). Patients who died before the end of the period are excluded.
These rules are teaching simplifications of HEDIS MY2026 and CMS-HCC V28 logic, not the official specifications.

## HEDIS-style quality gaps

| Measure | Denominator | Gap (not met) |
|---|---|---|
| GSD – Glycemic Status Assessment for Patients with Diabetes | Active diabetes diagnosis, age 18–75 | No HbA1c in the period, or most recent HbA1c ≥ 8.0% |
| CBP – Controlling High Blood Pressure | Active essential hypertension, age 18–85 | No BP in the period, or most recent BP ≥ 140 systolic or ≥ 90 diastolic |

Not modeled: exclusions (hospice, frailty/advanced illness, palliative care), representative-reading rules, and the second-diagnosis requirement.

## Risk adjustment (HCC) documentation support

| Category | Coded when | Supported when (simplified MEAT) |
|---|---|---|
| HCC 37 – Diabetes with chronic complications | Problem list has diabetic kidney disease, microalbuminuria, proteinuria, neuropathy or retinopathy | ≥ 1 face-to-face visit in the period **and** related monitoring in the period (eGFR or urine albumin for kidney complications; HbA1c for neuropathy/retinopathy) |
| HCC 329 / 327 / 326 – CKD stage 3 / stage 4 / ESRD | Highest CKD stage on the problem list | Most recent eGFR in the period fits the coded stage (stage 3: 30–59, stage 4: 15–29, ESRD: < 15). Otherwise flagged as *higher stage suggested*, *lower stage suggested* or *no eGFR in period* |
| CKD stage 1 / 2 (no HCC, but coding accuracy) | Highest CKD stage on the problem list is 1 or 2 | eGFR is ≥ 60 by definition, so the code needs kidney-damage evidence: urine albumin/creatinine ratio ≥ 30 mg/g in the period = *albuminuria supported*; no UACR but a positive urine protein dipstick = *weak evidence* (a normal UACR outranks a positive dipstick) (dipstick is a screening test; KDIGO uses UACR); neither = *no kidney damage evidence*; most recent eGFR < 60 = *higher stage suggested* |
| Suspected, uncoded CKD | No CKD stage 3+ coded (eGFR route) / no CKD of any stage coded (albuminuria route) | ≥ 2 eGFR results < 60 at least 90 days apart, **or** ≥ 2 UACR ≥ 30 mg/g at least 90 days apart (KDIGO 3-month chronicity) |

## ICD-10-CM coding and HCC mapping (reviewer-approved, simplified)

| Situation on the problem list | ICD-10-CM | CMS-HCC V28 |
|---|---|---|
| Type 2 diabetes, no complication | E11.9 | HCC 38 |
| Diabetes with hyperglycemia on the problem list **and** most recent HbA1c in the period ≥ 7.0% as supporting evidence | E11.65 | HCC 38 |
| Diabetic kidney disease with documented CKD | E11.22 + N18.x | HCC 37 |
| Diabetic microalbuminuria/proteinuria without CKD on the list | E11.29 | HCC 37 |
| Diabetic neuropathy | E11.40 | HCC 37 |
| Non-proliferative diabetic retinopathy (severity + eye from latest exam) | E11.329x / E11.339x, or E11.319 | HCC 37 |
| CKD stage 1 / 2 | N18.1 / N18.2 | – |
| CKD stage 3, latest eGFR 45–59 / 30–44 / other | N18.31 / N18.32 / N18.30 | HCC 329 / 328 / 329 |
| CKD stage 4 | N18.4 | HCC 327 |
| End-stage renal disease | N18.6 | HCC 326 |
| Hypertension, no CKD (no heart failure / with heart failure) | I10 / I11.0 | – |
| Hypertension + CKD 1–4 (presumed link) | I12.9 | – |
| Hypertension + ESRD | I12.0 | – (ESRD via N18.6) |
| Hypertension + CKD + heart failure (CKD 1–4 / ESRD) | I13.0 / I13.2 | – |
| Heart failure | I50.9 | HCC 226 |

Reviewer decision: Synthea never closes a "Hyperglycemia" entry, so it often stays on the list while HbA1c is normal. Such an entry is treated as stale (E11.9, plus a "query the provider" flag) rather than coded E11.65.

Reviewer note: CKD staging uses eGFR, serum creatinine and albuminuria together (KDIGO G and A categories); chart summaries show UACR with its A1/A2/A3 category, serum creatinine and dipstick protein.

Reviewer note: the stage 3a/3b split follows the most recent eGFR, a practice convention in our team; strict coding takes the stage from the provider's documentation and would query the provider when only "stage 3" is written.

## Diabetes care measures added at clinician request

| Measure | Denominator | Gap closed when |
|---|---|---|
| KED – Kidney Health Evaluation for Patients With Diabetes | Diabetes, age 18–85, no ESRD | **Both** an eGFR and a urine albumin/creatinine ratio in the period (a test that was done counts even if the value is implausible) |
| EED – Eye Exam for Patients With Diabetes | Diabetes, age 18–75 | Diabetic retinal eye exam in the period, **or** an exam in the prior year showing no retinopathy in either eye |

Diabetic albuminuria: when the problem list documents microalbuminuria or proteinuria due to diabetes (without CKD), the code is E11.29 alone; R80.9 is not added because E11.29 is the combination code (AAPC Primary Care Coding Alert; AHA Coding Clinic 3Q 2025 addresses this case). A UACR ≥ 30 mg/g in a patient with diabetes but no diabetic kidney diagnosis on the list is **not coded from the lab value** (abnormal findings are coded only when the provider documents their significance); it is flagged as a provider query.

Long-term (current) drug therapy (Z79), from medications still active at the end of the period (ICD-10-CM Official Guidelines FY2027, I.C.4.a.3): Z79.4 insulin, Z79.84 oral hypoglycemics, Z79.85 injectable non-insulin antidiabetics; insulin + oral → Z79.4 and Z79.84; insulin + injectable non-insulin → Z79.4 and Z79.85; oral + injectable non-insulin → Z79.84 and Z79.899. Also Z79.01 anticoagulants, Z79.02 antiplatelets, Z79.82 aspirin. Z79 codes do not map to a CMS-HCC. Not modelled: insulin given only temporarily (e.g. during a hospital stay), which should not get Z79.4.

Retinopathy coding check: the latest eye exam (period or prior year) is compared with the problem list — *coded and supported*, *coded but exam negative*, *coded with no exam*, or *found on exam but not coded* (provider query). Retinopathy codes carry severity and laterality from the exam (E11.329x mild, E11.339x moderate NPDR; 1 right, 2 left, 3 bilateral; macular edema is not recorded in the data, so "without macular edema"); E11.319 when no exam shows retinopathy. The 4-character E11.329 is not a billable code.

## Reviewer findings from run 1 (clinician review)

- **Heart failure needs documentation.** Ischemic heart disease is not heart failure, and cardiac medications (nitroglycerin, metoprolol, clopidogrel) do not establish it. Clinical support for a heart failure diagnosis includes symptoms and signs (dyspnea, orthopnea, PND, bilateral edema, JVD, crackles, S3, rapid weight gain), BNP/NT-proBNP, echocardiography, and imaging (chest X-ray congestion, cardiomegaly, effusion). With suggestive evidence but no documented diagnosis, the action is a provider query, not a code. With CKD and hypertension, documented heart failure is coded I13.0 (CKD 1–4) or I13.2 (ESRD), plus I50.x.
- **CKD stage is coded from the provider's documented stage only.** An eGFR pointing to a higher stage (for example eGFR 21.9 with stage 3 documented, which suggests stage 4) is a provider query; the query carries the stage the latest plausible eGFR suggests (G3a/G3b/G4/G5). A single eGFR < 15 is a critical value, not ESRD.
- **Acute kidney injury vs CKD.** When a nephrotoxic drug (cisplatin, carboplatin, ifosfamide, methotrexate, aminoglycosides, vancomycin, amphotericin) is given in the period and an eGFR falls by ≥ 30% from the previous result within 30 days, the eGFR swings may be acute kidney injury. The chart is flagged *possible AKI — confirm chronicity* (provider query) instead of *suspected CKD*; CKD needs abnormal results for ≥ 3 months.

- **CBP excludes ESRD and kidney transplant** (HEDIS exclusion): patients with ESRD, dialysis or a kidney transplant, including awaiting transplant, are removed from the CBP denominator.
- **Overtreatment / hypoglycemia risk** (clinician-set threshold): latest plausible HbA1c below 5.4% in a patient on insulin or a sulfonylurea → provider query to review or de-escalate treatment. Not a HEDIS measure; a patient-safety check.
- **Unaddressed prior-year critical value:** an eGFR below 15 in the year before the period with ESRD still not on the problem list → provider query to confirm follow-up. Review-period critical alerts are unchanged.

- **MEAT is a documentation standard, not a HEDIS rule.** Risk adjustment auditors expect each coded condition to be supported in a face-to-face encounter note by at least one MEAT element (Monitor, Evaluate, Assess/Address, Treat). No rule requires a specific test such as UACR. This dataset has no provider notes, so HCC support is approximated as an encounter in the period plus condition-specific evidence (an eGFR or UACR for a diabetic kidney complication). A real audit reads the note.

## Implausible results are excluded from decisions (clinician-defined)

Implausible results stay in the chart and in the alert queue ("verify value"), but HEDIS, CKD staging, HCC support and ICD-10 decisions use only plausible results: HbA1c < 4% in diabetes or > 20%; eGFR > 150; serum creatinine > 15 mg/dL without ESRD; both results of an eGFR pair differing by > 50 within 30 days (which one is wrong cannot be known). If no plausible HbA1c remains, the GSD gap stays open until the value is verified. Reviewer note: in this cohort every patient with an implausible HbA1c (2.4–3.9%) is on insulin or metformin and has CKD, so the diabetes is real and the value is not. The provider query asks to verify the value and, because HbA1c can be unreliable in CKD and anemia (falsely low with hemolysis, blood loss, transfusion or ESA therapy; falsely high with iron, B12 or folate deficiency), to consider fructosamine or a CGM-based GMI, which GSD accepts. Official HEDIS reporting would count the value as reported; this audit deliberately does not close a gap on an implausible result. Critical-value alerts use every result, implausible or not: a suspicious critical value still reaches the clinician.

## Data-quality flags (clinician-defined)

Decision: keep Synthea's lab values as generated and treat implausible values as an audit dimension of their own. The clinician reviewer judged these patterns as possible but highly unlikely within a few weeks, so they are flagged for review rather than corrected:

| Flag | Rule |
|---|---|
| Implausible HbA1c | Patient with diabetes has any HbA1c below 4.0% in the period |
| eGFR swing | Two consecutive eGFR results within 30 days differ by more than 50 mL/min/1.73m² |
| Creatinine implausible | Serum creatinine > 15 mg/dL without end-stage renal disease on the problem list |

The model is scored on whether it raises any data-quality flag when the rules do.

## Critical-value alerts

Like a lab calling the physician about a critical result, the pipeline writes an alert queue for the reviewer (`review/alert_queue.csv`), most urgent first:

| Priority | Rule |
|---|---|
| 1 – critical value | Any BP ≥ 180 systolic or ≥ 120 diastolic (severe hypertension), or any eGFR < 15 when end-stage renal disease is not on the problem list |
| 2 – verify value | The data-quality flags above (possible but clinically unlikely values) |

The model is also asked to list critical results and is scored on whether it raises an alert when the rules do.

## Known data limitations (Synthea)

Synthea lab values are generated from simple models and can be clinically implausible (for example HbA1c below 4% while on insulin, or eGFR swinging between 5 and 140 within weeks). Earlier CKD stages also stay "active" after a patient progresses. The model is asked to report these as data-quality flags, and the clinician review records them as "data issue".
