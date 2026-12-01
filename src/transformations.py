"""Analytical transformations and star-schema enrichment for Case C GL data."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from src.data_cleaning import CleanedDatasets


@dataclass
class TransformedDatasets:
    """Container for analytical line-level and journal-header datasets."""

    gl_analytical: pd.DataFrame
    journal_header: pd.DataFrame


def _compute_late_cutoff(fiscal_period: pd.Series) -> pd.Series:
    """Return 5th calendar day 00:00:00 of the month following each YYYY-MM fiscal_period."""
    period_start = pd.to_datetime(fiscal_period + "-01", format="%Y-%m-%d", errors="coerce")
    return period_start + pd.offsets.MonthBegin(1) + pd.Timedelta(days=4)


def build_analytical_dataset(cleaned: CleanedDatasets) -> TransformedDatasets:
    """Build the clean analytical dataset using strict many-to-one dimension joins.

    Preserves all source journal identifiers and line numbers, validates cost-center
    ownership and validity windows, translates local amounts to USD where official
    FX rates exist (never inventing missing FX rates or account mappings), and tags
    intercompany accounts for exclusion from segment gross margin calculations.
    """
    base_cols = [
        "raw_row_index",
        "journal_id",
        "line_no",
        "company_code",
        "fiscal_period",
        "posting_date",
        "posting_date_dt",
        "entry_timestamp",
        "entry_timestamp_dt",
        "gl_account",
        "cost_center",
        "debit_amount",
        "credit_amount",
        "signed_amount_local",
        "gross_amount_local",
        "currency",
        "source",
        "created_by",
        "line_text",
        "dq_flags",
        "has_dq_correction",
        "has_dq_exception",
        "is_gl_account_reformatted",
        "is_amount_sign_corrected",
        "is_currency_imputed",
        "is_posting_date_period_mismatch",
        "is_timestamp_before_posting_date",
        "is_journal_unbalanced_rounding",
        "is_journal_unbalanced_material",
    ]
    df = cleaned.gl_journal_lines[base_cols].copy()
    row_count_in = len(df)

    # 1. Join chart_of_accounts on gl_account (many_to_one enforced)
    coa = cleaned.chart_of_accounts[
        ["gl_account", "account_name", "account_type", "fs_line", "is_intercompany"]
    ].copy()
    df = df.merge(coa, on="gl_account", how="left", validate="many_to_one")
    df["is_unmapped_gl_account"] = df["account_name"].isna()
    df.loc[df["is_unmapped_gl_account"], "account_name"] = "UNMAPPED"
    df.loc[df["is_unmapped_gl_account"], "account_type"] = "UNMAPPED"
    df.loc[df["is_unmapped_gl_account"], "fs_line"] = "UNMAPPED"
    df.loc[df["is_unmapped_gl_account"], "is_intercompany"] = "N"

    # 2. Join company_codes on company_code (many_to_one enforced)
    comp = cleaned.company_codes[
        ["company_code", "entity_name", "country", "local_currency", "segment", "region", "source_erp"]
    ].copy()
    df = df.merge(comp, on="company_code", how="left", validate="many_to_one")
    if df["entity_name"].isna().any():
        missing_comps = sorted(df.loc[df["entity_name"].isna(), "company_code"].unique())
        raise ValueError(f"Unmapped company_code(s) found during transformation: {missing_comps}")

    # 3. Join cost_centers on cost_center & validate company ownership + validity dates
    cc = cleaned.cost_centers[
        ["cost_center", "company_code", "function", "cc_owner", "valid_from_dt", "valid_to_dt", "active_flag"]
    ].rename(
        columns={
            "company_code": "cc_company_code",
            "function": "cc_function",
            "valid_from_dt": "cc_valid_from_dt",
            "valid_to_dt": "cc_valid_to_dt",
            "active_flag": "cc_active_flag",
        }
    )
    df = df.merge(cc, on="cost_center", how="left", validate="many_to_one")

    has_cc = df["cost_center"] != ""
    is_pl = df["gl_account"].str[0].isin(["4", "5", "6", "7", "8"])
    is_bs = df["gl_account"].str[0].isin(["1", "2", "3"])
    period_start = pd.to_datetime(df["fiscal_period"] + "-01", format="%Y-%m-%d", errors="coerce")

    df["is_missing_pl_cost_center"] = is_pl & (~has_cc)
    df["is_unexpected_bs_cost_center"] = is_bs & has_cc
    df["is_unmapped_cost_center"] = has_cc & df["cc_company_code"].isna()
    df["is_cost_center_company_mismatch"] = (
        has_cc & df["cc_company_code"].notna() & (df["cc_company_code"] != df["company_code"])
    )
    df["is_cost_center_expired_in_period"] = (
        has_cc
        & df["cc_valid_to_dt"].notna()
        & ((period_start < df["cc_valid_from_dt"]) | (period_start > df["cc_valid_to_dt"]))
    )

    df["cost_center_status"] = "VALID"
    df.loc[(~has_cc) & is_bs, "cost_center_status"] = "NOT_APPLICABLE_BS"
    df.loc[df["is_missing_pl_cost_center"], "cost_center_status"] = "MISSING_ON_PL"
    df.loc[df["is_unexpected_bs_cost_center"], "cost_center_status"] = "UNEXPECTED_ON_BS"
    df.loc[df["is_unmapped_cost_center"], "cost_center_status"] = "UNMAPPED"
    df.loc[df["is_cost_center_company_mismatch"], "cost_center_status"] = "COMPANY_MISMATCH"
    df.loc[df["is_cost_center_expired_in_period"], "cost_center_status"] = "EXPIRED_OR_INACTIVE"

    # 4. Join fx_rates on fiscal_period & matching currency (many_to_one enforced)
    fx = cleaned.fx_rates[
        ["rate_month", "from_currency", "avg_rate", "fx_dq_flag"]
    ].rename(
        columns={
            "rate_month": "fiscal_period",
            "from_currency": "currency",
            "avg_rate": "fx_rate_to_usd",
        }
    )
    df = df.merge(fx, on=["fiscal_period", "currency"], how="left", validate="many_to_one")

    # 5. Convert local currency amounts to USD (leaving NaN where FX rate is missing)
    df["is_fx_translated"] = df["fx_rate_to_usd"].notna()
    df["debit_usd"] = (df["debit_amount"] * df["fx_rate_to_usd"]).round(2)
    df["credit_usd"] = (df["credit_amount"] * df["fx_rate_to_usd"]).round(2)
    df["signed_amount_usd"] = (df["signed_amount_local"] * df["fx_rate_to_usd"]).round(2)

    # 6. Standardize temporal & close-quality line flags
    df["fiscal_year"] = df["fiscal_period"].str.slice(0, 4).astype(int)
    df["fiscal_month"] = df["fiscal_period"].str.slice(5, 7).astype(int)
    df["late_cutoff_timestamp"] = _compute_late_cutoff(df["fiscal_period"])
    df["is_manual_journal"] = df["source"] == "MANUAL"
    df["is_late_posting"] = df["entry_timestamp_dt"] >= df["late_cutoff_timestamp"]

    # 7. Intercompany exclusion & gross margin eligibility attributes
    df["is_intercompany_bool"] = df["is_intercompany"] == "Y"
    df["is_excluded_from_segment_gm"] = df["is_intercompany_bool"] | df["is_unmapped_gl_account"]

    df["gm_category"] = "Other P&L"
    df.loc[df["fs_line"] == "Balance Sheet", "gm_category"] = "Balance Sheet"
    df.loc[df["is_unmapped_gl_account"], "gm_category"] = "UNMAPPED"
    df.loc[df["is_intercompany_bool"], "gm_category"] = "Intercompany Excluded"
    df.loc[(df["fs_line"] == "Revenue") & (~df["is_excluded_from_segment_gm"]), "gm_category"] = "Revenue"
    df.loc[
        (df["fs_line"] == "Cost of Sales") & (~df["is_excluded_from_segment_gm"]),
        "gm_category",
    ] = "Cost of Sales"

    # Accounting-sign aligned amounts for Gross Margin (Revenue = credit-positive; COGS = debit-positive)
    df["revenue_local"] = np.where(df["gm_category"] == "Revenue", -df["signed_amount_local"], 0.0)
    df["cogs_local"] = np.where(df["gm_category"] == "Cost of Sales", df["signed_amount_local"], 0.0)

    df["revenue_usd"] = np.where(
        df["gm_category"] == "Revenue",
        np.where(df["is_fx_translated"], -df["signed_amount_usd"], np.nan),
        0.0,
    )
    df["cogs_usd"] = np.where(
        df["gm_category"] == "Cost of Sales",
        np.where(df["is_fx_translated"], df["signed_amount_usd"], np.nan),
        0.0,
    )

    if len(df) != row_count_in:
        raise RuntimeError(
            f"Row count changed unexpectedly during transformation: {row_count_in} -> {len(df)}"
        )

    # Sort deterministically by (fiscal_period, company_code, journal_id, line_no)
    df = df.sort_values(
        ["fiscal_period", "company_code", "journal_id", "line_no"],
        kind="mergesort",
    ).reset_index(drop=True)

    # Format output columns cleanly (drop helper datetime duplicates if string versions exist, keep ISO strings)
    output_cols = [
        "journal_id",
        "line_no",
        "raw_row_index",
        "company_code",
        "entity_name",
        "country",
        "segment",
        "region",
        "source_erp",
        "fiscal_period",
        "fiscal_year",
        "fiscal_month",
        "posting_date",
        "entry_timestamp",
        "late_cutoff_timestamp",
        "gl_account",
        "account_name",
        "account_type",
        "fs_line",
        "is_intercompany",
        "is_intercompany_bool",
        "is_excluded_from_segment_gm",
        "gm_category",
        "cost_center",
        "cc_function",
        "cc_owner",
        "cc_active_flag",
        "cost_center_status",
        "currency",
        "local_currency",
        "fx_rate_to_usd",
        "fx_dq_flag",
        "is_fx_translated",
        "debit_amount",
        "credit_amount",
        "signed_amount_local",
        "debit_usd",
        "credit_usd",
        "signed_amount_usd",
        "revenue_local",
        "cogs_local",
        "revenue_usd",
        "cogs_usd",
        "source",
        "created_by",
        "line_text",
        "is_manual_journal",
        "is_late_posting",
        "dq_flags",
        "has_dq_correction",
        "has_dq_exception",
        "is_unmapped_gl_account",
        "is_posting_date_period_mismatch",
        "is_missing_pl_cost_center",
        "is_cost_center_expired_in_period",
        "is_journal_unbalanced_rounding",
        "is_journal_unbalanced_material",
    ]
    gl_analytical = df[output_cols].copy()

    # Build 1-row-per-journal header table strictly at journal_id grain
    journal_header = (
        gl_analytical.groupby("journal_id", as_index=False)
        .agg(
            company_code=("company_code", "first"),
            entity_name=("entity_name", "first"),
            segment=("segment", "first"),
            region=("region", "first"),
            fiscal_period=("fiscal_period", "first"),
            currency=("currency", "first"),
            source=("source", "first"),
            created_by=("created_by", lambda s: "; ".join(sorted(s.unique()))),
            is_manual_journal=("is_manual_journal", "any"),
            is_late_posting=("is_late_posting", "any"),
            is_fx_translated=("is_fx_translated", "all"),
            line_count=("line_no", "count"),
            debit_local=("debit_amount", "sum"),
            credit_local=("credit_amount", "sum"),
            debit_usd=("debit_usd", lambda s: s.sum(min_count=1)),
            credit_usd=("credit_usd", lambda s: s.sum(min_count=1)),
            has_dq_exception=("has_dq_exception", "any"),
        )
    )
    journal_header["diff_local"] = (
        journal_header["debit_local"] - journal_header["credit_local"]
    ).round(2)
    journal_header["is_balanced_strict"] = journal_header["diff_local"] == 0.0
    journal_header["is_balanced_within_tolerance"] = journal_header["diff_local"].abs() <= 0.05
    journal_header = journal_header.sort_values(
        ["fiscal_period", "company_code", "journal_id"],
        kind="mergesort",
    ).reset_index(drop=True)

    return TransformedDatasets(gl_analytical=gl_analytical, journal_header=journal_header)


def save_analytical_outputs(
    transformed: TransformedDatasets,
    output_dir: Path,
) -> dict[str, Path]:
    """Persist the clean analytical dataset to output/ and output/analytical/."""
    output_dir.mkdir(parents=True, exist_ok=True)
    analytical_dir = output_dir / "analytical"
    analytical_dir.mkdir(parents=True, exist_ok=True)

    paths = {
        "gl_analytical_root": output_dir / "gl_analytical_dataset.csv",
        "gl_analytical": analytical_dir / "gl_analytical_dataset.csv",
        "journal_header": analytical_dir / "journal_header_analytical.csv",
    }
    transformed.gl_analytical.to_csv(paths["gl_analytical_root"], index=False)
    transformed.gl_analytical.to_csv(paths["gl_analytical"], index=False)
    transformed.journal_header.to_csv(paths["journal_header"], index=False)
    return paths
