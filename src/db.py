import os
import sys
from dotenv import load_dotenv

import mysql.connector

def _load_env():
    """Load the .env sitting next to the packaged exe (deployed on the ECS)."""
    if getattr(sys, "frozen", False):
        env = os.path.join(os.path.dirname(sys.executable), ".env")
        if os.path.isfile(env):
            load_dotenv(env)


_load_env()

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "cellmon")
DB_USER = os.getenv("DB_USER", "cellmon")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")


def get_db_connection():
    return mysql.connector.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        use_pure=True,
    )


def request_equipment_data(query):
    """Request equipment data from the database.

    Returns (column_names, rows).
    """
    connection = get_db_connection()
    try:
        cursor = connection.cursor()
        cursor.execute(query)
        results = cursor.fetchall()
        columns = tuple(col[0] for col in cursor.description or ())
        cursor.close()
    finally:
        connection.close()

    return columns, results