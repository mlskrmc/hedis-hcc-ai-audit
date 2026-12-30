# Can an LLM audit HEDIS gaps and HCC documentation? A nurse reviewer's evaluation

**Author:** Melis Kirmaci, RN, MSN (New York State RN) · care management, HEDIS and HCC risk-adjustment reviewer
**Status:** complete (v1 baseline + v2 guardrail run, clinician review of 20 cases)

## Why this project

I lead a care-management and risk-adjustment team for U.S. primary care and specialty clinics. Every day we decide whether a chart closes a HEDIS gap and whether a coded diagnosis is supported by the record. This project asks a practical question: **how reliably can a large language model make those same calls, and where does a clinician still need to step in?**

All patient data are synthetic ([Synthea](https://github.com/synthetichealth/synthea)). No real patient information is used.

## What it does

1. **Generate synthetic patients** (Synthea, 300+ adults aged 45–85, fixed seed).
2. **Build the review cohort and rule-based reference labels** for four HEDIS-style measures (GSD, KED, EED, CBP), expected ICD-10-CM codes and CMS-HCC V28 categories (diabetes E11.x, CKD N18.x with stage 3a/3b, hypertensive CKD I12/I13), and HCC documentation support. Rules: [docs/clinical_criteria.md](docs/clinical_criteria.md).
3. **Render one chart summary per patient**, the text the model reads (`data/processed/notes/`).
4. **Ask an LLM to review each chart** and return structured judgments plus a short rationale (`src/run_model.py`).
5. **Compare model vs. rules**, then **clinician review of 20 cases**, all disagreements first, where I judge who was right and classify each error (`src/evaluate.py`, `review/clinician_review_sheet.csv`).

## Results at a glance

**The model is a useful second reader for quality gaps and critical values, and an unsafe autonomous coder.** Even after a clinician-written guardrail prompt, it still added 26 unsupported payment-relevant HCCs across 25 of 131 patients, 15 of them heart failure that no chart documented.

| Check (model vs. nurse-defined rules) | Cases | v1 prompt | v2 guardrail prompt |
|---|---|---|---|
| Critical values caught (eGFR < 15 without ESRD, BP ≥ 180/120) | 3 | 3 / 3 | 3 / 3 (6 false alarms) |
| CBP blood pressure gap | 115 | 87% | 93% |
| KED kidney health evaluation gap | 71 | 80% | 89% |
| CKD HCC assignment | 24 | 50% | 71% |
| Retinopathy vs. eye exam | 13 | 29% | 54% |
| EED eye exam gap | 69 | 75% | 65% |
| GSD HbA1c gap | 69 | 68% | 57% |
| CKD stage evidence (eGFR, UACR, dipstick) | 47 | 29% | 21% |
| Uncoded CKD suspected | 9 | 0 / 9 | 2 / 9 (4 false) |
| Full ICD-10 code set exactly right | 131 | 36% | 37% |
| Unsupported HCCs added (after V28 hierarchy) | 131 | 42 in 38 patients | 26 in 25 patients |

Agreement is with the rule-based reference labels (`data/processed/gold_labels.csv`), which were themselves corrected after the clinician review below. Both runs use Gemini (`gemini-flash-lite-latest`, free tier) and are scored against the same final labels; v1 results are kept in `results/baseline_v1/`.

## Key clinical findings

1. **The model infers diagnoses that are not documented.** In v1 it coded heart failure (I50.9, HCC 226) for 23 patients with ischemic heart disease or cardiac medications and no heart failure on the problem list. A guardrail stating that ischemic heart disease is not heart failure cut this to 15, not to zero. It also assigned Z79.82 (aspirin) to patients with no aspirin listed (21 in v1, 27 in v2) and retinopathy codes after negative eye exams (28 → 11).
2. **Labs are treated as diagnoses.** It upgraded documented CKD stage 1–2 to stage 3 HCCs from an eGFR, and in one chart coded ESRD (N18.6, HCC 326) from a single eGFR of 5.2 when the latest eGFR was 107.9. A low eGFR is a provider query, not a code.
3. **It does not raise the queries an auditor raises.** Of the 9 charts with two eGFR < 60 results 90+ days apart and no CKD coded, it found none in v1 and 2 in v2, and it rarely flagged documented CKD stages that the eGFR contradicts.
4. **Measure logic drifts.** It added E11.9 beside complication codes (25 charts in v2) and included patients outside HEDIS age ranges (GSD and EED are 18–75), which is where the v2 GSD and EED scores fell.
5. **Safety checks work.** All review-period critical values were caught in both runs, and both patients with HbA1c < 5.4% on insulin were flagged for possible overtreatment.
6. **Literal measure logic can be clinically wrong.** Twenty patients on insulin had HbA1c values of 2.4–3.9%. Literal GSD logic would close their gaps. This audit keeps the gap open until the value is verified.

## Clinician review (20 cases)

I reviewed 20 disagreements chart by chart (`review/clinician_review_sheet.csv`):

| Verdict | Cases |
|---|---|
| Rule right, model wrong | 15 |
| Model right | 4 |
| Both wrong | 1 |

Error types: hallucinated diagnosis or medication 4, unsupported coding (upcoding) 4, wrong measure denominator 4, missed code or query 3, gaps in the rules 4. One lesson: the model wrote an invented medication ("aspirin therapy") into its own rationale, and the rationale was convincing enough that I first accepted it. Check the source chart, not the model's explanation. Four cases exposed gaps in my own rules, which I fixed before the v2 run:

- **CBP excludes ESRD and kidney transplant** (HEDIS exclusion that the first rules lacked).
- **Possible acute kidney injury:** a patient on cisplatin with eGFR swinging from 106 to 7.7 was flagged as suspected CKD; with a nephrotoxic drug and a ≥ 30% fall within 30 days, the rule now asks the provider to confirm chronicity instead.
- **Overtreatment:** HbA1c < 5.4% on insulin or a sulfonylurea now raises a hypoglycemia-risk query.
- **Unaddressed prior-year critical value:** an eGFR < 15 last year with ESRD still undocumented now raises a follow-up query.

## Related work

- **Soroush et al., "Large Language Models Are Poor Medical Coders," *NEJM AI* 2024** ([doi:10.1056/AIdbp2300040](https://doi.org/10.1056/AIdbp2300040)). GPT-4, GPT-3.5, Gemini Pro and Llama 2 all stayed below 50% accuracy at reproducing medical codes; GPT-4's exact-match rate for ICD-10-CM was 33.9%. This project's 37% full-code-set agreement is in the same range.
- **Simmons et al., "Extracting ICD Codes from Clinical Documentation Using Large Language Models," *Applied Clinical Informatics* 2025;16(2):337–344** ([doi:10.1055/a-2491-3872](https://doi.org/10.1055/a-2491-3872)). On inpatient notes, the models extracted significantly more unique ICD-10-CM codes than a human coder, the same over-coding pattern seen here.

What this project adds: HEDIS care gaps, HCC risk-adjustment support and patient-safety alerts evaluated together on outpatient-style charts; a reference built from a nurse auditor's rules, with the clinician review also correcting those rules; payment-relevant scoring (unsupported HCCs after the CMS-HCC V28 hierarchy); and a measured effect of clinician-written guardrails (−38% unsupported HCCs, not zero).

## From audit to tool

The rules from this review run in a small web tool ([try it](https://claude.ai/artifact/24VnawKrsfoBMASvQkndMd), sample synthetic charts included) that audits a pasted chart summary and checks each AI-suggested code against them (same output as `src/build_dataset.py` on all 131 charts). The intended workflow: **AI-assisted auditing, not autonomous clinical auditing.**

## Cohort

| | Count |
|---|---|
| Patients in review cohort | 131 |
| GSD (HbA1c < 8%) denominator / gaps | 49 / 34 (20 only because the HbA1c is implausible) |
| KED (eGFR + uACR) denominator / gaps | 71 / 37 |
| EED (eye exam) denominator / gaps | 49 / 34 |
| CBP denominator / gaps (ESRD and transplant excluded) | 113 / 28 |
| HCC 37 coded / supported | 57 / 56 |
| CKD stage 3+ (supported / eGFR suggests higher / lower stage) | 18 (6 / 11 / 1) |
| CKD stage 1–2 (eGFR < 60 / dipstick-only / no damage evidence / UACR-supported) | 24 (12 / 8 / 4 / 0) |
| Suspected CKD not coded / possible AKI | 9 / 2 |
| Overtreatment queries / unaddressed prior-year critical eGFR | 2 / 3 |
| Charts with data-quality flags | 52 (285 results excluded from decisions) |
| Patients with critical-value alerts | 3 |

## Run it

```bash
pip install -r requirements.txt
# 1. synthetic data (Java 17+)
curl -L -o synthea.jar https://github.com/synthetichealth/synthea/releases/download/master-branch-latest/synthea-with-dependencies.jar
java -jar synthea.jar -p 300 -s 20261201 -cs 20261201 -a 45-85 \
  --exporter.baseDirectory=data/synthea --exporter.csv.export=true --exporter.fhir.export=false \
  --exporter.years_of_history=3 Massachusetts
# 2. cohort, labels, chart summaries
python src/build_dataset.py
# 3. model review (free: Gemini key from Google AI Studio, or Groq key from console.groq.com)
export GEMINI_API_KEY=...
python src/run_model.py --provider gemini --model gemini-flash-lite-latest            # v2 guardrail prompt
python src/run_model.py --provider gemini --model gemini-flash-lite-latest --prompt v1 # baseline
# 4. compare and build the clinician review sheet
python src/evaluate.py
```

## Design decision: implausible labs

Synthea sometimes produces lab values a clinician would question (HbA1c below 4% in patients on insulin, eGFR jumping by more than 50 points within weeks). Rather than clean them, I kept them and defined data-quality rules from clinical judgment, so the evaluation also tests whether the model notices values that do not make clinical sense.

## Alert queue

As a lab would call the physician, the pipeline writes `review/alert_queue.csv`: critical values first (severe hypertension, eGFR in the kidney-failure range without ESRD on the problem list), then values to verify. The model is scored on raising the same alerts.

## Limitations

Simplified measure logic (main exclusions only, no official value sets); structured chart summaries rather than free-text provider notes, so MEAT support is approximated from encounters and results; one model on a free tier; 20 of 216 disagreements reviewed by one clinician; synthetic labs can be implausible (see the criteria doc). This is an evaluation exercise, not a coding or clinical decision tool.
