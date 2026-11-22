"""Build the FAISS index from the regulatory corpus.

Corpus layout: corpus/<domain>/<document>.pdf (or .txt). Domains used in ITA602:
privacy, fair_work, asic, consumer_law, whs, environmental (ATO material from ITW601 can sit in corpus/ato).

Chunking is unchanged from ITW601: RecursiveCharacterTextSplitter, chunk_size=500, chunk_overlap=50.
The manifest records a SHA-256 hash of every source file, giving the corpus version log required for
milestone M7 and for detecting amendments between runs.

Usage:
  python -m ingest.ingest --corpus corpus --out data/index [--embedding-backend hashing]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys

import faiss
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.embeddings import make_embedder  # noqa: E402

SEPARATORS = ["\n\n", "\n", ". ", " "]


def split_text(text: str, size: int = 500, overlap: int = 50) -> list[str]:
    try:
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        return RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=overlap, separators=SEPARATORS).split_text(text)
    except ImportError:  # minimal fallback with the same size and overlap
        words, out, cur = text.split(), [], ""
        for w in words:
            if len(cur) + len(w) + 1 > size:
                out.append(cur.strip())
                cur = cur[-overlap:]
            cur += " " + w
        if cur.strip():
            out.append(cur.strip())
        return out


def read_document(path: str) -> list[tuple[str, str]]:
    """Return (section_label, text) pairs; one per PDF page or per text file."""
    if path.lower().endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(path)
        return [(f"p.{i + 1}", page.extract_text() or "") for i, page in enumerate(reader.pages)]
    with open(path, encoding="utf-8") as f:
        text = f.read()
    # Text files may mark sections with lines like "## s.123A Casual loading"
    parts = re.split(r"^##\s+(.+)$", text, flags=re.M)
    if len(parts) == 1:
        return [("whole document", text)]
    return [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts) - 1, 2)]


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def discover(corpus: str) -> tuple[list[dict], list[dict]]:
    """List corpus files, dropping byte-identical duplicates so no law is indexed twice.

    When the same file appears more than once (for example a raw download left next to a renamed copy, or a
    copy dropped into the wrong domain folder), the copy with the longest file name is kept, because the
    descriptive name (e.g. PrivacyAct1988_C2026C00227.pdf) is the one users see in citations.
    """
    found = []
    for domain in sorted(os.listdir(corpus)):
        ddir = os.path.join(corpus, domain)
        if not os.path.isdir(ddir):
            continue
        for name in sorted(os.listdir(ddir)):
            if name.startswith(".") or not name.lower().endswith((".pdf", ".txt", ".md")):
                continue
            path = os.path.join(ddir, name)
            found.append({"domain": domain, "file": name, "path": path, "sha256": sha256(path)})
    by_hash: dict[str, list[dict]] = {}
    for f in found:
        by_hash.setdefault(f["sha256"], []).append(f)
    keep, skipped = [], []
    for group in by_hash.values():
        group.sort(key=lambda f: (-len(f["file"]), f["domain"], f["file"]))
        keep.append(group[0])
        for dup in group[1:]:
            skipped.append({"domain": dup["domain"], "file": dup["file"], "duplicate_of": f"{group[0]['domain']}/{group[0]['file']}"})
            print(f"WARNING: skipping duplicate {dup['domain']}/{dup['file']} (same content as {group[0]['domain']}/{group[0]['file']})",
                  file=sys.stderr)
    keep.sort(key=lambda f: (f["domain"], f["file"]))
    return keep, skipped


def build(corpus: str, out: str, embedding_backend: str, embedding_model: str) -> dict:
    chunks, files = [], []
    found, skipped = discover(corpus)
    for f in found:
        domain, name, path = f["domain"], f["file"], f["path"]
        files.append({"domain": domain, "file": name, "sha256": f["sha256"]})
        for section, text in read_document(path):
            for piece in split_text(text):
                if len(piece.strip()) > 40:
                    chunks.append({"id": len(chunks), "text": piece.strip(), "source": os.path.splitext(name)[0],
                                   "section": section, "domain": domain})
    if not chunks:
        raise SystemExit(f"No documents found under {corpus}/<domain>/")
    embedder = make_embedder(embedding_backend, embedding_model)
    vecs = embedder.embed([c["text"] for c in chunks])
    index = faiss.IndexFlatIP(vecs.shape[1])
    index.add(np.asarray(vecs, dtype="float32"))
    os.makedirs(out, exist_ok=True)
    faiss.write_index(index, os.path.join(out, "index.faiss"))
    with open(os.path.join(out, "chunks.jsonl"), "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c) + "\n")
    corpus_hash = hashlib.sha256("".join(x["sha256"] for x in files).encode()).hexdigest()[:12]
    manifest = {"version": f"{dt.date.today().isoformat()}-{corpus_hash}", "built_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "embedding_backend": embedding_backend, "embedding_model": embedding_model, "chunk_size": 500,
                "chunk_overlap": 50, "chunks": len(chunks), "domains": sorted({x["domain"] for x in files}), "files": files,
                "skipped_duplicates": skipped}
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="corpus")
    ap.add_argument("--out", default="data/index")
    ap.add_argument("--embedding-backend", default=os.environ.get("CIQ_EMBEDDING_BACKEND", "sentence_transformers"))
    ap.add_argument("--embedding-model", default="sentence-transformers/all-MiniLM-L6-v2")
    a = ap.parse_args()
    m = build(a.corpus, a.out, a.embedding_backend, a.embedding_model)
    print(json.dumps({k: m[k] for k in ("version", "chunks", "domains")}, indent=2))


if __name__ == "__main__":
    main()
