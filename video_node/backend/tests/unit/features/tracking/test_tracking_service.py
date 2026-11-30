"""フレームの追跡の結果を求める service（features/tracking/service.py）の単体テスト（FR-002）。

保存済みの列の引き出しは決まった列を返す差し替え、ByteTrack は本物。
期待値の出典はプラン 03 の 5 章 B4。
"""

from video_node.features.analysis.detections import Detection
from video_node.features.analysis.frame_lookup import SavedFrames, SavedSequence
from video_node.features.tracking import service
from video_node.features.tracking.track_cache import TrackCache
from video_node.features.tracking.tracks import Track

VIDEO = "people.mp4"
PERSON_A = Detection(box=(100.0, 100.0, 200.0, 400.0), confidence=0.9)
WEAK = Detection(box=(400.0, 100.0, 500.0, 400.0), confidence=0.3)
PERSON_B = Detection(box=(900.0, 150.0, 1000.0, 450.0), confidence=0.85)


def saved_10_to_15() -> SavedSequence:
    """保存範囲 10〜15。10〜12 は人物 A と信頼度 0.3 の枠、13〜15 は A から離れた人物 B だけ。"""
    frames = [[PERSON_A, WEAK] for _ in range(3)] + [[PERSON_B] for _ in range(3)]
    saved = SavedFrames(start=10, end=15, frames=frames)
    return SavedSequence(key=("people.json", 1, 1), saved=saved)


def test_範囲の先頭から順にしきい値を通った枠だけを追跡し_途中で現れた人物は次のID() -> None:
    def lookup_sequence(video: str, frame_index: int) -> SavedSequence | str:
        assert video == VIDEO
        return saved_10_to_15()

    cache = TrackCache()

    frame12 = service.track_frame(cache, lookup_sequence, VIDEO, 12, 0.5)
    frame14 = service.track_frame(cache, lookup_sequence, VIDEO, 14, 0.5)

    assert frame12 == [Track(box=PERSON_A.box, track_id=1, confidence=PERSON_A.confidence)]
    # そのフレームだけを追跡する実装なら ID は 1 になる
    assert frame14 == [Track(box=PERSON_B.box, track_id=2, confidence=PERSON_B.confidence)]


def test_保存済みの列が引けないときは理由のcodeをそのまま返す() -> None:
    def lookup_sequence(video: str, frame_index: int) -> SavedSequence | str:
        return "analysis_in_progress"

    result = service.track_frame(TrackCache(), lookup_sequence, VIDEO, 12, 0.5)

    assert result == "analysis_in_progress"
