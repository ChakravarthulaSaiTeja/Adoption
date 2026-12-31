"""Marks to Parents — the web app.

On Vercel this file is the entry point (Vercel looks for the `app` variable).
On your own computer:  uvicorn app:app --host 127.0.0.1 --port 8000
"""
from marksapp.web.main import create_app

app = create_app()
