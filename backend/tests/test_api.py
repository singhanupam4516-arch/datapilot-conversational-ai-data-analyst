"""End-to-end API tests against a mocked Atlas + model environment
(see conftest.mocked_app_client) — covers every phase's HTTP contract
without needing real credentials or network access."""
import io


def _upload(client, csv_bytes):
    return client.post("/api/upload", files={"file": ("sample.csv", io.BytesIO(csv_bytes), "text/csv")})


def test_health_check(mocked_app_client):
    response = mocked_app_client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_upload_returns_session_and_column_metadata(mocked_app_client, sample_csv_bytes):
    response = _upload(mocked_app_client, sample_csv_bytes)
    assert response.status_code == 201
    body = response.json()
    assert "session_id" in body
    assert body["row_count"] == 10
    assert {c["name"] for c in body["columns"]} == {
        "order_id", "region", "product", "revenue", "units_sold", "order_date", "customer_rating",
    }


def test_upload_rejects_unsupported_file_type(mocked_app_client):
    response = mocked_app_client.post(
        "/api/upload", files={"file": ("notes.txt", io.BytesIO(b"hello"), "text/plain")}
    )
    assert response.status_code == 400


def test_eda_after_upload(mocked_app_client, sample_csv_bytes):
    session_id = _upload(mocked_app_client, sample_csv_bytes).json()["session_id"]

    response = mocked_app_client.get(f"/api/eda/{session_id}")
    assert response.status_code == 200
    body = response.json()
    assert "revenue" in body["numeric_summary"]
    assert "region" in body["categorical_summary"]
    assert len(body["distribution_charts"]) > 0
    assert body["correlation_heatmap"] is not None


def test_eda_for_unknown_session_is_404(mocked_app_client):
    assert mocked_app_client.get("/api/eda/does-not-exist").status_code == 404


def test_full_conversational_loop(mocked_app_client, sample_csv_bytes):
    session_id = _upload(mocked_app_client, sample_csv_bytes).json()["session_id"]

    chat_response = mocked_app_client.post(
        f"/api/chat/{session_id}", json={"message": "Which region had the highest revenue?"}
    )
    assert chat_response.status_code == 200
    body = chat_response.json()
    assert body["result"] == "North"
    assert "generated_code" in body
    assert "answer" in body

    history_response = mocked_app_client.get(f"/api/sessions/{session_id}/history")
    assert history_response.status_code == 200
    assert len(history_response.json()["messages"]) == 1


def test_chat_rejects_empty_message(mocked_app_client, sample_csv_bytes):
    session_id = _upload(mocked_app_client, sample_csv_bytes).json()["session_id"]
    response = mocked_app_client.post(f"/api/chat/{session_id}", json={"message": ""})
    assert response.status_code == 422


def test_chat_for_unknown_session_is_404(mocked_app_client):
    response = mocked_app_client.post("/api/chat/does-not-exist", json={"message": "hi"})
    assert response.status_code == 404


def test_chat_works_when_embeddings_are_unavailable(mocked_app_client, sample_csv_bytes, monkeypatch):
    from app.services import embedding_service, llm_service

    async def broken(_):
        raise RuntimeError("model download failed")

    seen = []

    async def capture(question, context):
        seen.append(context)
        return "result = df['revenue'].max()"

    monkeypatch.setattr(embedding_service, "embed_texts", broken)
    monkeypatch.setattr(embedding_service, "embed_query", broken)
    monkeypatch.setattr(llm_service, "generate_pandas_code", capture)
    session_id = _upload(mocked_app_client, sample_csv_bytes).json()["session_id"]
    reply = mocked_app_client.post(f"/api/chat/{session_id}", json={"message": "Highest revenue?"})
    assert reply.status_code == 200, reply.text
    assert "Column 'revenue'" in seen[0]
