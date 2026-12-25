"""Entry point of the public API on Vercel (vercel.json): it looks for `app` here."""

from api.public import app

__all__ = ["app"]
