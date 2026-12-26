"""Async SQLAlchemy connections with transaction-local tenant context."""

import os
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


def engine(pool=True):
    url = make_url(os.environ["APP_URL"]).set(drivername="postgresql+psycopg")
    if pool:
        return create_async_engine(
            url,
            pool_size=5,
            max_overflow=3,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 3},
        )
    return create_async_engine(
        url, poolclass=NullPool, connect_args={"connect_timeout": 3}
    )


@asynccontextmanager
async def transaction(database, project=None):
    async with database.begin() as connection:
        if project is not None:
            row = await connection.execute(
                text("""select set_config('app.org',organization_id,true),set_config('app.project',id,true)
            from projects where id=:project"""),
                {"project": project},
            )
            if row.first() is None:
                raise LookupError("unknown project")
        yield connection
