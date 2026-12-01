"""End-to-end ETL pipeline entrypoint for Case C: General Ledger Analysis.

Run from the project root with:
    python src/main.py
"""

from __future__ import annotations

import logging
from pathlib import Path
import sys

# Ensure `src.*` imports resolve cleanly when invoked as `python src/main.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.calculations import compute_all_kpis, save_kpi_outputs
from src.data_cleaning import clean_all, save_cleaned_outputs
from src.data_loading import DEFAULT_DICT_PATH, DEFAULT_INPUT_DIR, load_all_raw
from src.excel_report import generate_excel_reports
from src.transformations import build_analytical_dataset, save_analytical_outputs
from src.validation import (
    save_validation_outputs,
    validate_analytical_dataset,
    validate_datasets,
)


def configure_logging(log_dir: Path) -> logging.Logger:
    """Configure reproducible console and file logging for the ETL pipeline."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "etl_pipeline.log"

    logger = logging.getLogger("case_c_etl")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def run_etl_pipeline(
    input_dir: Path = DEFAULT_INPUT_DIR,
    dict_path: Path = DEFAULT_DICT_PATH,
    output_dir: Path = PROJECT_ROOT / "output",
    excel_paths: list[Path] | None = None,
) -> int:
    """Execute Extract -> Clean -> Transform -> Validate -> Calculate -> Excel Report pipeline."""
    logger = configure_logging(output_dir / "logs")
    logger.info("Starting Case C ETL pipeline (input=%s, output=%s)", input_dir, output_dir)

    try:
        # 1. Extract raw CSVs & Data Dictionary
        logger.info("Step 1/6: Extracting raw CSVs and Excel data dictionary...")
        raw = load_all_raw(input_dir=input_dir, dict_path=dict_path)
        for name, count in raw.row_counts().items():
            logger.info("  Loaded %-20s : %s rows", name, f"{count:,}")

        # 2. Clean & preserve rejected/exception records
        logger.info("Step 2/6: Cleaning datasets and preserving exceptions...")
        cleaned = clean_all(raw)
        cleaned_paths = save_cleaned_outputs(cleaned, output_dir=output_dir)
        for _, row in cleaned.row_reconciliation.iterrows():
            logger.info(
                "  Reconciled %-18s : raw=%d -> clean=%d, rejected=%d, reconciled=%s",
                row["table_name"],
                row["rows_raw"],
                row["rows_clean"],
                row["rows_rejected"],
                row["reconciled"],
            )
            if not bool(row["reconciled"]):
                raise RuntimeError(f"Row reconciliation failed for table: {row['table_name']}")
        logger.info("  Saved %d cleaned/exception files under %s", len(cleaned_paths), output_dir)

        # 3. Transform into clean analytical dataset
        logger.info("Step 3/6: Building analytical dataset (star-schema joins & USD translation)...")
        transformed = build_analytical_dataset(cleaned)
        analytical_paths = save_analytical_outputs(transformed, output_dir=output_dir)
        logger.info(
            "  Analytical GL dataset : %s rows x %d columns -> %s",
            f"{len(transformed.gl_analytical):,}",
            transformed.gl_analytical.shape[1],
            analytical_paths["gl_analytical_root"],
        )
        logger.info(
            "  Journal header table  : %s unique journals -> %s",
            f"{len(transformed.journal_header):,}",
            analytical_paths["journal_header"],
        )

        # 4. Validate raw vs clean & analytical invariants
        logger.info("Step 4/6: Running validation checks and generating DQ reports...")
        validation = validate_datasets(raw, cleaned)
        save_validation_outputs(validation, output_dir=output_dir)
        analytical_stats = validate_analytical_dataset(
            cleaned=cleaned,
            gl_analytical=transformed.gl_analytical,
            journal_header=transformed.journal_header,
        )
        logger.info("  Analytical checks passed: %s", analytical_stats)

        if validation.has_blocking_clean_errors:
            raise RuntimeError(
                "Blocking clean-layer validation errors detected; check output/reports/data_quality_report.md"
            )

        # 5. Compute financial KPIs, trial balances, close quality & Controller recommendation
        logger.info("Step 5/6: Computing trial balances, gross margin %, close quality & recommendation...")
        kpis = compute_all_kpis(cleaned=cleaned, transformed=transformed, validation=validation)
        logger.info("  Calculation checks passed: %s", kpis.calculation_validation)
        kpi_paths = save_kpi_outputs(kpis, output_dir=output_dir)
        logger.info("  Saved %d KPI & recommendation files under %s", len(kpi_paths), output_dir / "kpis")

        # 6. Generate formatted Excel workbook report (output/Case_C_Results.xlsx)
        logger.info("Step 6/6: Generating styled 7-tab Excel workbook (Case_C_Results.xlsx)...")
        if excel_paths is None:
            targets = [output_dir / "Case_C_Results.xlsx"]
            if output_dir.resolve() == (PROJECT_ROOT / "output").resolve():
                targets.append(PROJECT_ROOT / "submission_yourname_case_c" / "Case_C_Results.xlsx")
        else:
            targets = excel_paths
        saved_excels = generate_excel_reports(
            cleaned=cleaned,
            validation=validation,
            kpis=kpis,
            output_paths=targets,
        )
        for p in saved_excels:
            logger.info("  Saved Excel report -> %s", p)

        flagged_count = int((validation.summary_df["status"] == "FLAGGED").sum())
        logger.info(
            "End-to-end pipeline completed successfully (0 blocking errors, %d flagged DQ items documented).",
            flagged_count,
        )
        return 0

    except Exception:
        logger.exception("ETL pipeline failed due to an unhandled exception.")
        return 1


if __name__ == "__main__":
    sys.exit(run_etl_pipeline())
