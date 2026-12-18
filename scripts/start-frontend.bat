@echo off
REM Starts the StayHub dashboard on http://localhost:3000 . Keep this window open.
cd /d "%~dp0\..\frontend"
start "" http://localhost:3000
call npm run dev
pause
