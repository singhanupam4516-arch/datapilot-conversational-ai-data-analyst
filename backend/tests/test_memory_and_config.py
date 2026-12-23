"""Settings aliases and the limits that keep the server inside 512 MB."""
import base64
import struct

import numpy as np
import pandas as pd
import pytest

from app.config import Settings
from app.services import eda_engine, session_store


@pytest.mark.parametrize("name", ["MONGODB_URI", "MONGODB_URL"])
def test_both_database_variable_names_work(monkeypatch, name):
    monkeypatch.delenv("MONGODB_URI", raising=False)
    monkeypatch.delenv("MONGODB_URL", raising=False)
    monkeypatch.setenv(name, "mongodb://example")
    assert Settings(_env_file=None).mongodb_uri == "mongodb://example"


def test_heatmap_of_a_wide_file_stays_small():
    df = pd.DataFrame(np.random.default_rng(0).random((50, 80))).add_prefix("m")
    png = base64.b64decode(eda_engine.generate_correlation_heatmap(df))
    width, height = struct.unpack(">II", png[16:24])
    assert width < 1600 and height < 1600


def test_oldest_session_is_forgotten(monkeypatch):
    monkeypatch.setattr(session_store, "_session_frames", {})
    for number in range(session_store.MAX_SESSIONS + 1):
        session_store.save_dataframe(str(number), pd.DataFrame())
    assert not session_store.has_session("0")
    assert session_store.has_session(str(session_store.MAX_SESSIONS))
