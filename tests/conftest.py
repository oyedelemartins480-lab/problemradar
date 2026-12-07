import os

import pytest

from radar import db


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("RADAR_STATUS", str(tmp_path / "status.yaml"))
    eng = db.engine(f"sqlite:///{tmp_path / 'test.db'}")
    db.set_engine(eng)
    yield eng
    eng.dispose()
    os.environ.pop("RADAR_SOURCES", None)
