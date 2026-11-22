import json
import os

from ingest.ingest import build, split_text


def test_split_respects_size():
    chunks = split_text("word " * 600)
    assert all(len(c) <= 500 for c in chunks)
    assert len(chunks) > 1


def test_manifest_records_hashes(tmp_path):
    root = os.path.join(os.path.dirname(__file__), "fixtures", "corpus")
    m = build(root, str(tmp_path), "hashing", "hashing")
    assert m["chunks"] > 0
    assert set(m["domains"]) == {"privacy", "fair_work"}
    assert all(len(f["sha256"]) == 64 for f in m["files"])
    saved = json.loads((tmp_path / "manifest.json").read_text())
    assert saved["version"] == m["version"]
