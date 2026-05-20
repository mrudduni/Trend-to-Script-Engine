const API_BASE_URL = "http://localhost:8000";
const generateBtn = document.getElementById("generate");
const runBtnText = document.getElementById("runBtnText");
const topKInput = document.getElementById("topK");
const scrapeLimitInput = document.getElementById("scrapeLimit");
const outputEl = document.getElementById("output");
const progressBlock = document.getElementById("progressBlock");
const progressBar = document.getElementById("progressBar");
const errorBlock = document.getElementById("errorBlock");
const placeholder = document.getElementById("placeholder");
const resultsSection = document.getElementById("resultsSection");
const metaText = document.getElementById("metaText");
const statsBar = document.getElementById("statsBar");
const copyAllBtn = document.getElementById("copyAllBtn");
const exportMdBtn = document.getElementById("exportMdBtn");
const tagBox = document.getElementById("tagBox");
const tagInput = document.getElementById("tagInput");

let currentData = null;

bootstrapTags();

generateBtn.addEventListener("click", runResearch);
copyAllBtn.addEventListener("click", copyAllBrief);
exportMdBtn.addEventListener("click", exportMarkdown);
tagBox.addEventListener("click", () => tagInput.focus());
tagInput.addEventListener("keydown", onTagInputKeydown);

function bootstrapTags() {
  ["productivity", "ai tools"].forEach(addTag);
}

function onTagInputKeydown(event) {
  if (event.key === "Enter" || event.key === ",") {
    event.preventDefault();
    const raw = tagInput.value.trim().replace(/,$/, "");
    if (!raw) return;
    addTag(raw);
    tagInput.value = "";
    return;
  }

  if (event.key === "Backspace" && !tagInput.value.trim()) {
    const tags = getTagElements();
    const last = tags[tags.length - 1];
    if (last) last.remove();
  }
}

function addTag(value) {
  const clean = sanitizeNiche(value);
  if (!clean) return;
  if (getNiches().includes(clean)) return;

  const el = document.createElement("span");
  el.className = "tag";
  el.dataset.value = clean;
  el.innerHTML = `${escapeHtml(clean)} <span class="tag-remove" title="Remove">x</span>`;
  const removeBtn = el.querySelector(".tag-remove");
  removeBtn.addEventListener("click", (event) => {
    event.stopPropagation();
    el.remove();
  });
  tagBox.insertBefore(el, tagInput);
}

function getTagElements() {
  return Array.from(tagBox.querySelectorAll(".tag"));
}

function getNiches() {
  return getTagElements()
    .map((el) => sanitizeNiche(el.dataset.value || el.textContent || ""))
    .filter(Boolean);
}

function sanitizeNiche(raw) {
  return raw.trim().replace(/\s+/g, " ").replace(/^#+/, "");
}

async function runResearch() {
  const niches = getNiches();
  const topK = Number(topKInput.value || 5);
  const scrapeLimit = Number(scrapeLimitInput.value || 25);

  if (!niches.length) {
    showError("Add at least one niche.");
    return;
  }

  showLoadingState();
  clearError();

  try {
    await ensureApiReachable();

    updateStep(1, "active");

    const response = await fetch(`${API_BASE_URL}/generate-trends`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({
        niches,
        top_k: topK,
        platform: "instagram",
        scrape_limit_per_niche: scrapeLimit,
      }),
    });

    updateStep(1, "done");
    updateStep(2, "done");
    updateStep(3, "done");
    updateStep(4, "active");

    if (!response.ok) {
      let details = await response.text();
      try {
        const parsed = JSON.parse(details);
        details = parsed?.detail ? JSON.stringify(parsed.detail) : details;
      } catch {}
      throw new Error(`HTTP ${response.status}: ${details || "Request failed"}`);
    }

    const data = await response.json();
    currentData = data;
    updateStep(4, "done");
    renderResponse(data);
  } catch (error) {
    showError(formatUserFriendlyError(error));
    resultsSection.classList.remove("visible");
    placeholder.style.display = "block";
  } finally {
    hideLoadingState();
  }
}

async function ensureApiReachable() {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}/health`, {
      method: "GET",
      headers: { Accept: "application/json" },
    });
  } catch {
    throw new Error(
      "Cannot connect to API. Start FastAPI with: uvicorn main:app --reload --port 8000"
    );
  }

  if (!response.ok) {
    throw new Error(`API health check failed (HTTP ${response.status}).`);
  }

  const health = await response.json();
  if (!health.ok) {
    const missing = Array.isArray(health.missing_env) ? health.missing_env.join(", ") : "";
    throw new Error(`Backend missing env vars: ${missing}`);
  }
}

function formatUserFriendlyError(error) {
  const msg = error?.message || "Unknown error";
  const lower = msg.toLowerCase();

  if (lower.includes("quota") || lower.includes("rate limit") || lower.includes("429")) {
    return "LLM quota exceeded. Trends are still available, but script generation is temporarily blocked. Retry later or upgrade Gemini billing.";
  }

  if (msg.includes("Failed to fetch")) {
    return "Network request failed. Ensure backend is running on http://localhost:8000";
  }
  return msg.length > 220 ? `${msg.slice(0, 220)}...` : msg;
}

function showLoadingState() {
  progressBlock.classList.add("visible");
  resultsSection.classList.remove("visible");
  placeholder.style.display = "none";
  generateBtn.disabled = true;
  runBtnText.textContent = "Running...";
  progressBar.style.width = "0%";
  [1, 2, 3, 4].forEach((n) => updateStep(n, ""));
}

function hideLoadingState() {
  progressBlock.classList.remove("visible");
  generateBtn.disabled = false;
  runBtnText.textContent = "Run trend research";
}

function updateStep(stepNum, state) {
  const step = document.getElementById(`step-${stepNum}`);
  if (!step) return;
  step.className = `step ${state}`.trim();
  const dot = step.querySelector(".dot");
  if (dot) {
    dot.textContent = state === "done" ? "v" : state === "active" ? "*" : "o";
  }
  const widthMap = { 1: 25, 2: 50, 3: 75, 4: 100 };
  if (state === "done") {
    progressBar.style.width = `${widthMap[stepNum]}%`;
  }
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function stripCodeFences(text) {
  if (typeof text !== "string") return "";
  return text
    .replace(/^```json\s*/i, "")
    .replace(/^```\s*/i, "")
    .replace(/\s*```$/i, "")
    .trim();
}

function parseScriptPayload(rawScripts) {
  if (!rawScripts) return null;
  if (typeof rawScripts === "object") return rawScripts;
  const normalized = stripCodeFences(rawScripts);
  if (!normalized) return null;
  try {
    return JSON.parse(normalized);
  } catch {
    return null;
  }
}

function renderScriptCards(scriptPayload) {
  const note = scriptPayload?.note ? `<div class="subhead">${escapeHtml(scriptPayload.note)}</div>` : "";
  const list = scriptPayload?.trend_scripts;
  if (!Array.isArray(list) || !list.length) return note || "<div class='subhead'>No scripts generated.</div>";

  return note + list
    .map((item) => {
      const visuals = Array.isArray(item.visual_broll_instructions)
        ? item.visual_broll_instructions.map((v) => `<li>${escapeHtml(v)}</li>`).join("")
        : "";

      const sourceUrl = item.source_url
        ? `<a href="${escapeHtml(item.source_url)}" target="_blank">${escapeHtml(item.source_url)}</a>`
        : "N/A";

      return `
        <article class="script-card">
          <div class="script-head">Rank ${escapeHtml(item.rank ?? "")}</div>
          <div><strong>Source:</strong> ${sourceUrl}</div>
          <div><strong>Why it worked:</strong> ${escapeHtml(item.why_it_worked || "N/A")}</div>
          <div><strong>Hook:</strong> ${escapeHtml(item.hook || "N/A")}</div>
          <div><strong>Script:</strong> ${escapeHtml(item.script || "N/A")}</div>
          <div><strong>Visual/B-roll:</strong></div>
          <ul class="visual-list">${visuals || "<li>N/A</li>"}</ul>
          <div><strong>Caption prompt:</strong> ${escapeHtml(item.caption_prompt || "N/A")}</div>
        </article>
      `;
    })
    .join("");
}

function renderResponse(data) {
  const now = data.generated_at_utc ? new Date(data.generated_at_utc) : new Date();
  metaText.textContent = `Generated: ${now.toLocaleString()} | Platform: ${data.platform || "instagram"} | Top K: ${data.top_k || ""}`;

  const results = Array.isArray(data.results) ? data.results : [];
  const allTopTrends = results.flatMap((r) => r.top_trends || []);
  const totalScripts = results.reduce((count, result) => {
    const parsed = parseScriptPayload(result.scripts);
    return count + (Array.isArray(parsed?.trend_scripts) ? parsed.trend_scripts.length : 0);
  }, 0);
  const avgViews = allTopTrends.length
    ? Math.round(allTopTrends.reduce((sum, t) => sum + Number(t.views || 0), 0) / allTopTrends.length)
    : 0;

  statsBar.innerHTML = `
    <div class="stat-card"><div class="stat-value">${results.length}</div><div class="stat-label">niches</div></div>
    <div class="stat-card"><div class="stat-value">${allTopTrends.length}</div><div class="stat-label">trend hits</div></div>
    <div class="stat-card"><div class="stat-value">${avgViews}</div><div class="stat-label">avg views</div></div>
    <div class="stat-card"><div class="stat-value">${totalScripts}</div><div class="stat-label">scripts</div></div>
  `;

  const blocks = (data.results || []).map((result) => {
    const trends = (result.top_trends || [])
      .map((t, idx) => {
        const url = t.url ? `<a href="${escapeHtml(t.url)}" target="_blank">${escapeHtml(t.url)}</a>` : "N/A";
        return `
          <div class="trend-card">
            <div><strong>#${idx + 1}</strong> Views: ${escapeHtml(t.views)}</div>
            <div>Virality: ${escapeHtml(t.virality_score)} | Likes: ${escapeHtml(t.likes)} | Comments: ${escapeHtml(t.comments)}</div>
            <div>Audio: ${escapeHtml(t.audio || "N/A")}</div>
            <div>URL: ${url}</div>
          </div>
        `;
      })
      .join("");

    const parsedScripts = parseScriptPayload(result.scripts);
    const scriptSection = parsedScripts ? renderScriptCards(parsedScripts) : `<pre>${escapeHtml(String(result.scripts || ""))}</pre>`;

    return `
      <section class="niche-block">
        <h3 class="niche-title">#${escapeHtml(result.niche)}</h3>
        <div class="subhead">Top ranked trends</div>
        ${trends || "<div>No trends found for this niche.</div>"}
        <div class="subhead">Generated scripts</div>
        ${scriptSection}
      </section>
    `;
  });

  outputEl.innerHTML = blocks.join("");
  resultsSection.classList.add("visible");
  placeholder.style.display = "none";
}

function showError(message) {
  errorBlock.textContent = `Error: ${message}`;
  errorBlock.classList.add("visible");
}

function clearError() {
  errorBlock.classList.remove("visible");
  errorBlock.textContent = "";
}

function copyAllBrief() {
  if (!currentData || !Array.isArray(currentData.results)) return;
  const lines = [`Trend Brief - ${new Date().toLocaleString()}`];
  currentData.results.forEach((result) => {
    lines.push(`\n# ${result.niche}`);
    (result.top_trends || []).forEach((trend, idx) => {
      lines.push(`${idx + 1}. ${trend.url || "N/A"} | views: ${trend.views || 0}`);
    });
    const parsedScripts = parseScriptPayload(result.scripts);
    if (Array.isArray(parsedScripts?.trend_scripts)) {
      parsedScripts.trend_scripts.forEach((script, idx) => {
        lines.push(`Script ${idx + 1}: ${script.hook || ""}`);
        lines.push(`${script.script || ""}`);
      });
    }
  });
  navigator.clipboard.writeText(lines.join("\n")).catch(() => {});
}

function exportMarkdown() {
  if (!currentData || !Array.isArray(currentData.results)) return;
  const lines = [`# Trend Brief`, `Generated: ${new Date().toLocaleString()}`];
  currentData.results.forEach((result) => {
    lines.push(`\n## ${result.niche}`);
    lines.push(`\n### Top Trends`);
    (result.top_trends || []).forEach((trend, idx) => {
      lines.push(`${idx + 1}. [${trend.url || "link"}](${trend.url || "#"}) - views: ${trend.views || 0}`);
    });
    lines.push(`\n### Scripts`);
    const parsedScripts = parseScriptPayload(result.scripts);
    if (Array.isArray(parsedScripts?.trend_scripts) && parsedScripts.trend_scripts.length) {
      parsedScripts.trend_scripts.forEach((script, idx) => {
        lines.push(`\n#### ${idx + 1}. ${script.hook || "Hook"}`);
        lines.push(script.script || "");
      });
    } else {
      lines.push(`No scripts generated.`);
    }
  });

  const blob = new Blob([lines.join("\n")], { type: "text/markdown" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `trend-brief-${new Date().toISOString().slice(0, 10)}.md`;
  a.click();
  URL.revokeObjectURL(a.href);
}
