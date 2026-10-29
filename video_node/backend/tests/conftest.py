import pytest
from fastapi.testclient import TestClient

from video_node.config import Settings
from video_node.main import create_app


@pytest.fixture
def client(tmp_path):
    """テストごとに専用のデータ置き場を使うアプリのクライアント。"""
    app = create_app(Settings(data_dir=tmp_path / "data"))
    with TestClient(app) as test_client:
        yield test_client
