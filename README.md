# ScoreSpotter

ScoreSpotter is an open source, interactive web application that helps experts audit Execution (E) scores at gymnastics competitions. It compares each judge's scores with the other judges' scores and with the final score. It flags scores that deserve a second look, and it produces PDF reports that support a review.

ScoreSpotter does **not** rank judges and does **not** make decisions. It gives reviewers an audit trail of the data, so that gymnastics experts, not statisticians, can decide what to do.

> The specification of the current implementation is in [`spec/evaluation_spec.md`](spec/evaluation_spec.md).

---

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [Installation](#installation)
- [Starting the application](#starting-the-application)
- [Loading your own data](#loading-your-own-data)
- [CSV format](#csv-format)
- [Metrics reference](#metrics-reference)
- [Configuration](#configuration)
- [Running the tests](#running-the-tests)
- [Wording policy](#wording-policy)
- [Further documentation](#further-documentation)

---

## Overview

### What ScoreSpotter does

- **Evaluates scores with deviation.** Deviation is a statistical measure. ScoreSpotter compares a judge's scores to the other judges' scores and to the final score. To measure consistency, it also compares the judge's scores to that judge's own scores. It also points out anomalies, which are scores where a judge's usual deviation differs from the averages.
- **Leaves the thresholds to the evaluator.** High deviation does not necessarily mean a score is incorrect or biased. It means the score should be reviewed. ScoreSpotter does not hardcode what deviation is acceptable. It provides defaults on the **Deviations** page, and the evaluator can change them.
- **Covers E scores.** ScoreSpotter evaluates Execution (E) scores in international gymnastics and USA gymnastics, both on a scale of 1.0 to 10.0.
- **Flags unusual scores without ranking judges.** Examples are scores with high deviation and potentially biased scores for the judge's own country. The home-country bias section lets a human override the result for the final report.
- **Keeps the analysis simple on purpose.** Judges do not compete with each other. Detailed statistical analysis of each judge and of the judge group is not needed. The analysis is designed for audit by experts in gymnastics.
- **Handles control scores later.** Evaluation against a control score (E-control) is planned. It is switched off by default.
- **Is free and open source.** You can use the hosted version on the web or download and run your own copy, and you can modify the code for your requirements.
- **Does not keep your data.** The hosted ScoreSpotter does not store data after your session. After you review the analysis, generate and download your reports.

---

## Features

- CSV import with validation: a 6-judge panel check, idempotent re-import, and a rejection log.
- Interactive dashboards: Overview, Details, Anomaly Explorer, and Bias.
- Configurable allowed deviation per E-score range, with green/red flags.
- Anomaly detection with a robust z-score, rank-pattern analysis, and control charts.
- Home-country bias analysis with a bootstrap 95% confidence interval and a permutation test.
- Event and Judge PDF reports (ReportLab), which can include reviewer comments.
- Plotly charts with hover, zoom, legend toggling, and export.
- A colorblind-safe flag palette that also uses icons, so colour is never the only signal.
- Per-session, in-memory data. Nothing is shared between users or saved after the session ends.
- Bundled sample data from the World Championships 2025 (men's and women's), loaded at first start.

### Application pages

| Page | Purpose |
|---|---|
| Home | Landing page |
| Overview | Competition overview for an event |
| Details | Per-judge details |
| Anomaly Explorer | Scores whose deviation differs from the judge's usual pattern |
| Bias | Home-country bias analysis, with human override |
| Manage competition data | Clear data, import and validate CSV files, run the analysis |
| Deviations | View and change the allowed deviation per score range |
| E-control | Optional control-score comparison (disabled by default) |
| Reports | Generate Event and Judge PDF reports |
| FAQ | Frequently asked questions |

---

## Architecture

ScoreSpotter is a Python application built on [Streamlit](https://streamlit.io/). It uses SQLAlchemy for storage, with SQLite as the engine. The code has four layers: UI, analysis, persistence, and reporting.

```mermaid
flowchart TD
    User([Browser]) --> Main["main.py<br/>navigation + page loader"]
    Main -->|exec| Pages["app/page_*.py<br/>dashboards and forms"]
    Pages --> Shared["app/shared.py<br/>filters, cached loaders"]
    Pages --> Figures["app/figures.py<br/>charts and tables"]
    Pages --> Core["core/<br/>scoring, metrics,<br/>anomalies, bias, overrides"]
    Pages --> DB["db/<br/>models, database,<br/>importer, control"]
    Core --> DB
    DB --> SQLite[("SQLite<br/>in-memory per session")]
    Pages --> Reports["reports/pdf.py<br/>ReportLab PDFs"]
    Reports --> Figures
    Reports --> Core
    CSV[/"CSV files"/] --> DB
```

### Components

| Directory / file | Role |
|---|---|
| `main.py` | Entry point. Builds the sidebar navigation and runs the selected page. |
| `config.py` | App-wide settings and defaults (deviation bands, anomaly thresholds, feature flags). |
| `app/` | Streamlit pages (`page_*.py`), the landing page, shared helpers (`shared.py`), theme, and charts/tables (`figures.py`). |
| `core/` | Statistical logic: rank computation (`scoring.py`), deviation and flags (`metrics.py`), anomaly detection (`anomalies.py`), home-country bias (`bias.py`), and overrides (`overrides.py`). |
| `db/` | SQLAlchemy models, engine and session handling (`database.py`), the CSV import pipeline (`importer.py`), and E-control handling (`control.py`). |
| `reports/` | PDF report builders (`pdf.py`, ReportLab). |
| `data/` | Sample CSV files and the 5-performance import templates. |
| `assets/` | Images, such as the landing-page hero banner. |
| `scripts/` | Helper scripts, such as `generate_sample_data.py`, which regenerates the sample CSV files in `data/`. |
| `tests/` | The pytest suite. |

### Key design decisions

- **Pages are scripts.** `main.py` does not use Streamlit's multipage feature. It `exec()`s the selected `app/page_*.py` file as a top-level script. A new page must be registered in both the `pages` dict and `NAV_SECTIONS` in `main.py`.
- **Raw scores are immutable.** Derived metrics (`score_metrics`) are rebuilt after every import or settings change by `db.database.run_analysis(db)`.
- **Per-session data.** Inside Streamlit, every browser session gets its own private in-memory SQLite engine, which is kept in `st.session_state`. Users never see each other's data. Outside Streamlit (tests and scripts) the app uses the `DATABASE_URL` engine, which defaults to `sqlite:///./judge_audit.db`.
- **User-defined deviation limits.** `config.DEVIATION_BANDS` defines the score ranges and the defaults. The values users choose are stored in the database `Settings` table and read with `core.metrics.get_deviation_limits(db)`.
- **Two-level flags.** Flags are green or red.
- **Audit trail.** Clearing data and reviewer overrides of anomalies (save and reset) write an `AuditLog` row. Imports are recorded in the `imports` table.
- **Report footer.** Reports state the app version, the generation date, and the allowed deviations used.

---

## Installation

### Requirements

- Python 3.12 or newer (the Docker image uses 3.12).
- `pip`.
- Chrome or Chromium, **optional**. PDF reports use Kaleido to draw charts. Without a browser the reports still build, but each chart is replaced by a short text note. After installing the dependencies, run `plotly_get_chrome` once to install one.
- Docker and Docker Compose, **optional**, to run in a container.

### Install locally

```bash
git clone <repository-url>
cd <repository-folder>

python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
plotly_get_chrome                # optional: enables charts in PDF reports
```

---

## Starting the application

Run all commands from the repository root.

### Locally

```bash
streamlit run main.py
```

Open <http://localhost:8501> in your browser.

On the first start, the bundled men's and women's sample data loads automatically, so you can explore the dashboards right away.

### With Docker

```bash
docker compose up --build
```

The app is available at <http://localhost:8501>. Data is held in memory per browser session and is discarded when the session ends, so download your reports and CSV files before you leave.

> The Dockerfile does not install Chrome. Charts in PDF reports created inside the container appear as text notes until Chrome is added to the image.

---

## Loading your own data

1. Open **Manage competition data**.
2. Optionally choose **Clear current data**. Sample data is then no longer auto-loaded.
3. Download a sample file from `data/templates/` to see the format. Then upload your CSV and choose **Validate format**. This reports problems without changing anything.
4. Choose **Import**.
5. Choose **Run analysis** to compute the metrics and flags.

The CSV is in long format, with one row per judge score and six E rows (E1 to E6) per performance. Required columns:

`competition_id`, `competition_date`, `round`, `apparatus`, `performance_id`, `gymnast_id`, `gymnast_name`, `gymnast_country`, `judge_id`, `judge_name`, `judge_country`, `panel_position`, `score_role`, `e_score`, `final_e_score`

Optional columns: `competition_name`, `notes`. The full column reference is in [CSV format](#csv-format).

If you do not have every value (for example the unique IDs), an AI assistant can help you generate them.

---

## CSV format

Long-format: one row per judge score per performance. Each performance has 6 E rows (E1 to E6). See [`data/templates/sample_mens_5_records.csv`](data/templates/sample_mens_5_records.csv) for an example. E-control scores have their own file (see below).

Required columns:

| Column | Type | Notes |
|---|---|---|
| `competition_id` | text | Stable code, e.g. `WCH2025` |
| `competition_date` | `YYYY-MM-DD` | |
| `round` | text | Qualification, Team Final, All-Around, Apparatus Final |
| `apparatus` | text | Floor, Pommel Horse, Rings, Vault, Parallel Bars, High Bar… |
| `performance_id` | text | Unique per routine |
| `gymnast_id` | text | Stable ID |
| `gymnast_name` | text | Display name |
| `gymnast_country` | ISO-3 | e.g. `NED`, `USA`, `JPN` |
| `judge_id` | text | Stable ID across events |
| `judge_name` | text | Display name |
| `judge_country` | ISO-3 | |
| `panel_position` | text | `E1`–`E6` |
| `score_role` | text | `E` |
| `e_score` | decimal | 0.0–10.0 |
| `final_e_score` | decimal | Provided official average (identical on all rows of a performance) |

Optional: `competition_name`, `notes`

Older files that still contain a row with `score_role` = `E-CONTROL` (or `CONTROL`) per performance are accepted; that row is stored as the E-control score.

### E-control scores (optional, separate file)

**E-control is switched off for now** (`CONTROL_ENABLED` in [`config.py`](config.py), default `false`). While it is off, E-control scores cannot be imported or used, the sample control files are not loaded, `E-CONTROL` rows in older files are left out, and the E-control page shows a disabled toggle. Set the environment variable `CONTROL_ENABLED=true` to turn the feature back on. The rest of this section describes how it works when it is on.


One row per performance, linked to the scores by `performance_id`. See [`data/templates/sample_mens_5_control_scores.csv`](data/templates/sample_mens_5_control_scores.csv).

| Column | Type | Notes |
|---|---|---|
| `performance_id` | text | Must already be loaded; one row per performance |
| `control_score` | decimal | 0.0–10.0 |

E-control is **all or nothing**. It is used in the analysis (deviations from E-control, the anomaly check against it, home-bias figures, charts and reports) only when **every loaded performance has a control score** and it is switched on on the **E-control** page. The switch is stored in the database and re-runs the analysis. With partial coverage the switch is disabled and the page lists the performances that are missing.

---

## Metrics reference

| Metric | Definition |
|---|---|
| Deviation | Judge score − Final E score (signed) |
| Allowed deviation | Depends on the final E score of the performance; set per score range on the Deviations page. Defaults: 9.800–10.000: 0.10, 9.500–9.775: 0.20, 9.000–9.475: 0.20, 8.000–8.975: 0.30, below 8.000: 0.70 |
| Flag levels | Green: \|deviation\| ≤ the allowed deviation of the final score's range. Red: larger |
| Anomaly z | `\|dev − judge_median\| / (1.4826 × MAD)` within competition |
| Home bias index | mean_dev(own) − mean_dev(others) |
| CI | Bootstrap 95% CI (2,000 resamples) |
| p-value | Permutation test (5,000 permutations) |

---

## Configuration

Settings are in [`config.py`](config.py).

| Setting | Default | Effect |
|---|---|---|
| `CONTROL_ENABLED` (environment variable) | `false` | Turns the E-control feature on (`true`). |
| `SECRET_KEY` (environment variable) | `change-me-in-production` | Session security. Set a real value in production. |
| `DEFAULT_ANOMALY_REVIEW_Z` | `2.5` | Anomaly review threshold. |
| `DEFAULT_ANOMALY_STRONG_Z` | `3.5` | Strong anomaly threshold. |
| `DEFAULT_MIN_SCORES_FOR_ANOMALY` | `15` | Minimum scores before anomaly flags are shown. |

---

## Running the tests

```bash
python3 -m pytest tests/ -v
```

Run a single test with `python3 -m pytest tests/test_scoring.py::test_name -v`. Run the tests from the repository root, because the default SQLite path is relative to the working directory.

---

## Wording policy

Reports and on-screen text describe statistical patterns and recommend review. They never state or imply intent or misconduct.

---

## Further documentation

- [`spec/evaluation_spec.md`](spec/evaluation_spec.md): specification of the current implementation (behaviour, calculations, pages, data model, known gaps, and differences from the original spec).
- The in-app **FAQ** page.
