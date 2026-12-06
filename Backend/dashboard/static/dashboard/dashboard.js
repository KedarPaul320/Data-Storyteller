(function () {
  const configEl = document.getElementById("dashboard-config");
  if (!configEl) return;

  let config;
  try {
    config = JSON.parse(configEl.textContent || "{}");
  } catch (_) {
    return;
  }

  const fileSession = {
    file_id: config.file_id,
    filename: config.filename,
    original_name: config.original_name || config.filename || "dataset",
  };
  const metadata = config.metadata || { columns: [], numerical: {}, categorical: {} };
  const allNumericColumns = Object.keys(metadata.numerical || {});
  const numericalColumns = new Set(allNumericColumns);
  const selectedStatColumns = new Set(allNumericColumns.slice(0, 4));
  let latestSummaryStats = {};
  let statsLoaded = false;
  const chartDescriptions = config.chart_descriptions || {};
  const chartLabels = config.chart_labels || {};

  // State
  const activeFilters = {};
  let appliedChart = {
    chart_type: (config.default_chart && config.default_chart.chart_type) || "bar",
    x_axis: (config.default_chart && config.default_chart.x_axis) || "",
    y_axis: (config.default_chart && config.default_chart.y_axis) || "",
  };

  const tableState = {
    columns: Array.isArray(metadata.columns) ? metadata.columns.slice() : [],
    hiddenColumns: new Set(),
    rows: [],
    totalRows: metadata.row_count || 0,
    filteredRows: metadata.row_count || 0,
    returnedRows: 0,
    truncated: false,
    searchQuery: "",
    sortColumn: null,
    sortDirection: "asc",
    page: 1,
    pageSize: 25,
  };

  let filterDebounceId = null;
  let chartAbortController = null;
  let tableAbortController = null;

  // DOM References
  const sidebar = document.getElementById("filter-sidebar");
  const sidebarToggle = document.getElementById("sidebar-toggle");
  const sidebarBackdrop = document.getElementById("sidebar-backdrop");
  const sidebarColumnSearch = document.getElementById("sidebar-column-search");
  const sidebarSearchEmpty = document.getElementById("sidebar-search-empty");
  const resetFiltersBtn = document.getElementById("reset-filters-btn");
  const activeFilterSummary = document.getElementById("active-filter-summary");

  const metaFilteredRows = document.getElementById("meta-filtered-rows");
  const metaTotalRows = document.getElementById("meta-total-rows");
  const rowCoverageFill = document.getElementById("row-coverage-fill");
  const datasetFilterNote = document.getElementById("dataset-filter-note");

  const builderForm = document.getElementById("chart-builder-form");
  const chartTypeSelect = document.getElementById("chart-type-select");
  const chartTypeTabs = document.querySelectorAll("[data-chart-tab]");
  const chartTypeDescription = document.getElementById("chart-type-description");
  const xAxisSelect = document.getElementById("x-axis-select");
  const yAxisSelect = document.getElementById("y-axis-select");
  const swapAxesBtn = document.getElementById("swap-axes-btn");
  const highlightSignalBtn = document.getElementById("highlight-signal-btn");
  const toggleAnnotationBarBtn = document.getElementById("toggle-annotation-bar-btn");
  const annotationComposer = document.getElementById("annotation-composer");
  const annotationForm = document.getElementById("annotation-form");
  const annotationXInput = document.getElementById("annotation-x-input");
  const annotationXOptions = document.getElementById("annotation-x-options");
  const annotationTextInput = document.getElementById("annotation-text-input");
  const activeAnnotationsList = document.getElementById("active-annotations-list");

  const chartHeading = document.getElementById("chart-heading");
  const chartSubtitle = document.getElementById("chart-subtitle");
  const chartLoading = document.getElementById("chart-loading");
  const chartError = document.getElementById("chart-error");
  const chartErrorMessage = document.getElementById("chart-error-message");
  const chartResetBtn = document.getElementById("chart-reset-filters-btn");
  const plotlyContainer = document.getElementById("plotly-chart");
  const chartSrSummary = document.getElementById("chart-sr-summary");
  const chartSummarySection = document.getElementById("chart-summary-section");
  const chartSummaryMeta = document.getElementById("chart-summary-meta");
  const storyArcGrid = document.getElementById("story-arc-grid");
  const storyTensionBeat = document.querySelector('[data-detail-beat="tension"]');
  const storyDeepNote = document.getElementById("story-deep-note");
  const storyHeadlineEl = document.getElementById("story-headline");
  const storySignalEl = document.getElementById("story-signal");
  const storyTensionEl = document.getElementById("story-tension");
  const storyActionEl = document.getElementById("story-action");
  const chartSummaryMetrics = document.getElementById("chart-summary-metrics");
  const storyLensButtons = document.querySelectorAll("[data-story-lens]");
  const detailLevelButtons = document.querySelectorAll("[data-detail-level]");
  const copyStoryBtn = document.getElementById("copy-story-btn");
  const copyStoryLabel = document.getElementById("copy-story-label");

  let highlightSignal = true;
  let activeStoryLens = "executive";
  let activeDetailLevel = "standard";
  let latestChartPayload = null;
  let latestStoryBriefText = "";
  let latestStorySnapshot = { headline: "", signal: "", tension: "", action: "" };
  let latestPrepStats = null;
  let latestEthicsReport = null;
  let plotlyClickBound = false;

  const statsSubtitle = document.getElementById("stats-subtitle");
  const statsPicker = document.getElementById("stats-column-picker");
  const statsLoading = document.getElementById("stats-loading");
  const statsEmpty = document.getElementById("stats-empty");
  const statsEmptyTitle = document.getElementById("stats-empty-title");
  const statsEmptyCaption = document.getElementById("stats-empty-caption");
  const statsGrid = document.getElementById("stats-grid");

  const tableSummary = document.getElementById("table-summary");
  const tableTruncatedNote = document.getElementById("table-truncated-note");
  const tableLoading = document.getElementById("table-loading");
  const tableError = document.getElementById("table-error");
  const tableErrorMessage = document.getElementById("table-error-message");
  const tableEmpty = document.getElementById("table-empty");
  const tableEmptyTitle = tableEmpty ? tableEmpty.querySelector(".state-title") : null;
  const tableEmptyCaption = tableEmpty ? tableEmpty.querySelector(".state-caption") : null;
  const tableResetBtn = document.getElementById("table-reset-btn");
  const tableScroll = document.getElementById("table-scroll");
  const tableHead = document.getElementById("table-head");
  const tableBody = document.getElementById("table-body");
  const tableSearch = document.getElementById("table-search");
  const columnDropdown = document.getElementById("column-dropdown");
  const columnToggleBtn = document.getElementById("column-toggle-btn");
  const columnToggleLabel = document.getElementById("column-toggle-label");
  const columnToggleMenu = document.getElementById("column-toggle-menu");
  const columnToggleList = document.getElementById("column-toggle-list");
  const columnsShowAllBtn = document.getElementById("columns-show-all-btn");
  const pageSizeSelect = document.getElementById("page-size-select");
  const exportCsvBtn = document.getElementById("export-csv-btn");
  const tablePagination = document.getElementById("table-pagination");
  const paginationStatus = document.getElementById("pagination-status");
  const prevPageBtn = document.getElementById("prev-page-btn");
  const nextPageBtn = document.getElementById("next-page-btn");

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.getAttribute("content")) {
      return meta.getAttribute("content");
    }
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  function isYearColumn(colName, value) {
    if (!colName || !/year/i.test(colName)) return false;
    const num = Number(value);
    return Number.isFinite(num) && num >= 1800 && num <= 2200;
  }

  function formatNumber(value, colName) {
    const num = Number(value);
    if (!Number.isFinite(num)) return "—";
    if (isYearColumn(colName, num)) {
      return Number.isInteger(num) ? String(num) : num.toFixed(1);
    }
    const abs = Math.abs(num);
    if (abs >= 1000000) {
      return new Intl.NumberFormat(undefined, {
        notation: "compact",
        maximumFractionDigits: 2,
      }).format(num);
    }
    if (abs >= 1000) {
      return num.toLocaleString(undefined, { maximumFractionDigits: 2 });
    }
    if (abs >= 1 || abs === 0) {
      return num.toLocaleString(undefined, { maximumFractionDigits: 2 });
    }
    return num.toLocaleString(undefined, { maximumFractionDigits: 4 });
  }

  function formatInt(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return "0";
    return Math.round(num).toLocaleString();
  }

  function countActiveFilters() {
    return Object.keys(activeFilters).length;
  }

  function updateDatasetOverviewUI() {
    const total = Math.max(0, Number(tableState.totalRows) || 0);
    const filtered = Math.max(0, Number(tableState.filteredRows) || 0);
    const pct = total > 0 ? Math.max(0, Math.min(100, (filtered / total) * 100)) : 0;

    if (metaFilteredRows) {
      metaFilteredRows.textContent = formatInt(filtered);
    }
    if (metaTotalRows) {
      metaTotalRows.textContent = formatInt(total);
    }
    if (rowCoverageFill) {
      rowCoverageFill.style.width = `${pct.toFixed(1)}%`;
    }

    if (datasetFilterNote) {
      const count = countActiveFilters();
      if (count === 0) {
        datasetFilterNote.textContent =
          "All rows included · Adjust sliders or categories on the left to slice the dataset live";
      } else {
        const pctLabel = pct >= 99.95 ? "100%" : pct < 0.1 && filtered > 0 ? "<0.1%" : `${pct.toFixed(1)}%`;
        datasetFilterNote.textContent =
          `${count} active ${count === 1 ? "filter" : "filters"} · Showing ${formatInt(filtered)} of ${formatInt(total)} rows (${pctLabel})`;
      }
    }
  }

  function updateFilterSummaryUI() {
    const count = countActiveFilters();
    if (count === 0) {
      activeFilterSummary.textContent = "All rows included";
      resetFiltersBtn.disabled = true;
      resetFiltersBtn.textContent = "Reset";
    } else {
      activeFilterSummary.textContent = `${count} active ${count === 1 ? "filter" : "filters"}`;
      resetFiltersBtn.disabled = false;
      resetFiltersBtn.textContent = `Reset (${count})`;
    }
    updateDatasetOverviewUI();
  }

  function scheduleRefresh() {
    updateFilterSummaryUI();
    window.clearTimeout(filterDebounceId);
    filterDebounceId = window.setTimeout(function () {
      fetchChart();
      fetchTableData();
    }, 240);
  }

  // Topbar Scroll-Spy Navigation
  const navLinks = Array.from(document.querySelectorAll(".topbar-nav .nav-link[data-nav-target]"));
  if ("IntersectionObserver" in window && navLinks.length > 0) {
    const sections = navLinks
      .map(function (link) {
        return document.getElementById(link.dataset.navTarget || "");
      })
      .filter(Boolean);

    const observer = new IntersectionObserver(
      function (entries) {
        const visible = entries
          .filter(function (entry) {
            return entry.isIntersecting;
          })
          .sort(function (a, b) {
            return b.intersectionRatio - a.intersectionRatio;
          });
        if (visible.length === 0) return;
        const activeId = visible[0].target.id;
        navLinks.forEach(function (link) {
          link.classList.toggle("is-active", link.dataset.navTarget === activeId);
        });
      },
      { rootMargin: "-20% 0px -55% 0px", threshold: [0.1, 0.4] }
    );

    sections.forEach(function (sec) {
      observer.observe(sec);
    });
  }

  // Mobile sidebar drawer
  function setSidebarOpen(open) {
    if (!sidebar || !sidebarBackdrop || !sidebarToggle) return;
    sidebar.classList.toggle("is-open", open);
    sidebarBackdrop.hidden = !open;
    sidebarToggle.setAttribute("aria-expanded", open ? "true" : "false");
  }

  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", function () {
      setSidebarOpen(!sidebar.classList.contains("is-open"));
    });
  }

  if (sidebarBackdrop) {
    sidebarBackdrop.addEventListener("click", function () {
      setSidebarOpen(false);
    });
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && sidebar && sidebar.classList.contains("is-open")) {
      setSidebarOpen(false);
    }
  });

  // Sidebar Column Finder
  if (sidebarColumnSearch) {
    sidebarColumnSearch.addEventListener("input", function () {
      const query = sidebarColumnSearch.value.trim().toLowerCase();
      const allGroups = document.querySelectorAll(".sidebar .filter-group");
      let totalVisible = 0;

      allGroups.forEach(function (group) {
        const colName = (group.dataset.column || "").toLowerCase();
        const match = !query || colName.includes(query);
        group.hidden = !match;
        if (match) totalVisible += 1;
      });

      document.querySelectorAll(".sidebar .filter-section").forEach(function (section) {
        const visibleInSection = section.querySelectorAll(".filter-group:not([hidden])").length;
        section.hidden = visibleInSection === 0;
      });

      if (sidebarSearchEmpty) {
        sidebarSearchEmpty.hidden = totalVisible > 0 || !query;
      }
    });
  }

  // Dual Min-Max Numerical Sliders
  const numericalGroups = document.querySelectorAll('[data-filter-kind="numerical"]');

  function syncDualSliderVisual(group) {
    const minBound = Number(group.dataset.min);
    const maxBound = Number(group.dataset.max);
    const minInput = group.querySelector('[data-role="min"]');
    const maxInput = group.querySelector('[data-role="max"]');
    const fill = group.querySelector("[data-range-fill]");
    const readout = group.querySelector("[data-range-readout]");
    const boundMinEl = group.querySelector("[data-bound-min]");
    const boundMaxEl = group.querySelector("[data-bound-max]");

    const currentMin = Number(minInput.value);
    const currentMax = Number(maxInput.value);
    const span = maxBound - minBound;

    const leftPct = span > 0 ? ((currentMin - minBound) / span) * 100 : 0;
    const rightPct = span > 0 ? ((maxBound - currentMax) / span) * 100 : 0;

    const colName = group.dataset.column;
    fill.style.left = `${Math.max(0, Math.min(100, leftPct))}%`;
    fill.style.right = `${Math.max(0, Math.min(100, rightPct))}%`;
    readout.textContent = `${formatNumber(currentMin, colName)} – ${formatNumber(currentMax, colName)}`;

    if (boundMinEl) boundMinEl.textContent = formatNumber(minBound, colName);
    if (boundMaxEl) boundMaxEl.textContent = formatNumber(maxBound, colName);
  }

  numericalGroups.forEach(function (group) {
    const column = group.dataset.column;
    const minBound = Number(group.dataset.min);
    const maxBound = Number(group.dataset.max);
    const step = Number(group.dataset.step) || 0.000001;
    const minInput = group.querySelector('[data-role="min"]');
    const maxInput = group.querySelector('[data-role="max"]');

    syncDualSliderVisual(group);

    function handleRangeChange(changedRole) {
      let minVal = Number(minInput.value);
      let maxVal = Number(maxInput.value);

      if (minVal > maxVal) {
        if (changedRole === "min") {
          minVal = maxVal;
          minInput.value = String(minVal);
        } else {
          maxVal = minVal;
          maxInput.value = String(maxVal);
        }
      }

      minInput.style.zIndex = changedRole === "min" ? "4" : "3";
      maxInput.style.zIndex = changedRole === "max" ? "4" : "3";

      syncDualSliderVisual(group);

      const tolerance = step * 0.5;
      const isFullRange =
        Math.abs(minVal - minBound) <= tolerance &&
        Math.abs(maxVal - maxBound) <= tolerance;

      if (isFullRange) {
        delete activeFilters[column];
        group.classList.remove("is-active");
      } else {
        activeFilters[column] = { min: minVal, max: maxVal };
        group.classList.add("is-active");
      }

      scheduleRefresh();
    }

    minInput.addEventListener("input", function () {
      handleRangeChange("min");
    });

    maxInput.addEventListener("input", function () {
      handleRangeChange("max");
    });
  });

  // Categorical Checkboxes & Expanders
  const categoricalGroups = document.querySelectorAll('[data-filter-kind="categorical"]');

  categoricalGroups.forEach(function (group) {
    const column = group.dataset.column;
    const countLabel = group.querySelector("[data-category-count]");
    const checkboxes = group.querySelectorAll("[data-category-checkbox]");
    const expandBtn = group.querySelector("[data-expand-toggle]");
    const extraList = group.querySelector("[data-extra-list]");

    checkboxes.forEach(function (checkbox) {
      checkbox.addEventListener("change", function () {
        const selected = [];
        checkboxes.forEach(function (box) {
          if (box.checked) selected.push(box.value);
        });

        if (selected.length === 0) {
          delete activeFilters[column];
          group.classList.remove("is-active");
          if (countLabel) countLabel.textContent = "All";
        } else {
          activeFilters[column] = selected;
          group.classList.add("is-active");
          if (countLabel) countLabel.textContent = `${selected.length} selected`;
        }

        scheduleRefresh();
      });
    });

    if (expandBtn && extraList) {
      expandBtn.addEventListener("click", function () {
        const isHidden = extraList.hidden;
        extraList.hidden = !isHidden;
        const extraCount = expandBtn.dataset.extraCount || "";
        expandBtn.textContent = isHidden ? "Show fewer" : `Show ${extraCount} more`;
      });
    }
  });

  function resetAllFilters(alsoClearSearch) {
    Object.keys(activeFilters).forEach(function (key) {
      delete activeFilters[key];
    });

    numericalGroups.forEach(function (group) {
      const minInput = group.querySelector('[data-role="min"]');
      const maxInput = group.querySelector('[data-role="max"]');
      minInput.value = group.dataset.min;
      maxInput.value = group.dataset.max;
      group.classList.remove("is-active");
      syncDualSliderVisual(group);
    });

    categoricalGroups.forEach(function (group) {
      const countLabel = group.querySelector("[data-category-count]");
      group.classList.remove("is-active");
      group.querySelectorAll("[data-category-checkbox]").forEach(function (box) {
        box.checked = false;
      });
      if (countLabel) countLabel.textContent = "All";
    });

    if (alsoClearSearch && tableSearch) {
      tableSearch.value = "";
      tableState.searchQuery = "";
      tableState.page = 1;
    }

    updateFilterSummaryUI();
    window.clearTimeout(filterDebounceId);
    fetchChart();
    fetchTableData();
  }

  resetFiltersBtn.addEventListener("click", function () {
    resetAllFilters(false);
  });

  chartResetBtn.addEventListener("click", function () {
    resetAllFilters(false);
  });

  tableResetBtn.addEventListener("click", function () {
    if (getVisibleColumns().length === 0) {
      tableState.hiddenColumns.clear();
      renderColumnToggleMenu();
      renderTable();
      return;
    }
    resetAllFilters(true);
  });

  // Visualization Studio: Chart Type Tabs, Axis Controls & Plotly Renderer
  function syncChartTypeUI(chartType) {
    if (chartTypeSelect) {
      chartTypeSelect.value = chartType;
    }
    chartTypeTabs.forEach(function (tab) {
      const active = tab.dataset.chartTab === chartType;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
    });
    if (chartTypeDescription) {
      chartTypeDescription.textContent = chartDescriptions[chartType] || "";
    }
  }

  function updateChartHeader() {
    const label = chartLabels[appliedChart.chart_type] || appliedChart.chart_type;
    chartHeading.textContent = `${label} Chart`;
    if (appliedChart.chart_type === "histogram") {
      chartSubtitle.textContent = `Distribution of ${appliedChart.x_axis}`;
    } else if (appliedChart.chart_type === "box") {
      chartSubtitle.textContent = `Distribution of ${appliedChart.y_axis}`;
    } else if (appliedChart.chart_type === "pie") {
      chartSubtitle.textContent = `${appliedChart.y_axis} share by ${appliedChart.x_axis}`;
    } else {
      chartSubtitle.textContent = `${appliedChart.y_axis} by ${appliedChart.x_axis}`;
    }
  }

  chartTypeTabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      const nextType = tab.dataset.chartTab;
      if (!nextType) return;
      syncChartTypeUI(nextType);
      appliedChart = {
        chart_type: nextType,
        x_axis: xAxisSelect.value,
        y_axis: yAxisSelect.value,
      };
      updateChartHeader();
      fetchChart();
    });
  });

  if (chartTypeSelect) {
    chartTypeSelect.addEventListener("change", function () {
      syncChartTypeUI(chartTypeSelect.value);
    });
  }

  if (swapAxesBtn) {
    swapAxesBtn.addEventListener("click", function () {
      const prevX = xAxisSelect.value;
      const prevY = yAxisSelect.value;
      xAxisSelect.value = prevY;
      yAxisSelect.value = prevX;
      appliedChart = {
        chart_type: chartTypeSelect ? chartTypeSelect.value : appliedChart.chart_type,
        x_axis: xAxisSelect.value,
        y_axis: yAxisSelect.value,
      };
      updateChartHeader();
      fetchChart();
    });
  }

  builderForm.addEventListener("submit", function (event) {
    event.preventDefault();
    appliedChart = {
      chart_type: chartTypeSelect.value,
      x_axis: xAxisSelect.value,
      y_axis: yAxisSelect.value,
    };
    syncChartTypeUI(appliedChart.chart_type);
    updateChartHeader();
    fetchChart();
  });

  function setChartViewState(state, message) {
    chartLoading.hidden = state !== "loading";
    chartError.hidden = state !== "error";
    plotlyContainer.hidden = state !== "ready";
    if (chartSummarySection && state !== "ready") {
      chartSummarySection.hidden = true;
    }
    if (state === "error") {
      chartErrorMessage.textContent = message || "Could not generate chart.";
      chartResetBtn.hidden = countActiveFilters() === 0;
    }
  }

  function computeQuantile(sortedNums, q) {
    if (sortedNums.length === 0) return null;
    if (sortedNums.length === 1) return sortedNums[0];
    const pos = (sortedNums.length - 1) * q;
    const base = Math.floor(pos);
    const rest = pos - base;
    if (sortedNums[base + 1] !== undefined) {
      return sortedNums[base] + rest * (sortedNums[base + 1] - sortedNums[base]);
    }
    return sortedNums[base];
  }

  function detectIqrOutliers(values) {
    if (values.length < 4) {
      return { count: 0, highCount: 0, lowCount: 0, lowerFence: null, upperFence: null };
    }
    const sorted = values.slice().sort(function (a, b) {
      return a - b;
    });
    const q1 = computeQuantile(sorted, 0.25);
    const q3 = computeQuantile(sorted, 0.75);
    const iqr = q3 - q1;
    if (iqr <= 0) {
      return { count: 0, highCount: 0, lowCount: 0, lowerFence: q1, upperFence: q3 };
    }
    const lowerFence = q1 - 1.5 * iqr;
    const upperFence = q3 + 1.5 * iqr;
    let highCount = 0;
    let lowCount = 0;
    values.forEach(function (v) {
      if (v > upperFence) highCount += 1;
      else if (v < lowerFence) lowCount += 1;
    });
    return {
      count: highCount + lowCount,
      highCount: highCount,
      lowCount: lowCount,
      lowerFence: lowerFence,
      upperFence: upperFence,
    };
  }

  function appendNarrativeSegments(el, segments) {
    if (!el) return;
    el.textContent = "";
    segments.forEach(function (seg) {
      if (typeof seg === "string") {
        el.appendChild(document.createTextNode(seg));
      } else if (seg && seg.strong) {
        const strong = document.createElement("strong");
        strong.textContent = seg.strong;
        el.appendChild(strong);
      }
    });
  }

  function segmentsToPlainText(segments) {
    return segments
      .map(function (seg) {
        if (typeof seg === "string") return seg;
        return seg && seg.strong ? seg.strong : "";
      })
      .join("");
  }

  function formatChartAxisVal(val, colName) {
    if (val === null || val === undefined || val === "") return "—";
    const num = Number(val);
    if (
      typeof val === "number" ||
      (typeof val === "string" && val.trim() !== "" && Number.isFinite(num))
    ) {
      return formatNumber(num, colName);
    }
    return String(val);
  }

  function applySignalSpotlight(rawTraces, rawLayout) {
    const traces = rawTraces.map(function (t) {
      return Object.assign({}, t, {
        marker: t.marker ? Object.assign({}, t.marker) : {},
        line: t.line ? Object.assign({}, t.line) : undefined,
      });
    });
    const extraLayout = {};

    if (!highlightSignal || traces.length === 0) {
      return { traces: traces, extraLayout: extraLayout };
    }

    const trace = traces[0];
    const chartType = appliedChart.chart_type;
    const yCol = appliedChart.y_axis;
    const xCol = appliedChart.x_axis;

    if (chartType === "bar" && Array.isArray(trace.y) && trace.y.length > 1) {
      const nums = trace.y.map(Number);
      const finite = nums.filter(Number.isFinite);
      if (finite.length > 0) {
        const maxVal = Math.max.apply(null, finite);
        const outliers = detectIqrOutliers(finite);
        trace.marker.color = nums.map(function (v) {
          if (!Number.isFinite(v)) return "#CBD5E1";
          if (v === maxVal) return "#D97706";
          if (outliers.upperFence !== null && v > outliers.upperFence) return "#1D4ED8";
          return "#94A3B8";
        });
      }
    } else if (
      (chartType === "line" || chartType === "area") &&
      Array.isArray(trace.x) &&
      Array.isArray(trace.y) &&
      trace.y.length > 1
    ) {
      const nums = trace.y.map(Number);
      let maxIdx = -1;
      let minIdx = -1;
      nums.forEach(function (v, idx) {
        if (!Number.isFinite(v)) return;
        if (maxIdx === -1 || v > nums[maxIdx]) maxIdx = idx;
        if (minIdx === -1 || v < nums[minIdx]) minIdx = idx;
      });
      if (maxIdx >= 0) {
        trace.mode = "lines+markers";
        trace.line = Object.assign({}, trace.line, { color: "#1D4ED8", width: 2.5 });
        trace.marker.size = nums.map(function (_, idx) {
          if (idx === maxIdx) return 11;
          if (idx === minIdx) return 8;
          return 4.5;
        });
        trace.marker.color = nums.map(function (_, idx) {
          if (idx === maxIdx) return "#D97706";
          if (idx === minIdx) return "#111943";
          return "#60A5FA";
        });
        extraLayout.annotations = [
          {
            x: trace.x[maxIdx],
            y: nums[maxIdx],
            text: `Peak: ${formatNumber(nums[maxIdx], yCol)}`,
            showarrow: true,
            arrowhead: 2,
            arrowsize: 0.9,
            arrowcolor: "#D97706",
            ax: 0,
            ay: -30,
            bgcolor: "#111943",
            bordercolor: "#111943",
            borderpad: 4,
            font: { color: "#FFFFFF", size: 11.5, family: "DM Sans, sans-serif" },
          },
        ];
      }
    } else if (chartType === "pie" && Array.isArray(trace.values) && trace.values.length > 1) {
      const nums = trace.values.map(Number);
      const maxVal = Math.max.apply(null, nums.filter(Number.isFinite));
      const mutedPalette = ["#334155", "#64748B", "#94A3B8", "#CBD5E1", "#475569", "#1E3A8A"];
      trace.pull = nums.map(function (v) {
        return v === maxVal ? 0.06 : 0;
      });
      trace.marker.colors = nums.map(function (v, idx) {
        return v === maxVal ? "#D97706" : mutedPalette[idx % mutedPalette.length];
      });
    } else if (chartType === "histogram" && Array.isArray(trace.x) && trace.x.length > 0) {
      const nums = trace.x.map(Number).filter(Number.isFinite);
      if (nums.length > 0) {
        const mean = nums.reduce(function (a, b) { return a + b; }, 0) / nums.length;
        trace.marker.color = "#2563EB";
        extraLayout.shapes = [
          {
            type: "line",
            x0: mean,
            x1: mean,
            y0: 0,
            y1: 1,
            yref: "paper",
            line: { color: "#D97706", width: 2, dash: "dash" },
          },
        ];
        extraLayout.annotations = [
          {
            x: mean,
            y: 1,
            yref: "paper",
            text: `Mean: ${formatNumber(mean, xCol)}`,
            showarrow: false,
            yanchor: "bottom",
            bgcolor: "#111943",
            borderpad: 4,
            font: { color: "#FFFFFF", size: 11.5, family: "DM Sans, sans-serif" },
          },
        ];
      }
    } else if (chartType === "scatter" && Array.isArray(trace.y) && trace.y.length > 0) {
      const nums = trace.y.map(Number).filter(Number.isFinite);
      if (nums.length > 0) {
        const meanY = nums.reduce(function (a, b) { return a + b; }, 0) / nums.length;
        trace.marker.color = "#1D4ED8";
        trace.marker.opacity = 0.62;
        extraLayout.shapes = [
          {
            type: "line",
            x0: 0,
            x1: 1,
            xref: "paper",
            y0: meanY,
            y1: meanY,
            line: { color: "#D97706", width: 1.75, dash: "dash" },
          },
        ];
      }
    }

    return { traces: traces, extraLayout: extraLayout };
  }

  function renderChartStory(traces) {
    if (
      !chartSummarySection ||
      !storyHeadlineEl ||
      !storySignalEl ||
      !storyTensionEl ||
      !storyActionEl ||
      !chartSummaryMetrics
    ) {
      return;
    }
    if (!Array.isArray(traces) || traces.length === 0) {
      chartSummarySection.hidden = true;
      return;
    }

    const trace = traces[0] || {};
    const chartType = appliedChart.chart_type;
    const xCol = appliedChart.x_axis;
    const yCol = appliedChart.y_axis;
    const label = chartLabels[chartType] || chartType;
    const lens = activeStoryLens;

    let metaText = `${label} · ${yCol} by ${xCol}`;
    let headline = "";
    let signalSegs = [];
    let tensionSegs = [];
    let actionSegs = [];
    let metrics = [];

    if (chartType === "bar" || chartType === "line" || chartType === "area") {
      const xs = Array.isArray(trace.x) ? trace.x : [];
      const ys = Array.isArray(trace.y) ? trace.y : [];
      const pairs = [];
      for (let i = 0; i < Math.min(xs.length, ys.length); i += 1) {
        const yNum = Number(ys[i]);
        if (Number.isFinite(yNum)) {
          pairs.push({ x: xs[i], y: yNum });
        }
      }
      if (pairs.length === 0) {
        chartSummarySection.hidden = true;
        return;
      }

      const yNums = pairs.map(function (p) { return p.y; });
      const sortedY = yNums.slice().sort(function (a, b) { return a - b; });
      const medY = computeQuantile(sortedY, 0.5);
      const outliers = detectIqrOutliers(yNums);

      let highest = pairs[0];
      let lowest = pairs[0];
      let sum = 0;
      pairs.forEach(function (p) {
        sum += p.y;
        if (p.y > highest.y) highest = p;
        if (p.y < lowest.y) lowest = p;
      });
      const avg = sum / pairs.length;
      const highLabel = formatChartAxisVal(highest.x, xCol);
      const lowLabel = formatChartAxisVal(lowest.x, xCol);
      const highVal = formatNumber(highest.y, yCol);
      const lowVal = formatNumber(lowest.y, yCol);
      const topShare = sum > 0 ? (highest.y / sum) * 100 : null;
      const ratioToMedian = medY > 0 ? highest.y / medY : null;

      if (chartType === "bar") {
        const ranked = pairs.slice().sort(function (a, b) { return b.y - a.y; });
        const top3Count = Math.min(3, ranked.length);
        const top3Sum = ranked.slice(0, top3Count).reduce(function (acc, p) { return acc + p.y; }, 0);
        const top3Share = sum > 0 ? (top3Sum / sum) * 100 : null;

        metaText = `Bar · ${formatInt(pairs.length)} groups · ${outliers.count} ${outliers.count === 1 ? "anomaly" : "anomalies"} flagged`;
        headline =
          ratioToMedian !== null && ratioToMedian >= 1.5
            ? `${highLabel} leads ${yCol} at ${highVal} — ${ratioToMedian.toFixed(1)}× the typical ${xCol} median.`
            : `${highLabel} ranks highest in ${yCol} at ${highVal} across ${formatInt(pairs.length)} groups of ${xCol}.`;

        signalSegs = [
          { strong: highLabel },
          ` drives the strongest ${yCol} output at `,
          { strong: highVal },
          topShare !== null ? ` (${topShare.toFixed(1)}% of total)` : "",
          top3Share !== null && ranked.length > 3
            ? `, with the top 3 groups concentrating `
            : `. The group average stands at `,
          top3Share !== null && ranked.length > 3
            ? { strong: `${top3Share.toFixed(1)}%` }
            : { strong: formatNumber(avg, yCol) },
          top3Share !== null && ranked.length > 3 ? ` of all ${yCol}.` : ".",
        ];

        tensionSegs =
          outliers.count > 0
            ? [
                "Statistical screening flags ",
                { strong: `${outliers.count} standout ${outliers.count === 1 ? "outlier" : "outliers"}` },
                ` beyond the typical IQR range, while `,
                { strong: lowLabel },
                ` trails at `,
                { strong: lowVal },
                ` — creating a `,
                { strong: formatNumber(highest.y - lowest.y, yCol) },
                " spread between leader and laggard.",
              ]
            : [
                "Performance is evenly distributed with ",
                { strong: "no extreme IQR outliers" },
                `, though `,
                { strong: lowLabel },
                ` sits lowest at `,
                { strong: lowVal },
                ` compared to the median of `,
                { strong: formatNumber(medY, yCol) },
                ".",
              ];

        if (lens === "executive") {
          actionSegs = [
            "Prioritize strategic focus around ",
            { strong: highLabel },
            top3Share !== null && top3Share >= 50
              ? ` and the top ${top3Count} drivers that control over half of ${yCol}, while deciding whether to reinvest in or sunset low-yield groups like `
              : ` to protect core ${yCol} momentum, and review why `,
            { strong: lowLabel },
            top3Share !== null && top3Share >= 50 ? "." : " underperforms the median.",
          ];
        } else if (lens === "analyst") {
          actionSegs = [
            "Slice ",
            { strong: highLabel },
            " using sidebar filters to test whether a small subset of rows inflates its ",
            { strong: highVal },
            " total, and compare against a Box or Scatter view to inspect within-group variance.",
          ];
        } else if (lens === "board") {
          actionSegs = [
            "Bottom line for leadership: ",
            { strong: highLabel },
            ` anchors ${yCol} performance; confirm whether capital allocation matches this concentration and monitor risk if `,
            { strong: highLabel },
            " softens.",
          ];
        } else {
          actionSegs = [
            "Benchmark workflows in ",
            { strong: highLabel },
            " against ",
            { strong: lowLabel },
            " to isolate repeatable drivers, and monitor capacity where ",
            { strong: yCol },
            " volume concentrates most heavily.",
          ];
        }

        metrics = [
          { label: "Top Driver", value: highVal, sub: highLabel, accent: true },
          {
            label: top3Share !== null && ranked.length > 3 ? `Top ${top3Count} Share` : "Group Median",
            value: top3Share !== null && ranked.length > 3 ? `${top3Share.toFixed(1)}%` : formatNumber(medY, yCol),
            sub: top3Share !== null && ranked.length > 3 ? "Concentration" : "Typical group",
          },
          {
            label: "Anomalies",
            value: formatInt(outliers.count),
            sub: outliers.count > 0 ? "Outside 1.5× IQR" : "Within normal spread",
          },
          { label: "Lowest Group", value: lowVal, sub: lowLabel },
        ];
      } else {
        const first = pairs[0];
        const last = pairs[pairs.length - 1];
        const delta = last.y - first.y;
        const pctChange = first.y !== 0 ? (delta / Math.abs(first.y)) * 100 : null;
        const direction = delta > 0 ? "climbed" : delta < 0 ? "declined" : "held steady";
        const pctLabel =
          pctChange !== null
            ? `${pctChange >= 0 ? "+" : ""}${pctChange.toFixed(1)}%`
            : `${delta >= 0 ? "+" : ""}${formatNumber(delta, yCol)}`;
        const firstX = formatChartAxisVal(first.x, xCol);
        const lastX = formatChartAxisVal(last.x, xCol);

        metaText = `${label} · ${formatInt(pairs.length)} points · ${outliers.count} ${outliers.count === 1 ? "spike" : "spikes"} detected`;
        headline = `${yCol} ${direction} ${delta !== 0 ? pctLabel : ""} from ${firstX} to ${lastX}, peaking at ${highVal} (${highLabel}).`;

        signalSegs = [
          `Across `,
          { strong: formatInt(pairs.length) },
          ` points along ${xCol}, ${yCol} ${direction} by `,
          { strong: pctLabel },
          ` overall — reaching its highest mark at `,
          { strong: highVal },
          ` (${highLabel}).`,
        ];

        tensionSegs = [
          `The series dipped to `,
          { strong: lowVal },
          ` (${lowLabel}), creating a `,
          { strong: formatNumber(highest.y - lowest.y, yCol) },
          " peak-to-trough swing",
          outliers.count > 0 ? ` with ` : ` and `,
          outliers.count > 0
            ? { strong: `${outliers.count} unusual ${outliers.count === 1 ? "spike" : "spikes"}` }
            : { strong: "steady variance" },
          " relative to the series median.",
        ];

        if (lens === "executive") {
          actionSegs = [
            delta >= 0
              ? `Double down on what drove the ${highLabel} peak to sustain the `
              : `Address the downward trajectory (${pctLabel}) since ${highLabel} by isolating what shifted after `,
            delta >= 0 ? { strong: `${pctLabel} momentum` } : { strong: highLabel },
            delta >= 0 ? " and guard against repeating the " : " and setting recovery targets above the ",
            delta >= 0 ? `${lowLabel} trough.` : `${formatNumber(avg, yCol)} average.`,
          ];
        } else if (lens === "analyst") {
          actionSegs = [
            "Narrow the sidebar range slider around ",
            { strong: highLabel },
            " and ",
            { strong: lowLabel },
            " to identify which categorical segments explain the largest inflection points.",
          ];
        } else if (lens === "board") {
          actionSegs = [
            "Board takeaway: ",
            { strong: `${yCol} ${direction} ${pctLabel}` },
            ` over the observed period; review strategic initiatives tied to the ${highLabel} peak and verify contingency plans for the ${lowLabel} trough.`,
          ];
        } else {
          actionSegs = [
            "Plan staffing and resource buffers around peak demand levels near ",
            { strong: highVal },
            ", and review operational incidents tied to the ",
            { strong: lowLabel },
            " drop-off.",
          ];
        }

        metrics = [
          { label: "Peak Signal", value: highVal, sub: highLabel, accent: true },
          { label: "Net Trend", value: pctLabel, sub: `${firstX} → ${lastX}` },
          { label: "Trough", value: lowVal, sub: lowLabel },
          {
            label: "Series Average",
            value: formatNumber(avg, yCol),
            sub: outliers.count > 0 ? `${outliers.count} spike(s)` : "Steady curve",
          },
        ];
      }
    } else if (chartType === "pie") {
      const labels = Array.isArray(trace.labels) ? trace.labels : [];
      const values = Array.isArray(trace.values) ? trace.values : [];
      const slices = [];
      let total = 0;
      for (let i = 0; i < Math.min(labels.length, values.length); i += 1) {
        const val = Number(values[i]);
        if (Number.isFinite(val) && val >= 0) {
          slices.push({ label: formatChartAxisVal(labels[i], xCol), value: val });
          total += val;
        }
      }
      if (slices.length === 0 || total <= 0) {
        chartSummarySection.hidden = true;
        return;
      }

      slices.sort(function (a, b) { return b.value - a.value; });
      const top = slices[0];
      const smallest = slices[slices.length - 1];
      const topShare = (top.value / total) * 100;
      const smallestShare = (smallest.value / total) * 100;
      const top3Count = Math.min(3, slices.length);
      const top3Sum = slices.slice(0, top3Count).reduce(function (acc, s) { return acc + s.value; }, 0);
      const top3Share = (top3Sum / total) * 100;

      metaText = `Pie · ${formatInt(slices.length)} segments · ${topShare.toFixed(1)}% leader share`;
      headline = `${top.label} commands ${topShare.toFixed(1)}% of ${yCol}, with top ${top3Count} slices holding ${top3Share.toFixed(1)}%.`;

      signalSegs = [
        { strong: top.label },
        ` is the single largest contributor at `,
        { strong: `${topShare.toFixed(1)}%` },
        ` (${formatNumber(top.value, yCol)} of ${formatNumber(total, yCol)} total).`,
      ];

      tensionSegs = [
        top3Share >= 60
          ? "High concentration risk: "
          : "Fragmented mix: ",
        { strong: `${top3Count} of ${slices.length} segments` },
        ` generate ${top3Share.toFixed(1)}% of total ${yCol}, while tail slices like `,
        { strong: smallest.label },
        ` contribute just ${smallestShare.toFixed(1)}%.`,
      ];

      if (lens === "executive") {
        actionSegs = [
          top3Share >= 60
            ? `Protect share in ${top.label} while evaluating diversification across mid-tier segments to reduce concentration risk.`
            : `Focus investment on the top ${top3Count} segments rather than spreading budget thinly across ${slices.length} smaller slices.`,
        ];
      } else if (lens === "analyst") {
        actionSegs = [
          "Switch to a ",
          { strong: "Bar Chart" },
          " when comparing more than 6 slices to read exact gaps cleanly, and filter out ",
          { strong: top.label },
          " to inspect the remaining distribution.",
        ];
      } else if (lens === "board") {
        actionSegs = [
          `Portfolio risk check: ${top.label} represents `,
          { strong: `${topShare.toFixed(1)}% of ${yCol}` },
          `; confirm whether diversification targets are needed across the remaining ${slices.length - 1} segments.`,
        ];
      } else {
        actionSegs = [
          "Align operational SLA tiers with volume share — prioritizing ",
          { strong: top.label },
          ` (${topShare.toFixed(1)}%) and consolidating handling for sub-1% tail segments.`,
        ];
      }

      metrics = [
        { label: "Top Share", value: `${topShare.toFixed(1)}%`, sub: top.label, accent: true },
        { label: `Top ${top3Count} Share`, value: `${top3Share.toFixed(1)}%`, sub: formatNumber(top3Sum, yCol) },
        { label: "Smallest Slice", value: `${smallestShare.toFixed(1)}%`, sub: smallest.label },
        { label: "Combined Total", value: formatNumber(total, yCol), sub: `${formatInt(slices.length)} slices` },
      ];
    } else if (chartType === "scatter") {
      const xs = Array.isArray(trace.x) ? trace.x : [];
      const ys = Array.isArray(trace.y) ? trace.y : [];
      const xVals = [];
      const yVals = [];
      for (let i = 0; i < Math.min(xs.length, ys.length); i += 1) {
        const xv = Number(xs[i]);
        const yv = Number(ys[i]);
        if (Number.isFinite(xv) && Number.isFinite(yv)) {
          xVals.push(xv);
          yVals.push(yv);
        }
      }
      if (xVals.length === 0) {
        chartSummarySection.hidden = true;
        return;
      }

      const n = xVals.length;
      const meanX = xVals.reduce(function (a, b) { return a + b; }, 0) / n;
      const meanY = yVals.reduce(function (a, b) { return a + b; }, 0) / n;
      let cov = 0;
      let varX = 0;
      let varY = 0;
      for (let i = 0; i < n; i += 1) {
        const dx = xVals[i] - meanX;
        const dy = yVals[i] - meanY;
        cov += dx * dy;
        varX += dx * dx;
        varY += dy * dy;
      }
      const denom = Math.sqrt(varX * varY);
      const r = denom > 0 ? cov / denom : null;
      const absR = r !== null ? Math.abs(r) : 0;
      let strength = "minimal linear";
      if (r !== null) {
        const dirWord = r >= 0 ? "positive" : "negative";
        if (absR >= 0.7) strength = `strong ${dirWord}`;
        else if (absR >= 0.4) strength = `moderate ${dirWord}`;
        else if (absR >= 0.15) strength = `weak ${dirWord}`;
      }
      const rText = r !== null ? `${r >= 0 ? "+" : ""}${r.toFixed(2)}` : "—";
      const yOutliers = detectIqrOutliers(yVals);

      metaText = `Scatter · ${formatInt(n)} pairs · r = ${rText}`;
      headline =
        absR >= 0.4
          ? `${xCol} and ${yCol} move together with a ${strength} relationship (r = ${rText}).`
          : `${xCol} alone shows ${strength} linear influence on ${yCol} (r = ${rText}).`;

      signalSegs = [
        "Across ",
        { strong: formatInt(n) },
        ` plotted records, ${xCol} and ${yCol} exhibit a `,
        { strong: `${strength} correlation` },
        ` (r = ${rText}), centered near (${formatNumber(meanX, xCol)}, ${formatNumber(meanY, yCol)}).`,
      ];

      tensionSegs = [
        absR < 0.4
          ? `Because linear correlation is modest, `
          : `While the relationship is clear, `,
        { strong: `${formatInt(yOutliers.count)} ${yCol} ${yOutliers.count === 1 ? "outlier" : "outliers"}` },
        " deviate sharply from the main cluster and may represent distinct sub-segments.",
      ];

      if (lens === "executive") {
        actionSegs = [
          absR >= 0.4
            ? `Treat ${xCol} as a primary lever for shifting ${yCol}, and validate causality before committing full budget.`
            : `Avoid relying on ${xCol} alone to predict ${yCol} — inspect categorical drivers via sidebar filters to uncover the real lever.`,
        ];
      } else if (lens === "analyst") {
        actionSegs = [
          "Isolate the ",
          { strong: formatInt(yOutliers.count) },
          ` flagged outliers using range sliders and check whether specific categories show a stronger within-group r than `,
          { strong: rText },
          ".",
        ];
      } else if (lens === "board") {
        actionSegs = [
          absR >= 0.4
            ? `Strategic takeaway: ${xCol} tracks closely with ${yCol} (r = ${rText}); request controlled validation before scaling investment.`
            : `Strategic takeaway: ${xCol} does not reliably predict ${yCol} on its own; ask teams for secondary drivers before setting targets.`,
        ];
      } else {
        actionSegs = [
          "Audit extreme high/low points in the filtered table below to confirm whether anomalies reflect true edge cases or data-entry noise.",
        ];
      }

      metrics = [
        { label: "Correlation (r)", value: rText, sub: strength, accent: true },
        { label: "Points Plotted", value: formatInt(n), sub: "Valid numeric pairs" },
        { label: `${yCol} Outliers`, value: formatInt(yOutliers.count), sub: "Outside 1.5× IQR" },
        { label: `${yCol} Average`, value: formatNumber(meanY, yCol), sub: `X avg: ${formatNumber(meanX, xCol)}` },
      ];
    } else if (chartType === "box") {
      const raw = Array.isArray(trace.y) ? trace.y : [];
      const nums = raw.map(Number).filter(Number.isFinite).sort(function (a, b) { return a - b; });
      if (nums.length === 0) {
        chartSummarySection.hidden = true;
        return;
      }
      const minV = nums[0];
      const maxV = nums[nums.length - 1];
      const q1 = computeQuantile(nums, 0.25);
      const med = computeQuantile(nums, 0.5);
      const q3 = computeQuantile(nums, 0.75);
      const iqr = q3 - q1;
      const outliers = detectIqrOutliers(nums);
      const outlierPct = (outliers.count / nums.length) * 100;

      metaText = `Box · ${formatInt(nums.length)} records · ${formatInt(outliers.count)} outliers`;
      headline = `Half of all ${yCol} values fall tightly between ${formatNumber(q1, yCol)} and ${formatNumber(q3, yCol)} (median ${formatNumber(med, yCol)}).`;

      signalSegs = [
        `The typical ${yCol} observation sits at a median of `,
        { strong: formatNumber(med, yCol) },
        `, with an interquartile spread (IQR) of `,
        { strong: formatNumber(iqr, yCol) },
        ".",
      ];

      tensionSegs = [
        outliers.count > 0
          ? `Tail dispersion is notable: `
          : `The distribution is well-contained with `,
        { strong: `${formatInt(outliers.count)} outliers (${outlierPct.toFixed(1)}%)` },
        ` across a full span from ${formatNumber(minV, yCol)} to ${formatNumber(maxV, yCol)}.`,
      ];

      if (lens === "executive") {
        actionSegs = [
          "Use the ",
          { strong: `${formatNumber(med, yCol)} median` },
          " rather than the raw average for headline reporting so extreme tail records do not distort targets.",
        ];
      } else if (lens === "analyst") {
        actionSegs = [
          "Trim the sidebar slider to ",
          { strong: `${formatNumber(q1, yCol)} – ${formatNumber(q3, yCol)}` },
          " to inspect the core 50% cohort separately from the flagged tail observations.",
        ];
      } else if (lens === "board") {
        actionSegs = [
          "Governance note: report the ",
          { strong: `${formatNumber(med, yCol)} median` },
          ` alongside the ${formatInt(outliers.count)} flagged exceptions so headline KPIs reflect typical customer outcomes.`,
        ];
      } else {
        actionSegs = [
          "Set operational alert thresholds near ",
          { strong: formatNumber(outliers.upperFence || maxV, yCol) },
          " to catch out-of-band records early.",
        ];
      }

      metrics = [
        { label: "Median", value: formatNumber(med, yCol), sub: "50th percentile", accent: true },
        { label: "IQR (Q3 − Q1)", value: formatNumber(iqr, yCol), sub: `${formatNumber(q1, yCol)} – ${formatNumber(q3, yCol)}` },
        { label: "Outliers", value: formatInt(outliers.count), sub: `${outlierPct.toFixed(1)}% of rows` },
        { label: "Full Range", value: `${formatNumber(minV, yCol)} – ${formatNumber(maxV, yCol)}`, sub: `${formatInt(nums.length)} records` },
      ];
    } else if (chartType === "histogram") {
      const raw = Array.isArray(trace.x) ? trace.x : [];
      const nums = raw.map(Number).filter(Number.isFinite).sort(function (a, b) { return a - b; });
      if (nums.length === 0) {
        chartSummarySection.hidden = true;
        return;
      }
      const n = nums.length;
      const minV = nums[0];
      const maxV = nums[n - 1];
      const mean = nums.reduce(function (a, b) { return a + b; }, 0) / n;
      const med = computeQuantile(nums, 0.5);
      const variance = nums.reduce(function (acc, v) { return acc + (v - mean) * (v - mean); }, 0) / n;
      const stdDev = Math.sqrt(variance);
      const outliers = detectIqrOutliers(nums);
      const skewNote =
        Math.abs(mean - med) <= stdDev * 0.15
          ? "fairly symmetric"
          : mean > med
          ? "right-skewed (high tail)"
          : "left-skewed (low tail)";

      metaText = `Histogram · ${formatInt(n)} observations · ${skewNote}`;
      headline = `${xCol} is ${skewNote}, centering around ${formatNumber(mean, xCol)} (median ${formatNumber(med, xCol)}).`;

      signalSegs = [
        "Across ",
        { strong: formatInt(n) },
        ` values of ${xCol}, observations cluster around an average of `,
        { strong: formatNumber(mean, xCol) },
        ` with a standard deviation of `,
        { strong: formatNumber(stdDev, xCol) },
        ".",
      ];

      tensionSegs = [
        Math.abs(mean - med) > stdDev * 0.15
          ? `Because the mean (${formatNumber(mean, xCol)}) pulls away from the median (${formatNumber(med, xCol)}), `
          : `Values spread consistently from ${formatNumber(minV, xCol)} to ${formatNumber(maxV, xCol)} with `,
        { strong: `${formatInt(outliers.count)} tail ${outliers.count === 1 ? "outlier" : "outliers"}` },
        " shaping the overall distribution.",
      ];

      if (lens === "executive") {
        actionSegs = [
          mean > med
            ? `Watch for top-end records inflating the ${formatNumber(mean, xCol)} average — benchmark typical performance against the ${formatNumber(med, xCol)} median.`
            : `Track the lower tail carefully and set KPI baselines around the ${formatNumber(med, xCol)} midpoint.`,
        ];
      } else if (lens === "analyst") {
        actionSegs = [
          "Compare this distribution across categories using sidebar checkboxes to check whether multi-modal peaks come from distinct groups.",
        ];
      } else if (lens === "board") {
        actionSegs = [
          `Plain-language takeaway: most ${xCol} records cluster near `,
          { strong: formatNumber(med, xCol) },
          `; note that ${skewNote} tails can shift headline averages.`,
        ];
      } else {
        actionSegs = [
          "Standardize around the typical ",
          { strong: `${formatNumber(med, xCol)} ± ${formatNumber(stdDev, xCol)}` },
          " operating band and flag records outside it for review.",
        ];
      }

      metrics = [
        { label: "Average", value: formatNumber(mean, xCol), sub: skewNote, accent: true },
        { label: "Median", value: formatNumber(med, xCol), sub: "Typical record" },
        { label: "Std. Deviation", value: formatNumber(stdDev, xCol), sub: "Dispersion" },
        { label: "Tail Outliers", value: formatInt(outliers.count), sub: `${formatInt(n)} total rows` },
      ];
    }

    if (chartSummaryMeta) {
      chartSummaryMeta.textContent = metaText;
    }
    storyHeadlineEl.textContent = headline;
    appendNarrativeSegments(storySignalEl, signalSegs);
    appendNarrativeSegments(storyTensionEl, tensionSegs);
    appendNarrativeSegments(storyActionEl, actionSegs);

    const lensTitle = lens.charAt(0).toUpperCase() + lens.slice(1);
    const signalPlain = segmentsToPlainText(signalSegs);
    const tensionPlain = segmentsToPlainText(tensionSegs);
    const actionPlain = segmentsToPlainText(actionSegs);
    latestStorySnapshot = {
      headline: headline,
      signal: signalPlain,
      tension: tensionPlain,
      action: actionPlain,
    };
    latestStoryBriefText = [
      `Data Story Brief (${lensTitle} Lens) — ${fileSession.original_name}`,
      `Chart: ${label} Chart (${chartSubtitle.textContent})`,
      `Headline: ${headline}`,
      "",
      `01. Signal: ${signalPlain}`,
      `02. Tension & Context: ${tensionPlain}`,
      `03. So What & Next Action: ${actionPlain}`,
      "",
      "Key Evidence:",
    ]
      .concat(
        metrics.map(function (m) {
          return `- ${m.label}: ${m.value}${m.sub ? ` (${m.sub})` : ""}`;
        })
      )
      .join("\n");

    chartSummaryMetrics.textContent = "";
    const fragment = document.createDocumentFragment();
    metrics.forEach(function (m) {
      const cell = document.createElement("div");
      cell.className = "chart-summary-metric";

      const labelEl = document.createElement("span");
      labelEl.className = "chart-summary-metric-label";
      labelEl.textContent = m.label;

      const valEl = document.createElement("span");
      valEl.className = "chart-summary-metric-value" + (m.accent ? " is-accent" : "");
      valEl.textContent = m.value;
      valEl.title = m.value;

      cell.appendChild(labelEl);
      cell.appendChild(valEl);

      if (m.sub) {
        const subEl = document.createElement("span");
        subEl.className = "chart-summary-metric-sub";
        subEl.textContent = m.sub;
        subEl.title = m.sub;
        cell.appendChild(subEl);
      }

      fragment.appendChild(cell);
    });
    chartSummaryMetrics.appendChild(fragment);
    chartSummarySection.hidden = false;

    if (chartSrSummary) {
      const metricsStr = metrics
        .map(function (m) {
          return `${m.label} ${m.value}`;
        })
        .join(", ");
      chartSrSummary.textContent = `${label} chart of ${yCol} by ${xCol}. ${headline} Key figures: ${metricsStr}.`;
    }

    syncDetailLevelUI();
    updateAiAudienceReadout();
    updateEmailShareHref();
  }

  function syncDetailLevelUI() {
    if (storyTensionBeat) {
      storyTensionBeat.hidden = activeDetailLevel === "brief";
    }
    if (storyArcGrid) {
      storyArcGrid.classList.toggle("is-brief", activeDetailLevel === "brief");
    }
    if (storyDeepNote) {
      if (activeDetailLevel === "deep") {
        const parts = [];
        const filterCount = countActiveFilters();
        parts.push(
          `Scope: ${formatInt(tableState.filteredRows)} of ${formatInt(tableState.totalRows)} rows (${filterCount} active ${filterCount === 1 ? "filter" : "filters"}).`
        );
        if (latestEthicsReport) {
          parts.push(
            `Completeness: ${latestEthicsReport.completeness_pct}% (${formatInt(latestEthicsReport.duplicate_rows || 0)} duplicates, ${(latestEthicsReport.warnings || []).length} integrity flag(s)).`
          );
        }
        if (latestPrepStats && latestPrepStats.active) {
          parts.push(
            `Prep active: ${formatInt(latestPrepStats.duplicates_removed)} dupes removed, ${formatInt(latestPrepStats.cells_imputed)} imputed.`
          );
        }
        const xDef = workspaceState.glossary[appliedChart.x_axis];
        const yDef = workspaceState.glossary[appliedChart.y_axis];
        if (xDef && xDef.definition) {
          parts.push(`${appliedChart.x_axis}: ${xDef.definition}`);
        }
        if (yDef && yDef.definition && appliedChart.y_axis !== appliedChart.x_axis) {
          parts.push(`${appliedChart.y_axis}: ${yDef.definition}`);
        }
        storyDeepNote.textContent = `Deep Context · ${parts.join(" · ")}`;
        storyDeepNote.hidden = false;
      } else {
        storyDeepNote.hidden = true;
      }
    }
  }

  function getMatchingAnnotations() {
    const list = Array.isArray(workspaceState.annotations) ? workspaceState.annotations : [];
    return list.filter(function (ann) {
      return (
        ann.chart_type === appliedChart.chart_type &&
        ann.x_axis === appliedChart.x_axis &&
        ann.y_axis === appliedChart.y_axis
      );
    });
  }

  function buildPlotlyUserAnnotations(traces, annotationsList) {
    if (!Array.isArray(annotationsList) || annotationsList.length === 0) return [];
    const primary = Array.isArray(traces) && traces.length > 0 ? traces[0] : {};
    const xs = Array.isArray(primary.x) ? primary.x : [];
    const ys = Array.isArray(primary.y) ? primary.y : [];

    return annotationsList.map(function (ann, idx) {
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
          ay: -34 - (idx % 2) * 20,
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
        y: Math.max(0.16, 0.95 - idx * 0.14),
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

  function populateAnnotationPointOptions(traces) {
    if (!annotationXOptions) return;
    annotationXOptions.textContent = "";
    const primary = Array.isArray(traces) && traces.length > 0 ? traces[0] : {};
    const rawPts = Array.isArray(primary.x)
      ? primary.x
      : Array.isArray(primary.labels)
        ? primary.labels
        : [];
    const seen = new Set();
    rawPts.slice(0, 60).forEach(function (val) {
      const label = String(val === null || val === undefined ? "" : val).trim();
      if (!label || seen.has(label)) return;
      seen.add(label);
      const opt = document.createElement("option");
      opt.value = label;
      annotationXOptions.appendChild(opt);
    });
  }

  function renderActiveAnnotationsList() {
    if (!activeAnnotationsList) return;
    const matching = getMatchingAnnotations();
    if (toggleAnnotationBarBtn) {
      toggleAnnotationBarBtn.textContent =
        matching.length > 0 ? `Pin Note (${matching.length})` : "Pin Note";
    }
    if (matching.length === 0) {
      activeAnnotationsList.hidden = true;
      activeAnnotationsList.textContent = "";
      return;
    }
    activeAnnotationsList.hidden = false;
    activeAnnotationsList.textContent = "";
    const fragment = document.createDocumentFragment();
    matching.forEach(function (ann) {
      const row = document.createElement("div");
      row.className = "annotation-item-row";

      const body = document.createElement("div");
      body.className = "annotation-item-body";

      const pt = document.createElement("span");
      pt.className = "annotation-point-label";
      pt.textContent = ann.x_value ? `${ann.x_value}:` : "Chart Note:";

      const txt = document.createElement("span");
      txt.className = "annotation-callout-text";
      txt.textContent = ann.text || "";

      body.appendChild(pt);
      body.appendChild(txt);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "text-button";
      delBtn.textContent = "Remove";
      delBtn.disabled = !canEditWorkspace();
      delBtn.addEventListener("click", async function () {
        try {
          const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/annotations/`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRFToken": getCsrfToken(),
            },
            body: JSON.stringify({ action: "delete", annotation_id: ann.id }),
          });
          const data = await res.json().catch(function () { return {}; });
          if (res.ok) {
            hydrateWorkspaceData(data);
            if (latestChartPayload) renderPlotlyFromPayload(latestChartPayload);
          } else {
            setDeckStatus(data.error || "Could not remove annotation.");
          }
        } catch (_) {}
      });

      row.appendChild(body);
      row.appendChild(delBtn);
      fragment.appendChild(row);
    });
    activeAnnotationsList.appendChild(fragment);
  }

  function renderPlotlyFromPayload(chartData) {
    const existingXAxis = (chartData.layout && chartData.layout.xaxis) || {};
    const existingYAxis = (chartData.layout && chartData.layout.yaxis) || {};
    const spotlight = applySignalSpotlight(chartData.data, chartData.layout || {});
    const matchingAnnotations = getMatchingAnnotations();
    const userPlotlyAnnotations = buildPlotlyUserAnnotations(chartData.data, matchingAnnotations);
    const mergedAnnotations = (
      Array.isArray(spotlight.extraLayout.annotations) ? spotlight.extraLayout.annotations : []
    ).concat(userPlotlyAnnotations);

    const layout = Object.assign({}, chartData.layout || {}, spotlight.extraLayout, {
      autosize: true,
      height: 416,
      title: { text: "" },
      annotations: mergedAnnotations,
      paper_bgcolor: "#FFFFFF",
      plot_bgcolor: "#FFFFFF",
      font: {
        family: "DM Sans, -apple-system, sans-serif",
        color: "#0F172A",
        size: 13,
      },
      xaxis: Object.assign({}, existingXAxis, {
        gridcolor: "#F1F5F9",
        linecolor: "#CBD5E1",
        zerolinecolor: "#CBD5E1",
        tickfont: { color: "#475569", size: 12 },
        titlefont: { color: "#334155", size: 12.5 },
      }),
      yaxis: Object.assign({}, existingYAxis, {
        gridcolor: "#F1F5F9",
        linecolor: "#CBD5E1",
        zerolinecolor: "#CBD5E1",
        tickfont: { color: "#475569", size: 12 },
        titlefont: { color: "#334155", size: 12.5 },
      }),
      hoverlabel: {
        bgcolor: "#111943",
        bordercolor: "#111943",
        font: { color: "#FFFFFF", family: "DM Sans, sans-serif", size: 12.5 },
      },
      margin: { l: 60, r: 24, t: 36, b: 56 },
    });

    window.Plotly.react(plotlyContainer, spotlight.traces, layout, {
      responsive: true,
      displaylogo: false,
    });
    if (!plotlyClickBound && typeof plotlyContainer.on === "function") {
      plotlyClickBound = true;
      plotlyContainer.on("plotly_click", function (ev) {
        if (!ev || !Array.isArray(ev.points) || ev.points.length === 0) return;
        const pt = ev.points[0];
        const clickedLabel = pt.x !== undefined ? String(pt.x) : pt.label !== undefined ? String(pt.label) : "";
        if (clickedLabel && annotationXInput) {
          annotationXInput.value = clickedLabel;
          if (annotationComposer && !annotationComposer.hidden && annotationTextInput) {
            annotationTextInput.focus();
          }
        }
      });
    }
    populateAnnotationPointOptions(chartData.data);
    renderActiveAnnotationsList();
    renderChartStory(chartData.data);
    window.requestAnimationFrame(function () {
      if (!plotlyContainer.hidden && typeof window.Plotly !== "undefined") {
        window.Plotly.Plots.resize(plotlyContainer);
      }
    });
  }

  if (highlightSignalBtn) {
    highlightSignalBtn.addEventListener("click", function () {
      highlightSignal = !highlightSignal;
      highlightSignalBtn.classList.toggle("is-active", highlightSignal);
      highlightSignalBtn.setAttribute("aria-pressed", highlightSignal ? "true" : "false");
      if (latestChartPayload && !plotlyContainer.hidden && typeof window.Plotly !== "undefined") {
        renderPlotlyFromPayload(latestChartPayload);
      }
    });
  }

  if (toggleAnnotationBarBtn && annotationComposer) {
    toggleAnnotationBarBtn.addEventListener("click", function () {
      const willOpen = annotationComposer.hidden;
      annotationComposer.hidden = !willOpen;
      toggleAnnotationBarBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
      toggleAnnotationBarBtn.classList.toggle("is-active", willOpen);
      if (willOpen && annotationXInput) {
        annotationXInput.focus();
      }
    });
  }

  if (annotationForm) {
    annotationForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      const xVal = annotationXInput ? annotationXInput.value.trim() : "";
      const textVal = annotationTextInput ? annotationTextInput.value.trim() : "";
      if (!textVal) return;

      try {
        const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/annotations/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            action: "add",
            chart_type: appliedChart.chart_type,
            x_axis: appliedChart.x_axis,
            y_axis: appliedChart.y_axis,
            x_value: xVal,
            y_value: "",
            text: textVal,
          }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (!res.ok) {
          setDeckStatus(data.error || "Could not pin annotation.");
          return;
        }
        if (annotationTextInput) annotationTextInput.value = "";
        hydrateWorkspaceData(data);
        if (latestChartPayload) renderPlotlyFromPayload(latestChartPayload);
      } catch (_) {}
    });
  }

  storyLensButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      const nextLens = btn.dataset.storyLens;
      if (!nextLens || nextLens === activeStoryLens) return;
      activeStoryLens = nextLens;
      storyLensButtons.forEach(function (other) {
        const isCurrent = other.dataset.storyLens === activeStoryLens;
        other.classList.toggle("is-active", isCurrent);
        other.setAttribute("aria-pressed", isCurrent ? "true" : "false");
      });
      updateAiAudienceReadout();
      if (latestChartPayload) {
        renderChartStory(latestChartPayload.data);
      }
    });
  });

  detailLevelButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      const nextLevel = btn.dataset.detailLevel;
      if (!nextLevel || nextLevel === activeDetailLevel) return;
      activeDetailLevel = nextLevel;
      detailLevelButtons.forEach(function (other) {
        const isCurrent = other.dataset.detailLevel === activeDetailLevel;
        other.classList.toggle("is-active", isCurrent);
        other.setAttribute("aria-pressed", isCurrent ? "true" : "false");
      });
      syncDetailLevelUI();
      updateAiAudienceReadout();
    });
  });

  if (copyStoryBtn) {
    copyStoryBtn.addEventListener("click", function () {
      if (!latestStoryBriefText) return;
      const showCopied = function () {
        if (copyStoryLabel) {
          copyStoryLabel.textContent = "Copied";
          window.setTimeout(function () {
            copyStoryLabel.textContent = "Copy Brief";
          }, 1800);
        }
      };

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(latestStoryBriefText).then(showCopied).catch(function () {
          const area = document.createElement("textarea");
          area.value = latestStoryBriefText;
          area.style.position = "fixed";
          area.style.opacity = "0";
          document.body.appendChild(area);
          area.select();
          try {
            document.execCommand("copy");
            showCopied();
          } catch (_) {
            // Clipboard unavailable in restricted sandbox
          }
          document.body.removeChild(area);
        });
      }
    });
  }

  async function fetchChart() {
    if (!appliedChart.x_axis || !appliedChart.y_axis) {
      setChartViewState("error", "Select both an X axis and a Y axis to generate a chart.");
      return;
    }

    if (chartAbortController) {
      chartAbortController.abort();
    }
    chartAbortController = new AbortController();
    setChartViewState("loading");

    try {
      const response = await fetch("/api/chart/generate/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        signal: chartAbortController.signal,
        body: JSON.stringify({
          file_id: fileSession.file_id,
          filename: fileSession.filename,
          filters: activeFilters,
          chart_type: appliedChart.chart_type,
          x_axis: appliedChart.x_axis,
          y_axis: appliedChart.y_axis,
        }),
      });

      const payload = await response.json().catch(function () {
        return {};
      });

      if (!response.ok) {
        throw new Error(payload.error || "Failed to generate chart.");
      }

      if (!payload.chart_data || !Array.isArray(payload.chart_data.data)) {
        throw new Error("Chart response did not contain valid Plotly traces.");
      }

      if (typeof window.Plotly === "undefined") {
        throw new Error("Plotly library failed to load. Check your internet connection.");
      }

      latestChartPayload = payload.chart_data;
      setChartViewState("ready");
      renderPlotlyFromPayload(latestChartPayload);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      const message = err instanceof Error ? err.message : "Failed to generate chart.";
      setChartViewState("error", message);
    }
  }

  window.addEventListener("resize", function () {
    if (!plotlyContainer.hidden && typeof window.Plotly !== "undefined") {
      window.Plotly.Plots.resize(plotlyContainer);
    }
  });

  // Summary Statistics Component
  function renderStatsPicker() {
    if (!statsPicker) return;
    statsPicker.textContent = "";

    if (allNumericColumns.length === 0) {
      return;
    }

    allNumericColumns.forEach(function (col) {
      const btn = document.createElement("button");
      btn.type = "button";
      const isSelected = selectedStatColumns.has(col);
      btn.className = "picker-btn" + (isSelected ? " is-selected" : "");
      btn.setAttribute("aria-pressed", isSelected ? "true" : "false");
      btn.textContent = col;
      btn.title = `Toggle summary stats for ${col}`;
      btn.addEventListener("click", function () {
        if (selectedStatColumns.has(col)) {
          selectedStatColumns.delete(col);
        } else {
          selectedStatColumns.add(col);
        }
        renderStatsPicker();
        renderSummaryStats();
      });
      statsPicker.appendChild(btn);
    });

    if (allNumericColumns.length > 1) {
      const allSelected = selectedStatColumns.size === allNumericColumns.length;
      const toggleAllBtn = document.createElement("button");
      toggleAllBtn.type = "button";
      toggleAllBtn.className = "picker-action";
      toggleAllBtn.textContent = allSelected ? "Clear" : "Select All";
      toggleAllBtn.addEventListener("click", function () {
        if (allSelected) {
          selectedStatColumns.clear();
        } else {
          allNumericColumns.forEach(function (c) {
            selectedStatColumns.add(c);
          });
        }
        renderStatsPicker();
        renderSummaryStats();
      });
      statsPicker.appendChild(toggleAllBtn);
    }
  }

  function setStatsViewState(state, title, caption) {
    if (!statsLoading || !statsEmpty || !statsGrid) return;
    statsLoading.hidden = state !== "loading";
    statsEmpty.hidden = state !== "empty";
    statsGrid.hidden = state !== "ready";
    if (state === "empty") {
      if (statsEmptyTitle) statsEmptyTitle.textContent = title || "No summary statistics available";
      if (statsEmptyCaption) statsEmptyCaption.textContent = caption || "";
    }
  }

  function renderSummaryStats() {
    if (!statsGrid) return;

    if (allNumericColumns.length === 0) {
      if (statsSubtitle) {
        statsSubtitle.textContent = "No numerical columns detected in this dataset";
      }
      setStatsViewState(
        "empty",
        "No numeric columns available",
        "Upload a dataset containing numerical columns to calculate average, median, and count."
      );
      return;
    }

    if (!statsLoaded) {
      setStatsViewState("loading");
      return;
    }

    const activeCols = allNumericColumns.filter(function (col) {
      return selectedStatColumns.has(col);
    });

    if (statsSubtitle) {
      statsSubtitle.textContent =
        `${activeCols.length} of ${allNumericColumns.length} numeric ${allNumericColumns.length === 1 ? "column" : "columns"} selected · Computed across ${formatInt(tableState.filteredRows)} filtered rows`;
    }

    if (activeCols.length === 0) {
      setStatsViewState(
        "empty",
        "No numeric columns selected",
        "Select one or more numeric columns above to inspect average, median, and total count."
      );
      return;
    }

    if (tableState.filteredRows === 0) {
      setStatsViewState(
        "empty",
        "No matching rows for current filters",
        "Adjust or reset sidebar filters to recalculate column statistics."
      );
      return;
    }

    statsGrid.textContent = "";
    const fragment = document.createDocumentFragment();

    activeCols.forEach(function (col) {
      const metrics = latestSummaryStats[col] || {
        count: 0,
        average: null,
        median: null,
        min: null,
        max: null,
      };

      const item = document.createElement("article");
      item.className = "stat-column-block";

      const head = document.createElement("div");
      head.className = "stat-column-head";

      const nameEl = document.createElement("h3");
      nameEl.className = "stat-column-name";
      nameEl.textContent = col;
      nameEl.title = col;

      const rangeEl = document.createElement("span");
      rangeEl.className = "stat-column-range tabular-num";
      const hasRange =
        metrics.min !== null &&
        metrics.min !== undefined &&
        metrics.max !== null &&
        metrics.max !== undefined;
      if (hasRange) {
        rangeEl.textContent = `${formatNumber(metrics.min, col)} – ${formatNumber(metrics.max, col)}`;
      } else {
        rangeEl.textContent = "No numeric values";
      }

      head.appendChild(nameEl);
      head.appendChild(rangeEl);

      const triple = document.createElement("div");
      triple.className = "stat-triple";

      const specs = [
        {
          label: "Average",
          value:
            metrics.average !== null && metrics.average !== undefined
              ? formatNumber(metrics.average, col)
              : "—",
          highlight: true,
        },
        {
          label: "Median",
          value:
            metrics.median !== null && metrics.median !== undefined
              ? formatNumber(metrics.median, col)
              : "—",
          highlight: false,
        },
        {
          label: "Total Count",
          value: formatInt(metrics.count || 0),
          highlight: false,
        },
      ];

      specs.forEach(function (spec) {
        const cell = document.createElement("div");
        cell.className = "stat-metric";

        const labelEl = document.createElement("span");
        labelEl.className = "stat-metric-label";
        labelEl.textContent = spec.label;

        const valEl = document.createElement("span");
        valEl.className = "stat-metric-value tabular-num" + (spec.highlight ? " is-primary" : "");
        valEl.textContent = spec.value;

        cell.appendChild(labelEl);
        cell.appendChild(valEl);
        triple.appendChild(cell);
      });

      item.appendChild(head);
      item.appendChild(triple);

      // Subtle distribution position indicator when min < max
      if (
        hasRange &&
        Number.isFinite(Number(metrics.min)) &&
        Number.isFinite(Number(metrics.max)) &&
        Number(metrics.max) > Number(metrics.min) &&
        Number.isFinite(Number(metrics.average)) &&
        Number.isFinite(Number(metrics.median))
      ) {
        const minV = Number(metrics.min);
        const maxV = Number(metrics.max);
        const span = maxV - minV;
        const meanPct = Math.max(2, Math.min(98, ((Number(metrics.average) - minV) / span) * 100));
        const medPct = Math.max(2, Math.min(98, ((Number(metrics.median) - minV) / span) * 100));

        const dist = document.createElement("div");
        dist.className = "stat-dist";

        const track = document.createElement("div");
        track.className = "stat-dist-track";

        const medMarker = document.createElement("span");
        medMarker.className = "stat-dist-marker is-median";
        medMarker.style.left = `${medPct.toFixed(1)}%`;
        medMarker.title = `Median: ${formatNumber(metrics.median, col)}`;

        const meanMarker = document.createElement("span");
        meanMarker.className = "stat-dist-marker is-mean";
        meanMarker.style.left = `${meanPct.toFixed(1)}%`;
        meanMarker.title = `Average: ${formatNumber(metrics.average, col)}`;

        track.appendChild(medMarker);
        track.appendChild(meanMarker);

        const legend = document.createElement("div");
        legend.className = "stat-dist-legend";

        const keys = document.createElement("span");
        keys.className = "stat-dist-keys";

        const meanKey = document.createElement("span");
        meanKey.className = "stat-dist-key";
        const meanSwatch = document.createElement("span");
        meanSwatch.className = "stat-dist-swatch is-mean";
        meanKey.appendChild(meanSwatch);
        meanKey.appendChild(document.createTextNode("Avg"));

        const medKey = document.createElement("span");
        medKey.className = "stat-dist-key";
        const medSwatch = document.createElement("span");
        medSwatch.className = "stat-dist-swatch is-median";
        medKey.appendChild(medSwatch);
        medKey.appendChild(document.createTextNode("Median"));

        keys.appendChild(meanKey);
        keys.appendChild(medKey);

        const spreadLabel = document.createElement("span");
        spreadLabel.className = "tabular-num";
        spreadLabel.textContent = "Range spread";

        legend.appendChild(keys);
        legend.appendChild(spreadLabel);

        dist.appendChild(track);
        dist.appendChild(legend);
        item.appendChild(dist);
      }

      fragment.appendChild(item);
    });

    statsGrid.appendChild(fragment);
    setStatsViewState("ready");
  }

  // Column Toggle Dropdown
  function getVisibleColumns() {
    return tableState.columns.filter(function (col) {
      return !tableState.hiddenColumns.has(col);
    });
  }

  function setColumnMenuOpen(open) {
    if (!columnToggleMenu || !columnToggleBtn) return;
    columnToggleMenu.hidden = !open;
    columnToggleBtn.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function renderColumnToggleMenu() {
    if (!columnToggleList || !columnToggleLabel || !columnsShowAllBtn) return;

    const total = tableState.columns.length;
    const visibleCount = getVisibleColumns().length;

    if (visibleCount === total || total === 0) {
      columnToggleLabel.textContent = "Columns";
      columnsShowAllBtn.disabled = true;
    } else {
      columnToggleLabel.textContent = `Columns (${visibleCount}/${total})`;
      columnsShowAllBtn.disabled = false;
    }

    columnToggleList.textContent = "";
    const fragment = document.createDocumentFragment();

    tableState.columns.forEach(function (col) {
      const label = document.createElement("label");
      label.className = "column-menu-item";

      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = !tableState.hiddenColumns.has(col);
      checkbox.addEventListener("change", function () {
        if (checkbox.checked) {
          tableState.hiddenColumns.delete(col);
        } else {
          tableState.hiddenColumns.add(col);
          if (tableState.sortColumn === col) {
            tableState.sortColumn = null;
          }
        }
        renderColumnToggleMenu();
        renderTable();
      });

      const text = document.createElement("span");
      text.className = "column-menu-text";
      text.textContent = col;
      text.title = col;

      label.appendChild(checkbox);
      label.appendChild(text);
      fragment.appendChild(label);
    });

    columnToggleList.appendChild(fragment);
  }

  if (columnToggleBtn) {
    columnToggleBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      setColumnMenuOpen(columnToggleMenu.hidden);
    });
  }

  if (columnsShowAllBtn) {
    columnsShowAllBtn.addEventListener("click", function () {
      tableState.hiddenColumns.clear();
      renderColumnToggleMenu();
      renderTable();
    });
  }

  document.addEventListener("click", function (event) {
    if (
      columnDropdown &&
      columnToggleMenu &&
      !columnToggleMenu.hidden &&
      !columnDropdown.contains(event.target)
    ) {
      setColumnMenuOpen(false);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && columnToggleMenu && !columnToggleMenu.hidden) {
      setColumnMenuOpen(false);
      if (columnToggleBtn) columnToggleBtn.focus();
    }
  });

  // Filtered Data Preview Table & CSV Export
  function setTableViewState(state, message) {
    tableLoading.hidden = state !== "loading";
    tableError.hidden = state !== "error";
    tableEmpty.hidden = state !== "empty";
    tableScroll.hidden = state !== "ready";
    tablePagination.hidden = state !== "ready";

    if (state === "error") {
      tableErrorMessage.textContent = message || "Unable to load filtered data.";
    }
    if (exportCsvBtn) {
      exportCsvBtn.disabled = state !== "ready";
    }
  }

  function getProcessedRows(visibleColumns) {
    let list = tableState.rows;
    const query = tableState.searchQuery.trim().toLowerCase();

    if (query) {
      list = list.filter(function (row) {
        for (let i = 0; i < visibleColumns.length; i += 1) {
          const val = row[visibleColumns[i]];
          if (val !== null && val !== undefined && String(val).toLowerCase().includes(query)) {
            return true;
          }
        }
        return false;
      });
    }

    if (tableState.sortColumn) {
      const col = tableState.sortColumn;
      const dir = tableState.sortDirection === "desc" ? -1 : 1;
      const isNumCol = numericalColumns.has(col);

      list = list.slice().sort(function (a, b) {
        const valA = a[col];
        const valB = b[col];
        const emptyA = valA === "" || valA === null || valA === undefined;
        const emptyB = valB === "" || valB === null || valB === undefined;

        if (emptyA && emptyB) return 0;
        if (emptyA) return 1;
        if (emptyB) return -1;

        if (isNumCol) {
          const numA = Number(valA);
          const numB = Number(valB);
          if (Number.isFinite(numA) && Number.isFinite(numB)) {
            return (numA - numB) * dir;
          }
        }

        return (
          String(valA).localeCompare(String(valB), undefined, {
            numeric: true,
            sensitivity: "base",
          }) * dir
        );
      });
    }

    return list;
  }

  function escapeCsvCell(value) {
    const str = value === null || value === undefined ? "" : String(value);
    if (/[",\r\n]/.test(str)) {
      return '"' + str.replace(/"/g, '""') + '"';
    }
    return str;
  }

  if (exportCsvBtn) {
    exportCsvBtn.addEventListener("click", function () {
      const visibleColumns = getVisibleColumns();
      if (visibleColumns.length === 0) return;
      const processed = getProcessedRows(visibleColumns);
      if (processed.length === 0) return;

      const lines = [visibleColumns.map(escapeCsvCell).join(",")];
      processed.forEach(function (row) {
        lines.push(
          visibleColumns
            .map(function (col) {
              return escapeCsvCell(row[col]);
            })
            .join(",")
        );
      });

      const blob = new Blob([lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const baseName = fileSession.original_name.replace(/\.[^.]+$/, "");
      const link = document.createElement("a");
      link.href = url;
      link.download = `${baseName}_filtered.csv`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.setTimeout(function () {
        URL.revokeObjectURL(url);
      }, 1000);
    });
  }

  function renderTable() {
    const visibleColumns = getVisibleColumns();

    if (visibleColumns.length === 0) {
      tableTruncatedNote.hidden = !tableState.truncated;
      if (tableEmptyTitle) tableEmptyTitle.textContent = "All columns are hidden";
      if (tableEmptyCaption) {
        tableEmptyCaption.textContent =
          "Select one or more columns from the Columns dropdown to display rows.";
      }
      if (tableResetBtn) tableResetBtn.textContent = "Show All Columns";
      setTableViewState("empty");
      return;
    }

    const processed = getProcessedRows(visibleColumns);
    const totalVisible = processed.length;
    const totalPages = Math.max(1, Math.ceil(totalVisible / tableState.pageSize));
    if (tableState.page > totalPages) {
      tableState.page = totalPages;
    }

    const startIndex = (tableState.page - 1) * tableState.pageSize;
    const pageRows = processed.slice(startIndex, startIndex + tableState.pageSize);

    if (tableState.searchQuery.trim()) {
      tableSummary.textContent = `${formatInt(totalVisible)} search matches · ${formatInt(tableState.filteredRows)} filtered · ${formatInt(tableState.totalRows)} total`;
    } else {
      tableSummary.textContent = `${formatInt(tableState.filteredRows)} filtered rows · ${formatInt(tableState.totalRows)} total`;
    }

    tableTruncatedNote.hidden = !tableState.truncated;

    if (totalVisible === 0) {
      if (tableEmptyTitle) tableEmptyTitle.textContent = "No rows match the current filter or search";
      if (tableEmptyCaption) {
        tableEmptyCaption.textContent =
          "Clear your search query or reset sidebar filters to view dataset records.";
      }
      if (tableResetBtn) tableResetBtn.textContent = "Clear Search & Filters";
      setTableViewState("empty");
      return;
    }

    // Build header safely via DOM nodes
    tableHead.textContent = "";
    const headRow = document.createElement("tr");

    visibleColumns.forEach(function (col) {
      const th = document.createElement("th");
      const isSorted = tableState.sortColumn === col;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className =
        "sort-btn" +
        (numericalColumns.has(col) ? " is-numeric" : "") +
        (isSorted ? " is-sorted" : "");

      const labelSpan = document.createElement("span");
      labelSpan.textContent = col;

      const indicator = document.createElement("span");
      indicator.className = "sort-indicator";
      if (isSorted) {
        indicator.textContent = tableState.sortDirection === "asc" ? "↑" : "↓";
      } else {
        indicator.textContent = "";
      }

      btn.appendChild(labelSpan);
      btn.appendChild(indicator);
      btn.addEventListener("click", function () {
        if (tableState.sortColumn === col) {
          tableState.sortDirection = tableState.sortDirection === "asc" ? "desc" : "asc";
        } else {
          tableState.sortColumn = col;
          tableState.sortDirection = "asc";
        }
        tableState.page = 1;
        renderTable();
      });

      th.appendChild(btn);
      headRow.appendChild(th);
    });

    tableHead.appendChild(headRow);

    // Build rows safely via DOM nodes (zero innerHTML)
    tableBody.textContent = "";
    const fragment = document.createDocumentFragment();

    pageRows.forEach(function (row) {
      const tr = document.createElement("tr");
      visibleColumns.forEach(function (col) {
        const td = document.createElement("td");
        const raw = row[col];
        const isNumeric = numericalColumns.has(col);
        if (isNumeric) {
          td.className = "is-numeric";
          td.textContent = raw === "" || raw === null || raw === undefined ? "—" : formatNumber(raw, col);
        } else {
          td.textContent = raw === "" || raw === null || raw === undefined ? "—" : String(raw);
        }
        td.title = raw === null || raw === undefined ? "" : String(raw);
        tr.appendChild(td);
      });
      fragment.appendChild(tr);
    });

    tableBody.appendChild(fragment);

    const endIndex = Math.min(startIndex + tableState.pageSize, totalVisible);
    paginationStatus.textContent = `Showing ${formatInt(startIndex + 1)}–${formatInt(endIndex)} of ${formatInt(totalVisible)} · Page ${tableState.page} of ${totalPages}`;
    prevPageBtn.disabled = tableState.page <= 1;
    nextPageBtn.disabled = tableState.page >= totalPages;

    setTableViewState("ready");
  }

  async function fetchTableData() {
    if (tableAbortController) {
      tableAbortController.abort();
    }
    tableAbortController = new AbortController();
    setTableViewState("loading");
    if (allNumericColumns.length > 0) {
      statsLoaded = false;
      setStatsViewState("loading");
    }

    try {
      const response = await fetch("/api/analyze/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        signal: tableAbortController.signal,
        body: JSON.stringify({
          file_id: fileSession.file_id,
          filename: fileSession.filename,
          filters: activeFilters,
        }),
      });

      const payload = await response.json().catch(function () {
        return {};
      });

      if (!response.ok) {
        throw new Error(payload.error || "Failed to load filtered data.");
      }

      tableState.rows = Array.isArray(payload.data) ? payload.data : [];
      tableState.totalRows = Number(payload.total_rows || 0);
      tableState.filteredRows = Number(payload.filtered_rows || 0);
      tableState.returnedRows = Number(payload.returned_rows || tableState.rows.length);
      tableState.truncated = Boolean(payload.truncated);
      if (Array.isArray(payload.columns) && payload.columns.length > 0) {
        tableState.columns = payload.columns;
      }
      renderColumnToggleMenu();
      tableState.page = 1;
      latestSummaryStats = payload.summary_stats || {};
      latestPrepStats = payload.prep_stats || null;
      latestEthicsReport = payload.ethics_report || null;
      statsLoaded = true;

      updateDatasetOverviewUI();
      renderSummaryStats();
      renderTable();
      renderPrepImpactBar();
      renderEthicsPanel();
      syncDetailLevelUI();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      const message = err instanceof Error ? err.message : "Failed to load filtered data.";
      statsLoaded = true;
      latestSummaryStats = {};
      setStatsViewState("empty", "Could not compute summary statistics", message);
      setTableViewState("error", message);
    }
  }

  tableSearch.addEventListener("input", function () {
    tableState.searchQuery = tableSearch.value;
    tableState.page = 1;
    renderTable();
  });

  pageSizeSelect.addEventListener("change", function () {
    tableState.pageSize = Number(pageSizeSelect.value) || 25;
    tableState.page = 1;
    renderTable();
  });

  prevPageBtn.addEventListener("click", function () {
    if (tableState.page > 1) {
      tableState.page -= 1;
      renderTable();
    }
  });

  nextPageBtn.addEventListener("click", function () {
    tableState.page += 1;
    renderTable();
  });

  // -------------------------------------------------------------------------
  // Shared Clipboard Helper & High-Contrast Accessibility Mode
  // -------------------------------------------------------------------------
  function copyTextToClipboard(text, onSuccess) {
    if (!text) return;
    const fallbackCopy = function () {
      const area = document.createElement("textarea");
      area.value = text;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      try {
        document.execCommand("copy");
        if (onSuccess) onSuccess();
      } catch (_) {
        // Clipboard unavailable
      }
      document.body.removeChild(area);
    };

    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        if (onSuccess) onSuccess();
      }).catch(fallbackCopy);
    } else {
      fallbackCopy();
    }
  }

  const contrastToggleBtn = document.getElementById("contrast-toggle-btn");
  function applyContrastMode(enabled) {
    document.body.classList.toggle("high-contrast", enabled);
    if (contrastToggleBtn) {
      contrastToggleBtn.setAttribute("aria-pressed", enabled ? "true" : "false");
      contrastToggleBtn.classList.toggle("is-active", enabled);
    }
  }
  try {
    applyContrastMode(window.localStorage.getItem("ds-high-contrast") === "1");
  } catch (_) {
    applyContrastMode(false);
  }
  if (contrastToggleBtn) {
    contrastToggleBtn.addEventListener("click", function () {
      const next = !document.body.classList.contains("high-contrast");
      applyContrastMode(next);
      try {
        window.localStorage.setItem("ds-high-contrast", next ? "1" : "0");
      } catch (_) {}
    });
  }

  // -------------------------------------------------------------------------
  // Story Deck, Slide Builder, Starter Templates, Presentation & Sharing
  // -------------------------------------------------------------------------
  const addSlideBtn = document.getElementById("add-slide-btn");
  const deckTitleInput = document.getElementById("story-deck-title");
  const deckMetaEl = document.getElementById("story-deck-meta");
  const deckSaveBtn = document.getElementById("deck-save-btn");
  const deckPresentBtn = document.getElementById("deck-present-btn");
  const deckShareBtn = document.getElementById("deck-share-btn");
  const openShareModalBtn = document.getElementById("open-share-modal-btn");
  const deckStatusMsg = document.getElementById("deck-status-msg");
  const savedStoriesBar = document.getElementById("saved-stories-bar");
  const savedStoriesList = document.getElementById("saved-stories-list");
  const slidesEmptyEl = document.getElementById("story-slides-empty");
  const slidesGridEl = document.getElementById("story-slides-grid");
  const templateButtons = document.querySelectorAll("[data-story-template]");

  const shareModal = document.getElementById("share-story-modal");
  const shareSubtitleInput = document.getElementById("share-story-subtitle");
  const publishStoryBtn = document.getElementById("publish-story-btn");
  const shareStatusText = document.getElementById("share-status-text");
  const shareOutputArea = document.getElementById("share-output-area");
  const shareUrlInput = document.getElementById("share-url-input");
  const shareOpenLink = document.getElementById("share-open-link");
  const copyShareUrlBtn = document.getElementById("copy-share-url-btn");
  const shareEmbedInput = document.getElementById("share-embed-input");
  const copyEmbedCodeBtn = document.getElementById("copy-embed-code-btn");

  const presentModal = document.getElementById("present-story-modal");
  const presentStoryName = document.getElementById("present-story-name");
  const presentProgress = document.getElementById("present-progress");
  const presentPrevBtn = document.getElementById("present-prev-btn");
  const presentNextBtn = document.getElementById("present-next-btn");
  const presentSlideTitle = document.getElementById("present-slide-title");
  const presentSlideSubtitle = document.getElementById("present-slide-subtitle");
  const presentChartLoading = document.getElementById("present-chart-loading");
  const presentPlotlyEl = document.getElementById("present-plotly-chart");
  const presentHeadline = document.getElementById("present-headline");
  const presentSignal = document.getElementById("present-signal");
  const presentTension = document.getElementById("present-tension");
  const presentAction = document.getElementById("present-action");
  const presentNoteBox = document.getElementById("present-note-box");
  const presentNoteText = document.getElementById("present-note-text");

  const storyState = {
    storyId: null,
    subtitle: "",
    slides: [],
    savedStories: [],
    dragIndex: null,
    presentIndex: 0,
    presentAbort: null,
  };

  function setDeckStatus(msg) {
    if (!deckStatusMsg) return;
    deckStatusMsg.textContent = msg;
    if (msg) {
      window.setTimeout(function () {
        if (deckStatusMsg.textContent === msg) {
          deckStatusMsg.textContent = "";
        }
      }, 3200);
    }
  }

  function cloneFilters(obj) {
    try {
      return JSON.parse(JSON.stringify(obj || {}));
    } catch (_) {
      return {};
    }
  }

  function applyFiltersFromSlide(filtersObj) {
    Object.keys(activeFilters).forEach(function (k) {
      delete activeFilters[k];
    });
    const nextFilters = cloneFilters(filtersObj);
    Object.keys(nextFilters).forEach(function (k) {
      activeFilters[k] = nextFilters[k];
    });

    numericalGroups.forEach(function (group) {
      const col = group.dataset.column;
      const minInput = group.querySelector('[data-role="min"]');
      const maxInput = group.querySelector('[data-role="max"]');
      const cond = activeFilters[col];
      if (cond && typeof cond === "object" && !Array.isArray(cond)) {
        minInput.value = cond.min !== undefined ? String(cond.min) : group.dataset.min;
        maxInput.value = cond.max !== undefined ? String(cond.max) : group.dataset.max;
        group.classList.add("is-active");
      } else {
        minInput.value = group.dataset.min;
        maxInput.value = group.dataset.max;
        group.classList.remove("is-active");
      }
      syncDualSliderVisual(group);
    });

    categoricalGroups.forEach(function (group) {
      const col = group.dataset.column;
      const countLabel = group.querySelector("[data-category-count]");
      const cond = Array.isArray(activeFilters[col]) ? new Set(activeFilters[col].map(String)) : null;
      group.querySelectorAll("[data-category-checkbox]").forEach(function (box) {
        box.checked = Boolean(cond && cond.has(box.value));
      });
      if (cond && cond.size > 0) {
        group.classList.add("is-active");
        if (countLabel) countLabel.textContent = `${cond.size} selected`;
      } else {
        group.classList.remove("is-active");
        if (countLabel) countLabel.textContent = "All";
      }
    });

    updateFilterSummaryUI();
  }

  function captureCurrentSlide() {
    const label = chartLabels[appliedChart.chart_type] || appliedChart.chart_type;
    const defaultTitle =
      appliedChart.chart_type === "histogram"
        ? `Distribution of ${appliedChart.x_axis}`
        : appliedChart.chart_type === "box"
          ? `Spread & Outliers in ${appliedChart.y_axis}`
          : `${appliedChart.y_axis} by ${appliedChart.x_axis}`;

    return {
      id: `slide_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
      title: defaultTitle,
      chart_type: appliedChart.chart_type,
      x_axis: appliedChart.x_axis,
      y_axis: appliedChart.y_axis,
      highlight_signal: highlightSignal,
      lens: activeStoryLens,
      detail_level: activeDetailLevel,
      filters: cloneFilters(activeFilters),
      annotations: getMatchingAnnotations(),
      headline: latestStorySnapshot.headline || `${label} view of ${defaultTitle}`,
      signal: latestStorySnapshot.signal || "",
      tension: latestStorySnapshot.tension || "",
      action: latestStorySnapshot.action || "",
      note: "",
    };
  }

  function loadSlideIntoStudio(slide) {
    if (!slide) return;
    appliedChart = {
      chart_type: slide.chart_type || "bar",
      x_axis: slide.x_axis || xAxisSelect.value,
      y_axis: slide.y_axis || yAxisSelect.value,
    };
    if (xAxisSelect && slide.x_axis) xAxisSelect.value = slide.x_axis;
    if (yAxisSelect && slide.y_axis) yAxisSelect.value = slide.y_axis;
    syncChartTypeUI(appliedChart.chart_type);
    updateChartHeader();

    highlightSignal = slide.highlight_signal !== false;
    if (highlightSignalBtn) {
      highlightSignalBtn.classList.toggle("is-active", highlightSignal);
      highlightSignalBtn.setAttribute("aria-pressed", highlightSignal ? "true" : "false");
    }

    if (slide.lens) {
      activeStoryLens = slide.lens;
      storyLensButtons.forEach(function (other) {
        const active = other.dataset.storyLens === activeStoryLens;
        other.classList.toggle("is-active", active);
        other.setAttribute("aria-pressed", active ? "true" : "false");
      });
    }

    if (slide.detail_level) {
      activeDetailLevel = slide.detail_level;
      detailLevelButtons.forEach(function (other) {
        const active = other.dataset.detailLevel === activeDetailLevel;
        other.classList.toggle("is-active", active);
        other.setAttribute("aria-pressed", active ? "true" : "false");
      });
      syncDetailLevelUI();
    }

    applyFiltersFromSlide(slide.filters || {});
    fetchChart();
    fetchTableData();
    const studioEl = document.getElementById("chart-viewport-section");
    if (studioEl) studioEl.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function renderStoryDeck() {
    if (!slidesGridEl || !slidesEmptyEl) return;
    const count = storyState.slides.length;

    if (deckMetaEl) {
      deckMetaEl.textContent =
        count === 0
          ? "0 slides · Capture charts above or apply a starter template to build a reusable story"
          : `${count} ${count === 1 ? "slide" : "slides"} · Drag cards to reorder, edit notes inline, or present full-screen`;
    }
    if (deckPresentBtn) {
      deckPresentBtn.disabled = count === 0;
    }

    slidesEmptyEl.hidden = count > 0;
    slidesGridEl.hidden = count === 0;
    slidesGridEl.textContent = "";

    const fragment = document.createDocumentFragment();
    storyState.slides.forEach(function (slide, idx) {
      const card = document.createElement("article");
      card.className = "slide-card";
      card.draggable = true;
      card.dataset.slideIndex = String(idx);

      card.addEventListener("dragstart", function () {
        storyState.dragIndex = idx;
        card.classList.add("is-dragging");
      });
      card.addEventListener("dragend", function () {
        storyState.dragIndex = null;
        card.classList.remove("is-dragging");
        slidesGridEl.querySelectorAll(".slide-card.is-dragover").forEach(function (el) {
          el.classList.remove("is-dragover");
        });
      });
      card.addEventListener("dragover", function (event) {
        event.preventDefault();
        if (storyState.dragIndex !== null && storyState.dragIndex !== idx) {
          card.classList.add("is-dragover");
        }
      });
      card.addEventListener("dragleave", function () {
        card.classList.remove("is-dragover");
      });
      card.addEventListener("drop", function (event) {
        event.preventDefault();
        card.classList.remove("is-dragover");
        if (storyState.dragIndex === null || storyState.dragIndex === idx) return;
        const moved = storyState.slides.splice(storyState.dragIndex, 1)[0];
        storyState.slides.splice(idx, 0, moved);
        renderStoryDeck();
        setDeckStatus("Slide order updated");
      });

      const head = document.createElement("div");
      head.className = "slide-card-head";

      const indexSpan = document.createElement("span");
      indexSpan.className = "slide-card-index tabular-num";
      indexSpan.textContent = `SLIDE ${String(idx + 1).padStart(2, "0")}`;

      const chartSpan = document.createElement("span");
      chartSpan.className = "slide-card-chart tabular-num";
      const filterLen = slide.filters ? Object.keys(slide.filters).length : 0;
      chartSpan.textContent = `${(chartLabels[slide.chart_type] || slide.chart_type)} · ${slide.x_axis} / ${slide.y_axis}${filterLen > 0 ? ` · ${filterLen}f` : ""}`;
      chartSpan.title = chartSpan.textContent;

      head.appendChild(indexSpan);
      head.appendChild(chartSpan);

      const titleInput = document.createElement("input");
      titleInput.type = "text";
      titleInput.className = "slide-title-input";
      titleInput.value = slide.title || `Slide ${idx + 1}`;
      titleInput.maxLength = 160;
      titleInput.setAttribute("aria-label", `Title for slide ${idx + 1}`);
      titleInput.addEventListener("input", function () {
        slide.title = titleInput.value;
      });

      const headlinePreview = document.createElement("p");
      headlinePreview.className = "slide-headline-preview";
      headlinePreview.textContent = slide.headline || `${slide.y_axis} by ${slide.x_axis}`;

      const noteInput = document.createElement("input");
      noteInput.type = "text";
      noteInput.className = "slide-note-input";
      noteInput.placeholder = "Add presenter note or stakeholder callout...";
      noteInput.value = slide.note || "";
      noteInput.maxLength = 600;
      noteInput.setAttribute("aria-label", `Presenter note for slide ${idx + 1}`);
      noteInput.addEventListener("input", function () {
        slide.note = noteInput.value;
      });

      const actions = document.createElement("div");
      actions.className = "slide-card-actions";

      const leftGroup = document.createElement("div");
      leftGroup.className = "slide-card-move";

      const loadBtn = document.createElement("button");
      loadBtn.type = "button";
      loadBtn.className = "slide-mini-btn";
      loadBtn.textContent = "Load";
      loadBtn.addEventListener("click", function () {
        loadSlideIntoStudio(slide);
      });

      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.className = "slide-mini-btn";
      upBtn.textContent = "←";
      upBtn.disabled = idx === 0;
      upBtn.setAttribute("aria-label", "Move slide earlier");
      upBtn.addEventListener("click", function () {
        if (idx <= 0) return;
        const item = storyState.slides.splice(idx, 1)[0];
        storyState.slides.splice(idx - 1, 0, item);
        renderStoryDeck();
      });

      const downBtn = document.createElement("button");
      downBtn.type = "button";
      downBtn.className = "slide-mini-btn";
      downBtn.textContent = "→";
      downBtn.disabled = idx >= count - 1;
      downBtn.setAttribute("aria-label", "Move slide later");
      downBtn.addEventListener("click", function () {
        if (idx >= count - 1) return;
        const item = storyState.slides.splice(idx, 1)[0];
        storyState.slides.splice(idx + 1, 0, item);
        renderStoryDeck();
      });

      leftGroup.appendChild(loadBtn);
      leftGroup.appendChild(upBtn);
      leftGroup.appendChild(downBtn);

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "slide-mini-btn is-danger";
      removeBtn.textContent = "Remove";
      removeBtn.addEventListener("click", function () {
        storyState.slides.splice(idx, 1);
        renderStoryDeck();
      });

      actions.appendChild(leftGroup);
      actions.appendChild(removeBtn);

      card.appendChild(head);
      card.appendChild(titleInput);
      card.appendChild(headlinePreview);
      card.appendChild(noteInput);
      card.appendChild(actions);
      fragment.appendChild(card);
    });

    slidesGridEl.appendChild(fragment);
  }

  function renderSavedStoriesBar() {
    if (!savedStoriesBar || !savedStoriesList) return;
    if (storyState.savedStories.length === 0) {
      savedStoriesBar.hidden = true;
      return;
    }
    savedStoriesBar.hidden = false;
    savedStoriesList.textContent = "";
    storyState.savedStories.forEach(function (st) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "saved-story-btn" + (st.story_id === storyState.storyId ? " is-active" : "");
      const slideCount = Array.isArray(st.slides) ? st.slides.length : 0;
      btn.textContent = `${st.title} (${slideCount})`;
      btn.addEventListener("click", function () {
        storyState.storyId = st.story_id;
        storyState.subtitle = st.subtitle || "";
        storyState.slides = Array.isArray(st.slides) ? st.slides.slice() : [];
        if (deckTitleInput) deckTitleInput.value = st.title || "";
        if (shareSubtitleInput) shareSubtitleInput.value = storyState.subtitle;
        renderStoryDeck();
        renderSavedStoriesBar();
        setDeckStatus(`Loaded "${st.title}"`);
      });
      savedStoriesList.appendChild(btn);
    });
  }

  async function loadSavedStories() {
    try {
      const res = await fetch(`/api/stories/?file_id=${encodeURIComponent(fileSession.file_id)}`);
      const data = await res.json().catch(function () {
        return {};
      });
      if (res.ok && Array.isArray(data.stories)) {
        storyState.savedStories = data.stories;
        renderSavedStoriesBar();
      }
    } catch (_) {
      // Ignore offline/initial fetch errors
    }
  }

  async function saveStoryToServer(autoCaptureIfEmpty) {
    if (storyState.slides.length === 0 && autoCaptureIfEmpty) {
      storyState.slides.push(captureCurrentSlide());
      renderStoryDeck();
    }
    if (storyState.slides.length === 0) {
      setDeckStatus("Add at least 1 slide before saving.");
      return null;
    }

    const title = (deckTitleInput && deckTitleInput.value.trim()) || `${fileSession.original_name} — Data Story`;
    const subtitle = (shareSubtitleInput && shareSubtitleInput.value.trim()) || storyState.subtitle || "";
    storyState.subtitle = subtitle;

    const res = await fetch("/api/stories/", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrfToken(),
      },
      body: JSON.stringify({
        story_id: storyState.storyId,
        file_id: fileSession.file_id,
        filename: fileSession.filename,
        original_name: fileSession.original_name,
        title: title,
        subtitle: subtitle,
        slides: storyState.slides,
      }),
    });

    const data = await res.json().catch(function () {
      return {};
    });
    if (!res.ok || !data.story) {
      throw new Error(data.error || "Could not save story.");
    }

    storyState.storyId = data.story.story_id;
    await loadSavedStories();
    return data.story;
  }

  if (addSlideBtn) {
    addSlideBtn.addEventListener("click", function () {
      const slide = captureCurrentSlide();
      storyState.slides.push(slide);
      renderStoryDeck();
      setDeckStatus(`Added Slide ${storyState.slides.length}`);
      const deckEl = document.getElementById("story-deck-section");
      if (deckEl) deckEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  }

  if (deckSaveBtn) {
    deckSaveBtn.addEventListener("click", async function () {
      deckSaveBtn.disabled = true;
      try {
        await saveStoryToServer(true);
        setDeckStatus("Story saved to workspace");
      } catch (err) {
        setDeckStatus(err instanceof Error ? err.message : "Save failed");
      } finally {
        deckSaveBtn.disabled = false;
      }
    });
  }

  // Prebuilt Starter Story Templates
  function buildTemplateSlides(templateKey) {
    const allCols = Array.isArray(metadata.columns) ? metadata.columns : [];
    const numCols = allNumericColumns.length > 0 ? allNumericColumns : allCols.slice(0, 2);
    const catCols = Array.isArray(metadata.categorical_columns) && metadata.categorical_columns.length > 0
      ? metadata.categorical_columns
      : allCols.filter(function (c) { return !numericalColumns.has(c); });

    const cat1 = catCols[0] || allCols[0] || "";
    const cat2 = catCols[1] || cat1;
    const num1 = numCols[0] || allCols[1] || allCols[0] || "";
    const num2 = numCols[1] || num1;

    if (templateKey === "distribution_review") {
      return [
        {
          id: `tpl_1_${Date.now()}`,
          title: `Frequency Spread of ${num1}`,
          chart_type: "histogram",
          x_axis: num1,
          y_axis: num1,
          highlight_signal: true,
          lens: "analyst",
          filters: {},
          headline: `Baseline distribution and central tendency for ${num1}.`,
          signal: `Inspect where most records cluster across ${num1} relative to the dashed mean benchmark.`,
          tension: "Compare the tail spread to spot skew or bimodal subgroups before setting KPI targets.",
          action: "Use sidebar sliders to isolate upper-tail performers and check what differentiates them.",
          note: "Template: Distribution Deep-Dive — Slide 1 (Setup)",
        },
        {
          id: `tpl_2_${Date.now()}`,
          title: `Outlier & Quartile Check: ${num1}`,
          chart_type: "box",
          x_axis: cat1,
          y_axis: num1,
          highlight_signal: true,
          lens: "analyst",
          filters: {},
          headline: `Interquartile range and statistical outliers in ${num1}.`,
          signal: `Median and IQR define the typical operating band for ${num1}.`,
          tension: "Points outside 1.5× IQR indicate standout exceptions or data-quality anomalies.",
          action: "Audit extreme records in the filtered data table to verify whether they are repeatable wins or noise.",
          note: "Template: Distribution Deep-Dive — Slide 2 (Tension)",
        },
        {
          id: `tpl_3_${Date.now()}`,
          title: `Relationship: ${num1} vs ${num2}`,
          chart_type: "scatter",
          x_axis: num1,
          y_axis: num2,
          highlight_signal: true,
          lens: "analyst",
          filters: {},
          headline: `Evaluating pairwise correlation between ${num1} and ${num2}.`,
          signal: `Tests whether shifts in ${num1} reliably move ${num2} across filtered rows.`,
          tension: "High-leverage outliers can mask weak underlying relationships.",
          action: "Segment by category filters to confirm if correlation holds consistently across groups.",
          note: "Template: Distribution Deep-Dive — Slide 3 (Resolution)",
        },
      ];
    }

    if (templateKey === "driver_mix") {
      return [
        {
          id: `tpl_1_${Date.now()}`,
          title: `Share Mix: ${num1} by ${cat1}`,
          chart_type: "pie",
          x_axis: cat1,
          y_axis: num1,
          highlight_signal: true,
          lens: "executive",
          filters: {},
          headline: `How ${num1} concentrates across ${cat1} segments.`,
          signal: `Highlights the dominant ${cat1} slice driving the largest share of ${num1}.`,
          tension: "High top-3 concentration signals dependency risk if the leading segment slows.",
          action: "Align budget and coverage tiers with segment share while nurturing mid-tier growth.",
          note: "Template: Drivers & Share Mix — Slide 1",
        },
        {
          id: `tpl_2_${Date.now()}`,
          title: `Ranked Comparison by ${cat2}`,
          chart_type: "bar",
          x_axis: cat2,
          y_axis: num1,
          highlight_signal: true,
          lens: "operations",
          filters: {},
          headline: `Exact gap between top-performing and trailing ${cat2} groups.`,
          signal: `Amber highlight pinpoints the single strongest ${cat2} driver of ${num1}.`,
          tension: "Wide leader-to-laggard spread reveals operational execution gaps.",
          action: "Replicate best practices from the leading group across underperforming segments.",
          note: "Template: Drivers & Share Mix — Slide 2",
        },
        {
          id: `tpl_3_${Date.now()}`,
          title: `Cumulative Momentum (${num2})`,
          chart_type: "area",
          x_axis: cat1,
          y_axis: num2,
          highlight_signal: true,
          lens: "executive",
          filters: {},
          headline: `Overall trajectory of ${num2} across ${cat1}.`,
          signal: `Peak and trough callouts spotlight inflection points along ${cat1}.`,
          tension: "Sudden dips pinpoint where volume or conversion stalled.",
          action: "Lock in capacity for peak levels and assign owners to address the trough.",
          note: "Template: Drivers & Share Mix — Slide 3",
        },
      ];
    }

    // Default: Executive Brief
    return [
      {
        id: `tpl_1_${Date.now()}`,
        title: `Executive Overview: ${num1} by ${cat1}`,
        chart_type: "bar",
        x_axis: cat1,
        y_axis: num1,
        highlight_signal: true,
        lens: "executive",
        filters: {},
        headline: `Top drivers of ${num1} across ${cat1}.`,
        signal: `Spotlights the leading ${cat1} driver and top-3 concentration in ${num1}.`,
        tension: "Reveals spread and outlier gaps between top and bottom performers.",
        action: "Focus executive investment on high-yield leaders and review trailing segments.",
        note: "Template: Executive Brief — Slide 1 (Setup)",
      },
      {
        id: `tpl_2_${Date.now()}`,
        title: `Trend & Inflections: ${num2} across ${cat1}`,
        chart_type: "line",
        x_axis: cat1,
        y_axis: num2,
        highlight_signal: true,
        lens: "executive",
        filters: {},
        headline: `Directional movement and peak signals in ${num2}.`,
        signal: `Tracks net direction and flags peak performance across ${cat1}.`,
        tension: "Highlights peak-to-trough volatility requiring leadership attention.",
        action: "Protect momentum from the peak window and establish recovery milestones.",
        note: "Template: Executive Brief — Slide 2 (Tension)",
      },
      {
        id: `tpl_3_${Date.now()}`,
        title: `Portfolio Concentration: ${num1} Share`,
        chart_type: "pie",
        x_axis: cat2,
        y_axis: num1,
        highlight_signal: true,
        lens: "executive",
        filters: {},
        headline: `Share breakdown of ${num1} across ${cat2}.`,
        signal: `Pulls out the primary contributor so stakeholders grasp mix immediately.`,
        tension: "Evaluates concentration risk versus long-tail fragmentation.",
        action: "Confirm resource allocation and next-quarter priorities based on share mix.",
        note: "Template: Executive Brief — Slide 3 (Resolution)",
      },
    ];
  }

  templateButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      const key = btn.dataset.storyTemplate || "executive_brief";
      storyState.slides = buildTemplateSlides(key);
      storyState.storyId = null;
      if (deckTitleInput) {
        const names = {
          executive_brief: "Executive Brief",
          distribution_review: "Distribution Deep-Dive",
          driver_mix: "Drivers & Share Mix",
        };
        deckTitleInput.value = `${fileSession.original_name} — ${names[key] || "Data Story"}`;
      }
      renderStoryDeck();
      setDeckStatus("Applied 3-slide starter template");
      if (storyState.slides.length > 0) {
        loadSlideIntoStudio(storyState.slides[0]);
      }
    });
  });

  // Modals (Share & Embed + Presentation Mode)
  function openModal(modalEl) {
    if (!modalEl) return;
    modalEl.hidden = false;
    document.body.style.overflow = "hidden";
  }

  function closeModal(modalEl) {
    if (!modalEl) return;
    modalEl.hidden = true;
    document.body.style.overflow = "";
  }

  document.querySelectorAll("[data-close-modal]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const target = document.getElementById(btn.dataset.closeModal || "");
      closeModal(target);
    });
  });

  [shareModal, presentModal].forEach(function (modalEl) {
    if (!modalEl) return;
    modalEl.addEventListener("click", function (event) {
      if (event.target === modalEl) {
        closeModal(modalEl);
      }
    });
  });

  function populateShareFields(story) {
    if (!story || !story.story_id) return;
    const origin = window.location.origin;
    const storyUrl = `${origin}/story/${encodeURIComponent(story.story_id)}/`;
    const embedUrl = `${origin}/embed/${encodeURIComponent(story.story_id)}/`;
    const safeTitle = (story.title || "Data Story").replace(/"/g, "&quot;");
    const embedSnippet = `<iframe src="${embedUrl}" title="${safeTitle}" width="100%" height="680" style="border:1px solid #e2e8f0;border-radius:12px;" loading="lazy"></iframe>`;

    if (shareUrlInput) shareUrlInput.value = storyUrl;
    if (shareOpenLink) shareOpenLink.href = storyUrl;
    if (shareEmbedInput) shareEmbedInput.value = embedSnippet;
    if (shareOutputArea) shareOutputArea.hidden = false;
  }

  async function openShareDialog() {
    if (shareStatusText) shareStatusText.textContent = "";
    openModal(shareModal);
    if (storyState.storyId) {
      const existing = storyState.savedStories.find(function (s) {
        return s.story_id === storyState.storyId;
      });
      if (existing) populateShareFields(existing);
    }
  }

  if (openShareModalBtn) openShareModalBtn.addEventListener("click", openShareDialog);
  if (deckShareBtn) deckShareBtn.addEventListener("click", openShareDialog);

  if (publishStoryBtn) {
    publishStoryBtn.addEventListener("click", async function () {
      publishStoryBtn.disabled = true;
      if (shareStatusText) shareStatusText.textContent = "Publishing snapshot...";
      try {
        const saved = await saveStoryToServer(true);
        if (saved) {
          populateShareFields(saved);
          if (shareStatusText) shareStatusText.textContent = "Snapshot live and ready to share.";
        }
      } catch (err) {
        if (shareStatusText) {
          shareStatusText.textContent = err instanceof Error ? err.message : "Failed to publish story.";
        }
      } finally {
        publishStoryBtn.disabled = false;
      }
    });
  }

  if (copyShareUrlBtn && shareUrlInput) {
    copyShareUrlBtn.addEventListener("click", function () {
      copyTextToClipboard(shareUrlInput.value, function () {
        copyShareUrlBtn.textContent = "Copied";
        window.setTimeout(function () {
          copyShareUrlBtn.textContent = "Copy Link";
        }, 1600);
      });
    });
  }

  if (copyEmbedCodeBtn && shareEmbedInput) {
    copyEmbedCodeBtn.addEventListener("click", function () {
      copyTextToClipboard(shareEmbedInput.value, function () {
        copyEmbedCodeBtn.textContent = "Copied";
        window.setTimeout(function () {
          copyEmbedCodeBtn.textContent = "Copy Embed";
        }, 1600);
      });
    });
  }

  // Presentation Mode Renderer
  async function renderPresentSlide(index) {
    if (storyState.slides.length === 0) return;
    storyState.presentIndex = Math.max(0, Math.min(storyState.slides.length - 1, index));
    const slide = storyState.slides[storyState.presentIndex];

    if (presentStoryName) {
      presentStoryName.textContent = (deckTitleInput && deckTitleInput.value.trim()) || "Data Story";
    }
    if (presentProgress) {
      presentProgress.textContent = `Slide ${storyState.presentIndex + 1} of ${storyState.slides.length}`;
    }
    if (presentPrevBtn) presentPrevBtn.disabled = storyState.presentIndex === 0;
    if (presentNextBtn) presentNextBtn.disabled = storyState.presentIndex >= storyState.slides.length - 1;

    if (presentSlideTitle) presentSlideTitle.textContent = slide.title || `Slide ${storyState.presentIndex + 1}`;
    if (presentSlideSubtitle) {
      const filterCount = slide.filters ? Object.keys(slide.filters).length : 0;
      presentSlideSubtitle.textContent = `${(chartLabels[slide.chart_type] || slide.chart_type)} Chart · ${slide.y_axis} by ${slide.x_axis}${filterCount > 0 ? ` · ${filterCount} filter${filterCount === 1 ? "" : "s"}` : ""}`;
    }
    if (presentHeadline) presentHeadline.textContent = slide.headline || "";
    if (presentSignal) presentSignal.textContent = slide.signal || "";
    if (presentTension) presentTension.textContent = slide.tension || "";
    if (presentAction) presentAction.textContent = slide.action || "";
    if (presentNoteBox && presentNoteText) {
      if (slide.note) {
        presentNoteText.textContent = slide.note;
        presentNoteBox.hidden = false;
      } else {
        presentNoteBox.hidden = true;
      }
    }

    if (storyState.presentAbort) storyState.presentAbort.abort();
    storyState.presentAbort = new AbortController();
    if (presentChartLoading) presentChartLoading.hidden = false;
    if (presentPlotlyEl) presentPlotlyEl.hidden = true;

    try {
      const res = await fetch("/api/chart/generate/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        signal: storyState.presentAbort.signal,
        body: JSON.stringify({
          file_id: fileSession.file_id,
          filename: fileSession.filename,
          chart_type: slide.chart_type || "bar",
          x_axis: slide.x_axis,
          y_axis: slide.y_axis,
          filters: slide.filters || {},
        }),
      });
      const payload = await res.json().catch(function () { return {}; });
      if (res.ok && payload.chart_data && typeof window.Plotly !== "undefined") {
        const rawLayout = payload.chart_data.layout || {};
        const traces = payload.chart_data.data || [];
        const slideAnns = buildPlotlyUserAnnotations(traces, slide.annotations || []);
        const layout = Object.assign({}, rawLayout, {
          autosize: true,
          height: 380,
          title: { text: "" },
          annotations: (Array.isArray(rawLayout.annotations) ? rawLayout.annotations : []).concat(slideAnns),
          paper_bgcolor: "#FFFFFF",
          plot_bgcolor: "#FFFFFF",
          font: { family: "DM Sans, -apple-system, sans-serif", color: "#0F172A", size: 13 },
          margin: { l: 56, r: 24, t: 32, b: 52 },
        });
        if (presentChartLoading) presentChartLoading.hidden = true;
        if (presentPlotlyEl) presentPlotlyEl.hidden = false;
        await window.Plotly.react(presentPlotlyEl, traces, layout, {
          responsive: true,
          displaylogo: false,
        });
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (presentChartLoading) presentChartLoading.hidden = true;
    }
  }

  if (deckPresentBtn) {
    deckPresentBtn.addEventListener("click", function () {
      if (storyState.slides.length === 0) return;
      openModal(presentModal);
      renderPresentSlide(0);
    });
  }
  if (presentPrevBtn) {
    presentPrevBtn.addEventListener("click", function () {
      renderPresentSlide(storyState.presentIndex - 1);
    });
  }
  if (presentNextBtn) {
    presentNextBtn.addEventListener("click", function () {
      renderPresentSlide(storyState.presentIndex + 1);
    });
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      if (presentModal && !presentModal.hidden) closeModal(presentModal);
      if (shareModal && !shareModal.hidden) closeModal(shareModal);
    } else if (presentModal && !presentModal.hidden) {
      if (event.key === "ArrowRight") renderPresentSlide(storyState.presentIndex + 1);
      else if (event.key === "ArrowLeft") renderPresentSlide(storyState.presentIndex - 1);
    }
  });

  // -------------------------------------------------------------------------
  // Storytelling Toolkit (AI Analyst, Prep, Ethics, Glossary/Notes, Governance, Impact)
  // -------------------------------------------------------------------------
  const contextTabs = document.querySelectorAll("[data-context-tab]");
  const contextPanels = document.querySelectorAll("[data-context-panel]");
  const collabSubtabs = document.querySelectorAll("[data-collab-subtab]");
  const collabPanels = document.querySelectorAll("[data-collab-panel]");
  const toolkitRoleSubtitle = document.getElementById("toolkit-role-subtitle");

  // AI Analyst DOM
  const aiInsightsBtn = document.getElementById("ai-insights-btn");
  const aiSummaryBtn = document.getElementById("ai-summary-btn");
  const aiAudienceReadout = document.getElementById("ai-audience-readout");
  const aiQaForm = document.getElementById("ai-qa-form");
  const aiQuestionInput = document.getElementById("ai-question-input");
  const aiAskBtn = document.getElementById("ai-ask-btn");
  const aiSuggestionsEl = document.getElementById("ai-suggestions");
  const aiLoadingEl = document.getElementById("ai-loading");
  const aiErrorBox = document.getElementById("ai-error-box");
  const aiErrorText = document.getElementById("ai-error-text");
  const aiResponseBox = document.getElementById("ai-response-box");
  const aiResponseMeta = document.getElementById("ai-response-meta");
  const aiResponseText = document.getElementById("ai-response-text");
  const aiCopyBtn = document.getElementById("ai-copy-btn");
  const aiSaveNoteBtn = document.getElementById("ai-save-note-btn");
  let latestAiAnswer = "";

  // Data Prep & Live Refresh DOM
  const prepForm = document.getElementById("prep-form");
  const prepDedupInput = document.getElementById("prep-dedup");
  const prepTrimInput = document.getElementById("prep-trim");
  const prepMissingSelect = document.getElementById("prep-missing-strategy");
  const prepSaveBtn = document.getElementById("prep-save-btn");
  const prepStatusMsg = document.getElementById("prep-status-msg");
  const prepImpactBar = document.getElementById("prep-impact-bar");
  const refreshSourceSummary = document.getElementById("refresh-source-summary");
  const refreshSourceType = document.getElementById("refresh-source-type");
  const refreshLastSynced = document.getElementById("refresh-last-synced");
  const refreshCountVal = document.getElementById("refresh-count-val");
  const liveRefreshBtn = document.getElementById("live-refresh-btn");
  const refreshStatusMsg = document.getElementById("refresh-status-msg");

  // Ethics & Checks DOM
  const ethicsKpiStrip = document.getElementById("ethics-kpi-strip");
  const ethicsWarningsList = document.getElementById("ethics-warnings-list");
  const ethicsNotesForm = document.getElementById("ethics-notes-form");
  const ethicsSourceInput = document.getElementById("ethics-source-input");
  const ethicsPeriodInput = document.getElementById("ethics-period-input");
  const ethicsLimitationsInput = document.getElementById("ethics-limitations-input");
  const ethicsBiasInput = document.getElementById("ethics-bias-input");
  const ethicsSaveBtn = document.getElementById("ethics-save-btn");
  const ethicsStatusMsg = document.getElementById("ethics-status-msg");

  // Glossary & Team Notes DOM
  const glossaryForm = document.getElementById("glossary-form");
  const glossaryColSelect = document.getElementById("glossary-column-select");
  const glossaryDefInput = document.getElementById("glossary-definition-input");
  const glossaryFormulaInput = document.getElementById("glossary-formula-input");
  const glossarySaveBtn = document.getElementById("glossary-save-btn");
  const glossaryListEl = document.getElementById("glossary-list");

  const commentForm = document.getElementById("comment-form");
  const commentAuthorInput = document.getElementById("comment-author-input");
  const commentTagSelect = document.getElementById("comment-tag-select");
  const commentTextInput = document.getElementById("comment-text-input");
  const commentSubmitBtn = document.getElementById("comment-submit-btn");
  const commentsEmptyEl = document.getElementById("comments-empty");
  const commentsListEl = document.getElementById("comments-list");
  const notesCountBadge = document.getElementById("notes-count-badge");
  const copySlackBtn = document.getElementById("copy-slack-btn");
  const copySlackLabel = document.getElementById("copy-slack-label");
  const copyTeamsBtn = document.getElementById("copy-teams-btn");
  const copyTeamsLabel = document.getElementById("copy-teams-label");
  const shareEmailLink = document.getElementById("share-email-link");

  // Governance DOM
  const govRoleForm = document.getElementById("governance-role-form");
  const govRoleNotice = document.getElementById("gov-role-notice");
  const govActorInput = document.getElementById("gov-actor-input");
  const govRoleSelect = document.getElementById("gov-role-select");
  const govPasscodeWrap = document.getElementById("gov-passcode-wrap");
  const govPasscodeInput = document.getElementById("gov-passcode-input");
  const govStatusMsg = document.getElementById("gov-status-msg");
  const lineageTrailEl = document.getElementById("lineage-trail");
  const auditLogListEl = document.getElementById("audit-log-list");
  const exportAuditBtn = document.getElementById("export-audit-btn");

  // Impact & Outcomes DOM
  const impactKpiStrip = document.getElementById("impact-kpi-strip");
  const impactStoriesList = document.getElementById("impact-stories-list");
  const impactFeedbackList = document.getElementById("impact-feedback-list");
  const outcomeForm = document.getElementById("outcome-form");
  const outcomeTitleInput = document.getElementById("outcome-title-input");
  const outcomeOwnerInput = document.getElementById("outcome-owner-input");
  const outcomeMetricInput = document.getElementById("outcome-metric-input");
  const outcomeStatusSelect = document.getElementById("outcome-status-select");
  const outcomeResultInput = document.getElementById("outcome-result-input");
  const outcomeSubmitBtn = document.getElementById("outcome-submit-btn");
  const outcomesListEl = document.getElementById("outcomes-list");

  const workspaceState = {
    glossary: {},
    comments: [],
    annotations: [],
    prep: { deduplicate: false, trim_whitespace: false, missing_strategy: "keep" },
    ethics_notes: { source_citation: "", collection_period: "", limitations: "", bias_notes: "" },
    lineage: {},
    audit_log: [],
    outcomes: [],
    impact: null,
    governance: { role: "admin", actor: "Workspace Owner", can_edit: true, passcode_required: false },
  };

  function canEditWorkspace() {
    return !(workspaceState.governance && workspaceState.governance.can_edit === false);
  }

  function showInlineStatus(el, msg) {
    if (!el) return;
    el.textContent = msg;
    if (msg) {
      window.setTimeout(function () {
        if (el.textContent === msg) el.textContent = "";
      }, 3600);
    }
  }

  function updateAiAudienceReadout() {
    if (!aiAudienceReadout) return;
    const lensTitle = activeStoryLens.charAt(0).toUpperCase() + activeStoryLens.slice(1);
    const detailTitle = activeDetailLevel.charAt(0).toUpperCase() + activeDetailLevel.slice(1);
    aiAudienceReadout.textContent = `Tailored for ${lensTitle} · ${detailTitle} detail`;
  }

  function updateEmailShareHref() {
    if (!shareEmailLink) return;
    const title = (deckTitleInput && deckTitleInput.value.trim()) || `${fileSession.original_name} — Data Story`;
    const url = storyState.storyId
      ? `${window.location.origin}/story/${encodeURIComponent(storyState.storyId)}/`
      : window.location.href;
    const body = [
      latestStorySnapshot.headline ? `Takeaway: ${latestStorySnapshot.headline}` : "",
      latestStorySnapshot.action ? `Next Action: ${latestStorySnapshot.action}` : "",
      `Interactive Story: ${url}`,
    ]
      .filter(Boolean)
      .join("\n\n");
    shareEmailLink.href = `mailto:?subject=${encodeURIComponent(title)}&body=${encodeURIComponent(body)}`;
  }

  // Toolkit primary tabs
  contextTabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      const target = tab.dataset.contextTab;
      contextTabs.forEach(function (other) {
        const active = other.dataset.contextTab === target;
        other.classList.toggle("is-active", active);
        other.setAttribute("aria-selected", active ? "true" : "false");
      });
      contextPanels.forEach(function (panel) {
        panel.hidden = panel.dataset.contextPanel !== target;
      });
      if (target === "impact" || target === "governance") {
        loadWorkspaceContext();
      }
    });
  });

  // Glossary / Team Notes subtabs
  collabSubtabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      const target = tab.dataset.collabSubtab;
      collabSubtabs.forEach(function (other) {
        const active = other.dataset.collabSubtab === target;
        other.classList.toggle("is-active", active);
        other.setAttribute("aria-selected", active ? "true" : "false");
      });
      collabPanels.forEach(function (panel) {
        panel.hidden = panel.dataset.collabPanel !== target;
      });
    });
  });

  // -------------------------------------------------------------------------
  // AI Analyst (Server-side Gemini via /api/ai/ask/)
  // -------------------------------------------------------------------------
  function renderAiSuggestions() {
    if (!aiSuggestionsEl) return;
    aiSuggestionsEl.textContent = "";
    const yCol = appliedChart.y_axis || allNumericColumns[0] || "key metrics";
    const xCol = appliedChart.x_axis || (metadata.columns && metadata.columns[0]) || "segments";
    const prompts = [
      `What is the biggest driver of ${yCol} across ${xCol}?`,
      `Are there any anomalies, risks, or data quality caveats I should disclose?`,
      `What 2 concrete actions should leadership take based on this filtered slice?`,
    ];
    prompts.forEach(function (promptText) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ai-suggestion-btn";
      btn.textContent = promptText;
      btn.addEventListener("click", function () {
        if (aiQuestionInput) aiQuestionInput.value = promptText;
        runAiAnalyst("qa", promptText);
      });
      aiSuggestionsEl.appendChild(btn);
    });
  }

  async function runAiAnalyst(mode, questionText) {
    if (aiErrorBox) aiErrorBox.hidden = true;
    if (aiLoadingEl) aiLoadingEl.hidden = false;
    if (aiInsightsBtn) aiInsightsBtn.disabled = true;
    if (aiSummaryBtn) aiSummaryBtn.disabled = true;
    if (aiAskBtn) aiAskBtn.disabled = true;

    try {
      const res = await fetch("/api/ai/ask/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify({
          file_id: fileSession.file_id,
          filename: fileSession.filename,
          filters: activeFilters,
          mode: mode,
          question: questionText || "",
          audience: activeStoryLens,
          detail_level: activeDetailLevel,
          active_chart: appliedChart,
        }),
      });
      const data = await res.json().catch(function () {
        return {};
      });
      if (!res.ok || !data.answer) {
        throw new Error(data.error || "AI Analyst request failed.");
      }
      latestAiAnswer = data.answer;
      if (aiResponseMeta) {
        const modeLabel = mode === "insights" ? "Auto-Insights" : mode === "summary" ? "Story Summary" : "Q&A";
        aiResponseMeta.textContent = `${modeLabel} · ${data.model || "Gemini"} · ${activeStoryLens} / ${activeDetailLevel}`;
      }
      if (aiResponseText) aiResponseText.textContent = data.answer;
      if (aiResponseBox) aiResponseBox.hidden = false;
    } catch (err) {
      if (aiResponseBox) aiResponseBox.hidden = true;
      if (aiErrorText) {
        aiErrorText.textContent = err instanceof Error ? err.message : "Could not reach AI Analyst.";
      }
      if (aiErrorBox) aiErrorBox.hidden = false;
    } finally {
      if (aiLoadingEl) aiLoadingEl.hidden = true;
      if (aiInsightsBtn) aiInsightsBtn.disabled = false;
      if (aiSummaryBtn) aiSummaryBtn.disabled = false;
      if (aiAskBtn) aiAskBtn.disabled = false;
    }
  }

  if (aiInsightsBtn) {
    aiInsightsBtn.addEventListener("click", function () {
      runAiAnalyst("insights", "");
    });
  }
  if (aiSummaryBtn) {
    aiSummaryBtn.addEventListener("click", function () {
      runAiAnalyst("summary", "");
    });
  }
  if (aiQaForm) {
    aiQaForm.addEventListener("submit", function (event) {
      event.preventDefault();
      const q = aiQuestionInput ? aiQuestionInput.value.trim() : "";
      if (!q) return;
      runAiAnalyst("qa", q);
    });
  }
  if (aiCopyBtn) {
    aiCopyBtn.addEventListener("click", function () {
      copyTextToClipboard(latestAiAnswer, function () {
        aiCopyBtn.textContent = "Copied";
        window.setTimeout(function () {
          aiCopyBtn.textContent = "Copy";
        }, 1600);
      });
    });
  }
  if (aiSaveNoteBtn) {
    aiSaveNoteBtn.addEventListener("click", async function () {
      if (!latestAiAnswer) return;
      try {
        const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/comments/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            action: "add",
            author: (workspaceState.governance && workspaceState.governance.actor) || "AI Analyst",
            tag: "Insight",
            text: latestAiAnswer.slice(0, 980),
            context_label: `AI ${activeStoryLens}`,
          }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (res.ok) {
          hydrateWorkspaceData(data);
          aiSaveNoteBtn.textContent = "Saved to Notes";
          window.setTimeout(function () {
            aiSaveNoteBtn.textContent = "Save as Team Note";
          }, 1800);
        } else {
          setDeckStatus(data.error || "Could not save note.");
        }
      } catch (_) {}
    });
  }

  // -------------------------------------------------------------------------
  // Data Prep & Live Refresh
  // -------------------------------------------------------------------------
  function renderPrepControls() {
    const prep = workspaceState.prep || {};
    if (prepDedupInput) prepDedupInput.checked = Boolean(prep.deduplicate);
    if (prepTrimInput) prepTrimInput.checked = Boolean(prep.trim_whitespace);
    if (prepMissingSelect) prepMissingSelect.value = prep.missing_strategy || "keep";

    const lin = workspaceState.lineage || {};
    const typeLabels = {
      live_url: "Live Public URL / Sheet",
      sample: "Built-in Sample",
      upload: "Uploaded Datasheet",
    };
    if (refreshSourceType) {
      refreshSourceType.textContent = typeLabels[lin.source_type] || lin.source_type || "Upload";
    }
    if (refreshLastSynced) {
      const ts = lin.last_refreshed_at || lin.ingested_at || "";
      refreshLastSynced.textContent = ts ? ts.replace("T", " ").slice(0, 16) + " UTC" : "Initial load";
    }
    if (refreshCountVal) {
      refreshCountVal.textContent = formatInt(lin.refresh_count || 0);
    }
    if (refreshSourceSummary) {
      refreshSourceSummary.textContent = lin.source_url
        ? `Connected live source: ${lin.source_url}`
        : `Active file: ${lin.original_name || fileSession.original_name}. Re-syncs cached data and cleaning rules.`;
    }
  }

  function renderPrepImpactBar() {
    if (!prepImpactBar) return;
    if (!latestPrepStats || !latestPrepStats.active) {
      prepImpactBar.textContent = "No active cleaning transforms — using original rows.";
      return;
    }
    prepImpactBar.textContent =
      `Active Prep: ${formatInt(latestPrepStats.original_rows)} → ${formatInt(latestPrepStats.prepared_rows)} rows · ` +
      `${formatInt(latestPrepStats.duplicates_removed)} duplicates removed · ` +
      `${formatInt(latestPrepStats.rows_dropped_missing)} blank rows dropped · ` +
      `${formatInt(latestPrepStats.cells_imputed)} cells imputed · ` +
      `${formatInt(latestPrepStats.cells_trimmed)} cells trimmed.`;
  }

  if (prepForm) {
    prepForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (prepSaveBtn) prepSaveBtn.disabled = true;
      try {
        const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/prep/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            deduplicate: Boolean(prepDedupInput && prepDedupInput.checked),
            trim_whitespace: Boolean(prepTrimInput && prepTrimInput.checked),
            missing_strategy: (prepMissingSelect && prepMissingSelect.value) || "keep",
          }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (!res.ok) {
          throw new Error(data.error || "Could not update prep rules.");
        }
        hydrateWorkspaceData(data);
        showInlineStatus(prepStatusMsg, "Prep rules applied — refreshing charts and table");
        fetchChart();
        fetchTableData();
      } catch (err) {
        showInlineStatus(prepStatusMsg, err instanceof Error ? err.message : "Failed to save prep rules.");
      } finally {
        if (prepSaveBtn) prepSaveBtn.disabled = !canEditWorkspace();
      }
    });
  }

  if (liveRefreshBtn) {
    liveRefreshBtn.addEventListener("click", async function () {
      liveRefreshBtn.disabled = true;
      showInlineStatus(refreshStatusMsg, "Refreshing dataset...");
      try {
        const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/refresh/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({ filename: fileSession.filename }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (!res.ok) {
          throw new Error(data.error || "Refresh failed.");
        }
        if (data.workspace) hydrateWorkspaceData(data.workspace);
        showInlineStatus(
          refreshStatusMsg,
          data.mode === "live_url"
            ? "Live remote CSV re-fetched and synced."
            : "Dataset cache and prep pipeline re-synced."
        );
        fetchChart();
        fetchTableData();
      } catch (err) {
        showInlineStatus(refreshStatusMsg, err instanceof Error ? err.message : "Refresh failed.");
      } finally {
        liveRefreshBtn.disabled = !canEditWorkspace();
      }
    });
  }

  // -------------------------------------------------------------------------
  // Ethics, Integrity Checks & Source Disclosures
  // -------------------------------------------------------------------------
  function renderEthicsPanel() {
    const notes = workspaceState.ethics_notes || {};
    if (ethicsSourceInput && document.activeElement !== ethicsSourceInput) {
      ethicsSourceInput.value = notes.source_citation || "";
    }
    if (ethicsPeriodInput && document.activeElement !== ethicsPeriodInput) {
      ethicsPeriodInput.value = notes.collection_period || "";
    }
    if (ethicsLimitationsInput && document.activeElement !== ethicsLimitationsInput) {
      ethicsLimitationsInput.value = notes.limitations || "";
    }
    if (ethicsBiasInput && document.activeElement !== ethicsBiasInput) {
      ethicsBiasInput.value = notes.bias_notes || "";
    }

    if (!latestEthicsReport) return;

    if (ethicsKpiStrip) {
      ethicsKpiStrip.textContent = "";
      const warningsCount = Array.isArray(latestEthicsReport.warnings) ? latestEthicsReport.warnings.length : 0;
      const kpis = [
        {
          label: "Cell Completeness",
          value: `${latestEthicsReport.completeness_pct}%`,
          sub: `${formatInt(latestEthicsReport.missing_cells)} blank cells`,
        },
        {
          label: "Duplicate Rows",
          value: formatInt(latestEthicsReport.duplicate_rows || 0),
          sub: latestEthicsReport.duplicate_rows > 0 ? "Cleanable in Data Prep" : "None detected",
        },
        {
          label: "Active Slice",
          value: formatInt(latestEthicsReport.filtered_rows || 0),
          sub: `of ${formatInt(latestEthicsReport.total_rows || 0)} total rows`,
        },
        {
          label: "Integrity Flags",
          value: formatInt(warningsCount),
          sub: warningsCount === 0 ? "No automatic warnings" : "Review before publishing",
        },
      ];
      kpis.forEach(function (k) {
        const cell = document.createElement("div");
        cell.className = "ethics-kpi-cell";
        const lbl = document.createElement("span");
        lbl.className = "ethics-kpi-label";
        lbl.textContent = k.label;
        const val = document.createElement("span");
        val.className = "ethics-kpi-val";
        val.textContent = k.value;
        const sub = document.createElement("span");
        sub.className = "ethics-kpi-sub";
        sub.textContent = k.sub;
        cell.appendChild(lbl);
        cell.appendChild(val);
        cell.appendChild(sub);
        ethicsKpiStrip.appendChild(cell);
      });
    }

    if (ethicsWarningsList) {
      ethicsWarningsList.textContent = "";
      const warnings = Array.isArray(latestEthicsReport.warnings) ? latestEthicsReport.warnings : [];
      if (warnings.length === 0) {
        const okRow = document.createElement("div");
        okRow.className = "ethics-warning-row";
        const head = document.createElement("div");
        head.className = "ethics-warning-head";
        const sev = document.createElement("span");
        sev.className = "ethics-severity is-ok";
        sev.textContent = "[OK]";
        const title = document.createElement("span");
        title.className = "ethics-warning-title";
        title.textContent = "All automated integrity and representation checks passed";
        head.appendChild(sev);
        head.appendChild(title);
        const detail = document.createElement("p");
        detail.className = "ethics-warning-detail";
        detail.textContent = "No duplicate rows, severe missingness, tiny-sample alerts, or extreme segment skew were detected on this slice.";
        okRow.appendChild(head);
        okRow.appendChild(detail);
        ethicsWarningsList.appendChild(okRow);
      } else {
        warnings.forEach(function (w) {
          const row = document.createElement("div");
          row.className = "ethics-warning-row";

          const head = document.createElement("div");
          head.className = "ethics-warning-head";

          const sev = document.createElement("span");
          const sevLevel = String(w.severity || "medium").toLowerCase();
          sev.className = "ethics-severity " + (sevLevel === "high" ? "is-high" : "is-medium");
          sev.textContent = `[${sevLevel.toUpperCase()} · ${w.category || "Check"}]`;

          const title = document.createElement("span");
          title.className = "ethics-warning-title";
          title.textContent = w.title || "";

          head.appendChild(sev);
          head.appendChild(title);

          const detail = document.createElement("p");
          detail.className = "ethics-warning-detail";
          detail.textContent = w.detail || "";

          row.appendChild(head);
          row.appendChild(detail);
          ethicsWarningsList.appendChild(row);
        });
      }
    }
  }

  if (ethicsNotesForm) {
    ethicsNotesForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (ethicsSaveBtn) ethicsSaveBtn.disabled = true;
      try {
        const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/ethics/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            source_citation: ethicsSourceInput ? ethicsSourceInput.value.trim() : "",
            collection_period: ethicsPeriodInput ? ethicsPeriodInput.value.trim() : "",
            limitations: ethicsLimitationsInput ? ethicsLimitationsInput.value.trim() : "",
            bias_notes: ethicsBiasInput ? ethicsBiasInput.value.trim() : "",
          }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (!res.ok) {
          throw new Error(data.error || "Could not save disclosure notes.");
        }
        hydrateWorkspaceData(data);
        showInlineStatus(ethicsStatusMsg, "Source & ethics disclosure notes saved.");
      } catch (err) {
        showInlineStatus(ethicsStatusMsg, err instanceof Error ? err.message : "Save failed.");
      } finally {
        if (ethicsSaveBtn) ethicsSaveBtn.disabled = !canEditWorkspace();
      }
    });
  }

  // -------------------------------------------------------------------------
  // Glossary & Team Notes + Slack / Teams / Email Sharing
  // -------------------------------------------------------------------------
  function syncGlossaryFormForSelectedCol() {
    if (!glossaryColSelect || !glossaryDefInput || !glossaryFormulaInput) return;
    const entry = workspaceState.glossary[glossaryColSelect.value];
    glossaryDefInput.value = entry ? entry.definition || "" : "";
    glossaryFormulaInput.value = entry ? entry.formula || "" : "";
  }

  if (glossaryColSelect) {
    glossaryColSelect.addEventListener("change", syncGlossaryFormForSelectedCol);
  }

  function renderGlossary() {
    if (!glossaryListEl) return;
    glossaryListEl.textContent = "";
    const cols = Array.isArray(metadata.columns) ? metadata.columns : [];
    const fragment = document.createDocumentFragment();

    cols.forEach(function (col) {
      const entry = workspaceState.glossary[col];
      const card = document.createElement("div");
      card.className = "glossary-entry";
      card.tabIndex = 0;
      card.setAttribute("role", "button");
      card.title = `Click to edit glossary definition for ${col}`;

      const head = document.createElement("div");
      head.className = "glossary-entry-head";

      const term = document.createElement("span");
      term.className = "glossary-term";
      term.textContent = col;

      const typeLabel = document.createElement("span");
      typeLabel.className = "glossary-type tabular-num";
      typeLabel.textContent = numericalColumns.has(col) ? "Numeric" : "Category";

      head.appendChild(term);
      head.appendChild(typeLabel);

      const def = document.createElement("p");
      def.className = "glossary-def" + (entry && entry.definition ? "" : " is-placeholder");
      def.textContent =
        entry && entry.definition
          ? entry.definition
          : "No definition added yet — click to document how this field is calculated.";

      card.appendChild(head);
      card.appendChild(def);

      if (entry && entry.formula) {
        const formula = document.createElement("p");
        formula.className = "glossary-formula tabular-num";
        formula.textContent = `Formula: ${entry.formula}`;
        card.appendChild(formula);
      }

      const selectForEdit = function () {
        if (glossaryColSelect) glossaryColSelect.value = col;
        syncGlossaryFormForSelectedCol();
        if (glossaryDefInput) glossaryDefInput.focus();
      };
      card.addEventListener("click", selectForEdit);
      card.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          selectForEdit();
        }
      });

      fragment.appendChild(card);
    });

    glossaryListEl.appendChild(fragment);
  }

  function renderComments() {
    if (!commentsListEl || !commentsEmptyEl) return;
    const items = workspaceState.comments || [];
    if (notesCountBadge) notesCountBadge.textContent = String(items.length);

    commentsEmptyEl.hidden = items.length > 0;
    commentsListEl.hidden = items.length === 0;
    commentsListEl.textContent = "";

    const fragment = document.createDocumentFragment();
    items.forEach(function (item) {
      const row = document.createElement("div");
      row.className = "comment-row";

      const body = document.createElement("div");
      body.className = "comment-body";

      const meta = document.createElement("div");
      meta.className = "comment-meta";

      const author = document.createElement("span");
      author.className = "comment-author";
      author.textContent = item.author || "Team Member";

      const tag = document.createElement("span");
      tag.className =
        "comment-tag" +
        (item.tag === "Action Item" ? " is-action" : item.tag === "Decision" ? " is-decision" : "");
      tag.textContent = `[${item.tag || "Insight"}]`;

      meta.appendChild(author);
      meta.appendChild(tag);

      if (item.context_label) {
        const ctx = document.createElement("span");
        ctx.textContent = `· ${item.context_label}`;
        meta.appendChild(ctx);
      }

      if (item.created_at) {
        const ts = document.createElement("span");
        ts.className = "tabular-num";
        ts.textContent = `· ${item.created_at.slice(0, 10)}`;
        meta.appendChild(ts);
      }

      const textEl = document.createElement("p");
      textEl.className = "comment-text";
      textEl.textContent = item.text || "";

      body.appendChild(meta);
      body.appendChild(textEl);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "text-button";
      delBtn.textContent = "Delete";
      delBtn.disabled = !canEditWorkspace();
      delBtn.addEventListener("click", async function () {
        try {
          const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/comments/`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRFToken": getCsrfToken(),
            },
            body: JSON.stringify({ action: "delete", comment_id: item.id }),
          });
          const data = await res.json().catch(function () { return {}; });
          if (res.ok) {
            hydrateWorkspaceData(data);
          } else {
            setDeckStatus(data.error || "Could not delete note.");
          }
        } catch (_) {}
      });

      row.appendChild(body);
      row.appendChild(delBtn);
      fragment.appendChild(row);
    });

    commentsListEl.appendChild(fragment);
  }

  if (glossaryForm) {
    glossaryForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      const col = glossaryColSelect ? glossaryColSelect.value : "";
      const def = glossaryDefInput ? glossaryDefInput.value.trim() : "";
      const formula = glossaryFormulaInput ? glossaryFormulaInput.value.trim() : "";
      if (!col) return;

      try {
        const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/glossary/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({ column: col, definition: def, formula: formula }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (res.ok) {
          hydrateWorkspaceData(data);
          syncDetailLevelUI();
        } else {
          setDeckStatus(data.error || "Could not save glossary term.");
        }
      } catch (_) {}
    });
  }

  if (commentForm) {
    commentForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      const text = commentTextInput ? commentTextInput.value.trim() : "";
      if (!text) return;
      const author = (commentAuthorInput && commentAuthorInput.value.trim()) || "Team Member";
      const tag = (commentTagSelect && commentTagSelect.value) || "Insight";
      const ctxLabel = `${chartLabels[appliedChart.chart_type] || appliedChart.chart_type}: ${appliedChart.y_axis} by ${appliedChart.x_axis}`;

      try {
        const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/comments/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            action: "add",
            author: author,
            tag: tag,
            text: text,
            context_label: ctxLabel,
          }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (res.ok) {
          if (commentTextInput) commentTextInput.value = "";
          hydrateWorkspaceData(data);
        } else {
          setDeckStatus(data.error || "Could not post note.");
        }
      } catch (_) {}
    });
  }

  function buildMessagingBrief(format) {
    const storyTitle = (deckTitleInput && deckTitleInput.value.trim()) || fileSession.original_name;
    const shareUrl = storyState.storyId
      ? `${window.location.origin}/story/${encodeURIComponent(storyState.storyId)}/`
      : window.location.href;
    const topNotes = (workspaceState.comments || []).slice(0, 5);

    if (format === "teams") {
      const lines = [
        `### ${storyTitle}`,
        latestStorySnapshot.headline ? `**Takeaway:** ${latestStorySnapshot.headline}` : "",
        latestStorySnapshot.action ? `**Next Action:** ${latestStorySnapshot.action}` : "",
        storyState.slides.length > 0 ? `**Slides:** ${storyState.slides.length} sequenced views` : "",
        `[Open Interactive Data Story](${shareUrl})`,
      ].filter(Boolean);
      if (topNotes.length > 0) {
        lines.push("", "**Team Notes:**");
        topNotes.forEach(function (c) {
          lines.push(`- **[${c.tag}]** ${c.author}: ${c.text}`);
        });
      }
      return lines.join("\n");
    }

    const lines = [
      `*${storyTitle}*`,
      latestStorySnapshot.headline ? `Takeaway: ${latestStorySnapshot.headline}` : "",
      latestStorySnapshot.action ? `Next Action: ${latestStorySnapshot.action}` : "",
      storyState.slides.length > 0 ? `Slides: ${storyState.slides.length} sequenced views` : "",
      `Link: ${shareUrl}`,
    ].filter(Boolean);
    if (topNotes.length > 0) {
      lines.push("", "*Team Notes & Action Items:*");
      topNotes.forEach(function (c) {
        lines.push(`• [${c.tag}] ${c.author}: ${c.text}`);
      });
    }
    return lines.join("\n");
  }

  if (copySlackBtn) {
    copySlackBtn.addEventListener("click", function () {
      copyTextToClipboard(buildMessagingBrief("slack"), function () {
        if (copySlackLabel) {
          copySlackLabel.textContent = "Copied for Slack";
          window.setTimeout(function () {
            copySlackLabel.textContent = "Copy for Slack";
          }, 1800);
        }
      });
    });
  }

  if (copyTeamsBtn) {
    copyTeamsBtn.addEventListener("click", function () {
      copyTextToClipboard(buildMessagingBrief("teams"), function () {
        if (copyTeamsLabel) {
          copyTeamsLabel.textContent = "Copied for Teams";
          window.setTimeout(function () {
            copyTeamsLabel.textContent = "Copy for Teams";
          }, 1800);
        }
      });
    });
  }

  // -------------------------------------------------------------------------
  // Governance (RBAC, Data Lineage & Audit Log)
  // -------------------------------------------------------------------------
  function applyGovernancePermissionsUI() {
    const gov = workspaceState.governance || { role: "admin", actor: "Workspace Owner", can_edit: true };
    const editable = canEditWorkspace();
    const roleUpper = String(gov.role || "admin").toUpperCase();

    if (govActorInput && document.activeElement !== govActorInput) {
      govActorInput.value = gov.actor || "Workspace Owner";
    }
    if (govRoleSelect && document.activeElement !== govRoleSelect) {
      govRoleSelect.value = gov.role || "admin";
    }
    if (govPasscodeWrap) {
      govPasscodeWrap.hidden = !gov.passcode_required;
    }
    if (govRoleNotice) {
      govRoleNotice.textContent = editable
        ? `Active role: ${roleUpper} (${gov.actor || "Owner"}) · Edit, data prep, and story publishing enabled.`
        : `Active role: VIEWER (Read-Only) · Exploring charts and AI Q&A is open; edits and publishing are blocked server-side.`;
    }
    if (toolkitRoleSubtitle) {
      toolkitRoleSubtitle.textContent = editable
        ? `Role: ${roleUpper} · AI Q&A, data prep & live refresh, integrity checks, glossary, governance, and impact`
        : `Role: VIEWER (Read-Only) · Switch role in Governance to unlock editing and publishing`;
    }

    [
      deckSaveBtn,
      publishStoryBtn,
      prepSaveBtn,
      liveRefreshBtn,
      ethicsSaveBtn,
      glossarySaveBtn,
      commentSubmitBtn,
      outcomeSubmitBtn,
      document.getElementById("annotation-submit-btn"),
    ].forEach(function (btn) {
      if (btn) btn.disabled = !editable;
    });
  }

  function renderLineageAndAudit() {
    if (lineageTrailEl) {
      lineageTrailEl.textContent = "";
      const lin = workspaceState.lineage || {};
      const prep = workspaceState.prep || {};
      const storyCount = (workspaceState.impact && workspaceState.impact.published_stories) || storyState.savedStories.length;
      const steps = [
        {
          label: "Source Origin",
          value: `${lin.source_type || "upload"} (${lin.original_name || fileSession.original_name})${lin.source_url ? " · " + lin.source_url : ""}`,
        },
        {
          label: "Ingested",
          value: lin.ingested_at ? `${lin.ingested_at.replace("T", " ").slice(0, 16)} UTC (${formatInt(lin.original_rows || tableState.totalRows)} rows)` : `${formatInt(tableState.totalRows)} rows`,
        },
        {
          label: "Data Prep Rules",
          value:
            prep.deduplicate || prep.trim_whitespace || (prep.missing_strategy && prep.missing_strategy !== "keep")
              ? `dedup=${Boolean(prep.deduplicate)}, trim=${Boolean(prep.trim_whitespace)}, missing=${prep.missing_strategy || "keep"}`
              : "None (raw dataset)",
        },
        {
          label: "Live Refreshes",
          value: `${formatInt(lin.refresh_count || 0)} sync(s)${lin.last_refreshed_at ? " · Last: " + lin.last_refreshed_at.replace("T", " ").slice(0, 16) + " UTC" : ""}`,
        },
        {
          label: "Published Stories",
          value: `${formatInt(storyCount)} reusable story deck(s) linked to this dataset`,
        },
      ];
      steps.forEach(function (s) {
        const li = document.createElement("li");
        const strong = document.createElement("strong");
        strong.textContent = `${s.label}: `;
        li.appendChild(strong);
        li.appendChild(document.createTextNode(s.value));
        lineageTrailEl.appendChild(li);
      });
    }

    if (auditLogListEl) {
      auditLogListEl.textContent = "";
      const logs = Array.isArray(workspaceState.audit_log) ? workspaceState.audit_log : [];
      if (logs.length === 0) {
        const emptyRow = document.createElement("div");
        emptyRow.className = "audit-row";
        const txt = document.createElement("span");
        txt.className = "audit-detail";
        txt.textContent = "No activity recorded yet for this workspace.";
        emptyRow.appendChild(txt);
        auditLogListEl.appendChild(emptyRow);
      } else {
        const frag = document.createDocumentFragment();
        logs.slice(0, 60).forEach(function (entry) {
          const row = document.createElement("div");
          row.className = "audit-row";

          const ts = document.createElement("span");
          ts.className = "audit-ts";
          ts.textContent = entry.timestamp ? entry.timestamp.replace("T", " ").slice(0, 16) : "";

          const actor = document.createElement("span");
          actor.className = "audit-actor";
          actor.textContent = `${entry.actor || "User"} (${(entry.role || "").toUpperCase()})`;

          const act = document.createElement("span");
          act.className = "audit-action";
          act.textContent = entry.action || "";

          const detail = document.createElement("span");
          detail.className = "audit-detail";
          detail.textContent = entry.detail || "";

          row.appendChild(ts);
          row.appendChild(actor);
          row.appendChild(act);
          row.appendChild(detail);
          frag.appendChild(row);
        });
        auditLogListEl.appendChild(frag);
      }
    }
  }

  if (govRoleForm) {
    govRoleForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      try {
        const res = await fetch("/api/governance/role/", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            role: govRoleSelect ? govRoleSelect.value : "viewer",
            actor: govActorInput ? govActorInput.value.trim() : "",
            passcode: govPasscodeInput ? govPasscodeInput.value : "",
            file_id: fileSession.file_id,
          }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (!res.ok) {
          throw new Error(data.error || "Could not update workspace role.");
        }
        if (data.governance) {
          workspaceState.governance = data.governance;
        }
        if (govPasscodeInput) govPasscodeInput.value = "";
        applyGovernancePermissionsUI();
        renderActiveAnnotationsList();
        renderComments();
        renderOutcomesList();
        showInlineStatus(govStatusMsg, `Session role updated to ${(workspaceState.governance.role || "").toUpperCase()}.`);
        loadWorkspaceContext();
      } catch (err) {
        showInlineStatus(govStatusMsg, err instanceof Error ? err.message : "Role update denied.");
      }
    });
  }

  if (exportAuditBtn) {
    exportAuditBtn.addEventListener("click", function () {
      const logs = Array.isArray(workspaceState.audit_log) ? workspaceState.audit_log : [];
      const header = ["timestamp", "actor", "role", "action", "detail"];
      const lines = [header.join(",")];
      logs.forEach(function (item) {
        lines.push(
          header
            .map(function (key) {
              return escapeCsvCell(item[key] || "");
            })
            .join(",")
        );
      });
      const blob = new Blob([lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${fileSession.file_id}_audit_log.csv`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.setTimeout(function () {
        URL.revokeObjectURL(url);
      }, 1000);
    });
  }

  // -------------------------------------------------------------------------
  // Impact Analytics, Reader Feedback & Outcome Tracking
  // -------------------------------------------------------------------------
  function renderOutcomesList() {
    if (!outcomesListEl) return;
    outcomesListEl.textContent = "";
    const items = Array.isArray(workspaceState.outcomes) ? workspaceState.outcomes : [];
    if (items.length === 0) {
      const empty = document.createElement("p");
      empty.className = "state-caption";
      empty.textContent = "No decisions or outcomes logged yet. Record an initiative above to tie insights to measurable results.";
      outcomesListEl.appendChild(empty);
      return;
    }

    const cycleOrder = ["Proposed", "In Progress", "Achieved", "Paused"];
    const frag = document.createDocumentFragment();
    items.forEach(function (item) {
      const row = document.createElement("div");
      row.className = "outcome-row";

      const main = document.createElement("div");
      main.className = "outcome-row-main";

      const head = document.createElement("div");
      head.className = "outcome-row-head";

      const statusSpan = document.createElement("span");
      const statusLower = String(item.status || "Proposed").toLowerCase();
      statusSpan.className =
        "outcome-status-tag" +
        (statusLower === "achieved" ? " is-achieved" : statusLower === "paused" ? " is-paused" : "");
      statusSpan.textContent = `[${item.status || "Proposed"}]`;

      const titleSpan = document.createElement("span");
      titleSpan.className = "impact-item-title";
      titleSpan.textContent = item.title || "";

      head.appendChild(statusSpan);
      head.appendChild(titleSpan);

      const meta = document.createElement("p");
      meta.className = "impact-item-meta";
      const metaBits = [
        item.owner ? `Owner: ${item.owner}` : "",
        item.metric ? `Target: ${item.metric}` : "",
        item.result ? `Result: ${item.result}` : "",
      ].filter(Boolean);
      meta.textContent = metaBits.join(" · ");

      main.appendChild(head);
      if (metaBits.length > 0) main.appendChild(meta);

      const actions = document.createElement("div");
      actions.className = "outcome-row-actions";

      const nextIdx = (cycleOrder.indexOf(item.status) + 1) % cycleOrder.length;
      const nextStatus = cycleOrder[nextIdx];
      const advanceBtn = document.createElement("button");
      advanceBtn.type = "button";
      advanceBtn.className = "text-button";
      advanceBtn.textContent = `Mark ${nextStatus}`;
      advanceBtn.disabled = !canEditWorkspace();
      advanceBtn.addEventListener("click", async function () {
        try {
          const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/outcomes/`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRFToken": getCsrfToken(),
            },
            body: JSON.stringify({
              action: "save",
              outcome_id: item.id,
              title: item.title,
              owner: item.owner,
              metric: item.metric,
              status: nextStatus,
              result: item.result,
            }),
          });
          const data = await res.json().catch(function () { return {}; });
          if (res.ok) hydrateWorkspaceData(data);
        } catch (_) {}
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "text-button";
      delBtn.textContent = "Delete";
      delBtn.disabled = !canEditWorkspace();
      delBtn.addEventListener("click", async function () {
        try {
          const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/outcomes/`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRFToken": getCsrfToken(),
            },
            body: JSON.stringify({ action: "delete", outcome_id: item.id }),
          });
          const data = await res.json().catch(function () { return {}; });
          if (res.ok) hydrateWorkspaceData(data);
        } catch (_) {}
      });

      actions.appendChild(advanceBtn);
      actions.appendChild(delBtn);

      row.appendChild(main);
      row.appendChild(actions);
      frag.appendChild(row);
    });
    outcomesListEl.appendChild(frag);
  }

  function renderImpactPanel() {
    const impact = workspaceState.impact || {
      published_stories: 0,
      total_views: 0,
      total_embed_views: 0,
      total_feedback: 0,
      helpful_count: 0,
      helpful_pct: null,
      story_stats: [],
      recent_feedback: [],
    };

    if (impactKpiStrip) {
      impactKpiStrip.textContent = "";
      const cells = [
        { label: "Published Stories", value: formatInt(impact.published_stories || 0), sub: "Linked to this dataset" },
        { label: "Total Reader Views", value: formatInt(impact.total_views || 0), sub: `${formatInt(impact.total_embed_views || 0)} via embeds` },
        {
          label: "Reader Clarity Score",
          value: impact.helpful_pct !== null && impact.helpful_pct !== undefined ? `${impact.helpful_pct}%` : "—",
          sub: `${formatInt(impact.total_feedback || 0)} reader response(s)`,
        },
        { label: "Tracked Outcomes", value: formatInt((workspaceState.outcomes || []).length), sub: "Logged team decisions" },
      ];
      cells.forEach(function (c) {
        const cell = document.createElement("div");
        cell.className = "ethics-kpi-cell";
        const lbl = document.createElement("span");
        lbl.className = "ethics-kpi-label";
        lbl.textContent = c.label;
        const val = document.createElement("span");
        val.className = "ethics-kpi-val";
        val.textContent = c.value;
        const sub = document.createElement("span");
        sub.className = "ethics-kpi-sub";
        sub.textContent = c.sub;
        cell.appendChild(lbl);
        cell.appendChild(val);
        cell.appendChild(sub);
        impactKpiStrip.appendChild(cell);
      });
    }

    if (impactStoriesList) {
      impactStoriesList.textContent = "";
      const list = Array.isArray(impact.story_stats) ? impact.story_stats : [];
      if (list.length === 0) {
        const p = document.createElement("p");
        p.className = "state-caption";
        p.textContent = "Publish a story via Share & Embed to track live reader views and slide engagement.";
        impactStoriesList.appendChild(p);
      } else {
        list.forEach(function (st) {
          const item = document.createElement("div");
          item.className = "impact-item";
          const main = document.createElement("div");
          main.className = "impact-item-main";
          const link = document.createElement("a");
          link.className = "impact-item-title";
          link.href = `/story/${encodeURIComponent(st.story_id)}/`;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.textContent = st.title || "Untitled Story";
          const meta = document.createElement("span");
          meta.className = "impact-item-meta";
          meta.textContent = `${st.slides_count || 0} slides · ${formatInt(st.helpful || 0)} clear · ${formatInt(st.needs_context || 0)} needs context`;
          main.appendChild(link);
          main.appendChild(meta);

          const count = document.createElement("span");
          count.className = "impact-item-title";
          count.textContent = `${formatInt(st.views || 0)} views`;

          item.appendChild(main);
          item.appendChild(count);
          impactStoriesList.appendChild(item);
        });
      }
    }

    if (impactFeedbackList) {
      impactFeedbackList.textContent = "";
      const fb = Array.isArray(impact.recent_feedback) ? impact.recent_feedback : [];
      if (fb.length === 0) {
        const p = document.createElement("p");
        p.className = "state-caption";
        p.textContent = "No reader feedback submitted on published stories yet.";
        impactFeedbackList.appendChild(p);
      } else {
        fb.forEach(function (entry) {
          const item = document.createElement("div");
          item.className = "impact-item";
          const main = document.createElement("div");
          main.className = "impact-item-main";
          const title = document.createElement("span");
          title.className = "impact-item-title";
          const tagText = entry.sentiment === "helpful" ? "[Clear & Actionable]" : "[Needs More Context]";
          title.textContent = `${tagText} ${entry.reader_name || "Stakeholder"} · ${entry.story_title || ""}`;
          const meta = document.createElement("span");
          meta.className = "impact-item-meta";
          meta.textContent = entry.comment || "Rated without an additional written comment.";
          main.appendChild(title);
          main.appendChild(meta);
          item.appendChild(main);
          impactFeedbackList.appendChild(item);
        });
      }
    }

    renderOutcomesList();
  }

  if (outcomeForm) {
    outcomeForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      const title = outcomeTitleInput ? outcomeTitleInput.value.trim() : "";
      if (!title) return;
      try {
        const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/outcomes/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            action: "save",
            title: title,
            owner: outcomeOwnerInput ? outcomeOwnerInput.value.trim() : "",
            metric: outcomeMetricInput ? outcomeMetricInput.value.trim() : "",
            status: outcomeStatusSelect ? outcomeStatusSelect.value : "Proposed",
            result: outcomeResultInput ? outcomeResultInput.value.trim() : "",
          }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (!res.ok) {
          setDeckStatus(data.error || "Could not log outcome.");
          return;
        }
        if (outcomeTitleInput) outcomeTitleInput.value = "";
        if (outcomeMetricInput) outcomeMetricInput.value = "";
        if (outcomeResultInput) outcomeResultInput.value = "";
        hydrateWorkspaceData(data);
      } catch (_) {}
    });
  }

  function hydrateWorkspaceData(data) {
    if (!data || typeof data !== "object") return;
    if (data.glossary) workspaceState.glossary = data.glossary;
    if (Array.isArray(data.comments)) workspaceState.comments = data.comments;
    if (Array.isArray(data.annotations)) workspaceState.annotations = data.annotations;
    if (data.prep) workspaceState.prep = data.prep;
    if (data.ethics_notes) workspaceState.ethics_notes = data.ethics_notes;
    if (data.lineage) workspaceState.lineage = data.lineage;
    if (Array.isArray(data.audit_log)) workspaceState.audit_log = data.audit_log;
    if (Array.isArray(data.outcomes)) workspaceState.outcomes = data.outcomes;
    if (data.impact) workspaceState.impact = data.impact;
    if (data.governance) workspaceState.governance = data.governance;

    applyGovernancePermissionsUI();
    syncGlossaryFormForSelectedCol();
    renderGlossary();
    renderComments();
    renderActiveAnnotationsList();
    renderPrepControls();
    renderEthicsPanel();
    renderLineageAndAudit();
    renderImpactPanel();
  }

  async function loadWorkspaceContext() {
    try {
      const res = await fetch(`/api/workspace/${encodeURIComponent(fileSession.file_id)}/`);
      const data = await res.json().catch(function () { return {}; });
      if (res.ok) {
        hydrateWorkspaceData(data);
        if (latestChartPayload && !plotlyContainer.hidden && typeof window.Plotly !== "undefined") {
          renderPlotlyFromPayload(latestChartPayload);
        }
      }
    } catch (_) {
      renderGlossary();
      renderComments();
    }
  }

  // Initial Boot
  syncChartTypeUI(appliedChart.chart_type);
  renderStatsPicker();
  renderSummaryStats();
  renderColumnToggleMenu();
  updateFilterSummaryUI();
  updateChartHeader();
  updateAiAudienceReadout();
  renderAiSuggestions();
  renderStoryDeck();
  loadSavedStories();
  loadWorkspaceContext();
  fetchChart();
  fetchTableData();
})();
