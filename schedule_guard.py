"""Decide whether a scheduled run needs to request a Pages render."""
import json
import sys
from datetime import datetime, timezone


def should_dispatch(runs, now):
    hour = now.replace(minute=0, second=0, microsecond=0)
    for run in runs:
        if run["head_branch"] != "gh-pages":
            continue
        if run["status"] != "completed":
            return False
        if run["conclusion"] == "success":
            stamp = datetime.fromisoformat(run["updated_at"].replace("Z", "+00:00"))
            if stamp >= hour:
                return False
    return True


if __name__ == "__main__":
    runs = json.load(sys.stdin)["workflow_runs"]
    print("yes" if should_dispatch(runs, datetime.now(timezone.utc)) else "no")
