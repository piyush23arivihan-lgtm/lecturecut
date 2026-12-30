"""Write .env.cloudrun.yaml (gitignored) for the Cloud Run worker job from web/.env.local.

    python tools/cloudrun_env.py https://lecturecut.vercel.app

Prints only variable names, never values.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web" / ".env.local"
OUT = ROOT / ".env.cloudrun.yaml"
COPY = ["S3_BUCKET", "S3_REGION", "S3_ENDPOINT", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY"]


def read_env(path: Path) -> dict[str, str]:
    env = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not argv[0].startswith("https://"):
        print(__doc__)
        return 2
    env = read_env(SRC)
    out = {"LECTURECUT_APP_URL": argv[0].rstrip("/"), "LECTURECUT_WORKER_TOKEN": env.get("WORKER_TOKEN", "")}
    out.update({k: env.get(k, "") for k in COPY})
    missing = [k for k, v in out.items() if not v and k != "S3_ENDPOINT"]
    if missing:
        print("missing in web/.env.local: " + ", ".join(missing))
        return 1
    # JSON strings are valid YAML scalars, so values with special characters stay intact.
    OUT.write_text("".join(f"{k}: {json.dumps(v)}\n" for k, v in out.items()), encoding="utf-8")
    print(f"wrote {OUT.name}: " + ", ".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
