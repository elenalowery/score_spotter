# AGENTS.md

This file provides guidance to agents when working with code in this repository.

ScoreSpotter is a Streamlit app for auditing gymnastics E-scores. `spec/evaluation_spec.md` is the product spec. Run every command from the repository root.

## Commands
- Run: `streamlit run main.py` (http://localhost:8501). Docker: `docker compose up --build`.
- Install: `pip install -r requirements.txt` (pytest is included there). The Docker image is Python 3.12; local caches show both 3.12 and 3.14.
- All tests: `python3 -m pytest tests/ -v`
- Single test: `python3 -m pytest tests/test_scoring.py::test_name -v` (or `-k "pattern"`)
- No linter, formatter or type checker is configured. Do not invent lint commands.
- PDF charts need Chrome for Kaleido (`plotly_get_chrome`). Without it, charts become text notes. The Dockerfile does not install Chrome.

## Architecture gotchas
- `main.py` is NOT Streamlit multipage. It `exec()`s the selected `app/page_*.py` file with `__name__ == "__main__"`. Pages are top-level scripts with no `main()`. A new page must be added to BOTH the `pages` dict and `NAV_SECTIONS` in `main.py`. `main.py` also puts the repository root on `sys.path`, so imports are absolute (`from db.database import ...`, `from core.metrics import ...`).
- `main.py` auto-loads `data/sample_*_wch2025.csv` at startup unless the `sample_autoload` setting is `"off"`. `clear_all_data()` sets it to off. The auto-load keys off the `competition_id` in the first CSV row.
- `score_metrics` is derived data. After any import or settings change, call `db.database.rebuild_metrics(db)` then `core.anomalies.compute_anomalies(db)`, or just `run_analysis(db)`. Raw scores are never edited.
- Inside a running Streamlit app, `db.database.get_session()` uses a private in-memory SQLite engine per browser session (`current_engine()`, stored in `st.session_state`). Nothing is shared between users or saved after the session ends. Outside Streamlit (tests, scripts) it falls back to the `DATABASE_URL` engine (default `sqlite:///./judge_audit.db`, relative to the cwd; `config.DATABASE_URL` is NOT used). Any `st.cache_data` that reads the DB must use `scope="session"`, or one user's data leaks to another.
- Flags are two-level (green/red), with no yellow. The allowed deviation depends on the range of the performance's FINAL E score, not the judge's score. `config.DEVIATION_BANDS` defines the ranges and their defaults. Users' values live in the DB `Settings` table (`dev_limit_<band key>`), and `core.metrics.get_deviation_limits(db)` reads them. Pass the resulting dict to `flag_level` / `allowed_deviation` / figures / PDF builders. A stored `flag_level` is rebuilt by `run_analysis`, and `main.py` calls `refresh_stale_flags` at startup to clear legacy `"amber"` rows.
- The sidebar gender filter is hard-coded in `app/shared.py::_GENDER_COMP` to the competition ids `MWCH2025` and `WWCH2025`. Other competition ids are filtered out of the pages.
- E-control is off by default (`CONTROL_ENABLED=false`). Always read it as `config.CONTROL_ENABLED` (via `import config`), never `from config import CONTROL_ENABLED`. Tests monkeypatch the module attribute, and a copied name would ignore them.
- `reports/pdf.py` (ReportLab) is the report path.
- Charts and tables shared by pages and PDF reports belong in `app/figures.py`, not in the page files.

## Code style (observed)
- Python with type hints. `from __future__ import annotations` in `core/` and most of `app/`. Use `Optional[...]` or `X | None`, and `list[str]` / `tuple[float, float]` generics.
- Import order: stdlib, third-party, then local (`config`, `db`, `core`, `app`). `db/database.py` imports `core.*` lazily inside functions (e.g. `rebuild_metrics`) because `core.*` imports `db.*` at module level.
- `snake_case` functions, with a leading underscore for module-private helpers. Constants are `UPPER_CASE` in `config.py`. Module docstrings are one line.
- DB access uses `get_session()` with `try/finally: db.close()`. Functions take a `db: Session` argument. Commit inside helpers.
- DataFrame loaders in `app/shared.py` use `st.cache_data(ttl=60)`, so pages can show data up to 60s stale after an import.
- Display labels go through `COLUMN_LABELS` / `friendly()` in `app/shared.py`. Flag colours use the colorblind-safe `FLAG_COLORS` plus `FLAG_ICONS`. Never rely on colour alone.
- User-visible wording must describe statistical patterns and recommend review. Never imply intent or misconduct (see the README "Wording Policy").
- Auditable actions (import, clear, override, report) write an `AuditLog` row with the user dict from `st.session_state["user"]`.

## Testing
- `tests/conftest.py` provides a session-scoped in-memory SQLite `engine`, a `db` fixture (rolled back per test) and `sample_csv_bytes`. Tests that mutate or clear data must use their own engine, like `fresh_db` in `tests/test_manage_data.py`.
- Valid panels have exactly 6 E rows (E1 to E6) per performance (`PANEL_SIZE`). Import tests need this.
- Tests never touch `judge_audit.db`.
