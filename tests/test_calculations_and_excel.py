"""Unit and integration tests for KPI calculations, edge cases, and Excel report."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd

from src.calculations import (
    compute_all_kpis,
    compute_close_quality,
    compute_gross_margin,
)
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

    # Automated calculation validations
    assert kpis.calculation_validation["all_checks_passed"] is True
    assert kpis.calculation_validation["distinct_journals_checked"] == 3929
    assert kpis.calculation_validation["imbalanced_journals"] == 523

    # Trial balance checks
    assert len(kpis.company_month_trial_balance) == 60
    assert len(kpis.journal_trial_balance) == 3929
    assert len(kpis.trial_balance_exceptions) == 523
    assert int(kpis.trial_balance_exception_summary["journal_count"].sum()) == 523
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

    # Close quality checks (distinct journals)
    h1_cq = kpis.close_quality_by_period[
        kpis.close_quality_by_period["fiscal_period"] == "H1_Total"
    ].iloc[0]
    assert int(h1_cq["total_journals"]) == 3929
    assert int(h1_cq["manual_journals"]) == 401
    assert int(h1_cq["late_journals"]) == 56
    assert int(h1_cq["manual_and_late"]) == 56
    assert abs(float(h1_cq["manual_journal_pct"]) - 10.21) < 0.01
    assert abs(float(h1_cq["late_posting_pct"]) - 1.43) < 0.01


def test_gross_margin_handles_zero_revenue_missing_fx_and_intercompany():
    synth = pd.DataFrame(
        [
            # Zero revenue segment: COGS exists, revenue = 0
            {
                "segment": "SegZeroRev",
                "company_code": "C1",
                "entity_name": "ZeroCo",
                "fiscal_period": "2026-01",
                "currency": "USD",
                "line_no": 1,
                "fs_line": "Cost of Sales",
                "is_intercompany": "N",
                "debit_amount": 500.0,
                "credit_amount": 0.0,
                "fx_rate_to_usd": 1.0,
            },
            # Missing FX segment: Revenue exists in BRL but avg_rate is NaN
            {
                "segment": "SegMissingFX",
                "company_code": "C2",
                "entity_name": "NoFxCo",
                "fiscal_period": "2026-01",
                "currency": "BRL",
                "line_no": 1,
                "fs_line": "Revenue",
                "is_intercompany": "N",
                "debit_amount": 0.0,
                "credit_amount": 1000.0,
                "fx_rate_to_usd": np.nan,
            },
            # Intercompany revenue must be excluded; normal revenue = 200, COGS = 120 -> GM = 40%
            {
                "segment": "SegNormal",
                "company_code": "C3",
                "entity_name": "NormCo",
                "fiscal_period": "2026-01",
                "currency": "USD",
                "line_no": 1,
                "fs_line": "Revenue",
                "is_intercompany": "Y",
                "debit_amount": 0.0,
                "credit_amount": 9999.0,
                "fx_rate_to_usd": 1.0,
            },
            {
                "segment": "SegNormal",
                "company_code": "C3",
                "entity_name": "NormCo",
                "fiscal_period": "2026-01",
                "currency": "USD",
                "line_no": 2,
                "fs_line": "Revenue",
                "is_intercompany": "N",
                "debit_amount": 0.0,
                "credit_amount": 200.0,
                "fx_rate_to_usd": 1.0,
            },
            {
                "segment": "SegNormal",
                "company_code": "C3",
                "entity_name": "NormCo",
                "fiscal_period": "2026-01",
                "currency": "USD",
                "line_no": 3,
                "fs_line": "Cost of Sales",
                "is_intercompany": "N",
                "debit_amount": 120.0,
                "credit_amount": 0.0,
                "fx_rate_to_usd": 1.0,
            },
        ]
    )

    seg_mo, _, _, _ = compute_gross_margin(synth)
    seg_mo = seg_mo.set_index("segment")

    assert seg_mo.loc["SegZeroRev", "fx_status"] == "ZERO_REVENUE"
    assert pd.isna(seg_mo.loc["SegZeroRev", "gross_margin_pct"])

    assert seg_mo.loc["SegMissingFX", "fx_status"] == "MISSING_FX_ALL"
    assert pd.isna(seg_mo.loc["SegMissingFX", "revenue_usd"])
    assert pd.isna(seg_mo.loc["SegMissingFX", "gross_margin_pct"])

    assert seg_mo.loc["SegNormal", "fx_status"] == "COMPLETE"
    assert abs(float(seg_mo.loc["SegNormal", "revenue_usd"]) - 200.0) < 1e-6
    assert abs(float(seg_mo.loc["SegNormal", "cogs_usd"]) - 120.0) < 1e-6
    assert abs(float(seg_mo.loc["SegNormal", "gross_margin_pct"]) - 40.0) < 1e-6


def test_close_quality_counts_distinct_journals_not_lines():
    # 1 manual on-time journal with 4 lines + 1 auto late journal with 2 lines -> 2 journals (50% manual, 50% late)
    rows = []
    for i in range(1, 5):
        rows.append(
            {
                "journal_id": "JE_MANUAL_1",
                "line_no": i,
                "segment": "Aerospace",
                "company_code": "US02",
                "entity_name": "Aerospace - US",
                "fiscal_period": "2026-04",
                "source": "MANUAL",
                "entry_timestamp": "2026-05-04 23:59:59",  # Before May 5 -> on time
            }
        )
    for i in range(1, 3):
        rows.append(
            {
                "journal_id": "JE_AUTO_2",
                "line_no": i,
                "segment": "Aerospace",
                "company_code": "US02",
                "entity_name": "Aerospace - US",
                "fiscal_period": "2026-04",
                "source": "AUTO-AP",
                "entry_timestamp": "2026-05-05 00:00:00",  # On May 5 -> late
            }
        )
    by_period, _ = compute_close_quality(pd.DataFrame(rows))
    apr = by_period[by_period["fiscal_period"] == "2026-04"].iloc[0]
    assert int(apr["total_journals"]) == 2
    assert int(apr["manual_journals"]) == 1
    assert int(apr["late_journals"]) == 1
    assert abs(float(apr["manual_journal_pct"]) - 50.0) < 1e-6
    assert abs(float(apr["late_posting_pct"]) - 50.0) < 1e-6


def test_excel_report_generates_all_tabs_and_charts(tmp_path: Path):
    raw = load_all_raw()
    cleaned = clean_all(raw)
    transformed = build_analytical_dataset(cleaned)
    validation = validate_datasets(raw, cleaned)
    kpis = compute_all_kpis(cleaned, transformed, validation)

    out_xlsx = tmp_path / "Case_C_Results.xlsx"
    generate_excel_reports(cleaned, validation, kpis, [out_xlsx])
    assert out_xlsx.exists()

    wb = openpyxl.load_workbook(out_xlsx)
    expected_tabs = [
        "Submission",
        "AI Declaration",
        "Data Quality",
        "Trial Balance",
        "Gross Margin",
        "Close Quality",
        "Recommendation",
    ]
    assert wb.sheetnames == expected_tabs
    for tab in ["Data Quality", "Trial Balance", "Gross Margin", "Close Quality", "Recommendation"]:
        assert wb[tab]["B2"].value is not None and len(str(wb[tab]["B2"].value)) > 15
        if tab != "Recommendation":
            assert wb[tab].auto_filter.ref is not None

    assert len(wb["Trial Balance"].conditional_formatting) == 3
    total_cf_rules = sum(len(cf.rules) for cf in wb["Trial Balance"].conditional_formatting)
    assert total_cf_rules == 9
    assert len(wb["Gross Margin"]._charts) == 1
    assert len(wb["Close Quality"]._charts) == 2
