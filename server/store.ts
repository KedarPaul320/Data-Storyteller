/**
 * Pure Node.js persistence, data prep pipeline, ethics/integrity auditing,
 * governance audit log, impact summary, SSRF-hardened CSV/Google Sheets connector,
 * and built-in sample datasets.
 */

import crypto from "node:crypto";
import dns from "node:dns/promises";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { computeMedian, isMissingCell, parseFloatSafe } from "./data.ts";
import type { DataRecord } from "./data.ts";

export const SAFE_STORY_ID_RE = /^[A-Za-z0-9_-]{8,64}$/;
export const SAFE_FILE_ID_RE = /^[A-Za-z0-9._-]{4,80}$/;
export const ALLOWED_COMMENT_TAGS = new Set(["Insight", "Question", "Action Item", "Decision"]);
export const ALLOWED_CHART_TYPES = new Set(["bar", "line", "scatter", "area", "pie", "box", "histogram"]);
export const ALLOWED_LENSES = new Set(["executive", "analyst", "operations", "board"]);
export const ALLOWED_DETAIL_LEVELS = new Set(["brief", "standard", "deep"]);
export const ALLOWED_MISSING_STRATEGIES = new Set(["keep", "drop_rows", "fill_zero", "fill_median"]);
export const ALLOWED_ROLES = new Set(["viewer", "editor", "admin"]);
export const ALLOWED_OUTCOME_STATUSES = new Set(["Proposed", "In Progress", "Achieved", "Paused"]);
export const ALLOWED_FEEDBACK_SENTIMENTS = new Set(["helpful", "needs_context"]);

const SENSITIVE_COLUMN_HINTS = [
  "gender",
  "sex",
  "age",
  "race",
  "ethnicity",
  "income",
  "region",
  "country",
  "zip",
  "postal",
  "demographic",
  "segment",
];

const MAX_REMOTE_CSV_BYTES = 15 * 1024 * 1024;
const MAX_SLIDES_PER_STORY = 24;
const MAX_COMMENTS_PER_WORKSPACE = 200;
const MAX_GLOSSARY_ENTRIES = 200;
const MAX_ANNOTATIONS_PER_WORKSPACE = 80;
const MAX_AUDIT_LOG_ENTRIES = 300;
const MAX_OUTCOMES_PER_WORKSPACE = 100;
const MAX_FEEDBACK_PER_STORY = 200;

function utcNowIso(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

function cleanText(value: unknown, maxLen: number): string {
  if (value === null || value === undefined) return "";
  return String(value).trim().slice(0, maxLen);
}

function randomHex(bytes: number): string {
  return crypto.randomBytes(bytes).toString("hex");
}

function resolveConfinedJson(baseDir: string, safeId: string, pattern: RegExp, label: string): string {
  if (typeof safeId !== "string" || !pattern.test(safeId.trim())) {
    throw new Error(`Invalid ${label} identifier.`);
  }
  const cleaned = safeId.trim();
  fs.mkdirSync(baseDir, { recursive: true });
  const rootReal = fs.realpathSync(baseDir);
  const target = path.resolve(rootReal, `${cleaned}.json`);
  if (!target.startsWith(rootReal + path.sep)) {
    throw new Error(`Access outside ${label} storage is not allowed.`);
  }
  return target;
}

function defaultPrep() {
  return {
    deduplicate: false,
    trim_whitespace: false,
    missing_strategy: "keep",
    updated_at: "",
  };
}

function defaultEthicsNotes() {
  return {
    source_citation: "",
    collection_period: "",
    limitations: "",
    bias_notes: "",
    updated_at: "",
  };
}

function defaultLineage() {
  return {
    source_type: "upload",
    source_url: "",
    original_name: "",
    ingested_at: "",
    last_refreshed_at: "",
    refresh_count: 0,
    original_rows: 0,
    original_cols: 0,
  };
}

function defaultStoryAnalytics() {
  return {
    views: 0,
    embed_views: 0,
    slide_views: {} as Record<string, number>,
    last_viewed_at: "",
  };
}

// ---------------------------------------------------------------------------
// Story Deck Persistence, Telemetry & Feedback
// ---------------------------------------------------------------------------

export function sanitizeAnnotationsList(rawList: unknown, limit = 20): Array<Record<string, unknown>> {
  if (!Array.isArray(rawList)) return [];
  const cleaned: Array<Record<string, unknown>> = [];
  for (const item of rawList.slice(0, limit)) {
    if (!item || typeof item !== "object") continue;
    const obj = item as Record<string, unknown>;
    const text = cleanText(obj.text, 240);
    if (!text) continue;
    let annId = cleanText(obj.id, 40);
    if (!annId || !/^[A-Za-z0-9_-]{3,40}$/.test(annId)) {
      annId = `ann_${randomHex(4)}`;
    }
    let chartType = cleanText(obj.chart_type ?? "bar", 20).toLowerCase();
    if (!ALLOWED_CHART_TYPES.has(chartType)) chartType = "bar";
    cleaned.push({
      id: annId,
      chart_type: chartType,
      x_axis: cleanText(obj.x_axis, 140),
      y_axis: cleanText(obj.y_axis, 140),
      x_value: cleanText(obj.x_value, 140),
      y_value: cleanText(obj.y_value, 60),
      text,
      author: cleanText(obj.author, 60) || "Storyteller",
      created_at: cleanText(obj.created_at, 40) || utcNowIso(),
    });
  }
  return cleaned;
}

export function sanitizeStorySlides(slidesRaw: unknown): Array<Record<string, unknown>> {
  if (!Array.isArray(slidesRaw)) {
    throw new Error("Story slides must be a list.");
  }
  const cleanedSlides: Array<Record<string, unknown>> = [];
  slidesRaw.slice(0, MAX_SLIDES_PER_STORY).forEach((item, idx) => {
    if (!item || typeof item !== "object") return;
    const obj = item as Record<string, unknown>;
    let chartType = cleanText(obj.chart_type ?? "bar", 20).toLowerCase();
    if (!ALLOWED_CHART_TYPES.has(chartType)) chartType = "bar";
    let lens = cleanText(obj.lens ?? "executive", 20).toLowerCase();
    if (!ALLOWED_LENSES.has(lens)) lens = "executive";
    let detailLevel = cleanText(obj.detail_level ?? "standard", 20).toLowerCase();
    if (!ALLOWED_DETAIL_LEVELS.has(detailLevel)) detailLevel = "standard";

    const safeFilters: Record<string, unknown> = {};
    if (obj.filters && typeof obj.filters === "object" && !Array.isArray(obj.filters)) {
      for (const [colKey, cond] of Object.entries(obj.filters as Record<string, unknown>).slice(0, 40)) {
        const colName = cleanText(colKey, 120);
        if (!colName) continue;
        if (Array.isArray(cond)) {
          safeFilters[colName] = cond.slice(0, 100).map((v) => cleanText(v, 160));
        } else if (cond && typeof cond === "object") {
          const c = cond as Record<string, unknown>;
          const numCond: Record<string, number> = {};
          for (const bk of ["min", "max"]) {
            if (typeof c[bk] === "number" && Number.isFinite(c[bk])) {
              numCond[bk] = c[bk] as number;
            }
          }
          if (Object.keys(numCond).length > 0) safeFilters[colName] = numCond;
        }
      }
    }

    let slideId = cleanText(obj.id, 48);
    if (!slideId || !/^[A-Za-z0-9_-]{3,48}$/.test(slideId)) {
      slideId = `slide_${idx + 1}_${randomHex(3)}`;
    }

    cleanedSlides.push({
      id: slideId,
      title: cleanText(obj.title, 160) || `Slide ${idx + 1}`,
      chart_type: chartType,
      x_axis: cleanText(obj.x_axis, 140),
      y_axis: cleanText(obj.y_axis, 140),
      highlight_signal: obj.highlight_signal !== undefined ? Boolean(obj.highlight_signal) : true,
      lens,
      detail_level: detailLevel,
      filters: safeFilters,
      annotations: sanitizeAnnotationsList(obj.annotations, 12),
      headline: cleanText(obj.headline, 260),
      signal: cleanText(obj.signal, 500),
      tension: cleanText(obj.tension, 500),
      action: cleanText(obj.action, 500),
      note: cleanText(obj.note, 800),
    });
  });
  return cleanedSlides;
}

export function saveStory(
  mediaRoot: string,
  params: {
    storyId?: string | null;
    fileId: string;
    filename: string;
    originalName: string;
    title: string;
    subtitle: string;
    slides: unknown;
  }
): Record<string, unknown> {
  const storiesDir = path.join(mediaRoot, "stories");
  const resolvedId =
    params.storyId && SAFE_STORY_ID_RE.test(params.storyId.trim())
      ? params.storyId.trim()
      : `st_${crypto.randomBytes(9).toString("base64url").replace(/-/g, "_")}`.slice(0, 24);

  const targetPath = resolveConfinedJson(storiesDir, resolvedId, SAFE_STORY_ID_RE, "story");
  const now = utcNowIso();

  let existingCreated = now;
  let existingAnalytics = defaultStoryAnalytics();
  let existingFeedback: Array<Record<string, unknown>> = [];
  if (fs.existsSync(targetPath)) {
    try {
      const prev = JSON.parse(fs.readFileSync(targetPath, "utf8"));
      if (prev.created_at) existingCreated = prev.created_at;
      if (prev.analytics && typeof prev.analytics === "object") existingAnalytics = prev.analytics;
      if (Array.isArray(prev.feedback)) existingFeedback = prev.feedback;
    } catch {
      // ignore corrupted previous file
    }
  }

  const payload = {
    story_id: resolvedId,
    file_id: cleanText(params.fileId, 80),
    filename: cleanText(params.filename, 140),
    original_name: cleanText(params.originalName, 160) || cleanText(params.filename, 140),
    title: cleanText(params.title, 160) || "Untitled Data Story",
    subtitle: cleanText(params.subtitle, 320),
    slides: sanitizeStorySlides(params.slides),
    analytics: existingAnalytics,
    feedback: existingFeedback,
    created_at: existingCreated,
    updated_at: now,
  };
  fs.writeFileSync(targetPath, JSON.stringify(payload, null, 2), "utf8");
  return payload;
}

export function loadStory(mediaRoot: string, storyId: string): Record<string, unknown> | null {
  const storiesDir = path.join(mediaRoot, "stories");
  let targetPath: string;
  try {
    targetPath = resolveConfinedJson(storiesDir, storyId, SAFE_STORY_ID_RE, "story");
  } catch {
    return null;
  }
  if (!fs.existsSync(targetPath)) return null;
  try {
    const data = JSON.parse(fs.readFileSync(targetPath, "utf8"));
    if (!data.analytics || typeof data.analytics !== "object") {
      data.analytics = defaultStoryAnalytics();
    }
    if (!Array.isArray(data.feedback)) {
      data.feedback = [];
    }
    return data;
  } catch {
    return null;
  }
}

export function recordStoryTelemetry(
  mediaRoot: string,
  storyId: string,
  params: { event?: string; isEmbed?: boolean; slideIndex?: unknown }
): Record<string, unknown> | null {
  const storiesDir = path.join(mediaRoot, "stories");
  const targetPath = resolveConfinedJson(storiesDir, storyId, SAFE_STORY_ID_RE, "story");
  if (!fs.existsSync(targetPath)) return null;

  const data = JSON.parse(fs.readFileSync(targetPath, "utf8"));
  const analytics =
    data.analytics && typeof data.analytics === "object" ? data.analytics : defaultStoryAnalytics();
  const slideViews: Record<string, number> =
    analytics.slide_views && typeof analytics.slide_views === "object" ? analytics.slide_views : {};

  if ((params.event || "view") === "view") {
    analytics.views = Number(analytics.views || 0) + 1;
    if (params.isEmbed) {
      analytics.embed_views = Number(analytics.embed_views || 0) + 1;
    }
  }
  if (
    typeof params.slideIndex === "number" &&
    Number.isInteger(params.slideIndex) &&
    params.slideIndex >= 0 &&
    params.slideIndex < MAX_SLIDES_PER_STORY
  ) {
    const key = String(params.slideIndex);
    slideViews[key] = Number(slideViews[key] || 0) + 1;
  }

  analytics.slide_views = slideViews;
  analytics.last_viewed_at = utcNowIso();
  data.analytics = analytics;
  fs.writeFileSync(targetPath, JSON.stringify(data, null, 2), "utf8");
  return analytics;
}

export function addStoryFeedback(
  mediaRoot: string,
  storyId: string,
  params: { sentiment: string; comment?: string; slideIndex?: unknown; readerName?: string }
): Record<string, unknown> {
  const storiesDir = path.join(mediaRoot, "stories");
  const targetPath = resolveConfinedJson(storiesDir, storyId, SAFE_STORY_ID_RE, "story");
  if (!fs.existsSync(targetPath)) {
    throw new Error("Story not found.");
  }

  const cleanSentiment = cleanText(params.sentiment, 24).toLowerCase();
  if (!ALLOWED_FEEDBACK_SENTIMENTS.has(cleanSentiment)) {
    throw new Error("Feedback sentiment must be 'helpful' or 'needs_context'.");
  }

  const data = JSON.parse(fs.readFileSync(targetPath, "utf8"));
  const feedbackList: Array<Record<string, unknown>> = Array.isArray(data.feedback)
    ? data.feedback
    : [];

  const slideIdx =
    typeof params.slideIndex === "number" && Number.isInteger(params.slideIndex)
      ? Math.max(0, Math.min(MAX_SLIDES_PER_STORY, params.slideIndex))
      : 0;

  const entry = {
    id: `fb_${randomHex(5)}`,
    sentiment: cleanSentiment,
    comment: cleanText(params.comment, 600),
    reader_name: cleanText(params.readerName, 60) || "Stakeholder",
    slide_index: slideIdx,
    created_at: utcNowIso(),
  };
  feedbackList.unshift(entry);
  data.feedback = feedbackList.slice(0, MAX_FEEDBACK_PER_STORY);
  fs.writeFileSync(targetPath, JSON.stringify(data, null, 2), "utf8");
  return entry;
}

export function listStoriesForFile(mediaRoot: string, fileId: string): Array<Record<string, unknown>> {
  const storiesDir = path.join(mediaRoot, "stories");
  if (!fs.existsSync(storiesDir)) return [];
  const cleanedFid = cleanText(fileId, 80);
  const results: Array<Record<string, unknown>> = [];

  for (const name of fs.readdirSync(storiesDir)) {
    if (!name.endsWith(".json")) continue;
    try {
      const data = JSON.parse(fs.readFileSync(path.join(storiesDir, name), "utf8"));
      if (!cleanedFid || data.file_id === cleanedFid) {
        if (!data.analytics || typeof data.analytics !== "object") {
          data.analytics = defaultStoryAnalytics();
        }
        if (!Array.isArray(data.feedback)) {
          data.feedback = [];
        }
        results.push(data);
      }
    } catch {
      continue;
    }
  }
  results.sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
  return results.slice(0, 25);
}

// ---------------------------------------------------------------------------
// Workspace Context Persistence
// ---------------------------------------------------------------------------

export interface WorkspaceContext {
  file_id: string;
  glossary: Record<string, { definition: string; formula: string; updated_at: string }>;
  comments: Array<Record<string, unknown>>;
  annotations: Array<Record<string, unknown>>;
  prep: { deduplicate: boolean; trim_whitespace: boolean; missing_strategy: string; updated_at: string };
  ethics_notes: { source_citation: string; collection_period: string; limitations: string; bias_notes: string; updated_at: string };
  lineage: {
    source_type: string;
    source_url: string;
    original_name: string;
    ingested_at: string;
    last_refreshed_at: string;
    refresh_count: number;
    original_rows: number;
    original_cols: number;
  };
  audit_log: Array<Record<string, unknown>>;
  outcomes: Array<Record<string, unknown>>;
  impact?: Record<string, unknown>;
  governance?: Record<string, unknown>;
}

function writeWorkspaceContext(mediaRoot: string, fileId: string, ctx: WorkspaceContext): WorkspaceContext {
  const wsDir = path.join(mediaRoot, "workspaces");
  const targetPath = resolveConfinedJson(wsDir, fileId, SAFE_FILE_ID_RE, "workspace");
  fs.writeFileSync(targetPath, JSON.stringify(ctx, null, 2), "utf8");
  return ctx;
}

export function loadWorkspaceContext(mediaRoot: string, fileId: string): WorkspaceContext {
  const wsDir = path.join(mediaRoot, "workspaces");
  const targetPath = resolveConfinedJson(wsDir, fileId, SAFE_FILE_ID_RE, "workspace");
  const base: WorkspaceContext = {
    file_id: fileId,
    glossary: {},
    comments: [],
    annotations: [],
    prep: defaultPrep(),
    ethics_notes: defaultEthicsNotes(),
    lineage: defaultLineage(),
    audit_log: [],
    outcomes: [],
  };
  if (!fs.existsSync(targetPath)) return base;
  try {
    const data = JSON.parse(fs.readFileSync(targetPath, "utf8"));
    if (!data || typeof data !== "object") return base;
    return {
      file_id: fileId,
      glossary: data.glossary && typeof data.glossary === "object" ? data.glossary : {},
      comments: Array.isArray(data.comments) ? data.comments : [],
      annotations: Array.isArray(data.annotations) ? data.annotations : [],
      prep: { ...defaultPrep(), ...(data.prep && typeof data.prep === "object" ? data.prep : {}) },
      ethics_notes: {
        ...defaultEthicsNotes(),
        ...(data.ethics_notes && typeof data.ethics_notes === "object" ? data.ethics_notes : {}),
      },
      lineage: {
        ...defaultLineage(),
        ...(data.lineage && typeof data.lineage === "object" ? data.lineage : {}),
      },
      audit_log: Array.isArray(data.audit_log) ? data.audit_log : [],
      outcomes: Array.isArray(data.outcomes) ? data.outcomes : [],
    };
  } catch {
    return base;
  }
}

export function appendAuditEvent(
  mediaRoot: string,
  fileId: string,
  params: { action: string; detail: string; actor?: string; role?: string }
): WorkspaceContext {
  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  const roleClean = cleanText(params.role ?? "admin", 20).toLowerCase();
  const entry = {
    id: `aud_${randomHex(5)}`,
    timestamp: utcNowIso(),
    actor: cleanText(params.actor, 60) || "Workspace User",
    role: ALLOWED_ROLES.has(roleClean) ? roleClean : "editor",
    action: cleanText(params.action, 80),
    detail: cleanText(params.detail, 320),
  };
  ctx.audit_log.unshift(entry);
  ctx.audit_log = ctx.audit_log.slice(0, MAX_AUDIT_LOG_ENTRIES);
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function updateWorkspaceLineage(
  mediaRoot: string,
  fileId: string,
  params: {
    sourceType: string;
    originalName: string;
    sourceUrl?: string;
    originalRows?: number;
    originalCols?: number;
    isRefresh?: boolean;
  }
): WorkspaceContext {
  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  const now = utcNowIso();
  const lin = ctx.lineage;
  if (!lin.ingested_at) lin.ingested_at = now;
  lin.source_type = cleanText(params.sourceType, 32) || "upload";
  lin.original_name = cleanText(params.originalName, 160);
  if (params.sourceUrl) lin.source_url = cleanText(params.sourceUrl, 600);
  lin.original_rows = Number(params.originalRows || 0);
  lin.original_cols = Number(params.originalCols || 0);
  if (params.isRefresh) {
    lin.last_refreshed_at = now;
    lin.refresh_count = Number(lin.refresh_count || 0) + 1;
  }
  ctx.lineage = lin;
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function saveWorkspacePrep(
  mediaRoot: string,
  fileId: string,
  params: { deduplicate: boolean; trimWhitespace: boolean; missingStrategy: string }
): WorkspaceContext {
  const strategy = cleanText(params.missingStrategy, 24).toLowerCase();
  if (!ALLOWED_MISSING_STRATEGIES.has(strategy)) {
    throw new Error("Invalid missing-value strategy.");
  }
  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  ctx.prep = {
    deduplicate: Boolean(params.deduplicate),
    trim_whitespace: Boolean(params.trimWhitespace),
    missing_strategy: strategy,
    updated_at: utcNowIso(),
  };
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function saveWorkspaceEthicsNotes(
  mediaRoot: string,
  fileId: string,
  params: { sourceCitation: string; collectionPeriod: string; limitations: string; biasNotes: string }
): WorkspaceContext {
  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  ctx.ethics_notes = {
    source_citation: cleanText(params.sourceCitation, 300),
    collection_period: cleanText(params.collectionPeriod, 120),
    limitations: cleanText(params.limitations, 600),
    bias_notes: cleanText(params.biasNotes, 600),
    updated_at: utcNowIso(),
  };
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function saveWorkspaceAnnotation(
  mediaRoot: string,
  fileId: string,
  params: {
    chartType: string;
    xAxis: string;
    yAxis: string;
    xValue: string;
    yValue: string;
    text: string;
    author?: string;
  }
): WorkspaceContext {
  const text = cleanText(params.text, 240);
  if (!text) throw new Error("Annotation text cannot be empty.");
  let ct = cleanText(params.chartType, 20).toLowerCase();
  if (!ALLOWED_CHART_TYPES.has(ct)) ct = "bar";

  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  ctx.annotations.unshift({
    id: `ann_${randomHex(5)}`,
    chart_type: ct,
    x_axis: cleanText(params.xAxis, 140),
    y_axis: cleanText(params.yAxis, 140),
    x_value: cleanText(params.xValue, 140),
    y_value: cleanText(params.yValue, 60),
    text,
    author: cleanText(params.author, 60) || "Storyteller",
    created_at: utcNowIso(),
  });
  ctx.annotations = ctx.annotations.slice(0, MAX_ANNOTATIONS_PER_WORKSPACE);
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function deleteWorkspaceAnnotation(
  mediaRoot: string,
  fileId: string,
  annotationId: string
): WorkspaceContext {
  const aid = cleanText(annotationId, 40);
  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  ctx.annotations = ctx.annotations.filter((a) => a.id !== aid);
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function saveWorkspaceOutcome(
  mediaRoot: string,
  fileId: string,
  params: {
    outcomeId?: string | null;
    title: string;
    owner: string;
    metric: string;
    status: string;
    result: string;
  }
): WorkspaceContext {
  const cleanTitle = cleanText(params.title, 180);
  if (!cleanTitle) throw new Error("Outcome title is required.");
  let cleanStatus = cleanText(params.status, 32);
  if (!ALLOWED_OUTCOME_STATUSES.has(cleanStatus)) cleanStatus = "Proposed";

  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  const now = utcNowIso();

  if (params.outcomeId) {
    for (const item of ctx.outcomes) {
      if (item.id === params.outcomeId) {
        item.title = cleanTitle;
        item.owner = cleanText(params.owner, 60) || "Team";
        item.metric = cleanText(params.metric, 120);
        item.status = cleanStatus;
        item.result = cleanText(params.result, 240);
        item.updated_at = now;
        return writeWorkspaceContext(mediaRoot, fileId, ctx);
      }
    }
  }

  ctx.outcomes.unshift({
    id: `out_${randomHex(5)}`,
    title: cleanTitle,
    owner: cleanText(params.owner, 60) || "Team",
    metric: cleanText(params.metric, 120),
    status: cleanStatus,
    result: cleanText(params.result, 240),
    created_at: now,
    updated_at: now,
  });
  ctx.outcomes = ctx.outcomes.slice(0, MAX_OUTCOMES_PER_WORKSPACE);
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function deleteWorkspaceOutcome(
  mediaRoot: string,
  fileId: string,
  outcomeId: string
): WorkspaceContext {
  const oid = cleanText(outcomeId, 40);
  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  ctx.outcomes = ctx.outcomes.filter((o) => o.id !== oid);
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function saveGlossaryEntry(
  mediaRoot: string,
  fileId: string,
  column: string,
  definition: string,
  formula = ""
): WorkspaceContext {
  const colClean = cleanText(column, 120);
  if (!colClean) throw new Error("Column name is required.");

  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  const defClean = cleanText(definition, 600);
  const formulaClean = cleanText(formula, 240);

  if (!defClean && !formulaClean) {
    delete ctx.glossary[colClean];
  } else {
    if (!(colClean in ctx.glossary) && Object.keys(ctx.glossary).length >= MAX_GLOSSARY_ENTRIES) {
      throw new Error("Glossary entry limit reached for this dataset.");
    }
    ctx.glossary[colClean] = {
      definition: defClean,
      formula: formulaClean,
      updated_at: utcNowIso(),
    };
  }
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function addWorkspaceComment(
  mediaRoot: string,
  fileId: string,
  params: { author: string; tag: string; text: string; contextLabel?: string }
): WorkspaceContext {
  const text = cleanText(params.text, 1000);
  if (!text) throw new Error("Note text cannot be empty.");
  const author = cleanText(params.author, 60) || "Team Member";
  let tag = cleanText(params.tag, 32);
  if (!ALLOWED_COMMENT_TAGS.has(tag)) tag = "Insight";

  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  ctx.comments.unshift({
    id: `c_${randomHex(6)}`,
    author,
    tag,
    text,
    context_label: cleanText(params.contextLabel, 120),
    created_at: utcNowIso(),
  });
  ctx.comments = ctx.comments.slice(0, MAX_COMMENTS_PER_WORKSPACE);
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

export function deleteWorkspaceComment(
  mediaRoot: string,
  fileId: string,
  commentId: string
): WorkspaceContext {
  const cid = cleanText(commentId, 40);
  const ctx = loadWorkspaceContext(mediaRoot, fileId);
  ctx.comments = ctx.comments.filter((c) => c.id !== cid);
  return writeWorkspaceContext(mediaRoot, fileId, ctx);
}

// ---------------------------------------------------------------------------
// Data Prep Pipeline & Ethics / Integrity Auditing
// ---------------------------------------------------------------------------

export function applyDataPrep(
  records: DataRecord[],
  columns: string[],
  numericCols: Set<string>,
  prepConfig?: Record<string, unknown> | null
): { records: DataRecord[]; stats: Record<string, unknown> } {
  const cfg = prepConfig || defaultPrep();
  const deduplicate = Boolean(cfg.deduplicate);
  const trimWhitespace = Boolean(cfg.trim_whitespace);
  let strategy = String(cfg.missing_strategy || "keep").toLowerCase();
  if (!ALLOWED_MISSING_STRATEGIES.has(strategy)) strategy = "keep";

  if (!deduplicate && !trimWhitespace && strategy === "keep") {
    return {
      records,
      stats: {
        active: false,
        original_rows: records.length,
        prepared_rows: records.length,
        duplicates_removed: 0,
        rows_dropped_missing: 0,
        cells_imputed: 0,
        cells_trimmed: 0,
      },
    };
  }

  const medians = new Map<string, number>();
  if (strategy === "fill_median") {
    for (const col of numericCols) {
      const nums: number[] = [];
      for (const r of records) {
        const n = parseFloatSafe(r[col]);
        if (n !== null) nums.push(n);
      }
      medians.set(col, nums.length > 0 ? computeMedian(nums) : 0);
    }
  }

  const seenRows = new Set<string>();
  const prepared: DataRecord[] = [];
  let duplicatesRemoved = 0;
  let rowsDroppedMissing = 0;
  let cellsImputed = 0;
  let cellsTrimmed = 0;

  for (const row of records) {
    const newRow: DataRecord = {};
    let hasMissing = false;

    for (const col of columns) {
      let val: string | number = row[col] ?? "";
      if (trimWhitespace && typeof val === "string") {
        const trimmed = val.trim().replace(/\s+/g, " ");
        if (trimmed !== val) cellsTrimmed++;
        val = trimmed;
      }
      if (isMissingCell(val)) {
        hasMissing = true;
        if (strategy === "fill_zero") {
          val = numericCols.has(col) ? 0 : "Unknown";
          cellsImputed++;
        } else if (strategy === "fill_median") {
          if (numericCols.has(col)) {
            const medV = medians.get(col) ?? 0;
            val = Number.isInteger(medV) ? medV : Math.round(medV * 1e4) / 1e4;
          } else {
            val = "Unknown";
          }
          cellsImputed++;
        }
      }
      newRow[col] = val;
    }

    if (strategy === "drop_rows" && hasMissing) {
      rowsDroppedMissing++;
      continue;
    }

    if (deduplicate) {
      const sig = JSON.stringify(columns.map((c) => String(newRow[c] ?? "")));
      if (seenRows.has(sig)) {
        duplicatesRemoved++;
        continue;
      }
      seenRows.add(sig);
    }

    prepared.push(newRow);
  }

  return {
    records: prepared,
    stats: {
      active: true,
      original_rows: records.length,
      prepared_rows: prepared.length,
      duplicates_removed: duplicatesRemoved,
      rows_dropped_missing: rowsDroppedMissing,
      cells_imputed: cellsImputed,
      cells_trimmed: cellsTrimmed,
    },
  };
}

export function computeEthicsAndIntegrityReport(
  allRecords: DataRecord[],
  filteredRecords: DataRecord[],
  columns: string[],
  numericCols: string[],
  categoricalCols: string[]
) {
  const totalRows = allRecords.length;
  const sliceRows = filteredRecords.length;
  const totalCells = Math.max(1, sliceRows * Math.max(1, columns.length));

  let missingCells = 0;
  const colsWithMissing: Array<{ column: string; missing: number; pct: number }> = [];

  for (const col of columns) {
    let colMissing = 0;
    for (const row of filteredRecords) {
      if (isMissingCell(row[col])) colMissing++;
    }
    missingCells += colMissing;
    if (colMissing > 0) {
      const pct = Math.round((colMissing / Math.max(1, sliceRows)) * 1000) / 10;
      colsWithMissing.push({ column: col, missing: colMissing, pct });
    }
  }
  colsWithMissing.sort((a, b) => b.missing - a.missing);

  const completenessPct =
    sliceRows > 0 ? Math.round(((totalCells - missingCells) / totalCells) * 1000) / 10 : 0.0;

  const sampleForDup = filteredRecords.slice(0, 10_000);
  const seen = new Set<string>();
  let duplicateRows = 0;
  for (const row of sampleForDup) {
    const sig = JSON.stringify(columns.map((c) => String(row[c] ?? "")));
    if (seen.has(sig)) duplicateRows++;
    else seen.add(sig);
  }

  const warnings: Array<{ severity: string; category: string; title: string; detail: string }> = [];

  if (sliceRows === 0) {
    warnings.push({
      severity: "high",
      category: "Sample Size",
      title: "Empty filtered slice",
      detail: "Zero rows match the current filters. Avoid drawing conclusions until filters are widened.",
    });
  } else if (sliceRows < 30) {
    warnings.push({
      severity: "medium",
      category: "Sample Size",
      title: `Small sample size (${sliceRows} rows)`,
      detail: "Fewer than 30 records are included in this view. Percentages and averages may fluctuate sharply.",
    });
  }

  if (totalRows > 0 && sliceRows > 0 && sliceRows < totalRows) {
    const coverage = (sliceRows / totalRows) * 100;
    if (coverage < 25) {
      warnings.push({
        severity: "medium",
        category: "Selection Bias",
        title: `Narrow filtered subset (${coverage.toFixed(1)}% of dataset)`,
        detail: `Active filters exclude ${(totalRows - sliceRows).toLocaleString("en-US")} of ${totalRows.toLocaleString("en-US")} rows. Disclose filter scope when presenting.`,
      });
    }
  }

  if (duplicateRows > 0) {
    warnings.push({
      severity: "medium",
      category: "Integrity",
      title: `${duplicateRows.toLocaleString("en-US")} exact duplicate row${duplicateRows !== 1 ? "s" : ""} detected`,
      detail: "Duplicate rows can double-count totals and skew averages. Enable Deduplicate in Data Prep to clean them.",
    });
  }

  if (colsWithMissing.length > 0 && colsWithMissing[0].pct >= 10) {
    const topM = colsWithMissing[0];
    warnings.push({
      severity: topM.pct >= 25 ? "high" : "medium",
      category: "Completeness",
      title: `Missing data in '${topM.column}' (${topM.pct}%)`,
      detail: `${topM.missing.toLocaleString("en-US")} blank entries in '${topM.column}' may introduce non-response bias if ignored.`,
    });
  }

  for (const col of categoricalCols.slice(0, 8)) {
    const counts = new Map<string, number>();
    let totalValid = 0;
    for (const r of filteredRecords) {
      if (!isMissingCell(r[col])) {
        const key = String(r[col]);
        counts.set(key, (counts.get(key) || 0) + 1);
        totalValid++;
      }
    }
    if (totalValid < 10 || counts.size < 2) continue;
    let topVal = "";
    let topCnt = 0;
    for (const [k, cnt] of counts.entries()) {
      if (cnt > topCnt) {
        topCnt = cnt;
        topVal = k;
      }
    }
    const share = (topCnt / totalValid) * 100;
    const isSensitive = SENSITIVE_COLUMN_HINTS.some((hint) => col.toLowerCase().includes(hint));
    if (share >= 75 || (isSensitive && share >= 60)) {
      warnings.push({
        severity: share < 85 ? "medium" : "high",
        category: "Representation Bias",
        title: `Heavy skew in '${col}' (${topVal}: ${share.toFixed(1)}%)`,
        detail: `'${topVal}' makes up ${share.toFixed(1)}% of non-empty records in '${col}'. Headline averages will heavily reflect this dominant group rather than minority segments.`,
      });
      if (warnings.length >= 6) break;
    }
  }

  const categorySnapshots: Record<string, Array<[string, number]>> = {};
  for (const col of categoricalCols.slice(0, 6)) {
    const counts = new Map<string, number>();
    for (const r of filteredRecords) {
      if (!isMissingCell(r[col])) {
        const key = String(r[col]);
        counts.set(key, (counts.get(key) || 0) + 1);
      }
    }
    if (counts.size > 0) {
      categorySnapshots[col] = Array.from(counts.entries())
        .sort((a, b) => b[1] - a[1])
        .slice(0, 6);
    }
  }

  return {
    total_rows: totalRows,
    filtered_rows: sliceRows,
    completeness_pct: completenessPct,
    missing_cells: missingCells,
    duplicate_rows: duplicateRows,
    columns_with_missing: colsWithMissing.slice(0, 8),
    warnings,
    category_snapshots: categorySnapshots,
    numeric_col_count: numericCols.length,
    categorical_col_count: categoricalCols.length,
  };
}

export function computeImpactSummary(mediaRoot: string, fileId: string): Record<string, unknown> {
  const stories = listStoriesForFile(mediaRoot, fileId);
  const ctx = loadWorkspaceContext(mediaRoot, fileId);

  let totalViews = 0;
  let totalEmbeds = 0;
  let helpfulCount = 0;
  let needsContextCount = 0;
  const recentFeedback: Array<Record<string, unknown>> = [];
  const storyStats: Array<Record<string, unknown>> = [];

  for (const st of stories) {
    const an = (st.analytics as Record<string, unknown>) || {};
    const views = Number(an.views || 0);
    const embeds = Number(an.embed_views || 0);
    totalViews += views;
    totalEmbeds += embeds;
    const fbList = Array.isArray(st.feedback) ? (st.feedback as Array<Record<string, unknown>>) : [];
    const stHelpful = fbList.filter((f) => f.sentiment === "helpful").length;
    const stNeeds = fbList.filter((f) => f.sentiment === "needs_context").length;
    helpfulCount += stHelpful;
    needsContextCount += stNeeds;

    storyStats.push({
      story_id: st.story_id,
      title: st.title,
      slides_count: Array.isArray(st.slides) ? st.slides.length : 0,
      views,
      embed_views: embeds,
      helpful: stHelpful,
      needs_context: stNeeds,
      last_viewed_at: an.last_viewed_at || "",
    });

    for (const f of fbList.slice(0, 10)) {
      recentFeedback.push({
        story_id: st.story_id,
        story_title: st.title,
        sentiment: f.sentiment,
        comment: f.comment || "",
        reader_name: f.reader_name || "Stakeholder",
        created_at: f.created_at || "",
      });
    }
  }

  recentFeedback.sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")));
  const totalFb = helpfulCount + needsContextCount;
  const helpfulPct = totalFb > 0 ? Math.round((helpfulCount / totalFb) * 1000) / 10 : null;

  return {
    published_stories: stories.length,
    total_views: totalViews,
    total_embed_views: totalEmbeds,
    total_feedback: totalFb,
    helpful_count: helpfulCount,
    needs_context_count: needsContextCount,
    helpful_pct: helpfulPct,
    story_stats: storyStats,
    recent_feedback: recentFeedback.slice(0, 25),
    outcomes: ctx.outcomes || [],
  };
}

// ---------------------------------------------------------------------------
// Hardened Public CSV / Google Sheets URL Connector (SSRF Protected)
// ---------------------------------------------------------------------------

function normalizePublicCsvUrl(rawUrl: string): string {
  const cleaned = rawUrl.trim();
  const parsed = new URL(cleaned);
  if (parsed.hostname.toLowerCase() === "docs.google.com" && parsed.pathname.includes("/spreadsheets/d/")) {
    const match = /\/spreadsheets\/d\/([A-Za-z0-9_-]+)/.exec(parsed.pathname);
    if (match && !parsed.pathname.includes("/export")) {
      const sheetId = match[1];
      const gidMatch = /gid=(\d+)/.exec(parsed.hash || parsed.search || "");
      const gidParam = gidMatch ? `&gid=${gidMatch[1]}` : "";
      return `https://docs.google.com/spreadsheets/d/${sheetId}/export?format=csv${gidParam}`;
    }
  }
  return cleaned;
}

function isBlockedIp(ip: string): boolean {
  const ipVer = net.isIP(ip);
  if (ipVer === 4) {
    const parts = ip.split(".").map(Number);
    const [a, b] = parts;
    if (a === 0 || a === 10 || a === 127) return true;
    if (a === 169 && b === 254) return true; // link-local & cloud metadata
    if (a === 172 && b >= 16 && b <= 31) return true;
    if (a === 192 && b === 168) return true;
    if (a === 100 && b >= 64 && b <= 127) return true; // CGNAT
    if (a >= 224) return true; // multicast/reserved
    return false;
  }
  if (ipVer === 6) {
    const low = ip.toLowerCase();
    if (low === "::" || low === "::1") return true;
    if (low.startsWith("fc") || low.startsWith("fd")) return true; // unique local
    if (low.startsWith("fe8") || low.startsWith("fe9") || low.startsWith("fea") || low.startsWith("feb")) return true; // link-local
    if (low.startsWith("ff")) return true; // multicast
    if (low.startsWith("::ffff:")) {
      const v4 = low.slice(7);
      if (net.isIP(v4) === 4) return isBlockedIp(v4);
    }
    return false;
  }
  return true;
}

async function validatePublicHttpUrl(urlStr: string): Promise<URL> {
  let parsed: URL;
  try {
    parsed = new URL(urlStr);
  } catch {
    throw new Error("Please enter a complete URL with a valid hostname.");
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("Only http:// and https:// URLs are supported.");
  }
  if (!parsed.hostname) {
    throw new Error("Please enter a complete URL with a valid hostname.");
  }
  if (parsed.username || parsed.password) {
    throw new Error("URLs containing embedded credentials are not allowed.");
  }

  const host = parsed.hostname.toLowerCase().replace(/\.$/, "");
  if (host === "localhost" || host === "ip6-localhost" || host === "metadata.google.internal") {
    throw new Error("Local or internal hostnames are not allowed.");
  }

  if (net.isIP(host)) {
    if (isBlockedIp(host)) {
      throw new Error("Private, loopback, or link-local network addresses are blocked.");
    }
    return parsed;
  }

  let addrs: Array<{ address: string; family: number }>;
  try {
    addrs = await dns.lookup(host, { all: true });
  } catch {
    throw new Error(`Could not resolve host '${host}'.`);
  }
  if (!addrs || addrs.length === 0) {
    throw new Error(`Host '${host}' did not resolve to any address.`);
  }
  for (const addr of addrs) {
    if (isBlockedIp(addr.address)) {
      throw new Error("Private, loopback, or link-local network addresses are blocked.");
    }
  }
  return parsed;
}

export async function fetchPublicCsvUrl(rawUrl: string): Promise<{ originalName: string; rawBytes: Buffer }> {
  if (typeof rawUrl !== "string" || !rawUrl.trim()) {
    throw new Error("Please provide a public CSV or Google Sheets URL.");
  }
  let currentUrl = normalizePublicCsvUrl(rawUrl);
  let parsed = await validatePublicHttpUrl(currentUrl);

  let resp: Response | null = null;
  for (let hop = 0; hop < 5; hop++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10_000);
    try {
      resp = await fetch(currentUrl, {
        method: "GET",
        redirect: "manual",
        headers: {
          "User-Agent": "DataStoryteller-CSVConnector/1.0",
          Accept: "text/csv, text/plain, */*;q=0.5",
        },
        signal: controller.signal,
      });
    } catch (err) {
      clearTimeout(timer);
      throw new Error(`Unable to reach remote URL: ${err instanceof Error ? err.message : String(err)}.`);
    } finally {
      clearTimeout(timer);
    }

    if (resp.status >= 300 && resp.status < 400) {
      const loc = resp.headers.get("location");
      if (!loc) throw new Error(`Remote server returned HTTP ${resp.status} redirect without Location.`);
      currentUrl = new URL(loc, currentUrl).toString();
      parsed = await validatePublicHttpUrl(currentUrl);
      continue;
    }
    break;
  }

  if (!resp) throw new Error("Unable to reach remote URL.");
  if (!resp.ok) throw new Error(`Remote server returned HTTP ${resp.status}.`);

  const chunks: Buffer[] = [];
  let total = 0;
  if (resp.body) {
    const reader = resp.body.getReader();
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value) {
        total += value.byteLength;
        if (total > MAX_REMOTE_CSV_BYTES) {
          throw new Error("Remote CSV exceeds the 15 MB download limit.");
        }
        chunks.push(Buffer.from(value));
      }
    }
  } else {
    const ab = await resp.arrayBuffer();
    if (ab.byteLength > MAX_REMOTE_CSV_BYTES) {
      throw new Error("Remote CSV exceeds the 15 MB download limit.");
    }
    chunks.push(Buffer.from(ab));
  }

  const rawBytes = Buffer.concat(chunks);
  if (rawBytes.toString("utf8").trim().length === 0) {
    throw new Error("The remote URL returned an empty file.");
  }

  const headSample = rawBytes.subarray(0, 512).toString("utf8").trimStart().toLowerCase();
  if (headSample.startsWith("<!doctype html") || headSample.startsWith("<html")) {
    throw new Error(
      "The URL returned an HTML webpage instead of CSV data. Make sure the file or Google Sheet is shared publicly."
    );
  }

  const pathPart = path.basename(parsed.pathname.replace(/\/+$/, "")) || "remote_dataset";
  let baseName = pathPart.replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^[._]+|[._]+$/g, "") || "remote_dataset";
  if (!baseName.toLowerCase().endsWith(".csv")) baseName = `${baseName}.csv`;

  return { originalName: baseName, rawBytes };
}

// ---------------------------------------------------------------------------
// Built-in Sample Datasets
// ---------------------------------------------------------------------------

export const SAMPLE_CATALOG = [
  {
    id: "saas_growth",
    title: "SaaS Revenue & Retention",
    subtitle: "60 quarterly segment records · ARR, Net Retention, Churn & Deal Size",
    filename: "saas_revenue_retention.csv",
    rows_label: "60 rows · 8 cols",
  },
  {
    id: "ecommerce_ops",
    title: "E-Commerce Regional Ops",
    subtitle: "48 fulfillment & margin records · Revenue, Orders, Margin % & Delivery Days",
    filename: "ecommerce_regional_ops.csv",
    rows_label: "48 rows · 8 cols",
  },
  {
    id: "marketing_funnel",
    title: "Marketing Funnel & ROI",
    subtitle: "36 channel campaign records · Spend, Leads, Conversions, Revenue & CAC",
    filename: "marketing_funnel_roi.csv",
    rows_label: "36 rows · 8 cols",
  },
];

function csvLine(fields: Array<string | number>): string {
  return fields
    .map((f) => {
      const s = String(f);
      return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    })
    .join(",");
}

function generateSaasGrowthCsv(): Buffer {
  const lines = [
    csvLine(["Quarter", "Region", "Segment", "ARR_USD", "New_Pipeline_USD", "Net_Retention_Pct", "Churn_Pct", "Active_Accounts"]),
  ];
  const quarters = ["2024-Q1", "2024-Q2", "2024-Q3", "2024-Q4", "2025-Q1"];
  const regions: Array<[string, number, number]> = [
    ["North America", 1.38, 1.04],
    ["Europe", 1.02, 0.99],
    ["Asia Pacific", 0.84, 1.07],
    ["Latin America", 0.52, 0.94],
  ];
  const segments: Array<[string, number, number, number, number]> = [
    ["Enterprise", 420000, 118.5, 2.8, 34],
    ["Mid-Market", 215000, 108.2, 5.1, 112],
    ["SMB", 98000, 96.4, 9.6, 410],
  ];

  quarters.forEach((quarter, qIdx) => {
    const growth = 1.0 + qIdx * 0.085;
    regions.forEach(([region, rMult, retMod], rIdx) => {
      segments.forEach(([segment, baseArr, baseNrr, baseChurn, baseAccts], sIdx) => {
        const seasonal = quarter.endsWith("Q4") ? 1.12 : quarter.endsWith("Q1") ? 0.97 : 1.02;
        const spike = quarter === "2024-Q4" && region === "North America" && segment === "Enterprise" ? 1.42 : 1.0;
        const arr = Math.round(baseArr * rMult * growth * seasonal * spike);
        const pipeline = Math.round(arr * (0.44 + 0.05 * ((qIdx + rIdx) % 3)));
        const nrr = Math.round((baseNrr * retMod + qIdx * 0.6 - sIdx * 0.3) * 10) / 10;
        const churn =
          Math.round(Math.max(1.2, baseChurn - qIdx * 0.18 + (region === "Latin America" ? 0.9 : 0.0)) * 10) / 10;
        const accts = Math.round(baseAccts * rMult * (1.0 + qIdx * 0.06));
        lines.push(csvLine([quarter, region, segment, arr, pipeline, nrr, churn, accts]));
      });
    });
  });
  return Buffer.from(lines.join("\n") + "\n", "utf8");
}

function generateEcommerceOpsCsv(): Buffer {
  const lines = [
    csvLine(["Month", "Region", "Category", "Revenue_USD", "Orders", "Gross_Margin_Pct", "Avg_Delivery_Days", "Return_Rate_Pct"]),
  ];
  const months = ["2025-01", "2025-02", "2025-03", "2025-04"];
  const regions: Array<[string, number, number]> = [
    ["West", 1.24, 2.4],
    ["Northeast", 1.16, 2.7],
    ["Midwest", 0.88, 3.1],
    ["South", 0.96, 3.4],
  ];
  const categories: Array<[string, number, number, number, number]> = [
    ["Electronics", 185000, 920, 26.5, 6.2],
    ["Home & Living", 132000, 1280, 41.2, 3.4],
    ["Apparel", 118000, 1740, 48.0, 9.8],
  ];

  months.forEach((month, mIdx) => {
    const trend = 1.0 + mIdx * 0.06;
    regions.forEach(([region, rMult, baseDays]) => {
      categories.forEach(([cat, baseRev, baseOrders, baseMargin, baseRet]) => {
        const promo = month === "2025-03" && cat === "Electronics" && region === "West" ? 1.28 : 1.0;
        const rev = Math.round(baseRev * rMult * trend * promo);
        const orders = Math.round(baseOrders * rMult * trend * (promo > 1 ? 1.15 : 1.0));
        const margin = Math.round((baseMargin - (promo > 1 ? 1.8 : 0.0) + mIdx * 0.4) * 10) / 10;
        const days = Math.round((baseDays + (cat === "Home & Living" ? 0.6 : 0.0) - mIdx * 0.1) * 10) / 10;
        const ret = Math.round((baseRet + (region === "South" && cat === "Apparel" ? 0.8 : 0.0)) * 10) / 10;
        lines.push(csvLine([month, region, cat, rev, orders, margin, days, ret]));
      });
    });
  });
  return Buffer.from(lines.join("\n") + "\n", "utf8");
}

function generateMarketingFunnelCsv(): Buffer {
  const lines = [
    csvLine(["Month", "Channel", "Region", "Ad_Spend_USD", "Qualified_Leads", "Conversions", "Attributed_Revenue_USD", "CAC_USD"]),
  ];
  const months = ["2025-01", "2025-02", "2025-03"];
  const channels: Array<[string, number, number, number, number]> = [
    ["Organic Search", 18000, 520, 0.14, 1850],
    ["Paid Search", 46000, 610, 0.11, 1720],
    ["Partner Referrals", 14000, 240, 0.24, 2400],
    ["Paid Social", 38000, 490, 0.06, 1340],
  ];
  const regions: Array<[string, number]> = [
    ["North America", 1.25],
    ["Europe", 0.98],
    ["Asia Pacific", 0.82],
  ];

  months.forEach((month, mIdx) => {
    const lift = 1.0 + mIdx * 0.07;
    channels.forEach(([chName, baseSpend, baseLeads, convRate, acv]) => {
      regions.forEach(([regName, regMult]) => {
        const spend = Math.round(baseSpend * regMult * (1.0 + mIdx * 0.04));
        const leads = Math.round(baseLeads * regMult * lift);
        const conversions = Math.max(1, Math.round(leads * convRate));
        const revenue = Math.round(
          conversions * acv * (chName === "Partner Referrals" && mIdx === 2 ? 1.18 : 1.0)
        );
        const cac = Math.round((spend / conversions) * 100) / 100;
        lines.push(csvLine([month, chName, regName, spend, leads, conversions, revenue, cac]));
      });
    });
  });
  return Buffer.from(lines.join("\n") + "\n", "utf8");
}

export function materializeSampleDataset(
  sampleId: string,
  mediaRoot: string
): { fileId: string; savedFilename: string; originalName: string } {
  fs.mkdirSync(mediaRoot, { recursive: true });
  if (sampleId === "saas_growth") {
    const fileId = "sample_saas_growth";
    const savedFilename = `${fileId}.csv`;
    const target = path.join(mediaRoot, savedFilename);
    if (!fs.existsSync(target)) fs.writeFileSync(target, generateSaasGrowthCsv());
    return { fileId, savedFilename, originalName: "SaaS_Revenue_and_Retention.csv" };
  }
  if (sampleId === "ecommerce_ops") {
    const fileId = "sample_ecommerce_ops";
    const savedFilename = `${fileId}.csv`;
    const target = path.join(mediaRoot, savedFilename);
    if (!fs.existsSync(target)) fs.writeFileSync(target, generateEcommerceOpsCsv());
    return { fileId, savedFilename, originalName: "Ecommerce_Regional_Ops.csv" };
  }
  if (sampleId === "marketing_funnel") {
    const fileId = "sample_marketing_funnel";
    const savedFilename = `${fileId}.csv`;
    const target = path.join(mediaRoot, savedFilename);
    if (!fs.existsSync(target)) fs.writeFileSync(target, generateMarketingFunnelCsv());
    return { fileId, savedFilename, originalName: "Marketing_Funnel_and_ROI.csv" };
  }
  throw new Error("Unknown sample dataset identifier.");
}
