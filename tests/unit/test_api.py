from fastapi.testclient import TestClient

from rag1999.application.samples import Archive
from rag1999.domain.samples import Sample
from rag1999.entrypoints.api import app, archive
from rag1999.settings import Settings


class FakeStore:
    def count(self):
        return 1

    def search(self, literal):
        sample = Sample(1, "记录员", "灯塔")
        return [sample] if literal in sample.body else []


def test_offline_contract():
    app.dependency_overrides[archive] = lambda: Archive(FakeStore())
    try:
        with TestClient(app) as client:
            assert client.get("/api/health").json() == {
                "status": "ok",
                "mode": "offline",
                "sample_count": 1,
            }
            assert client.get("/api/samples", params={"q": " 灯 "}).json()[0]["id"] == 1
            assert client.get("/api/samples", params={"q": "%"}).json() == []
            assert client.get("/api/samples", params={"q": "x" * 257}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_secret_not_in_repr():
    s = Settings(postgres_password="local-test-secret")
    assert "local-test-secret" not in repr(s)
