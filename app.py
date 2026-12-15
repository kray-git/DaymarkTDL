"""Vercel Flask entrypoint. Vercel's Python runtime discovers this app instance."""
from backend import create_app

app = create_app()
