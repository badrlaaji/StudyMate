"""Entry point of the public API on Vercel, which looks for `app` here."""

from api.public import app

__all__ = ["app"]
