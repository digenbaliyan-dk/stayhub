@echo off
REM Starts the StayHub API and Django admin on http://localhost:8000 . Keep this window open.
cd /d "%~dp0\..\backend"
REM A new folder has no Python environment or database yet: do the one-time setup first.
if not exist .venv\Scripts\activate.bat call "%~dp0setup-windows.bat"
cd /d "%~dp0\..\backend"
call .venv\Scripts\activate.bat
REM Adds any Python package a newer StayHub version needs (quick when nothing is missing).
pip install -q --disable-pip-version-check -r requirements.txt
python manage.py migrate --noinput
REM Demo computers only: loads sample bookings once (skipped when there are no demo logins).
python manage.py seed_bookings --if-empty
python manage.py seed_housekeeping --if-empty
python manage.py seed_restaurant --if-empty
python manage.py seed_night_audit --if-empty
python manage.py seed_channels --if-empty
python manage.py seed_corporate --if-empty
python manage.py seed_guests --if-empty
python manage.py seed_feedback --if-empty
python manage.py runserver 8000
pause
