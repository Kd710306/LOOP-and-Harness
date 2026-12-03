import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pypdf import PdfReader

from rag_pipeline import (
    CHAT_MODEL,
    CHUNK_OVERLAP_TOKENS,
    CHUNK_SIZE_TOKENS,
    DATA_DIR,
    EMBEDDING_MODEL,
    GRAPH_PATH,
    PDF_PATH,
    QUESTIONS_PATH,
    build_index,
    index_details,
    require_local_models,
    run_benchmark,
    run_query,
    runtime_details,
    visual_graph_data,
)


ROOT = Path(__file__).parent
app = FastAPI(title="Local Walmart Retail RAG Benchmark")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

BENCHMARK_QUESTION_COUNT = len(json.loads(QUESTIONS_PATH.read_text(encoding="utf-8")))
PDF_PAGE_COUNT = len(PdfReader(str(PDF_PATH)).pages) if PDF_PATH.exists() else 0
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rag-jobs")
_job_lock = Lock()
_index_job = {
    "state": "ready" if index_details()["ready"] else "not_built",
    "error": None,
    "details": index_details(),
}
_benchmark_job = {"state": "idle", "progress": 0, "total": BENCHMARK_QUESTION_COUNT * 2}


class WorkflowOptions(BaseModel):
    graph_expansion: bool = True
    llm_synthesis: bool = True


class AskInput(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    mode: Literal["simple", "graph"] = "graph"
    workflow: WorkflowOptions = Field(default_factory=WorkflowOptions)


def _index_worker():
    try:
        details = build_index()
    except Exception as exc:
        with _job_lock:
            _index_job.update(state="error", error=str(exc))
        return
    with _job_lock:
        _index_job.update(state="ready", error=None, details=details)


def _benchmark_worker():
    def update_progress(completed, total, question_id, mode):
        with _job_lock:
            _benchmark_job.update(
                state="running",
                progress=completed,
                total=total,
                current_question=question_id,
                current_mode=mode,
            )

    try:
        results = run_benchmark(progress_callback=update_progress)
    except Exception as exc:
        with _job_lock:
            _benchmark_job.update(state="error", error=str(exc))
        return
    with _job_lock:
        _benchmark_job.update(
            state="complete",
            progress=_benchmark_job["total"],
            result=results,
            error=None,
        )


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/status")
def status():
    with _job_lock:
        index_job = dict(_index_job)
    current_index = (
        {"ready": False, "chunks": 0}
        if index_job["state"] == "building"
        else index_details()
    )
    return {
        "runtime": runtime_details(),
        "index": {
            **index_job,
            **current_index,
            "pdf_exists": PDF_PATH.exists(),
            "pdf_filename": PDF_PATH.name,
            "pages": current_index.get("pages", PDF_PAGE_COUNT),
            "benchmark_questions": BENCHMARK_QUESTION_COUNT,
        },
        "pipeline": {
            "datatype": "Native-text PDF",
            "chunk_size_tokens": CHUNK_SIZE_TOKENS,
            "chunk_overlap_tokens": CHUNK_OVERLAP_TOKENS,
            "tokenizer": "Whitespace and punctuation word tokenizer for chunk sizing",
            "embedding_model": EMBEDDING_MODEL,
            "vector_database": "Persistent ChromaDB with cosine similarity",
            "chat_model": CHAT_MODEL,
        },
    }


@app.get("/api/sample")
def sample_data():
    with _job_lock:
        include_chunks = _index_job["state"] != "building"
    return visual_graph_data(include_chunks=include_chunks)


@app.get("/api/sample-pdf")
def sample_pdf():
    if not PDF_PATH.exists():
        raise HTTPException(status_code=404, detail="The synthetic sample PDF is missing.")
    return FileResponse(
        PDF_PATH,
        media_type="application/pdf",
        filename=PDF_PATH.name,
    )


@app.post("/api/index/build", status_code=202)
def start_index_build():
    with _job_lock:
        if _index_job["state"] == "building":
            return {"state": "building", "message": "The PDF index is already building."}
        if _benchmark_job["state"] == "running":
            raise HTTPException(status_code=409, detail="Wait for the benchmark to finish before rebuilding.")
    try:
        require_local_models(require_chat=False)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    with _job_lock:
        _index_job.update(state="building", error=None, details={})
    _executor.submit(_index_worker)
    return {"state": "building", "message": "PDF extraction and vector indexing started."}


@app.get("/api/benchmark/status")
def benchmark_status():
    with _job_lock:
        return dict(_benchmark_job)


@app.post("/api/benchmark/start", status_code=202)
def start_benchmark():
    with _job_lock:
        if _benchmark_job["state"] == "running":
            return {"state": "running", "message": "The comparison benchmark is already running."}
        if _index_job["state"] == "building":
            raise HTTPException(status_code=409, detail="Wait for PDF indexing to finish.")
    if not index_details()["ready"]:
        raise HTTPException(status_code=409, detail="Build the sample PDF index before benchmarking.")
    try:
        require_local_models(require_chat=True)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    with _job_lock:
        _benchmark_job.update(
            state="running",
            progress=0,
            total=BENCHMARK_QUESTION_COUNT * 2,
            error=None,
            result=None,
        )
    _executor.submit(_benchmark_worker)
    return {"state": "running", "total": BENCHMARK_QUESTION_COUNT * 2}


@app.post("/api/ask")
def ask(payload: AskInput, response: Response):
    if not index_details()["ready"]:
        raise HTTPException(status_code=409, detail="Build the sample PDF index first.")
    try:
        require_local_models(require_chat=payload.workflow.llm_synthesis)
        result = run_query(
            payload.question.strip(),
            payload.mode,
            graph_expansion=payload.workflow.graph_expansion,
            llm_synthesis=payload.workflow.llm_synthesis,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Local RAG query failed: {exc}") from exc
    response.headers["Cache-Control"] = "no-store"
    return {
        **result,
        "model": CHAT_MODEL,
        "embedding_model": EMBEDDING_MODEL,
        "workflow": {
            **payload.workflow.model_dump(),
            "mode": payload.mode,
        },
    }
