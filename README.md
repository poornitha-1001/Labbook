# LabBook
Run: pip install -r requirements.txt, set ADMIN_PASSWORD, then python app.py
Test: python -m unittest -v

Render: New Web Service from your GitHub repo. Build: pip install -r requirements.txt. Start: gunicorn app:app. Add env vars SECRET_KEY and ADMIN_PASSWORD. Admin USN is ADMIN.
Note: the free tier does not keep the SQLite file across restarts.
