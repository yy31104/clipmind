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
      const data = new Blob([format.render(query, rows)], { type: "text/plain;charset=utf-8" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(data);
      link.download = "clipmind-search." + format.extension;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    };
    toolbar.append(choices, button);
    node.prepend(toolbar);
  }
  return { register, mount };
})();
