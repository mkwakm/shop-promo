"""이번에 쓸 주제 고르기.

가게 정보는 그대로인데 글은 계속 나와야 하므로, 주제를 돌려 가며 쓴다.
먼저 "가장 오래 안 쓴 주제"를 고르고, 그 주제 안에 항목이 여럿이면(메뉴·강점·이벤트)
"가장 오래 안 쓴 항목"을 고른다. 메뉴가 30개여도 메뉴 글만 줄줄이 나오지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .models import Post


@dataclass
class Topic:
    id: str
    title: str
    brief: str
    photo_tags: list[str] = field(default_factory=list)
    # 이 값이 가게 정보에 있어야 쓸 수 있다(예: story 가 비었으면 '가게 이야기'는 못 쓴다)
    needs: list[str] = field(default_factory=list)
    # 'menu' | 'strengths' | 'events' — 가게 정보의 그 목록에서 항목마다 글 하나
    per: str = ""


@dataclass
class Subject:
    """이번 글의 주제(주제 + 항목)."""

    topic: Topic
    key: str = ""
    item: Any = None

    @property
    def title(self) -> str:
        return f"{self.topic.title}: {self.key}" if self.key else self.topic.title


BUILTIN: list[Topic] = [
    Topic(
        "intro", "가게 소개",
        "이 가게를 처음 알게 된 사람에게 어떤 곳인지 소개한다. 무엇을 하는 가게이고 어떤 점이 "
        "다른지 가게 정보에 있는 내용으로 풀어 쓴다.",
        ["매장", "외관", "내부", "대표"],
    ),
    Topic(
        "menu", "메뉴 소개",
        "아래 메뉴 하나를 골라 깊이 있게 소개한다. 가게 정보에 적힌 설명·가격을 바탕으로, "
        "어떤 사람에게 어울리는지, 어떻게 즐기면 좋은지를 이야기한다.",
        ["메뉴", "음식", "상품"],
        per="menu",
    ),
    Topic(
        "strength", "우리 가게가 지키는 것",
        "아래 한 가지를 중심으로, 왜 그렇게 하는지와 손님에게 어떤 점이 좋은지를 이야기한다.",
        ["매장", "내부", "작업", "재료"],
        per="strengths",
    ),
    Topic(
        "directions", "오시는 길·주차",
        "처음 오는 사람이 헤매지 않게 위치·오시는 길·주차를 안내한다. 가게 정보에 적힌 것만 쓴다.",
        ["외관", "간판", "주차", "매장"],
        needs=["address"],
    ),
    Topic(
        "hours", "영업시간·휴무 안내",
        "영업시간과 쉬는 날을 알기 쉽게 안내하고, 방문하기 좋은 때를 가게 정보 범위 안에서 권한다.",
        ["외관", "매장", "내부"],
        needs=["hours"],
    ),
    Topic(
        "mood", "매장 분위기",
        "사진에 보이는 공간의 분위기를 전한다. 누구와 어떤 때 오기 좋은지 이야기한다.",
        ["내부", "매장", "인테리어", "좌석"],
    ),
    Topic(
        "story", "가게 이야기",
        "가게를 열게 된 계기와 지금까지의 이야기를 가게 정보의 story 를 바탕으로 들려준다.",
        ["사장", "매장", "작업", "내부"],
        needs=["story"],
    ),
    Topic(
        "event", "이벤트 안내",
        "아래 이벤트를 안내한다. 기간·조건·내용은 가게 정보에 적힌 그대로만 쓴다.",
        ["이벤트", "메뉴", "매장"],
        per="events",
    ),
    Topic(
        "season", "이번 계절 이야기",
        "지금 계절에 이 가게를 즐기는 방법을 가게 정보에 있는 메뉴·공간과 엮어 이야기한다. "
        "오늘 날씨를 단정하지 않는다.",
        ["메뉴", "매장", "내부"],
    ),
]


def _item_key(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("name") or item.get("title") or "").strip()
    return str(item).strip()


def _event_active(item: Any, today: date) -> bool:
    """until: 2026-12-31 이 지났으면 더는 안 쓴다."""
    if not isinstance(item, dict):
        return True
    until = item.get("until")
    if not until:
        return True
    if isinstance(until, date):
        return until >= today
    try:
        return date.fromisoformat(str(until).strip()) >= today
    except ValueError:
        return True


def all_topics(cfg_topics: list[dict[str, Any]], topics_off: list[str]) -> list[Topic]:
    topics = {t.id: t for t in BUILTIN}
    order = [t.id for t in BUILTIN]
    for raw in cfg_topics:
        if not isinstance(raw, dict) or not raw.get("id"):
            continue
        tid = str(raw["id"])
        base = topics.get(tid)
        topics[tid] = Topic(
            id=tid,
            title=str(raw.get("title") or (base.title if base else tid)),
            brief=str(raw.get("brief") or (base.brief if base else "")),
            photo_tags=[str(t) for t in (raw.get("photo_tags") or (base.photo_tags if base else []))],
            needs=[str(t) for t in (raw.get("needs") or (base.needs if base else []))],
            per=str(raw.get("per") or (base.per if base else "")),
        )
        if tid not in order:
            order.append(tid)
    return [topics[tid] for tid in order if tid not in topics_off]


def subjects_for(topic: Topic, shop: dict[str, Any], today: date) -> list[Subject]:
    for need in topic.needs:
        if shop.get(need) in (None, "", [], {}):
            return []
    if not topic.per:
        return [Subject(topic)]
    items = shop.get(topic.per) or []
    if not isinstance(items, list):
        return []
    out: list[Subject] = []
    for item in items:
        key = _item_key(item)
        if not key:
            continue
        if topic.per == "events" and not _event_active(item, today):
            continue
        out.append(Subject(topic, key, item))
    return out


def pick_subject(
    shop: dict[str, Any],
    posts: list[Post],
    today: date,
    cfg_topics: list[dict[str, Any]] | None = None,
    topics_off: list[str] | None = None,
    only: str | None = None,
) -> Subject:
    """가장 오래 안 쓴 주제 → 그 안에서 가장 오래 안 쓴 항목."""
    topics = all_topics(cfg_topics or [], topics_off or [])
    if only:
        topics = [t for t in topics if t.id == only]
        if not topics:
            raise ValueError(f"'{only}' 라는 주제가 없습니다.")

    # (주제 id) → 마지막으로 쓴 때, (주제 id, 항목) → 마지막으로 쓴 때
    topic_last: dict[str, str] = {}
    key_last: dict[tuple[str, str], str] = {}
    for post in posts:
        topic_last[post.topic_id] = max(topic_last.get(post.topic_id, ""), post.created_at)
        k = (post.topic_id, post.topic_key)
        key_last[k] = max(key_last.get(k, ""), post.created_at)

    candidates: list[tuple[str, int, Topic, list[Subject]]] = []
    for order, topic in enumerate(topics):
        subs = subjects_for(topic, shop, today)
        if subs:
            candidates.append((topic_last.get(topic.id, ""), order, topic, subs))
    if not candidates:
        raise ValueError("쓸 수 있는 주제가 없습니다. shop.yaml 의 가게 정보를 채워 주세요.")

    candidates.sort(key=lambda c: (c[0], c[1]))
    _, _, topic, subs = candidates[0]
    subs_sorted = sorted(
        enumerate(subs), key=lambda pair: (key_last.get((topic.id, pair[1].key), ""), pair[0])
    )
    return subs_sorted[0][1]
