"""Vercel entry point for the API (the backend Vercel project, root directory `backend`).

vercel.json sends every request here. The FastAPI app already serves its routes under /api.
DATABASE_URL must point at PostgreSQL (Neon), because Vercel runs many short-lived copies of this
function and each one has its own temporary disk.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if not os.environ.get("DATABASE_URL", "").startswith(("postgres://", "postgresql")):
    raise RuntimeError("Set DATABASE_URL to the Neon PostgreSQL connection string in the Vercel project settings.")
if os.environ.get("AGENCY_SECRET", "demo-only").startswith("demo-only"):
    raise RuntimeError("Set AGENCY_SECRET to a long random value in the Vercel project settings.")

from app.main import app  # noqa: E402,F401
