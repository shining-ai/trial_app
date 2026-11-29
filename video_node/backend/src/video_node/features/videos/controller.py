"""動画の HTTP の受け口。service を呼ぶだけ。"""

from fastapi import APIRouter
from pydantic import BaseModel

from video_node.features.videos import service

router = APIRouter()


class VideoItem(BaseModel):
    name: str


class VideoListResponse(BaseModel):
    videos: list[VideoItem]


@router.get("/api/videos")
def get_videos() -> VideoListResponse:
    """`data/videos/` の動画の一覧を返す。"""
    return VideoListResponse(videos=[VideoItem(name=name) for name in service.list_videos()])
