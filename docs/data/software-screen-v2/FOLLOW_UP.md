# Software screen follow-up

Eight existing software recordings were annotated in two independent
source-only passes. The passes sampled each study window and used native
before-and-after frames around candidate events. The scoring window and
input digests are unchanged. AI-assisted annotations; human review pending.

## Annotation agreement

| Recording | Initial timing F1 | Clarified timing F1 |
| --- | ---: | ---: |
| GIMP | .933 | |
| Kotlin live coding | .627 | .831 |
| µCAD | .810 | .821 |
| Inkscape | .923 | |
| Emacs and GCC | .861 | .931 |
| SunPinyin | .960 | |
| LibreOffice Calc | 1.000 | |
| Eshell | 1.000 | |

Timing agreement pairs each event at most once, within one second. F1 is
twice the match count divided by the total number of events in both passes.
In the first Emacs and GCC pass, two matching timestamps described different
outputs. The source review found 29 same-outcome matches, giving .806 with
the same denominator. The clarified passes agreed on the outcomes of all 27
timing matches in that recording.

Both passes revisited three recordings under shared rules for completed
edits, rendered results, diagnostics, saves, and exports. Kotlin and µCAD
remained below the .85 per-recording threshold. The remaining disagreements
include whether editor, diagnostic, and rendered states are independently
useful. The grouped model comparison stayed gated on label agreement.
Software-screen ranking remains experimental. [Passes and frame-timing
receipts](annotation-agreement)

## Complete timeline coverage

The existing development extraction saved a screenshot within one second
of 334 of 344 changes on each backend using the original labels. The clock
comparison uses the same number of in-window screenshots per recording.
It averages 256 phases of evenly spaced timestamps with no image input.

| Backend | Screenshot count | Saved-frame recall | Fixed-clock recall | Code CER |
| --- | ---: | ---: | ---: | ---: |
| Mac | 1,535 | 97.09% | 85.27% | 7.77% |
| Docker | 1,520 | 97.09% | 85.18% | 9.83% |

[Coverage counts and clock receipts](paired-capture-clock.json)
