"""
Server-side Gemini API helper for Data Storyteller (pure Python standard library).

Calls the Gemini REST API strictly on the server using `os.environ.get("GEMINI_API_KEY")`
and model `gemini-4-hydrogen` with `User-Agent: aistudio-build`.
Never exposes credentials to the browser and propagates API errors honestly.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
GEMINI_ENDPOINT_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)

AUDIENCE_INSTRUCTIONS = {
    "executive": (
        "Audience: Executive leadership. Focus on strategic impact, top-line drivers, "
        "risks, and decisive next steps in crisp business prose."
    ),
    "analyst": (
        "Audience: Data analyst. Emphasize statistical rigor, distributions, variance, "
        "outliers, sample caveats, and follow-up segmentation hypotheses."
    ),
    "operations": (
        "Audience: Operations lead. Focus on bottlenecks, SLA/capacity implications, "
        "tactical workflows, and concrete owner actions."
    ),
    "board": (
        "Audience: Board / Public stakeholders. Use clear, jargon-free plain language "
        "grounded in transparent evidence and caveats."
    ),
}

DETAIL_INSTRUCTIONS = {
    "brief": "Detail level: Brief. Respond concisely in 2-4 crisp bullet points (under 110 words).",
    "standard": "Detail level: Standard. Provide a structured 3-part narrative (Headline, Key Findings, Recommended Next Steps) in ~150-220 words.",
    "deep": "Detail level: Deep Dive. Provide thorough analytical detail covering drivers, anomalies, caveats/integrity considerations, and concrete follow-up checks in ~260-360 words.",
}


class GeminiServiceError(Exception):
    """Raised when the server-side Gemini call cannot complete."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def build_dataset_context_brief(
    *,
    dataset_name: str,
    total_rows: int,
    filtered_rows: int,
    columns: list[str],
    summary_stats: dict[str, Any],
    category_snapshots: dict[str, list[tuple[str, int]]],
    active_chart: dict[str, Any] | None = None,
    active_filters: dict[str, Any] | None = None,
    glossary: dict[str, Any] | None = None,
    ethics_summary: dict[str, Any] | None = None,
) -> str:
    """Build a compact, factual context packet from live filtered records for Gemini."""
    lines = [
        f"Dataset: {dataset_name}",
        f"Rows: {filtered_rows:,} filtered out of {total_rows:,} total | Columns ({len(columns)}): {', '.join(columns[:30])}",
    ]

    if active_chart and active_chart.get("x_axis"):
        lines.append(
            f"Active Chart: {active_chart.get('chart_type', 'bar')} chart of "
            f"{active_chart.get('y_axis', '')} by {active_chart.get('x_axis', '')}"
        )

    if active_filters:
        lines.append(f"Active Filters: {json.dumps(active_filters)[:400]}")

    if summary_stats:
        lines.append("\nNumeric Summary Statistics (filtered rows):")
        for col, stats in list(summary_stats.items())[:12]:
            if not isinstance(stats, dict):
                continue
            avg = stats.get("average")
            med = stats.get("median")
            min_v = stats.get("min")
            max_v = stats.get("max")
            cnt = stats.get("count", 0)
            avg_s = f"{avg:,.2f}" if isinstance(avg, (int, float)) else "N/A"
            med_s = f"{med:,.2f}" if isinstance(med, (int, float)) else "N/A"
            min_s = f"{min_v:,.2f}" if isinstance(min_v, (int, float)) else "N/A"
            max_s = f"{max_v:,.2f}" if isinstance(max_v, (int, float)) else "N/A"
            lines.append(
                f"- {col}: count={cnt:,}, avg={avg_s}, median={med_s}, range=[{min_s}, {max_s}]"
            )

    if category_snapshots:
        lines.append("\nTop Category Frequencies (filtered rows):")
        for col, pairs in list(category_snapshots.items())[:6]:
            top_str = ", ".join(f"{name} ({cnt:,})" for name, cnt in pairs[:6])
            if top_str:
                lines.append(f"- {col}: {top_str}")

    if glossary:
        defined = [
            f"- {col}: {info.get('definition', '')}"
            + (f" [Formula: {info.get('formula')}]" if info.get("formula") else "")
            for col, info in list(glossary.items())[:10]
            if isinstance(info, dict) and info.get("definition")
        ]
        if defined:
            lines.append("\nData Glossary Definitions:")
            lines.extend(defined)

    if ethics_summary:
        warnings = ethics_summary.get("warnings") or []
        if warnings:
            lines.append("\nData Integrity & Bias Warnings:")
            for w in warnings[:4]:
                if isinstance(w, dict):
                    lines.append(f"- [{w.get('severity', 'info')}] {w.get('title', '')}: {w.get('detail', '')}")

    return "\n".join(lines)


def call_gemini_text(
    *,
    prompt: str,
    context_brief: str,
    audience: str = "executive",
    detail_level: str = "standard",
    mode: str = "qa",
) -> dict[str, Any]:
    """Send a grounded prompt to Gemini `gemini-4-hydrogen` on the server."""
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise GeminiServiceError(
            "GEMINI_API_KEY is not configured on the server. Add or select a Gemini API key in Settings > Secrets to enable AI Auto-Insights and Natural Language Q&A.",
            status_code=503,
        )

    audience_key = audience if audience in AUDIENCE_INSTRUCTIONS else "executive"
    detail_key = detail_level if detail_level in DETAIL_INSTRUCTIONS else "standard"

    system_instruction = (
        "You are an objective data storytelling analyst embedded inside Data Storyteller. "
        "Base every claim strictly on the provided dataset statistics, frequencies, glossary, "
        "and integrity warnings. Never invent columns, numbers, or trends that are not present "
        "in the supplied context. If a question cannot be answered from the provided summary, "
        "explain plainly which column or filter slice is needed.\n"
        f"{AUDIENCE_INSTRUCTIONS[audience_key]}\n"
        f"{DETAIL_INSTRUCTIONS[detail_key]}"
    )

    if mode == "insights":
        user_content = (
            "Generate 3-4 high-signal auto-insights from this active dataset slice: "
            "highlight key drivers, notable anomalies or skew, any data integrity caveats, "
            "and one prioritized next action.\n\n"
            f"DATASET CONTEXT:\n{context_brief}"
        )
    elif mode == "summary":
        user_content = (
            "Write an executive-ready Data Story summary for the active chart and filtered dataset, "
            "following a clear narrative arc (Headline, What Changed / Key Signal, Risks & Caveats, "
            "Recommended Action).\n\n"
            f"DATASET CONTEXT:\n{context_brief}"
        )
    else:
        clean_q = (prompt or "").strip()[:800]
        if not clean_q:
            raise GeminiServiceError("Please enter a question about your dataset.", status_code=400)
        user_content = (
            f"USER QUESTION: {clean_q}\n\n"
            f"DATASET CONTEXT:\n{context_brief}"
        )

    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": user_content}]}],
        "generationConfig": {
            "thinkingConfig": {"thinkingLevel": "LOW"},
        },
    }

    url = GEMINI_ENDPOINT_TEMPLATE.format(model=DEFAULT_GEMINI_MODEL)
    body_bytes = json.dumps(payload).encode("utf-8")

    last_error: GeminiServiceError | None = None
    for attempt in range(3):
        req = urllib.request.Request(
            url,
            data=body_bytes,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
                "User-Agent": "aistudio-build",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                resp_data = json.loads(resp.read().decode("utf-8"))
                candidates = resp_data.get("candidates") or []
                text_parts: list[str] = []
                if candidates:
                    parts = ((candidates[0].get("content") or {}).get("parts")) or []
                    for part in parts:
                        if isinstance(part, dict) and isinstance(part.get("text"), str) and not part.get("thought"):
                            text_parts.append(part["text"])
                answer = "\n".join(p.strip() for p in text_parts if p.strip()).strip()
                if not answer:
                    raise GeminiServiceError("Gemini returned an empty response. Please try rephrasing.", status_code=502)
                return {
                    "answer": answer,
                    "model": DEFAULT_GEMINI_MODEL,
                    "audience": audience_key,
                    "detail_level": detail_key,
                    "mode": mode,
                }
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
                parsed_err = json.loads(err_body)
                api_msg = (parsed_err.get("error") or {}).get("message") or err_body[:240]
            except Exception:
                api_msg = err_body[:240] or str(exc.reason)

            if exc.code in (400, 403):
                raise GeminiServiceError(
                    f"Gemini API rejected the request ({exc.code}): {api_msg}. Check your GEMINI_API_KEY in Settings > Secrets.",
                    status_code=exc.code,
                ) from exc
            if exc.code == 429:
                raise GeminiServiceError(
                    "Gemini API quota limit reached (429). Wait a moment or select a billing-enabled key in Settings > Secrets.",
                    status_code=429,
                ) from exc
            if exc.code >= 500 and attempt < 2:
                time.sleep(0.5 * (2 ** attempt))
                last_error = GeminiServiceError(f"Gemini service temporarily unavailable ({exc.code}).", status_code=502)
                continue
            raise GeminiServiceError(f"Gemini API error ({exc.code}): {api_msg}", status_code=502) from exc
        except urllib.error.URLError as exc:
            if attempt < 2:
                time.sleep(0.5 * (2 ** attempt))
                last_error = GeminiServiceError(f"Could not reach Gemini API: {exc.reason}", status_code=502)
                continue
            raise GeminiServiceError(f"Could not reach Gemini API: {exc.reason}", status_code=502) from exc

    if last_error:
        raise last_error
    raise GeminiServiceError("Unable to complete AI request.", status_code=502)
