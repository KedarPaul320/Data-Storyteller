/**
 * Server-side Gemini API helper for Data Storyteller (pure Node.js).
 *
 * Calls the Gemini REST API strictly on the server using `process.env.GEMINI_API_KEY`
 * and model `gemini-4-hydrogen` with `User-Agent: aistudio-build`.
 * Never exposes credentials to the browser and propagates API errors honestly.
 */

const DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen";

const AUDIENCE_INSTRUCTIONS: Record<string, string> = {
  executive:
    "Audience: Executive leadership. Focus on strategic impact, top-line drivers, risks, and decisive next steps in crisp business prose.",
  analyst:
    "Audience: Data analyst. Emphasize statistical rigor, distributions, variance, outliers, sample caveats, and follow-up segmentation hypotheses.",
  operations:
    "Audience: Operations lead. Focus on bottlenecks, SLA/capacity implications, tactical workflows, and concrete owner actions.",
  board:
    "Audience: Board / Public stakeholders. Use clear, jargon-free plain language grounded in transparent evidence and caveats.",
};

const DETAIL_INSTRUCTIONS: Record<string, string> = {
  brief: "Detail level: Brief. Respond concisely in 2-4 crisp bullet points (under 110 words).",
  standard:
    "Detail level: Standard. Provide a structured 3-part narrative (Headline, Key Findings, Recommended Next Steps) in ~150-220 words.",
  deep: "Detail level: Deep Dive. Provide thorough analytical detail covering drivers, anomalies, caveats/integrity considerations, and concrete follow-up checks in ~260-360 words.",
};

export class GeminiServiceError extends Error {
  statusCode: number;
  constructor(message: string, statusCode = 502) {
    super(message);
    this.name = "GeminiServiceError";
    this.statusCode = statusCode;
  }
}

export interface ContextBriefParams {
  datasetName: string;
  totalRows: number;
  filteredRows: number;
  columns: string[];
  summaryStats: Record<string, { count?: number; average?: number | null; median?: number | null; min?: number | null; max?: number | null }>;
  categorySnapshots: Record<string, Array<[string, number]>>;
  activeChart?: Record<string, unknown> | null;
  activeFilters?: Record<string, unknown> | null;
  glossary?: Record<string, { definition?: string; formula?: string }> | null;
  ethicsSummary?: { warnings?: Array<{ severity?: string; title?: string; detail?: string }> } | null;
}

function fmtNum(val: unknown): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "N/A";
  return val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function buildDatasetContextBrief(params: ContextBriefParams): string {
  const lines: string[] = [
    `Dataset: ${params.datasetName}`,
    `Rows: ${params.filteredRows.toLocaleString("en-US")} filtered out of ${params.totalRows.toLocaleString("en-US")} total | Columns (${params.columns.length}): ${params.columns.slice(0, 30).join(", ")}`,
  ];

  if (params.activeChart && params.activeChart.x_axis) {
    lines.push(
      `Active Chart: ${String(params.activeChart.chart_type || "bar")} chart of ${String(params.activeChart.y_axis || "")} by ${String(params.activeChart.x_axis || "")}`
    );
  }

  if (params.activeFilters && Object.keys(params.activeFilters).length > 0) {
    lines.push(`Active Filters: ${JSON.stringify(params.activeFilters).slice(0, 400)}`);
  }

  const statEntries = Object.entries(params.summaryStats || {}).slice(0, 12);
  if (statEntries.length > 0) {
    lines.push("\nNumeric Summary Statistics (filtered rows):");
    for (const [col, stats] of statEntries) {
      if (!stats || typeof stats !== "object") continue;
      const cnt = Number(stats.count || 0).toLocaleString("en-US");
      lines.push(
        `- ${col}: count=${cnt}, avg=${fmtNum(stats.average)}, median=${fmtNum(stats.median)}, range=[${fmtNum(stats.min)}, ${fmtNum(stats.max)}]`
      );
    }
  }

  const catEntries = Object.entries(params.categorySnapshots || {}).slice(0, 6);
  if (catEntries.length > 0) {
    lines.push("\nTop Category Frequencies (filtered rows):");
    for (const [col, pairs] of catEntries) {
      const topStr = pairs
        .slice(0, 6)
        .map(([name, cnt]) => `${name} (${Number(cnt).toLocaleString("en-US")})`)
        .join(", ");
      if (topStr) lines.push(`- ${col}: ${topStr}`);
    }
  }

  if (params.glossary) {
    const defined = Object.entries(params.glossary)
      .slice(0, 10)
      .filter(([, info]) => info && typeof info === "object" && info.definition)
      .map(
        ([col, info]) =>
          `- ${col}: ${info.definition}${info.formula ? ` [Formula: ${info.formula}]` : ""}`
      );
    if (defined.length > 0) {
      lines.push("\nData Glossary Definitions:");
      lines.push(...defined);
    }
  }

  const warnings = params.ethicsSummary?.warnings || [];
  if (warnings.length > 0) {
    lines.push("\nData Integrity & Bias Warnings:");
    for (const w of warnings.slice(0, 4)) {
      if (w && typeof w === "object") {
        lines.push(`- [${w.severity || "info"}] ${w.title || ""}: ${w.detail || ""}`);
      }
    }
  }

  return lines.join("\n");
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function callGeminiText(params: {
  prompt: string;
  contextBrief: string;
  audience?: string;
  detailLevel?: string;
  mode?: string;
}): Promise<{
  answer: string;
  model: string;
  audience: string;
  detail_level: string;
  mode: string;
}> {
  const apiKey = (process.env.GEMINI_API_KEY || "").trim();
  if (!apiKey) {
    throw new GeminiServiceError(
      "GEMINI_API_KEY is not configured on the server. Add or select a Gemini API key in Settings > Secrets to enable AI Auto-Insights and Natural Language Q&A.",
      503
    );
  }

  const audienceKey =
    params.audience && params.audience in AUDIENCE_INSTRUCTIONS ? params.audience : "executive";
  const detailKey =
    params.detailLevel && params.detailLevel in DETAIL_INSTRUCTIONS ? params.detailLevel : "standard";
  const mode = params.mode || "qa";

  const systemInstruction =
    "You are an objective data storytelling analyst embedded inside Data Storyteller. " +
    "Base every claim strictly on the provided dataset statistics, frequencies, glossary, " +
    "and integrity warnings. Never invent columns, numbers, or trends that are not present " +
    "in the supplied context. If a question cannot be answered from the provided summary, " +
    "explain plainly which column or filter slice is needed.\n" +
    `${AUDIENCE_INSTRUCTIONS[audienceKey]}\n` +
    `${DETAIL_INSTRUCTIONS[detailKey]}`;

  let userContent = "";
  if (mode === "insights") {
    userContent =
      "Generate 3-4 high-signal auto-insights from this active dataset slice: " +
      "highlight key drivers, notable anomalies or skew, any data integrity caveats, " +
      "and one prioritized next action.\n\n" +
      `DATASET CONTEXT:\n${params.contextBrief}`;
  } else if (mode === "summary") {
    userContent =
      "Write an executive-ready Data Story summary for the active chart and filtered dataset, " +
      "following a clear narrative arc (Headline, What Changed / Key Signal, Risks & Caveats, " +
      "Recommended Action).\n\n" +
      `DATASET CONTEXT:\n${params.contextBrief}`;
  } else {
    const cleanQ = (params.prompt || "").trim().slice(0, 800);
    if (!cleanQ) {
      throw new GeminiServiceError("Please enter a question about your dataset.", 400);
    }
    userContent = `USER QUESTION: ${cleanQ}\n\nDATASET CONTEXT:\n${params.contextBrief}`;
  }

  const payload = {
    system_instruction: { parts: [{ text: systemInstruction }] },
    contents: [{ role: "user", parts: [{ text: userContent }] }],
    generationConfig: {
      thinkingConfig: { thinkingLevel: "LOW" },
    },
  };

  const url = `https://generativelanguage.googleapis.com/v1beta/models/${DEFAULT_GEMINI_MODEL}:generateContent`;
  const bodyStr = JSON.stringify(payload);

  let lastError: GeminiServiceError | null = null;
  for (let attempt = 0; attempt < 3; attempt++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 25_000);
    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-goog-api-key": apiKey,
          "User-Agent": "aistudio-build",
        },
        body: bodyStr,
        signal: controller.signal,
      });
      clearTimeout(timer);

      const rawText = await resp.text();
      if (!resp.ok) {
        let apiMsg = rawText.slice(0, 240) || resp.statusText;
        try {
          const parsed = JSON.parse(rawText);
          apiMsg = parsed?.error?.message || apiMsg;
        } catch {
          // keep raw snippet
        }
        if (resp.status === 400 || resp.status === 403) {
          throw new GeminiServiceError(
            `Gemini API rejected the request (${resp.status}): ${apiMsg}. Check your GEMINI_API_KEY in Settings > Secrets.`,
            resp.status
          );
        }
        if (resp.status === 429) {
          throw new GeminiServiceError(
            "Gemini API quota limit reached (429). Wait a moment or select a billing-enabled key in Settings > Secrets.",
            429
          );
        }
        if (resp.status >= 500 && attempt < 2) {
          await sleep(500 * 2 ** attempt);
          lastError = new GeminiServiceError(
            `Gemini service temporarily unavailable (${resp.status}).`,
            502
          );
          continue;
        }
        throw new GeminiServiceError(`Gemini API error (${resp.status}): ${apiMsg}`, 502);
      }

      const data = JSON.parse(rawText);
      const candidates = Array.isArray(data?.candidates) ? data.candidates : [];
      const parts = Array.isArray(candidates[0]?.content?.parts) ? candidates[0].content.parts : [];
      const textParts: string[] = [];
      for (const part of parts) {
        if (part && typeof part === "object" && typeof part.text === "string" && !part.thought) {
          textParts.push(part.text.trim());
        }
      }
      const answer = textParts.filter(Boolean).join("\n").trim();
      if (!answer) {
        throw new GeminiServiceError(
          "Gemini returned an empty response. Please try rephrasing.",
          502
        );
      }
      return {
        answer,
        model: DEFAULT_GEMINI_MODEL,
        audience: audienceKey,
        detail_level: detailKey,
        mode,
      };
    } catch (err) {
      clearTimeout(timer);
      if (err instanceof GeminiServiceError) throw err;
      const msg = err instanceof Error ? err.message : String(err);
      if (attempt < 2) {
        await sleep(500 * 2 ** attempt);
        lastError = new GeminiServiceError(`Could not reach Gemini API: ${msg}`, 502);
        continue;
      }
      throw new GeminiServiceError(`Could not reach Gemini API: ${msg}`, 502);
    }
  }

  throw lastError || new GeminiServiceError("Unable to complete AI request.", 502);
}
