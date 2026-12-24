@echo off
title lecturecut - shared on your network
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

if not exist ".venv\Scripts\python.exe" goto nosetup

echo.
echo  ================================================
echo    SHARED MODE
echo.
echo    Other people on the same WiFi can use this
echo    computer's dashboard from their own browser.
echo.
echo    The address and access code appear below.
echo    Send that whole link to your team.
echo.
echo    KEEP THIS WINDOW OPEN. Closing it stops
echo    everyone, not just you.
echo  ================================================
echo.

".venv\Scripts\python.exe" -m lecturecut dashboard --lan
goto done

:nosetup
echo.
echo  ================================================
echo    Setup has not finished yet.
echo    Double-click SETUP.bat in THIS folder first.
echo  ================================================
echo.
pause
exit /b 1

:done
echo.
pause
exit /b 0
