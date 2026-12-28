import os
from fastapi import FastAPI
from sqlalchemy import create_engine, text

SERVICE = os.getenv("SERVICE_NAME", "erp-inventory")
DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

app = FastAPI(title=SERVICE, version="0.1.0", docs_url="/docs")

@app.get("/health")
def health():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok", "service": SERVICE, "database": "ok"}

@app.get("/api/v1/meta")
def metadata():
    return {"service": SERVICE, "api_version": "v1", "status": "foundation"}
