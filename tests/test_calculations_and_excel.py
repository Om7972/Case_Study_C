"""Unit and integration tests for KPI calculations and Excel workbook generation."""

from __future__ import annotations

from pathlib import Path

import openpyxl

from src.calculations import compute_all_kpis
from src.data_cleaning import clean_all
from src.data_loading import load_all_raw
from src.excel_report import generate_excel_reports
from src.transformations import build_analytical_dataset
from src.validation import validate_datasets


def test_kpi_calculations_match_expected_case_c_metrics():
    raw = load_all_raw()
    cleaned = clean_all(raw)
    transformed = build_analytical_dataset(cleaned)
    validation = validate_datasets(raw, cleaned)

    kpis = compute_all_kpis(cleaned, transformed, validation)

    # Trial balance checks
    assert len(kpis.company_month_trial_balance) == 60
    assert len(kpis.journal_trial_balance) == 3929
    mat = kpis.journal_trial_balance[kpis.journal_trial_balance["tb_status"] == "MATERIAL_IMBALANCE"]
    assert len(mat) == 4
    assert abs(float(mat["diff_usd"].sum()) - 30278.63) < 0.05

    # Gross margin checks (5 segments x 6 months = 30 rows)
    assert len(kpis.gross_margin_segment_month) == 30
    eg_apr = kpis.gross_margin_segment_month[
        (kpis.gross_margin_segment_month["segment"] == "Electrical Global")
        & (kpis.gross_margin_segment_month["fiscal_period"] == "2026-04")
    ].iloc[0]
    assert abs(float(eg_apr["revenue_usd"]) - 27008352.50) < 0.05

    emob = kpis.gross_margin_segment_month[
        kpis.gross_margin_segment_month["segment"] == "eMobility"
    ].set_index("fiscal_period")
    assert abs(float(emob.loc["2026-03", "gross_margin_pct"]) - 21.36) < 0.01
    assert abs(float(emob.loc["2026-06", "gross_margin_pct"]) - 26.71) < 0.01

    # Close quality checks
    h1_cq = kpis.close_quality_by_period[
        kpis.close_quality_by_period["fiscal_period"] == "H1_Total"
    ].iloc[0]
    assert int(h1_cq["total_journals"]) == 3929
    assert int(h1_cq["manual_journals"]) == 401
    assert int(h1_cq["late_journals"]) == 56
    assert int(h1_cq["manual_and_late"]) == 56
    assert abs(float(h1_cq["manual_journal_pct"]) - 10.21) < 0.01
    assert abs(float(h1_cq["late_posting_pct"]) - 1.43) < 0.01


def test_excel_report_generates_all_tabs_and_charts(tmp_path: Path):
    raw = load_all_raw()
    cleaned = clean_all(raw)
    transformed = build_analytical_dataset(cleaned)
    validation = validate_datasets(raw, cleaned)
    kpis = compute_all_kpis(cleaned, transformed, validation)

    out_xlsx = tmp_path / "Case_C_Test_Report.xlsx"
    generate_excel_reports(cleaned, validation, kpis, [out_xlsx])
    assert out_xlsx.exists()

    wb = openpyxl.load_workbook(out_xlsx)
    expected_tabs = [
        "Submission",
        "Monthly Trial Balance",
        "Gross Margin %",
        "Close Quality",
        "Data Quality & Exceptions",
        "AI Declaration",
    ]
    assert wb.sheetnames == expected_tabs
    for tab in ["Monthly Trial Balance", "Gross Margin %", "Close Quality", "Data Quality & Exceptions"]:
        assert wb[tab]["B2"].value is not None and len(str(wb[tab]["B2"].value)) > 10

    assert len(wb["Gross Margin %"]._charts) == 1
    assert len(wb["Close Quality"]._charts) == 1
