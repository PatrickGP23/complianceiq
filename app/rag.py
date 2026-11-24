"""Retrieval-augmented generation pipeline: embed query, retrieve top-k chunks from FAISS, generate."""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass

import faiss
import numpy as np

from .config import OUT_OF_SCOPE_MESSAGE, Settings
from .embeddings import Embedder, make_embedder
from .guard import SAFE_REFUSAL, check_answer, is_refusal, sanitise_question
from .llm import PROTECTED_TEXT, LLM, BedrockLLM, FakeLLM, LlamaCppLLM, OllamaLLM


@dataclass
class Chunk:
    id: int
    text: str
    source: str
    section: str
    domain: str


@dataclass
class Answer:
    answer: str
    sources: list[dict]
    in_scope: bool
    retrieval_ms: float
    generation_ms: float
    completion_tokens: int
    model: str
    corpus_version: str
    guard: str | None = None


class Index:
    """FAISS inner-product index over L2-normalised embeddings (cosine similarity) plus chunk metadata."""

    def __init__(self, index: faiss.Index, chunks: list[Chunk], manifest: dict):
        self.index = index
        self.chunks = chunks
        self.manifest = manifest

    @classmethod
    def load(cls, index_dir: str) -> "Index":
        index = faiss.read_index(os.path.join(index_dir, "index.faiss"))
        with open(os.path.join(index_dir, "chunks.jsonl"), encoding="utf-8") as f:
            chunks = [Chunk(**json.loads(line)) for line in f]
        with open(os.path.join(index_dir, "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        return cls(index, chunks, manifest)

    def search(self, qvec: np.ndarray, k: int) -> list[tuple[Chunk, float]]:
        scores, ids = self.index.search(qvec.reshape(1, -1).astype("float32"), k)
        return [(self.chunks[i], float(s)) for i, s in zip(ids[0], scores[0]) if i >= 0]


def make_llm(s: Settings) -> LLM:
    if s.llm_backend == "fake":
        return FakeLLM()
    if s.llm_backend == "ollama":
        return OllamaLLM(s.ollama_model, s.ollama_host, s.n_threads, s.temperature, s.max_tokens, s.ollama_cpu_only, s.n_ctx)
    if s.llm_backend == "bedrock":
        return BedrockLLM(s.bedrock_model_id, s.aws_region, s.temperature, s.max_tokens)
    return LlamaCppLLM(s.model_path, s.n_ctx, s.n_threads, s.n_gpu_layers, s.temperature, s.max_tokens)


class Pipeline:
    def __init__(self, settings: Settings, index: Index | None = None, embedder: Embedder | None = None, llm: LLM | None = None):
        self.s = settings
        self.index = index or Index.load(settings.index_dir)
        self.embedder = embedder or make_embedder(settings.embedding_backend, settings.embedding_model)
        self.llm = llm or make_llm(settings)

    def retrieve(self, question: str) -> list[tuple[Chunk, float]]:
        qvec = self.embedder.embed([question])[0]
        return self.index.search(qvec, self.s.top_k)

    def answer(self, question: str) -> Answer:
        t0 = time.perf_counter()
        question = sanitise_question(question)
        hits = self.retrieve(question)
        t1 = time.perf_counter()
        version = self.index.manifest.get("version", "unknown")
        if not hits or hits[0][1] < self.s.min_similarity:
            return Answer(OUT_OF_SCOPE_MESSAGE, [], False, (t1 - t0) * 1000, 0.0, 0, self.llm.name, version)
        context = "\n\n".join(f"[{c.source}, {c.section}] {c.text}" for c, _ in hits)
        text, ntok = self.llm.generate(question, context)
        t2 = time.perf_counter()
        blocked = check_answer(text, PROTECTED_TEXT)
        if blocked:
            return Answer(SAFE_REFUSAL, [], False, (t1 - t0) * 1000, (t2 - t1) * 1000, ntok, self.llm.name, version,
                          guard=blocked)
        if is_refusal(text):
            return Answer(text, [], False, (t1 - t0) * 1000, (t2 - t1) * 1000, ntok, self.llm.name, version)
        sources = [{"source": c.source, "section": c.section, "domain": c.domain, "score": round(score, 4),
                    "text": c.text} for c, score in hits]
        return Answer(text, sources, True, (t1 - t0) * 1000, (t2 - t1) * 1000, ntok, self.llm.name, version)
