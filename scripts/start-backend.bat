@echo off
REM Starts the StayHub API and Django admin on http://localhost:8000 . Keep this window open.
cd /d "%~dp0\..\backend"
call .venv\Scripts\activate.bat
python manage.py migrate --noinput
python manage.py runserver 8000
pause
