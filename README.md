# Case C - Record April for Electrical Global, pricing review for eMobility?

## 1. The Situation

Message from the Corporate Controller:

> "Two things from this month's GL dashboard. First, Electrical Global had an incredible April and revenue went through the roof. I want to call it out in the leadership update. Second, eMobility's gross margin keeps sliding, so I'm launching a pricing review for eMobility next week. Before I do either, Data Engineering, please confirm the numbers by Friday. I'd also like to know how clean our month-end close really is."

## 2. Your role and your task

You are a Data Engineer in the Finance Data Engineering team. You have 6 months (Jan–Jun 2026) of accounting entries from the company's general ledger (the main accounting record). The data covers 10 group companies in different countries, and each company records amounts in its own currency (e.g., INR, EUR, USD).

Your job:

1. Clean the raw data and build a repeatable pipeline (code that produces the same result every time it runs).
2. Check that the books balance: for every journal entry, and for every company each month, total debits should equal total credits. This check is called a trial balance.
3. Calculate gross margin % (sales minus the cost of making the products, divided by sales) for each business segment, in USD, for each month.
4. Measure month-end close quality: how many entries were keyed in by hand (manual) and how many were posted late.
5. Tell the Controller (the company's head of accounting) whether the two claims in the message above are correct. If not, explain what is actually happening and what they should do instead.

## 3. Key terms (read these first)

| Term | What it means |
|---|---|
| Journal entry | An accounting transaction identified by `journal_id`, with at least one debit line and one credit line. It can have more than two lines when amounts are split across accounts; total debits should equal total credits. |
| Debit and credit | The two sides of an accounting entry. A balanced journal has equal total debits and credits. |
| Trial balance | A check that total debits equal total credits for each company and fiscal period. |
| Fiscal period | The accounting month used for reporting (`fiscal_period`). |
| GL account | A code on each journal line that identifies what the amount relates to, such as sales revenue, cash or an expense. Look up `gl_account` in `chart_of_accounts` to find the account's name and category. |
| Financial statement line (`fs_line`) | Classifies accounts into Revenue, Cost of Sales and other categories. |
| Gross margin % | `(Revenue - Cost of Sales) / Revenue × 100`. |
| Intercompany account | An account used to record transactions between companies within the same corporate group, such as one group company selling goods to another. In this case study, these accounts are marked `is_intercompany = Y` in `chart_of_accounts` and must be excluded from segment gross margin. |
| Cost center | A code identifying the department or team responsible for a cost, such as Manufacturing or Finance. A journal line's `cost_center` can be looked up in `cost_centers` to find its company, function and owner. |
| Manual journal | An accounting entry keyed in by a person rather than generated automatically by a system, for example to correct an error or record a month-end adjustment. Identified by `source = MANUAL`. |
| Late journal | An accounting entry recorded after the case study's month-end deadline. It is late if `entry_timestamp` is on or after the fifth calendar day of the month following its `fiscal_period`; for example, an April entry recorded on May 5 or later is late. |
| FX rate | A foreign exchange rate that converts an amount from one currency to another. In this case study, multiply the local-currency amount by `avg_rate` from `fx_rates` for the matching currency and fiscal period to get USD. |

## 4. How to calculate

Use `fiscal_period` for reporting. Convert amounts to USD at that period's `avg_rate`: **USD amount = local amount × `avg_rate`**.

### A. Journal and monthly trial-balance checks

- For each `journal_id`, compare total `debit_amount` and total `credit_amount`.
- For each `company_code` and `fiscal_period`, compare total debits and credits.
- Identify and report imbalances, including their size and impact.

### B. Gross margin % by segment and month in USD (Jan to Jun 2026)

**Gross margin % = (Revenue - Cost of Sales) / Revenue × 100**

- Use `chart_of_accounts.fs_line` to identify Revenue and Cost of Sales.
- Exclude accounts where `is_intercompany = Y`.
- Group by business segment and month.
- Apply accounting debit/credit signs consistently and explain the calculation.

### C. Month-end close quality

- A journal is **late** if `entry_timestamp` falls on or after the fifth calendar day of the month after its `fiscal_period`.
- `source = MANUAL` identifies manually keyed journals.
- **Manual journal % = manual journals / total journals × 100** for each `fiscal_period`.

Document your definitions, exceptions and treatment of data-quality issues for all of the above.

## 5. The Data

| File Name | What one row is | Columns |
|---|---|---|
| gl_journal_lines | journal line  (11,239 rows) | journal_id, line_no, company_code, fiscal_period, posting_date, entry_timestamp, gl_account, cost_center, debit_amount, credit_amount, currency, source, created_by, line_text |
| chart_of_accounts | GL account  (31 rows) | gl_account, account_name, account_type, fs_line, is_intercompany |
| cost_centers | cost center  (60 rows) | cost_center, company_code, function, cc_owner, valid_from, valid_to, active_flag |
| company_codes | legal entity  (10 rows) | company_code, entity_name, country, local_currency, segment, region, source_erp |
| fx_rates | currency x month  (72 rows) | rate_month, from_currency, to_currency, avg_rate |

### Getting started

- Download the source CSVs from the `input_data/` folder and `Data_Dictionary_Case_C.xlsx`.
- Use `submission_yourname_case_c/` as the sample submission folder, with `Case_C_Results.xlsx` and a `code/` folder.
- The data dictionary explains the source columns and examples.

## 6. Before you start

- The data comes straight from source systems and has **NOT** been cleaned. Finding and explaining data-quality issues is part of the assessment.
- Dates and GL accounts are stored as text exactly as extracted.
- Do not edit the data files manually. Perform every cleaning and transformation step in reproducible code.
- Do not silently drop rows. Explain each fix, flag, rejection or assumption.
- If something is unclear, make a reasonable assumption, document it and continue.

## 7. What to submit

- **Recommendation:** Address it to the leader who sent the message. Open with a clear go / no-go / modified plan in the first three lines, and back it with no more than 5 numbers. It should fit on one screen.
- **Data profiling & quality:** List the data problems you found, how many rows or how much value each affects, and what you did about it (fix / flag / reject). Never drop rows silently.
- **ETL pipeline:** SQL and/or Python that reads the raw CSVs, cleans them, and loads a clean target model. It must run end-to-end with one command and reproduce every number in your recommendation. Show row counts in vs. out.
- **KPIs & chart:** Gross margin % by segment and month, trial balance check, and close quality (manual journal % and late postings by period). Each chart or table goes in its own tab, with its one-line purpose in cell B2.

## 8. How to submit

1. Download `submission_yourname_case_c/` and replace `yourname` with your name.
2. Complete `Case_C_Results.xlsx`, including the `Submission` and `AI Declaration` tabs, and place your pipeline code in `code/`.
3. Zip the completed folder as `YourName_CaseC.zip`.
4. Email the ZIP as instructed.

## 9. Using AI tools (you must tell us)

You may use AI tools such as ChatGPT, Claude, Copilot or Gemini. Using AI will not cost you marks; not disclosing it will.

If you used AI, complete the **`AI Declaration`** tab in the Results workbook:

- which tool(s) and what you used them for
- 2-3 key prompts
- how you checked the output (row counts, totals, spot checks)
- the benefit you got
- what worked well
- what did not work well, and at least one place you disagreed with or corrected the AI

You must be able to explain every line of code you submit. In the interview, you may be asked to change a rule live.

This is mock data and safe to use in prompts. In a real job, never paste confidential company data into public AI tools.

All company, vendor, customer and amount data in this case study is fictitious and created for assessment only.

---

## 10. ETL Pipeline Implementation & Transformation Rules

### Project Structure

```text
case-c-gl-margin-analysis/
├── input_data/                      # Read-only raw source CSVs
├── Data_Dictionary_Case_C.xlsx      # Column definitions & business rules
├── src/
│   ├── data_loading.py              # Read-only CSV + Data Dictionary extraction
│   ├── data_cleaning.py             # Deterministic cleaning & exception capture
│   ├── transformations.py           # Star-schema joins, USD translation, analytical flags
│   ├── validation.py                # Raw vs. clean & analytical integrity checks
│   ├── calculations.py              # Trial balance, segment GM%, close quality & memo
│   ├── excel_report.py              # Styled 7-tab Case_C_Results.xlsx workbook + charts
│   └── main.py                      # Reproducible end-to-end ETL & reporting entrypoint
├── output/
│   ├── Case_C_Results.xlsx          # Styled 7-tab Excel report with charts & conditional formatting
│   ├── gl_analytical_dataset.csv    # Final clean analytical dataset (11,229 rows)
│   ├── analytical/                  # Analytical line-level & journal-header tables
│   ├── cleaned/                     # Cleaned reference & GL staging tables
│   ├── exceptions/                  # Rejected records, exception rows & audit logs
│   ├── kpis/                        # Trial balances, Gross Margin %, Close Quality & memo
│   ├── reports/                     # Data-quality summary, imbalance log & MD report
│   └── logs/etl_pipeline.log        # Execution log
├── submission_yourname_case_c/
│   └── Case_C_Results.xlsx          # Populated Case C submission workbook
├── tests/
│   ├── test_cleaning_and_validation.py
│   ├── test_transformations_and_pipeline.py
│   └── test_calculations_and_excel.py
├── pyproject.toml
└── requirements.txt
```

### How to Run

Install dependencies (if not already installed):

```bash
pip install -r requirements.txt
```

Run the complete end-to-end ETL pipeline with one command from the project root:

```bash
python src/main.py
```

Run the automated test suite:

```bash
pytest -v
```

### Cleaning & Transformation Rules

1. **Read-Only Extraction & Dictionary Verification (`data_loading.py`)**
   - All five CSVs (`gl_journal_lines.csv`, `chart_of_accounts.csv`, `cost_centers.csv`, `company_codes.csv`, `fx_rates.csv`) are loaded strictly as strings (`dtype=str`, `keep_default_na=False`) with exact schema validation. Original source files are never modified.
   - `Data_Dictionary_Case_C.xlsx` is parsed to verify column definitions and business semantics.

2. **Deduplication & Exception Preservation (`data_cleaning.py`)**
   - **`gl_journal_lines`**: 10 exact duplicate rows across 5 journals (`JECA012026000369`, `JECN012026000243`, `JEMX012026000293`, `JEUS012026000190`, `JEUS012026000343`) are removed (`keep="first"`) from the clean dataset (11,239 raw -> 11,229 clean) and preserved in `output/exceptions/rejected_gl_lines.csv`.
   - **`chart_of_accounts`**: Duplicate `gl_account = 410000` (`Services Revenue (old)`) is rejected to `output/exceptions/rejected_reference_records.csv` (31 raw -> 30 clean), preventing 2× join fan-out across 371 Service Revenue lines. Lowercase `fs_line` values (`balance sheet`, `sg&a`, `r&d`, `revenue`) are normalized to canonical casing (`Balance Sheet`, `SG&A`, `R&D`, `Revenue`).

3. **Standardization & Non-Invention Policy (`data_cleaning.py`)**
   - **GL account formatting**: Leading/trailing whitespace and trailing `.0` suffixes on `gl_account` (20 rows) are stripped while retaining `gl_account_raw`.
   - **Unmapped GL account (`599999`)**: 4 `MANUAL` bank-park lines posting to `599999` do not exist in `chart_of_accounts.csv`. **No synthetic account mapping is invented**: they are tagged `fs_line = "UNMAPPED"`, `is_unmapped_gl_account = True`, and excluded from segment gross margin (`is_excluded_from_segment_gm = True`) while keeping their cash-offset journals intact for trial balance checks.
   - **Debit/credit normalization**: 6 lines with negative `debit_amount` (and `credit_amount = 0`) are normalized to positive `credit_amount` (`debit_amount = 0.0`), preserving `signed_amount_local = debit_amount - credit_amount` and fixing raw debit/credit sums.
   - **Currency imputation**: 10 blank `currency` values are deterministically backfilled from `company_codes.local_currency` (100% matched by `company_code`).
   - **Dates & fiscal period**: `posting_date` (`YYYY-MM-DD`) and `entry_timestamp` (`YYYY-MM-DD HH:MM:SS`) are parsed across SAP and ORACLE. 14 rows where `posting_date` falls outside `fiscal_period` (and `entry_timestamp < posting_date`) are retained and flagged (`is_posting_date_period_mismatch = True`); per the Data Dictionary, `fiscal_period` governs reporting.
   - **FX rates**:
     - `INR 2026-04` (`73.828`, an inverted USD/INR quote) is mathematically corrected via reciprocal `1 / 73.828 = 0.013545`.
     - `EUR 2026-03` duplicate source rows (`1.070357` and `1.086412`) are consolidated to their arithmetic mean (`1.0783845`) with both raw rows preserved in `rejected_reference_records.csv`.
     - `BRL 2026-05` is missing in `fx_rates.csv`. **No synthetic FX rate is invented**: `fx_rates_clean` contains 71 observed currency-month rows, `BRL 2026-05` is logged as `MISSING_FX_RATE` (`FLAGGED_NOT_INVENTED`), and the 188 `BR01` `2026-05` GL lines retain local `BRL` amounts with `fx_rate_to_usd` and USD columns left `NaN` (`is_fx_translated = False`).

4. **Star-Schema Joins, Ownership & Validity Validation (`transformations.py`)**
   - Every join (`chart_of_accounts` on `gl_account`, `company_codes` on `company_code`, `cost_centers` on `cost_center`, `fx_rates` on `(fiscal_period, currency)`) enforces `validate="many_to_one"` to guarantee zero row fan-out.
   - Source `journal_id`, `line_no`, and `raw_row_index` are preserved on every row, and a companion `output/analytical/journal_header_analytical.csv` (3,929 unique journals) is produced.
   - Cost-center ownership (`cost_centers.company_code == gl.company_code`) and validity windows (`valid_from` to `valid_to`) are checked per `fiscal_period`: 16 P&L lines missing `cost_center` are flagged `MISSING_ON_PL`, and 299 clean lines (300 raw) posted in Apr–Jun 2026 to 4 closed cost centers (`valid_to = 2026-03-31`, `active_flag = N`) are flagged `EXPIRED_OR_INACTIVE`.

5. **USD Translation, Intercompany Exclusion & Close-Quality Flags (`transformations.py`)**
   - Where an official FX rate exists (`is_fx_translated = True`), `debit_usd`, `credit_usd`, and `signed_amount_usd` are computed as `local_amount * avg_rate` rounded to 2 decimal places.
   - Intercompany accounts (`chart_of_accounts.is_intercompany == "Y"`, i.e. `420000` and `540000`) are tagged `is_excluded_from_segment_gm = True` and `gm_category = "Intercompany Excluded"`, ensuring `revenue_usd = 0.0` and `cogs_usd = 0.0` on intercompany lines.
   - Close-quality attributes are attached per line and journal: `is_manual_journal` (`source == "MANUAL"`), `late_cutoff_timestamp` (5th calendar day `00:00:00` of the month following `fiscal_period`), and `is_late_posting` (`entry_timestamp >= late_cutoff_timestamp`).

