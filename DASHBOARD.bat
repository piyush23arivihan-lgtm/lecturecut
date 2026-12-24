@echo off
title lecturecut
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

echo.
echo   Opening the lecturecut dashboard in your browser...
echo.
echo   KEEP THIS BLACK WINDOW OPEN while you use it.
echo   Close it when you are finished.
echo.

".venv\Scripts\python.exe" -m lecturecut dashboard
goto done

:nosetup
echo.
echo  ================================================
echo    Setup has not finished yet.
echo.
echo    Double-click  SETUP.bat  in THIS SAME FOLDER
echo    and wait until it says SETUP COMPLETE.
echo.
echo    If SETUP.bat already said COMPLETE, then it
echo    ran from a different folder - make sure both
echo    files sit in the same extracted folder.
echo  ================================================
echo.
pause
exit /b 1

:done
echo.
pause
exit /b 0
