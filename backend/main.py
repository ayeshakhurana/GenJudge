from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional, Literal
import os
import subprocess
import tempfile
import textwrap
import json
import sys
from dotenv import load_dotenv


class TestCase(BaseModel):
    input: str
    expected_output: str
    description: Optional[str] = None


class GenerateRequest(BaseModel):
    problem_statement: str


class GenerateResponse(BaseModel):
    test_cases: List[TestCase]


class RunCodeRequest(BaseModel):
    code: str
    language: Literal["cpp"] = "cpp"
    test_cases: List[TestCase]
    time_limit_seconds: float = 2.0


class TestCaseResult(BaseModel):
    input: str
    expected_output: str
    actual_output: Optional[str]
    passed: bool
    compile_error: Optional[str] = None
    runtime_error: Optional[str] = None
    timeout: bool = False


class RunCodeResponse(BaseModel):
    results: List[TestCaseResult]


class ProblemSpecRequest(BaseModel):
    problem_statement: str


class ProblemSpecResponse(BaseModel):
    title: str
    summary: str
    input_format: str
    output_format: str
    constraints: str
    edge_cases: List[str]
    tags: List[str]
    difficulty: str
    notes: Optional[str] = None


class HintRequest(BaseModel):
    problem_statement: str
    code: str
    language: Literal["cpp"] = "cpp"
    test_case: TestCase
    result: TestCaseResult


class HintResponse(BaseModel):
    summary: str
    hints: List[str]
    possible_bug_locations: Optional[str] = None
    reference_idea: Optional[str] = None


# Load environment variables from a local .env file if present
load_dotenv()

app = FastAPI(title="AI-Powered Test Case Generator and Code Runner")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def call_ollama_for_test_cases(problem_statement: str) -> Optional[List[TestCase]]:
    """
    Optional integration with a local Ollama server.

    Expects:
      - OLLAMA_MODEL env var (e.g. `qwen2.5:7b` or `llama3.1`).
      - Ollama server running on http://localhost:11434.

    The model should return valid JSON list of test cases with fields:
      input, expected_output, description (optional).

    If anything fails, we return None and let the fallback generator handle it.
    """
    import requests  # type: ignore

    model = os.getenv("OLLAMA_MODEL")
    if not model:
        return None

    system_prompt = textwrap.dedent(
        """
        You generate high-quality test cases for coding problems.

        Return ONLY valid JSON, no markdown or explanation.
        JSON format:
        [
          {
            "input": "string representing stdin input",
            "expected_output": "string representing exact stdout (trim trailing newlines)",
            "description": "optional description"
          },
          ...
        ]
        """
    ).strip()

    user_prompt = f"Problem statement:\n{problem_statement}\n\nGenerate 6-10 diverse test cases, including normal, boundary, and edge cases."

    try:
        resp = requests.post(
            "http://localhost:11434/api/chat",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data.get("message", {}).get("content", "")
        # Try to locate JSON inside the content, in case the model wraps it
        start = content.find("[")
        end = content.rfind("]")
        if start == -1 or end == -1:
            return None
        json_str = content[start : end + 1]
        raw_cases = json.loads(json_str)

        test_cases: List[TestCase] = []
        for item in raw_cases:
            if not isinstance(item, dict):
                continue
            try:
                test_cases.append(
                    TestCase(
                        input=str(item.get("input", "")),
                        expected_output=str(item.get("expected_output", "")),
                        description=item.get("description"),
                    )
                )
            except Exception:
                continue

        return test_cases or None
    except Exception:
        # On any failure, just return None so we can fallback
        return None


def call_ollama_for_problem_spec(problem_statement: str) -> Optional[ProblemSpecResponse]:
    """
    Ask the LLM to turn a natural-language problem into a structured spec.

    Returns a ProblemSpecResponse or None on failure.
    """
    import requests  # type: ignore

    model = os.getenv("OLLAMA_MODEL")
    if not model:
        return None

    system_prompt = textwrap.dedent(
        """
        You convert programming problem statements into precise, structured specifications.

        Return ONLY valid JSON (no markdown, no extra text).
        JSON format:
        {
          "title": "short problem name",
          "summary": "2-4 sentence high-level description",
          "input_format": "human-readable description of the input format",
          "output_format": "human-readable description of the output format",
          "constraints": "concise bullet-style text of constraints (ranges, limits)",
          "edge_cases": [
            "edge case description 1",
            "edge case description 2"
          ],
          "tags": ["arrays", "dp", "math"],
          "difficulty": "easy|medium|hard",
          "notes": "optional extra notes for problem authors"
        }
        """
    ).strip()

    user_prompt = f"Problem statement:\n{problem_statement}\n\nProduce a precise spec following the JSON format."

    try:
        resp = requests.post(
            "http://localhost:11434/api/chat",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data.get("message", {}).get("content", "")
        start = content.find("{")
        end = content.rfind("}")
        if start == -1 or end == -1:
            return None
        json_str = content[start : end + 1]
        raw = json.loads(json_str)

        return ProblemSpecResponse(
            title=str(raw.get("title", "") or "Untitled Problem"),
            summary=str(raw.get("summary", "") or ""),
            input_format=str(raw.get("input_format", "") or ""),
            output_format=str(raw.get("output_format", "") or ""),
            constraints=str(raw.get("constraints", "") or ""),
            edge_cases=[str(x) for x in (raw.get("edge_cases") or [])],
            tags=[str(x) for x in (raw.get("tags") or [])],
            difficulty=str(raw.get("difficulty", "") or "unspecified"),
            notes=raw.get("notes"),
        )
    except Exception:
        return None


def call_ollama_for_hint(payload: HintRequest) -> Optional[HintResponse]:
    """
    Ask the LLM to analyse a failing test case and provide hints.
    """
    import requests  # type: ignore

    model = os.getenv("OLLAMA_MODEL")
    if not model:
        return None

    system_prompt = textwrap.dedent(
        """
        You are an expert coding interview coach.

        Given:
        - a programming problem statement,
        - a candidate solution in C++,
        - a specific test case (input, expected output, actual output, errors),
        analyse why the code fails and provide concise, constructive guidance.

        IMPORTANT:
        - Do NOT reveal a full final solution.
        - Focus on explaining the likely bug and offering hints.
        - Return ONLY valid JSON in this format (no extra text, no markdown):
        {
          "summary": "short 1-2 sentence explanation of the issue",
          "hints": [
            "hint 1",
            "hint 2",
            "hint 3"
          ],
          "possible_bug_locations": "optional description of which part of the code or logic is likely wrong",
          "reference_idea": "optional high-level description of the correct algorithm or approach"
        }
        """
    ).strip()

    result = payload.result
    test_case = payload.test_case

    context_parts = [
        "Problem statement:",
        payload.problem_statement,
        "",
        "User code (C++):",
        payload.code,
        "",
        "Test case:",
        f"input (stdin):\n{test_case.input}",
        f"expected_output (stdout):\n{test_case.expected_output}",
        f"actual_output (stdout):\n{(result.actual_output or '').rstrip()}",
        f"compile_error:\n{(result.compile_error or '')}",
        f"runtime_error:\n{(result.runtime_error or '')}",
        f"timeout: {result.timeout}",
    ]
    user_prompt = "\n".join(context_parts)

    try:
        resp = requests.post(
            "http://localhost:11434/api/chat",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data.get("message", {}).get("content", "")
        start = content.find("{")
        end = content.rfind("}")
        if start == -1 or end == -1:
            return None
        json_str = content[start : end + 1]
        raw = json.loads(json_str)

        hints = raw.get("hints") or []
        if not isinstance(hints, list):
            hints = [str(hints)]

        return HintResponse(
            summary=str(raw.get("summary", "") or ""),
            hints=[str(h) for h in hints],
            possible_bug_locations=raw.get("possible_bug_locations"),
            reference_idea=raw.get("reference_idea"),
        )
    except Exception:
        return None


@app.post("/generate-test-cases", response_model=GenerateResponse)
def generate_test_cases(payload: GenerateRequest) -> GenerateResponse:
    """
    Generate test cases from a natural language problem statement.

    If OLLAMA_MODEL is configured and Ollama is reachable, we use it.
    Otherwise we fall back to a simple rule-based generator.
    """
    if not payload.problem_statement.strip():
        raise HTTPException(status_code=400, detail="Problem statement must not be empty.")

    test_cases = call_ollama_for_test_cases(payload.problem_statement)
    if not test_cases:
        # Fully AI-driven behaviour: if there is no configured / reachable LLM,
        # we surface a clear error instead of pattern-based fallbacks.
        raise HTTPException(
            status_code=500,
            detail=(
                "AI test generation failed. Ensure a local LLM (e.g. Ollama) is running "
                "and the OLLAMA_MODEL environment variable is set before starting the backend."
            ),
        )

    return GenerateResponse(test_cases=test_cases)


@app.post("/ai/spec", response_model=ProblemSpecResponse)
def generate_problem_spec(payload: ProblemSpecRequest) -> ProblemSpecResponse:
    """
    Generate a structured specification for a natural-language problem statement.
    """
    if not payload.problem_statement.strip():
        raise HTTPException(status_code=400, detail="Problem statement must not be empty.")

    spec = call_ollama_for_problem_spec(payload.problem_statement)
    if not spec:
        raise HTTPException(
            status_code=500,
            detail=(
                "AI problem analysis failed. Ensure a local LLM (e.g. Ollama) is running "
                "and the OLLAMA_MODEL environment variable is set before starting the backend."
            ),
        )
    return spec


@app.post("/ai/hint", response_model=HintResponse)
def generate_hint(payload: HintRequest) -> HintResponse:
    """
    Generate an AI-based hint for a specific (likely failing) test case.
    """
    if payload.language != "cpp":
        raise HTTPException(status_code=400, detail="Only C++ is supported for hints at the moment.")

    if not payload.problem_statement.strip():
        raise HTTPException(status_code=400, detail="Problem statement must not be empty.")

    if not payload.code.strip():
        raise HTTPException(status_code=400, detail="Code must not be empty.")

    hint = call_ollama_for_hint(payload)
    if not hint:
        raise HTTPException(
            status_code=500,
            detail=(
                "AI hint generation failed. Ensure a local LLM (e.g. Ollama) is running "
                "and the OLLAMA_MODEL environment variable is set before starting the backend."
            ),
        )
    return hint


def compile_cpp(code: str, workdir: str) -> subprocess.CompletedProcess:
    source_path = os.path.join(workdir, "main.cpp")
    with open(source_path, "w", encoding="utf-8") as f:
        f.write(code)

    # Compatibility: macOS toolchains (clang) often don't ship <bits/stdc++.h>.
    # Many competitive programming solutions rely on it, so we provide a local
    # minimal implementation and add the working directory to the include path.
    bits_dir = os.path.join(workdir, "bits")
    os.makedirs(bits_dir, exist_ok=True)
    bits_header = os.path.join(bits_dir, "stdc++.h")
    if not os.path.exists(bits_header):
        with open(bits_header, "w", encoding="utf-8") as f:
            f.write(
                "\n".join(
                    [
                        "#pragma once",
                        "// Minimal <bits/stdc++.h> compatibility header.",
                        "#include <algorithm>",
                        "#include <array>",
                        "#include <bitset>",
                        "#include <cassert>",
                        "#include <cctype>",
                        "#include <cerrno>",
                        "#include <cfenv>",
                        "#include <cfloat>",
                        "#include <chrono>",
                        "#include <climits>",
                        "#include <cmath>",
                        "#include <complex>",
                        "#include <cstddef>",
                        "#include <cstdint>",
                        "#include <cstdio>",
                        "#include <cstdlib>",
                        "#include <cstring>",
                        "#include <deque>",
                        "#include <exception>",
                        "#include <fstream>",
                        "#include <functional>",
                        "#include <iomanip>",
                        "#include <ios>",
                        "#include <iosfwd>",
                        "#include <iostream>",
                        "#include <istream>",
                        "#include <iterator>",
                        "#include <limits>",
                        "#include <list>",
                        "#include <map>",
                        "#include <memory>",
                        "#include <new>",
                        "#include <numeric>",
                        "#include <ostream>",
                        "#include <queue>",
                        "#include <random>",
                        "#include <set>",
                        "#include <sstream>",
                        "#include <stack>",
                        "#include <stdexcept>",
                        "#include <streambuf>",
                        "#include <string>",
                        "#include <tuple>",
                        "#include <type_traits>",
                        "#include <unordered_map>",
                        "#include <unordered_set>",
                        "#include <utility>",
                        "#include <vector>",
                        "",
                    ]
                )
            )

    cmd = ["g++", "main.cpp", "-I.", "-std=c++17", "-O2", "-o", "main"]
    proc = subprocess.run(
        cmd,
        cwd=workdir,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=30,
    )
    return proc


def run_single_test_case(
    executable_path: str,
    test_case: TestCase,
    time_limit_seconds: float,
) -> TestCaseResult:
    try:
        proc = subprocess.run(
            [executable_path],
            input=test_case.input,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=time_limit_seconds,
        )
        actual = proc.stdout
        # Normalize outputs by stripping trailing whitespace/newlines
        expected_norm = test_case.expected_output.rstrip()
        actual_norm = actual.rstrip()
        passed = expected_norm == actual_norm and proc.returncode == 0

        runtime_error = None
        if proc.returncode != 0 and not passed:
            runtime_error = proc.stderr or f"Process exited with code {proc.returncode}"

        return TestCaseResult(
            input=test_case.input,
            expected_output=test_case.expected_output,
            actual_output=actual,
            passed=passed,
            runtime_error=runtime_error,
        )
    except subprocess.TimeoutExpired as e:
        return TestCaseResult(
            input=test_case.input,
            expected_output=test_case.expected_output,
            actual_output=e.stdout or "",
            passed=False,
            timeout=True,
            runtime_error="Execution timed out",
        )


@app.post("/run-code", response_model=RunCodeResponse)
def run_code(payload: RunCodeRequest) -> RunCodeResponse:
    """
    Compile and execute user code against all provided test cases.

    Currently supports only C++17 via g++.
    """
    if payload.language != "cpp":
        raise HTTPException(status_code=400, detail="Only C++ is supported at the moment.")

    if not payload.code.strip():
        raise HTTPException(status_code=400, detail="Code must not be empty.")

    if not payload.test_cases:
        raise HTTPException(status_code=400, detail="At least one test case is required.")

    with tempfile.TemporaryDirectory() as workdir:
        compile_proc = compile_cpp(payload.code, workdir)
        if compile_proc.returncode != 0:
            # Compilation failed – mark all test cases with the same compile error
            compile_error = compile_proc.stderr or compile_proc.stdout or "Compilation failed."
            results = [
                TestCaseResult(
                    input=tc.input,
                    expected_output=tc.expected_output,
                    actual_output=None,
                    passed=False,
                    compile_error=compile_error,
                )
                for tc in payload.test_cases
            ]
            return RunCodeResponse(results=results)

        executable_path = os.path.join(workdir, "main")
        results: List[TestCaseResult] = []
        for tc in payload.test_cases:
            result = run_single_test_case(
                executable_path=executable_path,
                test_case=tc,
                time_limit_seconds=payload.time_limit_seconds,
            )
            results.append(result)

        return RunCodeResponse(results=results)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)

