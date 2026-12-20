"use strict";
const $ = id => document.getElementById(id);
const cues = [
  [0, "screen", "Queue overview"], [4, "screen", "retry_limit = 1"],
  [7, "speech", "The green switch is ready."], [14, "screen", "Setup"],
  [24, "screen", "queue.push_back(item);"], [27, "speech", "We drain the buffer before shutdown."],
  [36, "screen", "retry_limit = 5"], [44, "screen", "CPU 18%"],
  [44, "speech", "Only 18 percent is in use."], [57, "screen", "End"]
];
const clock = t => t < 60 ? "00:" + String(t).padStart(2, "0") : "01:0" + (t - 60);
let current = 36, filter = "all", timer, study;
function seek(t) {
  current = Number(t);
  $("seek").value = t;
  $("seek").style.setProperty("--at", current * 100 / 64 + "%");
  $("time").textContent = clock(current);
  const frame = cues.filter(([at, kind]) => at <= current && kind === "screen").at(-1);
  const speech = cues.find(([at,kind]) => at <= current && current < at + 3 && kind === "speech");
  $("subtitle").textContent = speech ? speech[2] : "No spoken words at this moment.";
  $("chapter").textContent = "FRAME  /  " + clock(frame[0]);
  const [name, value] = frame[2].split(" = ");
  $("code").textContent = name;
  if (value) {
    const number = document.createElement("strong");
    number.textContent = value;
    $("code").append(" = ", number);
  }
  $("diagram").classList.toggle("after", frame[0] >= 36);
  for (const hit of $("hits").children) {
    if (hit.dataset.time) hit.setAttribute("aria-pressed", String(Number(hit.dataset.time) === current));
  }
}
function pause() {
  clearInterval(timer);
  timer = null;
  $("play").textContent = "▶";
  $("play").setAttribute("aria-label", "Play sample");
}
function search() {
  const q = $("q").value.trim().toLowerCase();
  const matches = cues.filter(([,kind,text]) => (kind === filter || filter === "all") && text.toLowerCase().includes(q));
  $("count").textContent = matches.length + (matches.length === 1 ? " hit" : " hits");
  $("hits").replaceChildren();
  if (!matches.length) $("hits").textContent = "No matching moments. Try another word or choose All.";
  for (const [at, kind, text] of matches) {
    const button = document.createElement("button");
    button.dataset.time = at;
    button.setAttribute("aria-pressed", String(at === current));
    const time = document.createElement("time");
    time.textContent = clock(at);
    const label = document.createElement("span");
    const start = text.toLowerCase().indexOf(q);
    const match = document.createElement("mark");
    match.textContent = text.slice(start, start + q.length);
    label.append(text.slice(0, start), match, text.slice(start + q.length));
    const source = document.createElement("small");
    source.textContent = kind;
    button.append(time, label, source);
    button.onclick = () => {
      pause();
      seek(at);
      if (study) {
        study.clicks++;
        if (at === 36 && kind === "screen") study.retry = true;
        if (at === 27 && kind === "speech") study.buffer = true;
        taskStatus();
      }
      if (innerWidth <= 780) $("stage").scrollIntoView({block: "center"});
    };
    $("hits").append(button);
  }
}
function choose(kind) {
  filter = kind;
  for (const tab of document.querySelectorAll("[data-filter]")) tab.setAttribute("aria-pressed", String(tab.dataset.filter === filter));
  search();
}
for (const tab of document.querySelectorAll("[data-filter]")) tab.onclick = () => choose(tab.dataset.filter);
for (const hint of document.querySelectorAll("#lesson .suggestions button")) {
  hint.onclick = () => {
    $("q").value = hint.textContent;
    choose("all");
    $("hits").firstElementChild?.click();
  };
}
$("q").oninput = search;
$("q").onkeydown = event => {
  if (event.key === "Enter") $("hits").firstElementChild?.click();
};
document.addEventListener("keydown", event => {
  if (event.key === "/" && !event.defaultPrevented && event.target !== $("q") && !$("study").open &&
      (study || $("lesson").contains(event.target))) {
    event.preventDefault();
    $("q").focus();
    $("q").select();
  }
});
$("seek").oninput = event => { pause(); seek(event.target.value); };
$("play").onclick = () => {
  if (timer) return pause();
  if (current === 64) seek(0);
  $("play").textContent = "Ⅱ";
  $("play").setAttribute("aria-label", "Pause sample");
  timer = setInterval(() => { seek(current + 1); if (current === 64) pause(); }, 1000);
};
async function copy(button, text) {
  try {
    await navigator.clipboard.writeText(text);
    const old = button.innerText;
    button.disabled = true;
    button.textContent = "Copied";
    setTimeout(() => { button.disabled = false; button.textContent = old; }, 1400);
  } catch { window.prompt("Copy this text", text); }
}
$("copy").onclick = event => copy(event.target, "Queue maintenance · " + clock(current) + " · " + $("code").textContent + " · " + $("subtitle").textContent);
$("copy-install").onclick = event => copy(event.target, $("command").textContent);
function taskStatus() {
  $("progress").querySelector("span").textContent = !study.retry ? "Find the higher retry limit." :
    !study.buffer ? "Find the line about draining the buffer." : "Both tasks complete.";
}
$("trial").onclick = () => { $("study").returnValue = ""; $("study").showModal(); };
$("study").onclose = () => {
  if ($("study").returnValue !== "start") return;
  pause();
  seek(0);
  $("q").value = "";
  choose("all");
  study = {start: performance.now(), clicks: 0, retry: false, buffer: false};
  taskStatus();
  $("trial").disabled = true;
  $("progress").hidden = false;
  $("sample-demo").scrollIntoView();
};
$("cancel").onclick = () => { study = null; $("progress").hidden = true; $("trial").disabled = false; };
$("finish").onclick = () => {
  const {start, ...data} = study;
  const receipt = {sample: "queue-v1", ...data, seconds: Math.round((performance.now() - start) / 1000)};
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(receipt)], {type:"application/json"}));
  a.download = "clipmind-task.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  $("cancel").click();
};
choose("all");
seek(36);
