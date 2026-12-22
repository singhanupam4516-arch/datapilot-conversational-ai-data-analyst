"""Shared pytest fixtures: a realistic sample DataFrame, and a fully mocked
MongoDB + Hugging Face environment so the whole API can be exercised with no
external network access — exactly the constraint this test suite runs
under in CI or on a laptop with no Atlas/HF credentials configured yet.
"""
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SAMPLE_CSV = """order_id,region,product,revenue,units_sold,order_date,customer_rating
1,North,Widget A,"1,200.50",12,2024-01-05,4.5
2,South,Widget B,850.00,8,2024-01-06,3.8
3,North,Widget A,,15,2024-01-07,4.2
4,East,Widget C,2300.75,25,2024-01-08,
5,West,Widget B,910.20,9,,4.0
6,South,Widget A,1500.00,,2024-01-10,4.7
7,North,Widget C,,18,2024-01-11,3.5
8,East,Widget A,1750.00,20,2024-01-12,4.1
9,West,,690.00,7,2024-01-13,3.9
10,North,Widget B,1980.40,22,2024-01-14,4.6
"""


@pytest.fixture
def sample_csv_bytes() -> bytes:
    return SAMPLE_CSV.encode("utf-8")


@pytest.fixture
def cleaned_sample_df() -> pd.DataFrame:
    from app.services import data_ingestion
    raw = data_ingestion.load_dataframe("sample.csv", SAMPLE_CSV.encode("utf-8"))
    return data_ingestion.clean_dataframe(raw)


@pytest.fixture
def mocked_app_client():
    """A TestClient wired to a mongomock Atlas database and fake HF calls.

    Yields (client, fakes) where `fakes` is a dict of the fake async
    functions used, in case a test wants to assert how they were called.
    """
    from app import database
    from app.main import app
    from app.services import embedding_service, llm_service

    async def fake_connect():
        mock_client = AsyncMongoMockClient()
        database._state.client = mock_client
        database._state.db = mock_client["datapilot_test"]

    async def fake_close():
        pass

    async def fake_embed_texts(texts):
        return [[0.1] * 8 for _ in texts]

    async def fake_embed_query(text):
        return [0.1] * 8

    async def fake_generate_pandas_code(question, context):
        return "result = df.groupby('region')['revenue'].sum().idxmax()"

    async def fake_phrase_answer(question, result):
        return f"Answer based on: {result}"

    with patch.object(database, "connect_to_mongo", fake_connect), \
         patch.object(database, "close_mongo_connection", fake_close), \
         patch.object(embedding_service, "embed_texts", fake_embed_texts), \
         patch.object(embedding_service, "embed_query", fake_embed_query), \
         patch.object(llm_service, "generate_pandas_code", fake_generate_pandas_code), \
         patch.object(llm_service, "phrase_answer", fake_phrase_answer):
        with TestClient(app) as client:
            yield client
