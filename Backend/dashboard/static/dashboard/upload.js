(function () {
  const form = document.getElementById("upload-form");
  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("file-input");
  const headerBrowseBtn = document.getElementById("header-browse-btn");
  const selectedFileBar = document.getElementById("selected-file-bar");
  const selectedFileName = document.getElementById("selected-file-name");
  const selectedFileSize = document.getElementById("selected-file-size");
  const clearFileBtn = document.getElementById("clear-file-btn");
  const submitBtn = document.getElementById("upload-submit");
  const submitLabel = document.getElementById("upload-submit-label");
  const errorBox = document.getElementById("upload-error");
  const errorText = document.getElementById("upload-error-text");

  if (!form || !dropzone || !fileInput) return;

  let selectedFile = null;

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.getAttribute("content")) {
      return meta.getAttribute("content");
    }
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return "0 B";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function showError(message) {
    errorText.textContent = message;
    errorBox.hidden = false;
  }

  function clearError() {
    errorText.textContent = "";
    errorBox.hidden = true;
  }

  function isAllowedFile(file) {
    const lower = (file.name || "").toLowerCase();
    return lower.endsWith(".csv") || lower.endsWith(".xlsx");
  }

  function setSelectedFile(file) {
    clearError();
    if (!file) {
      selectedFile = null;
      fileInput.value = "";
      selectedFileBar.hidden = true;
      submitBtn.disabled = true;
      return;
    }

    if (!isAllowedFile(file)) {
      selectedFile = null;
      fileInput.value = "";
      selectedFileBar.hidden = true;
      submitBtn.disabled = true;
      showError("Only .csv and .xlsx files are supported.");
      return;
    }

    selectedFile = file;
    selectedFileName.textContent = file.name;
    selectedFileSize.textContent = formatBytes(file.size);
    selectedFileBar.hidden = false;
    submitBtn.disabled = false;
  }

  function openPicker() {
    fileInput.click();
  }

  dropzone.addEventListener("click", openPicker);
  dropzone.addEventListener("keydown", function (event) {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openPicker();
    }
  });

  if (headerBrowseBtn) {
    headerBrowseBtn.addEventListener("click", openPicker);
  }

  fileInput.addEventListener("change", function () {
    const file = fileInput.files && fileInput.files[0] ? fileInput.files[0] : null;
    setSelectedFile(file);
  });

  clearFileBtn.addEventListener("click", function () {
    setSelectedFile(null);
  });

  dropzone.addEventListener("dragover", function (event) {
    event.preventDefault();
    dropzone.classList.add("is-dragover");
  });

  dropzone.addEventListener("dragleave", function () {
    dropzone.classList.remove("is-dragover");
  });

  dropzone.addEventListener("drop", function (event) {
    event.preventDefault();
    dropzone.classList.remove("is-dragover");
    const files = event.dataTransfer && event.dataTransfer.files;
    if (files && files.length > 0) {
      setSelectedFile(files[0]);
    }
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (!selectedFile) {
      showError("Please select a .csv or .xlsx file first.");
      return;
    }

    clearError();
    submitBtn.disabled = true;
    submitLabel.textContent = "Uploading & Analyzing...";

    const formData = new FormData();
    formData.append("file", selectedFile);

    try {
      const response = await fetch(form.getAttribute("action") || "/api/upload/", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken(),
        },
        body: formData,
      });

      const payload = await response.json().catch(function () {
        return {};
      });

      if (!response.ok) {
        throw new Error(payload.error || "Failed to upload and parse dataset.");
      }

      const nextUrl = payload.filename
        ? `/dashboard/?file=${encodeURIComponent(payload.filename)}`
        : "/dashboard/";
      window.location.assign(nextUrl);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Upload failed.";
      showError(message);
      submitBtn.disabled = false;
      submitLabel.textContent = "Upload & Analyze";
    }
  });

  // High-Contrast Accessibility Toggle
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

  // Data Connector Tabs (Upload File | CSV / Sheet URL | Sample Datasets)
  const sourceTabs = document.querySelectorAll("[data-source-tab]");
  const sourcePanels = document.querySelectorAll("[data-source-panel]");

  function setSourceTab(tabKey) {
    clearError();
    sourceTabs.forEach(function (btn) {
      const active = btn.dataset.sourceTab === tabKey;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    sourcePanels.forEach(function (panel) {
      panel.hidden = panel.dataset.sourcePanel !== tabKey;
    });
  }

  sourceTabs.forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (btn.dataset.sourceTab) {
        setSourceTab(btn.dataset.sourceTab);
      }
    });
  });

  // Public CSV / Google Sheet URL Connector
  const urlForm = document.getElementById("url-connect-form");
  const urlInput = document.getElementById("remote-csv-url");
  const urlSubmitBtn = document.getElementById("url-connect-submit");
  const urlSubmitLabel = document.getElementById("url-connect-label");

  if (urlForm && urlInput && urlSubmitBtn) {
    urlForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      const rawUrl = urlInput.value.trim();
      if (!rawUrl) {
        showError("Please enter a public CSV or Google Sheets URL.");
        urlInput.focus();
        return;
      }

      clearError();
      urlSubmitBtn.disabled = true;
      if (urlSubmitLabel) urlSubmitLabel.textContent = "Connecting & Parsing...";

      try {
        const response = await fetch("/api/connect/url/", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({ url: rawUrl }),
        });
        const payload = await response.json().catch(function () {
          return {};
        });
        if (!response.ok) {
          throw new Error(payload.error || "Could not connect to that CSV URL.");
        }
        const nextUrl = payload.filename
          ? `/dashboard/?file=${encodeURIComponent(payload.filename)}`
          : "/dashboard/";
        window.location.assign(nextUrl);
      } catch (err) {
        showError(err instanceof Error ? err.message : "Connection failed.");
        urlSubmitBtn.disabled = false;
        if (urlSubmitLabel) urlSubmitLabel.textContent = "Connect Live CSV";
      }
    });
  }

  // Curated Sample Dataset Connector
  const sampleBtns = document.querySelectorAll(".sample-load-btn");
  sampleBtns.forEach(function (btn) {
    btn.addEventListener("click", async function () {
      const sampleId = btn.dataset.sampleId;
      if (!sampleId) return;
      clearError();
      const originalText = btn.textContent;
      sampleBtns.forEach(function (b) {
        b.disabled = true;
      });
      btn.textContent = "Loading...";

      try {
        const response = await fetch("/api/connect/sample/", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({ sample_id: sampleId }),
        });
        const payload = await response.json().catch(function () {
          return {};
        });
        if (!response.ok) {
          throw new Error(payload.error || "Could not load sample dataset.");
        }
        const nextUrl = payload.filename
          ? `/dashboard/?file=${encodeURIComponent(payload.filename)}`
          : "/dashboard/";
        window.location.assign(nextUrl);
      } catch (err) {
        showError(err instanceof Error ? err.message : "Failed to load sample dataset.");
        sampleBtns.forEach(function (b) {
          b.disabled = false;
        });
        btn.textContent = originalText;
      }
    });
  });
})();
