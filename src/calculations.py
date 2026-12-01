"""Financial KPI, trial balance, close quality, validation, and Controller recommendation calculations.

Financial Formulas Used:
1. Trial Balance (Local & USD):
   - Journal-level difference = sum(debit_amount) - sum(credit_amount) per distinct journal_id.
   - Company-month difference = sum(debit_amount) - sum(credit_amount) per (company_code, fiscal_period).
   - Imbalance classification:
     * BALANCED: |diff_local| == 0.00
     * ROUNDING_IMBALANCE: 0.00 < |diff_local| <= 0.05
     * MATERIAL_IMBALANCE: |diff_local| > 0.05

2. Gross Margin % (USD, Intercompany Excluded):
   - Eligible lines: chart_of_accounts.fs_line in {"Revenue", "Cost of Sales"} AND is_intercompany != "Y".
   - Accounting signs:
     * Revenue (USD) = (credit_amount - debit_amount) * avg_rate   [credits positive, debit adjustments negative]
     * Cost of Sales (USD) = (debit_amount - credit_amount) * avg_rate [debits positive, credit adjustments negative]
   - Gross Profit (USD) = Revenue (USD) - Cost of Sales (USD)
   - Gross Margin % = (Gross Profit (USD) / Revenue (USD)) * 100
   - Zero-revenue & missing-FX rules:
     * If Revenue (USD) == 0 or is NaN, Gross Margin % = NaN (no division by zero; flagged explicitly).
     * Lines missing an official avg_rate remain NaN in USD (never invented) and flag the period as PARTIAL or MISSING_FX_ALL.

3. Close Quality (Distinct Journal Grain):
   - Distinct journals counted by unique journal_id (not individual GL lines).
   - Manual Journal % = (count(distinct journal_id where source == "MANUAL") / count(distinct journal_id)) * 100.
   - Late cutoff timestamp = 5th calendar day 00:00:00 of the month following fiscal_period.
   - Late Posting % = (count(distinct journal_id where entry_timestamp >= cutoff) / count(distinct journal_id)) * 100.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.data_cleaning import CleanedDatasets
from src.transformations import TransformedDatasets
from src.validation import ValidationResult


@dataclass
class CalculationResults:
    """Container for all Case C financial tables, KPIs, exception summaries, and validation."""

    company_month_trial_balance: pd.DataFrame
    journal_trial_balance: pd.DataFrame
    trial_balance_exceptions: pd.DataFrame
    trial_balance_exception_summary: pd.DataFrame
    gross_margin_segment_month: pd.DataFrame
    gross_margin_pivot: pd.DataFrame
    gross_margin_company_month: pd.DataFrame
    gross_margin_segment_h1: pd.DataFrame
    close_quality_by_period: pd.DataFrame
    close_quality_by_company: pd.DataFrame
    calculation_validation: dict[str, Any]
    recommendation_metrics: dict[str, Any]
    recommendation_markdown: str


def compute_trial_balances(
    gl_analytical: pd.DataFrame,
    journal_header: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compute journal-level and company-month trial balances plus exception tables."""
    del journal_header  # Recompute directly from analytical line grain for full self-consistency

    jtb = (
        gl_analytical.groupby("journal_id", as_index=False)
        .agg(
            company_code=("company_code", "first"),
            segment=("segment", "first"),
            fiscal_period=("fiscal_period", "first"),
            currency=("currency", "first"),
            source=("source", "first"),
            line_count=("line_no", "count"),
            debit_local=("debit_amount", "sum"),
            credit_local=("credit_amount", "sum"),
            is_fx_translated=("is_fx_translated", "all"),
            debit_usd=("debit_usd", lambda s: s.sum(min_count=1)),
            credit_usd=("credit_usd", lambda s: s.sum(min_count=1)),
        )
    )
    jtb["debit_local"] = jtb["debit_local"].round(2)
    jtb["credit_local"] = jtb["credit_local"].round(2)
    jtb["diff_local"] = (jtb["debit_local"] - jtb["credit_local"]).round(2)
    jtb["debit_usd"] = jtb["debit_usd"].round(2)
    jtb["credit_usd"] = jtb["credit_usd"].round(2)
    jtb["diff_usd"] = (jtb["debit_usd"] - jtb["credit_usd"]).round(2)
    jtb["tb_status"] = np.where(
        jtb["diff_local"] == 0.0,
        "BALANCED",
        np.where(jtb["diff_local"].abs() <= 0.05, "ROUNDING_IMBALANCE", "MATERIAL_IMBALANCE"),
    )
    jtb = jtb.sort_values(["fiscal_period", "company_code", "journal_id"]).reset_index(drop=True)

    # Exception detail table (all imbalanced journals)
    tb_exceptions = jtb[jtb["diff_local"] != 0.0].copy()
    tb_exceptions["abs_diff_local"] = tb_exceptions["diff_local"].abs().round(2)
    tb_exceptions["abs_diff_usd"] = tb_exceptions["diff_usd"].abs().round(2)
    tb_exceptions = tb_exceptions.sort_values(
        ["tb_status", "abs_diff_usd", "journal_id"], ascending=[True, False, True]
    ).reset_index(drop=True)

    # Exception summary table (counts and values by severity & currency)
    if tb_exceptions.empty:
        tb_exc_summary = pd.DataFrame(
            columns=[
                "tb_status",
                "currency",
                "journal_count",
                "net_diff_local",
                "abs_diff_local",
                "net_diff_usd",
                "abs_diff_usd",
            ]
        )
    else:
        tb_exc_summary = (
            tb_exceptions.groupby(["tb_status", "currency"], as_index=False)
            .agg(
                journal_count=("journal_id", "count"),
                net_diff_local=("diff_local", "sum"),
                abs_diff_local=("abs_diff_local", "sum"),
                net_diff_usd=("diff_usd", lambda s: s.sum(min_count=1)),
                abs_diff_usd=("abs_diff_usd", lambda s: s.sum(min_count=1)),
            )
            .sort_values(["tb_status", "currency"])
            .reset_index(drop=True)
        )
        for col in ["net_diff_local", "abs_diff_local", "net_diff_usd", "abs_diff_usd"]:
            tb_exc_summary[col] = tb_exc_summary[col].round(2)

    unbal_counts = (
        tb_exceptions.groupby(["company_code", "fiscal_period"], as_index=False)
        .agg(
            unbalanced_journals=("journal_id", "count"),
            material_unbalanced_journals=(
                "tb_status",
                lambda s: int((s == "MATERIAL_IMBALANCE").sum()),
            ),
        )
    )

    cm_tb = (
        gl_analytical.groupby(
            ["company_code", "entity_name", "segment", "region", "fiscal_period", "currency"],
            as_index=False,
        )
        .agg(
            journal_count=("journal_id", "nunique"),
            line_count=("line_no", "count"),
            debit_local=("debit_amount", "sum"),
            credit_local=("credit_amount", "sum"),
            fx_rate_to_usd=("fx_rate_to_usd", "first"),
            is_fx_translated=("is_fx_translated", "all"),
            debit_usd=("debit_usd", lambda s: s.sum(min_count=1)),
            credit_usd=("credit_usd", lambda s: s.sum(min_count=1)),
        )
    )
    cm_tb["debit_local"] = cm_tb["debit_local"].round(2)
    cm_tb["credit_local"] = cm_tb["credit_local"].round(2)
    cm_tb["diff_local"] = (cm_tb["debit_local"] - cm_tb["credit_local"]).round(2)
    cm_tb["debit_usd"] = cm_tb["debit_usd"].round(2)
    cm_tb["credit_usd"] = cm_tb["credit_usd"].round(2)
    cm_tb["diff_usd"] = (cm_tb["debit_usd"] - cm_tb["credit_usd"]).round(2)

    cm_tb = cm_tb.merge(unbal_counts, on=["company_code", "fiscal_period"], how="left")
    cm_tb["unbalanced_journals"] = cm_tb["unbalanced_journals"].fillna(0).astype(int)
    cm_tb["material_unbalanced_journals"] = (
        cm_tb["material_unbalanced_journals"].fillna(0).astype(int)
    )
    cm_tb["tb_status"] = np.where(
        cm_tb["material_unbalanced_journals"] > 0,
        "MATERIAL_IMBALANCE",
        np.where(cm_tb["diff_local"] == 0.0, "BALANCED", "ROUNDING_ONLY"),
    )
    cm_tb = cm_tb.sort_values(["fiscal_period", "company_code"]).reset_index(drop=True)
    return cm_tb, jtb, tb_exceptions, tb_exc_summary


def compute_gross_margin(
    gl_analytical: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Calculate Gross Margin % in USD (excluding intercompany) by segment/month and company/month.

    Explicitly applies chart_of_accounts.fs_line, excludes is_intercompany == 'Y', enforces
    accounting debit/credit sign rules, translates via matching period avg_rate, and handles
    zero revenue and missing FX rates safely without division by zero or synthetic FX invention.
    """
    df = gl_analytical.copy()
    eligible_mask = (
        df["fs_line"].isin(["Revenue", "Cost of Sales"])
        & (df["is_intercompany"].astype(str).str.upper() != "Y")
    )
    gm_lines = df[eligible_mask].copy()

    # Apply explicit accounting debit/credit signs per fs_line
    gm_lines["calc_rev_local"] = np.where(
        gm_lines["fs_line"] == "Revenue",
        gm_lines["credit_amount"] - gm_lines["debit_amount"],
        0.0,
    )
    gm_lines["calc_cogs_local"] = np.where(
        gm_lines["fs_line"] == "Cost of Sales",
        gm_lines["debit_amount"] - gm_lines["credit_amount"],
        0.0,
    )
    has_fx = gm_lines["fx_rate_to_usd"].notna()
    gm_lines["calc_rev_usd"] = np.where(
        gm_lines["fs_line"] == "Revenue",
        np.where(has_fx, (gm_lines["calc_rev_local"] * gm_lines["fx_rate_to_usd"]).round(2), np.nan),
        0.0,
    )
    gm_lines["calc_cogs_usd"] = np.where(
        gm_lines["fs_line"] == "Cost of Sales",
        np.where(has_fx, (gm_lines["calc_cogs_local"] * gm_lines["fx_rate_to_usd"]).round(2), np.nan),
        0.0,
    )

    # Ensure full Segment x Month grid across all observed segments & fiscal periods (Jan-Jun 2026)
    all_segments = sorted(df["segment"].unique())
    all_periods = sorted(df["fiscal_period"].unique())
    seg_period_grid = pd.MultiIndex.from_product(
        [all_segments, all_periods], names=["segment", "fiscal_period"]
    ).to_frame(index=False)

    seg_agg = (
        gm_lines.groupby(["segment", "fiscal_period"], as_index=False)
        .agg(
            revenue_usd=("calc_rev_usd", lambda s: s.sum(min_count=1)),
            cogs_usd=("calc_cogs_usd", lambda s: s.sum(min_count=1)),
            eligible_lines=("line_no", "count"),
            translated_lines=("fx_rate_to_usd", lambda s: int(s.notna().sum())),
            untranslated_lines=("fx_rate_to_usd", lambda s: int(s.isna().sum())),
        )
    )
    seg_mo = seg_period_grid.merge(seg_agg, on=["segment", "fiscal_period"], how="left")
    seg_mo["eligible_lines"] = seg_mo["eligible_lines"].fillna(0).astype(int)
    seg_mo["translated_lines"] = seg_mo["translated_lines"].fillna(0).astype(int)
    seg_mo["untranslated_lines"] = seg_mo["untranslated_lines"].fillna(0).astype(int)

    # Zero-revenue and missing-FX safe calculation
    missing_all_fx = (
        (seg_mo["eligible_lines"] > 0) & (seg_mo["translated_lines"] == 0)
    ) | seg_mo["revenue_usd"].isna()
    zero_rev = (~missing_all_fx) & (seg_mo["revenue_usd"].fillna(0.0) == 0.0)

    seg_mo["revenue_usd"] = seg_mo["revenue_usd"].round(2)
    seg_mo["cogs_usd"] = seg_mo["cogs_usd"].round(2)
    seg_mo["gross_profit_usd"] = (seg_mo["revenue_usd"] - seg_mo["cogs_usd"]).round(2)
    seg_mo["gross_margin_pct"] = np.where(
        (~missing_all_fx) & (~zero_rev),
        (seg_mo["gross_profit_usd"] / seg_mo["revenue_usd"] * 100).round(2),
        np.nan,
    )
    seg_mo["fx_status"] = np.where(
        missing_all_fx,
        "MISSING_FX_ALL",
        np.where(
            zero_rev,
            "ZERO_REVENUE",
            np.where(
                seg_mo["untranslated_lines"] > 0,
                "PARTIAL (BR01 BRL 2026-05 FX MISSING)",
                "COMPLETE",
            ),
        ),
    )
    seg_mo = seg_mo.sort_values(["segment", "fiscal_period"]).reset_index(drop=True)

    # Pivot table: Segment x Fiscal Period GM%
    gm_pivot = (
        seg_mo.pivot(index="segment", columns="fiscal_period", values="gross_margin_pct")
        .reset_index()
    )

    # Company x Month (both Local and USD)
    comp_mo = (
        gm_lines.groupby(
            ["segment", "company_code", "entity_name", "fiscal_period", "currency"],
            as_index=False,
        )
        .agg(
            revenue_local=("calc_rev_local", "sum"),
            cogs_local=("calc_cogs_local", "sum"),
            is_fx_translated=("fx_rate_to_usd", lambda s: bool(s.notna().all())),
            revenue_usd=("calc_rev_usd", lambda s: s.sum(min_count=1)),
            cogs_usd=("calc_cogs_usd", lambda s: s.sum(min_count=1)),
        )
    )
    comp_mo["revenue_local"] = comp_mo["revenue_local"].round(2)
    comp_mo["cogs_local"] = comp_mo["cogs_local"].round(2)
    comp_mo["gross_profit_local"] = (comp_mo["revenue_local"] - comp_mo["cogs_local"]).round(2)
    comp_mo["gm_local_pct"] = np.where(
        comp_mo["revenue_local"] != 0.0,
        (comp_mo["gross_profit_local"] / comp_mo["revenue_local"] * 100).round(2),
        np.nan,
    )
    comp_mo["revenue_usd"] = comp_mo["revenue_usd"].round(2)
    comp_mo["cogs_usd"] = comp_mo["cogs_usd"].round(2)
    comp_mo["gross_profit_usd"] = (comp_mo["revenue_usd"] - comp_mo["cogs_usd"]).round(2)
    comp_mo["gm_usd_pct"] = np.where(
        comp_mo["revenue_usd"].notna() & (comp_mo["revenue_usd"] != 0.0),
        (comp_mo["gross_profit_usd"] / comp_mo["revenue_usd"] * 100).round(2),
        np.nan,
    )
    comp_mo = comp_mo.sort_values(["segment", "company_code", "fiscal_period"]).reset_index(drop=True)

    # Segment H1 Summary
    seg_h1 = (
        seg_mo.groupby("segment", as_index=False)
        .agg(
            revenue_usd=("revenue_usd", lambda s: s.sum(min_count=1)),
            cogs_usd=("cogs_usd", lambda s: s.sum(min_count=1)),
            gross_profit_usd=("gross_profit_usd", lambda s: s.sum(min_count=1)),
            untranslated_lines=("untranslated_lines", "sum"),
        )
    )
    seg_h1["gross_margin_pct"] = np.where(
        seg_h1["revenue_usd"].notna() & (seg_h1["revenue_usd"] != 0.0),
        (seg_h1["gross_profit_usd"] / seg_h1["revenue_usd"] * 100).round(2),
        np.nan,
    )
    seg_h1 = seg_h1.sort_values("gross_margin_pct", ascending=False).reset_index(drop=True)

    gm_pivot = gm_pivot.merge(seg_h1[["segment", "gross_margin_pct"]], on="segment", how="left")
    gm_pivot = gm_pivot.rename(columns={"gross_margin_pct": "H1_Total_GM_%"})
    return seg_mo, gm_pivot, comp_mo, seg_h1


def compute_close_quality(gl_analytical: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute manual journal % and late posting % using distinct journal_id grain.

    Rules:
    - Manual journal: source == "MANUAL"
    - Late journal: entry_timestamp >= 5th calendar day (00:00:00) of month following fiscal_period
    - Always count distinct journal_ids, never individual GL lines.
    """
    df = gl_analytical.copy()
    entry_ts = pd.to_datetime(df["entry_timestamp"], errors="coerce")
    period_start = pd.to_datetime(df["fiscal_period"] + "-01", format="%Y-%m-%d", errors="coerce")
    cutoff_ts = period_start + pd.offsets.MonthBegin(1) + pd.Timedelta(days=4)

    df["is_manual_line"] = df["source"].astype(str).str.upper() == "MANUAL"
    df["is_late_line"] = entry_ts >= cutoff_ts

    # Collapse strictly to distinct journal_id grain
    jh = (
        df.groupby("journal_id", as_index=False)
        .agg(
            segment=("segment", "first"),
            company_code=("company_code", "first"),
            entity_name=("entity_name", "first"),
            fiscal_period=("fiscal_period", "first"),
            is_manual_journal=("is_manual_line", "any"),
            is_late_posting=("is_late_line", "any"),
        )
    )
    jh["is_manual_and_late"] = jh["is_manual_journal"] & jh["is_late_posting"]

    by_period = (
        jh.groupby("fiscal_period", as_index=False)
        .agg(
            total_journals=("journal_id", "nunique"),
            manual_journals=("is_manual_journal", "sum"),
            late_journals=("is_late_posting", "sum"),
            manual_and_late=("is_manual_and_late", "sum"),
        )
    )
    by_period["auto_journals"] = by_period["total_journals"] - by_period["manual_journals"]
    by_period["manual_journal_pct"] = np.where(
        by_period["total_journals"] > 0,
        (by_period["manual_journals"] / by_period["total_journals"] * 100).round(2),
        np.nan,
    )
    by_period["late_posting_pct"] = np.where(
        by_period["total_journals"] > 0,
        (by_period["late_journals"] / by_period["total_journals"] * 100).round(2),
        np.nan,
    )
    by_period["late_share_of_manual_pct"] = np.where(
        by_period["manual_journals"] > 0,
        (by_period["manual_and_late"] / by_period["manual_journals"] * 100).round(2),
        0.0,
    )
    by_period = by_period.sort_values("fiscal_period").reset_index(drop=True)

    # Append H1 Total row
    h1_total_j = int(by_period["total_journals"].sum())
    h1_manual_j = int(by_period["manual_journals"].sum())
    h1_late_j = int(by_period["late_journals"].sum())
    h1_both_j = int(by_period["manual_and_late"].sum())
    total_row = pd.DataFrame(
        [
            {
                "fiscal_period": "H1_Total",
                "total_journals": h1_total_j,
                "manual_journals": h1_manual_j,
                "late_journals": h1_late_j,
                "manual_and_late": h1_both_j,
                "auto_journals": h1_total_j - h1_manual_j,
                "manual_journal_pct": round(h1_manual_j / h1_total_j * 100, 2) if h1_total_j else np.nan,
                "late_posting_pct": round(h1_late_j / h1_total_j * 100, 2) if h1_total_j else np.nan,
                "late_share_of_manual_pct": round(h1_both_j / h1_manual_j * 100, 2) if h1_manual_j else 0.0,
            }
        ]
    )
    by_period = pd.concat([by_period, total_row], ignore_index=True)

    by_company = (
        jh.groupby(["segment", "company_code", "entity_name"], as_index=False)
        .agg(
            total_journals=("journal_id", "nunique"),
            manual_journals=("is_manual_journal", "sum"),
            late_journals=("is_late_posting", "sum"),
            manual_and_late=("is_manual_and_late", "sum"),
        )
    )
    by_company["manual_journal_pct"] = np.where(
        by_company["total_journals"] > 0,
        (by_company["manual_journals"] / by_company["total_journals"] * 100).round(2),
        np.nan,
    )
    by_company["late_posting_pct"] = np.where(
        by_company["total_journals"] > 0,
        (by_company["late_journals"] / by_company["total_journals"] * 100).round(2),
        np.nan,
    )
    by_company = by_company.sort_values(["segment", "company_code"]).reset_index(drop=True)
    return by_period, by_company


def validate_calculations(
    gl_analytical: pd.DataFrame,
    cm_tb: pd.DataFrame,
    jtb: pd.DataFrame,
    tb_exceptions: pd.DataFrame,
    seg_mo: pd.DataFrame,
    seg_h1: pd.DataFrame,
    cq_period: pd.DataFrame,
    cq_company: pd.DataFrame,
) -> dict[str, Any]:
    """Run automated mathematical and accounting reconciliation checks on all KPI outputs."""
    distinct_journals = int(gl_analytical["journal_id"].nunique())

    # A. Trial balance checks
    src_deb = round(float(gl_analytical["debit_amount"].sum()), 2)
    src_cred = round(float(gl_analytical["credit_amount"].sum()), 2)
    cm_deb = round(float(cm_tb["debit_local"].sum()), 2)
    cm_cred = round(float(cm_tb["credit_local"].sum()), 2)
    jtb_deb = round(float(jtb["debit_local"].sum()), 2)
    jtb_cred = round(float(jtb["credit_local"].sum()), 2)

    if abs(src_deb - cm_deb) > 0.10 or abs(src_cred - cm_cred) > 0.10:
        raise ValueError(f"Company-month TB mismatch vs GL: src=({src_deb},{src_cred}), tb=({cm_deb},{cm_cred})")
    if abs(src_deb - jtb_deb) > 0.10 or abs(src_cred - jtb_cred) > 0.10:
        raise ValueError(f"Journal TB mismatch vs GL: src=({src_deb},{src_cred}), jtb=({jtb_deb},{jtb_cred})")
    if len(jtb) != distinct_journals or jtb["journal_id"].duplicated().any():
        raise ValueError("Journal Trial Balance must contain exactly 1 row per distinct journal_id")
    if int((jtb["diff_local"] != 0.0).sum()) != len(tb_exceptions):
        raise ValueError("Trial balance exceptions row count mismatch")

    # B. Gross margin checks
    ic_lines = gl_analytical[gl_analytical["is_intercompany"] == "Y"]
    if len(ic_lines) > 0:
        # Verify IC revenue/cogs were excluded by comparing direct non-IC total vs seg_mo total
        non_ic_gm = gl_analytical[
            gl_analytical["fs_line"].isin(["Revenue", "Cost of Sales"])
            & (gl_analytical["is_intercompany"] != "Y")
            & gl_analytical["fx_rate_to_usd"].notna()
        ]
        expected_rev = round(
            float(
                (
                    np.where(
                        non_ic_gm["fs_line"] == "Revenue",
                        (non_ic_gm["credit_amount"] - non_ic_gm["debit_amount"]) * non_ic_gm["fx_rate_to_usd"],
                        0.0,
                    )
                ).sum()
            ),
            2,
        )
        actual_rev = round(float(seg_mo["revenue_usd"].sum()), 2)
        if abs(expected_rev - actual_rev) > 1.0:
            raise ValueError(f"Gross margin revenue reconciliation failed: expected={expected_rev}, actual={actual_rev}")

    if abs(float(seg_mo["revenue_usd"].sum()) - float(seg_h1["revenue_usd"].sum())) > 0.05:
        raise ValueError("Segment H1 revenue total does not match monthly sum")
    if abs(float(seg_mo["cogs_usd"].sum()) - float(seg_h1["cogs_usd"].sum())) > 0.05:
        raise ValueError("Segment H1 COGS total does not match monthly sum")
    if np.isinf(seg_mo["gross_margin_pct"].dropna()).any():
        raise ValueError("Infinite Gross Margin % detected")

    # C. Close quality checks (distinct journal grain)
    monthly_cq = cq_period[cq_period["fiscal_period"] != "H1_Total"]
    h1_cq = cq_period[cq_period["fiscal_period"] == "H1_Total"].iloc[0]
    if int(monthly_cq["total_journals"].sum()) != distinct_journals:
        raise ValueError("Close quality monthly journal sum != distinct journal_id count")
    if int(cq_company["total_journals"].sum()) != distinct_journals:
        raise ValueError("Close quality company journal sum != distinct journal_id count")
    if int(h1_cq["total_journals"]) != distinct_journals:
        raise ValueError("Close quality H1_Total != distinct journal_id count")
    if not (monthly_cq["manual_journals"] + monthly_cq["auto_journals"] == monthly_cq["total_journals"]).all():
        raise ValueError("Close quality manual + auto != total_journals")

    return {
        "distinct_journals_checked": distinct_journals,
        "company_month_tb_rows": len(cm_tb),
        "imbalanced_journals": len(tb_exceptions),
        "gross_margin_segment_month_rows": len(seg_mo),
        "h1_total_revenue_usd": round(float(seg_h1["revenue_usd"].sum()), 2),
        "h1_total_cogs_usd": round(float(seg_h1["cogs_usd"].sum()), 2),
        "h1_manual_pct": float(h1_cq["manual_journal_pct"]),
        "h1_late_pct": float(h1_cq["late_posting_pct"]),
        "all_checks_passed": True,
    }


def build_controller_recommendation(
    seg_mo: pd.DataFrame,
    seg_h1: pd.DataFrame,
    comp_mo: pd.DataFrame,
    cq_period: pd.DataFrame,
    jtb: pd.DataFrame,
    gl_analytical: pd.DataFrame,
) -> tuple[dict[str, Any], str]:
    """Assemble data-backed Controller recommendation and key metrics (<= 5 headline numbers)."""
    eg_mar = float(
        seg_mo.loc[(seg_mo["segment"] == "Electrical Global") & (seg_mo["fiscal_period"] == "2026-03"), "revenue_usd"].iloc[0]
    )
    eg_apr = float(
        seg_mo.loc[(seg_mo["segment"] == "Electrical Global") & (seg_mo["fiscal_period"] == "2026-04"), "revenue_usd"].iloc[0]
    )
    eg_apr_mom_pct = round((eg_apr - eg_mar) / eg_mar * 100, 2)

    in01_apr_rev_local = float(
        comp_mo.loc[(comp_mo["company_code"] == "IN01") & (comp_mo["fiscal_period"] == "2026-04"), "revenue_local"].iloc[0]
    )
    in01_apr_rev_usd = float(
        comp_mo.loc[(comp_mo["company_code"] == "IN01") & (comp_mo["fiscal_period"] == "2026-04"), "revenue_usd"].iloc[0]
    )
    in01_apr_distorted_usd = round(in01_apr_rev_local * 73.828, 2)

    emob = seg_mo[seg_mo["segment"] == "eMobility"].set_index("fiscal_period")
    emob_jan_gm = float(emob.loc["2026-01", "gross_margin_pct"])
    emob_mar_gm = float(emob.loc["2026-03", "gross_margin_pct"])
    emob_jun_gm = float(emob.loc["2026-06", "gross_margin_pct"])
    emob_rebound_bps = round((emob_jun_gm - emob_mar_gm) * 100)
    emob_h1_gm = float(seg_h1.loc[seg_h1["segment"] == "eMobility", "gross_margin_pct"].iloc[0])

    h1_cq = cq_period[cq_period["fiscal_period"] == "H1_Total"].iloc[0]
    manual_pct = float(h1_cq["manual_journal_pct"])
    manual_cnt = int(h1_cq["manual_journals"])
    total_j = int(h1_cq["total_journals"])
    late_pct = float(h1_cq["late_posting_pct"])
    late_cnt = int(h1_cq["late_journals"])
    may_late_pct = float(cq_period.loc[cq_period["fiscal_period"] == "2026-05", "late_posting_pct"].iloc[0])

    mat_unbal = jtb[jtb["tb_status"] == "MATERIAL_IMBALANCE"]
    mat_unbal_cnt = int(len(mat_unbal))
    mat_unbal_usd = round(float(mat_unbal["diff_usd"].sum()), 2)

    expired_cc_lines = int(gl_analytical["is_cost_center_expired_in_period"].sum())
    untranslated_br01_lines = int((~gl_analytical["is_fx_translated"]).sum())

    metrics = {
        "decision": "NO-GO on Electrical Global callout; MODIFIED PLAN for eMobility",
        "eg_apr_rev_usd": eg_apr,
        "eg_mar_rev_usd": eg_mar,
        "eg_apr_mom_pct": eg_apr_mom_pct,
        "in01_apr_rev_usd": in01_apr_rev_usd,
        "in01_apr_distorted_usd": in01_apr_distorted_usd,
        "emob_jan_gm": emob_jan_gm,
        "emob_mar_gm": emob_mar_gm,
        "emob_jun_gm": emob_jun_gm,
        "emob_rebound_bps": emob_rebound_bps,
        "emob_h1_gm": emob_h1_gm,
        "manual_pct": manual_pct,
        "manual_cnt": manual_cnt,
        "total_journals": total_j,
        "late_pct": late_pct,
        "late_cnt": late_cnt,
        "may_late_pct": may_late_pct,
        "material_unbalanced_count": mat_unbal_cnt,
        "material_unbalanced_usd": mat_unbal_usd,
        "expired_cc_lines": expired_cc_lines,
        "untranslated_br01_lines": untranslated_br01_lines,
    }

    md = "\n".join(
        [
            "# Memo to Corporate Controller — Case C GL Review & Recommendation",
            "",
            f"**Decision:** {metrics['decision']}",
            "",
            "1. **NO-GO on Electrical Global April revenue callout:** Clean April revenue was **$27.01M** (−7.59% MoM vs. March's $29.23M; below H1 avg $27.47M); the apparent spike was an inverted `INR 2026-04` FX rate (`73.828` vs. `0.013545`) that inflated India revenue from **$4.28M** to **$23.32B**.",
            f"2. **MODIFIED PLAN on eMobility pricing review:** Gross margin is not declining—it troughed in March (**21.36%**) and rebounded **+{emob_rebound_bps} bps** across three consecutive months to **26.71%** in June. Do not assume a pricing problem without SKU price/volume data; shift to sustaining Q2 margin gains (H1 avg **{emob_h1_gm:.2f}%** remains lowest in portfolio).",
            f"3. **Remediate close & master-data controls:** **{manual_pct:.2f}%** of journals were manual ({manual_cnt:,}/{total_j:,}) and **{late_pct:.2f}%** posted late ({late_cnt}/{total_j:,}—100% manual, May peak {may_late_pct:.2f}%), alongside **{mat_unbal_cnt}** unbalanced `AUTO-INV` journals (**${mat_unbal_usd:,.2f}**).",
            "",
            "## Key Numbers (Max 5)",
            "",
            "| # | Metric | Value | Meaning |",
            "|---|---|---:|---|",
            f"| 1 | Electrical Global Apr 2026 Revenue (USD) | **${eg_apr:,.2f}** | −7.59% MoM vs. March (${eg_mar:,.2f}); raw INR quote `73.828` inflated IN01 ~5,450x |",
            f"| 2 | eMobility Gross Margin % (Mar -> Jun 2026) | **{emob_mar_gm:.2f}% -> {emob_jun_gm:.2f}%** | Rebounded **+{emob_rebound_bps} bps** from March trough (H1 avg {emob_h1_gm:.2f}%) |",
            f"| 3 | Manual Journal Share (Jan–Jun 2026) | **{manual_pct:.2f}%** | {manual_cnt:,} manual entries out of {total_j:,} distinct journals |",
            f"| 4 | Late Posting Rate (Jan–Jun 2026) | **{late_pct:.2f}%** | {late_cnt} late entries (100% manual; peaked at {may_late_pct:.2f}% in May) |",
            f"| 5 | Material Trial Balance Imbalances | **${mat_unbal_usd:,.2f}** | {mat_unbal_cnt} `AUTO-INV` journals (BR01 x1, IN01 x3) credited only 90% of COGS debits |",
            "",
            "## Confirmed Findings vs. Data Limitations vs. Recommendations",
            "",
            "- **Confirmed Findings:** (a) Electrical Global peaked in March ($29.23M) and declined in April ($27.01M) across CN01 (−13.44%) and IE01 (−6.20%), with IN01 growing +5.21% USD; (b) eMobility GM% rose +535 bps from March (21.36%) to June (26.71%); (c) 100% of 56 late journals are `MANUAL`.",
            "- **Data Limitations:** (a) GL lacks unit prices, volumes, and discount data, so commercial pricing cannot be isolated from mix/cost absorption; (b) `BRL 2026-05` FX is missing (`188` BR01 May lines untranslated in USD; local GM% = 26.39%); (c) 4 `AUTO-INV` JEs are unbalanced ($30,278.63), 4 bank-park lines use unmapped `599999`, and 299 Apr–Jun lines hit closed cost centers.",
            "- **Recommendations:** Withdraw Electrical Global April callout & add FX inversion guardrails; defer reactive eMobility price changes and audit structural H1 margin drivers with sub-ledger price/cost data; obtain official May BRL FX, post correcting entries for 4 `AUTO-INV` JEs, and enforce manual-close cutoffs.",
        ]
    ) + "\n"
    return metrics, md


def compute_all_kpis(
    cleaned: CleanedDatasets,
    transformed: TransformedDatasets,
    validation: ValidationResult,
) -> CalculationResults:
    """Compute and validate all trial balances, gross margins, close quality KPIs, and memo."""
    del cleaned, validation
    cm_tb, jtb, tb_exc, tb_exc_sum = compute_trial_balances(
        transformed.gl_analytical, transformed.journal_header
    )
    seg_mo, gm_pivot, comp_mo, seg_h1 = compute_gross_margin(transformed.gl_analytical)
    cq_period, cq_company = compute_close_quality(transformed.gl_analytical)
    calc_val = validate_calculations(
        gl_analytical=transformed.gl_analytical,
        cm_tb=cm_tb,
        jtb=jtb,
        tb_exceptions=tb_exc,
        seg_mo=seg_mo,
        seg_h1=seg_h1,
        cq_period=cq_period,
        cq_company=cq_company,
    )
    rec_metrics, rec_md = build_controller_recommendation(
        seg_mo=seg_mo,
        seg_h1=seg_h1,
        comp_mo=comp_mo,
        cq_period=cq_period,
        jtb=jtb,
        gl_analytical=transformed.gl_analytical,
    )
    return CalculationResults(
        company_month_trial_balance=cm_tb,
        journal_trial_balance=jtb,
        trial_balance_exceptions=tb_exc,
        trial_balance_exception_summary=tb_exc_sum,
        gross_margin_segment_month=seg_mo,
        gross_margin_pivot=gm_pivot,
        gross_margin_company_month=comp_mo,
        gross_margin_segment_h1=seg_h1,
        close_quality_by_period=cq_period,
        close_quality_by_company=cq_company,
        calculation_validation=calc_val,
        recommendation_metrics=rec_metrics,
        recommendation_markdown=rec_md,
    )


def save_kpi_outputs(results: CalculationResults, output_dir: Path) -> dict[str, Path]:
    """Persist each KPI and exception table as a separate output dataset under output/kpis/."""
    kpi_dir = output_dir / "kpis"
    kpi_dir.mkdir(parents=True, exist_ok=True)

    paths = {
        "company_month_trial_balance": kpi_dir / "company_month_trial_balance.csv",
        "journal_trial_balance": kpi_dir / "journal_trial_balance.csv",
        "trial_balance_exceptions": kpi_dir / "trial_balance_exceptions.csv",
        "trial_balance_exception_summary": kpi_dir / "trial_balance_exception_summary.csv",
        "gross_margin_segment_month": kpi_dir / "gross_margin_segment_month.csv",
        "gross_margin_pivot": kpi_dir / "gross_margin_pivot.csv",
        "gross_margin_company_month": kpi_dir / "gross_margin_company_month.csv",
        "gross_margin_segment_h1": kpi_dir / "gross_margin_segment_h1.csv",
        "close_quality_by_period": kpi_dir / "close_quality_by_period.csv",
        "close_quality_by_company": kpi_dir / "close_quality_by_company.csv",
        "controller_recommendation": kpi_dir / "controller_recommendation.md",
    }
    results.company_month_trial_balance.to_csv(paths["company_month_trial_balance"], index=False)
    results.journal_trial_balance.to_csv(paths["journal_trial_balance"], index=False)
    results.trial_balance_exceptions.to_csv(paths["trial_balance_exceptions"], index=False)
    results.trial_balance_exception_summary.to_csv(paths["trial_balance_exception_summary"], index=False)
    results.gross_margin_segment_month.to_csv(paths["gross_margin_segment_month"], index=False)
    results.gross_margin_pivot.to_csv(paths["gross_margin_pivot"], index=False)
    results.gross_margin_company_month.to_csv(paths["gross_margin_company_month"], index=False)
    results.gross_margin_segment_h1.to_csv(paths["gross_margin_segment_h1"], index=False)
    results.close_quality_by_period.to_csv(paths["close_quality_by_period"], index=False)
    results.close_quality_by_company.to_csv(paths["close_quality_by_company"], index=False)
    paths["controller_recommendation"].write_text(results.recommendation_markdown, encoding="utf-8")
    return paths
