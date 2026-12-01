# Portable ASR repeat comparison

The FFT patch was dropped from the minimal candidate. Both builds completed all three 45:32 trials with zero OOM kills. That tie fails the required reduction in kills. The baseline was stable across the 22:46 trials, and all three candidate outputs matched it exactly. All six 45:32 outputs also matched exactly.

| Fixture | Version | Completed | Kernel OOM kills | Median peak (GiB) | Median provider time (s) |
| --- | --- | ---: | ---: | ---: | ---: |
| 22:46 | Baseline | 3/3 | 0 | 3.244 | 212.158 |
| 22:46 | Candidate | 3/3 | 0 | 3.179 | 222.607 |
| 45:32 | Baseline | 3/3 | 0 | 3.980 | 387.433 |
| 45:32 | Candidate | 3/3 | 0 | 3.314 | 432.701 |

The November 29 exploratory run recorded one stock 45:32 OOM. The three direct baseline runs in this comparison each completed. These measurements cover the two specified fixtures.

## All trials

Exit values are child / Docker CLI / container state. The OOM columns report changes in kernel cgroup counters. Docker also reported `OOMKilled=false` for all 12 containers.

| Run | Fixture | Version | Provider (s) | Child (s) | Kernel peak (bytes) | OOM / OOM kill | Exits |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 22:46 | Baseline | 212.158 | 213.33 | 3,483,516,928 | 0 / 0 | 0 / 0 / 0 |
| 1 | 22:46 | Candidate | 208.719 | 209.66 | 3,413,680,128 | 0 / 0 | 0 / 0 / 0 |
| 1 | 45:32 | Baseline | 384.445 | 385.40 | 4,273,889,280 | 0 / 0 | 0 / 0 / 0 |
| 1 | 45:32 | Candidate | 432.701 | 433.71 | 3,703,808,000 | 0 / 0 | 0 / 0 / 0 |
| 2 † | 22:46 | Baseline | 465.825 | 466.93 | 3,630,206,976 | 0 / 0 | 0 / 0 / 0 |
| 2 | 22:46 | Candidate | 234.190 | 235.31 | 3,522,482,176 | 0 / 0 | 0 / 0 / 0 |
| 2 | 45:32 | Baseline | 407.747 | 408.77 | 4,273,696,768 | 0 / 0 | 0 / 0 / 0 |
| 2 | 45:32 | Candidate | 426.676 | 427.62 | 3,514,994,688 | 0 / 0 | 0 / 0 / 0 |
| 3 | 22:46 | Baseline | 194.948 | 195.99 | 3,352,100,864 | 0 / 0 | 0 / 0 / 0 |
| 3 | 22:46 | Candidate | 222.607 | 223.64 | 3,371,880,448 | 0 / 0 | 0 / 0 / 0 |
| 3 | 45:32 | Baseline | 387.433 | 388.64 | 4,276,178,944 | 0 / 0 | 0 / 0 / 0 |
| 3 | 45:32 | Candidate | 436.529 | 437.50 | 3,558,461,440 | 0 / 0 | 0 / 0 / 0 |

† The second 22:46 baseline trial started at 07:51:22 UTC. The host power log records clamshell sleep at 07:52:05 and a full lid wake at 11:25:32. The original container resumed and exited successfully at 11:27:05 with full matching output. The host interval was 3 h 35 min 43 s. The guest recorded 466.93 s for the child, 465.825 s for the provider and 1,322.923 CPU-seconds for the cgroup. The table and median retain that sleep-affected timing.

A separate seed check used two workers with one math thread per worker. The seed check wrote its final log entry at 07:30:55 UTC, 17 seconds into the first 22:46 baseline trial, so that timing includes any contention from the overlap.

## Transcript and timestamp equality

Each row gives the one SHA-256 value shared by all six outputs for that fixture. Complete records include segments, word timestamps and word probabilities.

| Fixture | Hashed output | SHA-256 |
| --- | --- | --- |
| 22:46 · 166 segments, 2,507 words | Full transcript text | d164710322dc5142ab647601ff0a6cb9ab3e549fdcce9b643db10974ef5c2137 |
| 22:46 · 166 segments, 2,507 words | Segment and word text and timing | be2c5a0dc02742bac26bef5e2d69627d21c57e8c172ef1ddf2bb86635e41981d |
| 22:46 · 166 segments, 2,507 words | Complete segment and word records | 142916f92833fa946a5e7d5e965cc3c140e9c932000311a669dc10adf26562c6 |
| 45:32 · 332 segments, 5,018 words | Full transcript text | 72fbb37aee6fac0e4f343ee81e07fa07e53264afff91242ba6085641cc61d947 |
| 45:32 · 332 segments, 5,018 words | Segment and word text and timing | 17f3255e2f1615880b91be39c4c83a78497e64d0563a5f59377c9d78b3c1807c |
| 45:32 · 332 segments, 5,018 words | Complete segment and word records | 94dc40379a27ab07203eca2a87952942b2de6e64ad8fba25da0f1198e990381c |

## Reproduction

On December 1, 2026, the scheduler ran three sequential repeats of baseline 22:46, candidate 22:46, baseline 45:32 and candidate 45:32 under `caffeinate -i`. Each trial started a fresh container and called the real portable provider from a read-only mount of the ClipMind package tree. The baseline was commit `02c842b68e46de7ed46b1d8dbf97f5e191d979c5` and the candidate was `7634390d0d82dd862be22cce2d70b9b3973741e5`.

The pinned Linux arm64 image was `sha256:d19231e1855fde1b456c05b5d1a447a29eaf0cdb5500dfd2baf9085900a02613`. The command used `--pull=never --network none --cpus=4 --memory=4g`, a read-only `clipmind-eval-data` volume, `HF_HUB_OFFLINE=1` and `OPENBLAS_NUM_THREADS=1`. The image left `OMP_NUM_THREADS` unset. The provider ran Faster-Whisper `large-v3-turbo` with VAD and word timestamps enabled. The cgroup reported `memory.max=4294967296` and `memory.swap.max=4294967296`.

Provider time uses the guest monotonic clock around inference, including model initialization. Child time uses guest uptime around the Python subprocess. A shell parent captured `memory.peak` and `memory.events` after the child exited. Each trial retains its launch command, Docker state, CPU and memory records, and full output. [Machine-readable results](summary.json)

The source is *Live Coding for Artists and Designers* by Abe Pazos Solatie, published by c3voc and Chaos West TV under CC BY 4.0. The source MP4 SHA-256 was `0584c10e2c9766425c062fb14ed8d03f508e1adf924ce8c51ab7b23bd01e500d`. FFmpeg 9.0.1 produced both 16 kHz mono PCM WAVs using `-vn -ac 1 -ar 16000 -c:a pcm_s16le`. The 45:32 fixture adds `-stream_loop 1` before the MP4 input. [Recording](https://media.ccc.de/v/lgm-2026-110673-live-coding-for-artists-and-designers) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

| Fixture | Duration (s) | Bytes | WAV SHA-256 |
| --- | ---: | ---: | --- |
| 22:46 | 1366.122188 | 43,716,192 | 4c6fb327cf80edfdc86cd9246b8897069b8ced062ae88ee81f5b62fbd7672e69 |
| 45:32 | 2732.244312 | 87,432,100 | f432829cf001e4f2d79632619ab8cbf906fe23e508b17858913863817986b43b |
