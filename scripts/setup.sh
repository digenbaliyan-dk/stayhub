#!/usr/bin/env bash
# StayHub one-time setup for macOS and Linux. Run from the stayhub folder: bash scripts/setup.sh
set -e
cd "$(dirname "$0")/.."
cd backend
python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo --if-empty
python manage.py seed_bookings --if-empty
python manage.py seed_housekeeping --if-empty
python manage.py seed_restaurant --if-empty
python manage.py seed_night_audit --if-empty
python manage.py seed_channels --if-empty
python manage.py seed_corporate --if-empty
python manage.py seed_guests --if-empty
python manage.py seed_feedback --if-empty
cd ../frontend
npm install
echo
echo "Setup finished. Start the backend:  cd backend && . .venv/bin/activate && python manage.py runserver"
echo "Start the dashboard in a second terminal:  cd frontend && npm run dev"
