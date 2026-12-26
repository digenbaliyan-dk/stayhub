@echo off
REM Starts the StayHub dashboard on http://localhost:3000 . Keep this window open.
REM start-frontend.mjs does the work: it also installs what is missing.
title StayHub dashboard
cd /d "%~dp0"
if not exist "%~dp0start-frontend.mjs" goto :notunzipped
if not exist "%~dp0..\frontend\package.json" goto :notunzipped
node -v >nul 2>nul
if errorlevel 1 goto :nonode
node start-frontend.mjs
pause
exit /b

:notunzipped
echo StayHub files are missing. Right-click the ZIP file, choose "Extract All",
echo then start this file from the extracted stayhub folder.
pause
exit /b 1

:nonode
echo Node.js was not found. Install the LTS version from https://nodejs.org ,
echo then restart the computer and start this file again.
pause
exit /b 1
