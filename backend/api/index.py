import sys
from pathlib import Path

# Ensure backend directory is in Python path for Vercel Serverless environment
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Expose FastAPI application instance for Vercel
from app.main import app
