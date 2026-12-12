import json
import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    origins = json.loads(os.getenv("ORIGINS", '["http://127.0.0.1:3000"]'))
    SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key")
    DB_URL = os.getenv("DB_URL", "postgresql+psycopg2://postgres@localhost/blogdb")
    BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    UPLOAD_DIR = os.getenv("UPLOAD_DIR", "uploads")


settings = Settings()
