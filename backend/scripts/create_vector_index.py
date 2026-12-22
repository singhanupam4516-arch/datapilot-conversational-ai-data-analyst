"""One-time setup script: creates the Atlas Vector Search index used by
vector_store.py (Phase 3/4).

Run this once per environment, after your MongoDB Atlas cluster and
MONGODB_URI are set up, and before you rely on ranked retrieval in chat:

    cd backend
    python scripts/create_vector_index.py

Atlas Vector Search indexes cannot be created through the regular Mongo
shell / plain pymongo `create_index` — they're managed through this
dedicated Search Index API (or equivalently through the Atlas UI: Database
-> your cluster -> Search -> Create Search Index -> JSON Editor, pasting the
`definition` dict this script builds). Index creation is asynchronous on
Atlas's side and can take a minute or two to become queryable; until it
does, app/services/vector_store.py automatically falls back to returning
all of a session's schema chunks unranked, so chat still works meanwhile.

The default embedding model (BAAI/bge-small-en-v1.5) outputs 384-dimension
vectors. If you change EMBEDDING_MODEL_NAME, also set EMBEDDING_DIMENSIONS and a
new VECTOR_INDEX_NAME, because an existing index keeps its old size.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pymongo import MongoClient
from pymongo.operations import SearchIndexModel

from app.config import get_settings

def main() -> None:
    settings = get_settings()
    client = MongoClient(settings.mongodb_uri)
    database = client[settings.mongodb_db_name]
    # Atlas cannot index a collection that does not exist yet, which is the case
    # before the first upload.
    if settings.vector_collection_name not in database.list_collection_names():
        database.create_collection(settings.vector_collection_name)
    collection = database[settings.vector_collection_name]

    existing_names = {idx["name"] for idx in collection.list_search_indexes()}
    if settings.vector_index_name in existing_names:
        print(f"Index '{settings.vector_index_name}' already exists on "
              f"{settings.mongodb_db_name}.{settings.vector_collection_name} — nothing to do.")
        return

    index_model = SearchIndexModel(
        name=settings.vector_index_name,
        type="vectorSearch",
        definition={
            "fields": [
                {
                    "type": "vector",
                    "path": "embedding",
                    "numDimensions": settings.embedding_dimensions,
                    "similarity": "cosine",
                },
                {
                    # Required for the `filter: {"session_id": ...}` clause in
                    # vector_store.retrieve_relevant_context — Atlas rejects a
                    # $vectorSearch filter on any field not indexed as "filter" here.
                    "type": "filter",
                    "path": "session_id",
                },
            ]
        },
    )

    result = collection.create_search_index(model=index_model)
    print(f"Requested index '{result}' on {settings.mongodb_db_name}.{settings.vector_collection_name}.")
    print("Atlas is now building it in the background — this typically takes 30-90 seconds.")
    print("Check status in the Atlas UI (Database -> Search) or by re-running this script.")


if __name__ == "__main__":
    main()
