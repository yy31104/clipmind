# Software recording boundary annotation clarifications

Use the original source-only protocol and scoring window. Apply these rules
when reviewing a completed edit, visible output, or reported failure.

- Count a source edit when a complete, usable statement or action adds
  distinct information. A fragment, half-written expression, or placeholder
  is not a completed edit. Keep a native before/after pair that shows what
  became usable.
- For one action shown first in the editor and then in the renderer, count
  its visible result once. Use the first frame where the completed result
  can actually be read or seen. Count a separate alternate result only if
  it settles as a distinct usable state. Exclude brief intermediate
  geometry and diagnostics that disappear as the same input is finished.
- Count a failure when a submitted command or complete operation shows a
  specific new diagnostic. Exclude syntax errors caused by incomplete
  input. Count the same diagnostic once unless a separate action produces
  a distinct outcome.
- In the terminal, use the first frame containing the new readable output.
  Selecting or deselecting existing output, clearing a selection, opening
  an empty prompt, or highlighting a previous command does not change the
  information. Verify that the recorded frame actually contains the stated
  command output or diagnostic.
- A save, export, or publication is a distinct result when the application
  shows an explicit new confirmation, output item, or completed status.
  Opening a menu or starting a task does not establish completion. If a
  later view only repeats the same confirmation, keep the original onset.
- If an outcome cannot be separated from its neighboring edits or cannot
  be bound to source frames, list it as uncertain. Do not infer an onset
  from command sequence, a changed highlight, or a nearby unrelated event.

Write exact elapsed native source times. Keep the earlier independent
annotations intact and record which reviewed windows used this clarification.
