"""Composition root of the Warehouse BC.

Wires the pieces together. When the database env (`WAREHOUSE_DB_*`) is present,
the lifespan builds an aiomysql pool + the SQL adapter and registers it as the
repository — the contract routes go live. Without it (the test environment),
the repository stays unwired and the routes report 501, so tests run DB-free.
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import introspection
from app.dependencies import set_article_repository
from app.routers import articles

SERVICE_NAME = "bc-warehouse"
VERSION = "0.2.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = None
    host = os.environ.get("WAREHOUSE_DB_HOST")
    if host:
        # Imported lazily so the test suite never needs aiomysql / a database.
        from adapters.sql import MySQLArticleRepository, create_pool_with_retry, ensure_schema

        pool = await create_pool_with_retry(
            host=host,
            user=os.environ["WAREHOUSE_DB_USER"],
            password=os.environ["WAREHOUSE_DB_PASSWORD"],
            db=os.environ["WAREHOUSE_DB_NAME"],
        )
        await ensure_schema(pool)
        set_article_repository(MySQLArticleRepository(pool))

    yield

    if pool is not None:
        pool.close()
        await pool.wait_closed()


app = FastAPI(title="Warehouse BC", version=VERSION, lifespan=lifespan)
# Lifecycle telemetry for the back office: counts requests/errors, keeps the
# last stack traces. Transparent to the contract routes.
app.middleware("http")(introspection.count_requests)
app.include_router(articles.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": SERVICE_NAME, "version": VERSION}


@app.get("/_introspect")
async def introspect() -> dict:
    """The fleet-wide lifecycle standard. The back office reads this from every
    BC; the shape is identical across services so one console renders them all."""
    return introspection.snapshot(SERVICE_NAME, VERSION)
