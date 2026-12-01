"""Read-only data loading utilities for Case C raw CSVs and data dictionary."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT_DIR = PROJECT_ROOT / "input_data"
DEFAULT_DICT_PATH = PROJECT_ROOT / "Data_Dictionary_Case_C.xlsx"

EXPECTED_SCHEMAS: dict[str, list[str]] = {
    "gl_journal_lines": [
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
    ],
    "chart_of_accounts": [
        "gl_account",
        "account_name",
        "account_type",
        "fs_line",
        "is_intercompany",
    ],
    "cost_centers": [
        "cost_center",
        "company_code",
        "function",
        "cc_owner",
        "valid_from",
        "valid_to",
        "active_flag",
    ],
    "company_codes": [
        "company_code",
        "entity_name",
        "country",
        "local_currency",
        "segment",
        "region",
        "source_erp",
    ],
    "fx_rates": [
        "rate_month",
        "from_currency",
        "to_currency",
        "avg_rate",
    ],
}


@dataclass(frozen=True)
class RawDatasets:
    """Container holding raw unmodified DataFrames loaded strictly as strings."""

    gl_journal_lines: pd.DataFrame
    chart_of_accounts: pd.DataFrame
    cost_centers: pd.DataFrame
    company_codes: pd.DataFrame
    fx_rates: pd.DataFrame
    data_dictionary: pd.DataFrame

    def row_counts(self) -> dict[str, int]:
        """Return raw row counts for every loaded table."""
        return {
            "gl_journal_lines": len(self.gl_journal_lines),
            "chart_of_accounts": len(self.chart_of_accounts),
            "cost_centers": len(self.cost_centers),
            "company_codes": len(self.company_codes),
            "fx_rates": len(self.fx_rates),
            "data_dictionary": len(self.data_dictionary),
        }


def load_csv_raw(csv_path: Path, expected_columns: list[str] | None = None) -> pd.DataFrame:
    """Load a CSV file preserving raw string representations without type coercion."""
    if not csv_path.exists():
        raise FileNotFoundError(f"Required input CSV not found: {csv_path}")

    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    if expected_columns is not None and list(df.columns) != expected_columns:
        raise ValueError(
            f"Schema mismatch in {csv_path.name}: expected {expected_columns}, got {list(df.columns)}"
        )
    return df


def load_data_dictionary(dict_path: Path = DEFAULT_DICT_PATH) -> pd.DataFrame:
    """Parse Data_Dictionary_Case_C.xlsx without external Excel dependencies."""
    if not dict_path.exists():
        raise FileNotFoundError(f"Data dictionary not found: {dict_path}")

    ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns = {"s": ns_main}

    with zipfile.ZipFile(dict_path) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sst_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sst_root.findall("s:si", ns):
                parts = [t.text or "" for t in si.iter(f"{{{ns_main}}}t")]
                shared_strings.append("".join(parts))

        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {el.attrib["Id"]: el.attrib["Target"] for el in rels_root}

        first_sheet = wb_root.find(".//s:sheet", ns)
        if first_sheet is None:
            raise ValueError(f"No sheets found in {dict_path}")

        rid = first_sheet.attrib[
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        ]
        target = rel_map[rid].lstrip("/")
        if not target.startswith("xl/"):
            target = f"xl/{target}"

        sheet_root = ET.fromstring(zf.read(target))
        rows: list[list[str]] = []
        for row_el in sheet_root.findall(".//s:row", ns):
            row_vals: list[str] = []
            for cell in row_el.findall("s:c", ns):
                cell_type = cell.attrib.get("t", "")
                val_el = cell.find("s:v", ns)
                is_el = cell.find("s:is", ns)
                if cell_type == "s" and val_el is not None:
                    row_vals.append(shared_strings[int(val_el.text or "0")])
                elif cell_type == "inlineStr" and is_el is not None:
                    parts = [t.text or "" for t in is_el.iter(f"{{{ns_main}}}t")]
                    row_vals.append("".join(parts))
                elif val_el is not None and val_el.text is not None:
                    row_vals.append(val_el.text)
                else:
                    row_vals.append("")
            if any(row_vals):
                rows.append(row_vals)

    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows[1:], columns=rows[0])


def load_all_raw(
    input_dir: Path = DEFAULT_INPUT_DIR,
    dict_path: Path = DEFAULT_DICT_PATH,
) -> RawDatasets:
    """Load all five raw CSV files and the Excel data dictionary read-only."""
    return RawDatasets(
        gl_journal_lines=load_csv_raw(
            input_dir / "gl_journal_lines.csv", EXPECTED_SCHEMAS["gl_journal_lines"]
        ),
        chart_of_accounts=load_csv_raw(
            input_dir / "chart_of_accounts.csv", EXPECTED_SCHEMAS["chart_of_accounts"]
        ),
        cost_centers=load_csv_raw(
            input_dir / "cost_centers.csv", EXPECTED_SCHEMAS["cost_centers"]
        ),
        company_codes=load_csv_raw(
            input_dir / "company_codes.csv", EXPECTED_SCHEMAS["company_codes"]
        ),
        fx_rates=load_csv_raw(input_dir / "fx_rates.csv", EXPECTED_SCHEMAS["fx_rates"]),
        data_dictionary=load_data_dictionary(dict_path),
    )
