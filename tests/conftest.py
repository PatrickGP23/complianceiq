import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


@pytest.fixture(scope="session")
def index_dir(tmp_path_factory):
    from ingest.ingest import build

    out = tmp_path_factory.mktemp("index")
    build(os.path.join(ROOT, "tests", "fixtures", "corpus"), str(out), "hashing", "hashing")
    return str(out)


@pytest.fixture(scope="session")
def client(index_dir):
    os.environ.update({"CIQ_INDEX_DIR": index_dir, "CIQ_LLM_BACKEND": "fake", "CIQ_EMBEDDING_BACKEND": "hashing",
                       "CIQ_MIN_SIMILARITY": "0.15"})
    import importlib

    import app.config
    importlib.reload(app.config)
    import app.main
    importlib.reload(app.main)
    from fastapi.testclient import TestClient

    with TestClient(app.main.app) as c:
        yield c
