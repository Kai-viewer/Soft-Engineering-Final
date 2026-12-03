import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema


@pytest.fixture
def starter(tmp_path, monkeypatch):
    from app.main import create_app
    from app.seed import seed

    test_url = os.getenv("TEST_DATABASE_URL")
    engine = None
    if test_url:
        url = make_url(test_url)
        if url.get_backend_name() != "postgresql":
            raise ValueError("TEST_DATABASE_URL must point to PostgreSQL.")
        engine = create_engine(url)
        schema = f"test_{uuid4().hex}"
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        url = url.update_query_dict({"options": f"-csearch_path={schema}"})
        url = url.render_as_string(hide_password=False)
    else:
        url = f"sqlite:///{tmp_path / 'starter.db'}"

    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    config = Config("alembic.ini")
    try:
        command.upgrade(config, "head")
        app = create_app()
        with TestClient(app) as client:
            seed(app.state.engine, "local-demo-password")
            seed(app.state.engine, "local-demo-password")
            yield client, url
        command.downgrade(config, "base")
    finally:
        if engine is not None:
            with engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
            engine.dispose()
