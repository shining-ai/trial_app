"""アプリの起動口（ヘルスチェック）の単体テスト。"""

from fastapi.testclient import TestClient

from video_node.main import create_app


def test_ヘルスチェックはステータスokを返す() -> None:
    client = TestClient(create_app())

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_定義されていないパスは404を返す() -> None:
    client = TestClient(create_app())

    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
