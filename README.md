## GenJudge: AI-Powered Test Case Generator and Code Execution Platform

Demo Link - https://youtu.be/nFxLcYp7Pck?feature=shared

Lightweight coding-judge style web app where you:

- **Write a problem statement** in natural language
- **Generate AI-powered test cases** (with a simple rule-based fallback if no LLM is configured)
- **Edit/add/delete test cases**
- **Write C++ code in a Monaco editor**
- **Compile & run** the code against all test cases
- **See detailed per-test results** (pass/fail, actual vs expected output, compile/runtime/timeout info)

---

### 1. Prerequisites

- **Node.js** 18+ (Next.js 16)
- **Python** 3.10+ (for FastAPI backend)
- **g++** C++ compiler (e.g. via Xcode Command Line Tools on macOS: `xcode-select --install`)
- (Optional) **Ollama** running locally if you want true LLM-based test generation  
  - Install from `https://ollama.com`  
  - Pull a model, e.g. `ollama pull qwen2.5:7b`  
  - Set `OLLAMA_MODEL=qwen2.5:7b` in your shell before starting the backend

Project structure:

- `frontend/` – Next.js + Tailwind + Monaco editor UI
- `backend/` – FastAPI server (test generation + C++ compile/run)

---

### 2. Start the backend (FastAPI)

Open a terminal:

```bash
cd /Users/ayesha/Documents/Testcase/backend

# (Optional but recommended) Create and activate a virtualenv
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install Python dependencies
pip install -r requirements.txt

# Run the FastAPI server
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

The backend will be available at `http://localhost:8000` with:

- `POST /generate-test-cases` – generate test cases from a problem statement  
- `POST /run-code` – compile & run C++ code against test cases (with timeouts)

> **Note:** If `OLLAMA_MODEL` is set and Ollama is running at `http://localhost:11434`, the backend will use it for richer test cases. Otherwise, it falls back to simple, rule-based test generation.

---

### 3. Start the frontend (Next.js)

Open another terminal:

```bash
cd /Users/ayesha/Documents/Testcase/frontend

# Install Node dependencies (already done once, but safe to repeat)
npm install

# Optional: configure backend URL (defaults to http://localhost:8000)
echo 'NEXT_PUBLIC_BACKEND_URL="http://localhost:8000"' > .env.local

# Run the dev server
npm run dev -- --port 3000
```

Then open `http://localhost:3000` in your browser.

---

### 4. Using the app

1. **Enter requirement**  
   - In the **Problem Statement** panel, describe your problem (e.g. “Given two integers a and b, output their sum.”).
   - Click **“Generate test cases”**.  
   - If an LLM is configured via Ollama, it will generate rich functional/boundary/edge cases. Otherwise, a deterministic fallback will create a few basic tests based on your statement.

2. **Review & edit test cases**  
   - In the **Test Cases** panel, you can:
     - Edit **Input**, **Expected output**, and **Description**
     - **Add test** to create new custom tests
     - **Delete** a test row

3. **Write or paste C++ code**  
   - Use the **C++ Code** panel (Monaco editor with C++ syntax highlighting).
   - The starter template is a minimal C++17 `main` function.
   - Your program must:
     - Read from **stdin** (using `cin`)
     - Write to **stdout** (using `cout`)

4. **Run against all test cases**  
   - Click **“Run against tests”**.
   - The backend:
     - Saves your code to `main.cpp`
     - Compiles with `g++ -std=c++17 -O2`
     - Runs the compiled binary once per test case
     - Enforces a timeout (default 2 seconds per test)
   - The **Results** table shows, per test:
     - **Input**
     - **Expected Output**
     - **Actual Output**
     - **Status**: Pass / Fail / Compile error / Runtime error / Timeout
     - Error details for compile/runtime failures

---

### 5. Configuration & safety

- **Timeouts**  
  - Each test run has a configurable `time_limit_seconds` (default: 2.0 seconds) to avoid infinite loops.

- **CORS**  
  - The backend enables CORS for all origins so the frontend can talk to `http://localhost:8000` during development.

- **Languages**  
  - Currently supports **C++** only (`language: "cpp"`).  
  - The architecture is ready to be extended with more languages (Python, Java, etc.) via additional compile/run handlers.

- **Sandboxing (future)**  
  - For real production use, you should run user code in **Docker** or a separate sandboxed environment to fully isolate execution.

---

### 6. Future improvements (planned)

- Docker-based sandbox for fully isolated code execution
- Hidden test cases and scoring
- Multiple language support (Python, Java, C++)
- Problem persistence (save/load problems and solutions)
- Execution metrics (time, memory)
- Leaderboard / contest mode

