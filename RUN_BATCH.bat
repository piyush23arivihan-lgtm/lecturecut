@echo off
title lecturecut - Batch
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
if not exist ".venv\Scripts\python.exe" goto nosetup

set "TARGET=%~1"
if not "%TARGET%"=="" goto gotpath

echo.
echo  ================================================
echo    lecturecut  -  ALL lectures
echo  ================================================
echo.
echo   Drag the folder that CONTAINS all your lecture
echo   folders onto RUN_BATCH.bat
echo.
echo   Example - drag  D:\raw  which holds:
echo       D:\raw\ch12\  part1.mp4  part2.mp4
echo       D:\raw\ch13\  part1.mp4
echo.
echo   Or paste that folder path here:
echo.
set /p "TARGET=  Path: "
if not defined TARGET goto nothing
call :unquote %TARGET%

:gotpath
if not exist "%TARGET%" goto notfound

set "OUT=%~dp0reviewed"
echo.
echo  ------------------------------------------------
echo   Lectures in: %TARGET%
echo   Results: %OUT%
echo  ------------------------------------------------
echo.
echo   The FIRST run also downloads the AI models
echo   (about 2 GB). Later runs skip that.
echo.
echo   This runs a long time. Safe to leave overnight.
echo   Safe to close any time - progress is saved.
echo   Just run it again to carry on.
echo.

".venv\Scripts\python.exe" -m lecturecut --batch "%TARGET%" -o "%OUT%"
if errorlevel 1 goto failed

echo.
echo  ================================================
echo    DONE
echo.
echo    Opening your results folder now.
echo    Open the file ending in  _report.html  first.
echo  ================================================
start "" "%OUT%"
echo.
pause
exit /b 0

:unquote
set "TARGET=%*"
set "TARGET=%TARGET:"=%"
goto :eof

:nosetup
echo.
echo  Setup has not been run yet.
echo  Double-click SETUP.bat first.
echo.
pause
exit /b 1

:notfound
echo.
echo  Could not find: %TARGET%
echo.
pause
exit /b 1

:nothing
echo.
echo  Nothing entered.
echo.
pause
exit /b 1

:failed
echo.
echo  ================================================
echo    IT STOPPED WITH AN ERROR
echo.
echo    Scroll up, find the first line saying ERROR,
echo    and send that one line to Claude.
echo  ================================================
echo.
pause
exit /b 1
