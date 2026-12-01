"""Comprehensive 12-point verification suite for the Case C Finance Data Engineering project."""

from __future__ import annotations

import hashlib
from pathlib import Path

import openpyxl
import pandas as pd

from src.calculations import compute_all_kpis
from src.data_cleaning import clean_all
from src.data_loading import DEFAULT_DICT_PATH, DEFAULT_INPUT_DIR, EXPECTED_SCHEMAS, load_all_raw
from src.main import run_etl_pipeline
from src.transformations import build_analytical_dataset


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def test_01_all_input_files_load_correctly():
    raw = load_all_raw()
    for name, expected_cols in EXPECTED_SCHEMAS.items():
        df = getattr(raw, name)
        assert list(df.columns) == expected_cols
        assert len(df) > 0
    assert raw.row_counts() == {
        "gl_journal_lines": 11239,
        "chart_of_accounts": 31,
        "cost_centers": 60,
        "company_codes": 10,
        "fx_rates": 72,
        "data_dictionary": 37,
    }


def test_02_03_pipeline_runs_end_to_end_and_source_files_untouched(tmp_path: Path):
    source_files = sorted(DEFAULT_INPUT_DIR.glob("*.csv")) + [DEFAULT_DICT_PATH]
    hashes_before = {p.name: _sha256(p) for p in source_files}

    out_dir = tmp_path / "pipeline_out"
    rc = run_etl_pipeline(output_dir=out_dir)
    assert rc == 0

    hashes_after = {p.name: _sha256(p) for p in source_files}
    assert hashes_before == hashes_after
    assert (out_dir / "gl_analytical_dataset.csv").exists()
    assert (out_dir / "Case_C_Results.xlsx").exists()


def test_04_05_06_reconciliation_joins_and_missing_fx_flagging():
    raw = load_all_raw()
    cleaned = clean_all(raw)
    transformed = build_analytical_dataset(cleaned)
    df = transformed.gl_analytical

    # 4. Row reconciliation
    assert cleaned.row_reconciliation["reconciled"].all()
    assert len(df) + len(cleaned.rejected_gl_lines) == len(raw.gl_journal_lines)

    # 5. Joins validated (zero row fan-out; 100% company & non-blank cost center matches)
    assert len(df) == len(cleaned.gl_journal_lines)
    assert df["entity_name"].notna().all()
    non_blank_cc = df[df["cost_center"] != ""]
    assert non_blank_cc["cc_function"].notna().all()
    mapped_acc = df[df["gl_account"] != "599999"]
    assert (~mapped_acc["is_unmapped_gl_account"]).all()

    # 6. Missing FX rates flagged (BRL 2026-05 never invented)
    brl_may = df[(df["currency"] == "BRL") & (df["fiscal_period"] == "2026-05")]
    assert len(brl_may) == 188
    assert (~brl_may["is_fx_translated"]).all()
    assert brl_may["fx_rate_to_usd"].isna().all()
    assert "MISSING_FX_RATE" in set(cleaned.rejected_reference_records["exception_code"])


def test_07_08_09_financial_calculations_accuracy():
    raw = load_all_raw()
    cleaned = clean_all(raw)
    transformed = build_analytical_dataset(cleaned)
    from src.validation import validate_datasets

    validation = validate_datasets(raw, cleaned)
    kpis = compute_all_kpis(cleaned, transformed, validation)

    # 7. Trial balance
    assert kpis.calculation_validation["all_checks_passed"] is True
    assert abs(
        kpis.company_month_trial_balance["debit_local"].sum()
        - transformed.gl_analytical["debit_amount"].sum()
    ) < 0.05
    assert len(kpis.trial_balance_exceptions) == 523

    # 8. Gross margin (intercompany excluded, BRL 2026-05 flagged)
    veh_may = kpis.gross_margin_segment_month[
        (kpis.gross_margin_segment_month["segment"] == "Vehicle")
        & (kpis.gross_margin_segment_month["fiscal_period"] == "2026-05")
    ].iloc[0]
    assert veh_may["untranslated_lines"] == 83
    assert "PARTIAL" in veh_may["fx_status"]

    # 9. Manual & late journals (distinct journal_id grain)
    h1 = kpis.close_quality_by_period[kpis.close_quality_by_period["fiscal_period"] == "H1_Total"].iloc[0]
    assert int(h1["total_journals"]) == 3929
    assert int(h1["manual_journals"]) == 401
    assert int(h1["late_journals"]) == 56


def test_10_11_12_excel_data_charts_and_reproducibility(tmp_path: Path):
    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"
    assert run_etl_pipeline(output_dir=out_a) == 0
    assert run_etl_pipeline(output_dir=out_b) == 0

    xlsx_a = out_a / "Case_C_Results.xlsx"
    xlsx_b = out_b / "Case_C_Results.xlsx"

    # 10. Opens cleanly
    wb_a = openpyxl.load_workbook(xlsx_a, data_only=False)
    wb_b = openpyxl.load_workbook(xlsx_b, data_only=False)
    assert wb_a.sheetnames == [
        "Submission",
        "AI Declaration",
        "Data Quality",
        "Trial Balance",
        "Gross Margin",
        "Close Quality",
        "Recommendation",
    ]

    # 11. Charts and tables contain actual data & no Excel error tokens
    error_tokens = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A"}
    for name in wb_a.sheetnames:
        ws = wb_a[name]
        non_empty = 0
        for row in ws.iter_rows(values_only=True):
            for val in row:
                if val is not None:
                    non_empty += 1
                    assert str(val) not in error_tokens
        assert non_empty > 15

    # Verify Gross Margin LineChart & Close Quality BarCharts reference populated ranges
    gm_ws = wb_a["Gross Margin"]
    assert len(gm_ws._charts) == 1
    assert gm_ws.cell(6, 3).value is not None  # First GM% cell populated

    cq_ws = wb_a["Close Quality"]
    assert len(cq_ws._charts) == 2
    assert cq_ws.cell(6, 8).value is not None  # manual_journal_pct populated
    assert cq_ws.cell(6, 9).value is not None  # late_posting_pct populated

    # 12. Reproducibility across independent runs (all sheets cell-for-cell identical + analytical CSV byte-identical)
    assert (out_a / "gl_analytical_dataset.csv").read_text(encoding="utf-8") == (
        out_b / "gl_analytical_dataset.csv"
    ).read_text(encoding="utf-8")
    for name in wb_a.sheetnames:
        vals_a = [[c for c in row] for row in wb_a[name].iter_rows(values_only=True)]
        vals_b = [[c for c in row] for row in wb_b[name].iter_rows(values_only=True)]
        assert vals_a == vals_b
