from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """アプリ全体の設定。"""

    data_dir: Path


def load_settings(env: Mapping[str, str]) -> Settings:
    """環境変数の対応表から設定を組み立てる。必須の値がなければ例外を送出する。"""
    data_dir = env.get("DATA_DIR")
    if not data_dir:
        raise ValueError("環境変数 DATA_DIR が設定されていません")
    return Settings(data_dir=Path(data_dir))
