from .config import get_settings
from .database import Database


database = Database(get_settings().database_path)


def get_database() -> Database:
    return database
