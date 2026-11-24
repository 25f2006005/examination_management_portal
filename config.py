import os
from pathlib import Path

# Project's root directory
BASE_DIR = Path(__file__).resolve().parent

# Application configuration
class Config:

    # Secret key used for Flask sessions
    SECRET_KEY = os.environ.get(
        "SECRET_KEY",
        "emp-local-development-secret-key"
    )

    # SQLite database location
    DATABASE = BASE_DIR / "instance" / "emp.sqlite3"
