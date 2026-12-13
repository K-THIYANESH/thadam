# THADAM (FakeHawk) — Step-by-Step Setup Guide

Follow these steps to set up and run the exact same working THADAM configuration on a new machine.

## Prerequisites
- **Python 3.10+** (tested with Python 3.11/3.12)
- **Node.js 18+** and **npm**
- **Git**

---

## 1. Clone the Repository
```bash
git clone <your-repo-url>
cd Thadam
```

---

## 2. Backend Setup
Create and activate a Python virtual environment inside `backend/`:

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Environment Configuration
Copy `.env.example` to `.env` in the project root (optional if using defaults):
```bash
cp .env.example .env
```
By default, `backend/app/core/config.py` is preconfigured with:
- `THADAM_VISUAL_HF_MODEL="Ateeqq/ai-vs-human-image-detector"` (automatically downloaded from HuggingFace on first image inspection and cached locally).
- If you have your own local model weights, set `THADAM_VISUAL_MODEL_PATH=/path/to/model` in `.env`.

### Run Backend Tests
```powershell
# Inside backend/ with .venv activated
python -m pytest -q
```

### Start the Backend Server
```powershell
# Inside backend/ with .venv activated
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
API docs will be available at: http://127.0.0.1:8000/docs

---

## 3. Frontend Setup
Open a new terminal in the project root:
```bash
cd frontend
npm install
npm run build
npm run dev -- --host 127.0.0.1 --port 5173
```
Open the app in your browser at: http://127.0.0.1:5173

---

## 4. Verify It Works
1. Open http://127.0.0.1:5173 and create/sign in to an account.
2. Go to **New Investigation**, upload an AI-generated or real image, and submit.
3. On the **Investigation Results** page:
   - The main view shows the **plain-language verdict** and summary.
   - Click **Technical Details (Model Scores, Forensic Trace & Metadata)** at the bottom to inspect raw model scores, EXIF/ELA signals, and full agent traces.
