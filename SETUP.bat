@echo off
title lecturecut - Setup
cd /d "%~dp0"

REM --- Guard: catch being run from inside the ZIP -------------------
REM Windows extracts a single .bat to a temp folder when you run it
REM straight out of a zip, so the other files are simply not there.
if exist "requirements.txt" goto filesok
echo.
echo  ================================================
echo    THE ZIP WAS NOT EXTRACTED
echo.
echo    You are running this from inside the zip file,
echo    so the other files are missing.
echo.
echo    Fix it like this:
echo      1. Close this window
echo      2. Right-click  lecturecut.zip
echo      3. Choose  "Extract All..."  then  Extract
echo      4. Open the folder that appears
echo      5. Run this file again FROM THAT FOLDER
echo  ================================================
echo.
pause
exit /b 1
:filesok

set "OFFLINE="
if exist "wheels\*.whl" set "OFFLINE=1"

echo.
echo  ================================================
echo    lecturecut  -  one-time setup
echo  ================================================
echo.
if defined OFFLINE goto sayoffline
echo  This installs everything you need.
echo  Takes 10-20 minutes, downloads about 3 GB.
echo  Leave it running.
goto saydone
:sayoffline
echo  OFFLINE KIT DETECTED
echo.
echo  Everything is already in this folder, so this
echo  will be quick and needs no internet.
echo  Takes about 2-5 minutes.
:saydone
echo.
pause
echo.

echo  [1/4] Checking Python...
set "PY="
py -3.14 --version >nul 2>nul
if not errorlevel 1 set "PY=py -3.14"
if not defined PY goto trypython
goto havepython

:trypython
python --version >nul 2>nul
if not errorlevel 1 set "PY=python"
if not defined PY goto installpython

:havepython
echo        OK
goto checkffmpeg

:installpython
echo.
echo        Python is not installed. Installing it now...
echo        (this part does need internet, just once)
echo.
winget install -e --id Python.Python.3.14 --accept-source-agreements --accept-package-agreements
echo.
echo  ================================================
echo    Python is installed.
echo.
echo    CLOSE THIS WINDOW, then double-click
echo    SETUP.bat again to continue.
echo  ================================================
echo.
pause
exit /b 0

:checkffmpeg
echo  [2/4] Checking ffmpeg...
if exist "bin\ffmpeg.exe" goto bundledffmpeg
where ffmpeg >nul 2>nul
if not errorlevel 1 goto haveffmpeg
echo        Not found. Installing ffmpeg...
winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
where ffmpeg >nul 2>nul
if not errorlevel 1 goto haveffmpeg
echo.
echo  ================================================
echo    ffmpeg is installed.
echo.
echo    CLOSE THIS WINDOW, then double-click
echo    SETUP.bat again to continue.
echo  ================================================
echo.
pause
exit /b 0

:bundledffmpeg
echo        OK - using the copy included in this folder
goto venvstep

:haveffmpeg
echo        OK

:venvstep
echo  [3/4] Creating the Python environment...
if exist ".venv\Scripts\python.exe" goto havevenv
%PY% -m venv .venv
if errorlevel 1 goto failed
:havevenv
echo        OK

echo  [4/4] Installing packages...
echo.
if defined OFFLINE goto offlineinstall

".venv\Scripts\python.exe" -m pip install --upgrade pip wheel --quiet
if errorlevel 1 goto failed
echo        Installing PyTorch with GPU support (this is the big one)...
".venv\Scripts\python.exe" -m pip install torch --index-url https://download.pytorch.org/whl/cu132
if not errorlevel 1 goto torchok
echo        GPU build failed. Installing the CPU build instead...
".venv\Scripts\python.exe" -m pip install torch
if errorlevel 1 goto failed
:torchok
echo        Installing everything else...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
goto installed

:offlineinstall
echo        Installing from the included wheels folder, no internet needed...
".venv\Scripts\python.exe" -m pip install --no-index --find-links wheels --upgrade pip wheel
".venv\Scripts\python.exe" -m pip install --no-index --find-links wheels torch
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --no-index --find-links wheels -r requirements.txt
if errorlevel 1 goto failed

:installed
echo.
".venv\Scripts\python.exe" -c "import torch; print('  GPU detected:', torch.cuda.get_device_name(0)) if torch.cuda.is_available() else print('  No GPU found - it will still work, just slower.')"

echo.
echo  ================================================
echo    SETUP COMPLETE
echo.
echo    Now double-click  DASHBOARD.bat
echo  ================================================
echo.
pause
exit /b 0

:failed
echo.
echo  ================================================
echo    SETUP FAILED
echo.
echo    Scroll up and find the first line that says
echo    ERROR. Send that one line to Claude.
echo  ================================================
echo.
pause
exit /b 1
