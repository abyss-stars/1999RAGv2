from fastapi.testclient import TestClient

from rag1999.application.explore import Explorer
from rag1999.application.identity import align
from rag1999.application.retrieval import Retrieval
from rag1999.bootstrap import explorer
from rag1999.entrypoints.api import app
from rag1999.games.reverse1999.supplements import read_supplements


def test_offline_supplement_library(tmp_path):
    import json

    root = tmp_path / "wiki"
    root.mkdir()
    for idx, category in enumerate(["profile", "story", "voice", "item"]):
        payload = {
            "id": str(idx),
            "category": category,
            "title": "合成材料",
            "origin": "in_game",
            "reference": "test",
            "blocks": [
                {"kind": "comment", "text": "不应收录"},
                {"kind": "transcript", "speaker": "甲", "text": "小岛　Ｃafé"},
                {"kind": "transcript", "speaker": "乙", "text": "春风"},
            ],
        }
        (root / f"{idx}.json").write_text(json.dumps(payload), encoding="utf8")
    records = [r for doc in read_supplements(tmp_path) for r in align(doc, [])]

    class Memory:
        def snapshot(self):
            return "test", records

        def report(self, release):
            return {}

    service = Explorer(Retrieval(Memory()))
    app.dependency_overrides[explorer] = lambda: service
    try:
        with TestClient(app) as client:
            report = client.get("/api/coverage").json()
            assert not report["missing"] and report["expected_supplements"] is None
            for idx in range(4):
                assert len(client.get(f"/api/read/wiki-{idx}").json()) == 2
            who = client.get("/api/people", params={"name": "甲"}).json()[0]
            assert who["count"] == 4
            params = {"mode": "speaker", "person": who["id"], "q": "café", "categories": "story"}
            reply = client.get("/api/explore", params=params).json()
            assert reply["total"] == 1
            hit = reply["hits"][0]
            assert hit["record"]["entry"]["body"][hit["start"] : hit["end"]] == "Ｃafé"
            params["release"] = "old"
            assert client.get("/api/explore", params=params).status_code == 409
            assert (
                client.get("/api/explore", params={"mode": "all", "q": "不应收录"}).json()["total"]
                == 0
            )
    finally:
        app.dependency_overrides.pop(explorer)
