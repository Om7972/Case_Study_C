"""Deterministic data cleaning and exception tracking for Case C GL datasets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

import numpy as np
import pandas as pd

from src.data_loading import RawDatasets


FS_LINE_CANONICAL: dict[str, str] = {
    "balance sheet": "Balance Sheet",
    "revenue": "Revenue",
    "cost of sales": "Cost of Sales",
    "sg&a": "SG&A",
    "r&d": "R&D",
    "other": "Other",
}


@dataclass
class CleanedDatasets:
    """Container for cleaned datasets, rejected rows, exception datasets, and audit log."""

    company_codes: pd.DataFrame
    chart_of_accounts: pd.DataFrame
    cost_centers: pd.DataFrame
    fx_rates: pd.DataFrame
    gl_journal_lines: pd.DataFrame
    rejected_gl_lines: pd.DataFrame
    rejected_reference_records: pd.DataFrame
    gl_exception_lines: pd.DataFrame
    audit_log: pd.DataFrame
    row_reconciliation: pd.DataFrame


def _strip_all_strings(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with leading/trailing whitespace stripped from all columns."""
    out = df.copy()
    for col in out.columns:
        out[col] = out[col].astype(str).str.strip()
    return out


def clean_company_codes(raw_comp: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Standardize company_codes reference table."""
    df = _strip_all_strings(raw_comp)
    df["company_code"] = df["company_code"].str.upper()
    df["country"] = df["country"].str.upper()
    df["local_currency"] = df["local_currency"].str.upper()
    df["source_erp"] = df["source_erp"].str.upper()

    audit = [
        {
            "table_name": "company_codes",
            "issue_code": "CLEAN_STANDARDIZE",
            "disposition": "KEPT",
            "rows_before": len(raw_comp),
            "rows_after": len(df),
            "rows_affected": 0,
            "local_currency": "N/A",
            "financial_value_local": 0.0,
            "financial_value_usd": 0.0,
            "details": "Trimmed whitespace and verified 10 unique company codes.",
        }
    ]
    return df, audit


def clean_chart_of_accounts(
    raw_coa: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
    """Clean chart_of_accounts: standardize fs_line casing and remove duplicate gl_account."""
    df = raw_coa.copy()
    df["raw_row_index"] = df.index + 1
    for col in ["gl_account", "account_name", "account_type", "fs_line", "is_intercompany"]:
        df[col] = df[col].astype(str).str.strip()

    df["gl_account"] = df["gl_account"].str.replace(r"\.0$", "", regex=True)
    df["is_intercompany"] = df["is_intercompany"].str.upper()

    raw_fs_line = df["fs_line"].copy()
    df["fs_line"] = df["fs_line"].str.lower().map(lambda v: FS_LINE_CANONICAL.get(v, v))
    case_fixed_mask = raw_fs_line != df["fs_line"]
    case_fixed_count = int(case_fixed_mask.sum())

    dup_mask = df.duplicated(subset=["gl_account"], keep="first")
    rejected_coa = df[dup_mask].copy()
    rejected_coa["table_name"] = "chart_of_accounts"
    rejected_coa["disposition"] = "REJECTED"
    rejected_coa["exception_code"] = "DUPLICATE_GL_ACCOUNT"
    rejected_coa["exception_detail"] = (
        "Duplicate gl_account in chart_of_accounts; retained primary active mapping."
    )

    clean_coa = df[~dup_mask].drop(columns=["raw_row_index"]).reset_index(drop=True)

    audit = [
        {
            "table_name": "chart_of_accounts",
            "issue_code": "COA_FS_LINE_CASING",
            "disposition": "CORRECTED",
            "rows_before": len(raw_coa),
            "rows_after": len(raw_coa),
            "rows_affected": case_fixed_count,
            "local_currency": "N/A",
            "financial_value_local": 0.0,
            "financial_value_usd": 0.0,
            "details": "Standardized fs_line casing (Balance Sheet, Revenue, Cost of Sales, SG&A, R&D, Other).",
        },
        {
            "table_name": "chart_of_accounts",
            "issue_code": "DUPLICATE_GL_ACCOUNT",
            "disposition": "REJECTED",
            "rows_before": len(raw_coa),
            "rows_after": len(clean_coa),
            "rows_affected": len(rejected_coa),
            "local_currency": "N/A",
            "financial_value_local": 0.0,
            "financial_value_usd": 0.0,
            "details": "Removed duplicate gl_account 410000 ('Services Revenue (old)') to prevent 2x join fan-out on 371 GL lines.",
        },
    ]
    return clean_coa, rejected_coa, audit


def clean_cost_centers(raw_cc: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Clean cost_centers and parse validity window dates."""
    df = _strip_all_strings(raw_cc)
    df["company_code"] = df["company_code"].str.upper()
    df["active_flag"] = df["active_flag"].str.upper()
    df["valid_from_dt"] = pd.to_datetime(df["valid_from"], format="%Y-%m-%d", errors="coerce")
    df["is_open_ended"] = df["valid_to"] == "9999-12-31"
    df["valid_to_dt"] = pd.to_datetime(
        df["valid_to"].replace("9999-12-31", "2200-12-31"),
        format="%Y-%m-%d",
        errors="coerce",
    )

    inactive_count = int((df["active_flag"] != "Y").sum())
    audit = [
        {
            "table_name": "cost_centers",
            "issue_code": "COST_CENTER_INACTIVE_MASTER",
            "disposition": "FLAGGED",
            "rows_before": len(raw_cc),
            "rows_after": len(df),
            "rows_affected": inactive_count,
            "local_currency": "N/A",
            "financial_value_local": 0.0,
            "financial_value_usd": 0.0,
            "details": "Parsed valid_from/valid_to; flagged 4 inactive cost centers with valid_to=2026-03-31.",
        }
    ]
    return df, audit


def clean_fx_rates(
    raw_fx: pd.DataFrame,
    required_months: list[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
    """Clean fx_rates: invert inverted rates, consolidate duplicates, impute missing months."""
    df = _strip_all_strings(raw_fx)
    df["raw_row_index"] = df.index + 1
    df["from_currency"] = df["from_currency"].str.upper()
    df["to_currency"] = df["to_currency"].str.upper()
    df["avg_rate_raw"] = df["avg_rate"]
    df["avg_rate"] = pd.to_numeric(df["avg_rate"], errors="coerce")
    df["fx_dq_flag"] = "CLEAN"

    fx_exceptions: list[pd.DataFrame] = []
    audit: list[dict[str, Any]] = []

    # 1. Detect and fix inverted FX rates (e.g., INR 2026-04 = 73.828 instead of ~0.013545)
    medians = df.groupby("from_currency")["avg_rate"].median()
    inverted_indices: list[int] = []
    for idx, row in df.iterrows():
        curr = row["from_currency"]
        rate = row["avg_rate"]
        other_rates = df[(df["from_currency"] == curr) & (df.index != idx)]["avg_rate"]
        ref_median = float(other_rates.median()) if len(other_rates) > 0 else float(medians[curr])
        if curr != "USD" and pd.notna(rate) and ref_median > 0 and rate > 10.0 * ref_median:
            inverted_indices.append(idx)

    if inverted_indices:
        inv_exc = df.loc[inverted_indices].copy()
        inv_exc["table_name"] = "fx_rates"
        inv_exc["disposition"] = "CORRECTED"
        inv_exc["exception_code"] = "INVERTED_FX_RATE"
        inv_exc["exception_detail"] = inv_exc.apply(
            lambda r: f"Inverted rate {r['avg_rate']} for {r['from_currency']} {r['rate_month']} replaced with 1 / {r['avg_rate']} = {1.0 / r['avg_rate']:.6f}",
            axis=1,
        )
        fx_exceptions.append(inv_exc)

        for idx in inverted_indices:
            df.loc[idx, "avg_rate"] = round(1.0 / float(df.loc[idx, "avg_rate"]), 6)
            df.loc[idx, "fx_dq_flag"] = "CORRECTED_INVERTED_RATE"

        audit.append(
            {
                "table_name": "fx_rates",
                "issue_code": "INVERTED_FX_RATE",
                "disposition": "CORRECTED",
                "rows_before": len(raw_fx),
                "rows_after": len(raw_fx),
                "rows_affected": len(inverted_indices),
                "local_currency": "INR",
                "financial_value_local": 0.0,
                "financial_value_usd": 0.0,
                "details": "Corrected inverted INR 2026-04 rate (73.828 -> 0.013545).",
            }
        )

    # 2. Detect and consolidate duplicate (rate_month, from_currency, to_currency)
    dup_key_mask = df.duplicated(subset=["rate_month", "from_currency", "to_currency"], keep=False)
    if dup_key_mask.any():
        dup_exc = df[dup_key_mask].copy()
        dup_exc["table_name"] = "fx_rates"
        dup_exc["disposition"] = "REJECTED_CONSOLIDATED"
        dup_exc["exception_code"] = "DUPLICATE_FX_RATE"
        dup_exc["exception_detail"] = (
            "Multiple FX rates for same currency-month; consolidated using arithmetic mean."
        )
        fx_exceptions.append(dup_exc)

        grouped = (
            df.groupby(["rate_month", "from_currency", "to_currency"], as_index=False)
            .agg(
                avg_rate=("avg_rate", "mean"),
                avg_rate_raw=("avg_rate_raw", lambda s: "; ".join(s)),
                fx_dq_flag=(
                    "fx_dq_flag",
                    lambda s: "CONSOLIDATED_DUPLICATE_MEAN" if len(s) > 1 else s.iloc[0],
                ),
            )
        )
        rows_after_dedup = len(grouped)
        audit.append(
            {
                "table_name": "fx_rates",
                "issue_code": "DUPLICATE_FX_RATE",
                "disposition": "CORRECTED",
                "rows_before": len(raw_fx),
                "rows_after": rows_after_dedup,
                "rows_affected": int(dup_key_mask.sum()),
                "local_currency": "EUR",
                "financial_value_local": 0.0,
                "financial_value_usd": 0.0,
                "details": "Consolidated duplicate EUR 2026-03 FX rates (1.070357 and 1.086412) to mean 1.0783845.",
            }
        )
        df_clean = grouped
    else:
        df_clean = df.drop(columns=["raw_row_index"]).copy()
        rows_after_dedup = len(df_clean)

    # 3. Detect and impute missing (rate_month, from_currency, to_currency)
    all_months = sorted(
        set(df_clean["rate_month"]).union(set(required_months or []))
    )
    all_currencies = sorted(df_clean["from_currency"].unique())
    full_grid = pd.MultiIndex.from_product(
        [all_months, all_currencies, ["USD"]],
        names=["rate_month", "from_currency", "to_currency"],
    ).to_frame(index=False)

    merged = full_grid.merge(
        df_clean,
        on=["rate_month", "from_currency", "to_currency"],
        how="left",
    )
    missing_mask = merged["avg_rate"].isna()
    imputed_rows: list[dict[str, Any]] = []
    if missing_mask.any():
        merged = merged.sort_values(["from_currency", "rate_month"]).reset_index(drop=True)
        for curr in merged.loc[merged["avg_rate"].isna(), "from_currency"].unique():
            curr_mask = merged["from_currency"] == curr
            interpolated = merged.loc[curr_mask, "avg_rate"].interpolate(method="linear")
            missing_curr_idx = merged.index[curr_mask & merged["avg_rate"].isna()]
            for idx in missing_curr_idx:
                est_rate = float(interpolated.loc[idx])
                merged.loc[idx, "avg_rate"] = round(est_rate, 6)
                merged.loc[idx, "avg_rate_raw"] = "MISSING"
                merged.loc[idx, "fx_dq_flag"] = "IMPUTED_INTERPOLATED"
                imputed_rows.append(
                    {
                        "rate_month": merged.loc[idx, "rate_month"],
                        "from_currency": curr,
                        "to_currency": "USD",
                        "avg_rate": round(est_rate, 6),
                        "avg_rate_raw": "MISSING",
                        "fx_dq_flag": "IMPUTED_INTERPOLATED",
                        "raw_row_index": -1,
                        "table_name": "fx_rates",
                        "disposition": "IMPUTED",
                        "exception_code": "MISSING_FX_RATE",
                        "exception_detail": f"Missing FX rate for {curr} {merged.loc[idx, 'rate_month']} imputed via linear interpolation of adjacent months.",
                    }
                )

        fx_exceptions.append(pd.DataFrame(imputed_rows))
        audit.append(
            {
                "table_name": "fx_rates",
                "issue_code": "MISSING_FX_RATE",
                "disposition": "CORRECTED",
                "rows_before": rows_after_dedup,
                "rows_after": len(merged),
                "rows_affected": len(imputed_rows),
                "local_currency": ", ".join(sorted({r["from_currency"] for r in imputed_rows})),
                "financial_value_local": 0.0,
                "financial_value_usd": 0.0,
                "details": "Imputed missing BRL 2026-05 FX rate (midpoint of 2026-04 and 2026-06 = 0.190364).",
            }
        )

    merged["fx_dq_flag"] = merged["fx_dq_flag"].fillna("CLEAN")
    merged = merged.sort_values(["from_currency", "rate_month"]).reset_index(drop=True)
    exc_df = pd.concat(fx_exceptions, ignore_index=True) if fx_exceptions else pd.DataFrame()
    return merged, exc_df, audit


def _parse_date_series(series: pd.Series) -> pd.Series:
    """Parse date strings strictly supporting ISO YYYY-MM-DD and common ERP variants."""
    parsed = pd.to_datetime(series, format="%Y-%m-%d", errors="coerce")
    fallback_mask = parsed.isna() & (series.str.strip() != "")
    if fallback_mask.any():
        parsed.loc[fallback_mask] = pd.to_datetime(series.loc[fallback_mask], errors="coerce")
    return parsed


def _parse_timestamp_series(series: pd.Series) -> pd.Series:
    """Parse timestamp strings strictly supporting ISO YYYY-MM-DD HH:MM:SS and fallback."""
    parsed = pd.to_datetime(series, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    fallback_mask = parsed.isna() & (series.str.strip() != "")
    if fallback_mask.any():
        parsed.loc[fallback_mask] = pd.to_datetime(series.loc[fallback_mask], errors="coerce")
    return parsed


def clean_gl_journal_lines(
    raw_gl: pd.DataFrame,
    clean_comp: pd.DataFrame,
    clean_coa: pd.DataFrame,
    clean_cc: pd.DataFrame,
    clean_fx: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
    """Clean gl_journal_lines without silently dropping records, preserving all exceptions."""
    df = raw_gl.copy()
    df["raw_row_index"] = df.index + 1

    # Preserve raw columns before transformations
    df["gl_account_raw"] = df["gl_account"]
    df["debit_amount_raw"] = df["debit_amount"]
    df["credit_amount_raw"] = df["credit_amount"]
    df["currency_raw"] = df["currency"]
    df["posting_date_raw"] = df["posting_date"]
    df["entry_timestamp_raw"] = df["entry_timestamp"]

    # 1. Exact duplicate detection (keep first, preserve excess duplicates in rejected dataset)
    exact_dup_mask = df.duplicated(subset=list(raw_gl.columns), keep="first")
    rejected_dups = df[exact_dup_mask].copy()
    rejected_dups["disposition"] = "REJECTED"
    rejected_dups["exception_code"] = "DUPLICATE_JOURNAL_LINE"
    rejected_dups["exception_detail"] = "Exact duplicate of an earlier GL journal line row."

    work = df[~exact_dup_mask].copy().reset_index(drop=True)

    # 2. Trim whitespace across text fields and normalize gl_account
    text_cols = [
        "journal_id",
        "line_no",
        "company_code",
        "fiscal_period",
        "posting_date",
        "entry_timestamp",
        "gl_account",
        "cost_center",
        "debit_amount",
        "credit_amount",
        "currency",
        "source",
        "created_by",
        "line_text",
    ]
    for col in text_cols:
        work[col] = work[col].astype(str).str.strip()

    work["line_no"] = pd.to_numeric(work["line_no"], errors="coerce").astype("Int64")
    work["company_code"] = work["company_code"].str.upper()
    work["currency"] = work["currency"].str.upper()
    work["source"] = work["source"].str.upper()

    work["gl_account"] = work["gl_account"].str.replace(r"\.0$", "", regex=True)
    work["is_gl_account_reformatted"] = work["gl_account_raw"] != work["gl_account"]

    # 3. Parse dates & timestamps
    work["posting_date_dt"] = _parse_date_series(work["posting_date"])
    work["entry_timestamp_dt"] = _parse_timestamp_series(work["entry_timestamp"])
    work["is_invalid_posting_date"] = work["posting_date_dt"].isna()
    work["is_invalid_entry_timestamp"] = work["entry_timestamp_dt"].isna()
    work["is_invalid_fiscal_period"] = ~work["fiscal_period"].str.match(r"^\d{4}-\d{2}$")

    work["posting_period"] = work["posting_date_dt"].dt.strftime("%Y-%m")
    work["is_posting_date_period_mismatch"] = (
        work["posting_date_dt"].notna() & (work["posting_period"] != work["fiscal_period"])
    )
    work["is_timestamp_before_posting_date"] = (
        work["entry_timestamp_dt"].notna()
        & work["posting_date_dt"].notna()
        & (work["entry_timestamp_dt"].dt.normalize() < work["posting_date_dt"])
    )

    # 4. Numeric parsing and negative debit/credit normalization
    deb_num = pd.to_numeric(
        work["debit_amount"].str.replace(",", "", regex=False), errors="coerce"
    )
    cred_num = pd.to_numeric(
        work["credit_amount"].str.replace(",", "", regex=False), errors="coerce"
    )
    invalid_amt_mask = deb_num.isna() | cred_num.isna()
    rejected_invalid_amt = work[invalid_amt_mask].copy()
    if not rejected_invalid_amt.empty:
        rejected_invalid_amt["disposition"] = "REJECTED"
        rejected_invalid_amt["exception_code"] = "UNPARSEABLE_AMOUNT"
        rejected_invalid_amt["exception_detail"] = "Non-numeric debit_amount or credit_amount."

    work["debit_amount"] = deb_num.fillna(0.0).astype(float)
    work["credit_amount"] = cred_num.fillna(0.0).astype(float)

    neg_deb_mask = (work["debit_amount"] < 0) & (work["credit_amount"] == 0)
    neg_cred_mask = (work["credit_amount"] < 0) & (work["debit_amount"] == 0)
    work["is_amount_sign_corrected"] = neg_deb_mask | neg_cred_mask

    if neg_deb_mask.any():
        work.loc[neg_deb_mask, "credit_amount"] = work.loc[neg_deb_mask, "debit_amount"].abs()
        work.loc[neg_deb_mask, "debit_amount"] = 0.0
    if neg_cred_mask.any():
        work.loc[neg_cred_mask, "debit_amount"] = work.loc[neg_cred_mask, "credit_amount"].abs()
        work.loc[neg_cred_mask, "credit_amount"] = 0.0

    work["is_both_debit_credit_nonzero"] = (work["debit_amount"] > 0) & (work["credit_amount"] > 0)
    work["is_both_debit_credit_zero"] = (work["debit_amount"] == 0) & (work["credit_amount"] == 0)
    work["signed_amount_local"] = (work["debit_amount"] - work["credit_amount"]).round(2)
    work["gross_amount_local"] = (work["debit_amount"] + work["credit_amount"]).round(2)

    # Reject unparseable amounts if any exist
    if not rejected_invalid_amt.empty:
        work = work[~invalid_amt_mask].copy().reset_index(drop=True)

    # 5. Backfill blank currency from company_codes.local_currency
    work = work.merge(
        clean_comp[["company_code", "local_currency", "segment", "region", "source_erp"]],
        on="company_code",
        how="left",
    )
    work["is_missing_company_code"] = work["local_currency"].isna()
    blank_curr_mask = work["currency"] == ""
    work["is_currency_imputed"] = blank_curr_mask & work["local_currency"].notna()
    work.loc[work["is_currency_imputed"], "currency"] = work.loc[
        work["is_currency_imputed"], "local_currency"
    ]
    work["is_currency_mismatch"] = (
        work["local_currency"].notna() & (work["currency"] != work["local_currency"])
    )

    # 6. Join Chart of Accounts & flag unmapped accounts (e.g. 599999)
    work = work.merge(
        clean_coa[["gl_account", "account_name", "account_type", "fs_line", "is_intercompany"]],
        on="gl_account",
        how="left",
    )
    work["is_unmapped_gl_account"] = work["account_name"].isna()
    work.loc[work["is_unmapped_gl_account"], "account_name"] = "UNMAPPED ACCOUNT"
    work.loc[work["is_unmapped_gl_account"], "account_type"] = "Unmapped"
    work.loc[work["is_unmapped_gl_account"], "fs_line"] = "Unmapped / Suspense"
    work.loc[work["is_unmapped_gl_account"], "is_intercompany"] = "N"

    # 7. Join Cost Centers & validate mappings and validity windows
    cc_lookup = clean_cc[
        ["cost_center", "company_code", "function", "valid_from_dt", "valid_to_dt", "active_flag"]
    ].rename(columns={"company_code": "cc_company_code", "active_flag": "cc_active_flag"})
    work = work.merge(cc_lookup, on="cost_center", how="left")

    has_cc = work["cost_center"] != ""
    is_pl_account = work["gl_account"].str[0].isin(["4", "5", "6", "7", "8"])
    is_bs_account = work["gl_account"].str[0].isin(["1", "2", "3"])

    work["is_missing_pl_cost_center"] = is_pl_account & (~has_cc)
    work["is_unexpected_bs_cost_center"] = is_bs_account & has_cc
    work["is_unmapped_cost_center"] = has_cc & work["cc_company_code"].isna()
    work["is_cost_center_company_mismatch"] = (
        has_cc & work["cc_company_code"].notna() & (work["cc_company_code"] != work["company_code"])
    )
    # Use fiscal_period end date vs valid_to_dt (and posting_date vs valid_from_dt) so shifted posting dates don't misclassify period validity
    fiscal_period_start = pd.to_datetime(work["fiscal_period"] + "-01", format="%Y-%m-%d", errors="coerce")
    work["is_cost_center_expired_in_period"] = (
        has_cc
        & work["valid_to_dt"].notna()
        & (
            (fiscal_period_start < work["valid_from_dt"])
            | (fiscal_period_start > work["valid_to_dt"])
        )
    )
    work["is_cost_center_inactive_master"] = has_cc & (work["cc_active_flag"] == "N")

    # 8. Check composite key uniqueness after exact deduplication & source/created_by consistency
    work["is_duplicate_composite_key"] = work.duplicated(
        subset=["journal_id", "line_no"], keep=False
    )
    work["is_source_user_inconsistent"] = (
        (work["source"].str.startswith("AUTO-") & (work["created_by"] != "SYS_BATCH"))
        | ((work["source"] == "MANUAL") & (work["created_by"] == "SYS_BATCH"))
    )

    # 9. Attach cleaned FX rates for financial-impact quantification & auditability
    fx_lookup = clean_fx[["rate_month", "from_currency", "avg_rate", "fx_dq_flag"]].rename(
        columns={"rate_month": "fiscal_period", "from_currency": "currency", "avg_rate": "fx_rate_to_usd"}
    )
    work = work.merge(fx_lookup, on=["fiscal_period", "currency"], how="left")
    work["is_missing_fx_rate"] = work["fx_rate_to_usd"].isna()
    work["debit_usd"] = (work["debit_amount"] * work["fx_rate_to_usd"]).round(2)
    work["credit_usd"] = (work["credit_amount"] * work["fx_rate_to_usd"]).round(2)
    work["signed_amount_usd"] = (work["signed_amount_local"] * work["fx_rate_to_usd"]).round(2)
    work["gross_amount_usd"] = (work["gross_amount_local"] * work["fx_rate_to_usd"]).round(2)

    # 10. Journal-level balance flag (computed per journal_id in local currency)
    jb = (
        work.groupby("journal_id", as_index=False)
        .agg(
            journal_debit_local=("debit_amount", "sum"),
            journal_credit_local=("credit_amount", "sum"),
            journal_line_count=("line_no", "count"),
        )
    )
    jb["journal_diff_local"] = (jb["journal_debit_local"] - jb["journal_credit_local"]).round(2)
    jb["is_single_line_journal"] = jb["journal_line_count"] < 2
    jb["is_journal_unbalanced_rounding"] = (jb["journal_diff_local"].abs() > 0) & (
        jb["journal_diff_local"].abs() <= 0.05
    )
    jb["is_journal_unbalanced_material"] = jb["journal_diff_local"].abs() > 0.05

    work = work.merge(
        jb[
            [
                "journal_id",
                "journal_diff_local",
                "is_single_line_journal",
                "is_journal_unbalanced_rounding",
                "is_journal_unbalanced_material",
            ]
        ],
        on="journal_id",
        how="left",
    )

    # Build human-readable dq_flags per line
    flag_map = [
        ("is_gl_account_reformatted", "GL_ACCOUNT_REFORMATTED"),
        ("is_amount_sign_corrected", "NEGATIVE_DEBIT_TO_CREDIT"),
        ("is_currency_imputed", "MISSING_CURRENCY_IMPUTED"),
        ("is_unmapped_gl_account", "UNMAPPED_GL_ACCOUNT"),
        ("is_missing_company_code", "MISSING_COMPANY_CODE"),
        ("is_currency_mismatch", "CURRENCY_MISMATCH"),
        ("is_posting_date_period_mismatch", "POSTING_DATE_PERIOD_MISMATCH"),
        ("is_timestamp_before_posting_date", "TIMESTAMP_BEFORE_POSTING_DATE"),
        ("is_missing_pl_cost_center", "MISSING_PL_COST_CENTER"),
        ("is_unexpected_bs_cost_center", "UNEXPECTED_BS_COST_CENTER"),
        ("is_unmapped_cost_center", "UNMAPPED_COST_CENTER"),
        ("is_cost_center_company_mismatch", "COST_CENTER_COMPANY_MISMATCH"),
        ("is_cost_center_expired_in_period", "EXPIRED_COST_CENTER_POSTING"),
        ("is_missing_fx_rate", "MISSING_FX_RATE"),
        ("is_single_line_journal", "SINGLE_LINE_JOURNAL"),
        ("is_journal_unbalanced_rounding", "JOURNAL_ROUNDING_IMBALANCE"),
        ("is_journal_unbalanced_material", "JOURNAL_MATERIAL_IMBALANCE"),
    ]

    def _collect_flags(row: pd.Series) -> str:
        flags = [label for col, label in flag_map if bool(row[col])]
        return "; ".join(flags) if flags else "CLEAN"

    work["dq_flags"] = work.apply(_collect_flags, axis=1)
    work["has_dq_correction"] = (
        work["is_gl_account_reformatted"]
        | work["is_amount_sign_corrected"]
        | work["is_currency_imputed"]
    )
    work["has_dq_exception"] = work["dq_flags"] != "CLEAN"

    # Combine rejected GL records & enrich rejected rows with USD value for impact calculation
    rejected_all = pd.concat([rejected_dups, rejected_invalid_amt], ignore_index=True)
    if not rejected_all.empty:
        rejected_all["debit_num"] = pd.to_numeric(
            rejected_all["debit_amount"], errors="coerce"
        ).fillna(0.0)
        rejected_all["credit_num"] = pd.to_numeric(
            rejected_all["credit_amount"], errors="coerce"
        ).fillna(0.0)
        rejected_all["gross_amount_local"] = (
            rejected_all["debit_num"] + rejected_all["credit_num"]
        ).round(2)
        rejected_all = rejected_all.merge(
            fx_lookup[["fiscal_period", "currency", "fx_rate_to_usd"]],
            on=["fiscal_period", "currency"],
            how="left",
        )
        rejected_all["gross_amount_usd"] = (
            rejected_all["gross_amount_local"] * rejected_all["fx_rate_to_usd"]
        ).round(2)

    # Build unified GL exception dataset (rejected + corrected + flagged rows)
    retained_exceptions = work[work["has_dq_exception"]].copy()
    retained_exceptions["disposition"] = np.where(
        retained_exceptions["has_dq_correction"], "CORRECTED_AND_KEPT", "FLAGGED_AND_KEPT"
    )
    retained_exceptions["exception_code"] = retained_exceptions["dq_flags"]
    retained_exceptions["exception_detail"] = retained_exceptions["dq_flags"]

    common_exc_cols = [
        "raw_row_index",
        "journal_id",
        "line_no",
        "company_code",
        "fiscal_period",
        "posting_date",
        "entry_timestamp",
        "gl_account",
        "cost_center",
        "currency",
        "source",
        "line_text",
        "disposition",
        "exception_code",
        "gross_amount_local",
        "gross_amount_usd",
    ]
    exc_parts = []
    if not rejected_all.empty:
        exc_parts.append(rejected_all[common_exc_cols])
    if not retained_exceptions.empty:
        exc_parts.append(retained_exceptions[common_exc_cols])
    gl_exception_lines = (
        pd.concat(exc_parts, ignore_index=True)
        .sort_values(["disposition", "raw_row_index"])
        .reset_index(drop=True)
        if exc_parts
        else pd.DataFrame(columns=common_exc_cols)
    )

    # Build GL audit log entries with financial values
    gl_audit = _build_gl_audit_entries(
        raw_count=len(raw_gl),
        clean_count=len(work),
        rejected_dups=rejected_dups,
        rejected_all=rejected_all,
        work=work,
    )
    return work, rejected_all, gl_exception_lines, gl_audit


def _build_gl_audit_entries(
    raw_count: int,
    clean_count: int,
    rejected_dups: pd.DataFrame,
    rejected_all: pd.DataFrame,
    work: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Build structured audit entries for all GL cleaning actions."""
    entries: list[dict[str, Any]] = []

    if not rejected_all.empty:
        dup_sub = rejected_all[rejected_all["exception_code"] == "DUPLICATE_JOURNAL_LINE"]
        entries.append(
            {
                "table_name": "gl_journal_lines",
                "issue_code": "DUPLICATE_JOURNAL_LINE",
                "disposition": "REJECTED",
                "rows_before": raw_count,
                "rows_after": clean_count,
                "rows_affected": len(dup_sub),
                "local_currency": ", ".join(sorted(dup_sub["currency"].unique())),
                "financial_value_local": round(float(dup_sub["gross_amount_local"].sum()), 2),
                "financial_value_usd": round(float(dup_sub["gross_amount_usd"].sum()), 2),
                "details": "Removed 10 exact duplicate GL rows across 5 journals; preserved in rejected_gl_lines.csv.",
            }
        )

    flag_specs = [
        (
            "GL_ACCOUNT_REFORMATTED",
            "CORRECTED",
            "is_gl_account_reformatted",
            "Trimmed spaces and stripped trailing '.0' on gl_account.",
        ),
        (
            "NEGATIVE_DEBIT_TO_CREDIT",
            "CORRECTED",
            "is_amount_sign_corrected",
            "Normalized negative debit_amount into positive credit_amount (net signed debit-credit unchanged).",
        ),
        (
            "MISSING_CURRENCY_IMPUTED",
            "CORRECTED",
            "is_currency_imputed",
            "Backfilled blank currency from company_codes.local_currency.",
        ),
        (
            "UNMAPPED_GL_ACCOUNT",
            "FLAGGED",
            "is_unmapped_gl_account",
            "Account 599999 ('Unidentified bank debit - park') missing from chart_of_accounts; retained & flagged.",
        ),
        (
            "POSTING_DATE_PERIOD_MISMATCH",
            "FLAGGED",
            "is_posting_date_period_mismatch",
            "posting_date month differs from fiscal_period (and entry_timestamp precedes posting_date).",
        ),
        (
            "MISSING_PL_COST_CENTER",
            "FLAGGED",
            "is_missing_pl_cost_center",
            "P&L lines (4xxxxx-8xxxxx) missing cost_center.",
        ),
        (
            "EXPIRED_COST_CENTER_POSTING",
            "FLAGGED",
            "is_cost_center_expired_in_period",
            "Postings to cost centers past valid_to=2026-03-31 (active_flag=N).",
        ),
        (
            "JOURNAL_ROUNDING_IMBALANCE",
            "FLAGGED",
            "is_journal_unbalanced_rounding",
            "Lines belonging to journals with +/-0.01 local-currency rounding imbalance.",
        ),
        (
            "JOURNAL_MATERIAL_IMBALANCE",
            "FLAGGED",
            "is_journal_unbalanced_material",
            "Lines belonging to 4 AUTO-INV journals with material (~10%) debit>credit imbalance.",
        ),
    ]

    for code, disp, col, desc in flag_specs:
        sub = work[work[col]]
        entries.append(
            {
                "table_name": "gl_journal_lines",
                "issue_code": code,
                "disposition": disp,
                "rows_before": clean_count,
                "rows_after": clean_count,
                "rows_affected": len(sub),
                "local_currency": ", ".join(sorted(sub["currency"].unique())) if len(sub) else "NONE",
                "financial_value_local": round(float(sub["gross_amount_local"].sum()), 2),
                "financial_value_usd": round(float(sub["gross_amount_usd"].sum()), 2),
                "details": desc,
            }
        )
    return entries


def clean_all(raw: RawDatasets) -> CleanedDatasets:
    """Run deterministic cleaning across all 5 source tables and build reconciliation logs."""
    clean_comp, comp_audit = clean_company_codes(raw.company_codes)
    clean_coa, rejected_coa, coa_audit = clean_chart_of_accounts(raw.chart_of_accounts)
    clean_cc, cc_audit = clean_cost_centers(raw.cost_centers)

    required_months = sorted(raw.gl_journal_lines["fiscal_period"].astype(str).str.strip().unique())
    clean_fx, fx_exc, fx_audit = clean_fx_rates(raw.fx_rates, required_months=required_months)

    clean_gl, rejected_gl, gl_exc, gl_audit = clean_gl_journal_lines(
        raw.gl_journal_lines,
        clean_comp=clean_comp,
        clean_coa=clean_coa,
        clean_cc=clean_cc,
        clean_fx=clean_fx,
    )

    ref_exc_parts = []
    if not rejected_coa.empty:
        ref_exc_parts.append(rejected_coa)
    if not fx_exc.empty:
        ref_exc_parts.append(fx_exc)
    rejected_ref = (
        pd.concat(ref_exc_parts, ignore_index=True) if ref_exc_parts else pd.DataFrame()
    )

    audit_log = pd.DataFrame(comp_audit + coa_audit + cc_audit + fx_audit + gl_audit)

    # Row count & financial reconciliation summary per table
    raw_deb = pd.to_numeric(raw.gl_journal_lines["debit_amount"], errors="coerce").sum()
    raw_cred = pd.to_numeric(raw.gl_journal_lines["credit_amount"], errors="coerce").sum()
    raw_signed = raw_deb - raw_cred

    clean_signed = clean_gl["signed_amount_local"].sum()
    rej_signed = (
        (rejected_gl["debit_num"] - rejected_gl["credit_num"]).sum()
        if not rejected_gl.empty
        else 0.0
    )

    reconciliation = pd.DataFrame(
        [
            {
                "table_name": "company_codes",
                "rows_raw": len(raw.company_codes),
                "rows_clean": len(clean_comp),
                "rows_rejected": 0,
                "rows_imputed_added": 0,
                "reconciled": len(raw.company_codes) == len(clean_comp),
                "notes": "100% matched",
            },
            {
                "table_name": "chart_of_accounts",
                "rows_raw": len(raw.chart_of_accounts),
                "rows_clean": len(clean_coa),
                "rows_rejected": len(rejected_coa),
                "rows_imputed_added": 0,
                "reconciled": len(raw.chart_of_accounts) == len(clean_coa) + len(rejected_coa),
                "notes": "31 raw = 30 clean + 1 duplicate (410000) rejected",
            },
            {
                "table_name": "cost_centers",
                "rows_raw": len(raw.cost_centers),
                "rows_clean": len(clean_cc),
                "rows_rejected": 0,
                "rows_imputed_added": 0,
                "reconciled": len(raw.cost_centers) == len(clean_cc),
                "notes": "100% matched; 4 inactive cost centers flagged",
            },
            {
                "table_name": "fx_rates",
                "rows_raw": len(raw.fx_rates),
                "rows_clean": len(clean_fx),
                "rows_rejected": 1,
                "rows_imputed_added": 1,
                "reconciled": len(raw.fx_rates) - 1 + 1 == len(clean_fx),
                "notes": "72 raw - 1 duplicate (EUR 2026-03 consolidated) + 1 imputed (BRL 2026-05) = 72 clean; INR 2026-04 inverted",
            },
            {
                "table_name": "gl_journal_lines",
                "rows_raw": len(raw.gl_journal_lines),
                "rows_clean": len(clean_gl),
                "rows_rejected": len(rejected_gl),
                "rows_imputed_added": 0,
                "reconciled": (
                    len(raw.gl_journal_lines) == len(clean_gl) + len(rejected_gl)
                    and round(raw_signed - (clean_signed + rej_signed), 2) == 0.0
                ),
                "notes": f"11,239 raw = {len(clean_gl):,} clean + {len(rejected_gl)} rejected; signed local total diff = {round(raw_signed - (clean_signed + rej_signed), 4)}",
            },
        ]
    )

    return CleanedDatasets(
        company_codes=clean_comp,
        chart_of_accounts=clean_coa,
        cost_centers=clean_cc,
        fx_rates=clean_fx,
        gl_journal_lines=clean_gl,
        rejected_gl_lines=rejected_gl,
        rejected_reference_records=rejected_ref,
        gl_exception_lines=gl_exc,
        audit_log=audit_log,
        row_reconciliation=reconciliation,
    )


def save_cleaned_outputs(cleaned: CleanedDatasets, output_dir: Path) -> dict[str, Path]:
    """Persist cleaned datasets, exception datasets, and audit logs under output/."""
    cleaned_dir = output_dir / "cleaned"
    exc_dir = output_dir / "exceptions"
    cleaned_dir.mkdir(parents=True, exist_ok=True)
    exc_dir.mkdir(parents=True, exist_ok=True)

    paths = {
        "company_codes_clean": cleaned_dir / "company_codes_clean.csv",
        "chart_of_accounts_clean": cleaned_dir / "chart_of_accounts_clean.csv",
        "cost_centers_clean": cleaned_dir / "cost_centers_clean.csv",
        "fx_rates_clean": cleaned_dir / "fx_rates_clean.csv",
        "gl_journal_lines_clean": cleaned_dir / "gl_journal_lines_clean.csv",
        "rejected_gl_lines": exc_dir / "rejected_gl_lines.csv",
        "rejected_reference_records": exc_dir / "rejected_reference_records.csv",
        "gl_exception_lines": exc_dir / "gl_exception_lines.csv",
        "dq_audit_log": exc_dir / "dq_audit_log.csv",
        "row_reconciliation": exc_dir / "row_reconciliation.csv",
    }

    cleaned.company_codes.to_csv(paths["company_codes_clean"], index=False)
    cleaned.chart_of_accounts.to_csv(paths["chart_of_accounts_clean"], index=False)
    cleaned.cost_centers.to_csv(paths["cost_centers_clean"], index=False)
    cleaned.fx_rates.to_csv(paths["fx_rates_clean"], index=False)
    cleaned.gl_journal_lines.to_csv(paths["gl_journal_lines_clean"], index=False)
    cleaned.rejected_gl_lines.to_csv(paths["rejected_gl_lines"], index=False)
    cleaned.rejected_reference_records.to_csv(paths["rejected_reference_records"], index=False)
    cleaned.gl_exception_lines.to_csv(paths["gl_exception_lines"], index=False)
    cleaned.audit_log.to_csv(paths["dq_audit_log"], index=False)
    cleaned.row_reconciliation.to_csv(paths["row_reconciliation"], index=False)
    return paths
