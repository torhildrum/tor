"""
Initialize local PostgreSQL database and create tables from ORM models.
Usage: python backend\scripts\init_db.py

This script will:
- Ensure database exists (connects to `postgres` DB to create if missing)
- Import `app.database` and `app.models` and run `Base.metadata.create_all`

It uses the `DATABASE_URL` environment variable if set, otherwise falls back to:
postgresql://postgres:postgres@localhost:5432/portfolio_tracker
"""
import os
import sys
from urllib.parse import urlparse

# Make `app` package importable
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DEFAULT_DB = "postgresql://postgres:postgres@localhost:5432/portfolio_tracker"
DATABASE_URL = os.getenv('DATABASE_URL', DEFAULT_DB)

print(f"Using DATABASE_URL={DATABASE_URL}")

# Parse database URL
parsed = urlparse(DATABASE_URL)
DB_NAME = parsed.path.lstrip('/') or 'portfolio_tracker'
DB_USER = parsed.username or 'postgres'
DB_PASS = parsed.password or 'postgres'
DB_HOST = parsed.hostname or 'localhost'
DB_PORT = parsed.port or 5432

# Try to import psycopg2
try:
    import psycopg2
except Exception as e:
    print("psycopg2 is not installed. Please run: python -m pip install psycopg2-binary")
    raise

# Connect to default 'postgres' database to create DB if needed
conn = None
try:
    conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, dbname='postgres')
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
    exists = cur.fetchone()
    if not exists:
        print(f"Database '{DB_NAME}' not found. Creating...")
        cur.execute(f"CREATE DATABASE {DB_NAME}")
        print("Database created.")
    else:
        print(f"Database '{DB_NAME}' already exists.")
    cur.close()
finally:
    if conn:
        conn.close()

# Now create tables using SQLAlchemy models
try:
    from app import database, models
    print("Creating tables via SQLAlchemy metadata...")
    models.Base.metadata.create_all(bind=database.engine)
    print("Tables created (if not existing).")
except Exception as e:
    print("Failed to create tables:", e)
    raise
