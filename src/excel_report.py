"""Professional multi-tab Excel workbook generator with charts and formatting for Case C."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.chart import BarChart, LineChart, Reference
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

TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="1F4E78")
PURPOSE_FONT = Font(name="Calibri", size=10, italic=True, color="333333")
SECTION_FONT = Font(name="Calibri", size=11, bold=True, color="1F4E78")
HEADER_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="000000")
BODY_FONT = Font(name="Calibri", size=10, bold=False, color="000000")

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


def _auto_fit_columns(ws, min_width: int = 11, max_width: int = 46) -> None:
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = 0
        for cell in col:
            if cell.row <= 2 and cell.column == 2:
                continue  # Don't let cell B2 long purpose string blow up column B width
            val = "" if cell.value is None else str(cell.value)
            first_line = val.splitlines()[0] if val else ""
            max_len = max(max_len, len(first_line))
        ws.column_dimensions[col_letter].width = max(min_width, min(max_width, max_len + 4))


def _write_purpose_banner(ws, title: str, purpose: str) -> None:
    ws["B1"] = title
    ws["B1"].font = TITLE_FONT
    ws["B2"] = purpose
    ws["B2"].font = PURPOSE_FONT
    ws.views.sheetView[0].showGridLines = True


def _write_dataframe_table(
    ws,
    start_row: int,
    start_col: int,
    df: pd.DataFrame,
    headers: list[str] | None = None,
    formats: dict[str, str] | None = None,
    status_col: str | None = None,
) -> int:
    """Write a DataFrame starting at (start_row, start_col) and return last written row."""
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
                elif any(k in sval for k in ["MATERIAL", "PARTIAL", "FALSE"]):
                    cell.fill = ALERT_FILL
                elif any(k in sval for k in ["ROUNDING", "FLAGGED"]):
                    cell.fill = WARN_FILL
    return start_row + len(df)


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

    # Section 1: Recommendation
    ws["B8"] = "1. Recommendation"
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
            [1, f"${m['eg_apr_rev_usd']:,.2f}", "Electrical Global Apr 2026 Revenue (USD)", "Sum(-signed_usd) on Revenue excl. IC; down 7.59% MoM vs Mar", "Gross Margin %"],
            [2, f"{m['emob_mar_gm']:.2f}% -> {m['emob_jun_gm']:.2f}%", "eMobility GM% rebound (Mar trough to Jun peak)", "(Rev - COGS) / Rev * 100 in USD excl. IC (+535 bps)", "Gross Margin %"],
            [3, f"{m['manual_pct']:.2f}%", "Manual journal share (Jan-Jun 2026)", f"{m['manual_cnt']} MANUAL journals / {m['total_journals']:,} total journals", "Close Quality"],
            [4, f"{m['late_pct']:.2f}%", "Late posting rate (>=5th day of next month)", f"{m['late_cnt']} late journals (100% MANUAL); May peak {m['may_late_pct']:.2f}%", "Close Quality"],
            [5, f"${m['material_unbalanced_usd']:,.2f}", "Material trial balance imbalances (4 AUTO-INV)", "Sum(debit - credit) across 4 BR01/IN01 10%-short-credit journals", "Monthly Trial Balance"],
        ],
        columns=["#", "Number", "What it shows", "How you calculated it", "Source tab / table"],
    )
    row_ptr = _write_dataframe_table(ws, row_ptr, 2, key_df)

    # Actions
    row_ptr += 2
    ws.cell(row_ptr, 3, "Actions").font = BOLD_FONT
    row_ptr += 1
    actions_df = pd.DataFrame(
        [
            [1, "Withdraw Electrical Global April record callout; fix INR 2026-04 FX feed", "Controller / Treasury", "Before Friday update", "73.828 quote overstated IN01 April USD by ~5,450x"],
            [2, "Defer reactive eMobility price cuts; review Q2 COGS & Service mix drivers", "Controller / eMobility FP&A", "Next week", "Margin recovered +535 bps since March to 26.71% in June"],
            [3, "Supply official May 2026 BRL/USD FX rate and restate Vehicle May USD", "Corporate Treasury", "Before May/H1 close lock", "188 BR01 May lines (BRL 25.21M rev) currently untranslated"],
            [4, "Investigate & post balancing entries for 4 AUTO-INV 10% short-credit JEs", "ERP / Inventory Accounting", "This week", "BR01 (x1) & IN01 (x3) out of balance by $30,278.63"],
            [5, "Block closed cost centers (US01SLS02, CN01ITS05, MX01MFG01, BR01HRS06) & clear 599999", "Master Data & GL Ops", "Month-end close", "299 lines ($156.2M) posted post-expiry; 4 bank parks unmapped"],
        ],
        columns=["#", "Action", "Owner", "By when", "Why"],
    )
    row_ptr = _write_dataframe_table(ws, row_ptr, 2, actions_df)

    # Section 2: Data Quality Findings
    row_ptr += 2
    ws.cell(row_ptr, 2, "2. Data Quality Findings").font = SECTION_FONT
    row_ptr += 1
    dq_rows = validation.summary_df[validation.summary_df["raw_issues"] > 0][
        ["table_name", "check_name", "raw_issues", "financial_value_usd", "disposition", "notes"]
    ].copy()
    dq_rows.insert(0, "#", range(1, len(dq_rows) + 1))
    dq_rows.columns = ["#", "Table", "Issue found", "Raw count", "USD impact", "Decision (fix/flag/reject)", "Reason / details"]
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
            "Modular src/ pipeline (data_loading -> data_cleaning -> transformations -> validation -> calculations -> excel_report); raw CSVs read-only; no synthetic FX/account invention; pytest suite verifies idempotency & invariants.",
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

    # Section 4: KPIs & supporting analysis index
    row_ptr += 2
    ws.cell(row_ptr, 2, "4. KPIs & supporting analysis").font = SECTION_FONT
    row_ptr += 1
    kpi_index = pd.DataFrame(
        [
            [1, "Monthly Trial Balance", "Validates debit-credit balance at company-month and journal levels across Jan-Jun 2026.", "523 unbalanced JEs (519 rounding +/-0.01; 4 material AUTO-INV = $30,278.63)", "sum(debit) - sum(credit) per journal & company-month"],
            [2, "Gross Margin %", "Tracks monthly gross margin % by segment in USD (Jan-Jun 2026), excluding intercompany accounts.", "Electrical Global Apr $27.01M (-7.59% MoM); eMobility +535 bps Mar->Jun", "(Revenue - COGS) / Revenue * 100 in USD excl. IC"],
            [3, "Close Quality", "Measures month-end close discipline via manual journal % and late posting % by fiscal period and entity.", "10.21% manual (401/3,929); 1.43% late (56/3,929, all manual)", "MANUAL / total; entry_timestamp >= 5th day of next month"],
            [4, "Data Quality & Exceptions", "Summarizes all data-quality checks, row reconciliations, and financial impacts before and after cleaning.", "INR FX fix prevented $108.58B distortion; BRL May FX missing (not invented)", "Raw vs. clean row reconciliation & USD impact"],
        ],
        columns=["#", "Tab name", "One-line purpose (cell B2)", "Key takeaway", "KPI definition used"],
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


def _build_trial_balance_sheet(
    wb: openpyxl.Workbook,
    kpis: CalculationResults,
) -> None:
    ws = wb.create_sheet("Monthly Trial Balance")
    _write_purpose_banner(
        ws,
        "Monthly Trial Balance (Company-Month & Material Journal Imbalances)",
        "Validates debit-credit balance at company-month and journal levels across Jan-Jun 2026.",
    )

    jtb = kpis.journal_trial_balance
    mat = jtb[jtb["tb_status"] == "MATERIAL_IMBALANCE"][
        ["journal_id", "company_code", "segment", "fiscal_period", "currency", "source", "debit_local", "credit_local", "diff_local", "diff_usd"]
    ].copy()

    # Summary strip
    ws["B4"] = "Trial Balance Control Summary"
    ws["B4"].font = SECTION_FONT
    summary_df = pd.DataFrame(
        [
            ["Total Clean Journals", int(len(jtb))],
            ["Strictly Balanced Journals (diff = 0.00)", int((jtb["tb_status"] == "BALANCED").sum())],
            ["Minor Rounding Imbalances (|diff| <= 0.05)", int((jtb["tb_status"] == "ROUNDING_IMBALANCE").sum())],
            ["Material Imbalances (|diff| > 0.05, all AUTO-INV)", int(len(mat))],
            ["Material Net Imbalance (USD)", round(float(mat["diff_usd"].sum()), 2)],
        ],
        columns=["Metric", "Value"],
    )
    end_r = _write_dataframe_table(ws, 5, 2, summary_df, formats={"Value": "#,##0.00"})

    # Material imbalances table
    mat_start = end_r + 2
    ws.cell(mat_start, 2, "Material Journal Imbalances (|Debit - Credit| > 0.05)").font = SECTION_FONT
    end_mat = _write_dataframe_table(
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

    # Full 60 company-month table
    cm_start = end_mat + 2
    ws.cell(cm_start, 2, "Company x Month Trial Balance (All 60 Entity-Periods)").font = SECTION_FONT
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
            "debit_usd",
            "credit_usd",
            "diff_usd",
            "unbalanced_journals",
            "tb_status",
        ]
    ].copy()
    _write_dataframe_table(
        ws,
        cm_start + 1,
        2,
        cm_show,
        formats={
            "journal_count": "#,##0",
            "line_count": "#,##0",
            "debit_local": "#,##0.00",
            "credit_local": "#,##0.00",
            "diff_local": "#,##0.00",
            "debit_usd": "$#,##0.00",
            "credit_usd": "$#,##0.00",
            "diff_usd": "$#,##0.00",
            "unbalanced_journals": "#,##0",
        },
        status_col="tb_status",
    )
    ws.freeze_panes = "B5"
    _auto_fit_columns(ws)
    ws.column_dimensions["A"].width = 3


def _build_gross_margin_sheet(
    wb: openpyxl.Workbook,
    kpis: CalculationResults,
) -> None:
    ws = wb.create_sheet("Gross Margin %")
    _write_purpose_banner(
        ws,
        "Segment Gross Margin % (USD, Intercompany Excluded)",
        "Tracks monthly gross margin % by segment in USD (Jan-Jun 2026), excluding intercompany accounts.",
    )

    # Pivot table (convert % values like 38.77 -> 0.3877 for proper Excel 0.00% formatting & chart axis!)
    ws["B4"] = "Monthly Gross Margin % by Business Segment (USD)"
    ws["B4"].font = SECTION_FONT
    piv = kpis.gross_margin_pivot.copy()
    pct_cols = [c for c in piv.columns if c != "segment"]
    for c in pct_cols:
        piv[c] = (piv[c] / 100.0).round(4)

    piv_formats = {c: "0.00%" for c in pct_cols}
    piv_end = _write_dataframe_table(ws, 5, 2, piv, formats=piv_formats)

    # Line chart beside or below pivot table
    chart = LineChart()
    chart.title = "Monthly Gross Margin % by Segment (USD, Excl. Intercompany)"
    chart.style = 10
    chart.y_axis.title = "Gross Margin %"
    chart.y_axis.number_format = "0.0%"
    chart.x_axis.title = "Fiscal Period"
    chart.width = 18
    chart.height = 10

    # Data rows: 6..10 (5 segments), cols 3..8 (2026-01..2026-06; exclude H1_Total col 9 from trend line)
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
    ws.cell(h1_start, 2, "H1 2026 Segment Summary (USD, Excl. Intercompany)").font = SECTION_FONT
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

    # Note on Vehicle 2026-05 BR01 missing FX
    br01_may = kpis.gross_margin_company_month[
        (kpis.gross_margin_company_month["company_code"] == "BR01")
        & (kpis.gross_margin_company_month["fiscal_period"] == "2026-05")
    ].iloc[0]
    note_row = h1_end + 1
    ws.cell(
        note_row,
        2,
        (
            f"Note: Vehicle 2026-05 USD excludes BR01 because BRL 2026-05 FX is missing in fx_rates.csv (not invented). "
            f"BR01 2026-05 local BRL performance: Revenue BRL {br01_may['revenue_local']:,.2f}, "
            f"COGS BRL {br01_may['cogs_local']:,.2f}, Local GM% = {br01_may['gm_local_pct']:.2f}%."
        ),
    ).font = PURPOSE_FONT

    # Full Segment x Month Detail Table
    det_start = note_row + 2
    ws.cell(det_start, 2, "Detailed Segment x Month Financial Breakdown (USD)").font = SECTION_FONT
    det = kpis.gross_margin_segment_month.copy()
    det["gross_margin_pct"] = (det["gross_margin_pct"] / 100.0).round(4)
    _write_dataframe_table(
        ws,
        det_start + 1,
        2,
        det,
        formats={
            "revenue_usd": "$#,##0.00",
            "cogs_usd": "$#,##0.00",
            "gross_profit_usd": "$#,##0.00",
            "eligible_lines": "#,##0",
            "untranslated_lines": "#,##0",
            "gross_margin_pct": "0.00%",
        },
        status_col="fx_status",
    )

    ws.freeze_panes = "B5"
    _auto_fit_columns(ws)
    ws.column_dimensions["A"].width = 3


def _build_close_quality_sheet(
    wb: openpyxl.Workbook,
    kpis: CalculationResults,
) -> None:
    ws = wb.create_sheet("Close Quality")
    _write_purpose_banner(
        ws,
        "Month-End Close Quality (Manual Journals & Late Postings)",
        "Measures month-end close discipline via manual journal % and late posting % by fiscal period and entity.",
    )

    ws["B4"] = "Close Quality by Fiscal Period (Jan–Jun 2026 + H1 Total)"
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

    # Bar chart of Manual % and Late % across the 6 months (rows 6..11, excluding H1_Total row 12)
    chart = BarChart()
    chart.type = "col"
    chart.title = "Manual Journal % vs. Late Posting % by Fiscal Period"
    chart.style = 10
    chart.y_axis.title = "Share of Total Journals"
    chart.y_axis.number_format = "0.0%"
    chart.x_axis.title = "Fiscal Period"
    chart.width = 17
    chart.height = 10

    cats = Reference(ws, min_col=2, min_row=6, max_row=11)
    # manual_journal_pct is col 8 (I? let's compute col indices safely!)
    # cols starting at B (2): 2=fiscal_period, 3=total, 4=manual, 5=late, 6=manual_and_late, 7=auto, 8=manual_pct, 9=late_pct
    data_ref = Reference(ws, min_col=8, max_col=9, min_row=5, max_row=11)
    chart.add_data(data_ref, titles_from_data=True)
    chart.set_categories(cats)
    ws.add_chart(chart, "L4")

    comp_start = cq_end + 2
    ws.cell(comp_start, 2, "Close Quality by Legal Entity (Jan–Jun 2026)").font = SECTION_FONT
    cq_c = kpis.close_quality_by_company.copy()
    for col in ["manual_journal_pct", "late_posting_pct"]:
        cq_c[col] = (cq_c[col] / 100.0).round(4)
    _write_dataframe_table(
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
    )

    ws.freeze_panes = "B5"
    _auto_fit_columns(ws)
    ws.column_dimensions["A"].width = 3


def _build_dq_sheet(
    wb: openpyxl.Workbook,
    cleaned: CleanedDatasets,
    validation: ValidationResult,
) -> None:
    ws = wb.create_sheet("Data Quality & Exceptions")
    _write_purpose_banner(
        ws,
        "Data Profiling, Cleaning Reconciliation & Financial Impact",
        "Summarizes all data-quality checks, row reconciliations, and financial impacts before and after cleaning.",
    )

    ws["B4"] = "1. Table Row-Count Reconciliation (Before vs. After Cleaning)"
    ws["B4"].font = SECTION_FONT
    rec = cleaned.row_reconciliation.copy()
    rec_end = _write_dataframe_table(
        ws,
        5,
        2,
        rec,
        formats={
            "rows_raw": "#,##0",
            "rows_clean": "#,##0",
            "rows_rejected": "#,##0",
            "rows_imputed_added": "#,##0",
        },
        status_col="reconciled",
    )

    chk_start = rec_end + 2
    ws.cell(chk_start, 2, "2. Comprehensive Data-Quality Checks & Financial Value Affected").font = SECTION_FONT
    _write_dataframe_table(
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
    )

    ws.freeze_panes = "B5"
    _auto_fit_columns(ws)
    ws.column_dimensions["A"].width = 3


def _build_ai_declaration_sheet(wb: openpyxl.Workbook) -> None:
    ws = wb.create_sheet("AI Declaration")
    ws.views.sheetView[0].showGridLines = True
    ws["B2"] = "6. Use of AI tools (mandatory disclosure)"
    ws["B2"].font = TITLE_FONT

    entries = [
        ("AI tool(s) used", "Antigravity (Gemini)"),
        (
            "What you used it for (which steps)",
            "Data profiling scripts, modular Python ETL architecture (data_loading, data_cleaning, transformations, validation, calculations, excel_report), pytest suite, and Excel formatting.",
        ),
        (
            "2-3 key prompts (as typed)",
            "1) 'Inspect schemas, row counts, data types and data-quality issues. Explain findings and wait for my review.'\n"
            "2) 'Perform comprehensive data profiling and cleaning... Never silently delete records.'\n"
            "3) 'Build the complete end-to-end ETL pipeline... Do not invent missing FX rates or account mappings.'",
        ),
        (
            "How you checked the AI output",
            "Reconciled raw vs. clean row counts and signed local totals across all 5 CSVs; ran automated pytest checks for deduplication, FX/COA fixes, intercompany exclusion, and byte-identical reproducibility; spot-checked IN01 April FX, DE01 margin trajectory, and 4 unbalanced AUTO-INV journals.",
        ),
        (
            "Benefit you got",
            "Rapidly uncovered 14 distinct data-quality anomalies across 5 files and built a reproducible, unit-tested Python pipeline with full exception audit trails.",
        ),
        (
            "What worked well with AI",
            "Systematic cross-table profiling (catching COA 410000 duplication, INR 2026-04 inverted FX rate, negative debits, and 10% short credits) and clean separation of ETL stages.",
        ),
        (
            "What did not work well with AI",
            "Initial FX cleaning interpolated missing BRL 2026-05, and initial journal_header grouping split 4 journals because of differing created_by IDs across lines.",
        ),
        (
            "One place you disagreed with or corrected the AI",
            "Removed synthetic interpolation of missing BRL 2026-05 FX rate so missing rates/mappings are never invented (kept USD as NULL/NaN and reported BR01 local GM% separately), and fixed journal_header grouping to aggregate strictly by journal_id.",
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


def generate_excel_reports(
    cleaned: CleanedDatasets,
    validation: ValidationResult,
    kpis: CalculationResults,
    output_paths: list[Path],
) -> list[Path]:
    """Build the styled Case C workbook and save to all target paths."""
    wb = openpyxl.Workbook()
    _build_submission_sheet(wb, cleaned=cleaned, validation=validation, kpis=kpis)
    _build_trial_balance_sheet(wb, kpis=kpis)
    _build_gross_margin_sheet(wb, kpis=kpis)
    _build_close_quality_sheet(wb, kpis=kpis)
    _build_dq_sheet(wb, cleaned=cleaned, validation=validation)
    _build_ai_declaration_sheet(wb)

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
