<div align="center">

# 📊 Data Storyteller

**Turn raw spreadsheets and live datasets into clear, persuasive, shareable visual stories.**

A pure-Python data storytelling workspace for exploring CSV/Excel files & live Google Sheets, spotlighting key signals, authoring multi-slide narratives, running AI-assisted Q&A, auditing data integrity, and publishing embeddable story decks.

<p>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Django-6.0-092E20?style=for-the-badge&logo=django&logoColor=white" alt="Django 6.0" />
  <img src="https://img.shields.io/badge/DRF-3.16-A30000?style=for-the-badge" alt="Django REST Framework" />
  <img src="https://img.shields.io/badge/Plotly-Interactive-3F4F75?style=for-the-badge&logo=plotly&logoColor=white" alt="Plotly" />
</p>

<p>
  <a href="#-clone--run-in-60-seconds"><strong>Quick Start</strong></a> ·
  <a href="#-how-it-works">How It Works</a> ·
  <a href="#-core-capabilities">Features</a> ·
  <a href="#-configuration--ai-setup">AI Setup</a> ·
  <a href="#-api-reference">API Reference</a> ·
  <a href="#-troubleshooting">Troubleshooting</a>
</p>

</div>

---

## ✨ How It Works

```mermaid
flowchart LR
    A[📂 Upload CSV / XLSX\n🌐 Google Sheet URL\n⚡ Built-in Sample] --> B[🧹 Data Prep & Live Filters\nDual Sliders · Categories]
    B --> C[📈 Visualization Studio\n7 Plotly Charts · Focus Signal\n📌 Pin Notes]
    C --> D[🧰 Storytelling Toolkit\nAI Analyst · Ethics Checks\nGlossary · Governance]
    D --> E[🎞️ Multi-Slide Story Deck\nTemplates · Drag-to-Reorder\nFull-Screen Present]
    E --> F[🚀 Share & Measure Impact\nPublic Story · Iframe Embed\nViews · Feedback · Outcomes]
```

> **Two Run Modes, One Codebase:** Launch immediately with **zero external packages** using the Python standard-library server (`preview_server.py`), or run the full **Django + DRF + Pandas + Plotly** stack (`manage.py`) with 1:1 feature and route parity.

---

## 🚀 Clone & Run in 60 Seconds

### Prerequisites

- **Python 3.11+** (Python 3.12+ recommended for the full Django mode)
- **Git**

### 1. Clone the Repository

```bash
git clone https://github.com/<your-username>/<your-repo-name>.git
cd <your-repo-name>
```

---

### Option A — Instant Preview Server (Zero Dependencies ⚡)

Ideal for trying the app immediately without creating a virtual environment or installing pip packages:

```bash
python3 Backend/preview_server.py
```

Then open **http://localhost:3000/** in your browser.

---

### Option B — Full Django + Pandas Server (Recommended for Production / Development 🐍)

<details open>
<summary><strong>macOS / Linux</strong></summary>

```bash
cd Backend
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

</details>

<details>
<summary><strong>Windows (PowerShell)</strong></summary>

```powershell
cd Backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -U pip
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

</details>

Then open **http://localhost:8000/** in your browser.

---

## ⚡ Try Instantly with Built-in Sample Datasets

No datasheet handy? Right from the landing page, load any of the 3 dynamically generated sample datasets in one click:

| Sample Dataset | Rows × Cols | Great For Exploring |
| :--- | :---: | :--- |
| **SaaS Revenue & Retention** | 60 × 8 | Quarterly ARR trends, regional concentration, Net Retention & Churn outliers |
| **E-Commerce Regional Ops** | 48 × 8 | Fulfillment speed, promo revenue spikes, gross margin & return-rate trade-offs |
| **Marketing Funnel & ROI** | 36 × 8 | Ad spend vs. attributed revenue, channel conversion rates, and CAC comparison |

---

## 🧩 Core Capabilities

| Area | Highlights |
| :--- | :--- |
| **📥 Data** | Drag-and-drop `.csv` / `.xlsx` upload, public CSV & Google Sheets URL connector, non-destructive **Data Prep** (deduplication, whitespace trimming, missing-value drop/zero/median imputation), and **Live Refresh** |
| **📊 Visuals** | 7 interactive Plotly chart types (`Bar`, `Line`, `Scatter`, `Area`, `Pie`, `Box`, `Histogram`), one-click axis swap, **Focus Signal** spotlighting, 3 starter templates, and drag-and-drop slide sequencing |
| **📖 Narrative** | Automatic 3-beat narrative arc (*01. Signal → 02. Tension & Context → 03. So What & Next Action*), per-slide author notes, and a shared **Data Glossary** with definitions and formulas |
| **📌 Guidance** | **Pin Note** chart annotations (click any chart point or pick from the axis list), IQR anomaly detection, and live evidence metric strips |
| **🤖 AI** | Server-side **AI Analyst** (Gemini) for Auto-Insights, Story Summaries, and Natural Language Q&A grounded in filtered stats, ethics findings, and glossary terms |
| **🎯 Audience** | Switchable **Executive**, **Analyst**, **Operations**, and **Board** profiles paired with **Brief**, **Standard**, and **Deep** narrative detail levels |
| **🛡️ Ethics** | Automatic checks for completeness, duplicate rows, small sample size, narrow-filter selection bias, and segment skew, plus **Source Notes & Transparency** published on story pages |
| **💬 Collaboration** | Tagged **Team Notes** (`Insight`, `Action Item`, `Question`, `Decision`), reusable story snapshots, and formatted one-click briefs for **Slack**, **Microsoft Teams**, and **Email** |
| **🌐 Delivery** | Responsive layouts (desktop, tablet, mobile), full-screen Presentation Mode (keyboard arrows), shareable `/story/<id>/` reader pages, and copy-paste `/embed/<id>/` iframe snippets |
| **♿ Accessibility** | Full keyboard navigation, live screen-reader chart summaries (`aria-live`), semantic ARIA roles, and a persistent **High Contrast** theme toggle |
| **🔐 Governance** | Server-enforced **Role-Based Access Control** (`Admin`, `Editor`, `Viewer`), end-to-end **Data Lineage**, and an exportable CSV **Activity Audit Log** |
| **📈 Impact** | Live **Story & Embed View Analytics**, stakeholder **Reader Feedback** (`Clear & Actionable` / `Needs More Context`), and a **Decision & Outcome Tracker** |

---

## ⚙️ Configuration & AI Setup

Both servers automatically load `Backend/.env` on startup (without overwriting existing shell environment variables).

```bash
cp Backend/.env.example Backend/.env
```

Edit `Backend/.env` with your local values (**never commit `.env` to Git**):

| Variable | Required | Default | Purpose |
| :--- | :---: | :--- | :--- |
| `GEMINI_API_KEY` | Optional | *(unset)* | Enables server-side **AI Analyst** (Auto-Insights, Summaries, Natural Language Q&A). Get a key in [Google AI Studio](https://aistudio.google.com/). |
| `ADMIN_PASSCODE` | Optional | *(unset)* | Requires a passcode before a session can switch to `Editor` or `Admin` role. |
| `DJANGO_SECRET_KEY` | Production | Local dev key | Secret key for Django sessions and CSRF protection. |
| `DJANGO_DEBUG` | Optional | `True` | Set to `False` in production. |
| `DJANGO_ALLOWED_HOSTS` | Optional | `localhost,127.0.0.1` | Comma-separated allowed hostnames. |
| `DJANGO_CORS_ALLOWED_ORIGINS` | Optional | `http://localhost:8000,...` | Comma-separated allowed CORS origins. |
| `PORT` | Optional | `3000` | Port used by `Backend/preview_server.py`. |

---

## 🗂️ Project Structure

```text
.
├── .gitignore                          # Excludes .env, db.sqlite3, media uploads, caches & node_modules
├── package.json                        # Convenience scripts (dev, build, lint)
├── README.md
└── Backend/
    ├── .env.example                    # Environment variable template
    ├── requirements.txt                # Pip requirements for Django mode
    ├── pyproject.toml                  # Python project metadata & dependencies
    ├── manage.py                       # Django CLI entry point
    ├── preview_server.py               # Zero-dependency stdlib server (port 3000)
    ├── core/
    │   ├── settings.py                 # Django configuration & .env loader
    │   └── urls.py                     # Root URL dispatcher
    └── dashboard/
        ├── ai_service.py               # Server-side Gemini REST client & dataset brief builder
        ├── chart_generator.py          # Plotly figure generator (7 chart types)
        ├── pandas_utils.py             # Cached CSV/Excel loading, metadata & dynamic filtering
        ├── story_store.py              # Storage, Data Prep, Ethics checks, Lineage, Impact & URL connector
        ├── page_views.py & page_urls.py # Web routes (/, /dashboard/, /story/<id>/, /embed/<id>/)
        ├── views.py & urls.py          # DRF REST API routes
        ├── tests.py                    # Django test suite
        ├── templates/dashboard/        # Base, Landing, Dashboard & Story Reader HTML templates
        └── static/dashboard/           # CSS, SVG icons & vanilla JS modules
```

---

## 🔌 API Reference

### Web Pages

| Route | Description |
| :--- | :--- |
| `GET /` | Upload landing page (local file, public CSV/Google Sheet URL, or built-in sample) |
| `GET /dashboard/` | Main Studio, Story Deck, Storytelling Toolkit, Summary Statistics & Filtered Data Table |
| `GET /story/<story_id>/` | Shareable published Story Reader with live charts, annotations, glossary, source notes & feedback |
| `GET /embed/<story_id>/` | Chromeless responsive iframe embed view |
| `POST /session/clear/` | Clear active dataset session and return to landing page |

### REST Endpoints

<details>
<summary><strong>Data Ingestion, Analysis & Charts</strong></summary>

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/upload/` | Upload `.csv` or `.xlsx` (`multipart/form-data`, field `file`) |
| `POST` | `/api/connect/url/` | Fetch & parse a public CSV or Google Sheets URL |
| `POST` | `/api/connect/sample/` | Load a built-in sample (`saas_growth`, `ecommerce_ops`, `marketing_funnel`) |
| `POST` | `/api/analyze/` | Apply filters + active prep rules; returns summary stats, prep impact, ethics report & rows |
| `POST` | `/api/chart/generate/` | Return Plotly chart data & layout for active filters, chart type & axes |

</details>

<details>
<summary><strong>Story Decks, Telemetry & Reader Feedback</strong></summary>

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/stories/?file_id=<id>` | List saved stories linked to a dataset |
| `POST` | `/api/stories/` | Save or update a multi-slide story deck *(Editor/Admin)* |
| `GET` | `/api/stories/<story_id>/` | Fetch a published story snapshot |
| `POST` | `/api/stories/<story_id>/telemetry/` | Record view, embed view, and slide engagement counts |
| `POST` | `/api/stories/<story_id>/feedback/` | Record stakeholder clarity rating and written comment |

</details>

<details>
<summary><strong>Storytelling Toolkit, AI Analyst & Governance</strong></summary>

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/ai/ask/` | Server-side Gemini Auto-Insights, Story Summaries, and Natural Language Q&A |
| `POST` | `/api/governance/role/` | Switch active session role (`admin`, `editor`, `viewer`) and actor name |
| `GET` | `/api/workspace/<file_id>/` | Fetch full workspace state (Glossary, Notes, Annotations, Prep, Ethics, Lineage, Audit, Impact) |
| `POST` | `/api/workspace/<file_id>/prep/` | Save non-destructive Data Prep rules *(Editor/Admin)* |
| `POST` | `/api/workspace/<file_id>/refresh/` | Re-fetch remote CSV URL or re-sync local dataset cache *(Editor/Admin)* |
| `POST` | `/api/workspace/<file_id>/annotations/` | Pin or delete chart annotations *(Editor/Admin)* |
| `POST` | `/api/workspace/<file_id>/ethics/` | Update source citations, period, limitations, and bias notes *(Editor/Admin)* |
| `POST` | `/api/workspace/<file_id>/glossary/` | Save or update column glossary definitions & formulas *(Editor/Admin)* |
| `POST` | `/api/workspace/<file_id>/comments/` | Post or delete tagged Team Notes *(Editor/Admin)* |
| `POST` | `/api/workspace/<file_id>/outcomes/` | Log, update, or remove tracked team decisions & outcomes *(Editor/Admin)* |

</details>

---

## 🔒 Security & Privacy Highlights

- **Server-Side Role Enforcement**: Switching a session to `Viewer` blocks all write and publishing endpoints on the server (`HTTP 403`) and logs workspace activity in an exportable audit trail.
- **Hardened Remote URL Fetching**: Public CSV / Google Sheets imports allow only `http://` and `https://`, reject local/private/link-local network addresses across redirects, and enforce a 15 MB size cap.
- **Safe Output Rendering**: User-authored notes, disclosures, and feedback are HTML-escaped on server templates and built via safe DOM nodes (`textContent`) on the client.
- **No Exposed Secrets**: `GEMINI_API_KEY` and `ADMIN_PASSCODE` are read strictly server-side from environment variables and never sent to the browser.

---

## 🧪 Verification & Tests

```bash
# Verify Python compilation & JavaScript syntax
npm run build
npm run lint

# Run Django unit & API tests (inside Backend virtualenv)
cd Backend
python manage.py test dashboard
```

---

## 🛠️ Troubleshooting

<details>
<summary><strong>AI Analyst says <code>GEMINI_API_KEY</code> is not configured</strong></summary>

Copy `Backend/.env.example` to `Backend/.env`, set `GEMINI_API_KEY=your_key_here`, and restart the server.

</details>

<details>
<summary><strong>Port 3000 or 8000 is already in use</strong></summary>

- Preview server: `PORT=3001 python3 Backend/preview_server.py`
- Django server: `python manage.py runserver 8001`

</details>

<details>
<summary><strong><code>python3</code> not found on Windows</strong></summary>

Use `python` or `py -3` instead of `python3` (e.g., `py -3 Backend/preview_server.py`).

</details>

---

<div align="center">
  <sub>Built with Python, Django, Pandas, and Plotly.</sub>
</div>
