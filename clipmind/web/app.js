const $ = (id) => document.getElementById(id);
const state = {
  jobs: new Map(),
  view: "home",
  mode: "inbox",
  current: null,
  health: null,
  kbInbox: false,
  showFailed: false,
  searchQuery: "",
  searchResults: [],
  selected: { library: new Set(), failed: new Set() },
  removing: false,
  detail: null,
};

function selectionControl(job, scope, label = "Select") {
  return `<label class="select-job"><input type="checkbox" data-select="${esc(job.id)}" data-scope="${scope}"
    ${state.selected[scope].has(job.id) ? "checked" : ""} ${state.removing ? "disabled" : ""}>
    ${esc(label)}</label>`;
}

function managementBar(scope, jobs) {
  const allowed = new Set(jobs.map((job) => job.id));
  for (const id of state.selected[scope]) {
    if (!allowed.has(id)) state.selected[scope].delete(id);
  }
  const count = state.selected[scope].size;
  return `<label class="select-job"><input type="checkbox" data-select-all="${scope}"
    ${jobs.length && count === jobs.length ? "checked" : ""} ${!jobs.length || state.removing ? "disabled" : ""}>
    Select all ${scope === "library" ? "listed versions (including older ones)" : "unfinished tasks"}</label>
    <span>${count} selected</span>
    <button class="secondary compact danger" data-remove="${scope}" ${!count || state.removing ? "disabled" : ""}>Remove selected</button>`;
}

function visiblePackGroups() {
  const groups = groupPacks([...state.jobs.values()].filter((job) => job.status === "done")
    .sort((a, b) => b.created_at - a.created_at));
  if (!state.searchQuery) return groups;
  const hits = new Set(state.searchResults.map((result) => result.job_id));
  return groups.filter((group) => group.some((job) => hits.has(job.id)));
}

async function removeSelected(scope) {
  const ids = [...state.selected[scope]];
  if (!ids.length || state.removing) return;
  const description = scope === "library" ? "pack versions" : "unfinished tasks";
  const dialog = $("remove-dialog");
  $("remove-description").textContent = `Move ${ids.length} selected ${description} out of the library. Unselected items stay in place.`;
  dialog.returnValue = "cancel";
  const confirmed = new Promise((resolve) => dialog.addEventListener("close", () => resolve(dialog.returnValue === "remove"), { once: true }));
  dialog.showModal();
  if (!await confirmed) return;
  state.removing = true;
  render();
  const notice = $("removal-notice");
  try {
    const result = { deleted: [], failed: [] };
    for (let offset = 0; offset < ids.length; offset += 500) {
      const response = await fetch("/api/jobs/delete", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids: ids.slice(offset, offset + 500) }),
      });
      if (!response.ok) throw new Error("Removal failed. Some items may already have moved; refresh to check their status.");
      const batch = await response.json();
      result.deleted.push(...batch.deleted);
      result.failed.push(...batch.failed);
    }
    for (const id of result.deleted) {
      state.jobs.delete(id);
      state.selected[scope].delete(id);
    }
    state.searchResults = state.searchResults.filter((hit) => !result.deleted.includes(hit.job_id));
    notice.textContent = `Items moved: ${result.deleted.length} (files remain in the library .trash folder).`
      + (result.failed.length ? ` ${result.failed.length} could not be removed: ${result.failed[0].message}` : "");
    await refreshJobs();
    if (state.searchQuery) await searchEvidence();
  } catch (error) {
    notice.textContent = error.message;
  } finally {
    notice.hidden = false;
    state.removing = false;
    render();
  }
}

const clock = (seconds) => {
  const safe = Number(seconds) || 0;
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const secs = Math.floor(safe % 60);
  return hours
    ? `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`
    : `${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
};

const urlish = (value) => /^(?:\/?https?:\/\/|\/|file:\/\/)/i.test(value || "");
const esc = (value) => String(value ?? "").replace(
  /[&<>"]/g,
  (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[character]),
);

const dateLabel = (seconds) => {
  if (!seconds) return "";
  const at = new Date(seconds * 1000);
  return at.toDateString() === new Date().toDateString()
    ? at.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })
    : at.toLocaleDateString("en-GB", { month: "numeric", day: "numeric" });
};

const STAGE_LABEL = {
  queued: "Queued",
  fetching: "Fetching media",
  sampling: "Sampling frames",
  preflight: "Estimating cost",
  analysing: "Recognizing speech and images",
  writing: "Writing Evidence Pack",
  done: "Complete",
  error: "Failed",
  interrupted: "Interrupted",
};

const SOURCE_LABEL = {
  douyin: "Douyin",
  youtube: "YouTube",
  local: "Local files",
};
const SOURCE_ORDER = ["youtube", "douyin", "local"];

function supportedSourceLabels(items = []) {
  return [...items]
    .sort((left, right) => {
      const leftRank = SOURCE_ORDER.indexOf(left.platform);
      const rightRank = SOURCE_ORDER.indexOf(right.platform);
      return (leftRank < 0 ? 99 : leftRank) - (rightRank < 0 ? 99 : rightRank);
    })
    .map((item) => SOURCE_LABEL[item.platform] || item.platform)
    .filter(Boolean);
}

function markdown(source) {
  const inline = (text) => esc(text)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  const output = [];
  let list = null;
  let fence = null;
  const closeList = () => {
    if (list) output.push(`<ul>${list.join("")}</ul>`);
    list = null;
  };
  for (const raw of (source || "").split("\n")) {
    const line = raw.replace(/\s+$/, "");
    if (line.startsWith("```")) {
      if (fence === null) {
        closeList();
        fence = [];
      } else {
        output.push(`<pre>${esc(fence.join("\n"))}</pre>`);
        fence = null;
      }
      continue;
    }
    if (fence !== null) {
      fence.push(raw);
      continue;
    }
    if (/^#{1,6}\s/.test(line)) {
      closeList();
      const level = Math.min(line.match(/^#+/)[0].length + 1, 4);
      output.push(`<h${level}>${inline(line.replace(/^#+\s*/, ""))}</h${level}>`);
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      (list ||= []).push(`<li>${inline(line.replace(/^[-*]\s+/, ""))}</li>`);
      continue;
    }
    if (/^>\s?/.test(line)) {
      closeList();
      output.push(`<blockquote>${inline(line.replace(/^>\s?/, ""))}</blockquote>`);
      continue;
    }
    if (!line.trim()) {
      closeList();
      continue;
    }
    closeList();
    output.push(`<p>${inline(line)}</p>`);
  }
  closeList();
  if (fence !== null) output.push(`<pre>${esc(fence.join("\n"))}</pre>`);
  return output.join("\n");
}

function groupPacks(done) {
  const groups = new Map();
  for (const job of done) {
    const source = job.result?.platform === "web" ? (job.result.url || job.url || job.id) : "";
    const key = JSON.stringify([job.result?.platform, job.result?.id || job.id,
      source, job.options?.outputs || ["speech", "ocr", "frames"]]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(job);
  }
  return [...groups.values()];
}

function render() {
  const jobs = [...state.jobs.values()].sort((a, b) => b.created_at - a.created_at);
  const active = jobs.filter((job) => ["queued", "running"].includes(job.status));
  const failed = jobs.filter((job) => ["error", "interrupted"].includes(job.status));
  const libraryMode = state.mode === "library";

  $("hero").hidden = libraryMode;
  $("active-section").hidden = libraryMode;
  $("failed-section").hidden = libraryMode;
  $("active-label").hidden = active.length === 0;
  $("active").innerHTML = active.map(jobCard).join("");

  const packs = visiblePackGroups();
  $("library-label").hidden = false;
  $("library-label").textContent = libraryMode ? "Library" : "Recent Evidence Packs";
  $("library").innerHTML = packs.map(libraryCard).join("");
  $("library-manage").hidden = !packs.length;
  $("library-manage").innerHTML = managementBar("library", packs.flat());
  $("library").hidden = false;
  $("search-results").hidden = true;
  $("search-field").classList.toggle("prominent", libraryMode);

  const toggle = $("failed-toggle");
  toggle.hidden = failed.length === 0;
  toggle.textContent = `Unfinished tasks: ${failed.length}`;
  toggle.setAttribute("aria-expanded", String(state.showFailed));
  toggle.classList.toggle("open", state.showFailed);
  $("failed").hidden = failed.length === 0 || !state.showFailed;
  $("failed").innerHTML = failed.map(jobCard).join("");
  $("failed-manage").hidden = !state.showFailed || !failed.length;
  $("failed-manage").innerHTML = managementBar("failed", failed);

  $("loading").hidden = true;
  $("empty").hidden = jobs.length > 0 || Boolean(state.searchQuery);
  if (state.searchQuery) renderSearchResults();
  markClampedTitles();
  wireDynamicActions();
}

function markClampedTitles() {
  // Only a title that is really cut off fades; a short one ends cleanly.
  for (const title of document.querySelectorAll(".card-title")) {
    title.classList.toggle("is-clamped", title.scrollHeight > title.clientHeight + 1);
  }
}

// Transcripts and libraries get long; the way back up should not be a scroll.
const BACK_TO_TOP_AFTER_PX = 600;

function updateBackToTop() {
  $("back-to-top").hidden = window.scrollY < BACK_TO_TOP_AFTER_PX;
}

function wireDynamicActions() {
  for (const element of document.querySelectorAll("[data-select]")) {
    element.onchange = () => {
      const selected = state.selected[element.dataset.scope];
      if (element.checked) selected.add(element.dataset.select);
      else selected.delete(element.dataset.select);
      render();
    };
  }
  for (const element of document.querySelectorAll("[data-select-all]")) {
    element.onchange = () => {
      const scope = element.dataset.selectAll;
      const jobs = scope === "library" ? visiblePackGroups().flat()
        : [...state.jobs.values()].filter((job) => ["error", "interrupted"].includes(job.status));
      state.selected[scope].clear();
      if (element.checked) for (const job of jobs) state.selected[scope].add(job.id);
      render();
    };
  }
  for (const element of document.querySelectorAll("[data-remove]")) {
    element.onclick = () => removeSelected(element.dataset.remove);
  }
  for (const element of document.querySelectorAll("[data-open]")) {
    element.onclick = () => openDetail(element.dataset.open);
  }
  for (const element of document.querySelectorAll("[data-jump]")) {
    const at = element.dataset.at === "" ? NaN : Number(element.dataset.at);
    element.onclick = () => openDetail(element.dataset.jump, { kind: element.dataset.kind, at });
  }
  for (const element of document.querySelectorAll("[data-reprocess]")) {
    element.onclick = () => reprocess(element.dataset.reprocess, false);
  }
  for (const element of document.querySelectorAll("[data-force]")) {
    element.onclick = () => reprocess(element.dataset.force, true);
  }
}

function costEstimate(job) {
  const value = job.error_details;
  if (job.error_code !== "cost_limit_exceeded" || !value) return "";
  return `<dl class="cost-estimate">
    <div><dt>Duration</dt><dd>${clock(value.duration_seconds)}</dd></div>
    <div><dt>Visual states</dt><dd>About ${value.estimated_canonical_states}</dd></div>
    <div><dt>OCR</dt><dd>About ${value.estimated_ocr_seconds} seconds</dd></div>
    <div><dt>Evidence Pack</dt><dd>About ${value.estimated_pack_mb} MB</dd></div>
    ${analysisTime(value) ? `<div><dt>Analysis time</dt><dd>${analysisTime(value)}</dd></div>` : ""}
  </dl>`;
}

function analysisTime(value) {
  const range = value?.estimated_analysis_seconds;
  if (!Array.isArray(range) || range.length !== 2 || !range.every(Number.isFinite)) return "";
  const [lower, upper] = range;
  const interval = upper < 60
    ? `${Math.ceil(lower)}–${Math.ceil(upper)} seconds`
    : `${Math.max(1, Math.ceil(lower / 60))}–${Math.ceil(upper / 60)} minutes`;
  return `<div class="hint">Estimated analysis time: about ${interval}. ${esc(value.time_estimate_note || "")}</div>`;
}

function failureSource(title) {
  if (!urlish(title)) return title;
  try {
    const url = new URL(title.replace(/^\/(?=https?:)/i, ""));
    // Keep the site and recording identifiable without rendering credentials.
    const id = /(^|\.)youtube\.com$/.test(url.hostname) && url.searchParams.get("v");
    return url.hostname ? url.hostname + url.pathname + (id ? "?v=" + id : "")
      : url.pathname.split("/").pop();
  } catch {
    return title.split(/[?#]/)[0].split("/").pop() || "Media";
  }
}

function jobCard(job) {
  const percent = Math.round((job.progress || 0) * 100);
  const failed = ["error", "interrupted"].includes(job.status);
  const title = failed ? failureSource(job.title) : job.title;
  const retry = job.options?.temporary_upload
    ? '<p class="hint">Temporary upload. Choose the file again and keep its copy to allow retries.</p>'
    : job.error_code === "cost_limit_exceeded"
    ? `<button class="primary compact" data-force="${job.id}">Process anyway</button>`
    : `<button class="secondary compact" data-reprocess="${job.id}">Reprocess</button>`;
  return `<article class="job ${failed ? "error" : job.status}">
    ${failed ? selectionControl(job, "failed", "Select this task") : ""}
    <div class="job-head">
      <div class="job-title">${esc(title)}</div>
      <div class="job-time">${failed ? esc(STAGE_LABEL[job.status]) : `${percent}% / ${job.elapsed}s`}</div>
    </div>
    ${failed ? "" : `<div class="job-note">${esc(STAGE_LABEL[job.stage] || job.stage)}${job.note ? ` / ${esc(job.note)}` : ""}</div>`}
    ${!failed ? analysisTime(job.processing_estimate) : ""}
    ${failed
      ? `<div class="job-error">${esc(job.error || "")}</div>
         ${costEstimate(job)}
         ${job.error_action ? `<div class="job-action">${esc(job.error_action)}</div>` : ""}
         ${retry}`
      : `<div class="bar" role="progressbar" aria-label="Processing progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percent}"><i style="width:${percent}%"></i></div>`}
  </article>`;
}

function libraryCard(group) {
  const [current, ...superseded] = group;
  const modern = current.result?.modern_frames ?? Array.isArray(current.result?.visual_preview);
  const frames = (modern ? current.result.visual_preview : current.result?.keyframes) || [];
  const coverFrames = frames.length ? frames : (current.result?.visual_states || []);
  const thumbnail = current.result?.cover ? {file: current.result.cover} : coverFrames[Math.floor(coverFrames.length / 2)];
  const cover = thumbnail
    ? `<img class="thumb" loading="lazy" src="${frameUrl(current.id, thumbnail, modern)}" alt="">`
    : `<div class="thumb empty-thumb">${esc((current.result?.platform || "video").toUpperCase())}</div>`;
  const metadata = [
    clock(current.result?.duration || 0),
    current.options?.outputs?.length < 3 ? current.options.outputs.map(k => ({speech:"Speech", frames:"Frames", ocr:"OCR"})[k]).join(" + ") : `Preview frames: ${current.result?.preview_frame_count ?? frames.length}`,
    dateLabel(current.finished_at || current.created_at),
  ].filter(Boolean).join(" / ");
  return `<article class="pack-entry"><button class="card" data-open="${current.id}">
    ${cover}
    <span class="card-body">
      <span class="card-title">${esc(current.title)}</span>
      <span class="card-meta">${esc(metadata)}</span>
      ${superseded.length ? `<span class="card-older">Older versions: ${superseded.length}</span>` : ""}
    </span>
  </button><div class="pack-selection">${group.map((job, index) => selectionControl(job, "library",
    `${index ? "Older version" : "Current version"} · ${dateLabel(job.finished_at || job.created_at)}`)).join("")}</div></article>`;
}

function frameUrl(jobId, frame, modern = true, collection = null) {
  const file = String(frame.file || "").replaceAll("\\", "/");
  const name = file.split("/").pop();
  const directory = collection || (file.startsWith("visual_states/all/")
    ? "visual_states/all" : modern ? "visual_states/preview" : "keyframes");
  return `/api/jobs/${jobId}/${directory}/${encodeURIComponent(name)}`;
}

function unspokenBadge(frame) {
  const novel = frame.transcript_novelty_char_count;
  if (!Number.isFinite(novel) || novel < 40) return "";
  return `<span class="unspoken">${novel} characters only on screen</span>`;
}

function contentBadge(frame) {
  const labels = {
    caption: "Captions",
    code_ui: "Code / UI",
    document_slide: "Documents / slides",
    textual: "On-screen text",
  };
  const label = labels[frame.content_hint];
  return label ? `<span class="content-hint">${label}</span>` : "";
}

function frameBadges(frame) {
  const kinds = { content: "Screen change", build: "Progressive build", speaker: "Speaker motion", layout: "Camera layout", animation: "Animation", uncertain: "Uncertain change" };
  const kind = kinds[frame.change_kind];
  const capture = Number.isFinite(frame.source_timestamp) && Math.abs(frame.source_timestamp - frame.timestamp) > 0.05
    ? `<span class="content-hint" title="The state starts earlier; this is the actual screenshot time.">Image at ${frame.source_timestamp.toFixed(2)}s</span>` : "";
  return `${capture}${kind ? `<span class="content-hint" title="${esc(frame.change_reason || "")}">${kind}</span>` : ""}${contentBadge(frame)}${unspokenBadge(frame)}`;
}

// Speech this close to a screenshot is shown beside it: long enough to cover
// what is being said while a slide is up, short enough to stay about it.
const SPEECH_WINDOW_SECONDS = 10;

function coveringIndex(times, at) {
  // What is on screen, or being said, at `at`: the last item started by then.
  if (!times.length) return -1;
  let found = 0;
  times.forEach((time, index) => {
    if (Number(time) <= at + 1e-6) found = index;
  });
  return found;
}

function nearbySpeech(segments, at, window = SPEECH_WINDOW_SECONDS) {
  return segments.filter((segment) => {
    const start = Number(segment.start) || 0;
    const end = Number(segment.end ?? segment.start) || start;
    return start <= at + window && end >= at - window;
  });
}

function stateAt(detail, at) {
  // Canonical visual states cover the whole video; previews are only a subset.
  const canonical = detail.states.length > 0;
  const items = canonical ? detail.states : detail.frames;
  const index = coveringIndex(items.map((item) => item.timestamp), at);
  return index < 0 ? null : { item: items[index], collection: canonical ? "visual_states/all" : null };
}

function revealEvidenceRow(row) {
  if (!row) return;
  row.tabIndex = -1;
  row.focus?.({ preventScroll: true });
  row.scrollIntoView?.({ block: "center" });
}

function focusRow(selector, at) {
  for (const row of document.querySelectorAll(".focus")) row.classList.remove("focus");
  const rows = [...document.querySelectorAll(selector)];
  const index = coveringIndex(rows.map((row) => row.dataset.at), at);
  if (index < 0) return null;
  const row = rows[index];
  row.classList.add("focus");
  revealEvidenceRow(row);
  return row;
}

function openFrameContext(at, returnRow = null) {
  const detail = state.detail;
  const found = detail && stateAt(detail, at);
  if (!found) return;
  const { item, collection } = found;
  const label = item.clock || clock(item.timestamp);
  $("frame-dialog-time").textContent = label;
  $("frame-dialog-image").src = frameUrl(detail.job.id, item, detail.modernFrames, collection);
  $("frame-dialog-image").alt = `Frame at ${label}`;
  const complete = detail.job.result?.evidence_pack?.completeness || {};
  $("frame-dialog-ocr").innerHTML = complete.ocr === "skipped" ? `<p class="hint">Screen text was not requested.</p>` : item.text
    ? `<p class="frame-dialog-text">${esc(item.text)}</p>`
    : `<p class="hint">No text was recognized in this frame.</p>`;
  const speech = nearbySpeech(detail.job.transcript || [], at);
  const current = speech.findIndex((segment) =>
    Number(segment.start) <= at && at <= Number(segment.end ?? segment.start));
  $("frame-dialog-transcript").hidden = !detail.job.transcript?.length;
  $("frame-dialog-speech").innerHTML = complete.transcript === "skipped" ? `<p class="hint">Transcript was not requested.</p>` : speech.length
    ? speech.map((segment, index) => `<div class="line${index === current ? " current" : ""}"><span class="ts">${clock(segment.start)}</span><span>${esc(segment.text)}</span></div>`).join("")
    : `<p class="hint">No speech within ${SPEECH_WINDOW_SECONDS} seconds of this frame.</p>`;
  const dialog = $("frame-dialog");
  $("frame-dialog-transcript").onclick = () => {
    dialog.close();
    selectTab("transcript");
    returnRow = focusRow("#pane-transcript .line[data-at]", at);
  };
  if (!dialog.open) {
    dialog.addEventListener("close", () => revealEvidenceRow(returnRow), { once: true });
    dialog.showModal();
  }
}

function showEvidenceAt(kind, at) {
  const isFrame = kind === "ocr";
  selectTab(isFrame ? "frames" : "transcript");
  if (isFrame && state.detail?.states.length) {
    state.detail.frameView = "all";
    renderDetailFrames();
  }
  const selector = isFrame ? "#pane-frames .frame[data-at]" : "#pane-transcript .line[data-at]";
  openFrameContext(at, focusRow(selector, at));
}

function renderDetailFrames() {
  const detail = state.detail;
  if (!detail) return;
  const view = detail.states.length ? detail.frameView : "selected";
  const changes = detail.states.filter((frame) => frame.information_boundary === true);
  const hasClassification = detail.states.some((frame) => typeof frame.information_boundary === "boolean");
  const frames = view === "all" ? detail.states : view === "changes" ? changes : detail.frames;
  const collection = view === "all" || view === "changes" ? "visual_states/all" : null;
  const labels = { all: "all frames", changes: "information changes" };
  const toggleAll = detail.states.length && (view !== "all" || detail.frames.length);
  const description = detail.states.length
    ? `Showing ${labels[view] || "selected frames"} (${frames.length}).`
    : "This pack has no separate list of all frames.";
  $("pane-frames").innerHTML = `<div class="frames-toolbar"><span>${description}</span>
    <div class="frames-options">
      ${hasClassification ? `<button class="secondary compact" id="toggle-information-frames" aria-pressed="${view === "changes"}">Information changes (${changes.length})</button>` : ""}
      ${toggleAll ? `<button class="secondary compact" id="toggle-all-frames">${view === "all" ? "Selected frames only" : `View all frames (${detail.states.length})`}</button>` : ""}
    </div></div>`
    + (frames.map((frame) => `
    <article class="frame" data-at="${Number(frame.timestamp) || 0}">
      <div class="frame-cap"><span class="ts">${esc(frame.clock || clock(frame.timestamp))}</span>${frameBadges(frame)}</div>
      <button class="frame-open" data-context-at="${Number(frame.timestamp) || 0}" aria-label="View on-screen text and nearby speech at ${esc(frame.clock || clock(frame.timestamp))}">
        <img loading="lazy" src="${frameUrl(detail.job.id, frame, detail.modernFrames, collection)}" alt="Visual evidence at ${esc(frame.clock || clock(frame.timestamp))}">
      </button>
      ${frame.text ? `<div class="frame-ocr">${esc(frame.text)}</div>` : ""}
    </article>`).join("") || (view === "changes"
      ? `<p class="hint">No information changes identified.</p>`
      : `<p class="hint">No charts, code, or document screenshots selected. Read the transcript for speech; all sampled frames remain available.</p>`));
  if (toggleAll) {
    $("toggle-all-frames").onclick = () => {
      detail.frameView = view === "all" ? "selected" : "all";
      renderDetailFrames();
    };
  }
  if (hasClassification) {
    $("toggle-information-frames").onclick = () => {
      detail.frameView = view === "changes" ? (detail.frames.length ? "selected" : "all") : "changes";
      renderDetailFrames();
    };
  }
  for (const element of document.querySelectorAll("#pane-frames [data-context-at]")) {
    element.onclick = () => openFrameContext(Number(element.dataset.contextAt));
  }
}

async function openDetail(id, focus = null) {
  const response = await fetch(`/api/jobs/${id}`);
  if (!response.ok) return;
  const job = await response.json();
  state.current = job;
  show("detail");

  const metadata = job.result || {};
  const modernFrames = Array.isArray(metadata.visual_preview);
  const frames = modernFrames ? metadata.visual_preview : (metadata.keyframes || []);
  state.detail = {
    job,
    frames,
    modernFrames,
    states: modernFrames && Array.isArray(metadata.visual_states)
      ? metadata.visual_states.filter((item) => item && item.file)
      : [],
    frameView: frames.length ? "selected" : "all",
  };
  const sourceUrl = /^https?:\/\//i.test(metadata.url || "") ? metadata.url : "";
  $("d-title").textContent = job.title;
  $("d-meta").innerHTML = [
    metadata.platform ? esc(metadata.platform) : null,
    metadata.uploader ? esc(metadata.uploader) : null,
    metadata.duration ? clock(metadata.duration) : null,
    `Preview frames: ${frames.length}`,
    sourceUrl ? `<a href="${esc(sourceUrl)}" target="_blank" rel="noopener">Open source video</a>` : null,
  ].filter(Boolean).join("<span>/</span>");

  if (metadata.evidence_pack) {
    const complete = metadata.evidence_pack.completeness || {};
    const preflight = metadata.preflight || {};
    const ocrWarning = complete.ocr && complete.ocr !== "complete" && complete.ocr !== "skipped"
      ? `<aside class="quality-warning"><strong>Some on-screen text was not recognized</strong><p>All screenshots are retained, but search, notes, and selected frames may miss text. Restart with the latest version, then reprocess, or use the local OCR repair tool to recognize existing screenshots again.</p></aside>`
      : "";
    const noImages = complete.visual_states === "skipped";
    const quick = complete.visual_states === "compact";
    const noSpeech = complete.transcript === "skipped";
    const description = [
      noSpeech ? "" : `${(job.transcript || []).length} speech segments`,
      noImages ? "" : `${state.detail.states.length || frames.length} ${quick ? "quick frames" : "retained frames"}`,
      quick || noImages ? "" : `${frames.length} selected previews`,
    ].filter(Boolean).join(" · ");
    const hint = quick ? "Quick frames can miss brief changes. Select On-screen text to sample more often and search inside slides."
      : noImages ? "Transcript only. No frames were captured."
      : "Open Frames to check the original images. Compact exports may omit screenshots.";
    $("pane-summary").innerHTML = `${ocrWarning}<p class="summary-lead">${description}</p>
    <div class="actions">
      <button class="primary action" id="copy-transcript" ${noSpeech ? "hidden" : ""}>Copy full transcript</button>
      <a class="secondary action" href="/api/jobs/${job.id}/evidence.md" download>Export notes (Markdown)</a>
      <a class="primary action" href="/api/jobs/${job.id}/evidence.zip?profile=${noImages || quick ? "full" : "compact"}" download>${noImages ? "Download transcript pack" : quick ? "Download quick frames (ZIP)" : "Download compact pack (selected screenshots)"}</a>
      ${sourceUrl ? `<a class="secondary action" href="${esc(sourceUrl)}" target="_blank" rel="noopener">Open source video</a>` : ""}
    </div>
    <div class="actions quiet-actions">
      <a class="secondary action" href="/api/jobs/${job.id}/evidence.zip?profile=text" ${noImages || (quick && noSpeech) ? "hidden" : ""} download>Download text-only pack</a>
      <a class="secondary action" href="/api/jobs/${job.id}/evidence.zip?profile=full" ${quick || noImages ? "hidden" : ""} download>Download full pack (all screenshots)</a>
      <button class="secondary action" id="reprocess" ${job.options?.temporary_upload ? "hidden" : ""}>Reprocess</button>
      <button class="secondary action" id="send-kb" ${state.kbInbox ? "" : "hidden"}>Send to knowledge base</button>
    </div>
    <p class="hint">${hint}${job.options?.temporary_upload ? " This upload was temporary. Select the file again to reprocess it." : ""}</p>
    <p id="handoff-status" class="hint"></p>
    <details class="developer">
      <summary>Developer details</summary>
      <div class="pack-overview">
        <div><span>Schema</span><strong>${esc(metadata.evidence_pack.schema?.version || "")}</strong></div>
        <div><span>Transcript</span><strong>${esc(complete.transcript || "unknown")}</strong></div>
        <div><span>OCR</span><strong>${esc(complete.ocr || "unknown")}</strong></div>
        <div><span>Visual states</span><strong>${esc(complete.visual_states || "unknown")}</strong></div>
      </div>
      ${preflight.estimated_canonical_states !== undefined
        ? `<p class="hint">Preflight estimate: ${preflight.estimated_canonical_states} states, ${preflight.estimated_pack_mb} MB.</p>`
        : ""}
      <ul class="developer-links">
        <li><a href="/api/packs/${job.id}" target="_blank" rel="noopener">Evidence Pack summary (JSON)</a></li>
        <li><a href="/api/packs/${job.id}/transcript" target="_blank" rel="noopener">Transcript (JSON)</a></li>
        <li><a href="/api/packs/${job.id}/ocr" target="_blank" rel="noopener">On-screen text (JSON)</a></li>
        <li><a href="/api/packs/${job.id}/timeline" target="_blank" rel="noopener">Visual timeline (JSON)</a></li>
      </ul>
      <p class="hint">Agents can run <code>clipmind mcp</code> to read the local library over stdio MCP.</p>
    </details>`;
    $("reprocess").onclick = () => reprocess(job.id, false);
    $("copy-transcript").disabled = !(job.transcript || []).length;
    $("copy-transcript").onclick = () => copyTranscript(job.transcript || []);
    $("send-kb").onclick = () => sendToKnowledgeBase(job.id);
  } else {
    $("pane-summary").innerHTML = markdown(job.note_markdown || "")
      + `<a class="secondary action" href="/api/jobs/${job.id}/note.md" download>Download legacy Markdown</a>`;
  }

  const completeness = metadata.evidence_pack?.completeness || {};
  for (const tab of document.querySelectorAll("[data-tab]")) {
    tab.hidden = (tab.dataset.tab === "frames" && completeness.visual_states === "skipped")
      || (tab.dataset.tab === "transcript" && completeness.transcript === "skipped");
  }
  renderDetailFrames();

  $("pane-transcript").innerHTML = (job.transcript || []).length
    ? job.transcript.map((segment) => `<div class="line" data-at="${Number(segment.start) || 0}"><span class="ts">${clock(segment.start)}</span><span>${esc(segment.text)}</span></div>`).join("")
    : metadata.evidence_pack?.completeness?.transcript === "skipped" ? `<p class="hint">Transcript was not requested.</p>`
    : `<p class="hint">This media has no speech to transcribe.${metadata.asr_error ? esc(` (${metadata.asr_error})`) : ""}</p>`;

  ClipMindExports.mountTranscript($("pane-transcript"), job);
  $("pane-timeline").innerHTML = timeline(job, frames.length ? frames : state.detail.states, modernFrames);
  for (const element of document.querySelectorAll("#pane-timeline [data-context-at]")) {
    element.onclick = () => openFrameContext(Number(element.dataset.contextAt));
  }
  if (focus && Number.isFinite(focus.at)) showEvidenceAt(focus.kind, focus.at);
  else selectTab("summary");
}

function timeline(job, frames, modernFrames) {
  const visual = frames.map((frame) => ({
    kind: "visual",
    at: Number(frame.timestamp) || 0,
    frame,
  }));
  const speech = (job.transcript || []).map((segment) => ({
    kind: "speech",
    at: Number(segment.start) || 0,
    segment,
  }));
  const events = [...visual, ...speech].sort((a, b) => a.at - b.at || (a.kind === "visual" ? -1 : 1));
  if (!events.length) return `<p class="hint">No timeline events.</p>`;
  return `<div class="timeline">${events.map((event) => {
    if (event.kind === "speech") {
      return `<article class="timeline-row speech-row">
        <time>${clock(event.at)}</time><div><span class="kind">Speech</span><p>${esc(event.segment.text)}</p></div>
      </article>`;
    }
    const frame = event.frame;
    return `<article class="timeline-row visual-row">
      <time>${clock(event.at)}</time><div>
        <span class="kind">Frame</span>${frameBadges(frame)}
        <button class="frame-open" data-context-at="${event.at}" aria-label="View on-screen text and nearby speech at ${clock(event.at)}">
          <img loading="lazy" src="${frameUrl(job.id, frame, modernFrames)}" alt="Visual evidence at ${clock(event.at)}">
        </button>
        ${frame.text ? `<p>${esc(frame.text)}</p>` : ""}
      </div>
    </article>`;
  }).join("")}</div>`;
}

async function copyTranscript(segments) {
  const text = segments.map((segment) => `[${clock(segment.start)}] ${segment.text}`).join("\n");
  try {
    await navigator.clipboard.writeText(text);
    $("copy-transcript").textContent = "Copied";
  } catch (_error) {
    $("handoff-status").textContent = "Clipboard access was not granted by the browser.";
  }
}

async function sendToKnowledgeBase(id) {
  const button = $("send-kb");
  const status = $("handoff-status");
  button.disabled = true;
  status.textContent = "Copying";
  try {
    const response = await fetch(`/api/jobs/${id}/handoff`, { method: "POST" });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Unable to send");
    status.textContent = result.status === "already_present" ? "Already in the knowledge base." : "Sent to the knowledge base Inbox.";
  } catch (error) {
    status.textContent = error.message;
    button.disabled = false;
  }
}

async function reprocess(id, force) {
  try {
    const response = await fetch(`/api/jobs/${id}/reprocess`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force: Boolean(force) }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Unable to reprocess");
    state.jobs.set(result.id, result);
    setMode("inbox");
    render();
  } catch (error) {
    showError(error.message);
    setMode("inbox");
  }
}

function selectTab(name) {
  for (const tab of document.querySelectorAll(".tab")) {
    const selected = tab.dataset.tab === name;
    tab.classList.toggle("active", selected);
    tab.setAttribute("aria-selected", String(selected));
  }
  for (const pane of ["summary", "timeline", "frames", "transcript"]) {
    $(`pane-${pane}`).hidden = pane !== name;
  }
}

function show(view) {
  if (state.view === "detail" && view !== "detail") {
    state.current = state.detail = null;
    for (const pane of document.querySelectorAll(".pane")) pane.innerHTML = "";
    $("frame-dialog-image").removeAttribute("src");
    $("frame-dialog-transcript").onclick = null;
    $("frame-dialog-speech").innerHTML = $("frame-dialog-ocr").innerHTML = "";
  }
  state.view = view;
  $("view-home").hidden = view !== "home";
  $("view-settings").hidden = view !== "settings";
  $("view-detail").hidden = view !== "detail";
  window.scrollTo(0, 0);
}

function setMode(mode) {
  state.mode = mode;
  for (const item of document.querySelectorAll("[data-mode]")) {
    const selected = item.dataset.mode === mode;
    item.classList.toggle("active", selected);
    item.setAttribute("aria-current", selected ? "page" : "false");
  }
  if (mode === "settings") {
    show("settings");
    renderSettings();
  } else {
    show("home");
    render();
    if (mode === "library") $("library-search").focus();
  }
}

function renderSettings() {
  const health = state.health || {};
  const checks = [
    ["yt-dlp", health.yt_dlp, "Download linked media"],
    ["FFmpeg", health.ffmpeg, "Extract audio and frames"],
    [health.asr_provider || "ASR", health.asr, "Transcribe speech", !state.health || health.asr_checking],
    [health.ocr_provider || "OCR", health.ocr, "Recognize on-screen text", !state.health || health.ocr_checking],
    [health.diarization_provider || "Speaker diarization", health.diarization, "Optional speaker labels"],
  ];
  $("settings-grid").innerHTML = checks.map(([name, ready, purpose, checking]) => `
    <article class="setting-row">
      <div><strong>${esc(name)}</strong><span>${esc(purpose)}</span></div>
      <span class="status ${checking ? "" : ready ? "ready" : "missing"}">${checking ? "Checking…" : ready ? "Ready" : "Unavailable"}</span>
    </article>`).join("") + `
    <article class="setting-row wide">
      <div><strong>Supported sources</strong><span>${esc(supportedSourceLabels(health.supported_sources).join(", "))}</span></div>
    </article>
    <article class="setting-row wide">
      <div><strong>Upload limit</strong><span>${esc(health.max_upload_mb || 0)} MB per file</span></div>
    </article>`;
}

function showError(message) {
  $("error").textContent = message;
  $("error").hidden = false;
}

let batchFiles = [];
let busy = false;
const choices = () => [...document.querySelectorAll("#outputs .choices input:checked")].map((x) => x.value);

function pastedLinks(text) {
  // Mirror the share-caption punctuation handled by links.extract_urls.
  const urls = text.match(/https?:\/\/[^\s<>"'，。；！？、（）【】]+/gi) || [];
  return [...new Set(urls.map(url => url.replace(/[。，、；：！？）」』】…,.;:!?)\]}]+$/u, "").replace(/\/+$/, "")))];
}

function fileSize(bytes) {
  const unit = Math.min(3, Math.floor(Math.log(Math.max(1, bytes)) / Math.log(1024)));
  return Number((bytes / 1024 ** unit).toFixed(1)) + " " + ["B", "KiB", "MiB", "GiB"][unit];
}

function refreshBatch() {
  const links = pastedLinks($("input").value);
  const count = links.length + batchFiles.length;
  $("serial-option").hidden = count < 2;
  $("upload-options").hidden = !batchFiles.length;
  if (!batchFiles.length) $("temporary").checked = false;
  $("upload-help").textContent = $("temporary").checked
    ? "The copy is removed even on failure. Select the original again to retry."
    : "A copy stays in this library for retries. Your original stays untouched.";
  const outputs = choices();
  const hosts = new Map();
  for (const link of links) {
    try {
      const host = new URL(link).host.replace(/^www\./, "");
      hosts.set(host, (hosts.get(host) || 0) + 1);
    } catch { /* The server validates each source separately. */ }
  }
  $("batch-list").innerHTML = [...hosts].map(([host, n]) =>
    `<span>${esc(host)} × ${n}</span>`).join("") + batchFiles.map((file, i) =>
    `<button type="button" aria-label="Remove ${esc(file.name)}" data-remove-file="${i}" ${busy ? "disabled" : ""}>${esc(file.name)} · ${fileSize(file.size)} ×</button>`).join("");
  for (const button of document.querySelectorAll("[data-preset]")) {
    button.setAttribute("aria-pressed", String(button.dataset.preset === outputs.join(",")));
  }
  $("output-help").textContent = !outputs.length ? "Select at least one output."
    : outputs.includes("ocr") ? "Screen text keeps its source frames for checking. " +
      (outputs.includes("speech") ? "" : "Speech recognition is off.")
    : outputs.includes("frames") ? "Keeps distinct frames within a budget of 6 per minute (24–720 total). Brief changes can be missed. No OCR."
    : "Audio only. Skips screenshots and on-screen text recognition.";
  $("analyze").disabled = busy || !outputs.length || (!count && !$("input").value.trim());
  $("analyze").textContent = busy ? "Adding…" : count > 1 ? `Extract ${count}` : "Extract";
  $("detected").textContent = count ? `${links.length} link${links.length === 1 ? "" : "s"} · ${batchFiles.length} file${batchFiles.length === 1 ? "" : "s"}` : "Waiting for links or files";
}

function stageFiles(files) {
  if (busy) return;
  // Two recordings in different folders can share name, size and timestamp.
  for (const file of files) if (!batchFiles.includes(file)) batchFiles.push(file);
  $("file-input").value = "";
  refreshBatch();
}

async function analyze() {
  const text = $("input").value.trim();
  const outputs = choices();
  const serial = !$("serial-option").hidden && $("serial").checked;
  const temporary = $("temporary").checked;
  if (busy || !outputs.length || (!text && !batchFiles.length)) return;
  busy = true;
  $("composer").setAttribute("aria-busy", "true");
  for (const id of ["input", "outputs", "choose-file"]) $(id).disabled = true;
  $("error").hidden = true;
  refreshBatch();
  const errors = [];
  let added = 0, reused = 0, skipped = 0;
  if (text) {
    try {
      const response = await fetch("/api/jobs?summary=true", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, outputs, serial }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Unable to submit links");
      for (const job of data.jobs) state.jobs.set(job.id, job);
      reused = data.reused;
      skipped = data.skipped;
      added += data.jobs.length - reused;
      $("input").value = "";
    } catch (error) { errors.push(error.message); }
  }
  // Send one file at a time. Leave failures in the queue for a deliberate retry.
  for (const file of [...batchFiles]) {
    try {
      const limit = state.health?.max_upload_mb;
      if (limit && file.size > limit * 1024 * 1024) throw new Error(`Larger than the ${limit} MiB upload limit.`);
      $("detected").textContent = `Adding ${file.name}`;
      const params = new URLSearchParams({ filename: file.name, outputs: outputs.join(","), serial, temporary });
      const response = await fetch(`/api/uploads?${params}`, {
        method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file,
      });
      const job = await response.json();
      if (!response.ok) throw new Error(job.detail || "Upload failed");
      state.jobs.set(job.id, job);
      batchFiles = batchFiles.filter((other) => other !== file);
      added++;
    } catch (error) { errors.push(`${file.name} — ${error.message}`); }
  }
  busy = false;
  $("composer").setAttribute("aria-busy", "false");
  for (const id of ["input", "outputs", "choose-file"]) $(id).disabled = false;
  refreshBatch();
  if (errors.length) showError(errors.join(" · "));
  else $("detected").textContent = `${added} submitted · ${reused} reused · ${skipped} already running`;
  render();
}

let searchTimer = null;
async function searchEvidence() {
  const query = $("library-search").value.trim();
  state.searchQuery = query;
  if (!query) {
    state.searchResults = [];
    $("search-results").hidden = true;
    $("library").hidden = false;
    render();
    return;
  }
  try {
    const response = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Search failed");
    if (query !== state.searchQuery) return;
    state.searchResults = data.results;
    render();
  } catch (error) {
    showError(error.message);
  }
}

function renderSearchResults() {
  const container = $("search-results");
  $("library").hidden = Boolean(state.searchQuery);
  container.hidden = !state.searchQuery;
  if (!state.searchResults.length) {
    container.innerHTML = `<div class="empty compact-empty"><strong>No matching evidence</strong><p>Try a title, spoken words, or on-screen text.</p></div>`;
    return;
  }
  // Each hit is its own button: it leads to that moment, not just the video.
  container.innerHTML = state.searchResults.map((result) => `<article class="search-card">
    <button class="search-result" data-open="${esc(result.job_id)}">
      <span class="search-title">${esc(result.title)}</span>
      <span class="search-platform">${esc(result.platform)}</span>
    </button>
    ${result.hits.map((hit) => {
      const at = hit.timestamp === null || hit.timestamp === undefined ? "" : Number(hit.timestamp);
      return `<button class="search-hit" data-jump="${esc(result.job_id)}" data-kind="${esc(hit.kind)}" data-at="${at}">
        <time>${clock(hit.timestamp)}</time><span>${esc(hit.text)}</span><span class="hit-kind">${hit.kind === "ocr" ? "On-screen text" : "Speech"}</span>
      </button>`;
    }).join("")}<div class="pack-selection">${(visiblePackGroups().find((group) => group.some((job) => job.id === result.job_id)) || [])
      .map((job, index) => selectionControl(job, "library", `${index ? "Older version" : "Current version"} · ${dateLabel(job.finished_at || job.created_at)}`)).join("")}</div></article>`).join("");
  ClipMindExports.mount(container, state.searchQuery, state.searchResults, clock);
  wireDynamicActions();
}

// Draw attention to a new failure, but leave history folded on startup and
// respect a manual collapse when the same result is delivered again.
function newlyFailed(job) {
  return job.status === "error" && ["queued", "running"].includes(state.jobs.get(job.id)?.status);
}

async function refreshJobs(attempt = 0) {
  try {
    const response = await fetch("/api/jobs?summary=true");
    if (!response.ok) throw new Error(`snapshot failed: ${response.status}`);
    const data = await response.json();
    if (data.jobs.some(newlyFailed)) state.showFailed = true;
    state.jobs.clear();
    for (const job of data.jobs) state.jobs.set(job.id, job);
    state.searchResults = state.searchResults.filter((hit) => state.jobs.has(hit.job_id));
    if (state.view === "home") render();
  } catch (_error) {
    if (attempt >= 3) {
      $("loading").hidden = true;
      showError("Unable to sync task status. Refresh the page.");
      return;
    }
    setTimeout(() => refreshJobs(attempt + 1), 500 * 2 ** attempt);
  }
}

async function refreshHealth() {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (response.ok) {
      const health = await response.json();
      state.health = health;
      state.kbInbox = Boolean(health.knowledge_base_inbox);
      const handoff = $("send-kb");
      if (handoff) handoff.hidden = !state.kbInbox;
      const sourceLabels = supportedSourceLabels(health.supported_sources);
      if (sourceLabels.length) $("source-list").textContent = sourceLabels.join(", ");
      if (state.view === "settings") renderSettings();
    }
  } catch (_error) {
    // Retry an interrupted health request on the next poll.
  }
  if (!state.health || state.health.ocr_checking || state.health.asr_checking) setTimeout(refreshHealth, 1000);
}

$("tabs").onclick = (event) => {
  if (event.target.dataset.tab) selectTab(event.target.dataset.tab);
};
$("failed-toggle").onclick = () => {
  state.showFailed = !state.showFailed;
  render();
};
$("back").onclick = () => setMode("library");
$("back-to-top").onclick = () => {
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
};
window.addEventListener("scroll", updateBackToTop, { passive: true });
window.addEventListener("resize", markClampedTitles);
document.fonts?.ready?.then(markClampedTitles);
$("home-btn").onclick = () => setMode("inbox");
for (const item of document.querySelectorAll("[data-mode]")) {
  item.onclick = () => setMode(item.dataset.mode);
}

$("batch-list").onclick = (event) => {
  const remove = event.target.closest("[data-remove-file]");
  if (!busy && remove) {
    batchFiles.splice(Number(remove.dataset.removeFile), 1);
    refreshBatch();
  }
};
for (const button of document.querySelectorAll("[data-preset]")) {
  button.onclick = () => {
    const values = button.dataset.preset.split(",");
    for (const input of document.querySelectorAll("#outputs .choices input")) input.checked = values.includes(input.value);
    refreshBatch();
  };
}
$("outputs").onchange = refreshBatch;
$("input").addEventListener("input", refreshBatch);
refreshBatch();
$("analyze").onclick = analyze;
$("input").addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key === "Enter") analyze();
});
$("choose-file").onclick = () => $("file-input").click();
$("file-input").onchange = () => stageFiles([...$("file-input").files]);

for (const eventName of ["dragenter", "dragover"]) {
  $("composer").addEventListener(eventName, (event) => {
    event.preventDefault();
    $("composer").classList.add("dragging");
    $("drop-message").hidden = false;
  });
}
for (const eventName of ["dragleave", "drop"]) {
  $("composer").addEventListener(eventName, (event) => {
    event.preventDefault();
    $("composer").classList.remove("dragging");
    $("drop-message").hidden = true;
  });
}
$("composer").addEventListener("drop", (event) => stageFiles([...event.dataTransfer.files]));
$("library-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(searchEvidence, 180);
});

const events = new EventSource("/api/events?summary=true");
events.onmessage = async (event) => {
  const job = JSON.parse(event.data);
  if (job.type === "hello" || job.type === "resync") {
    await refreshJobs();
    return;
  }
  if (!job.id) return;
  if (newlyFailed(job)) state.showFailed = true;
  state.jobs.set(job.id, job);
  if (state.view === "home") render();
};

refreshJobs();
refreshHealth();
