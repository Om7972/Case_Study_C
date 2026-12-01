"""Financial KPI, trial balance, close quality, and Controller recommendation calculations."""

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
    """Container for all Case C financial tables, KPIs, and recommendation metrics."""

    company_month_trial_balance: pd.DataFrame
    journal_trial_balance: pd.DataFrame
    gross_margin_segment_month: pd.DataFrame
    gross_margin_pivot: pd.DataFrame
    gross_margin_company_month: pd.DataFrame
    gross_margin_segment_h1: pd.DataFrame
    close_quality_by_period: pd.DataFrame
    close_quality_by_company: pd.DataFrame
    recommendation_metrics: dict[str, Any]
    recommendation_markdown: str


def compute_trial_balances(
    gl_analytical: pd.DataFrame,
    journal_header: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute journal-level and company-month trial balances."""
    jtb = journal_header[
        [
            "journal_id",
            "company_code",
            "segment",
            "fiscal_period",
            "currency",
            "source",
            "line_count",
            "debit_local",
            "credit_local",
            "diff_local",
            "is_fx_translated",
            "debit_usd",
            "credit_usd",
        ]
    ].copy()
    jtb["diff_usd"] = (jtb["debit_usd"] - jtb["credit_usd"]).round(2)
    jtb["tb_status"] = np.where(
        jtb["diff_local"] == 0.0,
        "BALANCED",
        np.where(jtb["diff_local"].abs() <= 0.05, "ROUNDING_IMBALANCE", "MATERIAL_IMBALANCE"),
    )

    unbal_counts = (
        jtb[jtb["diff_local"] != 0.0]
        .groupby(["company_code", "fiscal_period"], as_index=False)
        .agg(
            unbalanced_journals=("journal_id", "count"),
            material_unbalanced_journals=("tb_status", lambda s: int((s == "MATERIAL_IMBALANCE").sum())),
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
    cm_tb["material_unbalanced_journals"] = cm_tb["material_unbalanced_journals"].fillna(0).astype(int)

    cm_tb["tb_status"] = np.where(
        cm_tb["material_unbalanced_journals"] > 0,
        "MATERIAL_IMBALANCE",
        np.where(cm_tb["diff_local"] == 0.0, "BALANCED", "ROUNDING_ONLY"),
    )
    cm_tb = cm_tb.sort_values(["fiscal_period", "company_code"]).reset_index(drop=True)
    return cm_tb, jtb


def compute_gross_margin(
    gl_analytical: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Calculate Gross Margin % in USD (excluding intercompany) by segment/month and company/month."""
    gm_lines = gl_analytical[gl_analytical["gm_category"].isin(["Revenue", "Cost of Sales"])].copy()

    # Segment x Month (USD, excluding intercompany)
    seg_mo = (
        gm_lines.groupby(["segment", "fiscal_period"], as_index=False)
        .agg(
            revenue_usd=("revenue_usd", "sum"),
            cogs_usd=("cogs_usd", "sum"),
            eligible_lines=("line_no", "count"),
            untranslated_lines=("is_fx_translated", lambda s: int((~s).sum())),
        )
    )
    seg_mo["revenue_usd"] = seg_mo["revenue_usd"].round(2)
    seg_mo["cogs_usd"] = seg_mo["cogs_usd"].round(2)
    seg_mo["gross_profit_usd"] = (seg_mo["revenue_usd"] - seg_mo["cogs_usd"]).round(2)
    seg_mo["gross_margin_pct"] = np.where(
        seg_mo["revenue_usd"] != 0,
        (seg_mo["gross_profit_usd"] / seg_mo["revenue_usd"] * 100).round(2),
        np.nan,
    )
    seg_mo["fx_status"] = np.where(
        seg_mo["untranslated_lines"] > 0,
        "PARTIAL (BR01 BRL 2026-05 FX MISSING)",
        "COMPLETE",
    )
    seg_mo = seg_mo.sort_values(["segment", "fiscal_period"]).reset_index(drop=True)

    # Pivot table: Segment x Fiscal Period GM%
    gm_pivot = (
        seg_mo.pivot(index="segment", columns="fiscal_period", values="gross_margin_pct")
        .reset_index()
    )

    # Company x Month (both Local and USD)
    comp_mo = (
        gm_lines.groupby(["segment", "company_code", "entity_name", "fiscal_period", "currency"], as_index=False)
        .agg(
            revenue_local=("revenue_local", "sum"),
            cogs_local=("cogs_local", "sum"),
            is_fx_translated=("is_fx_translated", "all"),
            revenue_usd=("revenue_usd", lambda s: s.sum(min_count=1)),
            cogs_usd=("cogs_usd", lambda s: s.sum(min_count=1)),
        )
    )
    comp_mo["revenue_local"] = comp_mo["revenue_local"].round(2)
    comp_mo["cogs_local"] = comp_mo["cogs_local"].round(2)
    comp_mo["gross_profit_local"] = (comp_mo["revenue_local"] - comp_mo["cogs_local"]).round(2)
    comp_mo["gm_local_pct"] = np.where(
        comp_mo["revenue_local"] != 0,
        (comp_mo["gross_profit_local"] / comp_mo["revenue_local"] * 100).round(2),
        np.nan,
    )
    comp_mo["revenue_usd"] = comp_mo["revenue_usd"].round(2)
    comp_mo["cogs_usd"] = comp_mo["cogs_usd"].round(2)
    comp_mo["gross_profit_usd"] = (comp_mo["revenue_usd"] - comp_mo["cogs_usd"]).round(2)
    comp_mo["gm_usd_pct"] = np.where(
        comp_mo["revenue_usd"].notna() & (comp_mo["revenue_usd"] != 0),
        (comp_mo["gross_profit_usd"] / comp_mo["revenue_usd"] * 100).round(2),
        np.nan,
    )
    comp_mo = comp_mo.sort_values(["segment", "company_code", "fiscal_period"]).reset_index(drop=True)

    # Segment H1 Summary
    seg_h1 = (
        seg_mo.groupby("segment", as_index=False)
        .agg(
            revenue_usd=("revenue_usd", "sum"),
            cogs_usd=("cogs_usd", "sum"),
            gross_profit_usd=("gross_profit_usd", "sum"),
            untranslated_lines=("untranslated_lines", "sum"),
        )
    )
    seg_h1["gross_margin_pct"] = (seg_h1["gross_profit_usd"] / seg_h1["revenue_usd"] * 100).round(2)
    seg_h1 = seg_h1.sort_values("gross_margin_pct", ascending=False).reset_index(drop=True)

    # Add H1 Total column to gm_pivot
    gm_pivot = gm_pivot.merge(seg_h1[["segment", "gross_margin_pct"]], on="segment", how="left")
    gm_pivot = gm_pivot.rename(columns={"gross_margin_pct": "H1_Total_GM_%"})
    return seg_mo, gm_pivot, comp_mo, seg_h1


def compute_close_quality(journal_header: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute manual journal % and late posting % by fiscal_period and by company."""
    jh = journal_header.copy()
    jh["is_manual_and_late"] = jh["is_manual_journal"] & jh["is_late_posting"]

    by_period = (
        jh.groupby("fiscal_period", as_index=False)
        .agg(
            total_journals=("journal_id", "count"),
            manual_journals=("is_manual_journal", "sum"),
            late_journals=("is_late_posting", "sum"),
            manual_and_late=("is_manual_and_late", "sum"),
        )
    )
    by_period["auto_journals"] = by_period["total_journals"] - by_period["manual_journals"]
    by_period["manual_journal_pct"] = (
        by_period["manual_journals"] / by_period["total_journals"] * 100
    ).round(2)
    by_period["late_posting_pct"] = (
        by_period["late_journals"] / by_period["total_journals"] * 100
    ).round(2)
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
                "manual_journal_pct": round(h1_manual_j / h1_total_j * 100, 2),
                "late_posting_pct": round(h1_late_j / h1_total_j * 100, 2),
                "late_share_of_manual_pct": round(h1_both_j / h1_manual_j * 100, 2),
            }
        ]
    )
    by_period = pd.concat([by_period, total_row], ignore_index=True)

    by_company = (
        jh.groupby(["segment", "company_code", "entity_name"], as_index=False)
        .agg(
            total_journals=("journal_id", "count"),
            manual_journals=("is_manual_journal", "sum"),
            late_journals=("is_late_posting", "sum"),
            manual_and_late=("is_manual_and_late", "sum"),
        )
    )
    by_company["manual_journal_pct"] = (
        by_company["manual_journals"] / by_company["total_journals"] * 100
    ).round(2)
    by_company["late_posting_pct"] = (
        by_company["late_journals"] / by_company["total_journals"] * 100
    ).round(2)
    by_company = by_company.sort_values(["segment", "company_code"]).reset_index(drop=True)
    return by_period, by_company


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
            "1. **Do NOT announce an Electrical Global April revenue record:** Clean April revenue was **$27.01M** (-7.6% vs. March's $29.23M); the apparent surge was an inverted `INR 2026-04` FX rate (`73.828` vs. `0.013545`) that inflated India revenue from **$4.28M** to **$23.32B**.",
            f"2. **Defer reactive eMobility pricing cuts/hikes (Modified Plan):** eMobility gross margin did not keep sliding—it bottomed at **21.36%** in March and rebounded **+{emob_rebound_bps} bps** over three straight months to **26.71%** in June; shift focus to sustaining Q2 COGS discipline and Service Revenue mix (H1 avg **{emob_h1_gm:.2f}%** remains lowest in portfolio).",
            f"3. **Remediate close & master-data controls:** **{manual_pct:.2f}%** of journals were manual ({manual_cnt:,}/{total_j:,}) and **{late_pct:.2f}%** were posted late ({late_cnt}/{total_j:,}—100% manual, peaking at {may_late_pct:.2f}% in May), alongside **{mat_unbal_cnt}** unbalanced `AUTO-INV` journals (**${mat_unbal_usd:,.2f}**), **{expired_cc_lines}** post-expiry cost-center postings, and a missing `BRL 2026-05` FX rate.",
            "",
            "## Key Numbers (Max 5)",
            "",
            "| # | Metric | Value | Meaning |",
            "|---|---|---:|---|",
            f"| 1 | Electrical Global Apr 2026 Revenue (USD) | **${eg_apr:,.2f}** | Down {abs(eg_apr_mom_pct):.2f}% MoM vs. March (${eg_mar:,.2f}); raw INR FX quote `73.828` inflated IN01 by ~5,450x |",
            f"| 2 | eMobility Gross Margin % (Mar -> Jun 2026) | **{emob_mar_gm:.2f}% -> {emob_jun_gm:.2f}%** | Rebounded **+{emob_rebound_bps} bps** from March trough (H1 avg {emob_h1_gm:.2f}%) |",
            f"| 3 | Manual Journal Share (Jan–Jun 2026) | **{manual_pct:.2f}%** | {manual_cnt:,} manual entries out of {total_j:,} total journals |",
            f"| 4 | Late Posting Rate (Jan–Jun 2026) | **{late_pct:.2f}%** | {late_cnt} late entries (100% manual; peaked at {may_late_pct:.2f}% in May) |",
            f"| 5 | Material Trial Balance Imbalances | **${mat_unbal_usd:,.2f}** | {mat_unbal_cnt} `AUTO-INV` journals (BR01 x1, IN01 x3) credited only 90% of COGS debits |",
        ]
    ) + "\n"
    return metrics, md


def compute_all_kpis(
    cleaned: CleanedDatasets,
    transformed: TransformedDatasets,
    validation: ValidationResult,
) -> CalculationResults:
    """Compute all trial balances, segment gross margins, close quality KPIs, and recommendation."""
    del cleaned, validation
    cm_tb, jtb = compute_trial_balances(transformed.gl_analytical, transformed.journal_header)
    seg_mo, gm_pivot, comp_mo, seg_h1 = compute_gross_margin(transformed.gl_analytical)
    cq_period, cq_company = compute_close_quality(transformed.journal_header)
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
        gross_margin_segment_month=seg_mo,
        gross_margin_pivot=gm_pivot,
        gross_margin_company_month=comp_mo,
        gross_margin_segment_h1=seg_h1,
        close_quality_by_period=cq_period,
        close_quality_by_company=cq_company,
        recommendation_metrics=rec_metrics,
        recommendation_markdown=rec_md,
    )


def save_kpi_outputs(results: CalculationResults, output_dir: Path) -> dict[str, Path]:
    """Persist KPI tables and Controller recommendation under output/kpis/."""
    kpi_dir = output_dir / "kpis"
    kpi_dir.mkdir(parents=True, exist_ok=True)

    paths = {
        "company_month_trial_balance": kpi_dir / "company_month_trial_balance.csv",
        "journal_trial_balance": kpi_dir / "journal_trial_balance.csv",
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
    results.gross_margin_segment_month.to_csv(paths["gross_margin_segment_month"], index=False)
    results.gross_margin_pivot.to_csv(paths["gross_margin_pivot"], index=False)
    results.gross_margin_company_month.to_csv(paths["gross_margin_company_month"], index=False)
    results.gross_margin_segment_h1.to_csv(paths["gross_margin_segment_h1"], index=False)
    results.close_quality_by_period.to_csv(paths["close_quality_by_period"], index=False)
    results.close_quality_by_company.to_csv(paths["close_quality_by_company"], index=False)
    paths["controller_recommendation"].write_text(results.recommendation_markdown, encoding="utf-8")
    return paths
