// Export extensions run only when the user requests a download.
// Each formatter consumes the same plain rows as the visible search results.
const ClipMindExports = (() => {
  const clean = (text) => String(text ?? "").replace(/[\u0000-\u001f\u007f]+/g, " ").trim();
  const md = (s) => clean(s).replace(/[\\*_\x60~[\]()<>#!|{}$=]/g, "\\$&");
  const tsv = (s) => clean(s).replace(/^[=+@-]/, "'$&").replace(/^"/, '”');
  const formats = new Map();
  function register(id, label, extension, render) {
    if (!/^[a-z-]+$/.test(id) || formats.has(id) || !/^(md|tsv|txt|json)$/.test(extension))
      throw new Error("Invalid search exporter");
    formats.set(id, {label, extension, render});
  }
  register("obsidian", "Obsidian · Markdown", "md", (query, rows) =>
    "# " + md(query) + "\n\n" + rows.map((r) =>
      "- **" + md(r.title) + "** · " + r.time + " · " + r.kind + "\n  > " + md(r.text)
    ).join("\n\n") + "\n");
  register("anki", "Anki · TSV", "tsv", (query, rows) =>
    "#separator:tab\n#html:false\n" + rows.map((r) =>
      [r.title + " · " + r.time + " · " + r.kind + " · " + query + " [" + r.id + "]", r.text]
      .map(tsv).join("\t")).join("\n") + "\n");
  register("json", "JSON", "json", (query, rows) => JSON.stringify({query, rows}, null, 2));
  function download(name, text) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([text], {type: "text/plain;charset=utf-8"}));
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }
  function canTime(segments) {
    return segments.length > 0 && segments.every(({start, end}, i) =>
      Number.isFinite(start) && Number.isFinite(end) && start >= 0 && end > start &&
      (!i || start >= segments[i - 1].start));
  }
  function transcript(format, segments) {
    if (!["txt", "srt", "vtt"].includes(format)) throw new Error("Unknown transcript format");
    if (format !== "txt" && !canTime(segments)) throw new Error("Missing or invalid cue timing");
    const pad = (n, width = 2) => String(n).padStart(width, "0");
    const timestamp = ms => [Math.floor(ms / 3600000), Math.floor(ms / 60000) % 60,
      Math.floor(ms / 1000) % 60].map(n => pad(n)).join(":") +
      (format === "vtt" ? "." : ",") + pad(ms % 1000, 3);
    const lines = segments.filter(segment => clean(segment.text)).map((segment, i) => {
      const speaker = clean(segment.speaker);
      const text = (speaker ? speaker + ": " : "") + clean(segment.text);
      if (format === "txt") return text + "\n";
      const start = Math.round(segment.start * 1000);
      const end = Math.max(start + 1, Math.round(segment.end * 1000));
      const cue = text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
      return (format === "srt" ? (i + 1) + "\n" : "") +
        timestamp(start) + " --> " + timestamp(end) + "\n" + cue + "\n\n";
    });
    return (format === "vtt" ? "WEBVTT\n\n" : "") + lines.join("");
  }
  function mountTranscript(node, job) {
    if (!job.transcript?.length) return;
    const toolbar = document.createElement("div");
    toolbar.className = "composer-actions transcript-exports";
    const choices = document.createElement("select");
    choices.setAttribute("aria-label", "Transcript format");
    choices.add(new Option("Plain text · TXT", "txt"));
    if (canTime(job.transcript)) {
      choices.add(new Option("Subtitles · SRT", "srt"));
      choices.add(new Option("Web captions · VTT", "vtt"));
    }
    const button = document.createElement("button");
    button.className = "secondary compact";
    button.textContent = "Save transcript";
    button.onclick = () => download("clipmind-" + job.id + "." + choices.value,
      transcript(choices.value, job.transcript));
    toolbar.append(choices, button);
    node.prepend(toolbar);
  }
  function mount(node, query, results, clock) {
    const rows = results.flatMap((result) => result.hits.map((hit) => ({
      title: clean(result.title), time: clock(hit.timestamp), seconds: hit.timestamp,
      kind: hit.kind === "ocr" ? "Screen" : "Speech", text: clean(hit.text),
      id: clean(result.job_id + "/" + hit.ref),
    })));
    if (!rows.length) return;
    const toolbar = document.createElement("div");
    toolbar.className = "composer-actions";
    const choices = document.createElement("select");
    choices.setAttribute("aria-label", "Export format");
    for (const [id, format] of formats) choices.add(new Option(format.label, id));
    const button = document.createElement("button");
    button.className = "secondary compact";
    button.textContent = "Export visible hits (" + rows.length + ")";
    button.onclick = () => {
      const format = formats.get(choices.value);
      download("clipmind-search." + format.extension, format.render(query, rows));
    };
    toolbar.append(choices, button);
    node.prepend(toolbar);
  }
  return { register, mount, mountTranscript, transcript, canTime };
})();
