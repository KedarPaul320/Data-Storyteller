/**
 * Pure Node.js dataset ingestion (CSV & XLSX), filtering, statistics,
 * Plotly figure generation, safe path resolution, and multipart parsing.
 */

import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";

export const MAX_UPLOAD_BYTES = 50 * 1024 * 1024; // 50 MB
export const MAX_ANALYZE_RESPONSE_ROWS = 5000;
export const ALLOWED_EXTENSIONS = new Set([".csv", ".xlsx"]);
export const SAFE_FILENAME_RE = /^[A-Za-z0-9._-]+\.(csv|xlsx)$/i;
export const MISSING_TOKENS = new Set(["", "nan", "none", "null", "na", "n/a"]);
export const PIE_COLORS = ["#1D4ED8", "#F59E0B", "#F97316", "#0F766E", "#7C3AED", "#DC2626"];

export const CHART_TYPE_OPTIONS = [
  { value: "bar", label: "Bar", description: "Compare grouped values" },
  { value: "line", label: "Line", description: "Track change across groups" },
  { value: "scatter", label: "Scatter", description: "Inspect pairwise relationships" },
  { value: "area", label: "Area", description: "Show cumulative magnitude" },
  { value: "pie", label: "Pie", description: "Visualize share by category" },
  { value: "box", label: "Box", description: "Show distribution and outliers" },
  { value: "histogram", label: "Histogram", description: "Show frequency distribution" },
];

export type DataRecord = Record<string, string | number>;

export interface DatasetMetadata {
  row_count: number;
  columns: string[];
  categorical: Record<string, string[]>;
  numerical: Record<string, { min: number; max: number }>;
}

export interface LoadedDataset {
  columns: string[];
  records: DataRecord[];
  metadata: DatasetMetadata;
}

export function resolveSafeMediaPath(mediaRoot: string, filename: string): string {
  if (typeof filename !== "string" || !filename.trim()) {
    throw new Error("A valid filename is required.");
  }
  const cleaned = filename.trim();
  if (path.basename(cleaned) !== cleaned || !SAFE_FILENAME_RE.test(cleaned)) {
    throw new Error("Invalid filename format.");
  }
  fs.mkdirSync(mediaRoot, { recursive: true });
  const rootReal = fs.realpathSync(mediaRoot);
  const resolved = path.resolve(rootReal, cleaned);
  if (!resolved.startsWith(rootReal + path.sep)) {
    throw new Error("Access outside media directory is not allowed.");
  }
  return resolved;
}

export function resolveSafeStaticPath(staticRoot: string, relPath: string): string | null {
  let decoded = relPath;
  try {
    decoded = decodeURIComponent(relPath);
  } catch {
    return null;
  }
  const cleaned = decoded.replace(/^\/+/, "");
  if (!cleaned || cleaned.split("/").includes("..")) return null;
  if (!fs.existsSync(staticRoot)) return null;
  const rootReal = fs.realpathSync(staticRoot);
  const candidate = path.resolve(rootReal, cleaned);
  if (!candidate.startsWith(rootReal + path.sep)) return null;
  try {
    const st = fs.statSync(candidate);
    if (!st.isFile()) return null;
    const realFile = fs.realpathSync(candidate);
    if (!realFile.startsWith(rootReal + path.sep)) return null;
    return realFile;
  } catch {
    return null;
  }
}

export function parseFloatSafe(value: unknown): number | null {
  if (value === null || value === undefined || typeof value === "boolean") return null;
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  const text = String(value).trim();
  if (!text || MISSING_TOKENS.has(text.toLowerCase())) return null;
  const num = Number(text);
  return Number.isFinite(num) ? num : null;
}

export function isMissingCell(value: unknown): boolean {
  if (value === null || value === undefined) return true;
  if (typeof value === "number") return !Number.isFinite(value);
  const text = String(value).trim();
  return !text || MISSING_TOKENS.has(text.toLowerCase());
}

function parseCsvText(text: string): string[][] {
  const cleaned = text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQuotes = false;

  for (let i = 0; i < cleaned.length; i++) {
    const ch = cleaned[i];
    if (inQuotes) {
      if (ch === '"') {
        if (cleaned[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      row.push(field);
      field = "";
    } else if (ch === "\r") {
      if (cleaned[i + 1] === "\n") i++;
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else if (ch === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else {
      field += ch;
    }
  }
  if (field.length > 0 || row.length > 0) {
    row.push(field);
    rows.push(row);
  }
  return rows;
}

function readCsvRows(filePath: string): { columns: string[]; records: DataRecord[] } {
  const buf = fs.readFileSync(filePath);
  const text = buf.toString("utf8");
  const rawRows = parseCsvText(text);
  if (rawRows.length === 0) {
    throw new Error("CSV file is empty.");
  }
  const headers = rawRows[0].map((col, idx) => (col.trim() ? col.trim() : `Column_${idx + 1}`));
  const records: DataRecord[] = [];
  for (let r = 1; r < rawRows.length; r++) {
    const raw = rawRows[r];
    if (!raw.some((c) => c.trim().length > 0)) continue;
    const rec: DataRecord = {};
    for (let i = 0; i < headers.length; i++) {
      const val = i < raw.length ? raw[i].trim() : "";
      rec[headers[i]] = MISSING_TOKENS.has(val.toLowerCase()) ? "" : val;
    }
    records.push(rec);
  }
  return { columns: headers, records };
}

function unzipEntries(buf: Buffer): Map<string, Buffer> {
  const entries = new Map<string, Buffer>();
  // Locate End of Central Directory record (0x06054b50)
  let eocdOffset = -1;
  const minOffset = Math.max(0, buf.length - 65557);
  for (let i = buf.length - 22; i >= minOffset; i--) {
    if (buf.readUInt32LE(i) === 0x06054b50) {
      eocdOffset = i;
      break;
    }
  }
  if (eocdOffset < 0) {
    throw new Error("Invalid .xlsx archive (missing ZIP directory).");
  }
  const cdCount = buf.readUInt16LE(eocdOffset + 10);
  let cdOffset = buf.readUInt32LE(eocdOffset + 16);

  for (let n = 0; n < cdCount; n++) {
    if (cdOffset + 46 > buf.length || buf.readUInt32LE(cdOffset) !== 0x02014b50) break;
    const compression = buf.readUInt16LE(cdOffset + 10);
    const compSize = buf.readUInt32LE(cdOffset + 20);
    const nameLen = buf.readUInt16LE(cdOffset + 28);
    const extraLen = buf.readUInt16LE(cdOffset + 30);
    const commentLen = buf.readUInt16LE(cdOffset + 32);
    const localHeaderOffset = buf.readUInt32LE(cdOffset + 42);
    const name = buf.subarray(cdOffset + 46, cdOffset + 46 + nameLen).toString("utf8");
    cdOffset += 46 + nameLen + extraLen + commentLen;

    if (localHeaderOffset + 30 > buf.length) continue;
    const lhNameLen = buf.readUInt16LE(localHeaderOffset + 26);
    const lhExtraLen = buf.readUInt16LE(localHeaderOffset + 28);
    const dataStart = localHeaderOffset + 30 + lhNameLen + lhExtraLen;
    const slice = buf.subarray(dataStart, dataStart + compSize);

    if (compression === 0) {
      entries.set(name, slice);
    } else if (compression === 8) {
      entries.set(name, zlib.inflateRawSync(slice));
    }
  }
  return entries;
}

function decodeXmlEntities(str: string): string {
  return str
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&#(\d+);/g, (_, code) => String.fromCodePoint(Number(code)))
    .replace(/&#x([0-9a-fA-F]+);/g, (_, hex) => String.fromCodePoint(parseInt(hex, 16)))
    .replace(/&amp;/g, "&");
}

function colLettersToIndex(ref: string): number {
  const letters = ref.replace(/[^A-Za-z]/g, "").toUpperCase();
  let index = 0;
  for (let i = 0; i < letters.length; i++) {
    index = index * 26 + (letters.charCodeAt(i) - 64);
  }
  return Math.max(0, index - 1);
}

function extractXmlTextTags(fragment: string): string {
  let out = "";
  const tRe = /<(?:\w+:)?t(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?t>/g;
  let m: RegExpExecArray | null;
  while ((m = tRe.exec(fragment)) !== null) {
    out += decodeXmlEntities(m[1]);
  }
  return out;
}

function readXlsxRows(filePath: string): { columns: string[]; records: DataRecord[] } {
  const buf = fs.readFileSync(filePath);
  const entries = unzipEntries(buf);

  const sharedStrings: string[] = [];
  const ssBuf = entries.get("xl/sharedStrings.xml");
  if (ssBuf) {
    const ssXml = ssBuf.toString("utf8");
    const siRe = /<(?:\w+:)?si(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?si>/g;
    let m: RegExpExecArray | null;
    while ((m = siRe.exec(ssXml)) !== null) {
      sharedStrings.push(extractXmlTextTags(m[1]));
    }
  }

  const sheetNames = Array.from(entries.keys())
    .filter((name) => name.startsWith("xl/worksheets/sheet") && name.endsWith(".xml"))
    .sort();
  if (sheetNames.length === 0) {
    throw new Error("Excel workbook contains no readable worksheets.");
  }

  const sheetXml = entries.get(sheetNames[0])!.toString("utf8");
  const rowsRaw: string[][] = [];
  const rowRe = /<(?:\w+:)?row(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?row>/g;
  const cellRe = /<(?:\w+:)?c([^>]*?)(?:\/>|>([\s\S]*?)<\/(?:\w+:)?c>)/g;

  let rowMatch: RegExpExecArray | null;
  while ((rowMatch = rowRe.exec(sheetXml)) !== null) {
    const rowBody = rowMatch[1];
    const rowMap = new Map<number, string>();
    let maxIdx = -1;
    let cellMatch: RegExpExecArray | null;
    cellRe.lastIndex = 0;

    while ((cellMatch = cellRe.exec(rowBody)) !== null) {
      const attrs = cellMatch[1] || "";
      const body = cellMatch[2] || "";
      const refMatch = /\br="([^"]+)"/.exec(attrs);
      const typeMatch = /\bt="([^"]+)"/.exec(attrs);
      const colIdx = refMatch ? colLettersToIndex(refMatch[1]) : maxIdx + 1;
      if (colIdx > maxIdx) maxIdx = colIdx;

      const cellType = typeMatch ? typeMatch[1] : "";
      let value = "";
      if (cellType === "s") {
        const vMatch = /<(?:\w+:)?v[^>]*>([\s\S]*?)<\/(?:\w+:)?v>/.exec(body);
        if (vMatch) {
          const sIdx = Number(vMatch[1].trim());
          if (Number.isInteger(sIdx) && sIdx >= 0 && sIdx < sharedStrings.length) {
            value = sharedStrings[sIdx];
          }
        }
      } else if (cellType === "inlineStr") {
        value = extractXmlTextTags(body);
      } else {
        const vMatch = /<(?:\w+:)?v[^>]*>([\s\S]*?)<\/(?:\w+:)?v>/.exec(body);
        if (vMatch) value = decodeXmlEntities(vMatch[1]);
      }
      rowMap.set(colIdx, value.trim());
    }

    if (maxIdx >= 0) {
      const rowVals: string[] = [];
      for (let i = 0; i <= maxIdx; i++) rowVals.push(rowMap.get(i) || "");
      if (rowVals.some((v) => v.length > 0)) rowsRaw.push(rowVals);
    }
  }

  if (rowsRaw.length === 0) {
    throw new Error("Excel worksheet is empty.");
  }

  const headers = rowsRaw[0].map((col, idx) => (col.trim() ? col.trim() : `Column_${idx + 1}`));
  const records: DataRecord[] = [];
  for (let r = 1; r < rowsRaw.length; r++) {
    const raw = rowsRaw[r];
    const rec: DataRecord = {};
    for (let i = 0; i < headers.length; i++) {
      const val = i < raw.length ? raw[i] : "";
      rec[headers[i]] = MISSING_TOKENS.has(val.toLowerCase()) ? "" : val;
    }
    records.push(rec);
  }
  return { columns: headers, records };
}

// Simple LRU cache (max 16 files)
const datasetCache = new Map<string, LoadedDataset>();

export function clearDatasetCache(): void {
  datasetCache.clear();
}

export function loadDatasetCached(filePath: string): LoadedDataset {
  const cached = datasetCache.get(filePath);
  if (cached) {
    datasetCache.delete(filePath);
    datasetCache.set(filePath, cached);
    return cached;
  }

  const ext = path.extname(filePath).toLowerCase();
  let parsed: { columns: string[]; records: DataRecord[] };
  if (ext === ".csv") {
    parsed = readCsvRows(filePath);
  } else if (ext === ".xlsx") {
    parsed = readXlsxRows(filePath);
  } else {
    throw new Error("Unsupported file format.");
  }

  const { columns, records: rawRecords } = parsed;
  const numericalMeta: Record<string, { min: number; max: number }> = {};
  const categoricalMeta: Record<string, string[]> = {};
  const numericColSet = new Set<string>();

  for (const col of columns) {
    const nonEmpty: Array<string | number> = [];
    for (const row of rawRecords) {
      const v = row[col];
      if (!isMissingCell(v)) nonEmpty.push(v);
    }

    if (nonEmpty.length > 0) {
      const nums: number[] = [];
      let allNumeric = true;
      for (const v of nonEmpty) {
        const n = parseFloatSafe(v);
        if (n === null) {
          allNumeric = false;
          break;
        }
        nums.push(n);
      }
      if (allNumeric) {
        numericColSet.add(col);
        let minV = nums[0];
        let maxV = nums[0];
        for (let i = 1; i < nums.length; i++) {
          if (nums[i] < minV) minV = nums[i];
          if (nums[i] > maxV) maxV = nums[i];
        }
        numericalMeta[col] = { min: minV, max: maxV };
        continue;
      }
    }

    const seen = new Set<string>();
    for (const val of nonEmpty) {
      seen.add(String(val));
    }
    categoricalMeta[col] = Array.from(seen);
  }

  const typedRecords: DataRecord[] = rawRecords.map((row) => {
    const typed: DataRecord = {};
    for (const col of columns) {
      const val = row[col] ?? "";
      if (numericColSet.has(col)) {
        const num = parseFloatSafe(val);
        typed[col] = num === null ? "" : num;
      } else {
        typed[col] = isMissingCell(val) ? "" : String(val);
      }
    }
    return typed;
  });

  const loaded: LoadedDataset = {
    columns,
    records: typedRecords,
    metadata: {
      row_count: typedRecords.length,
      columns,
      categorical: categoricalMeta,
      numerical: numericalMeta,
    },
  };

  if (datasetCache.size >= 16) {
    const firstKey = datasetCache.keys().next().value;
    if (firstKey !== undefined) datasetCache.delete(firstKey);
  }
  datasetCache.set(filePath, loaded);
  return loaded;
}

export function applyDynamicFilters(
  records: DataRecord[],
  columns: string[],
  filters: unknown
): DataRecord[] {
  if (!filters || typeof filters !== "object" || Array.isArray(filters)) return records;
  const colSet = new Set(columns);
  const activeCat: Array<[string, Set<string>]> = [];
  const activeNum: Array<[string, number | null, number | null]> = [];

  for (const [col, cond] of Object.entries(filters as Record<string, unknown>)) {
    if (!colSet.has(col)) continue;
    if (Array.isArray(cond) && cond.length > 0) {
      activeCat.push([col, new Set(cond.map((v) => String(v)))]);
    } else if (cond && typeof cond === "object") {
      const c = cond as Record<string, unknown>;
      const minV = c.min !== undefined && c.min !== null ? parseFloatSafe(c.min) : null;
      const maxV = c.max !== undefined && c.max !== null ? parseFloatSafe(c.max) : null;
      if (minV !== null || maxV !== null) {
        activeNum.push([col, minV, maxV]);
      }
    }
  }

  if (activeCat.length === 0 && activeNum.length === 0) return records;

  const matched: DataRecord[] = [];
  for (const row of records) {
    let ok = true;
    for (const [col, allowed] of activeCat) {
      const val = row[col] ?? "";
      if (isMissingCell(val) || !allowed.has(String(val))) {
        ok = false;
        break;
      }
    }
    if (!ok) continue;
    for (const [col, minV, maxV] of activeNum) {
      const num = parseFloatSafe(row[col]);
      if (num === null) {
        ok = false;
        break;
      }
      if (minV !== null && num < minV) {
        ok = false;
        break;
      }
      if (maxV !== null && num > maxV) {
        ok = false;
        break;
      }
    }
    if (ok) matched.push(row);
  }
  return matched;
}

export function computeMedian(values: number[]): number {
  const sorted = values.slice().sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

export function computeNumericSummary(
  records: DataRecord[],
  numericalCols: string[]
): Record<
  string,
  { count: number; average: number | null; median: number | null; min: number | null; max: number | null }
> {
  const summary: Record<
    string,
    { count: number; average: number | null; median: number | null; min: number | null; max: number | null }
  > = {};
  for (const col of numericalCols) {
    const vals: number[] = [];
    for (const row of records) {
      const n = parseFloatSafe(row[col]);
      if (n !== null) vals.push(n);
    }
    if (vals.length === 0) {
      summary[col] = { count: 0, average: null, median: null, min: null, max: null };
    } else {
      let sum = 0;
      let minV = vals[0];
      let maxV = vals[0];
      for (const v of vals) {
        sum += v;
        if (v < minV) minV = v;
        if (v > maxV) maxV = v;
      }
      summary[col] = {
        count: vals.length,
        average: sum / vals.length,
        median: computeMedian(vals),
        min: minV,
        max: maxV,
      };
    }
  }
  return summary;
}

function columnHasNumeric(records: DataRecord[], col: string): boolean {
  for (const row of records) {
    if (parseFloatSafe(row[col]) !== null) return true;
  }
  return false;
}

function groupXY(
  records: DataRecord[],
  xCol: string,
  yCol: string,
  sortNumericX = false
): { xs: Array<string | number>; ys: number[] } {
  const clean = records.filter((row) => !isMissingCell(row[xCol]));
  if (clean.length === 0) {
    throw new Error(`No valid data found in column '${xCol}'.`);
  }
  const yIsNum = columnHasNumeric(clean, yCol);
  const buckets = new Map<string | number, number>();

  for (const row of clean) {
    const xVal = row[xCol];
    if (yIsNum) {
      const yNum = parseFloatSafe(row[yCol]);
      buckets.set(xVal, (buckets.get(xVal) || 0) + (yNum !== null ? yNum : 0));
    } else {
      buckets.set(xVal, (buckets.get(xVal) || 0) + 1);
    }
  }

  let items = Array.from(buckets.entries());
  if (sortNumericX) {
    const parsedKeys = items.map(([k, v]) => ({ num: parseFloatSafe(k), k, v }));
    if (parsedKeys.every((pk) => pk.num !== null)) {
      parsedKeys.sort((a, b) => (a.num as number) - (b.num as number));
      items = parsedKeys.map((pk) => [pk.k, pk.v]);
    }
  }

  const xs = items.map(([k]) => k);
  const ys = items.map(([, v]) => Math.round(v * 1e6) / 1e6);
  return { xs, ys };
}

export function generatePlotlyChart(
  records: DataRecord[],
  columns: string[],
  chartType: string,
  xCol: string,
  yCol: string
): Record<string, unknown> {
  if (!columns.includes(xCol)) throw new Error(`Column '${xCol}' not found in dataset.`);
  if (!columns.includes(yCol)) throw new Error(`Column '${yCol}' not found in dataset.`);
  if (records.length === 0) throw new Error("No data available for chart generation.");

  if (chartType === "bar") {
    const { xs, ys } = groupXY(records, xCol, yCol);
    return {
      data: [{ type: "bar", x: xs, y: ys, marker: { color: "#1D4ED8" } }],
      layout: {
        title: { text: `${yCol} by ${xCol}` },
        xaxis: { title: { text: xCol } },
        yaxis: { title: { text: yCol } },
        hovermode: "x unified",
        height: 400,
      },
    };
  }

  if (chartType === "line") {
    const { xs, ys } = groupXY(records, xCol, yCol, true);
    return {
      data: [
        {
          type: "scatter",
          mode: "lines+markers",
          x: xs,
          y: ys,
          line: { color: "#F59E0B", width: 2 },
          marker: { size: 6 },
        },
      ],
      layout: {
        title: { text: `${yCol} by ${xCol}` },
        xaxis: { title: { text: xCol } },
        yaxis: { title: { text: yCol } },
        hovermode: "x unified",
        height: 400,
      },
    };
  }

  if (chartType === "scatter") {
    const xs: number[] = [];
    const ys: number[] = [];
    for (const row of records) {
      const xv = parseFloatSafe(row[xCol]);
      const yv = parseFloatSafe(row[yCol]);
      if (xv !== null && yv !== null) {
        xs.push(xv);
        ys.push(yv);
      }
    }
    if (xs.length === 0) {
      throw new Error(`No numeric data found in columns '${xCol}' and '${yCol}'.`);
    }
    return {
      data: [
        {
          type: "scatter",
          mode: "markers",
          x: xs,
          y: ys,
          marker: { size: 8, color: "#F97316", opacity: 0.65 },
        },
      ],
      layout: {
        title: { text: `${yCol} vs ${xCol}` },
        xaxis: { title: { text: xCol } },
        yaxis: { title: { text: yCol } },
        hovermode: "closest",
        height: 400,
      },
    };
  }

  if (chartType === "pie") {
    const { xs, ys } = groupXY(records, xCol, yCol);
    return {
      data: [
        {
          type: "pie",
          labels: xs.map((lb) => String(lb)),
          values: ys,
          marker: { colors: PIE_COLORS },
        },
      ],
      layout: {
        title: { text: `${yCol} Distribution by ${xCol}` },
        height: 400,
      },
    };
  }

  if (chartType === "area") {
    const { xs, ys } = groupXY(records, xCol, yCol, true);
    return {
      data: [
        {
          type: "scatter",
          mode: "lines",
          fill: "tozeroy",
          x: xs,
          y: ys,
          line: { color: "#0F766E", width: 2 },
          marker: { size: 6 },
        },
      ],
      layout: {
        title: { text: `${yCol} by ${xCol} (Area)` },
        xaxis: { title: { text: xCol } },
        yaxis: { title: { text: yCol } },
        hovermode: "x unified",
        height: 400,
      },
    };
  }

  if (chartType === "box") {
    const cleanVals: number[] = [];
    for (const row of records) {
      const v = parseFloatSafe(row[yCol]);
      if (v !== null) cleanVals.push(v);
    }
    if (cleanVals.length === 0) {
      throw new Error(
        `Column '${yCol}' contains no numeric values. Box plots require numeric data.`
      );
    }
    return {
      data: [{ type: "box", y: cleanVals, name: yCol, marker: { color: "#7C3AED" } }],
      layout: {
        title: { text: `Distribution of ${yCol}` },
        yaxis: { title: { text: yCol } },
        height: 400,
      },
    };
  }

  if (chartType === "histogram") {
    const cleanVals: number[] = [];
    for (const row of records) {
      const v = parseFloatSafe(row[xCol]);
      if (v !== null) cleanVals.push(v);
    }
    if (cleanVals.length === 0) {
      throw new Error(
        `Column '${xCol}' contains no numeric values. Histograms require numeric data.`
      );
    }
    return {
      data: [{ type: "histogram", x: cleanVals, nbinsx: 30, marker: { color: "#DC2626" } }],
      layout: {
        title: { text: `Distribution of ${xCol}` },
        xaxis: { title: { text: xCol } },
        yaxis: { title: { text: "Count" } },
        height: 400,
      },
    };
  }

  throw new Error(`Unsupported chart type: ${chartType}`);
}

export function extractMultipartFile(
  contentType: string,
  body: Buffer
): { filename: string | null; data: Buffer | null } {
  const bMatch = /boundary=(?:"([^"]+)"|([^;\s]+))/i.exec(contentType || "");
  if (!bMatch) return { filename: null, data: null };
  const boundary = bMatch[1] || bMatch[2];
  const delim = Buffer.from(`--${boundary}`);
  const headerSep = Buffer.from("\r\n\r\n");

  let pos = body.indexOf(delim);
  while (pos !== -1) {
    let partStart = pos + delim.length;
    if (body[partStart] === 0x2d && body[partStart + 1] === 0x2d) break; // -- closing
    if (body[partStart] === 0x0d && body[partStart + 1] === 0x0a) partStart += 2;
    else if (body[partStart] === 0x0a) partStart += 1;

    const nextPos = body.indexOf(delim, partStart);
    if (nextPos === -1) break;

    let partEnd = nextPos;
    if (partEnd >= 2 && body[partEnd - 2] === 0x0d && body[partEnd - 1] === 0x0a) partEnd -= 2;
    else if (partEnd >= 1 && body[partEnd - 1] === 0x0a) partEnd -= 1;

    const part = body.subarray(partStart, partEnd);
    const sepIdx = part.indexOf(headerSep);
    if (sepIdx !== -1) {
      const headersText = part.subarray(0, sepIdx).toString("utf8");
      const nameMatch = /name="([^"]+)"/i.exec(headersText);
      if (nameMatch && nameMatch[1] === "file") {
        const fileMatch = /filename="([^"]*)"/i.exec(headersText);
        const filename = fileMatch ? fileMatch[1] : null;
        const payload = part.subarray(sepIdx + 4);
        return { filename, data: payload };
      }
    }
    pos = nextPos;
  }
  return { filename: null, data: null };
}
