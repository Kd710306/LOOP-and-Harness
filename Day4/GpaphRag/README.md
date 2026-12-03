# Local Retail RAG Lab

A local comparison of Simple RAG and Graph RAG using LangChain, LangGraph, ChromaDB, and Ollama. The corpus is a 220-page synthetic Walmart-style retail operations PDF generated for this prototype; it is not official Walmart information. The spherical view contains every retail entity and report node, plus every Chroma chunk after indexing.

The UI includes conversational questions, the full ingestion and LangGraph inference workflow, the corpus graph sphere, and a fixed KPI comparison dashboard.

## Local open-source models

- Chat: `qwen2.5:1.5b` through Ollama.
- Embeddings: `all-minilm` through Ollama.
- Vector database: persistent local ChromaDB with cosine similarity.

No OpenAI key or hosted inference is used. On Windows, install Ollama and pull both models:

```powershell
winget install --id Ollama.Ollama -e
ollama pull qwen2.5:1.5b
ollama pull all-minilm
```

Ollama should be running locally at `http://127.0.0.1:11434`. The 1.5B model is a CPU-friendly prototype choice, but generation speed depends on available RAM/CPU.

## Run the app

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python scripts\generate_sample_pdf.py
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>, choose **Build vector index**, then use the conversational tab or run the fixed KPI comparison. Indexing and the eight-question benchmark run in the background. The sample PDF is available from the UI.

## Retrieval pipeline choices

1. **Datatype:** native-text PDF, extracted page-by-page with `pypdf`.
2. **Chunking:** page-aware recursive chunks sized to about 220 regex tokens with 35-token overlap. Page boundaries and report IDs are retained for citations.
3. **Tokenization:** a lightweight word/punctuation tokenizer measures chunk length; the embedding model applies its own subword tokenizer.
4. **Embedding:** local `all-minilm` via Ollama; no embedding API calls.
5. **Indexing:** persistent ChromaDB HNSW index with cosine distance.
6. **Vector DB:** local files under `data/chroma_db`; rebuilding replaces the sample collection.

Simple RAG returns the top five vector matches. Graph RAG starts from three vector matches, expands one entity-relationship hop, then includes up to two related chunks plus graph facts. The workflow tab can disable graph expansion to compare the baseline or disable answer synthesis to inspect retrieval without loading the chat model.

## KPI comparison

The fixed, generated test set has eight questions with known reference answers, expected answer terms, and relevant PDF pages. Both retrieval methods use the same local chat model and index.

- **WER:** word-level edit distance from the reference answer divided by its word count (lower is better).
- **Accuracy:** all expected answer terms appear in the generated answer (a deterministic proxy, not human grading).
- **Recall@5:** fraction of known relevant pages present in the retrieved evidence.
- **Throughput:** benchmark questions completed per measured pipeline second.
- **Latency:** mean end-to-end question time, including local generation.

The benchmark performs an excluded warm-up for each retrieval mode and alternates mode order across test questions to reduce cold-start/order bias. These are still small synthetic prototype measurements, not production or generalizable quality claims.

The web server binds to loopback only. Do not expose this development app to the public internet.
