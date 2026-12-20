"use strict";
// This excerpt mirrors docs/data/real-talk-ui-demo.json. Other speech times
// use the one-second resolution shown by the recorded interface.
const sample = [
  {
    "at": 714,
    "kind": "screen",
    "text": "The Three Ownership Types: Function Calls\nPOWER CYCLES\narg'may be accessed but not modified\nfn _borrow（b： &String）｛•・｝\n3903\nPOWER CYCLES"
  },
  {
    "at": 711,
    "kind": "speech",
    "text": "And from these rules, you actually get this motif that gets repeated in Rust,"
  },
  {
    "at": 717,
    "kind": "speech",
    "text": "where you have things that are either move, borrow, or mutable borrow."
  },
  {
    "at": 721.76,
    "kind": "speech",
    "text": "So in the first function there, A is a string that is moved when you make this function call,"
  },
  {
    "at": 726,
    "kind": "speech",
    "text": "which means it's no longer available in the source function."
  },
  {
    "at": 729,
    "kind": "speech",
    "text": "B there is borrowed, which means that we now know that no other part of this program during"
  }
];
const $ = id => document.getElementById(id);
const limit = 100;
let imageTask = Promise.resolve(), imageToken = 0;
let library, matches = [], active, filter, shown, imageURL, readToken = 0;
const clock = value => {
  const ticks = Math.round(value * 100);
  const two = n => String(n).padStart(2, "0");
  const parts = [two(Math.floor(ticks / 6000) % 60), two(Math.floor(ticks / 100) % 60)];
  if (ticks >= 360000) parts.unshift(two(Math.floor(ticks / 360000)));
  return parts.join(":") + (ticks % 100 ? "." + two(ticks % 100) : "");
};

function resetImage() {
  imageToken++;
  $("enlarge").hidden = true;
  $("shot").removeAttribute("src");
  $("large").removeAttribute("src");
  if (imageURL) URL.revokeObjectURL(imageURL);
  imageURL = null;
}

function frameAt(row) {
  if (row.kind === "screen") return row;
  let left = 0, right = library.screens.length;
  while (left < right) {
    const mid = Math.floor((left + right) / 2);
    if (library.screens[mid].at <= row.at) left = mid + 1;
    else right = mid;
  }
  return library.screens[left - 1];
}

function select(row, reveal = false) {
  active = row;
  resetImage();
  $("selected").hidden = !row;
  $("empty").hidden = !!row;
  for (const [i, button] of Array.from($("hits").children).entries())
    button.setAttribute("aria-pressed", String(matches[i] === row));
  if (!row) return;
  $("stamp").textContent = (row.kind === "speech" ? "Speech" : "Screen") + " · " + clock(row.at);
  $("passage").textContent = row.text || "Frame without recognized text";
  const frame = frameAt(row);
  if (!frame || frame.omitted || (library.local && !frame.file)) {
    $("context").textContent = frame?.omitted ? "This text came from a frame omitted in this export." : "No screen image for this moment.";
  } else {
    $("shot").alt = "Evidence at " + clock(frame.at);
    const token = imageToken;
    $("context").textContent = "Loading frame…";
    $("enlarge").classList.toggle("sample", !library.local);
    // Keep at most one decoder busy if the reader moves quickly through hits.
    imageTask = imageTask.then(async () => {
      if (token !== imageToken) return;
      if (frame.file?.size > 32 * 1024 * 1024) throw new Error("Frame too large");
      const image = frame.file?.image ? await frame.file.image() : frame.file;
      if (token !== imageToken) return;
      $("shot").src = image ? (imageURL = URL.createObjectURL(image)) : "../docs/images/real-talk-search.png";
      $("enlarge").hidden = false;
      $("context").textContent = "Frame at " + clock(frame.at) + (library.local ? " · Click to enlarge" : " · Open full search view");
    }).catch(() => {
      if (token === imageToken) $("context").textContent = "The screenshot is too large or damaged. Try the original pack.";
    });
  }
  if (reveal && innerWidth <= 780) $("selected").scrollIntoView({block: "start"});
}

function appendMatches() {
  const fragment = document.createDocumentFragment();
  for (const row of matches.slice(shown, shown + limit)) {
    const hit = document.createElement("button");
    const time = document.createElement("time");
    time.textContent = clock(row.at);
    const label = document.createElement("span");
    const text = row.text || "Frame";
    const term = $("q").value.trim().toLowerCase();
    const offset = text.toLowerCase().indexOf(term);
    if (term && offset >= 0) {
      const match = document.createElement("mark");
      match.textContent = text.slice(offset, offset + term.length);
      label.append(text.slice(Math.max(0, offset - 28), offset), match, text.slice(offset + term.length, offset + term.length + 96));
    } else label.textContent = text.slice(0, 144);
    const kind = document.createElement("small");
    kind.textContent = row.kind;
    hit.setAttribute("aria-pressed", String(active === row));
    hit.append(time, label, kind);
    hit.onclick = () => select(row, true);
    fragment.append(hit);
  }
  $("hits").append(fragment);
  shown = $("hits").children.length;
  $("more").hidden = shown >= matches.length;
}

function search(kind = filter) {
  filter = kind;
  for (const tab of document.querySelectorAll("[data-filter]"))
    tab.setAttribute("aria-pressed", String(filter === tab.dataset.filter));
  const term = $("q").value.trim().toLowerCase();
  matches = library.rows.filter(row => (filter === "all" || row.kind === filter) &&
    (!term || row.text.toLowerCase().includes(term)));
  $("count").textContent = matches.length + (matches.length === 1 ? " hit" : " hits");
  $("hits").replaceChildren();
  shown = 0;
  appendMatches();
  $("hits").scrollTop = 0;
  select(matches[0]);
}

function display(title, rows, local) {
  library = {title, local, rows: rows.sort((a, b) => a.at - b.at),
    screens: rows.filter(row => row.kind === "screen" && !row.omitted)};
  $("origin").textContent = local ? "Local pack" : "39C3 · Talk excerpt";
  $("name").textContent = title;
  $("credit").hidden = local;
  $("reset").hidden = !local;
  $("notice").hidden = true;
  $("q").value = local ? "" : "a string that is moved";
  search("all");
}

function sampleLesson() {
  readToken++;
  display("Xous · A Pure-Rust Rethink of the Embedded Operating System", sample, false);
}

// Only the named text files and images belonging to the selected folder can
// become evidence. Never interpret a path from the manifest as an external URL.
function folderEntries(selected) {
  const files = new Map();
  for (const entry of selected) {
    const path = entry.webkitRelativePath.split("/").slice(1).join("/");
    if (path && !path.includes("..") && !path.includes("\\")) files.set(path, entry);
  }
  return files;
}

async function openPack(files) {
  const names = ["manifest.json", "source.json", "transcript.jsonl", "visual_timeline.jsonl", "ocr.jsonl"];
  if (!names.every(name => files.has(name))) throw new Error("Choose the unzipped folder that directly contains manifest.json.");
  if (files.has("omitted_visual_text.jsonl")) names.push("omitted_visual_text.jsonl");
  if (names.reduce((size, name) => size + files.get(name).size, 0) > 64 * 1024 * 1024)
    throw new Error("This pack has over 64 MiB of text. Use the local ClipMind app to search it.");
  async function rows(name) {
    if (!files.has(name)) return [];
    return (await files.get(name).text()).split("\n").filter(line => line.trim()).map(line => JSON.parse(line));
  }
  const manifest = JSON.parse(await files.get("manifest.json").text());
  if (manifest.schema?.name !== "clipmind-evidence-pack" || manifest.status !== "complete" ||
      !["1.0.0", "1.1.0", "1.2.0", "1.3.0", "1.4.0"].includes(manifest.schema.version))
    throw new Error("A complete ClipMind Evidence Pack is required.");
  const source = JSON.parse(await files.get("source.json").text());
  const text = new Map((await rows("ocr.jsonl")).map(row => [row.id, row.text]));
  const screens = (await rows("visual_timeline.jsonl")).map(row => {
    const image = /^visual_states\/all\/[^/\\]+\.(jpe?g|png)$/i.test(row.file) ? files.get(row.file) : null;
    if (!image) throw new Error("A referenced screenshot is missing. Unzip the complete pack and try again.");
    return {kind:"screen", at:row.start, text:text.get(row.ocr_ref) || "", file:image};
  });
  const speech = (await rows("transcript.jsonl")).map(row => ({kind:"speech", at:row.start, text:row.text}));
  const omitted = (await rows("omitted_visual_text.jsonl")).filter(row => row.text)
    .map(row => ({kind:"screen", at:row.timestamp, text:row.text, omitted:true}));
  const entries = [...screens, ...speech, ...omitted];
  if (entries.some(row => typeof row.text !== "string" || !Number.isFinite(row.at) || row.at < 0))
    throw new Error("Some timestamps or text records are invalid.");
  return [String(source.title || "Untitled video"), entries, true];
}

$("open-zip").onclick = () => $("archive").click();
$("open").onclick = () => $("folder").click();
async function loadFiles(selected, archive) {
  if (!selected.length || !$("reading").hidden) return;
  const token = ++readToken;
  $("open").disabled = $("open-zip").disabled = true;
  $("notice").hidden = true;
  $("reading").hidden = false;
  try {
    if (archive && selected.length !== 1) throw new Error("Open one ZIP at a time.");
    const files = archive ? await ClipMindZip.open(selected[0]) : folderEntries(selected);
    const pack = await openPack(files);
    if (token === readToken) display(...pack);
  } catch (error) {
    if (token === readToken) {
      $("notice").textContent = error.constructor === Error ? error.message : "Could not read the pack. Check that the JSON files are complete.";
      $("notice").hidden = false;
    }
  } finally {
    $("reading").hidden = true;
    $("open").disabled = $("open-zip").disabled = false;
  }
}
$("archive").onchange = $("folder").onchange = async event => {
  const input = event.target;
  await loadFiles(Array.from(input.files), input.id === "archive");
  input.value = "";
};
window.addEventListener("dragover", event => {
  if (!event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = $("reading").hidden ? "copy" : "none";
  if ($("reading").hidden) $("drop").hidden = false;
});
window.addEventListener("dragleave", event => {
  if (!event.relatedTarget) $("drop").hidden = true;
});
window.addEventListener("drop", event => {
  $("drop").hidden = true;
  if (!event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  loadFiles(Array.from(event.dataTransfer.files), true);
});
$("reset").onclick = sampleLesson;
$("q").oninput = () => search();
$("q").onkeydown = event => {
  if (event.key === "Enter" && matches.length) select(matches[0], true);
};
$("clear").onclick = () => { $("q").value = ""; search("all"); $("q").focus(); };
$("more").onclick = appendMatches;
$("enlarge").onclick = () => {
  $("large").src = $("shot").src;
  $("large").alt = $("shot").alt;
  $("zoom").showModal();
};
$("dismiss").onclick = () => $("zoom").close();
$("zoom").onclose = () => $("large").removeAttribute("src");
$("shot").onerror = () => {
  if (!$("shot").hasAttribute("src")) return;
  $("enlarge").hidden = true;
  $("context").textContent = "The screenshot could not be decoded.";
};
$("copy").onclick = async () => {
  const text = [library.title, $("stamp").textContent, active.text].join(" · ");
  try {
    await navigator.clipboard.writeText(text);
    $("copy").textContent = "Copied";
    setTimeout(() => { $("copy").textContent = "Copy citation"; }, 1200);
  } catch { window.prompt("Copy citation", text); }
};
for (const tab of document.querySelectorAll("[data-filter]")) tab.onclick = () => search(tab.dataset.filter);
for (const hint of document.querySelectorAll("[data-term]")) hint.onclick = () => {
  $("q").value = hint.dataset.term;
  search("all");
  $("q").focus();
};
sampleLesson();
