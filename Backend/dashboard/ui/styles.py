"""Custom Data Storyteller design system and layout stylesheet served from Python."""

from __future__ import annotations

STYLESHEET: str = """:root {
  --bg-canvas: #f5f7fb;
  --bg-surface: #ffffff;
  --bg-sidebar: #f8fafd;
  --bg-subtle: #f8fafc;
  --bg-muted: #eef2f7;
  --bg-hover: #eff6ff;

  --border-hairline: #e2e8f0;
  --border-strong: #cbd5e1;

  --text-primary: #0f172a;
  --text-secondary: #475569;
  --text-muted: #64748b;

  --brand-navy: #111943;
  --brand-navy-hover: #1b2868;
  --accent-primary: #1d4ed8;
  --accent-primary-hover: #1e40af;
  --accent-primary-soft: rgba(29, 78, 216, 0.1);
  --accent-amber: #d97706;
  --accent-error: #dc2626;
  --accent-error-bg: #fef2f2;
  --accent-error-border: #fecaca;
  --accent-warn-bg: #fffbeb;
  --accent-warn-border: #fde68a;
  --accent-warn-text: #92400e;

  --shadow-panel: 0 1px 2px rgba(15, 23, 42, 0.04), 0 12px 32px -12px rgba(17, 25, 67, 0.09);
  --shadow-control: 0 1px 2px rgba(15, 23, 42, 0.05);

  --font-display: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  --font-body: "DM Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;

  --radius-sm: 8px;
  --radius-md: 14px;
  --radius-lg: 18px;
  --topbar-height: 64px;
  --sidebar-width: 284px;
  --ease-snappy: cubic-bezier(0.16, 1, 0.3, 1);
}

*,
*::before,
*::after {
  box-sizing: border-box;
}

html {
  font-family: var(--font-body);
  color: var(--text-primary);
  background: var(--bg-canvas);
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  scroll-behavior: smooth;
}

body {
  margin: 0;
  min-height: 100vh;
  background:
    radial-gradient(1200px 520px at 8% -10%, rgba(29, 78, 216, 0.07), transparent 62%),
    radial-gradient(960px 440px at 92% -6%, rgba(245, 158, 11, 0.065), transparent 58%),
    var(--bg-canvas);
  color: var(--text-primary);
  font-size: 14px;
  line-height: 1.5;
}

h1,
h2,
h3 {
  margin: 0;
  font-family: var(--font-display);
  color: var(--text-primary);
  letter-spacing: -0.025em;
}

p,
figure {
  margin: 0;
}

a {
  color: inherit;
  text-decoration: none;
}

button,
input,
select {
  font: inherit;
}

:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 2px;
}

[hidden] {
  display: none !important;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.tabular-num {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

.meta-sep {
  color: var(--border-strong);
  user-select: none;
}

/* Top Bar Contract: 3 zones, crisp single-line controls */
.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  height: var(--topbar-height);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 32px;
  padding: 0 32px;
  background: rgba(255, 255, 255, 0.88);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--border-hairline);
}

.topbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.brand-wordmark {
  display: inline-flex;
  align-items: center;
  gap: 11px;
  font-family: var(--font-display);
  font-size: 16.5px;
  font-weight: 800;
  letter-spacing: -0.03em;
  color: var(--brand-navy);
  white-space: nowrap;
  flex-shrink: 0;
}

.brand-icon {
  display: block;
  border-radius: 8px;
  border: 1px solid var(--border-hairline);
  box-shadow: 0 1px 2px rgba(17, 25, 67, 0.08);
}

.topbar-nav {
  display: flex;
  align-items: center;
  gap: 28px;
}

.nav-link {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--text-secondary);
  white-space: nowrap;
  flex-shrink: 0;
  padding: 6px 0;
  border-bottom: 2px solid transparent;
  transition: color 150ms var(--ease-snappy), border-color 150ms var(--ease-snappy);
}

.nav-link:hover,
.nav-link.is-active {
  color: var(--brand-navy);
  border-bottom-color: var(--accent-primary);
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
}

/* Buttons */
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 40px;
  padding: 8px 18px;
  border-radius: var(--radius-sm);
  border: 1px solid transparent;
  font-size: 13.5px;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition:
    background-color 160ms var(--ease-snappy),
    border-color 160ms var(--ease-snappy),
    color 160ms var(--ease-snappy),
    transform 160ms var(--ease-snappy),
    box-shadow 160ms var(--ease-snappy),
    opacity 160ms var(--ease-snappy);
}

.btn:disabled {
  opacity: 0.42;
  cursor: not-allowed;
}

.btn-primary {
  background: var(--brand-navy);
  color: #ffffff;
  box-shadow: 0 2px 6px rgba(17, 25, 67, 0.2);
}

.btn-primary:hover:not(:disabled) {
  background: var(--accent-primary);
  transform: translateY(-1px);
  box-shadow: 0 6px 16px -4px rgba(29, 78, 216, 0.35);
}

.btn-primary:active:not(:disabled) {
  transform: translateY(0);
}

.btn-secondary {
  background: var(--bg-surface);
  color: var(--text-primary);
  border-color: var(--border-strong);
  box-shadow: var(--shadow-control);
}

.btn-secondary:hover:not(:disabled) {
  background: var(--bg-subtle);
  border-color: var(--text-muted);
}

.btn-lg {
  min-height: 46px;
  padding: 11px 24px;
  font-size: 14.5px;
}

.btn-sm {
  min-height: 36px;
  padding: 6px 14px;
  font-size: 13px;
}

.btn-block {
  width: 100%;
}

.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-hairline);
  background: var(--bg-surface);
  color: var(--text-primary);
  cursor: pointer;
}

.icon-btn:hover {
  background: var(--bg-muted);
}

.text-button,
.text-link {
  background: none;
  border: none;
  padding: 4px 2px;
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-primary);
  cursor: pointer;
  white-space: nowrap;
  transition: color 150ms var(--ease-snappy), opacity 150ms var(--ease-snappy);
}

.text-button:hover:not(:disabled),
.text-link:hover {
  color: var(--brand-navy);
  text-decoration: underline;
}

.text-button:disabled {
  color: var(--text-muted);
  opacity: 0.48;
  cursor: not-allowed;
}

/* Panels (single-elevation crisp hairline surfaces) */
.panel {
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-panel);
  scroll-margin-top: calc(var(--topbar-height) + 18px);
}

.panel-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 20px 24px;
  border-bottom: 1px solid var(--border-hairline);
}

.panel-header > * {
  min-width: 0;
}

.panel-title {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.25;
}

.panel-description {
  margin-top: 4px;
  font-size: 13px;
  color: var(--text-secondary);
}

/* Landing Page — Editorial Asymmetric Split */
.landing-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.landing-main {
  flex: 1;
  width: 100%;
  max-width: 1220px;
  margin: 0 auto;
  padding: 56px 32px 84px;
  display: flex;
  flex-direction: column;
  gap: 52px;
}

.landing-split {
  display: grid;
  grid-template-columns: minmax(0, 1.06fr) minmax(0, 0.94fr);
  gap: 44px;
  align-items: stretch;
}

.landing-pitch {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 24px;
}

.landing-kicker {
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-primary);
  letter-spacing: -0.01em;
}

.landing-title {
  margin-top: 10px;
  font-size: clamp(2.35rem, 4vw, 3.45rem);
  font-weight: 800;
  line-height: 1.06;
  letter-spacing: -0.035em;
  color: var(--brand-navy);
  text-wrap: balance;
}

.landing-subtitle {
  margin-top: 16px;
  font-size: 15.5px;
  line-height: 1.65;
  color: var(--text-secondary);
  max-width: 54ch;
}

/* Custom Editorial Data Preview Graphic */
.hero-visual {
  margin-top: 8px;
  border-radius: var(--radius-md);
  background: linear-gradient(155deg, #111943 0%, #17255a 60%, #1e3170 100%);
  color: #f8fafc;
  padding: 20px 22px 18px;
  box-shadow: 0 18px 36px -14px rgba(17, 25, 67, 0.38);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.hero-visual-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.hero-visual-title {
  font-family: var(--font-display);
  font-size: 13.5px;
  font-weight: 700;
  color: #ffffff;
}

.hero-visual-meta {
  font-size: 11.5px;
  color: rgba(226, 232, 240, 0.78);
}

.hero-visual-svg {
  width: 100%;
  height: auto;
  display: block;
}

.hero-visual-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid rgba(255, 255, 255, 0.12);
  font-size: 11.5px;
  color: rgba(226, 232, 240, 0.82);
}

.hero-sep {
  color: rgba(255, 255, 255, 0.28);
}

.upload-panel {
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.upload-panel .panel-header {
  flex-direction: column;
  align-items: stretch;
  gap: 12px;
}

.resume-session-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  min-width: 0;
  width: fit-content;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid rgba(29, 78, 216, 0.22);
  background: #f5f9ff;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--accent-primary);
  text-decoration: none;
  transition:
    background-color 150ms var(--ease-snappy),
    border-color 150ms var(--ease-snappy),
    color 150ms var(--ease-snappy);
}

.resume-session-link:hover {
  background: #eaf2ff;
  border-color: rgba(29, 78, 216, 0.42);
  color: var(--brand-navy);
  text-decoration: none;
}

.resume-session-prefix {
  flex-shrink: 0;
}

.resume-session-filename {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.resume-session-arrow {
  flex-shrink: 0;
  opacity: 0.78;
}

.upload-form {
  flex: 1;
  padding: 24px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 20px;
}

.dropzone {
  flex: 1;
  min-height: 256px;
  border: 1.5px dashed var(--border-strong);
  border-radius: var(--radius-md);
  background:
    radial-gradient(circle at 1px 1px, rgba(148, 163, 184, 0.25) 1px, transparent 0) 0 0 / 22px 22px,
    var(--bg-subtle);
  padding: 40px 24px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 12px;
  cursor: pointer;
  transition:
    border-color 160ms var(--ease-snappy),
    background-color 160ms var(--ease-snappy),
    transform 160ms var(--ease-snappy);
}

.dropzone:hover,
.dropzone.is-dragover {
  border-color: var(--accent-primary);
  background:
    radial-gradient(circle at 1px 1px, rgba(29, 78, 216, 0.16) 1px, transparent 0) 0 0 / 22px 22px,
    var(--bg-hover);
}

.dropzone-mark {
  width: 56px;
  height: 56px;
  border-radius: 14px;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  box-shadow: 0 4px 14px -4px rgba(17, 25, 67, 0.14);
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--accent-primary);
  transition: transform 160ms var(--ease-snappy), border-color 160ms var(--ease-snappy);
}

.dropzone:hover .dropzone-mark,
.dropzone.is-dragover .dropzone-mark {
  transform: translateY(-2px);
  border-color: rgba(29, 78, 216, 0.35);
}

.dropzone-primary {
  font-family: var(--font-display);
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary);
}

.dropzone-meta {
  font-size: 13px;
  color: var(--text-muted);
  max-width: 38ch;
}

.selected-file-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 16px;
  border: 1px solid rgba(29, 78, 216, 0.25);
  border-radius: var(--radius-sm);
  background: #f5f9ff;
}

.selected-file-info {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
  font-size: 13.5px;
  color: var(--text-secondary);
}

.selected-file-icon {
  color: var(--accent-primary);
  flex-shrink: 0;
}

.selected-file-name {
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.upload-actions-vertical {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.upload-hint {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text-muted);
  text-align: center;
}

.story-pillars {
  display: flex;
  flex-direction: column;
  gap: 28px;
  padding-top: 32px;
  border-top: 1px solid var(--border-hairline);
}

.story-pillars-head {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-width: 72ch;
}

.story-pillars-kicker {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--accent-primary);
}

.story-pillars-lead {
  font-size: 16px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.story-pillars-lead strong {
  color: var(--brand-navy);
  font-weight: 700;
}

.capability-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 28px;
}

.capability-strip-4 {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.capability-item {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 16px;
  border-top: 1px solid var(--border-hairline);
}

.capability-index {
  font-size: 12px;
  font-weight: 500;
  color: var(--accent-amber);
}

.capability-title {
  font-size: 15px;
  font-weight: 700;
  color: var(--brand-navy);
}

.capability-copy {
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--text-secondary);
}

@media (max-width: 1020px) {
  .capability-strip-4 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.alert-error {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--accent-error-border);
  background: var(--accent-error-bg);
  color: var(--accent-error);
  font-size: 13.5px;
  font-weight: 500;
}

/* Dashboard Workspace Layout */
.app-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.workspace-body {
  flex: 1;
  display: grid;
  grid-template-columns: var(--sidebar-width) minmax(0, 1fr);
  min-height: calc(100vh - var(--topbar-height));
}

/* Search Input with Embedded Icon */
.search-field {
  position: relative;
  display: flex;
  align-items: center;
}

.search-icon {
  position: absolute;
  left: 12px;
  color: var(--text-muted);
  pointer-events: none;
  flex-shrink: 0;
}

.search-field .text-input {
  padding-left: 34px;
}

.search-field-compact .search-icon {
  left: 10px;
}

.search-input-compact {
  min-height: 36px;
  padding: 6px 10px 6px 30px;
  font-size: 12.5px;
  background: var(--bg-surface);
}

/* Sidebar */
.sidebar {
  position: sticky;
  top: var(--topbar-height);
  height: calc(100vh - var(--topbar-height));
  background: var(--bg-sidebar);
  border-right: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.sidebar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px 14px;
  border-bottom: 1px solid var(--border-hairline);
  background: var(--bg-surface);
}

.sidebar-title {
  font-size: 14.5px;
  font-weight: 700;
  color: var(--brand-navy);
}

.sidebar-subtitle {
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-muted);
}

.sidebar-search-wrap {
  padding: 12px 16px;
  border-bottom: 1px solid var(--border-hairline);
  background: rgba(255, 255, 255, 0.72);
}

.sidebar-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 18px 20px 36px;
  display: flex;
  flex-direction: column;
  gap: 26px;
}

.sidebar-scroll::-webkit-scrollbar {
  width: 6px;
}

.sidebar-scroll::-webkit-scrollbar-thumb {
  background: var(--border-strong);
  border-radius: 999px;
}

.sidebar-empty {
  font-size: 13px;
  color: var(--text-muted);
}

.sidebar-note {
  margin-top: 4px;
  padding: 2px 6px;
  font-size: 11.5px;
  color: var(--text-muted);
}

.filter-section {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.filter-section-heading {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--text-muted);
  letter-spacing: 0.03em;
}

.filter-section-heading::after {
  content: "";
  flex: 1;
  height: 1px;
  background: var(--border-hairline);
}

.filter-group {
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.filter-group:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

.filter-group-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.filter-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.range-readout,
.category-count {
  font-size: 11.5px;
  color: var(--text-secondary);
  white-space: nowrap;
  flex-shrink: 0;
  transition: color 140ms var(--ease-snappy);
}

.filter-group.is-active .range-readout,
.filter-group.is-active .category-count {
  color: var(--accent-primary);
  font-weight: 600;
}

/* Dual Min-Max Range Slider */
.dual-range {
  position: relative;
  height: 28px;
  display: flex;
  align-items: center;
}

.dual-range-track,
.dual-range-fill {
  position: absolute;
  height: 5px;
  border-radius: 999px;
  pointer-events: none;
}

.dual-range-track {
  left: 0;
  right: 0;
  background: #dbe3ee;
}

.dual-range-fill {
  left: 0%;
  right: 0%;
  background: linear-gradient(90deg, var(--brand-navy), var(--accent-primary));
}

.dual-range-input {
  position: absolute;
  left: 0;
  width: 100%;
  margin: 0;
  background: transparent;
  pointer-events: none;
  appearance: none;
  -webkit-appearance: none;
  height: 28px;
}

.dual-range-input::-webkit-slider-thumb {
  pointer-events: auto;
  appearance: none;
  -webkit-appearance: none;
  width: 17px;
  height: 17px;
  border-radius: 50%;
  background: #ffffff;
  border: 2.5px solid var(--accent-primary);
  box-shadow: 0 1px 4px rgba(17, 25, 67, 0.24);
  cursor: pointer;
  transition: transform 120ms var(--ease-snappy), box-shadow 120ms var(--ease-snappy);
}

.dual-range-input::-webkit-slider-thumb:hover {
  transform: scale(1.14);
  box-shadow: 0 0 0 5px var(--accent-primary-soft);
}

.dual-range-input::-moz-range-thumb {
  pointer-events: auto;
  width: 17px;
  height: 17px;
  border-radius: 50%;
  background: #ffffff;
  border: 2.5px solid var(--accent-primary);
  box-shadow: 0 1px 4px rgba(17, 25, 67, 0.24);
  cursor: pointer;
}

.dual-range-input:disabled::-webkit-slider-thumb,
.dual-range-input:disabled::-moz-range-thumb {
  border-color: var(--border-strong);
  cursor: not-allowed;
}

.range-bounds {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: var(--text-muted);
}

/* Custom Checkboxes (Sidebar & Column Menu) */
.checkbox-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.checkbox-extra {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.checkbox-item,
.column-menu-item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 5px 7px;
  border-radius: 6px;
  cursor: pointer;
  transition: background-color 120ms var(--ease-snappy);
}

.checkbox-item:hover,
.column-menu-item:hover {
  background: rgba(29, 78, 216, 0.06);
}

.checkbox-item input[type="checkbox"],
.column-menu-item input[type="checkbox"] {
  appearance: none;
  -webkit-appearance: none;
  width: 16px;
  height: 16px;
  margin: 0;
  border-radius: 4px;
  border: 1.5px solid var(--border-strong);
  background: var(--bg-surface);
  display: inline-grid;
  place-content: center;
  flex-shrink: 0;
  cursor: pointer;
  transition:
    background-color 140ms var(--ease-snappy),
    border-color 140ms var(--ease-snappy),
    box-shadow 140ms var(--ease-snappy);
}

.checkbox-item input[type="checkbox"]:hover,
.column-menu-item input[type="checkbox"]:hover {
  border-color: var(--accent-primary);
}

.checkbox-item input[type="checkbox"]:checked,
.column-menu-item input[type="checkbox"]:checked {
  background: var(--accent-primary);
  border-color: var(--accent-primary);
}

.checkbox-item input[type="checkbox"]:checked::before,
.column-menu-item input[type="checkbox"]:checked::before {
  content: "";
  width: 9px;
  height: 9px;
  background-color: #ffffff;
  clip-path: polygon(14% 48%, 0 62%, 42% 100%, 100% 22%, 86% 10%, 40% 72%);
}

.checkbox-text,
.column-menu-text {
  font-size: 13px;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.expand-toggle {
  align-self: flex-start;
  margin-top: 4px;
  font-size: 12px;
}

/* Main Dashboard Column */
.workspace-main {
  min-width: 0;
  padding: 26px 32px 64px;
  display: flex;
  flex-direction: column;
  gap: 24px;
}

/* Midnight-Navy Dataset Overview Banner */
.dataset-hero {
  border-radius: var(--radius-lg);
  background:
    radial-gradient(640px 260px at 88% -25%, rgba(59, 130, 246, 0.28), transparent 62%),
    radial-gradient(480px 220px at 14% 120%, rgba(245, 158, 11, 0.16), transparent 60%),
    linear-gradient(145deg, #0f173d 0%, #162358 55%, #1d3172 100%);
  color: #f8fafc;
  padding: 24px 28px;
  box-shadow: 0 18px 36px -16px rgba(15, 23, 61, 0.42);
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 24px;
}

.dataset-hero-info {
  min-width: 0;
  flex: 1 1 300px;
}

.dataset-eyebrow {
  font-size: 12px;
  font-weight: 600;
  color: #fbbf24;
  letter-spacing: 0.01em;
  margin-bottom: 5px;
}

.dataset-name {
  font-size: clamp(1.35rem, 2.2vw, 1.7rem);
  font-weight: 800;
  line-height: 1.18;
  color: #ffffff;
  letter-spacing: -0.02em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dataset-filter-note {
  margin-top: 6px;
  font-size: 13px;
  color: rgba(226, 232, 240, 0.8);
}

.dataset-kpis {
  display: flex;
  align-items: stretch;
  flex-wrap: wrap;
  gap: 22px;
}

.dataset-kpi {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 3px;
  padding-left: 22px;
  border-left: 1px solid rgba(255, 255, 255, 0.14);
}

.dataset-kpi:first-child {
  padding-left: 0;
  border-left: none;
}

.dataset-kpi-rows {
  min-width: 152px;
}

.dataset-kpi-label {
  font-family: var(--font-body);
  font-size: 11.5px;
  font-weight: 500;
  color: rgba(203, 213, 225, 0.82);
}

.dataset-kpi-value {
  font-size: 16px;
  font-weight: 500;
  color: #ffffff;
  letter-spacing: 0.01em;
}

.dataset-kpi-value strong {
  color: #ffffff;
  font-weight: 600;
}

.dataset-kpi-denom {
  font-size: 12.5px;
  color: rgba(203, 213, 225, 0.72);
}

.coverage-track {
  margin-top: 5px;
  height: 4px;
  width: 100%;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.16);
  overflow: hidden;
}

.coverage-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #60a5fa, #fbbf24);
  transition: width 240ms var(--ease-snappy);
}

/* Unified Visualization Studio */
.studio-panel {
  overflow: hidden;
}

.studio-header {
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
}

.studio-title-group {
  min-width: 0;
}

.chart-type-tabs {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  padding: 4px;
  border-radius: 10px;
  background: var(--bg-muted);
  border: 1px solid rgba(203, 213, 225, 0.6);
}

.chart-tab {
  min-height: 32px;
  padding: 5px 12px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12.5px;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition:
    background-color 140ms var(--ease-snappy),
    color 140ms var(--ease-snappy),
    box-shadow 140ms var(--ease-snappy);
}

.chart-tab:hover {
  color: var(--brand-navy);
}

.chart-tab.is-active {
  background: var(--bg-surface);
  color: var(--brand-navy);
  border-color: var(--border-hairline);
  box-shadow: 0 1px 3px rgba(17, 25, 67, 0.1);
}

.studio-controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px 20px;
  padding: 14px 24px;
  background: var(--bg-subtle);
  border-bottom: 1px solid var(--border-hairline);
}

.studio-axis-group {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  flex: 1 1 420px;
  min-width: 0;
}

.axis-field {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1 1 180px;
  min-width: 0;
}

.axis-label {
  font-size: 12px;
  font-weight: 700;
  color: var(--text-muted);
  white-space: nowrap;
  flex-shrink: 0;
}

.select-input,
.text-input {
  width: 100%;
  min-height: 40px;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 13.5px;
  box-shadow: var(--shadow-control);
  transition: border-color 150ms var(--ease-snappy), box-shadow 150ms var(--ease-snappy);
}

.select-studio {
  min-height: 36px;
  padding: 6px 10px;
  font-size: 13px;
}

.select-input:hover,
.text-input:hover {
  border-color: var(--text-muted);
}

.select-input:focus,
.text-input:focus {
  border-color: var(--accent-primary);
  box-shadow: 0 0 0 3px var(--accent-primary-soft);
  outline: none;
}

.select-compact {
  width: auto;
  min-width: 104px;
  min-height: 36px;
  padding: 6px 10px;
  font-size: 13px;
}

.swap-btn {
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  color: var(--text-secondary);
  transition:
    color 140ms var(--ease-snappy),
    background-color 140ms var(--ease-snappy),
    transform 160ms var(--ease-snappy);
}

.swap-btn:hover {
  color: var(--accent-primary);
  background: var(--bg-hover);
  border-color: rgba(29, 78, 216, 0.3);
}

.studio-controls-right {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-shrink: 0;
}

.studio-hint {
  font-size: 12.5px;
  color: var(--text-muted);
  max-width: 36ch;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* Chart Stage */
.chart-stage {
  padding: 20px 24px 24px;
  min-height: 446px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.plotly-canvas {
  width: 100%;
  min-height: 416px;
}

.chart-skeleton {
  height: 416px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 18px;
}

.skeleton-bars {
  display: flex;
  align-items: flex-end;
  gap: 14px;
  height: 180px;
  width: min(420px, 100%);
  padding: 0 24px;
}

.skeleton-bar {
  flex: 1;
  border-radius: 5px 5px 0 0;
  background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%);
  background-size: 200% 100%;
  animation: shimmer 1.4s ease-in-out infinite;
}

.chart-state-box,
.stats-empty-state {
  min-height: 180px;
  padding: 32px 24px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 10px;
}

.state-title {
  font-family: var(--font-display);
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
}

.state-caption {
  font-size: 13.5px;
  color: var(--text-secondary);
  max-width: 48ch;
}

/* Signal Spotlight Toggle */
.spotlight-btn.is-active {
  background: #fffbeb;
  border-color: #f59e0b;
  color: #92400e;
}

.spotlight-btn.is-active:hover:not(:disabled) {
  background: #fef3c7;
  border-color: #d97706;
}

/* Data Story Band (3-Beat Narrative Arc + Stakeholder Lens) */
.chart-summary-band {
  padding: 22px 24px 24px;
  background: #f8fafd;
  border-top: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.chart-summary-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px 16px;
}

.story-heading-group {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
}

.chart-summary-title {
  font-size: 14.5px;
  font-weight: 800;
  color: var(--brand-navy);
}

.chart-summary-meta {
  font-size: 12px;
  color: var(--text-muted);
}

.story-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.lens-switcher {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 3px;
  border-radius: 9px;
  background: var(--bg-muted);
  border: 1px solid rgba(203, 213, 225, 0.55);
}

.lens-btn {
  min-height: 30px;
  padding: 4px 11px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color 140ms var(--ease-snappy),
    color 140ms var(--ease-snappy),
    box-shadow 140ms var(--ease-snappy);
}

.lens-btn:hover {
  color: var(--brand-navy);
}

.lens-btn.is-active {
  background: var(--bg-surface);
  color: var(--brand-navy);
  border-color: var(--border-hairline);
  box-shadow: 0 1px 2px rgba(17, 25, 67, 0.08);
}

.copy-story-btn {
  min-height: 36px;
  gap: 6px;
  padding: 6px 12px;
  font-size: 12.5px;
}

.story-headline {
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 700;
  line-height: 1.38;
  letter-spacing: -0.02em;
  color: var(--brand-navy);
  max-width: 78ch;
  text-wrap: balance;
}

.story-arc-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 20px;
  padding-top: 14px;
  border-top: 1px solid var(--border-hairline);
}

.story-beat {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-left: 20px;
  border-left: 1px solid var(--border-hairline);
  min-width: 0;
}

.story-beat:first-child {
  padding-left: 0;
  border-left: none;
}

.story-beat-label {
  font-family: var(--font-display);
  font-size: 12.5px;
  font-weight: 700;
  color: var(--brand-navy);
}

.story-beat-num {
  color: var(--accent-amber);
  font-weight: 600;
  margin-right: 4px;
}

.story-beat-copy {
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.story-beat-copy strong {
  color: var(--text-primary);
  font-weight: 600;
}

.chart-summary-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--border-hairline);
}

.chart-summary-metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding-left: 16px;
  border-left: 1px solid var(--border-hairline);
  min-width: 0;
}

.chart-summary-metric:first-child {
  padding-left: 0;
  border-left: none;
}

.chart-summary-metric-label {
  font-family: var(--font-body);
  font-size: 11.5px;
  font-weight: 500;
  color: var(--text-muted);
}

.chart-summary-metric-value {
  font-size: 16.5px;
  font-weight: 600;
  color: var(--brand-navy);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chart-summary-metric-value.is-accent {
  color: var(--accent-primary);
}

.chart-summary-metric-sub {
  font-family: var(--font-body);
  font-size: 12px;
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 980px) {
  .story-arc-grid {
    grid-template-columns: 1fr;
    gap: 14px;
  }

  .story-beat {
    padding-left: 0;
    padding-top: 12px;
    border-left: none;
    border-top: 1px solid var(--border-hairline);
  }

  .story-beat:first-child {
    padding-top: 0;
    border-top: none;
  }

  .chart-summary-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
  }

  .chart-summary-metric:nth-child(odd) {
    padding-left: 0;
    border-left: none;
  }
}

/* Summary Statistics Matrix */
.stats-panel-header {
  align-items: center;
  flex-wrap: wrap;
}

.stats-picker {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 4px;
  border-radius: 10px;
  background: var(--bg-muted);
  border: 1px solid rgba(203, 213, 225, 0.55);
}

.picker-btn {
  min-height: 32px;
  padding: 5px 12px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12.5px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color 140ms var(--ease-snappy),
    color 140ms var(--ease-snappy),
    box-shadow 140ms var(--ease-snappy);
}

.picker-btn:hover {
  color: var(--brand-navy);
}

.picker-btn.is-selected {
  background: var(--bg-surface);
  color: var(--brand-navy);
  border-color: var(--border-hairline);
  box-shadow: 0 1px 3px rgba(17, 25, 67, 0.09);
}

.picker-action {
  min-height: 32px;
  padding: 5px 10px;
  border: none;
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
}

.picker-action:hover {
  color: var(--accent-primary);
}

.stats-skeleton {
  padding: 20px 24px;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.skeleton-stat {
  height: 118px;
  border-radius: var(--radius-sm);
  background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%);
  background-size: 200% 100%;
  animation: shimmer 1.4s ease-in-out infinite;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
  gap: 1px;
  background: var(--border-hairline);
  border-radius: 0 0 var(--radius-md) var(--radius-md);
  overflow: hidden;
}

.stat-column-block {
  background: var(--bg-surface);
  padding: 22px 24px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  transition: background-color 140ms var(--ease-snappy);
}

.stat-column-block:hover {
  background: #fafcff;
}

.stat-column-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.stat-column-name {
  font-size: 14.5px;
  font-weight: 700;
  color: var(--brand-navy);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stat-column-range {
  font-size: 11.5px;
  color: var(--text-muted);
  white-space: nowrap;
  flex-shrink: 0;
}

.stat-triple {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.stat-metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.stat-metric-label {
  font-size: 11.5px;
  font-weight: 500;
  color: var(--text-muted);
}

.stat-metric-value {
  font-size: 20px;
  font-weight: 600;
  line-height: 1.2;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stat-metric-value.is-primary {
  color: var(--accent-primary);
  font-size: 21px;
}

/* Subtle Distribution Position Track (Mean & Median inside Min-Max) */
.stat-dist {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-top: 6px;
}

.stat-dist-track {
  position: relative;
  height: 5px;
  border-radius: 999px;
  background: var(--bg-muted);
}

.stat-dist-marker {
  position: absolute;
  top: 50%;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  transform: translate(-50%, -50%);
  border: 2px solid #ffffff;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.24);
}

.stat-dist-marker.is-mean {
  background: var(--accent-primary);
  z-index: 2;
}

.stat-dist-marker.is-median {
  background: var(--accent-amber);
  z-index: 1;
}

.stat-dist-legend {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: var(--text-muted);
}

.stat-dist-keys {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.stat-dist-key {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.stat-dist-swatch {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  display: inline-block;
}

.stat-dist-swatch.is-mean {
  background: var(--accent-primary);
}

.stat-dist-swatch.is-median {
  background: var(--accent-amber);
}

/* Data Table Section */
.table-panel-header {
  align-items: center;
  flex-wrap: wrap;
}

.table-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 9px;
}

.table-search {
  width: 230px;
  min-height: 36px;
  padding-top: 6px;
  padding-bottom: 6px;
  font-size: 13px;
}

.column-dropdown {
  position: relative;
}

.column-toggle-btn {
  gap: 7px;
  padding: 6px 13px;
}

.column-menu {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 25;
  width: 256px;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: 10px;
  box-shadow: 0 14px 34px -8px rgba(17, 25, 67, 0.18), 0 2px 6px rgba(15, 23, 42, 0.06);
  overflow: hidden;
}

.column-menu-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-hairline);
  background: var(--bg-subtle);
}

.column-menu-title {
  font-size: 12px;
  font-weight: 700;
  color: var(--text-secondary);
}

.column-menu-list {
  max-height: 272px;
  overflow-y: auto;
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.inline-notice {
  padding: 10px 24px;
  background: var(--accent-warn-bg);
  border-bottom: 1px solid var(--accent-warn-border);
  color: var(--accent-warn-text);
  font-size: 12.5px;
  font-weight: 500;
}

.table-skeleton {
  padding: 18px 24px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skeleton-row {
  height: 36px;
  border-radius: var(--radius-sm);
  background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%);
  background-size: 200% 100%;
  animation: shimmer 1.4s ease-in-out infinite;
}

.table-scroll {
  width: 100%;
  overflow-x: auto;
  max-height: 540px;
  overflow-y: auto;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.data-table thead th {
  position: sticky;
  top: 0;
  z-index: 2;
  background: #f8fafd;
  border-bottom: 1px solid var(--border-hairline);
  padding: 0;
  text-align: left;
  white-space: nowrap;
}

.sort-btn {
  width: 100%;
  min-height: 42px;
  padding: 8px 14px;
  border: none;
  background: transparent;
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 700;
  color: var(--text-secondary);
  cursor: pointer;
  white-space: nowrap;
  transition: color 130ms var(--ease-snappy), background-color 130ms var(--ease-snappy);
}

.sort-btn:hover {
  color: var(--brand-navy);
  background: rgba(29, 78, 216, 0.04);
}

.sort-btn.is-sorted {
  color: var(--brand-navy);
  background: rgba(29, 78, 216, 0.06);
}

.sort-btn.is-numeric {
  flex-direction: row-reverse;
}

.sort-indicator {
  font-size: 11px;
  color: var(--accent-primary);
  min-width: 12px;
}

.data-table tbody tr {
  border-bottom: 1px solid var(--border-hairline);
  transition: background-color 110ms var(--ease-snappy);
}

.data-table tbody tr:nth-child(even) {
  background: rgba(248, 250, 252, 0.72);
}

.data-table tbody tr:last-child {
  border-bottom: none;
}

.data-table tbody tr:hover {
  background: var(--bg-hover);
}

.data-table tbody td {
  height: 40px;
  padding: 8px 14px;
  color: var(--text-primary);
  white-space: nowrap;
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.data-table tbody td.is-numeric {
  text-align: right;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

.pagination-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 24px;
  background: var(--bg-subtle);
  border-top: 1px solid var(--border-hairline);
  border-radius: 0 0 var(--radius-md) var(--radius-md);
}

.pagination-status {
  font-size: 12.5px;
  color: var(--text-secondary);
}

.pagination-controls {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* Mobile Drawer & Responsive Breakpoints */
.mobile-only {
  display: none;
}

.sidebar-backdrop {
  position: fixed;
  inset: 0;
  z-index: 35;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(2px);
}

@keyframes shimmer {
  0% {
    background-position: 200% 0;
  }
  100% {
    background-position: -200% 0;
  }
}

@media (max-width: 1120px) {
  .landing-split {
    grid-template-columns: 1fr;
    gap: 32px;
  }

  .studio-hint {
    display: none;
  }

  .stats-skeleton {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 860px) {
  .mobile-only {
    display: inline-flex;
  }

  .topbar {
    gap: 12px;
    padding: 0 16px;
  }

  .topbar-nav {
    display: none;
  }

  .landing-main {
    padding: 36px 16px 56px;
    gap: 36px;
  }

  .workspace-body {
    grid-template-columns: 1fr;
  }

  .sidebar {
    position: fixed;
    top: 0;
    left: 0;
    bottom: 0;
    height: 100vh;
    width: min(300px, 86vw);
    z-index: 40;
    transform: translateX(-100%);
    transition: transform 200ms var(--ease-snappy);
  }

  .sidebar.is-open {
    transform: translateX(0);
  }

  .workspace-main {
    padding: 20px 16px 40px;
  }

  .dataset-hero {
    padding: 20px;
  }

  .dataset-kpi {
    padding-left: 14px;
  }

  .studio-controls {
    padding: 14px 16px;
  }

  .studio-axis-group {
    flex-basis: 100%;
  }

  .studio-controls-right {
    width: 100%;
    justify-content: flex-end;
  }

  .capability-strip {
    grid-template-columns: 1fr;
    gap: 24px;
  }

  .table-toolbar {
    width: 100%;
  }

  .search-field {
    flex: 1 1 180px;
  }

  .table-search {
    width: 100%;
  }
}

@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}

/* Accessibility: Skip Link & High Contrast Mode */
.skip-link {
  position: fixed;
  top: -64px;
  left: 16px;
  z-index: 120;
  padding: 10px 16px;
  border-radius: var(--radius-sm);
  background: var(--brand-navy);
  color: #ffffff;
  font-weight: 700;
  font-size: 13px;
  transition: top 140ms var(--ease-snappy);
}

.skip-link:focus {
  top: 12px;
}

.contrast-toggle-btn.is-active {
  background: var(--brand-navy);
  color: #ffffff;
  border-color: var(--brand-navy);
}

/* Landing Data Connectors */
.source-tabs {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 4px;
  margin: 16px 24px 0;
  padding: 4px;
  border-radius: 10px;
  background: var(--bg-muted);
  border: 1px solid rgba(203, 213, 225, 0.55);
}

.source-tab {
  min-height: 36px;
  padding: 6px 10px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms var(--ease-snappy), color 140ms var(--ease-snappy);
}

.source-tab:hover {
  color: var(--brand-navy);
}

.source-tab.is-active {
  background: var(--bg-surface);
  color: var(--brand-navy);
  border-color: var(--border-hairline);
  box-shadow: 0 1px 2px rgba(17, 25, 67, 0.08);
}

.source-panel {
  display: block;
}

.field-stack {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.field-label {
  font-size: 12px;
  font-weight: 700;
  color: var(--text-secondary);
}

.sample-list {
  display: flex;
  flex-direction: column;
  padding: 16px 24px 0;
}

.sample-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 13px 0;
  border-bottom: 1px solid var(--border-hairline);
}

.sample-item:last-child {
  border-bottom: none;
}

.sample-item-copy {
  min-width: 0;
}

.sample-item-title {
  font-family: var(--font-display);
  font-size: 14px;
  font-weight: 700;
  color: var(--brand-navy);
}

.sample-item-sub {
  font-size: 12.5px;
  color: var(--text-secondary);
  margin-top: 2px;
}

.sample-hint {
  padding: 12px 24px 20px;
}

.upload-error-wrap {
  padding: 0 24px 18px;
}

.upload-error-wrap:has(#upload-error[hidden]) {
  padding: 0;
}

/* Story Deck & Slide Builder */
.add-slide-btn {
  min-height: 36px;
  padding: 6px 13px;
  font-size: 12.5px;
}

.deck-header {
  align-items: center;
  flex-wrap: wrap;
}

.deck-title-wrap {
  flex: 1 1 320px;
  min-width: 0;
}

.deck-title-input {
  width: 100%;
  max-width: 520px;
  padding: 4px 8px;
  margin-left: -8px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: var(--brand-navy);
  transition: border-color 140ms var(--ease-snappy), background-color 140ms var(--ease-snappy);
}

.deck-title-input:hover {
  border-color: var(--border-hairline);
  background: var(--bg-subtle);
}

.deck-title-input:focus {
  border-color: var(--accent-primary);
  background: var(--bg-surface);
  outline: none;
}

.deck-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.deck-template-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px 14px;
  padding: 12px 24px;
  background: var(--bg-subtle);
  border-bottom: 1px solid var(--border-hairline);
}

.deck-template-label,
.saved-stories-label {
  font-size: 12px;
  font-weight: 700;
  color: var(--text-muted);
  white-space: nowrap;
}

.deck-template-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.template-btn {
  min-height: 30px;
  padding: 4px 11px;
  border-radius: 6px;
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--brand-navy);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: border-color 140ms var(--ease-snappy), background-color 140ms var(--ease-snappy);
}

.template-btn:hover {
  border-color: var(--accent-primary);
  background: var(--bg-hover);
  color: var(--accent-primary);
}

.deck-status-msg {
  margin-left: auto;
  font-size: 12px;
  font-weight: 600;
  color: var(--accent-primary);
}

.saved-stories-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 24px;
  border-bottom: 1px solid var(--border-hairline);
  background: #f8fafd;
}

.saved-stories-list {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.saved-story-btn {
  min-height: 28px;
  padding: 4px 10px;
  border-radius: 6px;
  border: 1px solid var(--border-hairline);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.saved-story-btn:hover,
.saved-story-btn.is-active {
  border-color: var(--accent-primary);
  color: var(--accent-primary);
  background: var(--bg-hover);
}

.deck-empty-state {
  padding: 30px 24px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 8px;
}

.deck-empty-compact {
  padding: 20px 24px;
}

.story-slides-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
  gap: 1px;
  background: var(--border-hairline);
  border-radius: 0 0 var(--radius-md) var(--radius-md);
  overflow: hidden;
}

.slide-card {
  background: var(--bg-surface);
  padding: 18px 20px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: background-color 140ms var(--ease-snappy), opacity 140ms var(--ease-snappy);
}

.slide-card:hover {
  background: #fafcff;
}

.slide-card.is-dragging {
  opacity: 0.45;
}

.slide-card.is-dragover {
  background: var(--bg-hover);
  box-shadow: inset 0 0 0 2px var(--accent-primary);
}

.slide-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.slide-card-index {
  font-size: 11.5px;
  font-weight: 700;
  color: var(--accent-amber);
}

.slide-card-chart {
  font-size: 11.5px;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.slide-title-input {
  width: 100%;
  padding: 4px 6px;
  margin-left: -6px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  font-family: var(--font-display);
  font-size: 14.5px;
  font-weight: 700;
  color: var(--brand-navy);
}

.slide-title-input:hover {
  border-color: var(--border-hairline);
}

.slide-title-input:focus {
  border-color: var(--accent-primary);
  background: var(--bg-surface);
  outline: none;
}

.slide-headline-preview {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.slide-note-input {
  width: 100%;
  padding: 6px 9px;
  border-radius: 6px;
  border: 1px solid var(--border-hairline);
  background: var(--bg-subtle);
  color: var(--text-primary);
  font-size: 12px;
}

.slide-note-input:focus {
  border-color: var(--accent-primary);
  background: var(--bg-surface);
  outline: none;
}

.slide-card-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--border-hairline);
}

.slide-card-move {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.slide-mini-btn {
  padding: 3px 8px;
  border-radius: 5px;
  border: 1px solid var(--border-hairline);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
}

.slide-mini-btn:hover:not(:disabled) {
  border-color: var(--accent-primary);
  color: var(--accent-primary);
}

.slide-mini-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.slide-mini-btn.is-danger:hover {
  border-color: var(--accent-error);
  color: var(--accent-error);
}

/* Context & Collaboration: Data Glossary & Team Notes */
.context-hub-header {
  align-items: center;
  flex-wrap: wrap;
}

.context-panel {
  padding: 20px 24px 24px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.glossary-form {
  display: grid;
  grid-template-columns: minmax(150px, 0.9fr) minmax(220px, 1.8fr) minmax(150px, 1fr) auto;
  gap: 12px;
  align-items: end;
}

.glossary-submit-btn,
.comment-submit-btn {
  min-height: 36px;
  white-space: nowrap;
}

.glossary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 1px;
  background: var(--border-hairline);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-sm);
  overflow: hidden;
}

.glossary-entry {
  background: var(--bg-surface);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  cursor: pointer;
  transition: background-color 140ms var(--ease-snappy);
}

.glossary-entry:hover {
  background: #fafcff;
}

.glossary-entry-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.glossary-term {
  font-family: var(--font-display);
  font-size: 13.5px;
  font-weight: 700;
  color: var(--brand-navy);
}

.glossary-type {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
}

.glossary-def {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text-secondary);
  margin: 0;
}

.glossary-def.is-placeholder {
  color: var(--text-muted);
  font-style: italic;
}

.glossary-formula {
  font-size: 11.5px;
  color: var(--accent-primary);
  margin: 2px 0 0;
}

.comment-form-row {
  display: grid;
  grid-template-columns: minmax(140px, 0.8fr) minmax(130px, 0.7fr) minmax(240px, 2fr) auto;
  gap: 12px;
  align-items: end;
}

.notes-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--border-hairline);
}

.comments-list {
  display: flex;
  flex-direction: column;
  border-top: 1px solid var(--border-hairline);
}

.comment-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding: 14px 0;
  border-bottom: 1px solid var(--border-hairline);
}

.comment-row:last-child {
  border-bottom: none;
}

.comment-body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.comment-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  color: var(--text-muted);
}

.comment-author {
  font-weight: 700;
  color: var(--brand-navy);
}

.comment-tag {
  font-weight: 700;
  font-size: 11.5px;
  color: var(--accent-primary);
}

.comment-tag.is-action {
  color: var(--accent-amber);
}

.comment-tag.is-decision {
  color: #0f766e;
}

.comment-text {
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--text-primary);
}

/* Modals (Share & Embed + Presentation Mode) */
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 90;
  background: rgba(15, 23, 42, 0.6);
  backdrop-filter: blur(3px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}

.modal-dialog {
  width: min(620px, 100%);
  max-height: 90vh;
  overflow-y: auto;
  background: var(--bg-surface);
  border-radius: var(--radius-md);
  border: 1px solid var(--border-hairline);
  box-shadow: 0 24px 60px -12px rgba(15, 23, 42, 0.32);
}

.modal-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 20px 24px;
  border-bottom: 1px solid var(--border-hairline);
}

.modal-body {
  padding: 20px 24px 24px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.share-publish-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.share-output-area {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--border-hairline);
}

.share-field-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.share-field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.share-field-actions {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}

.embed-textarea {
  min-height: 76px;
  resize: vertical;
  font-size: 12px;
  line-height: 1.5;
}

/* Full-Screen Presentation Mode */
.modal-backdrop-present {
  padding: 16px;
  background: rgba(11, 17, 46, 0.86);
}

.present-dialog {
  width: min(1160px, 100%);
  max-height: 94vh;
  overflow-y: auto;
  background: var(--bg-surface);
  border-radius: var(--radius-md);
  border: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
}

.present-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 14px 24px;
  background: var(--brand-navy);
  color: #ffffff;
}

.present-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.present-story-name {
  font-family: var(--font-display);
  font-weight: 700;
}

.present-controls {
  display: flex;
  align-items: center;
  gap: 8px;
}

.present-body {
  padding: 24px 28px 28px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.present-slide-title {
  font-size: 22px;
  font-weight: 800;
  color: var(--brand-navy);
}

.present-chart-wrap {
  min-height: 380px;
}

.present-narrative {
  padding-top: 16px;
  border-top: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* Published Story Reader & Embed Views */
.reader-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.reader-shell.is-embed .reader-main {
  padding: 12px;
  max-width: 100%;
}

.reader-header-meta {
  font-size: 12.5px;
  color: var(--text-secondary);
}

.reader-main {
  width: min(1120px, 100%);
  margin: 0 auto;
  padding: 28px 24px 56px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.reader-hero {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
  padding: 24px 28px;
  border-radius: var(--radius-md);
  background: linear-gradient(135deg, #0d1538 0%, #16245c 62%, #1d327a 100%);
  color: #ffffff;
}

.reader-title {
  font-size: clamp(22px, 3vw, 30px);
  font-weight: 800;
  color: #ffffff;
  margin-top: 4px;
}

.reader-subtitle {
  margin-top: 6px;
  font-size: 14px;
  color: rgba(226, 232, 240, 0.85);
}

.reader-controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.reader-progress {
  font-size: 12.5px;
  color: rgba(226, 232, 240, 0.88);
}

.reader-nav-group {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.reader-slide-tabs {
  display: flex;
  align-items: center;
  gap: 8px;
  overflow-x: auto;
  padding-bottom: 2px;
}

.reader-tab {
  min-height: 36px;
  padding: 6px 14px;
  border-radius: 8px;
  border: 1px solid var(--border-hairline);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12.5px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
}

.reader-tab.is-active {
  background: var(--brand-navy);
  color: #ffffff;
  border-color: var(--brand-navy);
}

.reader-slide-header {
  align-items: center;
}

.reader-lens-label {
  font-size: 12px;
  font-weight: 700;
  color: var(--accent-primary);
}

.reader-stage-body {
  display: flex;
  flex-direction: column;
}

.reader-chart-wrap {
  padding: 18px 24px 20px;
  min-height: 360px;
}

.reader-narrative-band {
  padding: 20px 24px 24px;
  background: #f8fafd;
  border-top: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.reader-note-box {
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
}

.reader-note-label {
  font-size: 11.5px;
  font-weight: 700;
  color: var(--brand-navy);
  margin-bottom: 3px;
}

.reader-glossary-grid {
  margin: 0;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 1px;
  background: var(--border-hairline);
}

.reader-glossary-item {
  background: var(--bg-surface);
  padding: 16px 20px;
}

/* High-Contrast Accessibility Theme */
body.high-contrast {
  --bg-canvas: #ffffff;
  --bg-surface: #ffffff;
  --bg-sidebar: #ffffff;
  --bg-subtle: #f8fafc;
  --bg-muted: #e2e8f0;
  --bg-hover: #dbeafe;
  --border-hairline: #0f172a;
  --border-strong: #000000;
  --text-primary: #000000;
  --text-secondary: #111827;
  --text-muted: #1f2937;
  --brand-navy: #000000;
  --accent-primary: #0038a8;
  --accent-primary-hover: #00236b;
  --accent-amber: #92400e;
  background: #ffffff;
}

body.high-contrast .panel,
body.high-contrast .btn-secondary,
body.high-contrast .select-input,
body.high-contrast .text-input,
body.high-contrast .resume-session-link {
  border-width: 2px;
  border-color: #000000;
}

body.high-contrast :focus-visible {
  outline: 3px solid #0038a8;
  outline-offset: 2px;
}

body.high-contrast .dataset-hero,
body.high-contrast .reader-hero {
  background: #000000;
  color: #ffffff;
}

@media (max-width: 980px) {
  .glossary-form,
  .comment-form-row {
    grid-template-columns: 1fr;
  }
}

/* =========================================================================
   Storytelling Toolkit, Chart Annotations, Ethics, Governance & Impact
   ========================================================================= */

.annotation-bar {
  padding: 14px 24px 16px;
  background: var(--bg-subtle);
  border-bottom: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.annotation-form {
  display: grid;
  grid-template-columns: minmax(180px, 240px) 1fr auto;
  gap: 12px;
  align-items: end;
}

.annotations-strip {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-top: 10px;
  border-top: 1px solid var(--border-hairline);
}

.annotation-item-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 12px;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: 8px;
  font-size: 12.5px;
}

.annotation-item-body {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.annotation-point-label {
  font-weight: 700;
  color: var(--brand-navy);
}

.annotation-callout-text {
  color: var(--text-secondary);
}

.story-deep-note {
  margin-top: 2px;
  padding: 11px 14px;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: 8px;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-secondary);
}

.story-arc-grid.is-brief {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.toolkit-tabs {
  flex-wrap: wrap;
  row-gap: 4px;
}

.toolkit-split {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}

.toolkit-block {
  padding: 18px 20px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-sm);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.toolkit-subhead {
  font-size: 14px;
  font-weight: 700;
  color: var(--brand-navy);
  letter-spacing: -0.01em;
}

.toolkit-form-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 4px;
}

/* AI Analyst Panel */
.ai-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 14px;
}

.ai-quick-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.ai-qa-form {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 10px;
  align-items: center;
}

.ai-suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}

.ai-suggestion-btn {
  padding: 6px 11px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
  background: var(--bg-subtle);
  border: 1px solid var(--border-hairline);
  border-radius: 6px;
  cursor: pointer;
  transition: border-color 140ms ease, color 140ms ease, background 140ms ease;
}

.ai-suggestion-btn:hover {
  border-color: var(--accent-primary);
  color: var(--accent-primary);
  background: var(--bg-surface);
}

.inline-status-box {
  margin-top: 14px;
  padding: 14px 16px;
  border: 1px solid var(--border-hairline);
  border-radius: 8px;
  background: var(--bg-subtle);
}

.ai-response-box {
  margin-top: 14px;
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  overflow: hidden;
}

.ai-response-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 16px;
  background: var(--bg-subtle);
  border-bottom: 1px solid var(--border-hairline);
}

.ai-response-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.ai-response-text {
  padding: 16px 18px;
  font-size: 13.5px;
  line-height: 1.65;
  color: var(--text-primary);
  white-space: pre-wrap;
}

/* Data Prep & Live Refresh */
.prep-checkbox {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  color: var(--text-primary);
  cursor: pointer;
}

.prep-checkbox input[type="checkbox"] {
  width: 15px;
  height: 15px;
  accent-color: var(--accent-primary);
  flex-shrink: 0;
}

.prep-impact-bar {
  padding-top: 10px;
  border-top: 1px solid var(--border-hairline);
  font-size: 12px;
  color: var(--text-secondary);
}

.lineage-kv {
  margin: 0;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 1px;
  background: var(--border-hairline);
  border: 1px solid var(--border-hairline);
  border-radius: 8px;
  overflow: hidden;
}

.lineage-kv > div {
  background: var(--bg-surface);
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.lineage-kv dt {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.lineage-kv dd {
  margin: 0;
  font-size: 13px;
  font-weight: 700;
  color: var(--brand-navy);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* Ethics & Integrity Checks */
.ethics-kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 1px;
  background: var(--border-hairline);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-sm);
  overflow: hidden;
  margin-bottom: 18px;
}

.ethics-kpi-cell {
  background: var(--bg-surface);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ethics-kpi-label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-muted);
}

.ethics-kpi-val {
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 700;
  color: var(--brand-navy);
}

.ethics-kpi-sub {
  font-size: 11.5px;
  color: var(--text-secondary);
}

.ethics-warnings-wrap {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 20px;
}

.ethics-warnings-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ethics-warning-row {
  padding: 12px 14px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-hairline);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ethics-warning-head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 13px;
}

.ethics-severity {
  font-family: var(--font-display);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.ethics-severity.is-high {
  color: #b91c1c;
}

.ethics-severity.is-medium {
  color: #b45309;
}

.ethics-severity.is-ok {
  color: #047857;
}

.ethics-warning-title {
  font-weight: 700;
  color: var(--brand-navy);
}

.ethics-warning-detail {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.ethics-notes-form {
  padding-top: 18px;
  border-top: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.ethics-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

/* Glossary & Collaboration Subtabs */
.subtab-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.share-quick-links {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

/* Governance: RBAC, Lineage & Audit Log */
.gov-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.lineage-trail {
  margin: 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 12.5px;
  color: var(--text-secondary);
}

.lineage-trail li strong {
  color: var(--brand-navy);
}

.audit-section {
  margin-top: 20px;
  padding-top: 18px;
  border-top: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.audit-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.audit-log-list {
  border: 1px solid var(--border-hairline);
  border-radius: 8px;
  overflow: hidden;
  background: var(--bg-surface);
  max-height: 280px;
  overflow-y: auto;
}

.audit-row {
  display: grid;
  grid-template-columns: 140px 130px 90px 1fr;
  gap: 12px;
  padding: 9px 14px;
  font-size: 12px;
  border-bottom: 1px solid var(--border-hairline);
  align-items: baseline;
}

.audit-row:last-child {
  border-bottom: none;
}

.audit-ts {
  color: var(--text-muted);
}

.audit-actor {
  font-weight: 600;
  color: var(--brand-navy);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.audit-action {
  font-weight: 600;
  color: var(--accent-primary);
}

.audit-detail {
  color: var(--text-secondary);
}

/* Impact & Outcomes */
.impact-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.impact-item {
  padding: 10px 12px;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: 8px;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  font-size: 12.5px;
}

.impact-item-main {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.impact-item-title {
  font-weight: 700;
  color: var(--brand-navy);
}

.impact-item-meta {
  font-size: 12px;
  color: var(--text-secondary);
}

.outcomes-section {
  margin-top: 20px;
  padding-top: 18px;
  border-top: 1px solid var(--border-hairline);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.outcome-form {
  display: grid;
  grid-template-columns: minmax(180px, 1.4fr) minmax(110px, 0.8fr) minmax(130px, 0.9fr) 128px minmax(150px, 1fr) auto;
  gap: 10px;
  align-items: end;
}

.outcomes-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.outcome-row {
  padding: 12px 14px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-hairline);
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}

.outcome-row-main {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.outcome-row-head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 13px;
}

.outcome-status-tag {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.03em;
  text-transform: uppercase;
  color: var(--accent-primary);
}

.outcome-status-tag.is-achieved {
  color: #047857;
}

.outcome-status-tag.is-paused {
  color: var(--text-muted);
}

.outcome-row-actions {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

/* Reader Feedback Panel */
.reader-feedback-form {
  padding: 18px 24px 22px;
  display: grid;
  grid-template-columns: auto minmax(150px, 200px) 1fr auto;
  gap: 10px;
  align-items: center;
}

.feedback-sentiment-group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.feedback-choice.is-active {
  background: var(--brand-navy);
  color: #ffffff;
  border-color: var(--brand-navy);
}

body.high-contrast .toolkit-block,
body.high-contrast .annotation-bar,
body.high-contrast .ethics-warning-row,
body.high-contrast .outcome-row,
body.high-contrast .ai-response-box {
  border-width: 2px;
  border-color: #000000;
  background: #ffffff;
}

@media (max-width: 1120px) {
  .outcome-form {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .reader-feedback-form {
    grid-template-columns: 1fr;
    align-items: stretch;
  }
}

@media (max-width: 880px) {
  .toolkit-split,
  .ethics-form-grid,
  .gov-form-grid,
  .annotation-form,
  .ai-qa-form,
  .story-arc-grid.is-brief {
    grid-template-columns: 1fr;
  }
  .ethics-kpi-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .audit-row {
    grid-template-columns: 1fr;
    gap: 3px;
  }
  .lineage-kv {
    grid-template-columns: 1fr;
  }
}


"""
