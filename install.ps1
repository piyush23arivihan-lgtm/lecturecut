# One-shot setup for Windows with an NVIDIA GPU. Run in PowerShell.
$ErrorActionPreference = "Stop"

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  Write-Host "Install ffmpeg first:  winget install Gyan.FFmpeg" -ForegroundColor Red
  exit 1
}

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip wheel

# CUDA 12.1 build of torch - change cu121 if your driver needs another.
pip install torch --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements.txt

Write-Host ""
Write-Host "Done. Activate with:  .\.venv\Scripts\Activate.ps1"
Write-Host "Then:                 python -m lecturecut --help"
