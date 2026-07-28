from app.config import get_settings
from app.db.connection import get_connection

def get_db():
    settings = get_settings()
    conn = get_connection(settings.db_path)
    try:
        yield conn
    finally:
        conn.close()
