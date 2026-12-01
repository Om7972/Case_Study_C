"""Tests for analytical transformations, non-invention rules, and end-to-end ETL execution."""

from __future__ import annotations

from pathlib import Path

from src.data_cleaning import clean_all
from src.data_loading import load_all_raw
from src.main import run_etl_pipeline
from src.transformations import build_analytical_dataset
from src.validation import validate_analytical_dataset


def test_analytical_dataset_preserves_keys_and_excludes_intercompany():
    raw = load_all_raw()
    cleaned = clean_all(raw)
    transformed = build_analytical_dataset(cleaned)

    df = transformed.gl_analytical
    jh = transformed.journal_header

    # Row and journal preservation
    assert len(df) == 11229
    assert not df.duplicated(subset=["journal_id", "line_no"]).any()
    assert len(jh) == 3929
    assert not jh["journal_id"].duplicated().any()

    # Intercompany accounts (420000, 540000) excluded from segment gross margin
    ic = df[df["is_intercompany"] == "Y"]
    assert len(ic) == 48
    assert ic["is_excluded_from_segment_gm"].all()
    assert (ic["gm_category"] == "Intercompany Excluded").all()
    assert (ic["revenue_usd"].fillna(0.0) == 0.0).all()
    assert (ic["cogs_usd"].fillna(0.0) == 0.0).all()

    # Missing BRL 2026-05 FX rate NOT invented
    brl_may = df[(df["currency"] == "BRL") & (df["fiscal_period"] == "2026-05")]
    assert len(brl_may) == 188
    assert (~brl_may["is_fx_translated"]).all()
    assert brl_may["fx_rate_to_usd"].isna().all()
    assert brl_may["signed_amount_usd"].isna().all()

    # Unmapped 599999 account NOT invented
    unmapped = df[df["gl_account"] == "599999"]
    assert len(unmapped) == 4
    assert unmapped["is_unmapped_gl_account"].all()
    assert (unmapped["fs_line"] == "UNMAPPED").all()
    assert unmapped["is_excluded_from_segment_gm"].all()

    # Validation helper passes
    stats = validate_analytical_dataset(cleaned, df, jh)
    assert stats["analytical_rows"] == 11229
    assert stats["intercompany_excluded_rows"] == 48
    assert stats["untranslated_rows"] == 188
    assert stats["unmapped_account_rows"] == 4


def test_end_to_end_pipeline_reproducible(tmp_path: Path):
    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"

    assert run_etl_pipeline(output_dir=out_a) == 0
    assert run_etl_pipeline(output_dir=out_b) == 0

    csv_a = (out_a / "gl_analytical_dataset.csv").read_text(encoding="utf-8")
    csv_b = (out_b / "gl_analytical_dataset.csv").read_text(encoding="utf-8")
    assert csv_a == csv_b
    assert (out_a / "logs" / "etl_pipeline.log").exists()
