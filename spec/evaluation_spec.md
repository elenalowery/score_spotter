# ScoreSpotter: Implementation Spec

Spec of the application as it is implemented (app version 1.0.0, `config.APP_VERSION`).

Every statement here comes from the source code. Where a function, setting or file decides the behaviour, it is named,
so that the spec can be checked against the code.

---

## 1. Purpose and Scope

ScoreSpotter is a Streamlit web application that helps experts audit gymnastics Execution (E) scores. It imports scores
from CSV files, compares each judge's score with the final E score, flags scores that are far from it, finds scores that do
not fit the judge's own pattern, and checks whether a judge scores gymnasts from their own country differently.

It answers four questions:

1. How far is each judge's score from the final E score, and is that more than the allowed deviation?
2. Which scores are red-flagged?
3. Which scores are out of character for the judge (anomalies)?
4. Does a judge score own-country gymnasts differently from other gymnasts (home bias)?

It does not rank judges, does not decide anything, and does not state or imply intent or misconduct. User-visible
wording describes statistical patterns and recommends review.

Outputs are four analysis dashboards and two PDF reports (Event report, Judge report).

---

## 2. Domain Rules

| Rule | Implementation |
|---|---|
| Score range | `e_score` and `final_e_score` must be numbers from 0 to 10 (`importer._validate_schema`). The FAQ text says 1.0 to 10.0. |
| Panel size | 6 E-scores per performance by default (`config.PANEL_SIZE`). The import page also offers 4 E-scores per performance (see 4.4). |
| Final E score | Read from the file (`final_e_score`) and stored as `performances.final_e`. The application never calculates it. |
| Dropped scores | For display only. `core.scoring.dropped_per_side(n)` returns 1 for panels of 6 or fewer (highest and lowest are dropped) and 2 for larger panels. |
| Rank in panel | 1 is the highest score. Ties share the lowest rank (`rank(method="min")`, so 9.5, 9.5, 9.4 gives 1, 1, 3). Computed at import and stored in `scores.panel_rank`. |
| Tied scores count | A score that shares its value with another judge is shown as "Counted", not dropped (`fig_counting_scores`, `panel_tie`). |
| E-control | Optional extra reference score per performance, from a separate file. Switched off by default. See section 9. |

---

## 3. Architecture

```mermaid
flowchart TD
    Browser([Browser]) --> Main["main.py<br/>startup, navigation, page loader"]
    Main -->|"exec()"| Pages["app/*.py pages<br/>(flat scripts)"]
    Pages --> Shared["app/shared.py<br/>cached loaders, filters, labels"]
    Pages --> Figures["app/figures.py<br/>charts and tables"]
    Pages --> Core["core/<br/>metrics, anomalies, bias,<br/>scoring, overrides"]
    Pages --> DB["db/<br/>models, database, importer, control"]
    Core --> DB
    DB --> SQLite[("SQLite<br/>in memory, one per browser session")]
    Pages --> PDF["reports/pdf.py (ReportLab)"]
    PDF --> Figures
    CSV[/"CSV files"/] --> DB
```

| Part | Role |
|---|---|
| `main.py` | Initialises the database, auto-loads the sample data, applies the theme, builds the sidebar navigation, and `exec()`s the selected page file with `__name__ == "__main__"`. Streamlit's multipage feature is not used. |
| `config.py` | Defaults and feature flags (section 11). |
| `app/page_*.py`, `app/landing_page.py` | One flat script per page. A new page must be added to both the `pages` dict and `NAV_SECTIONS` in `main.py`. |
| `app/shared.py` | Session-scoped cached loaders, competition (gender) filter, column labels, flag colours and icons, scratchpad. |
| `app/figures.py` | Every chart and table that is used by both a page and a PDF report. |
| `app/theme.py` | CSS theme and wordmark. |
| `core/` | Calculations, kept free of UI code: `scoring.py`, `metrics.py`, `anomalies.py`, `bias.py`, `overrides.py`. |
| `db/` | `models.py`, `database.py` (engine, session, analysis run), `importer.py` (CSV validation and import), `control.py` (E-control state). |
| `reports/pdf.py` | The PDF report builders (ReportLab). |
| `data/` | Sample competitions, their E-control files, and templates. |
| `scripts/generate_sample_data.py` | Regenerates the sample CSV files in `data/`. |
| `assets/` | Images, such as the landing-page hero banner. |
| `tests/` | pytest suite. |

### 3.1 Data lifecycle

1. On startup `main.py` calls `init_db()`, then `_auto_load_sample()`, then `refresh_stale_flags()`.
2. Data is imported from CSV (section 4). Raw scores are not edited afterwards.
3. `db.database.run_analysis(db)` rebuilds `score_metrics` (`rebuild_metrics`, then `compute_anomalies`). It must run after every import and after every change of the allowed deviations.
4. Pages read a flat DataFrame from `core.metrics.load_scores_df`, which joins scores, metrics, performances, judges, gymnasts, the control score and the reviewer overrides.

### 3.2 Storage and sessions

- Inside a running Streamlit session, `db.database.current_engine()` creates a private in-memory SQLite engine (`StaticPool`, foreign keys on) and keeps it in `st.session_state`. Nothing is shared between users and nothing survives the end of the session.
- Outside Streamlit (tests, scripts) `current_engine()` returns the engine built from the `DATABASE_URL` environment variable (default `sqlite:///./judge_audit.db`, relative to the working directory). Only this engine sets WAL mode.
- `config.DATABASE_URL` is not used. `db/database.py` reads the environment variable directly.
- `st.cache_data` loaders use `ttl=60` and `scope="session"`. The pages that change data call `st.cache_data.clear()` or `cached_scores_df.clear()`.

### 3.3 Startup sample data

`_auto_load_sample()` imports `data/sample_mens_wch2025.csv` and `data/sample_womens_wch2025.csv` unless the setting `sample_autoload` is `"off"`. It reads the `competition_id` from the first data row and skips a file whose competition is already loaded. It then rebuilds metrics and anomalies. E-control sample files (`*_control.csv`) are loaded only when `config.CONTROL_ENABLED` is true. `clear_all_data()` sets `sample_autoload` to `"off"`.

Bundled sample data (generated):

| File | Competition id | Performances | E rows | Judges | Gymnasts | Apparatus |
|---|---|---|---|---|---|---|
| `sample_mens_wch2025.csv` | `MWCH2025` | 300 | 1,800 | 36 | 90 | Floor, Pommel Horse, Rings, Vault, Parallel Bars, High Bar |
| `sample_womens_wch2025.csv` | `WWCH2025` | 260 | 1,560 | 24 | 90 | Vault, Uneven Bars, Beam, Floor |

Rounds: Qualification, Team Final, All-Around, Apparatus Final. Each apparatus has its own panel of 6 judges (for example `MJ_FX_E1`), so a judge belongs to one apparatus.

---

## 4. Data Import

### 4.1 Score file (long format)

One row per judge score. Required columns (`importer.REQUIRED_COLUMNS`):

| Column | Type | Notes |
|---|---|---|
| `competition_id` | text | Code of the competition. Use `MWCH2025` or `WWCH2025` for the data to be selectable in the app (see 6.2). |
| `competition_date` | date `YYYY-MM-DD` | Must parse as a date. |
| `round` | text | |
| `apparatus` | text | |
| `performance_id` | text | Unique per routine, repeated on every row of that routine. Must not be blank. |
| `gymnast_id`, `gymnast_name`, `gymnast_country` | text | Country is an ISO-3 code. |
| `judge_id`, `judge_name`, `judge_country` | text | Country is an ISO-3 code. |
| `panel_position` | text | `E1` to `E6` (or `E1` to `E4`). |
| `score_role` | text | `E`. `E-CONTROL` and `CONTROL` are accepted (see 4.5). Case-insensitive. |
| `e_score` | decimal | 0 to 10. |
| `final_e_score` | decimal | 0 to 10. Identical on every row of a routine. |

Optional columns: `competition_name`, `notes`. Column names are trimmed and lower-cased. Unknown columns are reported and ignored. Templates are in `data/templates/`.

### 4.2 Validation rules

Row-level (`_validate_schema`): a row is rejected, with a plain-language reason, when `e_score` or `final_e_score` is missing or outside 0 to 10, the date is invalid, `performance_id` is blank, or `score_role` is not `E`/`E-CONTROL`/`CONTROL`.

Performance-level (`_validate_business_rules`): all rows of a performance are rejected when

- it does not have exactly `panel_size` E rows (only when "Require exactly N E-judges" is ticked, the default);
- its E rows have duplicate `panel_position` values;
- its E rows have different `final_e_score` values;
- a gymnast has more than one country within the competition.

An extra E-control row beyond the first is rejected. Country codes missing from the built-in ISO-3 list produce a warning, not a rejection.

### 4.3 Import behaviour (`import_csv`)

- Idempotent per file: the SHA-256 of the file is stored in `imports.sha256` (unique). Importing the same bytes again changes nothing and reports `already_imported`.
- "Abort if any rows are rejected": nothing is written when any row is rejected. Otherwise valid rows are imported and rejected rows are listed.
- Competition, gymnast and judge rows are created if their id is new. Existing rows are not updated.
- Performances are created once from the first row; scores are upserted on `(performance_id, panel_position)`.
- Ranks are computed per performance and stored with the score.
- The import writes an `imports` row (`filename`, `sha256`, `rows_ok`, `rows_rejected`). It does not write an `audit_log` row.
- Importing does not run the analysis. The user runs it next (section 10).

### 4.4 Panel size

The Manage competition data page offers a radio button for 6 or 4 E-scores per performance. It selects the sample templates, the rule text, and the `panel_size` passed to `validate_csv` and `import_csv`. Files with any other panel size are rejected (for example, a 7-judge panel with `panel_size=6`).

### 4.5 E-control rows and files

- Legacy rows with `score_role` `E-CONTROL` or `CONTROL` are stored as the performance's control score when `config.CONTROL_ENABLED` is true. When it is false, they are left out and a warning is added.
- A separate E-control file (`performance_id`, `control_score`) is imported with `import_control_csv`. It is only available when `CONTROL_ENABLED` is true (otherwise it raises `ValueError`). Rows are rejected for a blank id, a score outside 0 to 10, a `performance_id` that appears more than once in the file, or an id that is not loaded. A performance that already has a control score gets the new value.

### 4.6 Validate before import

`validate_csv` checks a file and never writes. It reports unreadable or empty files, missing columns (with a "did you mean" suggestion from `difflib`), unknown columns, row problems, warnings, counts of competitions, performances, judges and gymnasts, and whether the file was already imported.

---

## 5. Database

SQLAlchemy models in `db/models.py`:

| Table | Key fields |
|---|---|
| `users` | `id`, `name`, `email` (unique), `password_hash`, `role` (admin, reviewer, viewer), `is_active`. Defined but never populated. |
| `audit_log` | `user_id`, `action`, `detail`, `created_at`. |
| `competitions` | `competition_id`, `name`, `date` (text). |
| `gymnasts` | `gymnast_id`, `name`, `country`. |
| `judges` | `judge_id`, `name`, `country`. |
| `imports` | `import_id`, `filename`, `sha256` (unique), `imported_at`, `imported_by`, `rows_ok`, `rows_rejected`, `notes`. |
| `performances` | `performance_id`, `competition_id`, `round`, `apparatus`, `gymnast_id`, `final_e`, `competition_date`. |
| `control_scores` | `performance_id` (key), `control_score`, `import_id`. |
| `scores` | `performance_id`, `judge_id`, `panel_position`, `score_role`, `e_score`, `panel_rank`, `import_id`. Unique on `(performance_id, panel_position)`. |
| `score_metrics` (derived) | `score_id` (unique), `performance_id`, `judge_id`, `deviation`, `abs_deviation`, `flag_level`, `ctrl_deviation`, `ctrl_abs_deviation`, `ctrl_flag_level`, `is_own_country`, `rank_in_panel`, `anomaly_z`, `anomaly_flag`. |
| `anomaly_overrides` | `performance_id`, `judge_id` (unique together), `status` (none, review, strong), `note`, `reviewed_by`, `reviewed_at`. Kept separate from `score_metrics`, so it survives rebuilds. |
| `settings` | `key` (unique), `value`. Keys in use: `dev_limit_<band key>`, `sample_autoload`, `control_enabled`. |

Principles:

- Raw scores are not edited. A correction is a new import.
- `score_metrics` is derived data and can be rebuilt at any time with `run_analysis`.
- `clear_all_data` removes overrides, metrics, scores, control scores, performances, gymnasts, judges, competitions and import records. It keeps users, settings and the audit log, and turns off the sample auto-load.
- `refresh_stale_flags` runs at startup. If any stored `flag_level` is the legacy `"amber"`, it re-runs the analysis.

---

## 6. Navigation and Global Behaviour

### 6.1 Pages

| Sidebar section | Page | File | Purpose |
|---|---|---|---|
| (Home, no sidebar) | Home | `app/landing_page.py` | Hero banner. Cards to open the Men's or Women's sample competition, import your own data, or read the FAQ. |
| Analysis | Overview | `page_overview.py` | Competition overview for one apparatus (section 8.1). |
| Analysis | Details | `page_details.py` | One judge's scores (section 8.2). |
| Analysis | Anomaly Explorer | `page_anomalies.py` | Out-of-pattern scores, with reviewer decisions (section 8.3). |
| Analysis | Bias | `page_bias.py` | Home-country analysis for one judge (section 8.4). |
| Share results | Reports | `page_reports.py` | Event and Judge PDF reports (section 12). |
| Configure | Manage competition data | `page_import.py` | Clear, import, run analysis (section 10). |
| Configure | Deviations | `page_deviations.py` | Allowed deviation per score range (section 7.1). |
| Configure | E-control | `page_control.py` | E-control on/off (section 9). |
| Documentation | FAQ | `page_faq.py` | Static questions and answers. |

### 6.2 Competition selection

There are no sidebar data filters. The competition is chosen on the Home page ("Men's" or "Women's"), which stores `selected_gender` in `st.session_state`. `shared._GENDER_COMP` hard-codes the mapping to the competition ids `MWCH2025` and `WWCH2025`. `sidebar_filters(df)` keeps only the rows of the selected competition and stores the current allowed deviations in `st.session_state["deviation_limits"]`. Data with any other `competition_id` can be imported and analysed, but it is filtered out of the analysis pages and the reports.

### 6.3 Sidebar

Wordmark, "Logged in as Demo User (admin)", a Home button, one radio group per section, a **Scratchpad** (judge names the reviewer wants to look up, kept in the session, filled from the Overview page, removed with an ✕ button), and the caption `v1.0.0 · Gymnastics E-Score Analysis`.

### 6.4 Users and roles

There is no login. `main.py` sets `st.session_state["user"] = {"name": "Demo User", "role": "admin", "id": None}`. Roles are checked in the pages:

| Action | Roles allowed |
|---|---|
| Manage competition data (open the page) | admin |
| Change allowed deviations | admin |
| Save or reset reviewer decisions on anomalies | admin, reviewer |
| View all analysis pages and create reports | any |

### 6.5 Accessibility and wording

Flag colours are colour-blind safe (`FLAG_COLORS`: green `#4caf50`, red `#e53935`) and always come with an icon or text (`FLAG_ICONS`: ✅, 🔴). In PDF reports flags are printed as the words Green and Red. Column headings are mapped to plain-language labels by `COLUMN_LABELS` and `friendly()`.

---

## 7. Metrics and Calculations

### 7.1 Allowed deviation and flags

A score's deviation is `judge e_score − final_e` (signed; positive means generous). The allowed deviation depends on the final E score of the performance (not on the judge's own score, the apparatus or the round). Example: with 0.3 for 8.000 and above and 0.7 below 8.000, a final score of 8.3 allows 0.3, so a judge's score of 7.8 (deviation 0.5) is flagged. Ranges and defaults are in `config.DEVIATION_BANDS`:

| Key | Final E score | Default allowed deviation |
|---|---|---|
| `9_8` | 9.800 to 10.000 | 0.10 |
| `9_5` | 9.500 to 9.775 | 0.20 |
| `9_0` | 9.000 to 9.475 | 0.20 |
| `8_0` | 8.000 to 8.975 | 0.30 |
| `below_8` | Below 8.000 | 0.70 |

`band_key(final_e)` picks the first range whose lower bound the final score reaches (lower bounds are inclusive). A score between two listed values, for example 9.78, falls in the range below.

`flag_level(abs_dev, allowed)` returns `"green"` when `round(abs_dev, 6) <= allowed` and `"red"` otherwise. There are only two levels. The rounding removes floating-point noise (a deviation of 0.10000000000000142 counts as 0.1).

The allowed values are editable on the Deviations page (0.00 to 2.00 in steps of 0.05, admin only), stored as `dev_limit_<key>` in `settings`, and read with `core.metrics.get_deviation_limits(db)`. Code must use that function, not `DEVIATION_BANDS`, for the current values. After saving, the flags still use the old values until **Re-run analysis** is clicked, because flags are stored with each score. **Reset to defaults** saves the defaults. Saving and re-running do not write an audit log row.

### 7.2 Per-score metrics (`compute_all_metrics`)

For each E score: `deviation`, `abs_deviation`, `flag_level`, `is_own_country` (judge country equals gymnast country), and `rank_in_panel` (copied from `scores.panel_rank`). When E-control is active it also stores `ctrl_deviation` (`e_score − control_score`), its absolute value, and `ctrl_flag_level` (same allowed deviation as for the final score).

### 7.3 Per-judge statistics (`judge_stats`)

Returns `n_scores`, `mean_signed_dev`, `mean_abs_dev`, `rmse`, `std_dev` (sample standard deviation of signed deviations, shown as "Consistency"), `pct_green`, `pct_red`, `pct_highest`, `pct_lowest`, and for E-control `n_ctrl`, `mean_ctrl_dev`, `pct_within_03_ctrl` (fixed 0.3). The Details page shows `n_scores`, `mean_signed_dev`, `pct_red` and `std_dev`. See section 15 for a defect in `pct_lowest`.

### 7.4 Anomaly detection (`core/anomalies.py`)

`compute_anomalies` runs per judge and competition, using all of the judge's scores in that competition. Defaults come from `config`: review z 2.5, strong z 3.5, minimum 15 scores.

1. **Insufficient data.** A judge with fewer than 15 deviations gets `anomaly_flag = "insufficient_data"` and no z-score.
2. **Robust z-score (primary).** For each score, the baseline is the judge's other deviations. The score's own value is left out by value, so every score with an identical deviation is also left out. `z = |dev − median| / (1.4826 × MAD)`. If the MAD is 0 there is no z-score and no flag. `anomaly_z` stores this value. `z >= 3.5` is `strong`, `z >= 2.5` is `review`.
3. **Rank pattern.** Needs at least 5 ranks. If the judge is the highest on more than 40% of performances and this score is the lowest (or the reverse), the score gets `review`.
4. **E-control.** Only when control deviations exist (at least 5 for the judge). A robust z of the control deviation against the judge's control deviations (including itself) gives `review` or `strong`.
5. **Combination.** The most severe of the three flags wins (`strong` over `review`).

Isolation Forest, per-apparatus baselines and multi-competition comparison are not implemented. The anomaly parameters are not stored in settings and cannot be changed in the UI.

**Control chart** (`build_control_chart_data`, `k = 3`): the judge's deviations are sorted by `competition_date`. The centre line is the median, sigma is `1.4826 × MAD`, and the limits are the median ± 3 sigma. Points beyond the limits are red. Runs of 7 or more consecutive points on the same side of the median (`>=` the median counts as one side) are orange. The rest are blue.

### 7.5 Reviewer overrides (`core/overrides.py`)

A reviewer can replace the system status of one judge score with `none` ("Not an anomaly"), `review` or `strong`, with an optional note. `save_override` stores the decision, the note and the reviewer's name, and writes an `audit_log` row (`anomaly_override`). `reset_overrides` deletes the decisions and writes `anomaly_reset`. Overrides are applied in `load_scores_df`: `anomaly_flag` becomes the effective status and `anomaly_flag_default` keeps the system status. An override of `none` removes the anomaly from counts and charts.

### 7.6 Home-country (own-country) analysis (`core/bias.py`)

For each judge, scores are split into own-country (`is_own_country` true) and others.

| Measure | Definition |
|---|---|
| Home bias index | mean deviation (own) − mean deviation (others), against the final score. |
| Confidence interval | Bootstrap 95% CI of that difference, 2,000 resamples, fixed seed 42. Computed when both groups have at least 1 score. |
| p-value | Two-sided permutation test, 5,000 permutations, seed 42. Computed only when both groups have at least 3 scores. |
| Effect size | The index divided by the standard deviation of the combined deviations, labelled negligible (< 0.01), small (< 0.2), medium (< 0.5) or large. |
| Caution | True when the judge has fewer than 5 own-country scores (`MIN_OWN_COUNTRY_FOR_BIAS`). |
| vs E-control | The same index, CI and p-value using control deviations, filled only when E-control is active. |

`bias_assessment` turns the result into plain wording, in this order: fewer than 5 own scores gives a "treat as a hint" warning; CI lower bound above 0 gives "Assessment: Review"; CI upper bound below 0 gives "Assessment: Note" (scores own gymnasts lower); otherwise "No clear home bias". The p-value is shown only in the all-judges table.

`home_bias_all_judges` computes the table for every judge. `country_matrix` (judge country by gymnast country, mean deviation) exists but is not used by any page.

### 7.7 Judge assessment (PDF only)

`figures.judge_assessment` returns "Concern" when the judge's red rate is above 10%, otherwise "Consistent". It is printed in the Judge report. The Details page does not show it.

---

## 8. Analysis Pages

All four pages show "No analyzed data yet" and stop when nothing has been analysed. Overview, Details, Anomaly Explorer and Bias also show the competition chosen on the Home page.

### 8.1 Overview

- Header: title, competition name, and an **Apparatus** selector. Caption "E-control: off" or the coverage percentage.
- Four metric cards: Routines, Scores, Red flags (with percentage of scores), Anomalies (review or strong, after reviewer decisions).
- Read-only "Current deviation settings" panel with the allowed deviation per range.
- **Flag Counts per Judge**: stacked bar of green and red scores per judge. Under each judge's bar is a ➕ popover to add that judge to the Scratchpad.
- **Scores per Score Range**: bar chart of score counts in each range.
- **Deviation Heatmap**: gymnast (rows) by judge (columns), colour is the mean deviation on a diverging red-blue scale centred on 0. Controls: a **Round** selector (one round or "All rounds", which averages) and one checkbox per judge. A help panel explains how to read the chart. Tabs: Chart, Data Table (with CSV download).
- **Flagged Scores**: red scores only, largest absolute deviation first, with a CSV download.

### 8.2 Details (one judge)

- Header: title and a **Select Judge** selector, labelled `<Apparatus> - <Judge>`.
- Read-only deviation settings, the judge's name and country.
- Four metric cards: Scores, Mean Deviation, Red Rate, Consistency (σ).
- **Counting scores** (left) and **Deviation in Running Order** (right). The first counts Highest (dropped), Lowest (dropped) and Counted scores (for panels larger than 6, also the "dropped zone"). The second plots deviation per score with the allowed deviation drawn as a step line (± the limit of each score's range) and a rolling median (window 5, centred).
- **Judge Score vs E-control** scatter, only when E-control is active.
- **Flagged Scores** table of the judge's red scores, with a CSV download, or a message that there are none.
- **Scores per Score Range** for this judge.

### 8.3 Anomaly Explorer (one judge)

- Header: title and a **Select Judge** selector.
- An expander "How are anomalies found?" (open by default). It mentions E-control only when `CONTROL_ENABLED` is true.
- **Deviation in Running Order**: the control chart from 7.4, with a legend caption.
- **Anomaly Details**: an editable table of the judge's system-flagged scores plus any score a reviewer changed, sorted by anomaly score. Columns include Anomaly Status, System Status, Reviewer Decision, Reviewer Note, Reviewed By, countries, gymnast, apparatus, round, scores, deviation, anomaly score and a reason such as "Usually +0.18, this score -0.35; z = 3.9; ⚡ Strong anomaly". Only **View Panel**, **Reviewer Decision** and **Reviewer Note** are editable, and only for admin and reviewer roles.
- **Save changes** and **Reset all to default** buttons, and a CSV download. A note without a decision is not saved.
- Ticking **View Panel** shows every judge's score for that performance (the first ticked row), with the selected judge highlighted.

### 8.4 Bias (one judge)

- Header: title and a **Select Judge** selector. If the judge had no own-country gymnasts, the page shows an information message and stops.
- Four metric cards: Own-country scores, Avg deviation (own gymnasts), Avg deviation (other gymnasts), Home bias.
- The plain-language assessment from 7.6.
- **Own Gymnasts: Judge's Score vs Final Score**: for each own-country performance, the judge's score, the final score and the other judges' scores.
- **Own Gymnasts: Where the Judge's Score Ranked on the Panel**: bar chart of the judge's rank (highest in red), with a sentence "gave the highest score on the panel in N of M own-gymnast performances".
- **Own-Country Scores Detail** table with a CSV download.
- A toggle **Compare all judges (bias summary table)** shows the table for all judges of the competition (index, CI, p-value, effect size; E-control columns hidden when E-control is off) with a CSV download.

---

## 9. E-control (optional, off by default)

- `config.CONTROL_ENABLED` (environment variable `CONTROL_ENABLED`, default `false`) switches the feature on. When it is off, control scores cannot be imported, no control column is filled, the sample control files are not loaded, `E-CONTROL` rows are dropped at import, and the E-control page shows a disabled toggle.
- When it is on, E-control is all or nothing. `db.control.control_active(db)` is true only when the config flag is on, the setting `control_enabled` is not `"off"` (the default is on), and every loaded performance has a control score.
- The E-control page shows coverage, the toggle, and a list of performances without a score. Changing the toggle saves the setting and re-runs the analysis.
- When active, E-control adds deviation and flag columns, the anomaly check against it, the home-bias figures against it, the Judge Score vs E-control chart, and coverage in the Overview and the Event report.
- Always read the flag as `config.CONTROL_ENABLED` through the module (`import config`). Copying the name with `from config import` breaks the tests that patch it.

---

## 10. Manage Competition Data Page

Admin only. Sections, in page order:

1. **Currently loaded**: competitions, performances, judge scores, whether the data is analysed.
2. **Clear current data**: a confirmation checkbox, then **Clear all data**. Writes an `audit_log` row (`clear_data`).
3. **Import data**: panel-size selector, sample file downloads, a column guide, **Select CSV file**, the two options (require exact panel size, abort if rows are rejected), **Validate format** and **Import**. After an import: counts of rows imported and rejected, warnings, and a rejected-rows table with a CSV download. When E-control is enabled there is a second block for the E-control file.
4. **Run analysis**: calls `run_analysis` and reports the scores analysed and the anomalies found. Status messages say whether the analysis is missing or out of date.
5. **Import History**: a table of imports (id, filename, time, rows OK, rows rejected, short hash).

---

## 11. Settings and Configuration

Environment variables and constants (`config.py`):

| Name | Default | Used for |
|---|---|---|
| `APP_VERSION` | `1.0.0` | PDF footer. The sidebar caption is a literal string. |
| `DATABASE_URL` (environment variable) | `sqlite:///./judge_audit.db` | Only outside Streamlit. |
| `SECRET_KEY` (environment variable) | `change-me-in-production` | Defined and passed by Docker Compose. Not used by the code. |
| `DEVIATION_BANDS` | see 7.1 | Ranges and defaults of the allowed deviation. |
| `DEFAULT_ANOMALY_REVIEW_Z`, `DEFAULT_ANOMALY_STRONG_Z` | 2.5, 3.5 | Anomaly thresholds. |
| `DEFAULT_MIN_SCORES_FOR_ANOMALY` | 15 | Minimum scores per judge and competition. |
| `PANEL_SIZE`, `REQUIRE_FULL_PANEL` | 6, true | Import defaults. |
| `CONTROL_ENABLED` (environment variable) | false | E-control feature. |
| `MIN_OWN_COUNTRY_FOR_BIAS` | 5 | Small-sample caution. |
| `CONCERN_RED_RATE`, `REVIEW_AMBER_RATE` | 0.10, 0.20 | Not used by any code (they belonged to the removed legacy report generator). |
| `ROLE_ADMIN`, `ROLE_REVIEWER`, `ROLE_VIEWER` | strings | Defined; the pages compare against string literals. |

Stored in the database `settings` table: the five `dev_limit_*` values, `control_enabled`, `sample_autoload`.

---

## 12. PDF Reports

Built with ReportLab in `reports/pdf.py` (A4, 15 mm margins). The footer on every page reads `ScoreSpotter v<APP_VERSION> | <title> | generated <time>` plus the page number. Both reports start with a callout stating that flags do not make decisions, followed by the allowed deviation of each range.

Charts are Plotly figures converted to PNG with Kaleido, which needs Chrome or Chromium (`plotly_get_chrome`). Without it, each chart is replaced by the sentence "The chart could not be drawn in this report." and the report still builds. The Dockerfile does not install Chrome.

The Reports page uses the competition chosen on the Home page and shows the result as a download button for the PDF kept in `st.session_state["report_pdf"]`. Creating a report does not write an audit log row.

### 12.1 Event report (one apparatus)

A PDF copy of the Overview: key figures (Performances, Scores, Red, Anomalies, E-control Coverage), Scores per Score Range, Flag Counts per Judge, Deviation Heatmap (all rounds, all judges), and the table of Flagged Scores. File name `event_report_<apparatus>.pdf`.

### 12.2 Judge report (one judge)

Three numbered sections, each ending with the reviewer's optional comment box (one free-text field per section on the Reports page):

1. **Details**: key figures, the Concern/Consistent assessment (7.7), Scores per Score Range, Counting scores, Deviation in Running Order, Judge Score vs E-control (when active), Flagged Scores.
2. **Anomalies**: explanation, control chart with legend caption, Anomaly Details table including reviewer decision and note (the z value is removed from the reason text).
3. **Bias (own-country gymnasts)**: key figures, assessment, the two own-gymnast charts, and the Own-Country Scores Detail table; or a sentence if the judge had no own-country gymnasts.

File name `judge_report_<judge_id>.pdf`.

The reports do not list import ids, the date range of the data, or the settings other than the allowed deviations.

---

## 13. Technology and Deployment

| Layer | Used |
|---|---|
| UI | Streamlit (`>=1.65`, uses `st.cache_data(scope="session")`, `filter_mode`, and `width="stretch"`) |
| Charts | Plotly. Charts are interactive in the app (hover, zoom, legend toggling). PNG export is Plotly's built-in modebar. The Streamlit toolbar is set to viewer mode (`.streamlit/config.toml`). |
| Data and statistics | pandas, NumPy, SciPy (imported in `core/bias.py`, not otherwise needed) |
| Storage | SQLAlchemy 2 with SQLite |
| Reports | ReportLab and Kaleido |
| Tests | pytest |

`requirements.txt` also lists packages that no application code imports: `statsmodels`, `pandera`, `pydantic`, `scikit-learn`, `bcrypt`, `python-dotenv`. `jinja2` is needed by pandas `Styler` (`.style`).

Docker: `Dockerfile` (Python 3.12 slim, port 8501) and `docker-compose.yml` (service `judge_audit`, passes `SECRET_KEY`, restarts unless stopped). There is no volume, because data lives in each session's memory.

Hosting limits that follow from the design: no login, no HTTPS, no persistence, no backup, no per-user data. The hosted version is meant for reviewing data during a session and downloading the reports.

---

## 14. Differences From the Original Spec (original design spec v0.2)

| Topic | Original spec | Implementation |
|---|---|---|
| Flag levels | Green, amber, red with global cut-offs 0.3 and 0.5 | Green and red only. Allowed deviation depends on the final E-score range, with five editable values. |
| Reference score | Final score, plus E-control as a second reference shown wherever it exists | Final score. E-control is optional, off by default, all-or-nothing, in its own file. |
| Panel size | Exactly 6 | 6 by default, 4 selectable. Anything else is rejected. |
| Import | Optional `score_role` E-CONTROL row; user chooses abort or import valid rows | Same choice (checkbox). Control rows ignored while E-control is off. |
| Database | SQLite in WAL mode, persistent, with a PostgreSQL path | In-memory SQLite per browser session. WAL only for the script/test engine. |
| Tables | `scores`, `score_metrics` with `reference_used`, `anomaly_z` | Adds `control_scores`, `anomaly_overrides`. `score_metrics` has no `reference_used` and has explicit `ctrl_*` columns and `anomaly_flag`. |
| Settings | Thresholds, reference method, anomaly parameters | Only the five allowed deviations plus control and sample switches. Anomaly parameters are constants. |
| Users | Login (OIDC or accounts), roles, admin, reviewer, viewer | Fixed "Demo User" with role admin. Role checks exist in the pages. |
| Audit log | Imports, settings changes, report generation | Only clearing data and anomaly override/reset. |
| Filters | Sidebar filters for competition, round, apparatus, gymnast, country; judge checklist; control toggle; threshold inputs | Competition from the Home page; apparatus (Overview), round and judge checklist (heatmap), judge selector (other pages). No gymnast or country filter. Thresholds on the Deviations page. |
| Dashboards | 5 dashboards (Overview, Panel Comparison, Judge Profile, Anomaly Explorer, Home-Country) | 4 pages: Overview, Details, Anomaly Explorer, Bias. |
| Overview | KPI cards, heatmap with flag borders, stacked flag bar, flagged table | KPI cards, stacked flag bar, score-range bar, heatmap (no flag borders), flagged table. |
| Panel Comparison | Dot plot, line chart, box plot, scatter vs reference | Not implemented. The drill-down of all scores for one performance exists in the Anomaly Explorer. |
| Judge profile | Deviation order, histogram or violin, rank stacked bar, judge vs control, flagged table | Deviation order with allowed-deviation steps and rolling median, counting-scores bar, judge vs control, flagged table, score-range bar. No histogram or violin. |
| Per-judge metrics | n competitions, % amber, % dropped, % within 0.3 of control | Mean, RMSE and consistency are computed. The page shows four of them. |
| Anomalies | Five methods, including control chart runs and Isolation Forest | Robust z, rank pattern, E-control z, control chart with runs. No Isolation Forest, no per-apparatus baseline. Reviewer overrides added. |
| Home bias | Index with CI, permutation or Welch or Mann-Whitney, paired comparison, forest plot, country matrix, own-country anomaly | Index, bootstrap CI, permutation test, effect-size label, caution flag, rank chart, own-score chart, all-judges table. No paired comparison, forest plot or country matrix page. |
| Reports | One-to-two-page PDF per judge, with traffic light, home-bias CI and p-value, reviewer notes, appendix; HTML and CSV export; batch option; import ids and settings recorded | Event and Judge PDFs. Judge report has three sections with comment boxes. No HTML export, batch option, appendix, p-value, import ids or reproducibility record. |
| Data table and export | Data table and CSV/PNG export on every chart | Data table tab on the heatmap; CSV downloads on the tables. |
| Technology | WeasyPrint reports, pandera or pydantic validation | ReportLab reports, hand-written pandas validation. |
| Hosting | Docker with persistent volume, HTTPS, daily backup, login | Docker without volume, login, HTTPS or backup. |
| Sample data | Not specified | Two generated competitions loaded at start. |

---

## 15. Known Gaps and Defects

Observed in the code while writing this spec. None of them has been changed.

1. **`pct_lowest` is always 0.** In `core.metrics.judge_stats`, the lowest rank is compared with `max(ranks.max(), 7)`, which is 7 for any panel of 6 or fewer, so no score matches. The value is not shown on any page.
2. **Running order is not a real running order.** The control chart and the Details chart sort by `competition_date`. In the sample data all rows of a competition share one date, and the sort is not stable, so the x-axis order is not guaranteed to follow the start order. There is no start-order column in the file format.
3. **Audit log is incomplete.** Imports, deviation changes, E-control changes and report creation are not logged.
4. **Reports are not reproducible from their content.** They record the app version, date and allowed deviations, not the import ids or the anomaly settings.
5. **Anomaly settings are fixed.** The 2.5 and 3.5 z thresholds, the 15-score minimum, the 40% rank habit and the run length of 7 can only be changed in code.
6. **Hard-coded competitions.** Only `MWCH2025` and `WWCH2025` appear in the analysis pages and reports. If neither is loaded the pages show no data.
7. **Anomaly baseline.** The own score is excluded from its baseline by value, so scores with an identical deviation are removed together.
8. **Performance.** `compute_anomalies` queries the database for every score. This is acceptable for the sample sizes (3,360 scores) and has not been measured for large files.
9. **Unused configuration and code.** `SECRET_KEY`, `REVIEW_AMBER_RATE`, the `users` table, `core.bias.country_matrix`, and several dependencies are not used by the live application.
10. **The sidebar version caption** is a literal `v1.0.0`, not `APP_VERSION`.

---

## 16. Testing

Run from the repository root with `python3 -m pytest tests/ -v`. The default SQLite path is relative to the working directory.

| File | Covers |
|---|---|
| `test_scoring.py` | Rank computation, ties, dropped mask, rank labels, panel summary, counting scores. |
| `test_metrics.py` | Range boundaries, default limits, green/red rule, float noise, saved limits, flags after recalculation, stale yellow flags. |
| `test_anomalies.py` | Robust z-score, runs. |
| `test_bias.py` | Bootstrap CI, permutation test, result structure. |
| `test_importer.py`, `test_manage_data.py` | Validation, row-level reasons, 4 and 6 judge panels, idempotence, clear data, sample files. |
| `test_control.py` | E-control import, coverage, on/off, use in analysis, config switch. |
| `test_overrides.py` | Overrides, reset, logging. |
| `test_pdf_reports.py` | PDF output, score-range counts, text cleaning. |
| `test_session_isolation.py` | Per-session databases. |

Fixtures: `tests/conftest.py` provides a session-scoped in-memory `engine`, a `db` fixture rolled back per test, and `sample_csv_bytes`. Tests that change or clear data use their own engine. Valid panels have exactly 6 E rows. There is no linter, formatter or type checker configured.

Test results were not run as part of writing this spec.
