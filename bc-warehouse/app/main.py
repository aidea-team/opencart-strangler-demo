"""Composition root of the Warehouse BC.

This wires the pieces together. Today most pieces are deliberately empty:
there is no persistence adapter (Block 5) and no application logic (Block 4)
— the service only knows how to say it is alive and what contract it will
serve.
"""
from fastapi import FastAPI

from app.routers import articles

SERVICE_NAME = "bc-warehouse"
VERSION = "0.1.0"

app = FastAPI(title="Warehouse BC", version=VERSION)
app.include_router(articles.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": SERVICE_NAME, "version": VERSION}
