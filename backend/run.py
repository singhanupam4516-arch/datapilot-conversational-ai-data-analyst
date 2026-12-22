"""Local dev entrypoint: `python run.py` starts the API with autoreload.

Equivalent to running `uvicorn app.main:app --reload` directly, kept as a
convenience script for anyone who just wants to double-click / `python run.py`.
"""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
