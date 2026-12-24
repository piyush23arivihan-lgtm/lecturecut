"""Build an offline install kit.

Run this once on a laptop where lecturecut already works. It produces a folder
containing the app, every Python wheel, and every downloaded AI model. Copy
that folder to another laptop and SETUP.bat installs from it with no internet
and no downloads.

    python tools/make_kit.py [--out PATH] [--cpu] [--skip-wheels] [--skip-models]
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CUDA_INDEX = "https://download.pytorch.org/whl/cu121"

APP_ITEMS = [
    "lecturecut", "wordlists", "tools",
    "requirements.txt", "config.yaml", "pyproject.toml",
    "README.md", "START_HERE.txt",
    "SETUP.bat", "DASHBOARD.bat", "DASHBOARD_LAN.bat", "RUN.bat", "RUN_BATCH.bat",
    "MAKE_KIT.bat",
    "install.sh", "dashboard.sh",
]


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def dir_size(p: Path) -> int:
    if not p.exists():
        return 0
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def venv_python() -> str:
    for cand in (ROOT / ".venv" / "Scripts" / "python.exe",
                 ROOT / ".venv" / "bin" / "python"):
        if cand.exists():
            return str(cand)
    return sys.executable


def prune_duplicate_torch(wheels: Path) -> list[str]:
    """pip pulls a PyPI torch in as a dependency alongside the CUDA build.
    Two multi-GB wheels for the same package is wasted space and makes the
    offline install ambiguous, so drop the non-CUDA one."""
    torch_wheels = sorted(wheels.glob("torch-*.whl"))
    cuda = [w for w in torch_wheels if "+cu" in w.name]
    removed = []
    if cuda:
        for w in torch_wheels:
            if "+cu" not in w.name:
                removed.append(w.name)
                w.unlink()
    return removed


def download_wheels(out: Path, cpu: bool) -> None:
    wheels = out / "wheels"
    wheels.mkdir(parents=True, exist_ok=True)
    py = venv_python()

    print("  Downloading PyTorch...")
    cmd = [py, "-m", "pip", "download", "torch", "-d", str(wheels)]
    if not cpu:
        cmd += ["--index-url", CUDA_INDEX]
    subprocess.run(cmd, check=True)

    print("  Downloading everything else...")
    subprocess.run([py, "-m", "pip", "download", "-r", str(ROOT / "requirements.txt"),
                    "-d", str(wheels)], check=True)

    removed = prune_duplicate_torch(wheels)
    for name in removed:
        print(f"  Removed duplicate non-GPU wheel: {name}")
    print(f"  Wheels: {human(dir_size(wheels))}")


def copy_models(out: Path) -> None:
    src = ROOT / "models"
    if not src.exists() or dir_size(src) < 1_000_000:
        print("  No models downloaded yet on this machine - skipping.")
        print("  (Process one lecture first, then rebuild the kit to include them.)")
        return
    dst = out / "models"
    print(f"  Copying models ({human(dir_size(src))})... this takes a minute")
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def copy_ffmpeg(out: Path) -> bool:
    """Bundle ffmpeg so the target laptop needs no internet for it either."""
    found = {}
    for name in ("ffmpeg", "ffprobe"):
        path = shutil.which(name)
        if path:
            found[name] = Path(path)
    if len(found) < 2:
        print("  ffmpeg/ffprobe not found on PATH - the target laptop will have")
        print("  to install ffmpeg itself (SETUP.bat does that automatically).")
        return False
    binned = out / "bin"
    binned.mkdir(parents=True, exist_ok=True)
    for name, src in found.items():
        shutil.copy2(src, binned / src.name)
    print(f"  Bundled ffmpeg ({human(dir_size(binned))})")
    return True


def copy_app(out: Path) -> None:
    for item in APP_ITEMS:
        src = ROOT / item
        if not src.exists():
            continue
        dst = out / item
        if src.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", ".venv", "reviewed"))
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


KIT_README = """================================================
  lecturecut  -  OFFLINE INSTALL KIT
================================================

This folder installs lecturecut on a laptop with
NO internet and NO downloading.

HOW TO USE IT

  1. Copy this WHOLE folder onto the laptop
     (USB drive or network share is fine).
     Put it somewhere permanent, like D:\\lecturecut

  2. Open the copied folder.

  3. Double-click  SETUP.bat
     It will find the wheels folder and install
     everything from it. Takes 2-5 minutes.

  4. Double-click  DASHBOARD.bat
     Browser opens. Ready to use.

That is all. No internet needed at any point.


WHAT IS IN HERE

  wheels\\    the Python packages
  bin\\       ffmpeg, already included
  models\\    the AI models, already downloaded
  lecturecut\\  the program itself
  SETUP.bat  run this first
  DASHBOARD.bat  run this to work

Read START_HERE.txt for how to actually use it.


NOTE ABOUT GPUs

  This kit was built for NVIDIA GPU laptops.
  It still works on a laptop without one, just
  slower. Nothing to change.
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Build an offline install kit for other laptops.")
    ap.add_argument("--out", default=str(ROOT.parent / "lecturecut_kit"))
    ap.add_argument("--cpu", action="store_true", help="bundle the CPU build of PyTorch (much smaller)")
    ap.add_argument("--skip-wheels", action="store_true")
    ap.add_argument("--skip-models", action="store_true")
    args = ap.parse_args()

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    print(f"\n  Building offline kit in:\n    {out}\n")

    print("  [1/4] Copying the program...")
    copy_app(out)

    print("  [2/4] Bundling ffmpeg...")
    copy_ffmpeg(out)

    if args.skip_wheels:
        print("  [3/4] Skipping wheels.")
    else:
        print("  [3/4] Collecting Python packages...")
        try:
            download_wheels(out, args.cpu)
        except subprocess.CalledProcessError as exc:
            print(f"\n  Could not download the packages: {exc}")
            print("  Check this laptop's internet connection and run again.")
            return 1

    if args.skip_models:
        print("  [4/4] Skipping models.")
    else:
        print("  [4/4] Copying AI models...")
        copy_models(out)

    (out / "READ_ME_FIRST.txt").write_text(KIT_README, encoding="utf-8")

    total = dir_size(out)
    print(f"""
  ================================================
    KIT READY

    {out}

    Total size: {human(total)}

    Copy this whole folder to any laptop,
    then run SETUP.bat inside it.
  ================================================
""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
