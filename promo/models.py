"""글 초안(AI 가 쓰는 것)과 글 기록(data/posts/*.json)의 모양."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

# ── AI 가 채우는 초안 ────────────────────────────────────────


class Block(BaseModel):
    """블로그 본문의 한 덩어리."""

    kind: Literal["heading", "text", "photo"]
    # heading·text 는 내용, photo 는 사진을 한 줄로 설명하는 글(대체 텍스트)
    text: str
    # photo 일 때 사진 번호(1부터). heading·text 는 0
    photo: int


class BlogPost(BaseModel):
    channel: Literal["naver", "tistory"]
    title: str
    blocks: list[Block]
    # '#' 없이
    tags: list[str]


class Draft(BaseModel):
    blogs: list[BlogPost]
    instagram_caption: str
    # '#' 없이
    instagram_hashtags: list[str]

    def blog(self, channel: str) -> BlogPost | None:
        for b in self.blogs:
            if b.channel == channel:
                return b
        return None


# ── 글 기록 ─────────────────────────────────────────────────

# pending    아직 안 올림
# attempting 올리는 중에 프로그램이 멈춤 → 올라갔는지 알 수 없으니 자동으로 다시 올리지 않는다
# published  발행됨
# drafted    임시저장(또는 비공개)으로 넣어 둠
# failed     실패(다음 실행 때 다시 시도)
# skipped    건너뜀(사진 없음, 너무 오래됨 등)
# sent       반자동: 올릴 글과 사진을 메일로 보냄(사람이 앱에 붙여 넣어 발행)
STATUSES = ("pending", "attempting", "published", "drafted", "failed", "skipped", "sent")
DONE = ("published", "drafted", "skipped", "sent")
MAX_ATTEMPTS = 3


@dataclass
class ChannelResult:
    status: str = "pending"
    url: str = ""
    error: str = ""
    at: str = ""
    attempts: int = 0


@dataclass
class Post:
    id: str
    created_at: str
    slot: str
    topic_id: str
    topic_key: str
    topic_title: str
    photos: list[str]
    draft: dict[str, Any]
    channels: dict[str, ChannelResult] = field(default_factory=dict)
    format_id: str = ""  # 글 형식(pick·feel·story·visit …). 다음 글의 형식을 고를 때 본다

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Post":
        channels = {
            name: ChannelResult(**{k: v for k, v in (res or {}).items() if k in ChannelResult.__annotations__})
            for name, res in (data.get("channels") or {}).items()
        }
        return cls(
            id=str(data["id"]),
            created_at=str(data.get("created_at", "")),
            slot=str(data.get("slot", "")),
            topic_id=str(data.get("topic_id", "")),
            topic_key=str(data.get("topic_key", "")),
            topic_title=str(data.get("topic_title", "")),
            photos=[str(p) for p in data.get("photos") or []],
            draft=data.get("draft") or {},
            channels=channels,
            format_id=str(data.get("format_id", "")),
        )

    def get_draft(self) -> Draft:
        return Draft.model_validate(self.draft)

    def todo(self) -> list[str]:
        """아직 올려야 하는 채널."""
        return [
            name
            for name, res in self.channels.items()
            if res.status == "pending" or (res.status == "failed" and res.attempts < MAX_ATTEMPTS)
        ]

    def stuck(self) -> list[str]:
        return [name for name, res in self.channels.items() if res.status == "attempting"]
