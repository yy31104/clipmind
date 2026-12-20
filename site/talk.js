"use strict";

(() => {
  const panel = $("demo");
  const player = $("talk-player");
  const clip = player.dataset.clip;
  const video = $("talk-video");
  const seekBar = $("talk-seek");
  const query = $("talk-query");
  const results = $("talk-results");
  const start = Number(seekBar.min), end = Number(seekBar.max);
  const offset = clip ? start : 0;
  const cues = [...xous].sort((a, b) => a.at - b.at);
  const speech = cues.filter(row => row.kind === "speech");
  let current = Number(seekBar.value), filter = "all", active = xous[0];
  const stamp = time => [Math.floor(time / 60), Math.floor(time % 60)]
    .map(n => String(n).padStart(2, "0")).join(":");
  const exact = time => stamp(time) + (time % 1 ? time.toFixed(2).slice(-3) : "");

  function status(text = "") {
    $("talk-status").textContent = text;
    $("talk-status").hidden = !text;
  }

  function display(at) {
    current = Math.max(start, Math.min(end, at));
    const cue = speech.filter(row => row.at <= current).at(-1);
    $("talk-caption").textContent = cue?.text || "The speaker is about to begin.";
    $("talk-time").textContent = video.paused && current === active?.at ? exact(current) : stamp(current);
    seekBar.value = current;
    seekBar.setAttribute("aria-valuetext", stamp(current) + " in the talk");
    seekBar.style.setProperty("--at", (current - start) * 100 / (end - start) + "%");
    player.classList.toggle("before-slide", current < xous[0].at);
  }

  function jump(at) {
    video.pause();
    display(at);
    if (video.readyState >= 1) video.currentTime = current - offset;
  }

  function playing(on) {
    $("talk-play").querySelector("path").setAttribute("d",
      on ? "M4 3h4v14H4z M12 3h4v14h-4z" : "M4 2v16l13-8z");
    for (const id of ["talk-play", "talk-toggle"]) {
      $(id).setAttribute("aria-label", (on ? "Pause" : "Play") + " lecture excerpt");
    }
    player.classList.toggle("playing", on);
  }

  function failed() {
    player.classList.remove("ready");
    playing(false);
    status("Video unavailable. Search still works. Check your connection or open Xous below.");
  }

  // A basic static file server can return the whole MP4 with zero seekable
  // seconds. Buffer just the short local clip so jumps work on those hosts too.
  let pending;
  async function load() {
    if (clip && location.protocol !== "file:") {
      const response = await fetch(clip, {mode: "same-origin", credentials: "omit"});
      if (!response.ok) throw new Error("Missing talk excerpt");
      if (video.src.startsWith("blob:")) URL.revokeObjectURL(video.src);
      video.src = URL.createObjectURL(await response.blob());
    } else {
      // Only a deliberate Play on a source checkout contacts the publisher.
      video.src = clip || player.dataset.online + "#t=" + current + "," + end;
    }
    video.currentTime = current - offset;
  }

  function prepare() {
    pending ??= load().finally(() => { pending = null; });
    return pending;
  }

  async function toggle() {
    if (!video.paused) return video.pause();
    pause();
    if (current >= end - 0.06) jump(start);
    status("Loading the excerpt…");
    try {
      if (!video.src || video.error) await prepare();
      await video.play();
    } catch (error) {
      if (error.name === "NotAllowedError") status("Press Play to start the excerpt.");
      else if (error.name !== "AbortError") failed();
    }
  }

  video.onloadedmetadata = () => { video.currentTime = current - offset; };
  video.onseeked = video.onloadeddata = () => {
    if (video.currentTime + offset >= start - 0.1) player.classList.add("ready");
  };
  video.onplaying = () => { status(); playing(true); };
  video.onpause = () => { if (!video.error) status(); playing(false); };
  video.onerror = failed;
  video.ontimeupdate = () => {
    if (video.seeking || video.paused) return;
    const time = video.currentTime + offset;
    if (time >= end) jump(end);
    else if (time >= start) display(time);
  };
  video.onended = () => { display(end); playing(false); };
  $("talk-toggle").onclick = $("talk-play").onclick = toggle;
  $("talk-sound").onclick = () => {
    video.muted = !video.muted;
    $("talk-sound").setAttribute("aria-label", video.muted ? "Unmute" : "Mute");
    $("waves").setAttribute("d", video.muted ? "M16 9l6 6M16 15l6-6" :
      "M15.5 9a4 4 0 0 1 0 6M18.5 5.5a9 9 0 0 1 0 13");
  };
  seekBar.oninput = () => { active = null; markSelection(); jump(Number(seekBar.value)); };
  $("talk-copy").onclick = event => {
    const at = video.paused && active && Math.abs(current - active.at) < 0.05 ? exact(active.at) : stamp(current);
    const text = active?.kind === "screen" && current === active.at
      ? matchingLine(active) : $("talk-caption").textContent;
    copy(event.currentTarget, "Xous · " + at + " · " + text + "\n" + document.querySelector(".credit a").href);
  };
  $("lesson").ontoggle = () => {
    if ($("lesson").open) video.pause();
    else pause();
  };

  function markSelection() {
    for (const button of results.querySelectorAll("button[data-at]")) {
      button.setAttribute("aria-pressed", String(Number(button.dataset.at) === active?.at));
    }
  }

  function matchingLine(row) {
    const term = query.value.trim().toLowerCase();
    const lines = row.text.split("\n");
    return lines.find(line => line.toLowerCase().includes(term)) || lines[0];
  }

  function search(kind = filter) {
    filter = kind;
    for (const tab of panel.querySelectorAll("[data-kind]")) {
      tab.setAttribute("aria-pressed", String(tab.dataset.kind === filter));
    }
    const term = query.value.trim().toLowerCase();
    const matches = cues.filter(row => (filter === "all" || filter === row.kind)
      && row.text.toLowerCase().includes(term));
    results.replaceChildren();
    $("talk-count").textContent = matches.length + (matches.length === 1 ? " hit" : " hits");
    if (!matches.length) {
      results.textContent = filter === "all" ? "No matches in this excerpt. Try a word above."
        : "No " + filter + " matches. Try All or choose another word.";
    }
    for (const row of matches) {
      const button = document.createElement("button");
      button.dataset.at = row.at;
      const time = document.createElement("time");
      time.textContent = stamp(row.at);
      const source = document.createElement("small");
      source.textContent = row.kind === "screen" ? "Screen" : "Speech";
      const label = document.createElement("span");
      const line = matchingLine(row);
      const pos = line.toLowerCase().indexOf(term);
      const mark = document.createElement("mark");
      mark.textContent = line.slice(pos, pos + term.length);
      label.append(line.slice(0, pos), mark, line.slice(pos + term.length));
      button.append(time, label, source);
      button.onclick = () => {
        active = row;
        markSelection();
        jump(row.at);
        if (innerWidth <= 780) {
          query.blur();
          player.scrollIntoView({block: "center"});
        }
      };
      results.append(button);
    }
    markSelection();
  }

  for (const tab of panel.querySelectorAll("[data-kind]")) tab.onclick = () => search(tab.dataset.kind);
  for (const button of panel.querySelectorAll(".suggestions button")) {
    button.onclick = () => {
      query.value = button.textContent;
      search("all");
      results.firstElementChild?.click();
    };
  }
  query.oninput = () => search();
  query.onkeydown = event => {
    if (event.key === "Enter" && !event.isComposing) results.firstElementChild?.click();
  };
  document.addEventListener("keydown", event => {
    if (event.key === "/" && !event.defaultPrevented && !event.target.matches("input,textarea")
        && !$("study").open && $("progress").hidden) {
      event.preventDefault();
      query.focus();
      query.select();
    }
  });
  search();
  display(current);
  if (clip) {
    $("talk-source").textContent = "36 s · Original timestamps · Plays offline";
    video.preload = "auto";
    prepare().catch(failed);
  }
})();
