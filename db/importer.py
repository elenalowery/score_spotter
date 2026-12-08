"""CSV import pipeline with validation.

Flow:
1. Read CSV into DataFrame.
2. Validate schema (columns, types, ranges).
3. Validate business rules (4 or 6 E-judges per performance, etc.).
4. Upsert rows into the database.
5. Return ImportResult with counts and a rejection log.
"""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import pandas as pd
from sqlalchemy.orm import Session

import config
from config import PANEL_SIZE, REQUIRE_FULL_PANEL
from db.models import (
    Competition, ControlScore, Gymnast, Import, Judge, Performance, Score,
)

# ISO 3-letter country codes (subset for validation warnings)
_KNOWN_ISO3 = {
    "AFG","ALB","ALG","AND","ANG","ANT","ARG","ARM","ARU","ASA","AUS","AUT","AZE",
    "BAH","BAN","BAR","BDI","BEL","BEN","BER","BHU","BIH","BIZ","BLR","BOL","BOT",
    "BRA","BRN","BRU","BUL","BUR","CAF","CAM","CAN","CAY","CGO","CHA","CHI","CHN",
    "CIV","CMR","COD","COK","COL","COM","CPV","CRC","CRO","CUB","CYP","CZE","DEN",
    "DJI","DMA","DOM","ECU","EGY","ERI","ESA","ESP","EST","ETH","FIJ","FIN","FRA",
    "FSM","GAB","GAM","GBR","GBS","GEO","GEQ","GER","GHA","GRE","GRN","GUA","GUI",
    "GUM","GUY","HAI","HKG","HON","HUN","INA","IND","IRI","IRL","IRQ","ISL","ISR",
    "ISV","ITA","IVB","JAM","JOR","JPN","KAZ","KEN","KGZ","KIR","KOR","KOS","KSA",
    "KUW","LAO","LAT","LBA","LBN","LBR","LCA","LES","LIE","LTU","LUX","MAD","MAR",
    "MAS","MAW","MDA","MDV","MEX","MGL","MKD","MLI","MLT","MNE","MON","MOZ","MRI",
    "MTN","MYA","NAM","NCA","NED","NEP","NGR","NIG","NOR","NRU","NZL","OMA","PAK",
    "PAN","PAR","PER","PHI","PLE","PLW","PNG","POL","POR","PRK","PUR","QAT","ROU",
    "RSA","RUS","RWA","SAM","SEN","SEY","SGP","SKN","SLE","SLO","SMR","SOL","SOM",
    "SRB","SRI","SSD","STP","SUD","SUI","SUR","SVK","SWE","SWZ","SYR","TAN","TGA",
    "THA","TJK","TKM","TLS","TOG","TPE","TTO","TUN","TUR","TUV","UAE","UGA","UKR",
    "URU","USA","UZB","VAN","VEN","VIE","VIN","YEM","ZAM","ZIM",
}

REQUIRED_COLUMNS = [
    "competition_id", "competition_date", "round", "apparatus",
    "performance_id", "gymnast_id", "gymnast_name", "gymnast_country",
    "judge_id", "judge_name", "judge_country", "panel_position",
    "score_role", "e_score", "final_e_score",
]

OPTIONAL_COLUMNS = ["competition_name", "notes"]


@dataclass
class RejectedRow:
    row_index: int
    row_data: dict
    reason: str


@dataclass
class ImportResult:
    import_id: Optional[int] = None
    rows_ok: int = 0
    rows_rejected: int = 0
    rejected: List[RejectedRow] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    already_imported: bool = False
    sha256: str = ""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _flag_unknown_countries(df: pd.DataFrame, warnings: list) -> None:
    for col in ("gymnast_country", "judge_country"):
        unknown = set(df[col].dropna().unique()) - _KNOWN_ISO3
        if unknown:
            warnings.append(f"Unknown ISO-3 country codes in {col}: {', '.join(sorted(unknown))}")


def _validate_schema(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[RejectedRow]]:
    """Check required columns exist and types are correct. Returns clean DataFrame."""
    rejected: List[RejectedRow] = []
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"CSV is missing required columns: {missing}")

    # Coerce types
    df = df.copy()
    df["competition_date"] = pd.to_datetime(df["competition_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    df["e_score"] = pd.to_numeric(df["e_score"], errors="coerce")
    df["final_e_score"] = pd.to_numeric(df["final_e_score"], errors="coerce")

    # Row-level checks, each with a plain-language reason
    # E-CONTROL is the name used in files; CONTROL (the older name) is also accepted.
    # Internally the control row is always called CONTROL.
    role = df["score_role"].astype(str).str.strip().str.upper().replace({"E-CONTROL": "CONTROL"})
    df["score_role"] = role
    checks = {
        "e_score must be a number between 0 and 10":
            df["e_score"].isna() | (df["e_score"] < 0) | (df["e_score"] > 10),
        "final_e_score must be a number between 0 and 10":
            df["final_e_score"].isna() | (df["final_e_score"] < 0) | (df["final_e_score"] > 10),
        "competition_date must be a valid date (YYYY-MM-DD)":
            df["competition_date"].isna(),
        "performance_id is blank":
            df["performance_id"].isna() | (df["performance_id"].astype(str).str.strip() == ""),
        "score_role must be E or E-CONTROL":
            ~role.isin(["E", "CONTROL"]),
    }
    bad_mask = pd.Series(False, index=df.index)
    for mask in checks.values():
        bad_mask |= mask
    for idx in df[bad_mask].index:
        reasons = [msg for msg, mask in checks.items() if mask[idx]]
        rejected.append(RejectedRow(
            row_index=int(idx),
            row_data=df.loc[idx].to_dict(),
            reason="; ".join(reasons),
        ))
    return df[~bad_mask].copy(), rejected


def _validate_business_rules(
    df: pd.DataFrame,
    require_full_panel: bool,
    panel_size: int = PANEL_SIZE,
) -> Tuple[pd.DataFrame, List[RejectedRow]]:
    rejected: List[RejectedRow] = []
    bad_perf_ids: set = set()

    for perf_id, grp in df.groupby("performance_id"):
        e_rows = grp[grp["score_role"].str.upper() == "E"]
        ctrl_rows = grp[grp["score_role"].str.upper() == "CONTROL"]

        # Check the full panel of E rows
        if require_full_panel and len(e_rows) != panel_size:
            reason = f"Performance {perf_id} has {len(e_rows)} E rows (expected {panel_size})"
            for idx in grp.index:
                rejected.append(RejectedRow(int(idx), grp.loc[idx].to_dict(), reason))
            bad_perf_ids.add(perf_id)
            continue

        # Distinct panel positions for E rows
        if e_rows["panel_position"].duplicated().any():
            reason = f"Performance {perf_id} has duplicate panel positions"
            for idx in grp.index:
                rejected.append(RejectedRow(int(idx), grp.loc[idx].to_dict(), reason))
            bad_perf_ids.add(perf_id)
            continue

        # At most 1 control row
        if len(ctrl_rows) > 1:
            reason = f"Performance {perf_id} has {len(ctrl_rows)} E-CONTROL rows (max 1)"
            for idx in ctrl_rows.index[1:]:
                rejected.append(RejectedRow(int(idx), grp.loc[idx].to_dict(), reason))

        # final_e_score identical within performance
        if e_rows["final_e_score"].nunique() > 1:
            reason = f"Performance {perf_id} has inconsistent final_e_score values"
            for idx in grp.index:
                rejected.append(RejectedRow(int(idx), grp.loc[idx].to_dict(), reason))
            bad_perf_ids.add(perf_id)
            continue

    # Same gymnast_id must have the same country within a competition
    g = df[df["score_role"].str.upper() == "E"]
    for comp_id, comp_grp in g.groupby("competition_id"):
        gyn_countries = comp_grp.groupby("gymnast_id")["gymnast_country"].nunique()
        conflicts = gyn_countries[gyn_countries > 1]
        if not conflicts.empty:
            for gid in conflicts.index:
                rows = comp_grp[comp_grp["gymnast_id"] == gid]
                reason = f"Gymnast {gid} has multiple countries in competition {comp_id}"
                for idx in rows.index:
                    rejected.append(RejectedRow(int(idx), rows.loc[idx].to_dict(), reason))
                    bad_perf_ids.update(rows["performance_id"].unique())

    return df[~df["performance_id"].isin(bad_perf_ids)].copy(), rejected


def _compute_ranks(df: pd.DataFrame) -> pd.DataFrame:
    """Add panel_rank column: 1=highest score, N=lowest (N = panel size), only for E rows."""
    df = df.copy()
    df["panel_rank"] = None
    e_mask = df["score_role"].str.upper() == "E"
    for perf_id, grp in df[e_mask].groupby("performance_id"):
        ranks = grp["e_score"].rank(method="min", ascending=False).astype(int)
        df.loc[ranks.index, "panel_rank"] = ranks.values
    return df


@dataclass
class ValidationReport:
    """Result of checking a CSV against the import format without writing anything."""
    error: Optional[str] = None                    # file could not be read at all
    columns_found: List[str] = field(default_factory=list)
    missing_columns: List[str] = field(default_factory=list)
    unknown_columns: List[str] = field(default_factory=list)
    suggestions: dict = field(default_factory=dict)  # missing column -> likely intended column
    total_rows: int = 0
    valid_rows: int = 0
    rejected: List[RejectedRow] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    n_competitions: int = 0
    n_performances: int = 0
    n_judges: int = 0
    n_gymnasts: int = 0
    already_imported: bool = False

    @property
    def columns_ok(self) -> bool:
        return self.error is None and not self.missing_columns

    @property
    def ready_to_import(self) -> bool:
        return self.columns_ok and self.valid_rows > 0


def validate_csv(
    file_bytes: bytes,
    require_full_panel: bool = REQUIRE_FULL_PANEL,
    db: Optional[Session] = None,
    panel_size: int = PANEL_SIZE,
) -> ValidationReport:
    """Check a CSV against the import format. Never writes to the database."""
    import difflib
    from db.models import Import as ImportModel

    rep = ValidationReport()
    if db is not None:
        rep.already_imported = (
            db.query(ImportModel).filter_by(sha256=_sha256(file_bytes)).first() is not None
        )

    try:
        df = pd.read_csv(io.BytesIO(file_bytes), dtype=str)
    except pd.errors.EmptyDataError:
        rep.error = "The file is empty."
        return rep
    except (pd.errors.ParserError, UnicodeDecodeError) as exc:
        rep.error = f"The file could not be read as a CSV file ({exc})."
        return rep

    df.columns = [str(c).strip().lower() for c in df.columns]
    rep.columns_found = list(df.columns)
    rep.total_rows = len(df)
    known = set(REQUIRED_COLUMNS) | set(OPTIONAL_COLUMNS)
    rep.missing_columns = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    rep.unknown_columns = [c for c in df.columns if c not in known]
    for col in rep.missing_columns:
        close = difflib.get_close_matches(col, rep.unknown_columns, n=1, cutoff=0.6)
        if close:
            rep.suggestions[col] = close[0]

    if rep.missing_columns:
        return rep
    if df.empty:
        rep.error = "The file has the right columns but no data rows."
        return rep

    df_clean, schema_rejects = _validate_schema(df)
    _flag_unknown_countries(df_clean, rep.warnings)
    df_valid, biz_rejects = _validate_business_rules(df_clean, require_full_panel, panel_size)
    rep.rejected = schema_rejects + biz_rejects
    rep.valid_rows = len(df_valid)
    rep.n_competitions = df_valid["competition_id"].nunique()
    rep.n_performances = df_valid["performance_id"].nunique()
    rep.n_judges = df_valid["judge_id"].nunique()
    rep.n_gymnasts = df_valid["gymnast_id"].nunique()
    return rep


def import_csv(
    file_bytes: bytes,
    filename: str,
    db: Session,
    user_id: Optional[int] = None,
    require_full_panel: bool = REQUIRE_FULL_PANEL,
    abort_on_reject: bool = False,
    panel_size: int = PANEL_SIZE,
) -> ImportResult:
    """Full import pipeline. Returns ImportResult."""
    result = ImportResult()
    result.sha256 = _sha256(file_bytes)

    # Idempotency: same file already imported?
    from db.models import Import as ImportModel
    existing = db.query(ImportModel).filter_by(sha256=result.sha256).first()
    if existing:
        result.already_imported = True
        result.import_id = existing.import_id
        return result

    # Parse CSV
    df = pd.read_csv(io.BytesIO(file_bytes), dtype=str)
    df.columns = [c.strip().lower() for c in df.columns]

    # Schema validation
    df_clean, schema_rejects = _validate_schema(df)
    result.rejected.extend(schema_rejects)

    # Country code warnings
    _flag_unknown_countries(df_clean, result.warnings)

    # Business rule validation
    df_valid, biz_rejects = _validate_business_rules(df_clean, require_full_panel, panel_size)
    result.rejected.extend(biz_rejects)

    if abort_on_reject and result.rejected:
        result.rows_rejected = len(result.rejected)
        return result

    # Add ranks
    df_valid = _compute_ranks(df_valid)

    # Record the import
    imp = ImportModel(
        filename=filename,
        sha256=result.sha256,
        imported_by=user_id,
        rows_ok=0,
        rows_rejected=len(result.rejected),
        notes=None,
    )
    db.add(imp)
    db.flush()

    rows_ok = 0

    # -----------------------------------------------------------------------
    # Pre-upsert reference entities (Competition, Gymnast, Judge) once each,
    # flushing immediately so db.get() finds them in every subsequent row.
    # -----------------------------------------------------------------------
    for _, row in df_valid.drop_duplicates(subset=["competition_id"]).iterrows():
        comp_id = str(row["competition_id"]).strip()
        if db.get(Competition, comp_id) is None:
            db.add(Competition(
                competition_id=comp_id,
                name=str(row.get("competition_name", comp_id) or comp_id).strip(),
                date=str(row["competition_date"]).strip(),
            ))
    db.flush()

    for _, row in df_valid.drop_duplicates(subset=["gymnast_id"]).iterrows():
        gyn_id = str(row["gymnast_id"]).strip()
        if db.get(Gymnast, gyn_id) is None:
            db.add(Gymnast(
                gymnast_id=gyn_id,
                name=str(row["gymnast_name"]).strip(),
                country=str(row["gymnast_country"]).strip().upper(),
            ))
    db.flush()

    for _, row in df_valid.drop_duplicates(subset=["judge_id"]).iterrows():
        judge_id = str(row["judge_id"]).strip()
        if db.get(Judge, judge_id) is None:
            db.add(Judge(
                judge_id=judge_id,
                name=str(row["judge_name"]).strip(),
                country=str(row["judge_country"]).strip().upper(),
            ))
    db.flush()

    e_rows = df_valid[df_valid["score_role"].str.upper() == "E"]
    for _, row in e_rows.drop_duplicates(subset=["performance_id"]).iterrows():
        perf_id = str(row["performance_id"]).strip()
        if db.get(Performance, perf_id) is None:
            db.add(Performance(
                performance_id=perf_id,
                competition_id=str(row["competition_id"]).strip(),
                round=str(row["round"]).strip(),
                apparatus=str(row["apparatus"]).strip(),
                gymnast_id=str(row["gymnast_id"]).strip(),
                final_e=float(row["final_e_score"]),
                competition_date=str(row["competition_date"]).strip(),
            ))
    db.flush()

    for _, row in df_valid.iterrows():
        role = str(row["score_role"]).upper()

        comp_id = str(row["competition_id"]).strip()
        gyn_id = str(row["gymnast_id"]).strip()
        judge_id = str(row["judge_id"]).strip()
        perf_id = str(row["performance_id"]).strip()
        perf = db.get(Performance, perf_id)

        # Older files carry the E-control score as a row of the performance; store it like an imported one
        if role == "CONTROL":
            if not config.CONTROL_ENABLED:
                note = "E-control rows were left out: E-control scores are switched off."
                if note not in result.warnings:
                    result.warnings.append(note)
                continue
            control = db.get(ControlScore, perf_id)
            if control is None:
                db.add(ControlScore(
                    performance_id=perf_id, control_score=float(row["e_score"]), import_id=imp.import_id,
                ))
            else:
                control.control_score = float(row["e_score"])
                control.import_id = imp.import_id
            db.flush()
            rows_ok += 1
            continue

        # Upsert Score (on performance_id + panel_position)
        existing_score = (
            db.query(Score)
            .filter_by(performance_id=perf_id, panel_position=str(row["panel_position"]).strip())
            .first()
        )
        if existing_score:
            # Update
            existing_score.e_score = float(row["e_score"])
            existing_score.panel_rank = int(row["panel_rank"]) if pd.notna(row.get("panel_rank")) else None
            existing_score.import_id = imp.import_id
        else:
            score = Score(
                performance_id=perf_id,
                judge_id=judge_id,
                panel_position=str(row["panel_position"]).strip(),
                score_role=role,
                e_score=float(row["e_score"]),
                panel_rank=int(row["panel_rank"]) if pd.notna(row.get("panel_rank")) else None,
                import_id=imp.import_id,
            )
            db.add(score)

        rows_ok += 1

    db.flush()

    imp.rows_ok = rows_ok
    imp.rows_rejected = len(result.rejected)
    db.commit()

    result.import_id = imp.import_id
    result.rows_ok = rows_ok
    result.rows_rejected = len(result.rejected)
    return result


# ---------------------------------------------------------------------------
# E-control scores: a separate file, one row per performance
# ---------------------------------------------------------------------------

CONTROL_REQUIRED_COLUMNS = ["performance_id", "control_score"]


@dataclass
class ControlValidationReport:
    """Result of checking an E-control file. Never writes to the database."""
    error: Optional[str] = None
    columns_found: List[str] = field(default_factory=list)
    missing_columns: List[str] = field(default_factory=list)
    unknown_columns: List[str] = field(default_factory=list)
    total_rows: int = 0
    valid_rows: int = 0
    rejected: List[RejectedRow] = field(default_factory=list)
    already_imported: bool = False

    @property
    def ready_to_import(self) -> bool:
        return self.error is None and not self.missing_columns and self.valid_rows > 0


@dataclass
class ControlImportResult:
    import_id: Optional[int] = None
    rows_ok: int = 0
    rows_rejected: int = 0
    rejected: List[RejectedRow] = field(default_factory=list)
    already_imported: bool = False
    sha256: str = ""


def _parse_control_csv(
    file_bytes: bytes, db: Optional[Session]
) -> Tuple[ControlValidationReport, Optional[pd.DataFrame]]:
    """Read and check an E-control file. Returns the report and the valid rows (None if unreadable)."""
    rep = ControlValidationReport()
    if db is not None:
        rep.already_imported = db.query(Import).filter_by(sha256=_sha256(file_bytes)).first() is not None

    try:
        df = pd.read_csv(io.BytesIO(file_bytes), dtype=str)
    except pd.errors.EmptyDataError:
        rep.error = "The file is empty."
        return rep, None
    except (pd.errors.ParserError, UnicodeDecodeError) as exc:
        rep.error = f"The file could not be read as a CSV file ({exc})."
        return rep, None

    df.columns = [str(c).strip().lower() for c in df.columns]
    rep.columns_found = list(df.columns)
    rep.total_rows = len(df)
    rep.missing_columns = [c for c in CONTROL_REQUIRED_COLUMNS if c not in df.columns]
    rep.unknown_columns = [c for c in df.columns if c not in CONTROL_REQUIRED_COLUMNS]
    if rep.missing_columns:
        return rep, None
    if df.empty:
        rep.error = "The file has the right columns but no data rows."
        return rep, None

    df["performance_id"] = df["performance_id"].astype(str).str.strip()
    df["control_score"] = pd.to_numeric(df["control_score"], errors="coerce")

    checks = {
        "performance_id is blank":
            df["performance_id"].isin(["", "nan"]),
        "control_score must be a number between 0 and 10":
            df["control_score"].isna() | (df["control_score"] < 0) | (df["control_score"] > 10),
        "performance_id appears more than once in the file":
            df["performance_id"].duplicated(keep=False),
    }
    if db is not None:
        known = {pid for (pid,) in db.query(Performance.performance_id).all()}
        checks["performance_id is not in the loaded data (import the scores first)"] = (
            ~df["performance_id"].isin(known)
        )

    bad_mask = pd.Series(False, index=df.index)
    for mask in checks.values():
        bad_mask |= mask
    for idx in df[bad_mask].index:
        reasons = [msg for msg, mask in checks.items() if mask[idx]]
        rep.rejected.append(RejectedRow(int(idx), df.loc[idx].to_dict(), "; ".join(reasons)))

    df_valid = df[~bad_mask].copy()
    rep.valid_rows = len(df_valid)
    return rep, df_valid


def validate_control_csv(file_bytes: bytes, db: Optional[Session] = None) -> ControlValidationReport:
    """Check an E-control file (columns performance_id, control_score). Never writes to the database."""
    rep, _ = _parse_control_csv(file_bytes, db)
    return rep


def import_control_csv(
    file_bytes: bytes,
    filename: str,
    db: Session,
    user_id: Optional[int] = None,
) -> ControlImportResult:
    """Import E-control scores. A performance that already has one gets the new value.

    Rows that fail the checks are left out; the rest are imported.
    """
    if not config.CONTROL_ENABLED:
        raise ValueError("E-control scores are switched off, so they cannot be imported.")

    result = ControlImportResult(sha256=_sha256(file_bytes))

    existing = db.query(Import).filter_by(sha256=result.sha256).first()
    if existing:
        result.already_imported = True
        result.import_id = existing.import_id
        return result

    rep, df_valid = _parse_control_csv(file_bytes, db)
    if rep.error:
        raise ValueError(rep.error)
    if rep.missing_columns:
        raise ValueError(f"CSV is missing required columns: {rep.missing_columns}")
    result.rejected = rep.rejected
    result.rows_rejected = len(rep.rejected)
    if df_valid.empty:
        return result

    imp = Import(
        filename=filename,
        sha256=result.sha256,
        imported_by=user_id,
        rows_ok=len(df_valid),
        rows_rejected=len(rep.rejected),
        notes="E-control scores",
    )
    db.add(imp)
    db.flush()

    for row in df_valid.itertuples():
        control = db.get(ControlScore, row.performance_id)
        if control is None:
            db.add(ControlScore(
                performance_id=row.performance_id, control_score=float(row.control_score), import_id=imp.import_id,
            ))
        else:
            control.control_score = float(row.control_score)
            control.import_id = imp.import_id
    db.commit()

    result.import_id = imp.import_id
    result.rows_ok = len(df_valid)
    return result
