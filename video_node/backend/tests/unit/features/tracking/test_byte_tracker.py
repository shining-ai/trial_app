"""ByteTrack の包み（features/tracking/byte_tracker.py）の単体テスト（FR-002・FR-003）。

ByteTrack は CPU の計算だけなので本物を使う。期待値の出典はプラン 03 の 5 章 B3。
"""

from video_node.features.analysis.detections import Detection
from video_node.features.tracking.byte_tracker import track_sequence
from video_node.features.tracking.tracks import Track

PERSON_A = Detection(box=(100.0, 100.0, 200.0, 400.0), confidence=0.9)
PERSON_B = Detection(box=(600.0, 120.0, 700.0, 420.0), confidence=0.8)


def test_静止した2人は各フレームでID1と2_枠と信頼度は入力のまま_呼ぶたびにIDは1から() -> None:
    frames = [[PERSON_A, PERSON_B] for _ in range(3)]
    expected = [
        Track(box=PERSON_A.box, track_id=1, confidence=PERSON_A.confidence),
        Track(box=PERSON_B.box, track_id=2, confidence=PERSON_B.confidence),
    ]

    first = track_sequence(frames)
    second = track_sequence(frames)

    assert first == [expected, expected, expected]
    assert second == [expected, expected, expected]
