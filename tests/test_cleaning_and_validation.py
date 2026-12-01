"""Unit tests for data loading, cleaning, exception preservation, and validation."""

from __future__ import annotations

from pathlib import Path

from src.data_cleaning import clean_all
from src.data_loading import load_all_raw
from src.validation import validate_datasets


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_load_all_raw_counts():
    raw = load_all_raw()
    counts = raw.row_counts()
    assert counts["gl_journal_lines"] == 11239
    assert counts["chart_of_accounts"] == 31
    assert counts["cost_centers"] == 60
    assert counts["company_codes"] == 10
    assert counts["fx_rates"] == 72
    assert counts["data_dictionary"] == 37


def test_clean_all_reconciliation_and_no_silent_drops():
    raw = load_all_raw()
    cleaned = clean_all(raw)

    assert cleaned.row_reconciliation["reconciled"].all()
    assert len(cleaned.gl_journal_lines) == 11229
    assert len(cleaned.rejected_gl_lines) == 10
    assert len(cleaned.chart_of_accounts) == 30
    assert len(cleaned.fx_rates) == 72

    # Verify duplicate 410000 was removed cleanly
    assert (cleaned.chart_of_accounts["gl_account"] == "410000").sum() == 1
    assert (
        cleaned.chart_of_accounts.loc[
            cleaned.chart_of_accounts["gl_account"] == "410000", "account_name"
        ].iloc[0]
        == "Service Revenue"
    )

    # Verify FX fixes: INR 2026-04 inverted, EUR 2026-03 deduplicated, BRL 2026-05 imputed
    fx = cleaned.fx_rates
    inr_apr = fx.loc[(fx["from_currency"] == "INR") & (fx["rate_month"] == "2026-04"), "avg_rate"].iloc[0]
    assert 0.013 < inr_apr < 0.014

    eur_mar = fx[(fx["from_currency"] == "EUR") & (fx["rate_month"] == "2026-03")]
    assert len(eur_mar) == 1
    assert abs(float(eur_mar["avg_rate"].iloc[0]) - 1.0783845) < 1e-6

    brl_may = fx[(fx["from_currency"] == "BRL") & (fx["rate_month"] == "2026-05")]
    assert len(brl_may) == 1
    assert abs(float(brl_may["avg_rate"].iloc[0]) - 0.1903645) < 1e-5

    # Verify GL corrections
    gl = cleaned.gl_journal_lines
    assert (gl["debit_amount"] < 0).sum() == 0
    assert (gl["credit_amount"] < 0).sum() == 0
    assert (gl["currency"] == "").sum() == 0
    assert gl["gl_account"].str.match(r"^\d{6}$").all()
    assert gl["is_amount_sign_corrected"].sum() == 6
    assert gl["is_currency_imputed"].sum() == 10
    assert gl["is_gl_account_reformatted"].sum() == 20
    assert gl["is_unmapped_gl_account"].sum() == 4
    assert gl["is_posting_date_period_mismatch"].sum() == 14
    assert gl["is_missing_pl_cost_center"].sum() == 16
    assert gl["is_cost_center_expired_in_period"].sum() == 299


def test_validation_detects_no_blocking_errors_after_cleaning():
    raw = load_all_raw()
    cleaned = clean_all(raw)
    result = validate_datasets(raw, cleaned)

    assert not result.has_blocking_clean_errors
    assert len(result.journal_imbalances_df) == 523
    material = result.journal_imbalances_df[
        result.journal_imbalances_df["severity"] == "MATERIAL (>0.05)"
    ]
    assert len(material) == 4
