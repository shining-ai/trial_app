from pathlib import Path

from video_node.config import load_settings


def test_load_settings_reads_data_dir_from_DATA_DIR():
    settings = load_settings({"DATA_DIR": "/data"})

    assert settings.data_dir == Path("/data")
