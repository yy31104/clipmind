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

## Slide regression

The same 21 development recordings ran on Mac with Vision and MLX
and on ARM64 CPU Docker with Tesseract and
faster-whisper. Both revisions use the v1.6.0 ranking model.
The Docker pair used the same pinned image with four CPUs, 4 GiB
of memory, and single-threaded Tesseract processes.

| Backend | Revision | Recall | Precision | Code CER | Clock recall | Clock precision |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Mac | v1.6.0 | 90.60% | 63.23% | 11.17% | 12.64% | 8.82% |
| Mac | Candidate | 90.75% | 59.38% | 10.33% | 13.55% | 8.86% |
| Docker | v1.6.0 | 91.64% | 61.22% | 10.29% | 13.26% | 8.86% |
| Docker | Candidate | 89.55% | 56.66% | 10.96% | 14.10% | 8.92% |

The gate allows a drop of at most one percentage point in recall
and precision on each backend. Mac precision dropped
3.85 points. Docker recall changed
-2.09 points and precision changed
-4.56 points. This candidate
missed the release gate.

On Mac, the candidate added 64 predictions and matched one more
change. In the Asahi Linux recording at 100 seconds, the retained
screenshot and OCR stayed identical. A different following frame
lowered the score of that boundary below the stock cutoff.
On Docker, the candidate added 56 predictions and matched 14
fewer changes. Each Docker run retained five OCR failures in b02.

The Mac baseline evaluator wrote all 21 scores before a shell
wrapper parse error. The result and log hashes bind the recovered
report. A Mac pilot without working Vision or Metal and an
interrupted Docker threading pilot are archived with the run logs.
OCR failures in scored runs remain in each case receipt.

[Per-recording counts and run hashes](slide-regression.json) ·
[Exact candidate](https://github.com/yy31104/clipmind/commit/36e40027a16c6fa1f3ad7bec2707620024f8cf8a)
