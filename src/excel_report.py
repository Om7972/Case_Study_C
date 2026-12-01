"""Professional 7-tab Excel workbook generator (Case_C_Results.xlsx) using OpenPyXL."""

from __future__ import annotations

from pathlib import Path

import openpyxl
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from src.calculations import CalculationResults
from src.data_cleaning import CleanedDatasets
from src.validation import ValidationResult


NAVY_FILL = PatternFill("solid", fgColor="1F4E78")
SUBHEADER_FILL = PatternFill("solid", fgColor="D9E1F2")
ZEBRA_FILL = PatternFill("solid", fgColor="F9FAFB")
PASS_FILL = PatternFill("solid", fgColor="E2EFDA")
WARN_FILL = PatternFill("solid", fgColor="FFF2CC")
ALERT_FILL = PatternFill("solid", fgColor="FCE4D6")
INPUT_FILL = PatternFill("solid", fgColor="FFF9DB")
NOTE_FILL = PatternFill("solid", fgColor="F2F4F8")

TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="1F4E78")
PURPOSE_FONT = Font(name="Calibri", size=10, italic=True, color="333333")
SECTION_FONT = Font(name="Calibri", size=11, bold=True, color="1F4E78")
HEADER_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="000000")
BODY_FONT = Font(name="Calibri", size=10, bold=False, color="000000")

RED_CF_FONT = Font(name="Calibri", size=10, bold=True, color="9C0006")
AMBER_CF_FONT = Font(name="Calibri", size=10, bold=False, color="9C6500")
GREEN_CF_FONT = Font(name="Calibri", size=10, bold=False, color="006100")

THIN_SIDE = Side(style="thin", color="D9D9D9")
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)


def _style_header_row(ws, row_idx: int, start_col: int, headers: list[str]) -> None:
    for offset, text in enumerate(headers):
        cell = ws.cell(row_idx, start_col + offset, text)
        cell.fill = NAVY_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = CELL_BORDER
    ws.row_dimensions[row_idx].height = 24


def _auto_fit_columns(ws, min_width: int = 11, max_width: int = 44) -> None:
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = 0
        for cell in col:
            if cell.row <= 2 and cell.column == 2:
                continue  # Keep B1/B2 banners from stretching column B
            val = "" if cell.value is None else str(cell.value)
            first_line = val.splitlines()[0] if val else ""
            max_len = max(max_len, len(first_line))
        ws.column_dimensions[col_letter].width = max(min_width, min(max_width, max_len + 4))


def _write_purpose_banner(ws, title: str, purpose: str) -> None:
    ws["B1"] = title
    ws["B1"].font = TITLE_FONT
    ws["B2"] = f"Purpose: {purpose}"
    ws["B2"].font = PURPOSE_FONT
    ws.views.sheetView[0].showGridLines = True


def _write_notes_block(ws, start_row: int, title: str, notes: list[tuple[str, str]]) -> int:
    ws.cell(start_row, 2, title).font = SECTION_FONT
    r_idx = start_row + 1
    for label, text in notes:
        c_lbl = ws.cell(r_idx, 2, label)
        c_lbl.font = BOLD_FONT
        c_lbl.fill = SUBHEADER_FILL
        c_lbl.border = CELL_BORDER
        c_lbl.alignment = Alignment(vertical="top", wrap_text=True)

        ws.merge_cells(start_row=r_idx, start_column=3, end_row=r_idx, end_column=7)
        c_txt = ws.cell(r_idx, 3, text)
        c_txt.font = BODY_FONT
        c_txt.fill = NOTE_FILL
        c_txt.alignment = Alignment(vertical="top", wrap_text=True)
        for col_i in range(3, 8):
            ws.cell(r_idx, col_i).border = CELL_BORDER
        ws.row_dimensions[r_idx].height = 30 if len(text) > 105 else 22
        r_idx += 1
    return r_idx - 1


def _write_dataframe_table(
    ws,
    start_row: int,
    start_col: int,
    df: pd.DataFrame,
    headers: list[str] | None = None,
    formats: dict[str, str] | None = None,
    status_col: str | None = None,
    add_autofilter: bool = False,
) -> int:
    """Write a DataFrame as a styled table and optionally attach an Excel AutoFilter."""
    cols = list(df.columns)
    hdrs = headers or cols
    _style_header_row(ws, start_row, start_col, hdrs)

    for r_offset, (_, row) in enumerate(df.iterrows(), start=1):
        r_idx = start_row + r_offset
        zebra = r_offset % 2 == 0
        for c_offset, col_name in enumerate(cols):
            val = row[col_name]
            if pd.isna(val):
                val = None
            cell = ws.cell(r_idx, start_col + c_offset, val)
            cell.font = BODY_FONT
            cell.border = CELL_BORDER
            if zebra:
                cell.fill = ZEBRA_FILL
            if formats and col_name in formats and val is not None:
                cell.number_format = formats[col_name]
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

            if status_col and col_name == status_col and val is not None:
                sval = str(val).upper()
                if any(k in sval for k in ["PASS", "BALANCED", "COMPLETE", "TRUE"]):
                    cell.fill = PASS_FILL
                elif any(k in sval for k in ["MATERIAL", "PARTIAL", "MISSING_FX_ALL", "ZERO_REVENUE", "FALSE"]):
                    cell.fill = ALERT_FILL
                elif any(k in sval for k in ["ROUNDING", "FLAGGED"]):
                    cell.fill = WARN_FILL

    end_row = start_row + len(df)
    if add_autofilter and len(df) > 0:
        start_letter = get_column_letter(start_col)
        end_letter = get_column_letter(start_col + len(cols) - 1)
        ws.auto_filter.ref = f"{start_letter}{start_row}:{end_letter}{end_row}"
    return end_row


# ---------------------------------------------------------------------------
# 1. Submission
# ---------------------------------------------------------------------------
def _build_submission_sheet(
    wb: openpyxl.Workbook,
    cleaned: CleanedDatasets,
    validation: ValidationResult,
    kpis: CalculationResults,
) -> None:
    ws = wb.active
    ws.title = "Submission"
    ws.views.sheetView[0].showGridLines = True
    m = kpis.recommendation_metrics

    ws["B2"] = "Submission — Case C: General Ledger Financial Data Analysis"
    ws["B2"].font = TITLE_FONT

    meta_rows = [
        ("Candidate / Team", "Finance Data Engineering (Case C)"),
        ("Date submitted", "2026-12-01"),
        ("Case (A / B / C)", "Case C — General Ledger Financial Data Analysis"),
    ]
    for idx, (label, val) in enumerate(meta_rows, start=4):
        ws.cell(idx, 3, label).font = BOLD_FONT
        ws.cell(idx, 3).fill = SUBHEADER_FILL
        ws.cell(idx, 3).border = CELL_BORDER
        ws.merge_cells(start_row=idx, start_column=4, end_row=idx, end_column=6)
        c = ws.cell(idx, 4, val)
        c.font = BODY_FONT
        c.fill = INPUT_FILL
        for col_i in range(4, 7):
            ws.cell(idx, col_i).border = CELL_BORDER

    # Section 1: Recommendation summary
    ws["B8"] = "1. Recommendation (see Recommendation tab for full memo)"
    ws["B8"].font = SECTION_FONT

    rec_blocks = [
        ("Decision", m["decision"]),
        (
            "Summary\n(3 lines)",
            (
                f"1) NO-GO on Electrical Global April callout: Clean April USD revenue was ${m['eg_apr_rev_usd']:,.2f} "
                f"({m['eg_apr_mom_pct']:+.2f}% vs. March ${m['eg_mar_rev_usd']:,.2f}); the apparent surge was an inverted INR 2026-04 FX quote (73.828).\n"
                f"2) MODIFIED PLAN for eMobility: Defer reactive pricing review; GM% bottomed in March ({m['emob_mar_gm']:.2f}%) and rebounded +{m['emob_rebound_bps']} bps to {m['emob_jun_gm']:.2f}% in June (H1 avg {m['emob_h1_gm']:.2f}% remains lowest).\n"
                f"3) Close Controls: {m['manual_pct']:.2f}% manual journals ({m['manual_cnt']:,}/{m['total_journals']:,}) and {m['late_pct']:.2f}% late postings (100% manual, peaking at {m['may_late_pct']:.2f}% in May), plus {m['material_unbalanced_count']} unbalanced AUTO-INV journals (${m['material_unbalanced_usd']:,.2f})."
            ),
        ),
        (
            "Supporting detail",
            (
                "Cleaning removed 10 exact duplicate GL lines, deduplicated COA 410000 (preventing 2x fan-out on 371 lines), "
                "inverted INR 2026-04 (73.828 -> 0.013545), consolidated duplicate EUR 2026-03 rates, and preserved missing BRL 2026-05 "
                "FX (188 BR01 May lines left untranslated in USD; BR01 local GM% = 26.39%) and unmapped account 599999 without inventing data."
            ),
        ),
    ]
    row_ptr = 9
    for lbl, txt in rec_blocks:
        ws.cell(row_ptr, 3, lbl).font = BOLD_FONT
        ws.cell(row_ptr, 3).fill = SUBHEADER_FILL
        ws.cell(row_ptr, 3).alignment = Alignment(vertical="top", wrap_text=True)
        ws.cell(row_ptr, 3).border = CELL_BORDER
        ws.merge_cells(start_row=row_ptr, start_column=4, end_row=row_ptr, end_column=6)
        c = ws.cell(row_ptr, 4, txt)
        c.font = BODY_FONT
        c.fill = INPUT_FILL
        c.alignment = Alignment(vertical="top", wrap_text=True)
        for col_i in range(4, 7):
            ws.cell(row_ptr, col_i).border = CELL_BORDER
        ws.row_dimensions[row_ptr].height = 68 if "Summary" in lbl else (48 if "Supporting" in lbl else 22)
        row_ptr += 1

    # Key numbers (max 5)
    row_ptr += 1
    ws.cell(row_ptr, 3, "Key numbers (max 5)").font = BOLD_FONT
    row_ptr += 1
    key_df = pd.DataFrame(
        [
            [1, f"${m['eg_apr_rev_usd']:,.2f}", "Electrical Global Apr 2026 Revenue (USD)", "Sum(-signed_usd) on Revenue excl. IC; -7.59% MoM vs Mar", "Gross Margin"],
            [2, f"{m['emob_mar_gm']:.2f}% -> {m['emob_jun_gm']:.2f}%", "eMobility GM% rebound (Mar trough to Jun peak)", "(Rev - COGS) / Rev * 100 in USD excl. IC (+535 bps)", "Gross Margin"],
            [3, f"{m['manual_pct']:.2f}%", "Manual journal share (Jan-Jun 2026)", f"{m['manual_cnt']} MANUAL journals / {m['total_journals']:,} distinct journals", "Close Quality"],
            [4, f"{m['late_pct']:.2f}%", "Late posting rate (>=5th day of next month)", f"{m['late_cnt']} late journals (100% MANUAL); May peak {m['may_late_pct']:.2f}%", "Close Quality"],
            [5, f"${m['material_unbalanced_usd']:,.2f}", "Material trial balance imbalances (4 AUTO-INV)", "Sum(debit - credit) across 4 BR01/IN01 10%-short-credit JEs", "Trial Balance"],
        ],
        columns=["#", "Number", "What it shows", "How you calculated it", "Source tab / table"],
    )
    row_ptr = _write_dataframe_table(ws, row_ptr, 2, key_df)

    # Section 2: Data Quality summary
    row_ptr += 2
    ws.cell(row_ptr, 2, "2. Data Quality Findings (summary — full detail on Data Quality tab)").font = SECTION_FONT
    row_ptr += 1
    dq_rows = validation.summary_df[validation.summary_df["raw_issues"] > 0][
        ["table_name", "check_name", "raw_issues", "financial_value_usd", "disposition", "notes"]
    ].copy()
    dq_rows.insert(0, "#", range(1, len(dq_rows) + 1))
    dq_rows.columns = ["#", "Table", "Issue found", "Raw count", "USD impact", "Disposition", "Reason / details"]
    row_ptr = _write_dataframe_table(
        ws,
        row_ptr,
        2,
        dq_rows,
        formats={"Raw count": "#,##0", "USD impact": "$#,##0.00"},
    )

    # Section 3: ETL pipeline & target model
    row_ptr += 2
    ws.cell(row_ptr, 2, "3. ETL pipeline & target model").font = SECTION_FONT
    row_ptr += 1
    etl_df = cleaned.row_reconciliation.copy()
    etl_df.insert(0, "#", range(1, len(etl_df) + 1))
    etl_df["grain"] = [
        "1 unique company_code",
        "1 unique gl_account",
        "1 unique cost_center",
        "1 unique (rate_month, from_currency)",
        "1 unique (journal_id, line_no)",
    ]
    etl_df["in_out"] = etl_df.apply(
        lambda r: f"{r['rows_raw']:,} -> {r['rows_clean']:,} / {r['rows_rejected']} rej", axis=1
    )
    etl_show = etl_df[["#", "table_name", "grain", "in_out", "notes"]]
    etl_show.columns = ["#", "Target table", "Grain (1 row =)", "Rows in -> loaded / rejected", "Reconciliation check"]
    row_ptr = _write_dataframe_table(ws, row_ptr, 2, etl_show)

    row_ptr += 1
    for lbl, val in [
        ("How to run (one command)", "python src/main.py"),
        (
            "Design notes (layers, re-runnability, tests)",
            "Modular src/ pipeline (data_loading -> data_cleaning -> transformations -> validation -> calculations -> excel_report); raw CSVs read-only; no synthetic FX/account invention; 9 pytest tests verify invariants & reproducibility.",
        ),
    ]:
        ws.cell(row_ptr, 3, lbl).font = BOLD_FONT
        ws.cell(row_ptr, 3).fill = SUBHEADER_FILL
        ws.cell(row_ptr, 3).border = CELL_BORDER
        ws.merge_cells(start_row=row_ptr, start_column=4, end_row=row_ptr, end_column=6)
        c = ws.cell(row_ptr, 4, val)
        c.font = BODY_FONT
        c.alignment = Alignment(wrap_text=True, vertical="center")
        for col_i in range(4, 7):
            ws.cell(row_ptr, col_i).border = CELL_BORDER
        ws.row_dimensions[row_ptr].height = 30 if "Design" in lbl else 20
        row_ptr += 1

    # Section 4: Workbook tabs index
    row_ptr += 2
    ws.cell(row_ptr, 2, "4. KPIs & supporting analysis").font = SECTION_FONT
    row_ptr += 1
    kpi_index = pd.DataFrame(
        [
            [1, "Data Quality", "Profiles all 5 CSVs, tracks rejections/corrections, and quantifies USD financial impact.", "INR FX fix prevented $108.58B distortion; BRL May FX missing (not invented)", "Raw vs. clean reconciliation & USD impact"],
            [2, "Trial Balance", "Validates journal and company-month debit-credit balances with imbalance highlighting.", "523 unbalanced JEs (519 +/-0.01 rounding; 4 material AUTO-INV = $30,278.63)", "sum(debit) - sum(credit) per journal & company-month"],
            [3, "Gross Margin", "Tracks monthly segment gross margin % in USD (Jan-Jun 2026), excluding intercompany.", "Electrical Global Apr $27.01M (-7.59% MoM); eMobility +535 bps Mar->Jun", "(Revenue - COGS) / Revenue * 100 in USD excl. IC"],
            [4, "Close Quality", "Measures manual journal % and late posting discipline across periods and entities.", "10.21% manual (401/3,929); 1.43% late (56/3,929, 100% manual)", "Distinct journal_id counts; late >= 5th day of next month"],
            [5, "Recommendation", "Presents the Controller decision memo, supporting KPIs, and prioritized action plan.", "NO-GO on Electrical Global callout; MODIFIED PLAN for eMobility", "Controller review backed by <=5 headline figures"],
        ],
        columns=["#", "Tab name", "One-line purpose (cell B2)", "Key takeaway", "Methodology"],
    )
    row_ptr = _write_dataframe_table(ws, row_ptr, 2, kpi_index)

    # Section 5: Code
    row_ptr += 2
    ws.cell(row_ptr, 2, "5. Code").font = SECTION_FONT
    row_ptr += 1
    for lbl, val in [
        ("Tool / language", "Python 3.13, Pandas, NumPy, OpenPyXL, Pytest"),
        ("Pipeline entrypoint & modules", "src/main.py (data_loading.py, data_cleaning.py, transformations.py, validation.py, calculations.py, excel_report.py)"),
    ]:
        ws.cell(row_ptr, 3, lbl).font = BOLD_FONT
        ws.cell(row_ptr, 3).fill = SUBHEADER_FILL
        ws.cell(row_ptr, 3).border = CELL_BORDER
        ws.merge_cells(start_row=row_ptr, start_column=4, end_row=row_ptr, end_column=6)
        ws.cell(row_ptr, 4, val).font = BODY_FONT
        for col_i in range(4, 7):
            ws.cell(row_ptr, col_i).border = CELL_BORDER
        row_ptr += 1

    ws.column_dimensions["A"].width = 3
    ws.column_dimensions["B"].width = 6
    ws.column_dimensions["C"].width = 28
    ws.column_dimensions["D"].width = 36
    ws.column_dimensions["E"].width = 36
    ws.column_dimensions["F"].width = 44


# ---------------------------------------------------------------------------
# 2. AI Declaration
# ---------------------------------------------------------------------------
def _build_ai_declaration_sheet(wb: openpyxl.Workbook) -> None:
    ws = wb.create_sheet("AI Declaration")
    ws.views.sheetView[0].showGridLines = True
    ws["B2"] = "6. Use of AI tools (mandatory disclosure)"
    ws["B2"].font = TITLE_FONT

    entries = [
        ("AI tool(s) used", "Google Antigravity (ChatGPT was not used in this workflow)"),
        (
            "What each tool was used for",
            "Google Antigravity: Read-only schema/DQ profiling of the 5 CSVs and Data Dictionary, designing and implementing the modular Python ETL pipeline (data_loading, data_cleaning, transformations, validation, calculations, excel_report), writing the pytest suite, and formatting Case_C_Results.xlsx.",
        ),
        (
            "2-3 key prompts (as typed)",
            "1) 'Inspect schemas, row counts, data types and data-quality issues. Explain findings and wait for my review.'\n"
            "2) 'Perform comprehensive data profiling and cleaning... Never silently delete records.'\n"
            "3) 'Build the complete end-to-end ETL pipeline... Do not invent missing FX rates or account mappings.'",
        ),
        (
            "How I validated the generated code and results",
            "Verified raw vs. clean row reconciliation across all 5 CSVs and signed local totals; verified SHA-256 hashes of input_data/ remain unchanged; executed `python src/main.py` end-to-end and ran the pytest suite covering deduplication, FX/COA fixes, intercompany exclusion, zero-revenue/missing-FX edge cases, Excel workbook opening/chart references, and two-run byte reproducibility; spot-checked IN01 April FX (73.828 -> 0.013545), DE01 monthly margins, and the 4 unbalanced AUTO-INV journals.",
        ),
        (
            "Benefits of using AI",
            "Accelerated root-cause discovery across 11,239 GL lines (uncovering inverted INR FX, COA 410000 duplication, negative debits, and 10% short credits) and enforced clean, repeatable modular Python engineering with automated tests.",
        ),
        (
            "What worked well",
            "Systematic cross-table DQ profiling, strict many-to-one join validation, preservation of rejected/exception datasets, and rapid iteration on OpenPyXL styling and native charts.",
        ),
        (
            "What did not work well",
            "Initial AI cleaning interpolated missing BRL 2026-05 FX rates synthetically, and initial journal_header grouping split 4 journals (3,933 vs 3,929) because two lines shared different created_by user IDs.",
        ),
        (
            "One AI-generated suggestion reviewed, disagreed with, or corrected",
            "Rejected the AI's initial linear interpolation of the missing BRL 2026-05 FX rate so no missing rates or account mappings are invented (left USD as NULL/NaN and reported BR01 local BRL margin separately), and corrected journal_header aggregation to group strictly by journal_id.",
        ),
        ("Declaration: I can explain every line of code I submit (Yes / No)", "Yes"),
    ]

    for row_idx, (label, val) in enumerate(entries, start=3):
        c_lbl = ws.cell(row_idx, 3, label)
        c_lbl.font = BOLD_FONT
        c_lbl.fill = SUBHEADER_FILL
        c_lbl.alignment = Alignment(vertical="top", wrap_text=True)
        c_lbl.border = CELL_BORDER

        ws.merge_cells(start_row=row_idx, start_column=4, end_row=row_idx, end_column=6)
        c_val = ws.cell(row_idx, 4, val)
        c_val.font = BODY_FONT
        c_val.fill = INPUT_FILL
        c_val.alignment = Alignment(vertical="top", wrap_text=True)
        for col_i in range(4, 7):
            ws.cell(row_idx, col_i).border = CELL_BORDER
        ws.row_dimensions[row_idx].height = 46 if len(val) > 130 else (32 if len(val) > 70 else 22)

    ws.column_dimensions["A"].width = 3
    ws.column_dimensions["B"].width = 5
    ws.column_dimensions["C"].width = 40
    ws.column_dimensions["D"].width = 36
    ws.column_dimensions["E"].width = 36
    ws.column_dimensions["F"].width = 36


# ---------------------------------------------------------------------------
# 3. Data Quality
# ---------------------------------------------------------------------------
def _build_data_quality_sheet(
    wb: openpyxl.Workbook,
    cleaned: CleanedDatasets,
    validation: ValidationResult,
) -> None:
    ws = wb.create_sheet("Data Quality")
    _write_purpose_banner(
        ws,
        "Data Quality Profiling, Exceptions & Resolution Status",
        "Documents all source-to-clean row reconciliations, data-quality exceptions, financial impacts, and resolution status across all five CSVs.",
    )

    ws["B4"] = "1. Table Row-Count & Financial Reconciliation (Before vs. After Cleaning)"
    ws["B4"].font = SECTION_FONT
    rec_end = _write_dataframe_table(
        ws,
        5,
        2,
        cleaned.row_reconciliation,
        formats={
            "rows_raw": "#,##0",
            "rows_clean": "#,##0",
            "rows_rejected": "#,##0",
            "rows_imputed_added": "#,##0",
        },
        status_col="reconciled",
    )

    chk_start = rec_end + 2
    ws.cell(chk_start, 2, "2. Data-Quality Exceptions & Resolution Status (All 22 Validation Checks)").font = SECTION_FONT
    chk_end = _write_dataframe_table(
        ws,
        chk_start + 1,
        2,
        validation.summary_df,
        formats={
            "raw_issues": "#,##0",
            "clean_remaining_issues": "#,##0",
            "financial_value_usd": "$#,##0.00",
        },
        status_col="status",
        add_autofilter=True,
    )

    _write_notes_block(
        ws,
        chk_end + 2,
        "3. Source & Data-Quality Methodology Notes",
        [
            ("Source files", "input_data/gl_journal_lines.csv (11,239 rows), chart_of_accounts.csv (31 rows), cost_centers.csv (60 rows), company_codes.csv (10 rows), fx_rates.csv (72 rows), and Data_Dictionary_Case_C.xlsx."),
            ("No silent drops", "All 10 rejected duplicate GL lines and 1 duplicate COA row (410000) are preserved in output/exceptions/rejected_gl_lines.csv and rejected_reference_records.csv."),
            ("Non-invention policy", "Missing BRL 2026-05 FX rate and unmapped GL account 599999 are never fabricated; BRL 2026-05 USD remains NULL/NaN and 599999 remains UNMAPPED."),
            ("FX reciprocal fix", "INR 2026-04 quote 73.828 (USD/INR) was corrected to 1/73.828 = 0.013545 (INR/USD), preventing $108.58B USD gross volume distortion."),
        ],
    )

    ws.freeze_panes = "B5"
    _auto_fit_columns(ws)
    ws.column_dimensions["A"].width = 3


# ---------------------------------------------------------------------------
# 4. Trial Balance
# ---------------------------------------------------------------------------
def _build_trial_balance_sheet(
    wb: openpyxl.Workbook,
    kpis: CalculationResults,
) -> None:
    ws = wb.create_sheet("Trial Balance")
    _write_purpose_banner(
        ws,
        "Journal & Company-Month Trial Balance Validation",
        "Validates debit-credit balance at journal and company-month levels across Jan-Jun 2026 and highlights accounting imbalances.",
    )

    jtb = kpis.journal_trial_balance
    mat = jtb[jtb["tb_status"] == "MATERIAL_IMBALANCE"][
        ["journal_id", "company_code", "segment", "fiscal_period", "currency", "source", "debit_local", "credit_local", "diff_local", "diff_usd"]
    ].copy()

    ws["B4"] = "1. Trial Balance Exception Summary (Journal Level)"
    ws["B4"].font = SECTION_FONT
    summary_df = pd.DataFrame(
        [
            ["Total Distinct Clean Journals", int(len(jtb))],
            ["Strictly Balanced Journals (diff = 0.00)", int((jtb["tb_status"] == "BALANCED").sum())],
            ["Rounding Imbalances (0 < |diff| <= 0.05)", int((jtb["tb_status"] == "ROUNDING_IMBALANCE").sum())],
            ["Material Imbalances (|diff| > 0.05, all AUTO-INV)", int(len(mat))],
            ["Material Net Imbalance (USD)", round(float(mat["diff_usd"].sum()), 2)],
        ],
        columns=["Metric", "Value"],
    )
    sum_end = _write_dataframe_table(ws, 5, 2, summary_df, formats={"Value": "#,##0.00"})

    # Exception summary by severity & currency side-by-side or below
    exc_sum_start = sum_end + 2
    ws.cell(exc_sum_start, 2, "2. Exception Counts & Values by Severity and Currency").font = SECTION_FONT
    exc_sum_end = _write_dataframe_table(
        ws,
        exc_sum_start + 1,
        2,
        kpis.trial_balance_exception_summary,
        formats={
            "journal_count": "#,##0",
            "net_diff_local": "#,##0.00",
            "abs_diff_local": "#,##0.00",
            "net_diff_usd": "$#,##0.00",
            "abs_diff_usd": "$#,##0.00",
        },
        status_col="tb_status",
    )

    mat_start = exc_sum_end + 2
    ws.cell(mat_start, 2, "3. Material Journal Imbalances (|Debit - Credit| > 0.05)").font = SECTION_FONT
    mat_end = _write_dataframe_table(
        ws,
        mat_start + 1,
        2,
        mat,
        formats={
            "debit_local": "#,##0.00",
            "credit_local": "#,##0.00",
            "diff_local": "#,##0.00",
            "diff_usd": "$#,##0.00",
        },
    )
    # Conditional formatting on Material diff_local (col J = 10)
    ws.conditional_formatting.add(
        f"J{mat_start + 2}:J{mat_end}",
        CellIsRule(operator="notBetween", formula=["-0.05", "0.05"], fill=ALERT_FILL, font=RED_CF_FONT),
    )

    cm_start = mat_end + 2
    ws.cell(cm_start, 2, "4. Company x Month Trial Balance (All 60 Entity-Periods)").font = SECTION_FONT
    cm_show = kpis.company_month_trial_balance[
        [
            "fiscal_period",
            "company_code",
            "segment",
            "currency",
            "journal_count",
            "line_count",
            "debit_local",
            "credit_local",
            "diff_local",
            "fx_rate_to_usd",
            "debit_usd",
            "credit_usd",
            "diff_usd",
            "unbalanced_journals",
            "tb_status",
        ]
    ].copy()
    cm_hdr_row = cm_start + 1
    cm_end = _write_dataframe_table(
        ws,
        cm_hdr_row,
        2,
        cm_show,
        formats={
            "journal_count": "#,##0",
            "line_count": "#,##0",
            "debit_local": "#,##0.00",
            "credit_local": "#,##0.00",
            "diff_local": "#,##0.00",
            "fx_rate_to_usd": "0.000000",
            "debit_usd": "$#,##0.00",
            "credit_usd": "$#,##0.00",
            "diff_usd": "$#,##0.00",
            "unbalanced_journals": "#,##0",
        },
        status_col="tb_status",
        add_autofilter=True,
    )

    # Excel conditional formatting for diff_local (col J = 10) and diff_usd (col N = 14)
    first_data = cm_hdr_row + 1
    for col_letter in ["J", "N"]:
        rng = f"{col_letter}{first_data}:{col_letter}{cm_end}"
        ws.conditional_formatting.add(
            rng,
            CellIsRule(operator="notBetween", formula=["-0.05", "0.05"], fill=ALERT_FILL, font=RED_CF_FONT),
        )
        ws.conditional_formatting.add(
            rng,
            CellIsRule(operator="between", formula=["0.001", "0.05"], fill=WARN_FILL, font=AMBER_CF_FONT),
        )
        ws.conditional_formatting.add(
            rng,
            CellIsRule(operator="between", formula=["-0.05", "-0.001"], fill=WARN_FILL, font=AMBER_CF_FONT),
        )
        ws.conditional_formatting.add(
            rng,
            CellIsRule(operator="equal", formula=["0"], fill=PASS_FILL, font=GREEN_CF_FONT),
        )

    _write_notes_block(
        ws,
        cm_end + 2,
        "5. Source & Methodology Notes",
        [
            ("Source", "Cleaned GL dataset (11,229 lines across 3,929 distinct journals) after rejecting 10 exact duplicate lines."),
            ("Trial balance rule", "diff_local = sum(debit_amount) - sum(credit_amount). Minor +/-0.01 rounding across multi-line entries is flagged as ROUNDING_IMBALANCE; |diff| > 0.05 is escalated as MATERIAL_IMBALANCE."),
            ("Missing FX note", "BR01 2026-05 local BRL trial balance is complete and balanced (diff_local = 0.00); USD columns are left NULL/NaN because BRL 2026-05 FX is missing in fx_rates.csv."),
        ],
    )

    ws.freeze_panes = "B5"
    _auto_fit_columns(ws)
    ws.column_dimensions["A"].width = 3


# ---------------------------------------------------------------------------
# 5. Gross Margin
# ---------------------------------------------------------------------------
def _build_gross_margin_sheet(
    wb: openpyxl.Workbook,
    kpis: CalculationResults,
) -> None:
    ws = wb.create_sheet("Gross Margin")
    _write_purpose_banner(
        ws,
        "Segment Gross Margin % Analysis (USD, Excl. Intercompany)",
        "Calculates monthly gross margin % by business segment in USD from Jan-Jun 2026, excluding intercompany accounts.",
    )

    ws["B4"] = "1. Monthly Gross Margin % Matrix by Business Segment (USD)"
    ws["B4"].font = SECTION_FONT
    piv = kpis.gross_margin_pivot.copy()
    pct_cols = [c for c in piv.columns if c != "segment"]
    for c in pct_cols:
        piv[c] = (piv[c] / 100.0).round(4)
    piv_end = _write_dataframe_table(ws, 5, 2, piv, formats={c: "0.00%" for c in pct_cols})

    # Line chart of monthly Gross Margin % by Segment
    chart = LineChart()
    chart.title = "Monthly Gross Margin % by Business Segment (USD, Jan-Jun 2026)"
    chart.style = 10
    chart.y_axis.title = "Gross Margin %"
    chart.y_axis.number_format = "0.0%"
    chart.x_axis.title = "Fiscal Period"
    chart.width = 18
    chart.height = 10
    data_ref = Reference(ws, min_col=2, min_row=6, max_col=8, max_row=piv_end)
    cats_ref = Reference(ws, min_col=3, min_row=5, max_col=8, max_row=5)
    chart.add_data(data_ref, from_rows=True, titles_from_data=True)
    chart.set_categories(cats_ref)
    for s in chart.series:
        s.marker.symbol = "circle"
        s.marker.size = 5
    ws.add_chart(chart, "K4")

    # H1 Summary Table
    h1_start = piv_end + 2
    ws.cell(h1_start, 2, "2. H1 2026 Segment Totals (USD, Intercompany Excluded)").font = SECTION_FONT
    h1 = kpis.gross_margin_segment_h1.copy()
    h1["gross_margin_pct"] = (h1["gross_margin_pct"] / 100.0).round(4)
    h1_end = _write_dataframe_table(
        ws,
        h1_start + 1,
        2,
        h1,
        formats={
            "revenue_usd": "$#,##0.00",
            "cogs_usd": "$#,##0.00",
            "gross_profit_usd": "$#,##0.00",
            "untranslated_lines": "#,##0",
            "gross_margin_pct": "0.00%",
        },
    )

    # Segment x Month full table with AutoFilter
    det_start = h1_end + 2
    ws.cell(det_start, 2, "3. Detailed Segment x Month Revenue, COGS & Gross Margin % (USD)").font = SECTION_FONT
    det = kpis.gross_margin_segment_month.copy()
    det["gross_margin_pct"] = (det["gross_margin_pct"] / 100.0).round(4)
    det_end = _write_dataframe_table(
        ws,
        det_start + 1,
        2,
        det,
        formats={
            "revenue_usd": "$#,##0.00",
            "cogs_usd": "$#,##0.00",
            "gross_profit_usd": "$#,##0.00",
            "eligible_lines": "#,##0",
            "translated_lines": "#,##0",
            "untranslated_lines": "#,##0",
            "gross_margin_pct": "0.00%",
        },
        status_col="fx_status",
        add_autofilter=True,
    )

    br01_may = kpis.gross_margin_company_month[
        (kpis.gross_margin_company_month["company_code"] == "BR01")
        & (kpis.gross_margin_company_month["fiscal_period"] == "2026-05")
    ].iloc[0]

    _write_notes_block(
        ws,
        det_end + 2,
        "4. Source & Methodology Notes",
        [
            ("Source & filter", "chart_of_accounts.fs_line in {'Revenue', 'Cost of Sales'} joined to clean GL lines; accounts with is_intercompany = 'Y' (420000, 540000; 48 lines) and unmapped 599999 are excluded."),
            ("Accounting signs & USD", "Revenue (USD) = (credit_amount - debit_amount) * avg_rate; Cost of Sales (USD) = (debit_amount - credit_amount) * avg_rate; Gross Margin % = (Revenue - Cost of Sales) / Revenue * 100."),
            ("Zero-rev & missing FX", "Division by zero and 100%-untranslated periods return NaN (never fabricated). Vehicle 2026-05 USD reflects MX01 only because BRL 2026-05 FX is missing in fx_rates.csv."),
            ("BR01 May local margin", f"In local BRL, BR01 2026-05 recorded Revenue BRL {br01_may['revenue_local']:,.2f}, COGS BRL {br01_may['cogs_local']:,.2f}, Local Gross Margin = {br01_may['gm_local_pct']:.2f}%."),
        ],
    )

    ws.freeze_panes = "B5"
    _auto_fit_columns(ws)
    ws.column_dimensions["A"].width = 3


# ---------------------------------------------------------------------------
# 6. Close Quality
# ---------------------------------------------------------------------------
def _build_close_quality_sheet(
    wb: openpyxl.Workbook,
    kpis: CalculationResults,
) -> None:
    ws = wb.create_sheet("Close Quality")
    _write_purpose_banner(
        ws,
        "Month-End Close Quality (Manual Journals & Late Postings)",
        "Evaluates month-end close discipline via manual journal % and late posting analysis by fiscal period and legal entity.",
    )

    ws["B4"] = "1. Monthly Close Quality Metrics (Distinct Journal Grain, Jan-Jun 2026)"
    ws["B4"].font = SECTION_FONT
    cq_p = kpis.close_quality_by_period.copy()
    for col in ["manual_journal_pct", "late_posting_pct", "late_share_of_manual_pct"]:
        cq_p[col] = (cq_p[col] / 100.0).round(4)

    cq_end = _write_dataframe_table(
        ws,
        5,
        2,
        cq_p,
        formats={
            "total_journals": "#,##0",
            "manual_journals": "#,##0",
            "late_journals": "#,##0",
            "manual_and_late": "#,##0",
            "auto_journals": "#,##0",
            "manual_journal_pct": "0.00%",
            "late_posting_pct": "0.00%",
            "late_share_of_manual_pct": "0.00%",
        },
    )

    # Chart 1: Dedicated Manual Journal % by Fiscal Period
    manual_chart = BarChart()
    manual_chart.type = "col"
    manual_chart.title = "Manual Journal Percentage by Fiscal Period (Jan-Jun 2026)"
    manual_chart.style = 10
    manual_chart.y_axis.title = "Manual Journal %"
    manual_chart.y_axis.number_format = "0.0%"
    manual_chart.x_axis.title = "Fiscal Period"
    manual_chart.width = 16
    manual_chart.height = 9
    cats = Reference(ws, min_col=2, min_row=6, max_row=11)
    # Col 8 = manual_journal_pct (B=2 fiscal_period, C=3 total, D=4 manual, E=5 late, F=6 manual_and_late, G=7 auto, H=8 manual_journal_pct, I=9 late_posting_pct)
    manual_data = Reference(ws, min_col=8, max_col=8, min_row=5, max_row=11)
    manual_chart.add_data(manual_data, titles_from_data=True)
    manual_chart.set_categories(cats)
    ws.add_chart(manual_chart, "L4")

    # Chart 2: Late Posting Analysis (% by Fiscal Period)
    late_chart = BarChart()
    late_chart.type = "col"
    late_chart.title = "Late Posting Rate by Fiscal Period (>=5th Calendar Day)"
    late_chart.style = 11
    late_chart.y_axis.title = "Late Posting %"
    late_chart.y_axis.number_format = "0.0%"
    late_chart.x_axis.title = "Fiscal Period"
    late_chart.width = 16
    late_chart.height = 9
    late_data = Reference(ws, min_col=9, max_col=9, min_row=5, max_row=11)
    late_chart.add_data(late_data, titles_from_data=True)
    late_chart.set_categories(cats)
    ws.add_chart(late_chart, "L20")

    # Late Posting Analysis Summary Table
    lp_start = cq_end + 2
    ws.cell(lp_start, 2, "2. Late Posting Analysis (Source Concentration & Cutoff Compliance)").font = SECTION_FONT
    h1_row = kpis.close_quality_by_period[kpis.close_quality_by_period["fiscal_period"] == "H1_Total"].iloc[0]
    lp_df = pd.DataFrame(
        [
            ["Manual Journals (source = MANUAL)", int(h1_row["manual_journals"]), int(h1_row["late_journals"]), round(float(h1_row["late_share_of_manual_pct"]) / 100.0, 4), "100% of all 56 late postings originated from MANUAL entries (peak 16 / 22.86% in May 2026)."],
            ["Automated ERP Journals (AUTO-*)", int(h1_row["auto_journals"]), 0, 0.0, "Zero late postings across all 3,528 automated sub-ledger batches (AP, AR, INV, CASH, PAYROLL, FA, IC)."],
            ["All Journals (Jan-Jun 2026)", int(h1_row["total_journals"]), int(h1_row["late_journals"]), round(float(h1_row["late_posting_pct"]) / 100.0, 4), "56 late journals overall (1.43% of total); IE01 had 0 late entries while CA01 & IN01 tied highest at 2.05%."],
        ],
        columns=["Journal Source Group", "Total Distinct Journals", "Late Journals", "Late Rate", "Key Finding"],
    )
    lp_end = _write_dataframe_table(
        ws,
        lp_start + 1,
        2,
        lp_df,
        formats={
            "Total Distinct Journals": "#,##0",
            "Late Journals": "#,##0",
            "Late Rate": "0.00%",
        },
    )

    # Company-level breakdown with AutoFilter
    comp_start = lp_end + 2
    ws.cell(comp_start, 2, "3. Close Quality by Legal Entity (Jan-Jun 2026)").font = SECTION_FONT
    cq_c = kpis.close_quality_by_company.copy()
    for col in ["manual_journal_pct", "late_posting_pct"]:
        cq_c[col] = (cq_c[col] / 100.0).round(4)
    comp_end = _write_dataframe_table(
        ws,
        comp_start + 1,
        2,
        cq_c,
        formats={
            "total_journals": "#,##0",
            "manual_journals": "#,##0",
            "late_journals": "#,##0",
            "manual_and_late": "#,##0",
            "manual_journal_pct": "0.00%",
            "late_posting_pct": "0.00%",
        },
        add_autofilter=True,
    )

    _write_notes_block(
        ws,
        comp_end + 2,
        "4. Source & Methodology Notes",
        [
            ("Distinct journal grain", "Counts distinct journal_id values (3,929 journals total), never individual GL lines (11,229 lines)."),
            ("Manual journal rule", "Manual Journal % = count(distinct journal_id where source == 'MANUAL') / count(distinct journal_id) * 100."),
            ("Late posting rule", "A journal is late if entry_timestamp >= 5th calendar day 00:00:00 of the month following fiscal_period (e.g., >= 2026-05-05 00:00:00 for 2026-04)."),
        ],
    )

    ws.freeze_panes = "B5"
    _auto_fit_columns(ws)
    ws.column_dimensions["A"].width = 3


# ---------------------------------------------------------------------------
# 7. Recommendation
# ---------------------------------------------------------------------------
def _build_recommendation_sheet(
    wb: openpyxl.Workbook,
    kpis: CalculationResults,
) -> None:
    ws = wb.create_sheet("Recommendation")
    _write_purpose_banner(
        ws,
        "Executive Recommendation to Corporate Controller",
        "Delivers a data-verified decision on Electrical Global April revenue, eMobility pricing review, and month-end close remediation.",
    )

    m = kpis.recommendation_metrics

    ws["B4"] = "1. Executive Decision & 3-Line Summary"
    ws["B4"].font = SECTION_FONT

    memo_rows = [
        ("Decision", m["decision"], ALERT_FILL),
        (
            "Line 1 — Electrical Global",
            f"NO-GO on leadership revenue callout: Clean Electrical Global April USD revenue was ${m['eg_apr_rev_usd']:,.2f} ({m['eg_apr_mom_pct']:+.2f}% MoM vs. March's ${m['eg_mar_rev_usd']:,.2f}). The apparent spike was caused by an inverted INR 2026-04 FX quote (73.828 vs. 0.013545) that inflated India (IN01) April revenue from ${m['in01_apr_rev_usd']:,.2f} to ${m['in01_apr_distorted_usd']:,.2f}.",
            INPUT_FILL,
        ),
        (
            "Line 2 — eMobility Margin",
            f"MODIFIED PLAN — Defer reactive pricing review: eMobility gross margin is NOT sliding continuously; it troughed in March at {m['emob_mar_gm']:.2f}% (down from {m['emob_jan_gm']:.2f}% in Jan) and rebounded +{m['emob_rebound_bps']} bps across three straight months to {m['emob_jun_gm']:.2f}% in June. Because H1 average ({m['emob_h1_gm']:.2f}%) remains lowest in the portfolio, replace emergency price changes with Q2 COGS & Service Revenue mix sustainment.",
            INPUT_FILL,
        ),
        (
            "Line 3 — Close Quality",
            f"Close hygiene requires targeted controls: {m['manual_pct']:.2f}% of journals were manual ({m['manual_cnt']:,}/{m['total_journals']:,}) and {m['late_pct']:.2f}% posted late ({m['late_cnt']}/{m['total_journals']:,} — 100% manual, peaking at {m['may_late_pct']:.2f}% in May). Remediate {m['material_unbalanced_count']} unbalanced AUTO-INV journals (${m['material_unbalanced_usd']:,.2f}), {m['expired_cc_lines']} post-expiry cost-center lines, and missing BRL 2026-05 FX.",
            INPUT_FILL,
        ),
    ]

    r_ptr = 5
    for lbl, txt, fill in memo_rows:
        c_lbl = ws.cell(r_ptr, 2, lbl)
        c_lbl.font = BOLD_FONT
        c_lbl.fill = SUBHEADER_FILL
        c_lbl.border = CELL_BORDER
        c_lbl.alignment = Alignment(vertical="top", wrap_text=True)

        ws.merge_cells(start_row=r_ptr, start_column=3, end_row=r_ptr, end_column=6)
        c_txt = ws.cell(r_ptr, 3, txt)
        c_txt.font = BOLD_FONT if lbl == "Decision" else BODY_FONT
        c_txt.fill = fill
        c_txt.alignment = Alignment(vertical="top", wrap_text=True)
        for col_i in range(3, 7):
            ws.cell(r_ptr, col_i).border = CELL_BORDER
        ws.row_dimensions[r_ptr].height = 24 if lbl == "Decision" else 48
        r_ptr += 1

    # Key 5 supporting figures
    r_ptr += 1
    ws.cell(r_ptr, 2, "2. Supporting Figures (Max 5 Headline Numbers)").font = SECTION_FONT
    key_df = pd.DataFrame(
        [
            [1, f"${m['eg_apr_rev_usd']:,.2f}", "Electrical Global Apr 2026 Revenue (USD)", "Down 7.59% vs. Mar ($29.23M); raw INR quote 73.828 inflated IN01 ~5,450x", "Gross Margin"],
            [2, f"{m['emob_mar_gm']:.2f}% -> {m['emob_jun_gm']:.2f}%", "eMobility GM% (Mar trough -> Jun peak)", "+535 bps 3-month rebound; H1 avg 24.03% remains lowest segment", "Gross Margin"],
            [3, f"{m['manual_pct']:.2f}%", "Manual Journal % (Jan-Jun 2026)", "401 MANUAL journals out of 3,929 distinct journals", "Close Quality"],
            [4, f"{m['late_pct']:.2f}%", "Late Posting % (>=5th day of next month)", "56 late journals (100% MANUAL); May peak 2.43%", "Close Quality"],
            [5, f"${m['material_unbalanced_usd']:,.2f}", "Material Trial Balance Imbalances", "4 AUTO-INV journals (BR01 x1, IN01 x3) credited only 90% of COGS debits", "Trial Balance"],
        ],
        columns=["#", "Headline Figure", "Metric", "Business Interpretation", "Source Tab"],
    )
    key_end = _write_dataframe_table(ws, r_ptr + 1, 2, key_df)

    # Confirmed Findings vs Data Limitations vs Recommendations
    act_start = key_end + 2
    ws.cell(act_start, 2, "3. Confirmed Findings, Data Limitations & Action Plan").font = SECTION_FONT
    cdl_df = pd.DataFrame(
        [
            ["Confirmed Finding", "Electrical Global Apr revenue was $27.01M (-7.59% MoM vs Mar $29.23M); CN01 (-13.44%) & IE01 (-6.20%) fell while IN01 grew +5.21% USD.", "Withdraw April record callout; add >10x FX inversion check (Treasury, Before Friday)."],
            ["Confirmed Finding", "eMobility GM% troughed in Mar (21.36%) and rebounded +535 bps to Jun (26.71%); 100% of 56 late journals are MANUAL.", "Defer reactive pricing review; target Q2 sustainment & manual close discipline (Controller, Next week)."],
            ["Data Limitation", "GL contains Product (400000) & Service (410000) totals without unit prices, volumes, or SKU mix; pricing cannot be isolated from GL.", "Pull sub-ledger price/volume/cost data before evaluating any structural pricing action (FP&A, Next sprint)."],
            ["Data Limitation", "BRL 2026-05 FX missing (188 BR01 May lines untranslated in USD; BR01 local GM% = 26.39%); 4 AUTO-INV JEs unbalanced ($30,278.63); 599999 unmapped (4 lines); 299 expired-CC lines.", "Supply official May BRL/USD rate, post 4 AUTO-INV Inventory corrections, and block closed CCs in ERP (Treasury & GL Ops, Month-end)."],
        ],
        columns=["Classification", "Evidence / Constraint", "Recommended Action (Owner, Timeline)"],
    )
    act_end = _write_dataframe_table(ws, act_start + 1, 2, cdl_df)

    _write_notes_block(
        ws,
        act_end + 2,
        "4. Source & Methodology Notes",
        [
            ("Reproducibility", "Every figure on this tab ties directly to output/gl_analytical_dataset.csv and output/kpis/*.csv generated by `python src/main.py`."),
            ("Data integrity", "Zero fabricated FX rates or account mappings; all 11,229 clean GL lines and 10 rejected duplicate rows reconcile to the 11,239 raw rows."),
        ],
    )

    ws.freeze_panes = "B5"
    _auto_fit_columns(ws)
    ws.column_dimensions["A"].width = 3


def generate_excel_reports(
    cleaned: CleanedDatasets,
    validation: ValidationResult,
    kpis: CalculationResults,
    output_paths: list[Path],
) -> list[Path]:
    """Build the 7-tab Case_C_Results.xlsx workbook and save to all target paths."""
    wb = openpyxl.Workbook()
    _build_submission_sheet(wb, cleaned=cleaned, validation=validation, kpis=kpis)
    _build_ai_declaration_sheet(wb)
    _build_data_quality_sheet(wb, cleaned=cleaned, validation=validation)
    _build_trial_balance_sheet(wb, kpis=kpis)
    _build_gross_margin_sheet(wb, kpis=kpis)
    _build_close_quality_sheet(wb, kpis=kpis)
    _build_recommendation_sheet(wb, kpis=kpis)

    saved: list[Path] = []
    for idx, path in enumerate(output_paths):
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            wb.save(path)
            saved.append(path)
        except PermissionError:
            if idx == 0:
                raise
            fallback = path.with_name(f"{path.stem}_latest{path.suffix}")
            wb.save(fallback)
            saved.append(fallback)
    return saved
