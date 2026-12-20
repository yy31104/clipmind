"""Summarize local, opt-in task receipts without storing any participant identifiers."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import median


def summarize(folder: Path, *, invited: int, abandoned: int) -> dict:
    if min(invited, abandoned) < 0:
        raise ValueError("Counts cannot be negative")
    attempts = []
    assisted = 0
    durations = []
    for group in ("solo", "assisted"):
        directory = folder / group
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("Create both solo and assisted directories")
        for path in directory.glob("*.json"):
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024:
                raise ValueError("Expected a small local task receipt")
            receipt = json.loads(path.read_bytes())
            if (not isinstance(receipt, dict)
                    or set(receipt) != {"sample", "retry", "buffer", "clicks", "seconds"}
                    or receipt["sample"] != "queue-v1"
                    or not all(type(receipt[k]) is bool for k in ("retry", "buffer"))
                    or not all(type(receipt[k]) is int and receipt[k] >= 0 for k in ("clicks", "seconds"))
                    or receipt["clicks"] < receipt["retry"] + receipt["buffer"]):
                raise ValueError("Unexpected task receipt. Check the original download.")
            attempts.append(receipt)
            if group == "assisted":
                assisted += 1
            elif receipt["retry"] and receipt["buffer"]:
                durations.append(receipt["seconds"])
    started = len(attempts) + abandoned
    if invited < started:
        raise ValueError("More trials than invitations. Check for duplicate receipts.")
    return {
        "invited": invited, "started": started, "abandoned": abandoned,
        "assisted_receipts": assisted, "unaided_both": len(durations),
        "retry_hits": sum(row["retry"] for row in attempts),
        "buffer_hits": sum(row["buffer"] for row in attempts),
        "unaided_both_fraction": len(durations) / started if started else None,
        "unaided_success_median_seconds": median(durations) if durations else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--invited", type=int, required=True)
    parser.add_argument("--abandoned", type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(summarize(args.folder, invited=args.invited, abandoned=args.abandoned), indent=2))
