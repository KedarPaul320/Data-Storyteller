"""Client-side published story reader and embed controller served dynamically from Python."""

from __future__ import annotations

STORY_READER_CLIENT_SCRIPT: str = """(function () {
  // High-contrast accessibility preference
  const contrastBtn = document.getElementById("contrast-toggle-btn");
  function applyContrast(enabled) {
    document.body.classList.toggle("high-contrast", enabled);
    if (contrastBtn) {
      contrastBtn.setAttribute("aria-pressed", enabled ? "true" : "false");
      contrastBtn.classList.toggle("is-active", enabled);
    }
  }
  try {
    applyContrast(window.localStorage.getItem("ds-high-contrast") === "1");
  } catch (_) {
    applyContrast(false);
  }
  if (contrastBtn) {
    contrastBtn.addEventListener("click", function () {
      const next = !document.body.classList.contains("high-contrast");
      applyContrast(next);
      try {
        window.localStorage.setItem("ds-high-contrast", next ? "1" : "0");
      } catch (_) {}
    });
  }

  const configEl = document.getElementById("story-reader-config");
  if (!configEl) return;

  let payload;
  try {
    payload = JSON.parse(configEl.textContent || "{}");
  } catch (_) {
    return;
  }

  const story = payload.story || {};
  const slides = Array.isArray(story.slides) ? story.slides : [];
  let currentIndex = 0;
  let activeController = null;
  let initialViewRecorded = false;

  const tabsEl = document.getElementById("reader-slide-tabs");
  const progressEl = document.getElementById("reader-progress");
  const prevBtn = document.getElementById("reader-prev-btn");
  const nextBtn = document.getElementById("reader-next-btn");
  const titleEl = document.getElementById("reader-slide-title");
  const metaEl = document.getElementById("reader-slide-meta");
  const lensEl = document.getElementById("reader-slide-lens");
  const loadingEl = document.getElementById("reader-chart-loading");
  const errorEl = document.getElementById("reader-chart-error");
  const errorMsgEl = document.getElementById("reader-chart-error-msg");
  const plotlyEl = document.getElementById("reader-plotly-chart");
  const headlineEl = document.getElementById("reader-headline");
  const signalEl = document.getElementById("reader-signal");
  const tensionEl = document.getElementById("reader-tension");
  const actionEl = document.getElementById("reader-action");
  const noteBox = document.getElementById("reader-note-box");
  const noteText = document.getElementById("reader-note-text");

  const feedbackForm = document.getElementById("reader-feedback-form");
  const feedbackChoiceBtns = document.querySelectorAll("[data-feedback-sentiment]");
  const feedbackNameInput = document.getElementById("reader-feedback-name");
  const feedbackCommentInput = document.getElementById("reader-feedback-comment");
  const feedbackSubmitBtn = document.getElementById("reader-feedback-submit");
  const feedbackStatusEl = document.getElementById("reader-feedback-status");
  let selectedSentiment = "helpful";

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function recordTelemetry(eventName, slideIndex) {
    if (!story.story_id) return;
    try {
      fetch(`/api/stories/${encodeURIComponent(story.story_id)}/telemetry/`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        keepalive: true,
        body: JSON.stringify({
          event: eventName,
          is_embed: Boolean(payload.is_embed),
          slide_index: slideIndex,
        }),
      }).catch(function () {});
    } catch (_) {}
  }

  function setChartState(state, message) {
    if (loadingEl) loadingEl.hidden = state !== "loading";
    if (errorEl) errorEl.hidden = state !== "error";
    if (plotlyEl) plotlyEl.hidden = state !== "ready";
    if (state === "error" && errorMsgEl) {
      errorMsgEl.textContent = message || "Could not load chart.";
    }
  }

  function buildPlotlyAnnotations(slideAnnotations, traces) {
    if (!Array.isArray(slideAnnotations) || slideAnnotations.length === 0) {
      return [];
    }
    const primaryTrace = Array.isArray(traces) && traces.length > 0 ? traces[0] : {};
    const xs = Array.isArray(primaryTrace.x) ? primaryTrace.x : [];
    const ys = Array.isArray(primaryTrace.y) ? primaryTrace.y : [];

    return slideAnnotations.map(function (ann, idx) {
      const targetX = String(ann.x_value || "").trim();
      let matchedX = null;
      let matchedY = null;

      if (targetX && xs.length > 0 && ys.length > 0) {
        for (let i = 0; i < Math.min(xs.length, ys.length); i += 1) {
          if (String(xs[i]).trim().toLowerCase() === targetX.toLowerCase()) {
            matchedX = xs[i];
            matchedY = Number(ys[i]);
            break;
          }
        }
      }

      if (matchedX !== null && Number.isFinite(matchedY)) {
        return {
          x: matchedX,
          y: matchedY,
          text: ann.text,
          showarrow: true,
          arrowhead: 2,
          arrowsize: 0.9,
          arrowcolor: "#1D4ED8",
          ax: 0,
          ay: -34 - (idx % 2) * 18,
          bgcolor: "#111943",
          bordercolor: "#111943",
          borderpad: 5,
          font: { color: "#FFFFFF", size: 11.5, family: "DM Sans, sans-serif" },
        };
      }

      return {
        xref: "paper",
        yref: "paper",
        x: 0.98,
        y: Math.max(0.15, 0.95 - idx * 0.14),
        xanchor: "right",
        yanchor: "top",
        text: targetX ? `${targetX}: ${ann.text}` : ann.text,
        showarrow: false,
        bgcolor: "#111943",
        bordercolor: "#111943",
        borderpad: 5,
        font: { color: "#FFFFFF", size: 11.5, family: "DM Sans, sans-serif" },
      };
    });
  }

  function renderTabs() {
    if (!tabsEl) return;
    tabsEl.textContent = "";
    slides.forEach(function (slide, idx) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "tab";
      btn.className = "reader-tab" + (idx === currentIndex ? " is-active" : "");
      btn.setAttribute("aria-selected", idx === currentIndex ? "true" : "false");
      btn.textContent = `${idx + 1}. ${slide.title || "Slide"}`;
      btn.addEventListener("click", function () {
        showSlide(idx);
      });
      tabsEl.appendChild(btn);
    });
  }

  async function renderSlideChart(slide) {
    if (activeController) {
      activeController.abort();
    }
    activeController = new AbortController();
    setChartState("loading");

    try {
      const response = await fetch("/api/chart/generate/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        signal: activeController.signal,
        body: JSON.stringify({
          file_id: story.file_id,
          filename: story.filename,
          chart_type: slide.chart_type || "bar",
          x_axis: slide.x_axis,
          y_axis: slide.y_axis,
          filters: slide.filters || {},
        }),
      });

      const result = await response.json().catch(function () {
        return {};
      });
      if (!response.ok || !result.chart_data) {
        throw new Error(result.error || "Failed to generate slide chart.");
      }

      if (!window.Plotly) {
        throw new Error("Plotly charting library is unavailable.");
      }

      const rawLayout = result.chart_data.layout || {};
      const traces = result.chart_data.data || [];
      const pinnedAnnotations = buildPlotlyAnnotations(slide.annotations || [], traces);
      const mergedAnnotations = (Array.isArray(rawLayout.annotations) ? rawLayout.annotations : []).concat(
        pinnedAnnotations
      );

      const layout = Object.assign({}, rawLayout, {
        autosize: true,
        height: payload.is_embed ? 340 : 400,
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(0,0,0,0)",
        font: { family: "DM Sans, -apple-system, sans-serif", size: 12.5, color: "#0F172A" },
        margin: { l: 56, r: 24, t: 44, b: 56 },
        annotations: mergedAnnotations,
        xaxis: Object.assign({ gridcolor: "#E2E8F0", zerolinecolor: "#CBD5E1" }, rawLayout.xaxis || {}),
        yaxis: Object.assign({ gridcolor: "#E2E8F0", zerolinecolor: "#CBD5E1" }, rawLayout.yaxis || {}),
      });

      setChartState("ready");
      await window.Plotly.react(plotlyEl, traces, layout, {
        responsive: true,
        displaylogo: false,
      });
    } catch (err) {
      if (err && err.name === "AbortError") return;
      setChartState("error", err instanceof Error ? err.message : "Could not load slide chart.");
    }
  }

  function showSlide(index) {
    if (slides.length === 0) {
      if (titleEl) titleEl.textContent = "This story has no slides yet";
      setChartState("error", "Add slides from the dashboard to publish a visual narrative.");
      return;
    }

    currentIndex = Math.max(0, Math.min(slides.length - 1, index));
    const slide = slides[currentIndex];

    if (!initialViewRecorded) {
      initialViewRecorded = true;
      recordTelemetry("view", currentIndex);
    } else {
      recordTelemetry("slide", currentIndex);
    }

    if (progressEl) {
      progressEl.textContent = `Slide ${currentIndex + 1} of ${slides.length}`;
    }
    if (prevBtn) prevBtn.disabled = currentIndex === 0;
    if (nextBtn) nextBtn.disabled = currentIndex >= slides.length - 1;

    if (titleEl) titleEl.textContent = slide.title || `Slide ${currentIndex + 1}`;
    const filterCount = slide.filters ? Object.keys(slide.filters).length : 0;
    const annCount = Array.isArray(slide.annotations) ? slide.annotations.length : 0;
    if (metaEl) {
      metaEl.textContent =
        `${(slide.chart_type || "bar").toUpperCase()} · ${slide.y_axis || ""} by ${slide.x_axis || ""}` +
        (filterCount > 0 ? ` · ${filterCount} filter${filterCount === 1 ? "" : "s"}` : "") +
        (annCount > 0 ? ` · ${annCount} pinned note${annCount === 1 ? "" : "s"}` : "");
    }
    if (lensEl) {
      const lensName = (slide.lens || "executive").charAt(0).toUpperCase() + (slide.lens || "executive").slice(1);
      const detailName = (slide.detail_level || "standard").charAt(0).toUpperCase() + (slide.detail_level || "standard").slice(1);
      lensEl.textContent = `${lensName} · ${detailName}`;
    }

    if (headlineEl) headlineEl.textContent = slide.headline || slide.title || "";
    if (signalEl) signalEl.textContent = slide.signal || "Inspect the highlighted drivers in the visual above.";
    if (tensionEl) {
      tensionEl.textContent = slide.tension || "Compare variance across groups to spot outliers or concentration.";
      const tensionBeat = tensionEl.closest(".story-beat");
      if (tensionBeat) {
        tensionBeat.hidden = slide.detail_level === "brief";
      }
      const arcGrid = tensionEl.closest(".story-arc-grid");
      if (arcGrid) {
        arcGrid.classList.toggle("is-brief", slide.detail_level === "brief");
      }
    }
    if (actionEl) actionEl.textContent = slide.action || "Align stakeholders on the next concrete step based on this slice.";

    if (noteBox && noteText) {
      if (slide.note) {
        noteText.textContent = slide.note;
        noteBox.hidden = false;
      } else {
        noteBox.hidden = true;
      }
    }

    renderTabs();
    renderSlideChart(slide);
  }

  if (prevBtn) {
    prevBtn.addEventListener("click", function () {
      showSlide(currentIndex - 1);
    });
  }
  if (nextBtn) {
    nextBtn.addEventListener("click", function () {
      showSlide(currentIndex + 1);
    });
  }

  // Reader Feedback Form
  feedbackChoiceBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      const nextVal = btn.dataset.feedbackSentiment;
      if (!nextVal) return;
      selectedSentiment = nextVal;
      feedbackChoiceBtns.forEach(function (other) {
        const active = other.dataset.feedbackSentiment === selectedSentiment;
        other.classList.toggle("is-active", active);
        other.setAttribute("aria-pressed", active ? "true" : "false");
      });
    });
  });

  if (feedbackForm) {
    feedbackForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (!story.story_id) return;
      if (feedbackSubmitBtn) feedbackSubmitBtn.disabled = true;
      if (feedbackStatusEl) feedbackStatusEl.textContent = "Submitting feedback...";
      try {
        const res = await fetch(`/api/stories/${encodeURIComponent(story.story_id)}/feedback/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            sentiment: selectedSentiment,
            reader_name: feedbackNameInput ? feedbackNameInput.value.trim() : "",
            comment: feedbackCommentInput ? feedbackCommentInput.value.trim() : "",
            slide_index: currentIndex,
          }),
        });
        const data = await res.json().catch(function () {
          return {};
        });
        if (!res.ok) {
          throw new Error(data.error || "Could not record feedback.");
        }
        if (feedbackCommentInput) feedbackCommentInput.value = "";
        if (feedbackStatusEl) feedbackStatusEl.textContent = "Thank you — feedback recorded for the story author.";
      } catch (err) {
        if (feedbackStatusEl) {
          feedbackStatusEl.textContent = err instanceof Error ? err.message : "Could not record feedback.";
        }
      } finally {
        if (feedbackSubmitBtn) feedbackSubmitBtn.disabled = false;
      }
    });
  }

  document.addEventListener("keydown", function (event) {
    const tag = (event.target && event.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (event.key === "ArrowRight") {
      showSlide(currentIndex + 1);
    } else if (event.key === "ArrowLeft") {
      showSlide(currentIndex - 1);
    }
  });

  window.addEventListener("resize", function () {
    if (window.Plotly && plotlyEl && !plotlyEl.hidden) {
      window.Plotly.Plots.resize(plotlyEl);
    }
  });

  showSlide(0);
})();
"""
