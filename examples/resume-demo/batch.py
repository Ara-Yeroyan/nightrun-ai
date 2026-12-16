"""A fake 30-item batch (0.2 s per item) that saves each finished item and skips saved ones on restart."""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "nightrun"))
from progress import Progress  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "results.jsonl"
with Progress(out) as p:
    skipped = sum(p.done(i) for i in range(30))
    if skipped:
        print(f"resuming: {skipped} items already saved, skipping them")
    try:
        for i in range(30):
            if p.done(i):
                continue
            time.sleep(float(os.environ.get("DEMO_ITEM_SECONDS", "0.2")))  # stands in for real work
            p.write(i, {"answer": i * i})
    except KeyboardInterrupt:
        print(f"stopped: {p.count} items saved, the rest will run next time")
        sys.exit(130)
print(f"done: {p.count} items saved")
