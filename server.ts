/**
 * Data Storyteller — Production & Development HTTP Server (Node.js 22 native TypeScript).
 *
 * Binds 0.0.0.0:${PORT || 3000} with zero external npm or Python runtime dependencies
 * so Cloud Run containers boot immediately and pass PORT=3000 health checks cleanly.
 */

import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import type { IncomingMessage, ServerResponse } from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { GeminiServiceError, buildDatasetContextBrief, callGeminiText } from "./server/ai.ts";
import {
  ALLOWED_EXTENSIONS,
  MAX_ANALYZE_RESPONSE_ROWS,
  MAX_UPLOAD_BYTES,
  applyDynamicFilters,
  clearDatasetCache,
  computeNumericSummary,
  extractMultipartFile,
  generatePlotlyChart,
  loadDatasetCached,
  resolveSafeMediaPath,
  resolveSafeStaticPath,
} from "./server/data.ts";
import {
  ALLOWED_ROLES,
  addStoryFeedback,
  addWorkspaceComment,
  appendAuditEvent,
  applyDataPrep,
  computeEthicsAndIntegrityReport,
  computeImpactSummary,
  deleteWorkspaceAnnotation,
  deleteWorkspaceComment,
  deleteWorkspaceOutcome,
  fetchPublicCsvUrl,
  listStoriesForFile,
  loadStory,
  loadWorkspaceContext,
  materializeSampleDataset,
  recordStoryTelemetry,
  saveGlossaryEntry,
  saveStory,
  saveWorkspaceAnnotation,
  saveWorkspaceEthicsNotes,
  saveWorkspaceOutcome,
  saveWorkspacePrep,
  updateWorkspaceLineage,
} from "./server/store.ts";
import { renderDashboardHtml, renderLandingHtml, renderStoryReaderHtml } from "./server/templates.ts";
import type { FileSession } from "./server/templates.ts";

const ROOT_DIR = path.dirname(fileURLToPath(import.meta.url));
const BACKEND_DIR = path.join(ROOT_DIR, "Backend");
const STATIC_ROOT = path.join(BACKEND_DIR, "dashboard", "static");

function loadDotenvFile(envPath: string): void {
  if (!fs.existsSync(envPath)) return;
  try {
    const content = fs.readFileSync(envPath, "utf8");
    for (const rawLine of content.split(/\r?\n/)) {
      const line = rawLine.trim();
      if (!line || line.startsWith("#") || !line.includes("=")) continue;
      const idx = line.indexOf("=");
      const key = line.slice(0, idx).trim();
      const val = line
        .slice(idx + 1)
        .trim()
        .replace(/^["']|["']$/g, "");
      if (key && val && !(key in process.env)) {
        process.env[key] = val;
      }
    }
  } catch {
    // Ignore unreadable optional .env
  }
}

loadDotenvFile(path.join(BACKEND_DIR, ".env"));
loadDotenvFile(path.join(ROOT_DIR, ".env"));

function resolveWritableMediaRoot(): string {
  const preferred = path.join(BACKEND_DIR, "media");
  try {
    fs.mkdirSync(preferred, { recursive: true });
    fs.accessSync(preferred, fs.constants.W_OK);
    return preferred;
  } catch {
    const fallback = path.join(os.tmpdir(), "data-storyteller-media");
    fs.mkdirSync(fallback, { recursive: true });
    return fallback;
  }
}

const MEDIA_ROOT = resolveWritableMediaRoot();
const HOST = process.env.HOST || "0.0.0.0";
const PORT = Number(process.env.PORT || "3000") || 3000;

interface SessionState {
  csrf_token: string;
  file_session: FileSession | null;
  role: string;
  actor: string;
  is_owner: boolean;
}

const SESSIONS = new Map<string, SessionState>();
const ORIGINAL_NAMES = new Map<string, string>();

const MIME_TYPES: Record<string, string> = {
  ".svg": "image/svg+xml",
  ".css": "text/css; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
  ".txt": "text/plain; charset=utf-8",
};

function isHttps(req: IncomingMessage): boolean {
  const proto = String(req.headers["x-forwarded-proto"] || "").toLowerCase();
  return proto === "https";
}

function parseCookies(header: string | undefined): Record<string, string> {
  const result: Record<string, string> = {};
  if (!header) return result;
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    const k = part.slice(0, idx).trim();
    const v = part.slice(idx + 1).trim();
    if (k) result[k] = v;
  }
  return result;
}

function getOrCreateSession(req: IncomingMessage): { sid: string; session: SessionState; isNew: boolean } {
  const cookies = parseCookies(req.headers.cookie);
  const sid = cookies.ds_sid;
  if (sid && SESSIONS.has(sid)) {
    return { sid, session: SESSIONS.get(sid)!, isNew: false };
  }
  const newSid = crypto.randomBytes(32).toString("base64url");
  const session: SessionState = {
    csrf_token: crypto.randomBytes(24).toString("base64url"),
    file_session: null,
    role: "admin",
    actor: "Workspace Owner",
    is_owner: true,
  };
  SESSIONS.set(newSid, session);
  return { sid: newSid, session, isNew: true };
}

function buildSessionCookie(req: IncomingMessage, sid: string): string {
  if (isHttps(req)) {
    return `ds_sid=${sid}; Path=/; HttpOnly; Secure; SameSite=None; Partitioned`;
  }
  return `ds_sid=${sid}; Path=/; HttpOnly; SameSite=Lax`;
}

function getGovernanceState(session: SessionState) {
  let role = session.role || "admin";
  if (!ALLOWED_ROLES.has(role)) {
    role = "admin";
    session.role = role;
  }
  const actor = String(session.actor || "Workspace Owner");
  const passcodeRequired = Boolean((process.env.ADMIN_PASSCODE || "").trim());
  return {
    role,
    actor,
    can_edit: role === "editor" || role === "admin",
    is_admin: role === "admin",
    passcode_required: passcodeRequired,
  };
}

function sendHtml(
  req: IncomingMessage,
  res: ServerResponse,
  statusCode: number,
  htmlBody: string,
  sid: string,
  isNew: boolean
): void {
  const buf = Buffer.from(htmlBody, "utf8");
  const headers: Record<string, string | number> = {
    "Content-Type": "text/html; charset=utf-8",
    "Content-Length": buf.length,
  };
  if (isNew) headers["Set-Cookie"] = buildSessionCookie(req, sid);
  res.writeHead(statusCode, headers);
  res.end(req.method === "HEAD" ? undefined : buf);
}

function sendJson(
  req: IncomingMessage,
  res: ServerResponse,
  statusCode: number,
  payload: unknown,
  sid?: string | null,
  isNew = false
): void {
  const buf = Buffer.from(JSON.stringify(payload), "utf8");
  const headers: Record<string, string | number> = {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": buf.length,
  };
  if (sid && isNew) headers["Set-Cookie"] = buildSessionCookie(req, sid);
  res.writeHead(statusCode, headers);
  res.end(req.method === "HEAD" ? undefined : buf);
}

function sendRedirect(
  req: IncomingMessage,
  res: ServerResponse,
  location: string,
  sid?: string | null,
  isNew = false
): void {
  const headers: Record<string, string | number> = {
    Location: location,
    "Content-Length": 0,
  };
  if (sid && isNew) headers["Set-Cookie"] = buildSessionCookie(req, sid);
  res.writeHead(302, headers);
  res.end();
}

function requireEditor(
  req: IncomingMessage,
  res: ServerResponse,
  session: SessionState,
  sid: string,
  isNew: boolean
) {
  const gov = getGovernanceState(session);
  if (!gov.can_edit) {
    sendJson(
      req,
      res,
      403,
      {
        error:
          "Read-only Viewer role is active. Switch to Editor or Admin in the Governance tab to make changes.",
      },
      sid,
      isNew
    );
    return null;
  }
  return gov;
}

function readBody(req: IncomingMessage): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    let total = 0;
    req.on("data", (chunk: Buffer) => {
      total += chunk.length;
      if (total > MAX_UPLOAD_BYTES) {
        reject(new Error("Request payload exceeds size limit."));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", (err) => reject(err));
  });
}

async function parseJsonBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  const body = await readBody(req);
  if (body.length === 0) return {};
  const data = JSON.parse(body.toString("utf8"));
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new Error("Request body must be a JSON object.");
  }
  return data as Record<string, unknown>;
}

function getValidFileSession(session: SessionState, queryFilename?: string | null): FileSession | null {
  const fsess = session.file_session;
  if (fsess && fsess.filename) {
    try {
      const p = resolveSafeMediaPath(MEDIA_ROOT, fsess.filename);
      if (fs.existsSync(p)) return fsess;
    } catch {
      // fall through
    }
    session.file_session = null;
  }

  if (queryFilename) {
    try {
      const p = resolveSafeMediaPath(MEDIA_ROOT, queryFilename);
      if (fs.existsSync(p)) {
        const { metadata } = loadDatasetCached(p);
        const baseName = path.basename(p);
        const fileId = path.parse(baseName).name;
        const fallback: FileSession = {
          file_id: fileId,
          filename: baseName,
          original_name: ORIGINAL_NAMES.get(baseName) || baseName,
          metadata,
        };
        session.file_session = fallback;
        return fallback;
      }
    } catch {
      return null;
    }
  }
  return null;
}

function loadPreparedDataset(fullPath: string, fileId: string) {
  const { columns, records: rawRecords, metadata } = loadDatasetCached(fullPath);
  let prepCfg: Record<string, unknown> = {};
  try {
    prepCfg = loadWorkspaceContext(MEDIA_ROOT, fileId).prep;
  } catch {
    prepCfg = {};
  }
  const numericCols = new Set(Object.keys(metadata.numerical || {}));
  const { records: preparedRecords, stats: prepStats } = applyDataPrep(
    rawRecords,
    columns,
    numericCols,
    prepCfg
  );
  return { columns, records: preparedRecords, metadata, prepStats };
}

function timingSafeEquals(a: string, b: string): boolean {
  const bufA = Buffer.from(a, "utf8");
  const bufB = Buffer.from(b, "utf8");
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

async function handleRequest(req: IncomingMessage, res: ServerResponse): Promise<void> {
  const method = (req.method || "GET").toUpperCase();
  const url = new URL(req.url || "/", `http://${req.headers.host || "localhost"}`);
  const pathname = url.pathname;

  // Health check endpoints for Cloud Run probes
  if ((method === "GET" || method === "HEAD") && (pathname === "/health" || pathname === "/healthz")) {
    sendJson(req, res, 200, { status: "ok" });
    return;
  }

  if (method === "GET" || method === "HEAD") {
    if (pathname.startsWith("/static/")) {
      const rel = pathname.slice("/static/".length);
      const asset = resolveSafeStaticPath(STATIC_ROOT, rel);
      if (!asset) {
        res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
        res.end("Static asset not found");
        return;
      }
      const ext = path.extname(asset).toLowerCase();
      const data = fs.readFileSync(asset);
      res.writeHead(200, {
        "Content-Type": MIME_TYPES[ext] || "application/octet-stream",
        "Content-Length": data.length,
        "Cache-Control": "no-cache",
      });
      res.end(method === "HEAD" ? undefined : data);
      return;
    }

    if (pathname === "/favicon.ico") {
      sendRedirect(req, res, "/static/dashboard/favicon.svg");
      return;
    }

    const { sid, session, isNew } = getOrCreateSession(req);

    if (pathname === "/") {
      const active = getValidFileSession(session);
      const page = renderLandingHtml(session.csrf_token, active);
      sendHtml(req, res, 200, page, sid, isNew);
      return;
    }

    if (pathname === "/dashboard" || pathname === "/dashboard/") {
      const queryFile = url.searchParams.get("file");
      const active = getValidFileSession(session, queryFile);
      if (!active) {
        sendRedirect(req, res, "/", sid, isNew);
        return;
      }
      const page = renderDashboardHtml(session.csrf_token, active);
      sendHtml(req, res, 200, page, sid, isNew);
      return;
    }

    if (pathname.startsWith("/story/") || pathname.startsWith("/embed/")) {
      const isEmbed = pathname.startsWith("/embed/");
      const prefix = isEmbed ? "/embed/" : "/story/";
      const storyId = decodeURIComponent(pathname.slice(prefix.length)).replace(/^\/+|\/+$/g, "");
      const story = loadStory(MEDIA_ROOT, storyId);
      if (!story) {
        res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
        res.end("Story not found");
        return;
      }
      let glossary: Record<string, { definition?: string; formula?: string }> = {};
      let ethicsNotes: Record<string, unknown> = {};
      let lineage: Record<string, unknown> = {};
      if (typeof story.file_id === "string" && story.file_id) {
        try {
          const ws = loadWorkspaceContext(MEDIA_ROOT, story.file_id);
          glossary = ws.glossary;
          ethicsNotes = ws.ethics_notes;
          lineage = ws.lineage;
        } catch {
          glossary = {};
        }
      }
      const page = renderStoryReaderHtml({
        csrfToken: session.csrf_token,
        story,
        glossary,
        isEmbed,
        ethicsNotes,
        lineage,
      });
      sendHtml(req, res, 200, page, sid, isNew);
      return;
    }

    if (pathname === "/api/stories" || pathname === "/api/stories/") {
      const fileId = url.searchParams.get("file_id") || "";
      const stories = listStoriesForFile(MEDIA_ROOT, fileId);
      sendJson(req, res, 200, { stories }, sid, isNew);
      return;
    }

    if (pathname.startsWith("/api/stories/")) {
      const storyId = decodeURIComponent(pathname.slice("/api/stories/".length)).replace(/^\/+|\/+$/g, "");
      const story = loadStory(MEDIA_ROOT, storyId);
      if (!story) {
        sendJson(req, res, 404, { error: "Story not found." }, sid, isNew);
        return;
      }
      sendJson(req, res, 200, { story }, sid, isNew);
      return;
    }

    if (pathname.startsWith("/api/workspace/")) {
      const parts = decodeURIComponent(pathname.slice("/api/workspace/".length))
        .split("/")
        .filter(Boolean);
      if (parts.length === 1) {
        try {
          const ctx = loadWorkspaceContext(MEDIA_ROOT, parts[0]);
          ctx.impact = computeImpactSummary(MEDIA_ROOT, parts[0]);
          ctx.governance = getGovernanceState(session);
          sendJson(req, res, 200, ctx, sid, isNew);
        } catch (err) {
          sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
        }
        return;
      }
    }

    res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Not Found");
    return;
  }

  if (method === "POST") {
    const { sid, session, isNew } = getOrCreateSession(req);

    if (pathname === "/session/clear" || pathname === "/session/clear/") {
      try {
        await readBody(req);
      } catch {
        // ignore
      }
      session.file_session = null;
      sendRedirect(req, res, "/", sid, isNew);
      return;
    }

    if (pathname === "/api/upload" || pathname === "/api/upload/") {
      const gov = requireEditor(req, res, session, sid, isNew);
      if (!gov) return;
      let body: Buffer;
      try {
        body = await readBody(req);
      } catch (err) {
        sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
        return;
      }
      const { filename: origName, data: fileBytes } = extractMultipartFile(
        String(req.headers["content-type"] || ""),
        body
      );
      if (!origName || !fileBytes) {
        sendJson(req, res, 400, { error: "No file uploaded." }, sid, isNew);
        return;
      }
      const cleanOrig = path.basename(origName);
      const ext = path.extname(cleanOrig).toLowerCase();
      if (!ALLOWED_EXTENSIONS.has(ext)) {
        sendJson(req, res, 400, { error: "Only .csv and .xlsx files are allowed." }, sid, isNew);
        return;
      }
      const fileId = crypto.randomUUID();
      const savedFilename = `${fileId}${ext}`;
      fs.mkdirSync(MEDIA_ROOT, { recursive: true });
      const fullPath = resolveSafeMediaPath(MEDIA_ROOT, savedFilename);
      fs.writeFileSync(fullPath, fileBytes);

      let metadata;
      try {
        metadata = loadDatasetCached(fullPath).metadata;
      } catch (err) {
        if (fs.existsSync(fullPath)) fs.unlinkSync(fullPath);
        sendJson(
          req,
          res,
          400,
          { error: `Could not parse dataset: ${err instanceof Error ? err.message : String(err)}` },
          sid,
          isNew
        );
        return;
      }

      updateWorkspaceLineage(MEDIA_ROOT, fileId, {
        sourceType: "upload",
        originalName: cleanOrig,
        originalRows: metadata.row_count,
        originalCols: metadata.columns.length,
      });
      appendAuditEvent(MEDIA_ROOT, fileId, {
        action: "dataset.upload",
        detail: `Uploaded ${cleanOrig} (${metadata.row_count} rows)`,
        actor: gov.actor,
        role: gov.role,
      });

      ORIGINAL_NAMES.set(savedFilename, cleanOrig);
      const payload: FileSession = {
        file_id: fileId,
        filename: savedFilename,
        original_name: cleanOrig,
        metadata,
      };
      session.file_session = payload;
      sendJson(req, res, 201, payload, sid, isNew);
      return;
    }

    if (pathname === "/api/connect/url" || pathname === "/api/connect/url/") {
      const gov = requireEditor(req, res, session, sid, isNew);
      if (!gov) return;
      let data: Record<string, unknown>;
      try {
        data = await parseJsonBody(req);
      } catch (err) {
        sendJson(req, res, 400, { error: `Invalid JSON: ${err instanceof Error ? err.message : String(err)}` }, sid, isNew);
        return;
      }
      const rawUrl = String(data.url || "").trim();
      let originalName: string;
      let rawBytes: Buffer;
      try {
        ({ originalName, rawBytes } = await fetchPublicCsvUrl(rawUrl));
      } catch (err) {
        sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
        return;
      }

      const fileId = crypto.randomUUID();
      const savedFilename = `${fileId}.csv`;
      fs.mkdirSync(MEDIA_ROOT, { recursive: true });
      const fullPath = resolveSafeMediaPath(MEDIA_ROOT, savedFilename);
      fs.writeFileSync(fullPath, rawBytes);

      let metadata;
      try {
        metadata = loadDatasetCached(fullPath).metadata;
      } catch (err) {
        if (fs.existsSync(fullPath)) fs.unlinkSync(fullPath);
        sendJson(
          req,
          res,
          400,
          { error: `Could not parse remote CSV: ${err instanceof Error ? err.message : String(err)}` },
          sid,
          isNew
        );
        return;
      }

      updateWorkspaceLineage(MEDIA_ROOT, fileId, {
        sourceType: "live_url",
        originalName,
        sourceUrl: rawUrl,
        originalRows: metadata.row_count,
        originalCols: metadata.columns.length,
      });
      appendAuditEvent(MEDIA_ROOT, fileId, {
        action: "dataset.connect_url",
        detail: `Connected public URL (${originalName}, ${metadata.row_count} rows)`,
        actor: gov.actor,
        role: gov.role,
      });

      ORIGINAL_NAMES.set(savedFilename, originalName);
      const payload: FileSession = {
        file_id: fileId,
        filename: savedFilename,
        original_name: originalName,
        metadata,
      };
      session.file_session = payload;
      sendJson(req, res, 201, payload, sid, isNew);
      return;
    }

    if (pathname === "/api/connect/sample" || pathname === "/api/connect/sample/") {
      const gov = getGovernanceState(session);
      let data: Record<string, unknown>;
      try {
        data = await parseJsonBody(req);
      } catch (err) {
        sendJson(req, res, 400, { error: `Invalid JSON: ${err instanceof Error ? err.message : String(err)}` }, sid, isNew);
        return;
      }
      const sampleId = String(data.sample_id || "").trim();
      try {
        const { fileId, savedFilename, originalName } = materializeSampleDataset(sampleId, MEDIA_ROOT);
        const fullPath = resolveSafeMediaPath(MEDIA_ROOT, savedFilename);
        const { metadata } = loadDatasetCached(fullPath);

        updateWorkspaceLineage(MEDIA_ROOT, fileId, {
          sourceType: "sample",
          originalName,
          originalRows: metadata.row_count,
          originalCols: metadata.columns.length,
        });
        appendAuditEvent(MEDIA_ROOT, fileId, {
          action: "dataset.connect_sample",
          detail: `Loaded sample dataset '${originalName}'`,
          actor: gov.actor,
          role: gov.role,
        });

        ORIGINAL_NAMES.set(savedFilename, originalName);
        const payload: FileSession = {
          file_id: fileId,
          filename: savedFilename,
          original_name: originalName,
          metadata,
        };
        session.file_session = payload;
        sendJson(req, res, 200, payload, sid, isNew);
      } catch (err) {
        sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
      }
      return;
    }

    if (pathname === "/api/analyze" || pathname === "/api/analyze/") {
      let data: Record<string, unknown>;
      try {
        data = await parseJsonBody(req);
      } catch (err) {
        sendJson(req, res, 400, { error: `Invalid JSON: ${err instanceof Error ? err.message : String(err)}` }, sid, isNew);
        return;
      }
      const fileId = data.file_id;
      const filename = data.filename;
      const filters = data.filters || {};
      if (!fileId || !filename) {
        sendJson(req, res, 400, { error: "file_id and filename are required." }, sid, isNew);
        return;
      }
      let fullPath: string;
      try {
        fullPath = resolveSafeMediaPath(MEDIA_ROOT, String(filename));
      } catch (err) {
        sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
        return;
      }
      if (!fs.existsSync(fullPath)) {
        sendJson(req, res, 404, { error: "File not found." }, sid, isNew);
        return;
      }
      try {
        const { columns, records, metadata, prepStats } = loadPreparedDataset(fullPath, String(fileId));
        const filtered = applyDynamicFilters(records, columns, filters);
        const sliced = filtered.slice(0, MAX_ANALYZE_RESPONSE_ROWS);
        const numericalCols = Object.keys(metadata.numerical || {});
        const categoricalCols = Object.keys(metadata.categorical || {});
        const summaryStats = computeNumericSummary(filtered, numericalCols);
        const ethicsReport = computeEthicsAndIntegrityReport(
          records,
          filtered,
          columns,
          numericalCols,
          categoricalCols
        );
        sendJson(
          req,
          res,
          200,
          {
            total_rows: records.length,
            filtered_rows: filtered.length,
            returned_rows: sliced.length,
            truncated: filtered.length > MAX_ANALYZE_RESPONSE_ROWS,
            columns,
            summary_stats: summaryStats,
            prep_stats: prepStats,
            ethics_report: ethicsReport,
            data: sliced,
          },
          sid,
          isNew
        );
      } catch (err) {
        sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
      }
      return;
    }

    if (pathname === "/api/chart/generate" || pathname === "/api/chart/generate/") {
      let data: Record<string, unknown>;
      try {
        data = await parseJsonBody(req);
      } catch (err) {
        sendJson(req, res, 400, { error: `Invalid JSON: ${err instanceof Error ? err.message : String(err)}` }, sid, isNew);
        return;
      }
      const { file_id, filename, filters = {}, chart_type, x_axis, y_axis } = data;
      if (!file_id || !filename || !chart_type || !x_axis || !y_axis) {
        sendJson(
          req,
          res,
          400,
          { error: "file_id, filename, chart_type, x_axis, and y_axis are required." },
          sid,
          isNew
        );
        return;
      }
      let fullPath: string;
      try {
        fullPath = resolveSafeMediaPath(MEDIA_ROOT, String(filename));
      } catch (err) {
        sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
        return;
      }
      if (!fs.existsSync(fullPath)) {
        sendJson(req, res, 404, { error: "File not found." }, sid, isNew);
        return;
      }
      try {
        const { columns, records } = loadPreparedDataset(fullPath, String(file_id));
        const filtered = applyDynamicFilters(records, columns, filters);
        if (filtered.length === 0) {
          sendJson(
            req,
            res,
            400,
            {
              error:
                "No data matches your active filters. Try widening a range slider or clearing category filters.",
            },
            sid,
            isNew
          );
          return;
        }
        const chartData = generatePlotlyChart(
          filtered,
          columns,
          String(chart_type),
          String(x_axis),
          String(y_axis)
        );
        sendJson(req, res, 200, { success: true, chart_data: chartData }, sid, isNew);
      } catch (err) {
        sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
      }
      return;
    }

    if (pathname === "/api/ai/ask" || pathname === "/api/ai/ask/") {
      const gov = getGovernanceState(session);
      let data: Record<string, unknown>;
      try {
        data = await parseJsonBody(req);
      } catch (err) {
        sendJson(req, res, 400, { error: `Invalid JSON: ${err instanceof Error ? err.message : String(err)}` }, sid, isNew);
        return;
      }
      const fileId = String(data.file_id || "").trim();
      const filename = String(data.filename || "").trim();
      const filters = data.filters && typeof data.filters === "object" ? (data.filters as Record<string, unknown>) : {};
      const mode = String(data.mode || "qa").trim().toLowerCase();
      const question = String(data.question || "").trim();
      const audience = String(data.audience || "executive").trim().toLowerCase();
      const detailLevel = String(data.detail_level || "standard").trim().toLowerCase();
      const activeChart =
        data.active_chart && typeof data.active_chart === "object"
          ? (data.active_chart as Record<string, unknown>)
          : {};

      if (!fileId || !filename) {
        sendJson(req, res, 400, { error: "file_id and filename are required." }, sid, isNew);
        return;
      }
      let fullPath: string;
      try {
        fullPath = resolveSafeMediaPath(MEDIA_ROOT, filename);
      } catch (err) {
        sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
        return;
      }
      if (!fs.existsSync(fullPath)) {
        sendJson(req, res, 404, { error: "File not found." }, sid, isNew);
        return;
      }
      try {
        const { columns, records, metadata } = loadPreparedDataset(fullPath, fileId);
        const filtered = applyDynamicFilters(records, columns, filters);
        const numCols = Object.keys(metadata.numerical || {});
        const catCols = Object.keys(metadata.categorical || {});
        const summaryStats = computeNumericSummary(filtered, numCols);
        const ethics = computeEthicsAndIntegrityReport(records, filtered, columns, numCols, catCols);
        const wsCtx = loadWorkspaceContext(MEDIA_ROOT, fileId);
        const datasetName =
          ORIGINAL_NAMES.get(filename) || wsCtx.lineage.original_name || filename;

        const brief = buildDatasetContextBrief({
          datasetName,
          totalRows: records.length,
          filteredRows: filtered.length,
          columns,
          summaryStats,
          categorySnapshots: ethics.category_snapshots,
          activeChart,
          activeFilters: filters,
          glossary: wsCtx.glossary,
          ethicsSummary: ethics,
        });
        const result = await callGeminiText({
          prompt: question,
          contextBrief: brief,
          audience,
          detailLevel,
          mode,
        });
        appendAuditEvent(MEDIA_ROOT, fileId, {
          action: `ai.${mode}`,
          detail: `AI ${mode} (${audience}/${detailLevel})${question ? `: ${question.slice(0, 90)}` : ""}`,
          actor: gov.actor,
          role: gov.role,
        });
        sendJson(req, res, 200, result, sid, isNew);
      } catch (err) {
        if (err instanceof GeminiServiceError) {
          sendJson(req, res, err.statusCode, { error: err.message }, sid, isNew);
        } else {
          sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
        }
      }
      return;
    }

    if (pathname === "/api/governance/role" || pathname === "/api/governance/role/") {
      let data: Record<string, unknown>;
      try {
        data = await parseJsonBody(req);
      } catch (err) {
        sendJson(req, res, 400, { error: `Invalid JSON: ${err instanceof Error ? err.message : String(err)}` }, sid, isNew);
        return;
      }
      const requestedRole = String(data.role || "").trim().toLowerCase();
      const actor = String(data.actor || "").trim().slice(0, 60);
      const passcode = String(data.passcode || "");
      const fileId = String(data.file_id || "").trim();

      if (!ALLOWED_ROLES.has(requestedRole)) {
        sendJson(req, res, 400, { error: "Role must be viewer, editor, or admin." }, sid, isNew);
        return;
      }

      const envPasscode = (process.env.ADMIN_PASSCODE || "").trim();
      if (requestedRole === "editor" || requestedRole === "admin") {
        if (envPasscode) {
          if (!timingSafeEquals(passcode, envPasscode)) {
            sendJson(
              req,
              res,
              403,
              { error: "Admin passcode required to elevate to Editor or Admin." },
              sid,
              isNew
            );
            return;
          }
        } else if (!session.is_owner) {
          sendJson(req, res, 403, { error: "Only the workspace owner can elevate roles." }, sid, isNew);
          return;
        }
      }

      session.role = requestedRole;
      if (actor) session.actor = actor;
      const gov = getGovernanceState(session);
      if (fileId) {
        try {
          appendAuditEvent(MEDIA_ROOT, fileId, {
            action: "governance.role_change",
            detail: `Active workspace role set to ${requestedRole.toUpperCase()}`,
            actor: gov.actor,
            role: gov.role,
          });
        } catch {
          // ignore invalid file_id
        }
      }
      sendJson(req, res, 200, { governance: gov }, sid, isNew);
      return;
    }

    if (pathname === "/api/stories" || pathname === "/api/stories/") {
      const gov = requireEditor(req, res, session, sid, isNew);
      if (!gov) return;
      let data: Record<string, unknown>;
      try {
        data = await parseJsonBody(req);
      } catch (err) {
        sendJson(req, res, 400, { error: `Invalid JSON: ${err instanceof Error ? err.message : String(err)}` }, sid, isNew);
        return;
      }
      const fileId = String(data.file_id || "").trim();
      const filename = String(data.filename || "").trim();
      if (!fileId || !filename) {
        sendJson(req, res, 400, { error: "file_id and filename are required." }, sid, isNew);
        return;
      }
      try {
        const fullPath = resolveSafeMediaPath(MEDIA_ROOT, filename);
        if (!fs.existsSync(fullPath)) {
          sendJson(req, res, 404, { error: "Dataset file not found." }, sid, isNew);
          return;
        }
        const saved = saveStory(MEDIA_ROOT, {
          storyId: typeof data.story_id === "string" ? data.story_id : null,
          fileId,
          filename,
          originalName: String(data.original_name || filename),
          title: String(data.title || "Untitled Data Story"),
          subtitle: String(data.subtitle || ""),
          slides: data.slides || [],
        });
        appendAuditEvent(MEDIA_ROOT, fileId, {
          action: "story.publish",
          detail: `Saved story '${saved.title}' (${Array.isArray(saved.slides) ? saved.slides.length : 0} slides)`,
          actor: gov.actor,
          role: gov.role,
        });
        sendJson(req, res, 200, { story: saved }, sid, isNew);
      } catch (err) {
        sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
      }
      return;
    }

    if (pathname.startsWith("/api/stories/")) {
      const parts = decodeURIComponent(pathname.slice("/api/stories/".length))
        .split("/")
        .filter(Boolean);
      if (parts.length === 2 && parts[1] === "telemetry") {
        try {
          const data = await parseJsonBody(req);
          const analytics = recordStoryTelemetry(MEDIA_ROOT, parts[0], {
            event: String(data.event || "view"),
            isEmbed: Boolean(data.is_embed),
            slideIndex: data.slide_index,
          });
          if (!analytics) {
            sendJson(req, res, 404, { error: "Story not found." }, sid, isNew);
            return;
          }
          sendJson(req, res, 200, { analytics }, sid, isNew);
        } catch (err) {
          sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
        }
        return;
      }
      if (parts.length === 2 && parts[1] === "feedback") {
        try {
          const data = await parseJsonBody(req);
          const entry = addStoryFeedback(MEDIA_ROOT, parts[0], {
            sentiment: String(data.sentiment || ""),
            comment: String(data.comment || ""),
            slideIndex: data.slide_index ?? 0,
            readerName: String(data.reader_name || ""),
          });
          sendJson(req, res, 201, { feedback: entry }, sid, isNew);
        } catch (err) {
          sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
        }
        return;
      }
    }

    if (pathname.startsWith("/api/workspace/")) {
      const parts = decodeURIComponent(pathname.slice("/api/workspace/".length))
        .split("/")
        .filter(Boolean);
      if (parts.length === 2) {
        const [fid, sub] = parts;
        const gov = requireEditor(req, res, session, sid, isNew);
        if (!gov) return;

        try {
          const data = await parseJsonBody(req);

          if (sub === "glossary") {
            const col = String(data.column || "");
            saveGlossaryEntry(
              MEDIA_ROOT,
              fid,
              col,
              String(data.definition || ""),
              String(data.formula || "")
            );
            const ctx = appendAuditEvent(MEDIA_ROOT, fid, {
              action: "glossary.update",
              detail: `Updated glossary term '${col}'`,
              actor: gov.actor,
              role: gov.role,
            });
            sendJson(req, res, 200, ctx, sid, isNew);
            return;
          }

          if (sub === "comments") {
            const action = String(data.action || "add");
            let detail = "";
            if (action === "delete") {
              deleteWorkspaceComment(MEDIA_ROOT, fid, String(data.comment_id || ""));
              detail = "Deleted a team note";
            } else {
              addWorkspaceComment(MEDIA_ROOT, fid, {
                author: String(data.author || gov.actor),
                tag: String(data.tag || "Insight"),
                text: String(data.text || ""),
                contextLabel: String(data.context_label || ""),
              });
              detail = `Posted [${String(data.tag || "Insight")}] note`;
            }
            const ctx = appendAuditEvent(MEDIA_ROOT, fid, {
              action: "notes.update",
              detail,
              actor: gov.actor,
              role: gov.role,
            });
            sendJson(req, res, 200, ctx, sid, isNew);
            return;
          }

          if (sub === "annotations") {
            const action = String(data.action || "add");
            let detail = "";
            if (action === "delete") {
              deleteWorkspaceAnnotation(MEDIA_ROOT, fid, String(data.annotation_id || ""));
              detail = "Removed chart annotation";
            } else {
              saveWorkspaceAnnotation(MEDIA_ROOT, fid, {
                chartType: String(data.chart_type || "bar"),
                xAxis: String(data.x_axis || ""),
                yAxis: String(data.y_axis || ""),
                xValue: String(data.x_value || ""),
                yValue: String(data.y_value || ""),
                text: String(data.text || ""),
                author: gov.actor,
              });
              detail = `Pinned annotation on ${String(data.x_value || "chart")}`;
            }
            const ctx = appendAuditEvent(MEDIA_ROOT, fid, {
              action: "annotation.update",
              detail,
              actor: gov.actor,
              role: gov.role,
            });
            sendJson(req, res, 200, ctx, sid, isNew);
            return;
          }

          if (sub === "prep") {
            const deduplicate = Boolean(data.deduplicate);
            const trimWhitespace = Boolean(data.trim_whitespace);
            const missingStrategy = String(data.missing_strategy || "keep");
            saveWorkspacePrep(MEDIA_ROOT, fid, { deduplicate, trimWhitespace, missingStrategy });
            const ctx = appendAuditEvent(MEDIA_ROOT, fid, {
              action: "prep.update",
              detail: `Prep rules updated (dedup=${deduplicate}, trim=${trimWhitespace}, missing=${missingStrategy})`,
              actor: gov.actor,
              role: gov.role,
            });
            sendJson(req, res, 200, ctx, sid, isNew);
            return;
          }

          if (sub === "ethics") {
            saveWorkspaceEthicsNotes(MEDIA_ROOT, fid, {
              sourceCitation: String(data.source_citation || ""),
              collectionPeriod: String(data.collection_period || ""),
              limitations: String(data.limitations || ""),
              biasNotes: String(data.bias_notes || ""),
            });
            const ctx = appendAuditEvent(MEDIA_ROOT, fid, {
              action: "ethics.update",
              detail: "Updated source citation and ethics disclosure notes",
              actor: gov.actor,
              role: gov.role,
            });
            sendJson(req, res, 200, ctx, sid, isNew);
            return;
          }

          if (sub === "outcomes") {
            const action = String(data.action || "save");
            let detail = "";
            if (action === "delete") {
              deleteWorkspaceOutcome(MEDIA_ROOT, fid, String(data.outcome_id || ""));
              detail = "Removed tracked outcome";
            } else {
              saveWorkspaceOutcome(MEDIA_ROOT, fid, {
                outcomeId: typeof data.outcome_id === "string" ? data.outcome_id : null,
                title: String(data.title || ""),
                owner: String(data.owner || gov.actor),
                metric: String(data.metric || ""),
                status: String(data.status || "Proposed"),
                result: String(data.result || ""),
              });
              detail = `Tracked outcome '${String(data.title || "")}' (${String(data.status || "Proposed")})`;
            }
            const ctx = appendAuditEvent(MEDIA_ROOT, fid, {
              action: "impact.outcome",
              detail,
              actor: gov.actor,
              role: gov.role,
            });
            ctx.impact = computeImpactSummary(MEDIA_ROOT, fid);
            sendJson(req, res, 200, ctx, sid, isNew);
            return;
          }

          if (sub === "refresh") {
            const filename = String(data.filename || "").trim();
            if (!filename) {
              sendJson(req, res, 400, { error: "filename is required." }, sid, isNew);
              return;
            }
            const fullPath = resolveSafeMediaPath(MEDIA_ROOT, filename);
            const wsCtx = loadWorkspaceContext(MEDIA_ROOT, fid);
            const sourceUrl = (wsCtx.lineage.source_url || "").trim();

            if (sourceUrl) {
              const { originalName, rawBytes } = await fetchPublicCsvUrl(sourceUrl);
              fs.writeFileSync(fullPath, rawBytes);
              clearDatasetCache();
              const { metadata } = loadDatasetCached(fullPath);
              updateWorkspaceLineage(MEDIA_ROOT, fid, {
                sourceType: "live_url",
                originalName,
                sourceUrl,
                originalRows: metadata.row_count,
                originalCols: metadata.columns.length,
                isRefresh: true,
              });
              const ctx = appendAuditEvent(MEDIA_ROOT, fid, {
                action: "dataset.live_refresh",
                detail: `Refreshed live CSV from remote source (${metadata.row_count} rows)`,
                actor: gov.actor,
                role: gov.role,
              });
              sendJson(
                req,
                res,
                200,
                { refreshed: true, mode: "live_url", metadata, workspace: ctx },
                sid,
                isNew
              );
              return;
            }

            if (!fs.existsSync(fullPath)) {
              sendJson(req, res, 404, { error: "Dataset file not found." }, sid, isNew);
              return;
            }
            clearDatasetCache();
            const { metadata } = loadDatasetCached(fullPath);
            updateWorkspaceLineage(MEDIA_ROOT, fid, {
              sourceType: wsCtx.lineage.source_type || "upload",
              originalName: wsCtx.lineage.original_name || filename,
              originalRows: metadata.row_count,
              originalCols: metadata.columns.length,
              isRefresh: true,
            });
            const ctx = appendAuditEvent(MEDIA_ROOT, fid, {
              action: "dataset.resync",
              detail: `Re-synced dataset cache & prep pipeline (${metadata.row_count} rows)`,
              actor: gov.actor,
              role: gov.role,
            });
            sendJson(
              req,
              res,
              200,
              { refreshed: true, mode: "resync", metadata, workspace: ctx },
              sid,
              isNew
            );
            return;
          }
        } catch (err) {
          sendJson(req, res, 400, { error: err instanceof Error ? err.message : String(err) }, sid, isNew);
          return;
        }
      }
    }

    sendJson(req, res, 404, { error: "Endpoint not found." });
    return;
  }

  res.writeHead(405, { "Content-Type": "text/plain; charset=utf-8" });
  res.end("Method Not Allowed");
}

const server = http.createServer((req, res) => {
  handleRequest(req, res).catch((err) => {
    console.error("Unhandled request error:", err);
    if (!res.headersSent) {
      res.writeHead(500, { "Content-Type": "application/json; charset=utf-8" });
      res.end(JSON.stringify({ error: "Internal server error." }));
    }
  });
});

if (process.env.DATA_STORYTELLER_CHECK_ONLY === "1") {
  console.log("Server syntax and module check passed.");
} else {
  server.listen(PORT, HOST, () => {
    console.log(`Data Storyteller server listening on http://${HOST}:${PORT}`);
  });

  function shutdown(signal: string): void {
    console.log(`Received ${signal}, shutting down gracefully...`);
    server.close(() => process.exit(0));
    setTimeout(() => process.exit(0), 5000).unref();
  }

  process.on("SIGTERM", () => shutdown("SIGTERM"));
  process.on("SIGINT", () => shutdown("SIGINT"));
}
