# Results by query intent

Ranks count distinct source intervals in returned order. Each cell shows base → candidate. A dash means no supported jump. For negatives, **false** means at least one jump and **clear** means none. OCR errors are scored against the original card. Times are seconds. The scoring tolerance is ±5 seconds.

See the four report JSON files for exact hit order, snippets, timestamps and individual lookup durations.

## Development

| Recording | Query | Expected source | Interval | Speech | OCR | Combined |
|---|---|---|---:|---:|---:|---:|
| queue-lab | `retry_limit` | ocr | 36–38 | – → – | – → 2 | – → 2 |
| queue-lab | `push_back(` | ocr | 24–26 | – → – | 1 → 1 | 1 → 1 |
| queue-lab | `drain the buffer` | transcript | 27–30 | 1 → 1 | – → – | 1 → 1 |
| queue-lab | `green switch` | transcript | 7–9 | 2 → 2 | – → – | 2 → 2 |
| queue-lab | `18 percent` | transcript | 44–46 | 1 → 1 | – → – | 1 → 1 |
| queue-lab | `CPU 18%` | ocr | 44–46 | – → – | – → – | – → – |
| queue-lab | `CPU 81%` | absent | – | clear → clear | **false** → **false** | **false** → **false** |
| queue-lab | `crystal jellyfish` | absent | – | clear → clear | clear → clear | clear → clear |
| harbor | `berth` | ocr | 32–34 | – → – | – → 2 | – → 2 |
| harbor | `tide` | ocr | 32–34 | – → – | – → 2 | – → 2 |
| harbor | `4.7 m` | ocr | 32–34 | – → – | 1 → 1 | 1 → 1 |
| harbor | `night ferry` | transcript | 19–21 | 1 → 1 | – → – | 1 → 1 |
| harbor | `green switch` | transcript | 5–7 | 1 → 1 | – → – | 1 → 1 |
| harbor | `gate nine` | either | 51–53 | 1 → 1 | 1 → 1 | 1 → 1 |
| harbor | `ferry cancelled` | absent | – | clear → clear | clear → clear | clear → clear |
| arrays | `snapshot` | transcript | 34–36 | 1 → 1 | – → – | – → 3 |
| arrays | `snapshot[` | ocr | 53–55 | – → – | – → 3 | – → 3 |
| arrays | `!=` | ocr | 17–19 | – → – | 1 → 1 | 1 → 1 |
| arrays | `x++` | ocr | 46–48 | – → – | 1 → 1 | 1 → 1 |
| arrays | `rotate twice` | transcript | 50–52 | 1 → 1 | – → – | 1 → 1 |
| arrays | `x--` | absent | – | clear → clear | clear → clear | clear → clear |
| colors | `gamma` | ocr | 32–34 | – → – | 4 → 4 | 4 → 4 |
| colors | `1.5` | ocr | 19–21 | – → – | 1 → 1 | 1 → 1 |
| colors | `neutral point` | transcript | 24–26 | 1 → 1 | – → – | 1 → 1 |
| colors | `contrast` | either | 42–44 | 1 → 1 | 1 → 1 | 1 → 1 |
| colors | `alpha channel` | absent | – | clear → clear | clear → clear | clear → clear |

## Held recordings

| Recording | Query | Expected source | Interval | Speech | OCR | Combined |
|---|---|---|---:|---:|---:|---:|
| thermostat | `target` | ocr | 35–37 | – → – | – → 2 | – → 2 |
| thermostat | `22 C` | ocr | 35–37 | – → – | 1 → 1 | 1 → 1 |
| thermostat | `relay is open` | transcript | 4–6 | 1 → 1 | – → – | 1 → 1 |
| thermostat | `seven minutes` | transcript | 26–28 | 1 → 1 | – → – | 1 → 1 |
| thermostat | `eleven volts` | transcript | 49–51 | 1 → 1 | – → – | 1 → 1 |
| thermostat | `11 V` | ocr | 49–51 | – → – | – → – | – → – |
| thermostat | `17 V` | absent | – | clear → clear | **false** → **false** | **false** → **false** |
| thermostat | `water pressure` | absent | – | clear → clear | clear → clear | clear → clear |
| iterator | `delta` | transcript | 39–41 | 1 → 1 | – → – | – → 2 |
| iterator | `delta =` | ocr | 48–50 | – → – | – → 2 | – → 2 |
| iterator | `->` | ocr | 14–16 | – → – | 1 → 1 | 1 → 1 |
| iterator | `p()` | ocr | 24–26 | – → – | 1 → 1 | 1 → 1 |
| iterator | `relay is open` | transcript | 9–11 | 2 → 2 | – → – | 2 → 2 |
| iterator | `next value` | transcript | 28–30 | 1 → 1 | – → – | 1 → 1 |
| iterator | `q()` | absent | – | clear → clear | clear → clear | clear → clear |
| revenue | `Forecast` | ocr | 34–36 | – → – | – → 2 | – → 2 |
| revenue | `488k` | ocr | 34–36 | – → – | 1 → 1 | 1 → 1 |
| revenue | `imports` | transcript | 25–27 | 1 → 1 | – → – | 1 → 1 |
| revenue | `ledger` | either | 56–58 | 1 → 1 | 1 → 1 | 1 → 1 |
| revenue | `900k` | absent | – | clear → clear | clear → clear | clear → clear |
| garden | `sample` | ocr | 43–45 | – → – | 4 → 4 | 4 → 4 |
| garden | `sample C` | ocr | 29–31 | – → – | 1 → 1 | 1 → 1 |
| garden | `tray stays` | transcript | 22–24 | 1 → 1 | – → – | 1 → 1 |
| garden | `dry seeds` | transcript | 4–6 | 1 → 1 | – → – | 1 → 1 |
| garden | `lilac` | absent | – | clear → clear | clear → clear | clear → clear |
