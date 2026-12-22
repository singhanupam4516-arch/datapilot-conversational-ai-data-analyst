# Run DataPilot on your computer

You need Python 3.11 or newer, Node.js 22 or newer, a free MongoDB Atlas
cluster, and [Ollama](https://ollama.com). Use two terminals.

## 1. Get the model (once)

```
ollama pull qwen2.5-coder:7b
```

This is a 4.7 GB download. On a weaker laptop, pull `qwen2.5-coder:3b`
(1.9 GB) instead and set `LLM_MODELS=qwen2.5-coder:3b` in `backend/.env`.

## 2. Backend (terminal 1)

**Windows PowerShell**

```
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

**macOS or Linux**

```
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Open `backend/.env` and set `MONGODB_URI` to your Atlas connection string. In
Atlas, under Network Access, allow your current IP address. Then run:

```
python scripts/create_vector_index.py
python run.py
```

The first command is needed only once. Check that http://localhost:8000/docs
opens.

## 3. Frontend (terminal 2)

```
cd frontend
npm install
npm run dev
```

Open http://localhost:5173, upload `sample_data/sample_sales_data.csv`, and ask
"Which region had the highest total revenue?" The answer should be North, with
5,881.40.

The first upload is slow because the embedding model is downloaded once. The
first question is slow because Ollama loads the model into memory.

## If something fails

| Message | Fix |
|---|---|
| `No language model answered at http://localhost:11434/v1` | Start Ollama, then run `ollama list` and check that the name matches `LLM_MODELS` |
| `MongoDB is not connected` | Check `MONGODB_URI` and your IP in Atlas, then restart the backend |
| `Could not reach the backend` | Terminal 1 must still be running `python run.py` |
| PowerShell blocks `Activate.ps1` | Run `Set-ExecutionPolicy -Scope Process Bypass`, then try again |
| `Unknown session_id` | The backend restarted, so upload the file again |
