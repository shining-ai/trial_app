"""ノード種別の定義（features/pipeline/node_types.py）の単体テスト。

期待値はプラン 01 の 3 章とプラン 03 の 3 章（追跡）の値を直接書く
（実装の定数を import して比べない）。
"""

from video_node.features.pipeline.node_types import NODE_TYPES, find_node_type


def test_定義はGET_api_node_typesの応答と同じcamelCaseの形に変換できる() -> None:
    dumped = [node_type.model_dump(mode="json", by_alias=True) for node_type in NODE_TYPES]

    assert dumped == [
        {
            "type": "video_input",
            "label": "動画入力",
            "maxInstances": 1,
            "inputs": [],
            "outputs": [{"id": "image", "dataType": "image"}],
            "params": [{"id": "video", "kind": "video"}],
        },
        {
            "type": "person_detector",
            "label": "人物検出",
            "maxInstances": None,
            "inputs": [{"id": "image", "dataType": "image", "maxConnections": 1}],
            "outputs": [{"id": "detections", "dataType": "detections"}],
            "params": [
                {
                    "id": "threshold",
                    "kind": "number",
                    "min": 0.05,
                    "max": 1.0,
                    "step": 0.05,
                    "default": 0.5,
                }
            ],
        },
        {
            "type": "tracker",
            "label": "追跡",
            "maxInstances": None,
            "inputs": [{"id": "detections", "dataType": "detections", "maxConnections": 1}],
            "outputs": [{"id": "tracks", "dataType": "tracks"}],
            "params": [],
        },
    ]


def test_種別名から定義を引ける() -> None:
    node_type = find_node_type("person_detector")

    assert node_type is not None
    assert node_type.label == "人物検出"


def test_未知の種別名ではNoneを返す() -> None:
    assert find_node_type("renderer") is None
    assert find_node_type("") is None
