@echo off
title lecturecut - Build offline kit
cd /d "%~dp0"

if exist "requirements.txt" goto filesok
echo.
echo  The zip was not extracted. Right-click the zip,
echo  choose "Extract All...", then run this from the
echo  folder that appears.
echo.
pause
exit /b 1
:filesok

if exist ".venv\Scripts\python.exe" goto ready
echo.
echo  ================================================
echo    Run SETUP.bat first.
echo.
echo    Build the kit on a laptop where lecturecut
echo    ALREADY WORKS - that is what gets copied.
echo  ================================================
echo.
pause
exit /b 1

:ready
echo.
echo  ================================================
echo    BUILD AN OFFLINE INSTALL KIT
echo  ================================================
echo.
echo   This makes a folder you can copy to any other
echo   laptop. On that laptop there is no download
echo   and no internet needed - just SETUP.bat.
echo.
echo   The kit will be a few GB. Put it on a USB
echo   drive or a shared network folder.
echo.
echo   TIP: process one lecture BEFORE building the
echo   kit, so the AI models are included too.
echo.
pause
echo.

".venv\Scripts\python.exe" tools\make_kit.py %*
if errorlevel 1 goto failed
echo.
pause
exit /b 0

:failed
echo.
echo  Kit build failed. Send the error above to Claude.
echo.
pause
exit /b 1
