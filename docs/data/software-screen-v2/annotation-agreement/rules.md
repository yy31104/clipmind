# Software recording boundary annotation

Review the prepared source in its existing study window. Use source images
only. Sample and inspect the full reviewed window, then use native frames
before and after candidate events to locate the earliest visible completed
result. Record the actual coverage and any parts you could not inspect.
Source clock is elapsed video time from its first presented frame. Keep a
nearby preceding frame or describe it so the event can be audited.

A boundary is a distinct new outcome a viewer would benefit from finding
in the evidence timeline.

- Count an edit when the smallest meaningful unit is complete enough to
  read or use. A finished line, expression, setting, graphic element,
  command or output can count. Successive completed outcomes can count
  when each adds different information.
- Count newly visible rendered content, data, a changed document,
  generated or built result, explicit new failure and durable edits to
  canvas, layer, form, table or terminal. A newly reached view can count
  when it shows previously unavailable result information.
- Exclude incremental keystrokes, transient autocomplete and IME
  candidate menus, pointer motion, caret, selection highlight by itself,
  browsing menus without a committed choice, camera motion, animation
  steps without new outcomes, duplicate views and returning to unchanged
  content. A dialog opening counts only when it first presents new
  result information. A temporary edit that is undone before it becomes
  usable is excluded.
- Count each distinct outcome once. A model- or UI-renderer hint is
  context and does not add a new code edit. If a movement and text
  update serve the same outcome, use the first frame where that outcome
  is visible as one event. Use uncertainty notes for genuinely ambiguous
  candidates and distinguish them from included events.

Write one JSON file per source with case_id, input_sha256,
review_window_seconds, coverage_method, coverage_intervals, events, and
uncertain_events. An event has timestamp_seconds, kind, description,
preceding_frame_seconds, visible_frame_seconds. Use kinds edit, result,
failure, or new_information. Retain useful exact stills independently
only when needed. In the report say AI-assisted annotations; human
review pending. Do not use ClipMind output or other annotations.
