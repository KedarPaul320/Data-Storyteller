"""
Pure-Python HTML page renderers for Data Storyteller.

Single source of truth shared by both the zero-dependency Python preview server
(`Backend/preview_server.py`) and the Django web views (`Backend/dashboard/page_views.py`).
"""

from __future__ import annotations

import html
import json

from ..story_store import SAMPLE_CATALOG

CHART_TYPE_OPTIONS = [
    {"value": "bar", "label": "Bar", "description": "Compare grouped values"},
    {"value": "line", "label": "Line", "description": "Track change across groups"},
    {"value": "scatter", "label": "Scatter", "description": "Inspect pairwise relationships"},
    {"value": "area", "label": "Area", "description": "Show cumulative magnitude"},
    {"value": "pie", "label": "Pie", "description": "Visualize share by category"},
    {"value": "box", "label": "Box", "description": "Show distribution and outliers"},
    {"value": "histogram", "label": "Histogram", "description": "Show frequency distribution"},
]


def _safe_json_for_script(data: object) -> str:
    """Serialize JSON safely for embedding inside a <script type='application/json'> tag."""
    raw = json.dumps(data)
    return (
        raw.replace("<", "\\u003C")
        .replace(">", "\\u003E")
        .replace("&", "\\u0026")
    )


def _compute_slider_step(min_val: float, max_val: float) -> float:
    span = max_val - min_val
    if span <= 0:
        return 1.0
    raw_step = span / 200.0
    if raw_step >= 1:
        return round(raw_step, 2)
    return max(raw_step, 0.000001)


def _build_default_chart(metadata: dict) -> dict:
    columns = metadata.get("columns", [])
    cat_cols = list(metadata.get("categorical", {}).keys())
    num_cols = list(metadata.get("numerical", {}).keys())
    if cat_cols and num_cols:
        x_axis, y_axis = cat_cols[0], num_cols[0]
    else:
        x_axis = columns[0] if columns else ""
        y_axis = columns[1] if len(columns) > 1 else x_axis
    return {"chart_type": "bar", "x_axis": x_axis, "y_axis": y_axis}


def _render_base(title: str, body_class: str, csrf_token: str, content: str, head_extra: str = "", scripts_extra: str = "") -> str:
    e = html.escape
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta name="theme-color" content="#0F172A" />
    <meta name="csrf-token" content="{e(csrf_token)}" />
    <meta
      name="description"
      content="Upload CSV or Excel datasets, slice rows with live filters, build interactive Plotly charts, and inspect filtered records in Data Storyteller."
    />
    <title>{e(title)}</title>
    <link rel="icon" type="image/svg+xml" href="/static/dashboard/favicon.svg" />
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link
      href="https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,400;0,9..40,500;0,9..40,600;1,9..40,400&family=JetBrains+Mono:wght@400;500&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap"
      rel="stylesheet"
    />
    <link rel="stylesheet" href="/static/dashboard/styles.css" />
    {head_extra}
  </head>
  <body class="{e(body_class)}">
    <a href="#main-content" class="skip-link">Skip to main content</a>
    {content}
    {scripts_extra}
  </body>
</html>
"""


def render_landing_html(csrf_token: str, active_session: dict | None) -> str:
    e = html.escape
    nav_dashboard = '<a href="/dashboard/" class="nav-link">Dashboard</a>' if active_session else ""
    top_action = (
        '<a href="/dashboard/" class="btn btn-primary">Open Dashboard</a>'
        if active_session
        else '<button type="button" id="header-browse-btn" class="btn btn-primary">Select Datasheet</button>'
    )
    resume_link = ""
    if active_session:
        name = active_session.get("original_name") or active_session.get("filename", "")
        resume_link = (
            f'<a href="/dashboard/" class="resume-session-link" title="Resume {e(name)}">'
            f'<span class="resume-session-prefix">Resume</span>'
            f'<span class="resume-session-filename">{e(name)}</span>'
            f'<span class="resume-session-arrow" aria-hidden="true">→</span></a>'
        )

    sample_items_html = "".join(
        f"""
            <div class="sample-item">
              <div class="sample-item-copy">
                <p class="sample-item-title">{e(item['title'])}</p>
                <p class="sample-item-sub">{e(item['subtitle'])}</p>
              </div>
              <button type="button" class="btn btn-secondary btn-sm sample-load-btn" data-sample-id="{e(item['id'])}">Load</button>
            </div>"""
        for item in SAMPLE_CATALOG
    )

    content = f"""
<div class="landing-shell">
  <header class="topbar">
    <a href="/" class="brand-wordmark">
      <img src="/static/dashboard/favicon.svg" alt="Data Storyteller mark" class="brand-icon" width="30" height="30" />
      <span>Data Storyteller</span>
    </a>

    <nav class="topbar-nav" aria-label="Workspace navigation">
      <a href="/" class="nav-link is-active">Upload</a>
      {nav_dashboard}
    </nav>

    <div class="topbar-actions">
      <button type="button" id="contrast-toggle-btn" class="btn btn-secondary btn-sm contrast-toggle-btn" aria-pressed="false" title="Toggle high contrast accessibility mode">
        Contrast
      </button>
      {top_action}
    </div>
  </header>

  <main id="main-content" class="landing-main">
    <section class="landing-split">
      <div class="landing-pitch">
        <p class="landing-kicker">Python Data Storytelling Workspace</p>
        <h1 class="landing-title">Turn live datasets into shareable visual stories.</h1>
        <p class="landing-subtitle">
          Connect local CSV/Excel files, public Google Sheets, or sample datasets—then build
          multi-slide narratives with interactive Plotly charts, team notes, a data glossary, and
          embeddable story links.
        </p>

        <figure class="hero-visual" aria-label="Analytical workspace preview illustration">
          <div class="hero-visual-head">
            <span class="hero-visual-title">Interactive Storytelling Studio</span>
            <span class="hero-visual-meta tabular-num">Story Deck · Glossary · Live Embeds</span>
          </div>
          <svg class="hero-visual-svg" viewBox="0 0 460 170" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Stylized bar and trend visualization">
            <line x1="20" y1="30" x2="440" y2="30" stroke="rgba(255,255,255,0.08)" stroke-width="1" />
            <line x1="20" y1="70" x2="440" y2="70" stroke="rgba(255,255,255,0.08)" stroke-width="1" />
            <line x1="20" y1="110" x2="440" y2="110" stroke="rgba(255,255,255,0.08)" stroke-width="1" />
            <line x1="20" y1="146" x2="440" y2="146" stroke="rgba(255,255,255,0.18)" stroke-width="1" />

            <rect x="38" y="96" width="32" height="50" rx="5" fill="#3B82F6" fill-opacity="0.72" />
            <rect x="92" y="68" width="32" height="78" rx="5" fill="#3B82F6" fill-opacity="0.86" />
            <rect x="146" y="84" width="32" height="62" rx="5" fill="#60A5FA" fill-opacity="0.78" />
            <rect x="200" y="42" width="32" height="104" rx="5" fill="#F59E0B" />
            <rect x="254" y="60" width="32" height="86" rx="5" fill="#3B82F6" fill-opacity="0.88" />
            <rect x="308" y="34" width="32" height="112" rx="5" fill="#2563EB" />
            <rect x="362" y="54" width="32" height="92" rx="5" fill="#F97316" fill-opacity="0.9" />
            <rect x="412" y="76" width="22" height="70" rx="5" fill="#60A5FA" fill-opacity="0.65" />

            <path d="M54 88 L108 60 L162 76 L216 36 L270 52 L324 26 L378 46 L423 68" stroke="#FBBF24" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />
            <circle cx="216" cy="36" r="4.5" fill="#FFFFFF" stroke="#F59E0B" stroke-width="2.5" />
            <circle cx="324" cy="26" r="4.5" fill="#FFFFFF" stroke="#F59E0B" stroke-width="2.5" />
          </svg>
          <div class="hero-visual-foot tabular-num">
            <span>File &amp; URL connectors</span>
            <span class="hero-sep" aria-hidden="true">/</span>
            <span>Slide builder &amp; templates</span>
            <span class="hero-sep" aria-hidden="true">/</span>
            <span>Shareable links &amp; embeds</span>
          </div>
        </figure>
      </div>

      <section class="panel upload-panel" aria-labelledby="upload-heading">
        <div class="panel-header">
          <div>
            <h2 id="upload-heading" class="panel-title">Connect Your Data</h2>
            <p class="panel-description">
              Upload a datasheet, connect a public CSV / Google Sheet URL, or launch a curated sample
            </p>
          </div>
          {resume_link}
        </div>

        <div class="source-tabs" role="tablist" aria-label="Data source connectors">
          <button type="button" role="tab" class="source-tab is-active" data-source-tab="file" aria-selected="true">
            Upload File
          </button>
          <button type="button" role="tab" class="source-tab" data-source-tab="url" aria-selected="false">
            CSV / Sheet URL
          </button>
          <button type="button" role="tab" class="source-tab" data-source-tab="sample" aria-selected="false">
            Sample Datasets
          </button>
        </div>

        <div id="source-panel-file" class="source-panel" data-source-panel="file">
          <form id="upload-form" class="upload-form" action="/api/upload/" method="post" enctype="multipart/form-data" novalidate>
            <input type="hidden" name="csrfmiddlewaretoken" value="{e(csrf_token)}" />

            <div id="dropzone" class="dropzone" role="button" tabindex="0" aria-label="Select or drag a CSV or XLSX datasheet">
              <input id="file-input" name="file" type="file" accept=".csv,.xlsx" class="sr-only" />

              <div class="dropzone-mark" aria-hidden="true">
                <svg class="dropzone-icon" viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                  <polyline points="17 8 12 3 7 8" />
                  <line x1="12" y1="3" x2="12" y2="15" />
                </svg>
              </div>

              <p id="dropzone-primary" class="dropzone-primary">Drop your datasheet here, or click to browse</p>
              <p id="dropzone-meta" class="dropzone-meta">Comma-separated (.csv) or Excel workbook (.xlsx) up to 50 MB</p>
            </div>

            <div id="selected-file-bar" class="selected-file-bar" hidden>
              <div class="selected-file-info">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true" class="selected-file-icon">
                  <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                  <polyline points="14 2 14 8 20 8" />
                </svg>
                <span id="selected-file-name" class="selected-file-name"></span>
                <span class="meta-sep" aria-hidden="true">·</span>
                <span id="selected-file-size" class="tabular-num"></span>
              </div>
              <button type="button" id="clear-file-btn" class="text-button">Remove</button>
            </div>

            <div class="upload-actions-vertical">
              <button type="submit" id="upload-submit" class="btn btn-primary btn-lg btn-block" disabled>
                <span id="upload-submit-label">Upload &amp; Analyze</span>
              </button>
              <p class="upload-hint">
                Your rows stay tied to this server workspace so stories stay reusable and up to date.
              </p>
            </div>
          </form>
        </div>

        <div id="source-panel-url" class="source-panel" data-source-panel="url" hidden>
          <form id="url-connect-form" class="upload-form" novalidate>
            <label class="field-stack">
              <span class="field-label">Public CSV or Google Sheets Link</span>
              <input id="remote-csv-url" type="url" class="text-input" placeholder="https://docs.google.com/spreadsheets/d/... or https://.../data.csv" autocomplete="off" required />
            </label>
            <p class="upload-hint">
              Supports direct public <strong>.csv</strong> URLs and publicly shared Google Sheets links (auto-converted to CSV export). Private network addresses are blocked.
            </p>
            <button type="submit" id="url-connect-submit" class="btn btn-primary btn-lg btn-block">
              <span id="url-connect-label">Connect Live CSV</span>
            </button>
          </form>
        </div>

        <div id="source-panel-sample" class="source-panel" data-source-panel="sample" hidden>
          <div class="sample-list">{sample_items_html}</div>
          <p class="upload-hint sample-hint">
            Launch any curated dataset to test Story Templates, Signal Spotlight, Team Notes, and Shareable Embeds right away.
          </p>
        </div>

        <div class="upload-error-wrap">
          <div id="upload-error" class="alert-error" role="alert" hidden>
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="8" x2="12" y2="12" />
              <line x1="12" y1="16" x2="12.01" y2="16" />
            </svg>
            <span id="upload-error-text"></span>
          </div>
        </div>
      </section>
    </section>
  </main>
</div>
"""
    return _render_base(
        title="Data Storyteller — Upload Datasheet",
        body_class="page-landing",
        csrf_token=csrf_token,
        content=content,
        scripts_extra='<script src="/static/dashboard/upload.js" defer></script>',
    )


def render_dashboard_html(csrf_token: str, file_session: dict) -> str:
    e = html.escape
    metadata = file_session.get("metadata", {})
    columns = metadata.get("columns", [])
    numerical_meta = metadata.get("numerical", {})
    categorical_meta = metadata.get("categorical", {})
    original_name = file_session.get("original_name", file_session["filename"])
    row_count = metadata.get("row_count", 0)
    default_chart = _build_default_chart(metadata)
    default_desc = next(
        (opt["description"] for opt in CHART_TYPE_OPTIONS if opt["value"] == default_chart["chart_type"]),
        "",
    )

    num_blocks: list[str] = []
    for col, bounds in numerical_meta.items():
        min_v = float(bounds.get("min", 0.0))
        max_v = float(bounds.get("max", 0.0))
        step = _compute_slider_step(min_v, max_v)
        disabled_attr = " disabled" if min_v >= max_v else ""
        num_blocks.append(
            f"""
          <div class="filter-group" data-filter-kind="numerical" data-column="{e(col)}" data-min="{min_v}" data-max="{max_v}" data-step="{step}">
            <div class="filter-group-head">
              <span class="filter-label" title="{e(col)}">{e(col)}</span>
              <span class="range-readout tabular-num" data-range-readout>{min_v} – {max_v}</span>
            </div>
            <div class="dual-range">
              <div class="dual-range-track"></div>
              <div class="dual-range-fill" data-range-fill></div>
              <input type="range" class="dual-range-input dual-range-min" data-role="min" min="{min_v}" max="{max_v}" step="{step}" value="{min_v}" aria-label="Minimum {e(col)}"{disabled_attr} />
              <input type="range" class="dual-range-input dual-range-max" data-role="max" min="{min_v}" max="{max_v}" step="{step}" value="{max_v}" aria-label="Maximum {e(col)}"{disabled_attr} />
            </div>
            <div class="range-bounds tabular-num">
              <span data-bound-min>{min_v}</span>
              <span data-bound-max>{max_v}</span>
            </div>
          </div>"""
        )

    num_section = ""
    if num_blocks:
        num_section = (
            '<section class="filter-section" data-filter-section="numerical" aria-label="Numerical range filters">'
            '<h3 class="filter-section-heading">Numerical Ranges</h3>'
            + "".join(num_blocks)
            + "</section>"
        )

    max_sidebar_options = 50
    cat_blocks: list[str] = []
    for col, values in categorical_meta.items():
        total_uniques = len(values)
        capped_vals = [str(v) for v in values[:max_sidebar_options]]
        initial_items = "".join(
            f'<label class="checkbox-item"><input type="checkbox" value="{e(v)}" data-category-checkbox /><span class="checkbox-text" title="{e(v)}">{e(v)}</span></label>'
            for v in capped_vals[:10]
        )
        extra_block = ""
        if len(capped_vals) > 10:
            extra_items = "".join(
                f'<label class="checkbox-item"><input type="checkbox" value="{e(v)}" data-category-checkbox /><span class="checkbox-text" title="{e(v)}">{e(v)}</span></label>'
                for v in capped_vals[10:]
            )
            extra_count = len(capped_vals) - 10
            overflow_note = (
                f'<p class="sidebar-note">Showing top {max_sidebar_options} of {total_uniques:,} values</p>'
                if total_uniques > max_sidebar_options
                else ""
            )
            extra_block = (
                f'<div class="checkbox-extra" data-extra-list hidden>{extra_items}{overflow_note}</div>'
                f'<button type="button" class="text-button expand-toggle" data-expand-toggle data-extra-count="{extra_count}">Show {extra_count} more</button>'
            )

        cat_blocks.append(
            f"""
          <div class="filter-group" data-filter-kind="categorical" data-column="{e(col)}">
            <div class="filter-group-head">
              <span class="filter-label" title="{e(col)}">{e(col)}</span>
              <span class="category-count tabular-num" data-category-count>All</span>
            </div>
            <div class="checkbox-list">{initial_items}{extra_block}</div>
          </div>"""
        )

    cat_section = ""
    if cat_blocks:
        cat_section = (
            '<section class="filter-section" data-filter-section="categorical" aria-label="Categorical filters">'
            '<h3 class="filter-section-heading">Categories</h3>'
            + "".join(cat_blocks)
            + "</section>"
        )

    sidebar_search_html = ""
    if num_blocks or cat_blocks:
        sidebar_search_html = """
      <div class="sidebar-search-wrap">
        <label class="sr-only" for="sidebar-column-search">Filter columns</label>
        <div class="search-field search-field-compact">
          <svg class="search-icon" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <circle cx="11" cy="11" r="8" />
            <line x1="21" y1="21" x2="16.65" y2="16.65" />
          </svg>
          <input id="sidebar-column-search" type="search" class="text-input search-input-compact" placeholder="Find a column..." autocomplete="off" />
        </div>
      </div>"""

    empty_sidebar = (
        '<p class="sidebar-empty">No filterable columns were detected in this dataset.</p>'
        if not num_blocks and not cat_blocks
        else ""
    )

    chart_tabs_html = "".join(
        f'<button type="button" role="tab" class="chart-tab{" is-active" if opt["value"] == default_chart["chart_type"] else ""}" data-chart-tab="{e(opt["value"])}" aria-selected="{"true" if opt["value"] == default_chart["chart_type"] else "false"}">{e(opt["label"])}</button>'
        for opt in CHART_TYPE_OPTIONS
    )
    chart_opts_html = "".join(
        f'<option value="{e(opt["value"])}"{" selected" if opt["value"] == default_chart["chart_type"] else ""}>{e(opt["label"])}</option>'
        for opt in CHART_TYPE_OPTIONS
    )
    x_opts_html = "".join(
        f'<option value="{e(col)}"{" selected" if col == default_chart["x_axis"] else ""}>{e(col)}</option>'
        for col in columns
    )
    y_opts_html = "".join(
        f'<option value="{e(col)}"{" selected" if col == default_chart["y_axis"] else ""}>{e(col)}</option>'
        for col in columns
    )

    glossary_col_opts_html = "".join(
        f'<option value="{e(col)}">{e(col)}</option>'
        for col in columns
    )

    client_config = {
        "file_id": file_session["file_id"],
        "filename": file_session["filename"],
        "original_name": original_name,
        "metadata": {
            "row_count": row_count,
            "columns": columns,
            "numerical": numerical_meta,
            "categorical_columns": list(categorical_meta.keys()),
        },
        "default_chart": default_chart,
        "chart_descriptions": {opt["value"]: opt["description"] for opt in CHART_TYPE_OPTIONS},
        "chart_labels": {opt["value"]: opt["label"] for opt in CHART_TYPE_OPTIONS},
    }

    content = f"""
<div class="app-shell">
  <header class="topbar topbar-dashboard">
    <div class="topbar-left">
      <button type="button" id="sidebar-toggle" class="icon-btn mobile-only" aria-label="Toggle data filters" aria-expanded="false" aria-controls="filter-sidebar">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <line x1="4" y1="6" x2="20" y2="6" />
          <line x1="4" y1="12" x2="14" y2="12" />
          <line x1="4" y1="18" x2="18" y2="18" />
        </svg>
      </button>
      <a href="/" class="brand-wordmark">
        <img src="/static/dashboard/favicon.svg" alt="Data Storyteller mark" class="brand-icon" width="28" height="28" />
        <span>Data Storyteller</span>
      </a>
    </div>

    <nav class="topbar-nav" aria-label="Dashboard sections">
      <a href="#chart-viewport-section" class="nav-link is-active" data-nav-target="chart-viewport-section">Studio</a>
      <a href="#story-deck-section" class="nav-link" data-nav-target="story-deck-section">Story Deck</a>
      <a href="#context-hub-section" class="nav-link" data-nav-target="context-hub-section">Toolkit</a>
      <a href="#summary-stats-section" class="nav-link" data-nav-target="summary-stats-section">Summary</a>
      <a href="#data-table-section" class="nav-link" data-nav-target="data-table-section">Data Table</a>
    </nav>

    <div class="topbar-actions">
      <button type="button" id="contrast-toggle-btn" class="btn btn-secondary btn-sm contrast-toggle-btn" aria-pressed="false" title="Toggle high contrast accessibility mode">
        Contrast
      </button>
      <button type="button" id="open-share-modal-btn" class="btn btn-secondary btn-sm">
        Share &amp; Embed
      </button>
      <form action="/session/clear/" method="post">
        <input type="hidden" name="csrfmiddlewaretoken" value="{e(csrf_token)}" />
        <button type="submit" class="btn btn-primary btn-sm">Upload New File</button>
      </form>
    </div>
  </header>

  <div id="sidebar-backdrop" class="sidebar-backdrop" hidden></div>

  <div class="workspace-body">
    <aside id="filter-sidebar" class="sidebar" aria-label="Dataset filters">
      <div class="sidebar-header">
        <div>
          <h2 class="sidebar-title">Data Filters</h2>
          <p id="active-filter-summary" class="sidebar-subtitle">All rows included</p>
        </div>
        <button type="button" id="reset-filters-btn" class="text-button" disabled>Reset</button>
      </div>
      {sidebar_search_html}
      <div class="sidebar-scroll">
        {num_section}
        {cat_section}
        <p id="sidebar-search-empty" class="sidebar-empty" hidden>No columns match your search.</p>
        {empty_sidebar}
      </div>
    </aside>

    <main id="main-content" class="workspace-main">
      <section class="dataset-hero" aria-label="Active dataset summary">
        <div class="dataset-hero-info">
          <p class="dataset-eyebrow">Active Datasheet</p>
          <h1 class="dataset-name" title="{e(original_name)}">{e(original_name)}</h1>
          <p id="dataset-filter-note" class="dataset-filter-note">
            All rows included · Adjust sliders or categories on the left to slice the dataset live
          </p>
        </div>

        <div class="dataset-kpis tabular-num" aria-label="Dataset overview">
          <div class="dataset-kpi dataset-kpi-rows">
            <span class="dataset-kpi-label">Filtered Rows</span>
            <span class="dataset-kpi-value">
              <strong id="meta-filtered-rows">{row_count:,}</strong>
              <span class="dataset-kpi-denom">/ <span id="meta-total-rows">{row_count:,}</span></span>
            </span>
            <div class="coverage-track" aria-hidden="true">
              <div id="row-coverage-fill" class="coverage-fill" style="width: 100%"></div>
            </div>
          </div>
          <div class="dataset-kpi">
            <span class="dataset-kpi-label">Columns</span>
            <span class="dataset-kpi-value"><strong>{len(columns)}</strong></span>
          </div>
          <div class="dataset-kpi">
            <span class="dataset-kpi-label">Numeric</span>
            <span class="dataset-kpi-value"><strong>{len(numerical_meta)}</strong></span>
          </div>
          <div class="dataset-kpi">
            <span class="dataset-kpi-label">Categorical</span>
            <span class="dataset-kpi-value"><strong>{len(categorical_meta)}</strong></span>
          </div>
        </div>
      </section>

      <section id="chart-viewport-section" class="panel studio-panel" aria-labelledby="chart-heading">
        <div id="chart-builder-section" class="panel-header studio-header">
          <div class="studio-title-group">
            <h2 id="chart-heading" class="panel-title">Bar Chart</h2>
            <p id="chart-subtitle" class="panel-description">{e(default_chart['y_axis'])} by {e(default_chart['x_axis'])}</p>
          </div>
          <div class="chart-type-tabs" role="tablist" aria-label="Visualization type">
            {chart_tabs_html}
          </div>
        </div>

        <form id="chart-builder-form" class="studio-controls" novalidate>
          <select id="chart-type-select" name="chart_type" class="sr-only" aria-label="Chart Type">{chart_opts_html}</select>
          <div class="studio-axis-group">
            <label class="axis-field">
              <span class="axis-label">X Axis</span>
              <select id="x-axis-select" name="x_axis" class="select-input select-studio">{x_opts_html}</select>
            </label>
            <button type="button" id="swap-axes-btn" class="icon-btn swap-btn" title="Swap X and Y axes" aria-label="Swap X and Y axes">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <polyline points="17 1 21 5 17 9" />
                <path d="M3 11V9a4 4 0 0 1 4-4h14" />
                <polyline points="7 23 3 19 7 15" />
                <path d="M21 13v2a4 4 0 0 1-4 4H3" />
              </svg>
            </button>
            <label class="axis-field">
              <span class="axis-label">Y Axis</span>
              <select id="y-axis-select" name="y_axis" class="select-input select-studio">{y_opts_html}</select>
            </label>
          </div>
          <div class="studio-controls-right">
            <span id="chart-type-description" class="studio-hint">{e(default_desc)}</span>
            <button type="button" id="highlight-signal-btn" class="btn btn-secondary btn-sm spotlight-btn is-active" aria-pressed="true" title="Highlight the key signal directly on the chart">
              Focus Signal
            </button>
            <button type="button" id="toggle-annotation-bar-btn" class="btn btn-secondary btn-sm" aria-expanded="false" aria-controls="annotation-composer" title="Pin a callout annotation onto this chart">
              Pin Note
            </button>
            <button type="submit" id="create-chart-btn" class="btn btn-primary btn-sm">Apply Chart</button>
          </div>
        </form>

        <div id="annotation-composer" class="annotation-bar" hidden>
          <form id="annotation-form" class="annotation-form" novalidate>
            <label class="field-stack ann-point-field">
              <span class="field-label">Data Point / X Label</span>
              <input id="annotation-x-input" type="text" list="annotation-x-options" class="text-input select-studio" placeholder="Pick or type a chart label..." maxlength="140" required />
              <datalist id="annotation-x-options"></datalist>
            </label>
            <label class="field-stack ann-text-field">
              <span class="field-label">Callout Text</span>
              <input id="annotation-text-input" type="text" class="text-input select-studio" placeholder="e.g. Q4 Enterprise launch drove 42% jump" maxlength="240" required />
            </label>
            <button type="submit" id="annotation-submit-btn" class="btn btn-primary btn-sm">Pin to Chart</button>
          </form>
          <div id="active-annotations-list" class="annotations-strip" hidden></div>
        </div>

        <div class="chart-stage">
          <div id="chart-loading" class="chart-skeleton" aria-live="polite">
            <div class="skeleton-bars">
              <span class="skeleton-bar" style="height: 44%"></span>
              <span class="skeleton-bar" style="height: 76%"></span>
              <span class="skeleton-bar" style="height: 58%"></span>
              <span class="skeleton-bar" style="height: 88%"></span>
              <span class="skeleton-bar" style="height: 64%"></span>
              <span class="skeleton-bar" style="height: 36%"></span>
            </div>
            <p class="state-caption">Generating Plotly visualization...</p>
          </div>

          <div id="chart-error" class="chart-state-box" role="alert" hidden>
            <p class="state-title">Unable to render this chart configuration</p>
            <p id="chart-error-message" class="state-caption"></p>
            <button type="button" id="chart-reset-filters-btn" class="btn btn-secondary">Reset Filters</button>
          </div>

          <div id="plotly-chart" class="plotly-canvas" aria-describedby="chart-sr-summary" hidden></div>
          <p id="chart-sr-summary" class="sr-only" aria-live="polite"></p>
        </div>

        <div id="chart-summary-section" class="chart-summary-band" aria-live="polite" hidden>
          <div class="chart-summary-head">
            <div class="story-heading-group">
              <h3 class="chart-summary-title">Data Story</h3>
              <span class="meta-sep" aria-hidden="true">·</span>
              <span id="chart-summary-meta" class="chart-summary-meta tabular-num"></span>
            </div>

            <div class="story-toolbar">
              <div class="lens-switcher" role="group" aria-label="Audience profile">
                <button type="button" class="lens-btn is-active" data-story-lens="executive" aria-pressed="true">Executive</button>
                <button type="button" class="lens-btn" data-story-lens="analyst" aria-pressed="false">Analyst</button>
                <button type="button" class="lens-btn" data-story-lens="operations" aria-pressed="false">Operations</button>
                <button type="button" class="lens-btn" data-story-lens="board" aria-pressed="false">Board</button>
              </div>
              <div class="lens-switcher" role="group" aria-label="Narrative detail level">
                <button type="button" class="lens-btn" data-detail-level="brief" aria-pressed="false">Brief</button>
                <button type="button" class="lens-btn is-active" data-detail-level="standard" aria-pressed="true">Standard</button>
                <button type="button" class="lens-btn" data-detail-level="deep" aria-pressed="false">Deep</button>
              </div>
              <button type="button" id="add-slide-btn" class="btn btn-primary btn-sm add-slide-btn" title="Capture this chart, filters, annotations, and narrative as a Story Slide">
                + Add to Story
              </button>
              <button type="button" id="copy-story-btn" class="btn btn-secondary btn-sm copy-story-btn" title="Copy formatted story brief to clipboard">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
                  <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                </svg>
                <span id="copy-story-label">Copy Brief</span>
              </button>
            </div>
          </div>

          <p id="story-headline" class="story-headline"></p>

          <div id="story-arc-grid" class="story-arc-grid">
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">01.</span> Signal</p>
              <p id="story-signal" class="story-beat-copy"></p>
            </div>
            <div class="story-beat" data-detail-beat="tension">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">02.</span> Tension &amp; Context</p>
              <p id="story-tension" class="story-beat-copy"></p>
            </div>
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">03.</span> So What &amp; Next Action</p>
              <p id="story-action" class="story-beat-copy"></p>
            </div>
          </div>

          <p id="story-deep-note" class="story-deep-note" hidden></p>
          <div id="chart-summary-metrics" class="chart-summary-metrics tabular-num"></div>
        </div>
      </section>

      <section id="story-deck-section" class="panel" aria-labelledby="deck-heading">
        <div class="panel-header deck-header">
          <div class="deck-title-wrap">
            <label class="sr-only" for="story-deck-title">Story title</label>
            <input id="story-deck-title" type="text" class="deck-title-input" value="{e(original_name)} — Data Story" maxlength="140" aria-label="Story title" />
            <p id="story-deck-meta" class="panel-description tabular-num">
              0 slides · Capture charts above or apply a starter template to build a reusable story
            </p>
          </div>

          <div class="deck-actions">
            <button type="button" id="deck-save-btn" class="btn btn-secondary btn-sm">Save Story</button>
            <button type="button" id="deck-present-btn" class="btn btn-secondary btn-sm" disabled>Present</button>
            <button type="button" id="deck-share-btn" class="btn btn-primary btn-sm">Share &amp; Embed</button>
          </div>
        </div>

        <div class="deck-template-bar">
          <span class="deck-template-label">Starter Templates:</span>
          <div class="deck-template-actions">
            <button type="button" class="template-btn" data-story-template="executive_brief">Executive Brief (3 slides)</button>
            <button type="button" class="template-btn" data-story-template="distribution_review">Distribution Deep-Dive (3 slides)</button>
            <button type="button" class="template-btn" data-story-template="driver_mix">Drivers &amp; Share Mix (3 slides)</button>
          </div>
          <span id="deck-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
        </div>

        <div id="saved-stories-bar" class="saved-stories-bar" hidden>
          <span class="saved-stories-label">Saved Stories:</span>
          <div id="saved-stories-list" class="saved-stories-list"></div>
        </div>

        <div id="story-slides-empty" class="deck-empty-state">
          <p class="state-title">Build a sequenced visual story</p>
          <p class="state-caption">
            Click <strong>+ Add to Story</strong> on any chart above—or pick a Starter Template—to sequence multiple slides, drag to reorder, present full-screen, and publish a shareable embed link.
          </p>
        </div>

        <div id="story-slides-grid" class="story-slides-grid" hidden></div>
      </section>

      <section id="context-hub-section" class="panel" aria-labelledby="context-hub-heading">
        <div class="panel-header context-hub-header">
          <div>
            <h2 id="context-hub-heading" class="panel-title">Storytelling Toolkit</h2>
            <p id="toolkit-role-subtitle" class="panel-description">
              AI Q&amp;A, data prep &amp; live refresh, integrity checks, glossary, governance, and impact tracking
            </p>
          </div>

          <div class="lens-switcher toolkit-tabs" role="tablist" aria-label="Storytelling toolkit panels">
            <button type="button" role="tab" class="lens-btn is-active" data-context-tab="ai" aria-selected="true">AI Analyst</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="prep" aria-selected="false">Data Prep</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="ethics" aria-selected="false">Ethics &amp; Checks</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="glossary" aria-selected="false">Glossary &amp; Notes (<span id="notes-count-badge" class="tabular-num">0</span>)</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="governance" aria-selected="false">Governance</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="impact" aria-selected="false">Impact</button>
          </div>
        </div>

        <!-- 1. AI Analyst (Auto-Insights, Summaries, Natural Language Q&A) -->
        <div id="context-panel-ai" class="context-panel" data-context-panel="ai">
          <div class="ai-toolbar">
            <div class="ai-quick-actions">
              <button type="button" id="ai-insights-btn" class="btn btn-primary btn-sm">Generate Auto-Insights</button>
              <button type="button" id="ai-summary-btn" class="btn btn-secondary btn-sm">Draft Story Summary</button>
            </div>
            <span id="ai-audience-readout" class="panel-description">Tailored for Executive · Standard detail</span>
          </div>

          <form id="ai-qa-form" class="ai-qa-form" novalidate>
            <label class="sr-only" for="ai-question-input">Ask a natural language question about your filtered data</label>
            <input id="ai-question-input" type="text" class="text-input select-studio" placeholder="Ask a question about this dataset (e.g. Which segment drives the biggest gap or risk?)" maxlength="800" required />
            <button type="submit" id="ai-ask-btn" class="btn btn-primary btn-sm">Ask AI</button>
          </form>

          <div id="ai-suggestions" class="ai-suggestions"></div>

          <div id="ai-loading" class="inline-status-box" hidden>
            <p class="state-caption">Analyzing filtered dataset statistics with Gemini...</p>
          </div>

          <div id="ai-error-box" class="alert-error" role="alert" hidden>
            <span id="ai-error-text"></span>
          </div>

          <div id="ai-response-box" class="ai-response-box" hidden>
            <div class="ai-response-head">
              <span id="ai-response-meta" class="field-label"></span>
              <div class="ai-response-actions">
                <button type="button" id="ai-copy-btn" class="btn btn-secondary btn-sm">Copy</button>
                <button type="button" id="ai-save-note-btn" class="btn btn-secondary btn-sm">Save as Team Note</button>
              </div>
            </div>
            <div id="ai-response-text" class="ai-response-text"></div>
          </div>
        </div>

        <!-- 2. Data Prep & Live Refresh -->
        <div id="context-panel-prep" class="context-panel" data-context-panel="prep" hidden>
          <div class="toolkit-split">
            <form id="prep-form" class="toolkit-block" novalidate>
              <h3 class="toolkit-subhead">Data Preparation Pipeline</h3>
              <p class="panel-description">Non-destructive cleaning rules applied consistently to charts, stats, and table exports.</p>

              <label class="prep-checkbox">
                <input type="checkbox" id="prep-dedup" />
                <span>Remove exact duplicate rows before aggregating</span>
              </label>
              <label class="prep-checkbox">
                <input type="checkbox" id="prep-trim" />
                <span>Trim leading/trailing whitespace and collapse extra spaces</span>
              </label>
              <label class="field-stack">
                <span class="field-label">Missing Value Handling</span>
                <select id="prep-missing-strategy" class="select-input select-studio">
                  <option value="keep">Keep missing cells as blank</option>
                  <option value="drop_rows">Drop rows containing blank values</option>
                  <option value="fill_zero">Fill numeric blanks with 0 (text with Unknown)</option>
                  <option value="fill_median">Impute numeric blanks with column median</option>
                </select>
              </label>
              <div class="toolkit-form-actions">
                <button type="submit" id="prep-save-btn" class="btn btn-primary btn-sm">Apply Prep Rules</button>
                <span id="prep-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
              </div>
              <p id="prep-impact-bar" class="prep-impact-bar tabular-num">No active cleaning transforms — using original rows.</p>
            </form>

            <div class="toolkit-block">
              <h3 class="toolkit-subhead">Live Data Refresh</h3>
              <p id="refresh-source-summary" class="panel-description">Source origin and refresh history for this dataset.</p>
              <dl class="lineage-kv tabular-num">
                <div><dt>Source Type</dt><dd id="refresh-source-type">Upload</dd></div>
                <div><dt>Last Synced</dt><dd id="refresh-last-synced">Initial load</dd></div>
                <div><dt>Refresh Count</dt><dd id="refresh-count-val">0</dd></div>
              </dl>
              <div class="toolkit-form-actions">
                <button type="button" id="live-refresh-btn" class="btn btn-secondary btn-sm">Refresh Live Data</button>
                <span id="refresh-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
              </div>
            </div>
          </div>
        </div>

        <!-- 3. Ethics, Integrity Checks & Source Notes -->
        <div id="context-panel-ethics" class="context-panel" data-context-panel="ethics" hidden>
          <div id="ethics-kpi-strip" class="ethics-kpi-strip tabular-num"></div>

          <div class="ethics-warnings-wrap">
            <h3 class="toolkit-subhead">Automated Integrity &amp; Bias Warnings</h3>
            <div id="ethics-warnings-list" class="ethics-warnings-list"></div>
          </div>

          <form id="ethics-notes-form" class="ethics-notes-form" novalidate>
            <h3 class="toolkit-subhead">Source Provenance &amp; Disclosure Notes</h3>
            <p class="panel-description">Published automatically on shareable story pages so readers see sources and caveats.</p>
            <div class="ethics-form-grid">
              <label class="field-stack">
                <span class="field-label">Primary Data Source / Citation</span>
                <input id="ethics-source-input" type="text" class="text-input select-studio" placeholder="e.g. Internal CRM Q1 Export · Finance Warehouse" maxlength="300" />
              </label>
              <label class="field-stack">
                <span class="field-label">Collection Period</span>
                <input id="ethics-period-input" type="text" class="text-input select-studio" placeholder="e.g. Jan 2024 – Mar 2025" maxlength="120" />
              </label>
              <label class="field-stack">
                <span class="field-label">Known Limitations / Scope Exclusions</span>
                <input id="ethics-limitations-input" type="text" class="text-input select-studio" placeholder="e.g. Excludes pilot accounts under 30 days old" maxlength="600" />
              </label>
              <label class="field-stack">
                <span class="field-label">Bias / Sampling Considerations</span>
                <input id="ethics-bias-input" type="text" class="text-input select-studio" placeholder="e.g. North America accounts represent 45% of sample" maxlength="600" />
              </label>
            </div>
            <div class="toolkit-form-actions">
              <button type="submit" id="ethics-save-btn" class="btn btn-primary btn-sm">Save Disclosure Notes</button>
              <span id="ethics-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
            </div>
          </form>
        </div>

        <!-- 4. Glossary & Team Collaboration Notes -->
        <div id="context-panel-glossary" class="context-panel" data-context-panel="glossary" hidden>
          <div class="subtab-bar">
            <div class="lens-switcher" role="tablist" aria-label="Glossary and team notes">
              <button type="button" role="tab" class="lens-btn is-active" data-collab-subtab="glossary-sub" aria-selected="true">Data Glossary</button>
              <button type="button" role="tab" class="lens-btn" data-collab-subtab="notes-sub" aria-selected="false">Team Notes</button>
            </div>
            <div class="share-quick-links">
              <button type="button" id="copy-slack-btn" class="btn btn-secondary btn-sm"><span id="copy-slack-label">Copy for Slack</span></button>
              <button type="button" id="copy-teams-btn" class="btn btn-secondary btn-sm"><span id="copy-teams-label">Copy for Teams</span></button>
              <a id="share-email-link" href="#" class="btn btn-secondary btn-sm">Email Brief</a>
            </div>
          </div>

          <div id="collab-panel-glossary" data-collab-panel="glossary-sub">
            <form id="glossary-form" class="glossary-form" novalidate>
              <label class="field-stack glossary-col-field">
                <span class="field-label">Column / Metric</span>
                <select id="glossary-column-select" class="select-input select-studio">{glossary_col_opts_html}</select>
              </label>
              <label class="field-stack glossary-def-field">
                <span class="field-label">Plain-language definition</span>
                <input id="glossary-definition-input" type="text" class="text-input select-studio" placeholder="e.g. Annualized recurring contract revenue excluding one-time fees" maxlength="600" />
              </label>
              <label class="field-stack glossary-formula-field">
                <span class="field-label">Formula / Source (optional)</span>
                <input id="glossary-formula-input" type="text" class="text-input select-studio" placeholder="e.g. MRR × 12" maxlength="240" />
              </label>
              <button type="submit" id="glossary-save-btn" class="btn btn-primary btn-sm glossary-submit-btn">Save Term</button>
            </form>
            <div id="glossary-list" class="glossary-grid"></div>
          </div>

          <div id="collab-panel-notes" data-collab-panel="notes-sub" hidden>
            <form id="comment-form" class="comment-form" novalidate>
              <div class="comment-form-row">
                <label class="field-stack comment-author-field">
                  <span class="field-label">Your Name</span>
                  <input id="comment-author-input" type="text" class="text-input select-studio" placeholder="e.g. Priya (Analytics)" maxlength="60" />
                </label>
                <label class="field-stack comment-tag-field">
                  <span class="field-label">Note Type</span>
                  <select id="comment-tag-select" class="select-input select-studio">
                    <option value="Insight">Insight</option>
                    <option value="Action Item">Action Item</option>
                    <option value="Question">Question</option>
                    <option value="Decision">Decision</option>
                  </select>
                </label>
                <label class="field-stack comment-text-field">
                  <span class="field-label">Discussion Note</span>
                  <input id="comment-text-input" type="text" class="text-input select-studio" placeholder="Share an observation, decision, or follow-up for the team..." maxlength="1000" required />
                </label>
                <button type="submit" id="comment-submit-btn" class="btn btn-primary btn-sm comment-submit-btn">Post Note</button>
              </div>
            </form>

            <div id="comments-empty" class="deck-empty-state deck-empty-compact">
              <p class="state-caption">No team notes yet. Post an insight or action item above to align stakeholders.</p>
            </div>
            <div id="comments-list" class="comments-list" hidden></div>
          </div>
        </div>

        <!-- 5. Governance (Role-Based Access, Data Lineage, Audit Log) -->
        <div id="context-panel-governance" class="context-panel" data-context-panel="governance" hidden>
          <div class="toolkit-split">
            <form id="governance-role-form" class="toolkit-block" novalidate>
              <h3 class="toolkit-subhead">Role-Based Access Control</h3>
              <p id="gov-role-notice" class="panel-description">Current session role controls edit and publish permissions server-side.</p>
              <div class="gov-form-grid">
                <label class="field-stack">
                  <span class="field-label">Actor Name</span>
                  <input id="gov-actor-input" type="text" class="text-input select-studio" value="Workspace Owner" maxlength="60" />
                </label>
                <label class="field-stack">
                  <span class="field-label">Workspace Role</span>
                  <select id="gov-role-select" class="select-input select-studio">
                    <option value="admin">Admin (Full Access)</option>
                    <option value="editor">Editor (Edit &amp; Publish)</option>
                    <option value="viewer">Viewer (Read-Only)</option>
                  </select>
                </label>
              </div>
              <label id="gov-passcode-wrap" class="field-stack" hidden>
                <span class="field-label">Admin Passcode</span>
                <input id="gov-passcode-input" type="password" class="text-input select-studio" placeholder="Required to switch to Editor/Admin" autocomplete="off" />
              </label>
              <div class="toolkit-form-actions">
                <button type="submit" id="gov-role-submit" class="btn btn-primary btn-sm">Update Role</button>
                <span id="gov-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
              </div>
            </form>

            <div class="toolkit-block">
              <h3 class="toolkit-subhead">Data Lineage</h3>
              <p class="panel-description">End-to-end provenance from source ingestion through prep transforms and published stories.</p>
              <ol id="lineage-trail" class="lineage-trail tabular-num"></ol>
            </div>
          </div>

          <div class="audit-section">
            <div class="audit-header">
              <h3 class="toolkit-subhead">Activity Audit Log</h3>
              <button type="button" id="export-audit-btn" class="btn btn-secondary btn-sm">Export Audit CSV</button>
            </div>
            <div id="audit-log-list" class="audit-log-list tabular-num"></div>
          </div>
        </div>

        <!-- 6. Impact (Reader Analytics, Feedback, Outcome Tracking) -->
        <div id="context-panel-impact" class="context-panel" data-context-panel="impact" hidden>
          <div id="impact-kpi-strip" class="ethics-kpi-strip tabular-num"></div>

          <div class="toolkit-split">
            <div class="toolkit-block">
              <h3 class="toolkit-subhead">Published Story Engagement</h3>
              <div id="impact-stories-list" class="impact-list tabular-num"></div>
            </div>

            <div class="toolkit-block">
              <h3 class="toolkit-subhead">Reader Feedback</h3>
              <div id="impact-feedback-list" class="impact-list"></div>
            </div>
          </div>

          <div class="outcomes-section">
            <h3 class="toolkit-subhead">Decision &amp; Outcome Tracker</h3>
            <form id="outcome-form" class="outcome-form" novalidate>
              <label class="field-stack">
                <span class="field-label">Decision / Initiative</span>
                <input id="outcome-title-input" type="text" class="text-input select-studio" placeholder="e.g. Shift Q2 marketing spend to Enterprise NA" maxlength="180" required />
              </label>
              <label class="field-stack">
                <span class="field-label">Owner</span>
                <input id="outcome-owner-input" type="text" class="text-input select-studio" placeholder="e.g. RevOps Lead" maxlength="60" />
              </label>
              <label class="field-stack">
                <span class="field-label">Target Metric</span>
                <input id="outcome-metric-input" type="text" class="text-input select-studio" placeholder="e.g. +12% Net Retention" maxlength="120" />
              </label>
              <label class="field-stack">
                <span class="field-label">Status</span>
                <select id="outcome-status-select" class="select-input select-studio">
                  <option value="Proposed">Proposed</option>
                  <option value="In Progress">In Progress</option>
                  <option value="Achieved">Achieved</option>
                  <option value="Paused">Paused</option>
                </select>
              </label>
              <label class="field-stack">
                <span class="field-label">Measured Result</span>
                <input id="outcome-result-input" type="text" class="text-input select-studio" placeholder="e.g. Tracking +8.4% QoQ" maxlength="240" />
              </label>
              <button type="submit" id="outcome-submit-btn" class="btn btn-primary btn-sm">Log Outcome</button>
            </form>
            <div id="outcomes-list" class="outcomes-list"></div>
          </div>
        </div>
      </section>

      <section id="summary-stats-section" class="panel" aria-labelledby="stats-heading">
        <div class="panel-header stats-panel-header">
          <div>
            <h2 id="stats-heading" class="panel-title">Summary Statistics</h2>
            <p id="stats-subtitle" class="panel-description tabular-num">
              Average, median, and total count across filtered rows
            </p>
          </div>
          <div id="stats-column-picker" class="stats-picker" role="group" aria-label="Select numeric columns for summary statistics"></div>
        </div>

        <div id="stats-loading" class="stats-skeleton" aria-live="polite">
          <div class="skeleton-stat"></div>
          <div class="skeleton-stat"></div>
          <div class="skeleton-stat"></div>
        </div>

        <div id="stats-empty" class="stats-empty-state" hidden>
          <p id="stats-empty-title" class="state-title">No numeric columns selected</p>
          <p id="stats-empty-caption" class="state-caption">
            Choose one or more numeric columns above to compute average, median, and count.
          </p>
        </div>

        <div id="stats-grid" class="stats-grid" hidden></div>
      </section>

      <section id="data-table-section" class="panel" aria-labelledby="table-heading">
        <div class="panel-header table-panel-header">
          <div>
            <h2 id="table-heading" class="panel-title">Filtered Data</h2>
            <p id="table-summary" class="panel-description tabular-num">Loading filtered records...</p>
          </div>

          <div class="table-toolbar">
            <label class="sr-only" for="table-search">Search filtered rows</label>
            <div class="search-field">
              <svg class="search-icon" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <circle cx="11" cy="11" r="8" />
                <line x1="21" y1="21" x2="16.65" y2="16.65" />
              </svg>
              <input id="table-search" type="search" class="text-input table-search" placeholder="Search rows..." autocomplete="off" />
            </div>
            <div class="column-dropdown" id="column-dropdown">
              <button type="button" id="column-toggle-btn" class="btn btn-secondary btn-sm column-toggle-btn" aria-haspopup="true" aria-expanded="false" aria-controls="column-toggle-menu">
                <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <rect x="3" y="3" width="18" height="18" rx="2" />
                  <line x1="9" y1="3" x2="9" y2="21" />
                  <line x1="15" y1="3" x2="15" y2="21" />
                </svg>
                <span id="column-toggle-label">Columns</span>
              </button>
              <div id="column-toggle-menu" class="column-menu" role="dialog" aria-label="Toggle table columns" hidden>
                <div class="column-menu-head">
                  <span class="column-menu-title">Visible Columns</span>
                  <button type="button" id="columns-show-all-btn" class="text-button" disabled>Show all</button>
                </div>
                <div id="column-toggle-list" class="column-menu-list"></div>
              </div>
            </div>
            <label class="rows-per-page">
              <span class="sr-only">Rows per page</span>
              <select id="page-size-select" class="select-input select-compact">
                <option value="25" selected>25 rows</option>
                <option value="50">50 rows</option>
                <option value="100">100 rows</option>
              </select>
            </label>
            <button type="button" id="export-csv-btn" class="btn btn-secondary btn-sm" title="Download visible filtered rows as CSV" disabled>
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="7 10 12 15 17 10" />
                <line x1="12" y1="15" x2="12" y2="3" />
              </svg>
              <span>Export CSV</span>
            </button>
          </div>
        </div>

        <div id="table-truncated-note" class="inline-notice" hidden>
          Showing the first 5,000 matching rows returned by the analysis API. Apply filters to narrow down further.
        </div>

        <div id="table-loading" class="table-skeleton" aria-live="polite">
          <div class="skeleton-row"></div>
          <div class="skeleton-row"></div>
          <div class="skeleton-row"></div>
          <div class="skeleton-row"></div>
          <div class="skeleton-row"></div>
        </div>

        <div id="table-error" class="chart-state-box" role="alert" hidden>
          <p class="state-title">Could not load filtered rows</p>
          <p id="table-error-message" class="state-caption"></p>
        </div>

        <div id="table-empty" class="chart-state-box" hidden>
          <p class="state-title">No rows match the current filter or search</p>
          <p class="state-caption">Clear your search query or reset sidebar filters to view dataset records.</p>
          <button type="button" id="table-reset-btn" class="btn btn-secondary">Clear Search &amp; Filters</button>
        </div>

        <div id="table-scroll" class="table-scroll" hidden>
          <table class="data-table">
            <thead id="table-head"></thead>
            <tbody id="table-body"></tbody>
          </table>
        </div>

        <div id="table-pagination" class="pagination-bar" hidden>
          <span id="pagination-status" class="pagination-status tabular-num"></span>
          <div class="pagination-controls">
            <button type="button" id="prev-page-btn" class="btn btn-secondary btn-sm">Previous</button>
            <button type="button" id="next-page-btn" class="btn btn-secondary btn-sm">Next</button>
          </div>
        </div>
      </section>
    </main>
  </div>
</div>

<!-- Share & Embed Modal -->
<div id="share-story-modal" class="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="share-modal-title" hidden>
  <div class="modal-dialog">
    <div class="modal-header">
      <div>
        <h2 id="share-modal-title" class="panel-title">Share &amp; Embed Story</h2>
        <p class="panel-description">Publish a live link or responsive iframe embed tied directly to this dataset</p>
      </div>
      <button type="button" class="icon-btn" data-close-modal="share-story-modal" aria-label="Close share dialog">
        <span aria-hidden="true">&times;</span>
      </button>
    </div>

    <div class="modal-body">
      <label class="field-stack">
        <span class="field-label">Story Subtitle / Context (optional)</span>
        <input id="share-story-subtitle" type="text" class="text-input" placeholder="e.g. Q1 Executive Readout · Prepared for Leadership Review" maxlength="300" />
      </label>

      <div id="share-publish-row" class="share-publish-row">
        <button type="button" id="publish-story-btn" class="btn btn-primary">Publish / Update Snapshot</button>
        <span id="share-status-text" class="panel-description" role="status" aria-live="polite"></span>
      </div>

      <div id="share-output-area" class="share-output-area" hidden>
        <div class="share-field-block">
          <div class="share-field-head">
            <span class="field-label">Shareable Story Microsite Link</span>
            <div class="share-field-actions">
              <a id="share-open-link" href="#" target="_blank" rel="noopener noreferrer" class="text-link">Open Story</a>
              <button type="button" id="copy-share-url-btn" class="btn btn-secondary btn-sm">Copy Link</button>
            </div>
          </div>
          <input id="share-url-input" type="text" class="text-input tabular-num" readonly />
        </div>

        <div class="share-field-block">
          <div class="share-field-head">
            <span class="field-label">Responsive Embed Code (Notion, Confluence, Web)</span>
            <button type="button" id="copy-embed-code-btn" class="btn btn-secondary btn-sm">Copy Embed</button>
          </div>
          <textarea id="share-embed-input" class="text-input embed-textarea tabular-num" rows="3" readonly></textarea>
        </div>
      </div>
    </div>
  </div>
</div>

<!-- Full-Screen Presentation Mode Modal -->
<div id="present-story-modal" class="modal-backdrop modal-backdrop-present" role="dialog" aria-modal="true" aria-labelledby="present-slide-title" hidden>
  <div class="present-dialog">
    <div class="present-topbar">
      <div class="present-meta">
        <span id="present-story-name" class="present-story-name"></span>
        <span class="meta-sep" aria-hidden="true">·</span>
        <span id="present-progress" class="tabular-num">Slide 1 of 1</span>
      </div>
      <div class="present-controls">
        <button type="button" id="present-prev-btn" class="btn btn-secondary btn-sm">Previous (←)</button>
        <button type="button" id="present-next-btn" class="btn btn-primary btn-sm">Next (→)</button>
        <button type="button" class="btn btn-secondary btn-sm" data-close-modal="present-story-modal">Exit (Esc)</button>
      </div>
    </div>

    <div class="present-body">
      <div class="present-head">
        <h2 id="present-slide-title" class="present-slide-title"></h2>
        <p id="present-slide-subtitle" class="panel-description tabular-num"></p>
      </div>
      <div class="present-chart-wrap">
        <div id="present-chart-loading" class="chart-skeleton" hidden>
          <p class="state-caption">Rendering live slide visual...</p>
        </div>
        <div id="present-plotly-chart" class="plotly-canvas"></div>
      </div>
      <div class="present-narrative">
        <p id="present-headline" class="story-headline"></p>
        <div class="story-arc-grid">
          <div class="story-beat">
            <p class="story-beat-label"><span class="story-beat-num tabular-num">01.</span> Signal</p>
            <p id="present-signal" class="story-beat-copy"></p>
          </div>
          <div class="story-beat">
            <p class="story-beat-label"><span class="story-beat-num tabular-num">02.</span> Tension &amp; Context</p>
            <p id="present-tension" class="story-beat-copy"></p>
          </div>
          <div class="story-beat">
            <p class="story-beat-label"><span class="story-beat-num tabular-num">03.</span> So What &amp; Next Action</p>
            <p id="present-action" class="story-beat-copy"></p>
          </div>
        </div>
        <div id="present-note-box" class="reader-note-box" hidden>
          <p class="reader-note-label">Presenter Note</p>
          <p id="present-note-text" class="story-beat-copy"></p>
        </div>
      </div>
    </div>
  </div>
</div>

<script id="dashboard-config" type="application/json">{_safe_json_for_script(client_config)}</script>
"""
    return _render_base(
        title="Data Storyteller — Insight Dashboard",
        body_class="page-dashboard",
        csrf_token=csrf_token,
        content=content,
        head_extra='<script src="https://cdn.plot.ly/plotly-2.35.2.min.js" defer></script>',
        scripts_extra='<script src="/static/dashboard/dashboard.js" defer></script>',
    )


def render_story_reader_html(
    csrf_token: str,
    story: dict,
    glossary: dict,
    is_embed: bool,
    ethics_notes: dict | None = None,
    lineage: dict | None = None,
) -> str:
    e = html.escape
    slides = story.get("slides") or []
    ethics_notes = ethics_notes or {}
    lineage = lineage or {}
    header_html = ""
    if not is_embed:
        dash_href = f"/dashboard/?file={quote(str(story.get('filename', '')))}"
        header_html = f"""
  <header class="topbar">
    <a href="/" class="brand-wordmark">
      <img src="/static/dashboard/favicon.svg" alt="Data Storyteller mark" class="brand-icon" width="28" height="28" />
      <span>Data Storyteller</span>
    </a>
    <div class="reader-header-meta">
      <span class="reader-source-label">Live Dataset: {e(str(story.get('original_name', '')))}</span>
    </div>
    <div class="topbar-actions">
      <button type="button" id="contrast-toggle-btn" class="btn btn-secondary btn-sm contrast-toggle-btn" aria-pressed="false">Contrast</button>
      <a href="{e(dash_href)}" class="btn btn-primary btn-sm">Explore in Dashboard</a>
    </div>
  </header>"""

    subtitle_html = f'<p class="reader-subtitle">{e(str(story.get("subtitle", "")))}</p>' if story.get("subtitle") else ""

    glossary_html = ""
    if not is_embed and glossary:
        items_html = "".join(
            f"""
        <div class="reader-glossary-item">
          <dt class="glossary-term">{e(str(col))}</dt>
          <dd class="glossary-def">{e(str(info.get('definition', '')))}</dd>
          {f'<dd class="glossary-formula tabular-num">{e(str(info.get("formula", "")))}</dd>' if info.get('formula') else ''}
        </div>"""
            for col, info in glossary.items()
            if isinstance(info, dict)
        )
        glossary_html = f"""
    <section class="panel reader-glossary-panel" aria-labelledby="reader-glossary-title">
      <div class="panel-header">
        <div>
          <h2 id="reader-glossary-title" class="panel-title">Data Glossary</h2>
          <p class="panel-description">Key definitions and formulas referenced in this story</p>
        </div>
      </div>
      <dl class="reader-glossary-grid">{items_html}</dl>
    </section>"""

    ethics_html = ""
    has_ethics = any(
        bool(ethics_notes.get(k))
        for k in ("source_citation", "collection_period", "limitations", "bias_notes")
    )
    if not is_embed and (has_ethics or lineage.get("source_type")):
        rows_eth = []
        if ethics_notes.get("source_citation"):
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Source Citation</dt><dd class="glossary-def">{e(str(ethics_notes["source_citation"]))}</dd></div>')
        if ethics_notes.get("collection_period"):
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Collection Period</dt><dd class="glossary-def">{e(str(ethics_notes["collection_period"]))}</dd></div>')
        if ethics_notes.get("limitations"):
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Known Limitations</dt><dd class="glossary-def">{e(str(ethics_notes["limitations"]))}</dd></div>')
        if ethics_notes.get("bias_notes"):
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Bias &amp; Sampling Notes</dt><dd class="glossary-def">{e(str(ethics_notes["bias_notes"]))}</dd></div>')
        if lineage.get("source_type"):
            src_lbl = str(lineage.get("source_type", "upload")).replace("_", " ").title()
            ref_lbl = f" · Last refreshed {lineage.get('last_refreshed_at', '')[:10]}" if lineage.get("last_refreshed_at") else ""
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Provenance</dt><dd class="glossary-def tabular-num">{e(src_lbl)}{e(ref_lbl)}</dd></div>')
        ethics_html = f"""
    <section class="panel reader-glossary-panel" aria-labelledby="reader-ethics-title">
      <div class="panel-header">
        <div>
          <h2 id="reader-ethics-title" class="panel-title">Source Notes &amp; Transparency</h2>
          <p class="panel-description">Dataset provenance, limitations, and methodology context</p>
        </div>
      </div>
      <dl class="reader-glossary-grid">{''.join(rows_eth)}</dl>
    </section>"""

    feedback_html = ""
    if not is_embed:
        feedback_html = """
    <section class="panel reader-feedback-panel" aria-labelledby="reader-feedback-title">
      <div class="panel-header">
        <div>
          <h2 id="reader-feedback-title" class="panel-title">Reader Feedback</h2>
          <p class="panel-description">Let the story author know if these insights were clear and actionable</p>
        </div>
      </div>
      <form id="reader-feedback-form" class="reader-feedback-form" novalidate>
        <div class="feedback-sentiment-group" role="group" aria-label="Story clarity rating">
          <button type="button" class="btn btn-secondary btn-sm feedback-choice is-active" data-feedback-sentiment="helpful" aria-pressed="true">Clear &amp; Actionable</button>
          <button type="button" class="btn btn-secondary btn-sm feedback-choice" data-feedback-sentiment="needs_context" aria-pressed="false">Needs More Context</button>
        </div>
        <input id="reader-feedback-name" type="text" class="text-input select-studio" placeholder="Your name (optional)" maxlength="60" />
        <input id="reader-feedback-comment" type="text" class="text-input select-studio" placeholder="Optional takeaway, question, or decision triggered by this story..." maxlength="600" />
        <button type="submit" id="reader-feedback-submit" class="btn btn-primary btn-sm">Submit Feedback</button>
        <span id="reader-feedback-status" class="deck-status-msg" role="status" aria-live="polite"></span>
      </form>
    </section>"""

    story_payload = {
        "story": story,
        "glossary": glossary,
        "ethics_notes": ethics_notes,
        "lineage": lineage,
        "is_embed": is_embed,
    }
    content = f"""
<div class="reader-shell{" is-embed" if is_embed else ""}">
  {header_html}
  <main id="main-content" class="reader-main">
    <section class="reader-hero">
      <div>
        <p class="dataset-eyebrow">Published Data Story</p>
        <h1 class="reader-title">{e(str(story.get('title', 'Data Story')))}</h1>
        {subtitle_html}
      </div>
      <div class="reader-controls">
        <span id="reader-progress" class="reader-progress tabular-num">Slide 1 of {len(slides)}</span>
        <div class="reader-nav-group">
          <button type="button" id="reader-prev-btn" class="btn btn-secondary btn-sm">Previous</button>
          <button type="button" id="reader-next-btn" class="btn btn-primary btn-sm">Next Slide</button>
        </div>
      </div>
    </section>

    <div id="reader-slide-tabs" class="reader-slide-tabs" role="tablist" aria-label="Story slides"></div>

    <section class="panel reader-stage-panel" aria-live="polite">
      <div class="panel-header reader-slide-header">
        <div>
          <h2 id="reader-slide-title" class="panel-title">Loading slide...</h2>
          <p id="reader-slide-meta" class="panel-description tabular-num"></p>
        </div>
        <span id="reader-slide-lens" class="reader-lens-label"></span>
      </div>

      <div class="reader-stage-body">
        <div class="reader-chart-wrap">
          <div id="reader-chart-loading" class="chart-skeleton">
            <div class="skeleton-bars">
              <span class="skeleton-bar" style="height: 45%"></span>
              <span class="skeleton-bar" style="height: 78%"></span>
              <span class="skeleton-bar" style="height: 60%"></span>
              <span class="skeleton-bar" style="height: 85%"></span>
            </div>
            <p class="state-caption">Loading live chart from dataset...</p>
          </div>
          <div id="reader-chart-error" class="chart-state-box" role="alert" hidden>
            <p class="state-title">Unable to load slide chart</p>
            <p id="reader-chart-error-msg" class="state-caption"></p>
          </div>
          <div id="reader-plotly-chart" class="plotly-canvas" hidden></div>
        </div>

        <div class="reader-narrative-band">
          <p id="reader-headline" class="story-headline"></p>
          <div class="story-arc-grid">
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">01.</span> Signal</p>
              <p id="reader-signal" class="story-beat-copy"></p>
            </div>
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">02.</span> Tension &amp; Context</p>
              <p id="reader-tension" class="story-beat-copy"></p>
            </div>
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">03.</span> So What &amp; Next Action</p>
              <p id="reader-action" class="story-beat-copy"></p>
            </div>
          </div>
          <div id="reader-note-box" class="reader-note-box" hidden>
            <p class="reader-note-label">Author Note</p>
            <p id="reader-note-text" class="story-beat-copy"></p>
          </div>
        </div>
      </div>
    </section>
    {glossary_html}
    {ethics_html}
    {feedback_html}
  </main>
</div>
<script id="story-reader-config" type="application/json">{_safe_json_for_script(story_payload)}</script>
"""
    return _render_base(
        title=f"{story.get('title', 'Data Story')} — Data Storyteller",
        body_class="page-story-embed" if is_embed else "page-story-reader",
        csrf_token=csrf_token,
        content=content,
        head_extra='<script src="https://cdn.plot.ly/plotly-2.35.2.min.js" defer></script>',
        scripts_extra='<script src="/static/dashboard/story_reader.js" defer></script>',
    )
