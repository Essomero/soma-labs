# Module 2: RAG Pipeline with Hybrid Search

Build a retrieval-augmented generation pipeline with hybrid search (vector + BM25), cross-encoder reranking, permission-aware filtering, and confidence-based abstention.

## Learning Objectives

- Implement semantic chunking for markdown documents
- Build a hybrid search index fusing dense and sparse retrieval with RRF
- Wrap a cross-encoder reranker and integrate it into a pipeline
- Add permission-based access control to document retrieval
- Implement confidence scoring and abstention when retrieval quality is low
- Return structured results with citations

## Prerequisites

- Python 3.11+
- `uv` (recommended) or `pip`

## Setup

```bash
cd m2-rag-pipeline

# Install with uv
uv sync

# Or with pip
pip install -e ".[test]"
```

## Project Structure

```
m2-rag-pipeline/
├── README.md
├── pyproject.toml
├── src/
│   ├── chunking.py        # Semantic chunking for markdown
│   ├── hybrid_search.py   # Vector + BM25 hybrid search
│   ├── reranker.py        # Cross-encoder reranking wrapper
│   ├── permissions.py     # Permission-aware retrieval filtering
│   └── pipeline.py        # Full RAG pipeline with citations & abstention
└── tests/
    ├── test_chunking.py   # Chunking tests
    ├── test_search.py     # Hybrid search & reranking tests
    └── test_pipeline.py   # Full pipeline tests
```

## Lab Tasks

### Task 1: Understand the Architecture

Read through each module in `src/` to understand how the pipeline is composed. The data flow is:

```
Documents → Chunking → Indexing → Hybrid Search → Reranking
    → Permission Filter → Context Assembly → Generation → Answer + Citations
```

Each stage is a separate module with a clear interface. The pipeline orchestrates them.

### Task 2: Implement a Real Embedder

The `NumpyEmbedder` in `hybrid_search.py` uses random n-gram projections — it's deterministic but semantically weak. Replace it with a real sentence embedder:

- Install `sentence-transformers` (`pip install sentence-transformers`)
- Create a subclass of `VectorEmbedder` that uses `SentenceTransformer`
- The `embed` method should accept `list[str]` and return `np.ndarray`

```python
from sentence_transformers import SentenceTransformer
import numpy as np

class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.model = SentenceTransformer(model_name)

    def embed(self, texts: list[str]) -> np.ndarray:
        return self.model.encode(texts, convert_to_numpy=True)
```

Swap this into `VectorIndex` or `HybridSearch` and observe how search quality changes.

### Task 3: Add a Real Cross-Encoder

The `NumpyCrossEncoder` is a stand-in. Replace it with `sentence-transformers.CrossEncoder`:

```python
from sentence_transformers import CrossEncoder

class RealCrossEncoder:
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.model = CrossEncoder(model_name)

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        return self.model.predict(pairs).tolist()
```

Pass this to `Reranker` and compare reranking quality.

### Task 4: Implement a Real BM25 (Optional)

The built-in `BM25Index` works for small corpora. For production, swap in `bm25s`:

```bash
pip install bm25s
```

```python
import bm25s

class BM25sIndex:
    def __init__(self):
        self.index = None
        self.documents = []

    def build(self, documents: list[str]) -> None:
        self.documents = documents
        tokenized = bm25s.tokenize(documents)
        self.index = bm25s.BM25()
        self.index.index(tokenized)

    def search(self, query: str, top_k: int = 10) -> list[tuple[int, float]]:
        tokenized = bm25s.tokenize([query])
        results, scores = self.index.retrieve(tokenized, k=top_k)
        return [(int(results[0, i]), float(scores[0, i])) for i in range(results.shape[1])]
```

### Task 5: Wire in an LLM

The `default_answer_generator` just concatenates contexts. Replace it with a real LLM call:

```python
def llm_answer(query: str, contexts: list[str], citations: list[Citation]) -> str:
    prompt = f"Query: {query}\n\nContext:\n"
    for i, ctx in enumerate(contexts):
        prompt += f"[{i+1}] {ctx}\n\n"
    prompt += "Answer the query using only the context above. Cite sources."
    # Call your LLM here
    return llm_response
```

### Task 6: Add Feedback Loop

Modify the pipeline to collect feedback on whether retrieved documents were actually useful. Use this to adjust RRF weights per query type:

```python
# Pseudo-code
if query_type == "factoid":
    weights = {"vector": 1.0, "bm25": 2.0}
elif query_type == "conceptual":
    weights = {"vector": 2.0, "bm25": 1.0}
```

### Task 7: Extend Permission Model

The current model uses AND semantics (all tags required). Add support for OR semantics and tag hierarchies:

```python
# OR policy: any of these tags grants access
chunk_permissions.add_or(5, "role:admin", "role:moderator")
```

## Running Tests

```bash
# All tests
uv run pytest

# Specific test file
uv run pytest tests/test_chunking.py -v

# With coverage
uv run pytest --cov=src
```

## Design Notes

### Why Hybrid Search?

Vector search excels at semantic similarity but misses exact keyword matches. BM25 captures keyword relevance precisely. RRF fusion combines both without score calibration.

### Why Rerank After Retrieval?

The initial hybrid search is fast but approximate. A cross-encoder scores each query-document pair with full interaction — more accurate but too slow for the full corpus. Reranking only the top-K candidates gives the best trade-off.

### Why Permission Filtering After Reranking?

Filtering early (during retrieval) can miss documents the user could access. Filtering after reranking ensures the relevance ranking is already computed, and the filter only removes what the user shouldn't see.

### Abstention Strategy

The pipeline abstains when:
1. No documents are retrieved at all
2. All retrieved documents fail the relevance threshold
3. All documents are filtered by permissions
4. Normalized confidence is below the threshold

This prevents low-quality generations and lets the caller fall back gracefully.

## Grading Criteria

| Criteria | Points |
|---|---|
| All tests pass | 30 |
| Chunking correctly splits by headings and merges semantically | 15 |
| Hybrid search returns fused results from both vector and BM25 | 15 |
| Reranking improves result ordering | 10 |
| Permission filtering correctly blocks/permits documents | 10 |
| Pipeline abstains when confidence is low | 10 |
| Citations are accurate and reference correct chunks | 10 |