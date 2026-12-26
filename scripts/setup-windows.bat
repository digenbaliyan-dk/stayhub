@echo off
REM ==========================================================
REM  StayHub one-time setup for Windows.
REM  Double-click this file, or run it from the stayhub folder.
REM  Needs Python 3.12+ and Node.js 22+ installed first.
REM ==========================================================
cd /d "%~dp0\.."

echo.
echo [1/4] Creating the Python environment in backend\.venv ...
cd backend
python -m venv .venv || (echo Python was not found. Install it from python.org and tick "Add python.exe to PATH". & pause & exit /b 1)
call .venv\Scripts\activate.bat

echo.
echo [2/4] Installing Python packages ...
python -m pip install --upgrade pip
pip install -r requirements.txt || (pause & exit /b 1)

echo.
echo [3/4] Creating the database and loading the 49 guest houses ...
python manage.py migrate || (pause & exit /b 1)
python manage.py seed_demo --if-empty || (pause & exit /b 1)
python manage.py seed_bookings --if-empty || (pause & exit /b 1)
python manage.py seed_housekeeping --if-empty || (pause & exit /b 1)
python manage.py seed_restaurant --if-empty || (pause & exit /b 1)
python manage.py seed_night_audit --if-empty || (pause & exit /b 1)
python manage.py seed_channels --if-empty || (pause & exit /b 1)
python manage.py seed_corporate --if-empty || (pause & exit /b 1)
python manage.py seed_guests --if-empty || (pause & exit /b 1)
python manage.py seed_feedback --if-empty || (pause & exit /b 1)
cd ..

echo.
echo [4/4] Installing the dashboard (this takes a few minutes) ...
cd frontend
call npm install || (echo Node.js was not found. Install the LTS version from nodejs.org. & pause & exit /b 1)
cd ..

echo.
echo Setup finished. Now double-click scripts\start-backend.bat and scripts\start-frontend.bat
pause
