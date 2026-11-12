"""이번에 쓸 글 고르기: 글 형식 → 주제 → 항목.

글 형식(format) 4가지를 차례로 돌린다(사용자: "하루는 오늘의 추천 메뉴, 다른 하루는 감성 문구 …
4가지 정도로 돌려야 다양성도 생기고 보는 사람도 안 지루하다").

    추천 메뉴 → 감성 한 줄 → 카페 이야기 → 방문 안내 → 추천 메뉴 → …

1) 가장 오래 안 쓴 **형식**을 고른다(한 번도 안 쓴 형식이 먼저, 같으면 적힌 순서).
2) 그 형식에 속한 **주제** 가운데 가장 오래 안 쓴 것을 고른다.
3) 주제 안에 **항목**이 여럿이면(메뉴·강점·글감) 가장 오래 안 쓴 항목을 고른다.
   메뉴가 30개여도 형식은 그대로 4가지가 번갈아 나오고, 추천 메뉴 글 안에서 메뉴가 돌아간다.

예외: 새로 적은 이벤트(아직 한 번도 안 알린 것)는 차례를 기다리지 않고 바로 다음 글로 알린다.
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
    # 'themes' — 감성 글의 글감 목록(THEMES 또는 shop.yaml 의 feel_themes)에서 하나씩
    per: str = ""


@dataclass
class Format:
    """글 형식. 같은 가게 이야기라도 형식이 다르면 다른 글이 된다."""

    id: str
    title: str
    style: str  # 글쓴이(AI)에게 주는 형식 안내
    topics: list[str] = field(default_factory=list)
    length: float = 1.0  # 블로그 글 길이 배수(감성 글은 짧은 게 낫다)


@dataclass
class Subject:
    """이번 글: 형식 + 주제 + 항목."""

    topic: Topic
    key: str = ""
    item: Any = None
    format: Format | None = None

    @property
    def title(self) -> str:
        return f"{self.topic.title}: {self.key}" if self.key else self.topic.title

    @property
    def label(self) -> str:
        """기록·알림에 보이는 이름. 예: '오늘의 추천 메뉴 · 아메리카노'"""
        what = self.key or self.topic.title
        return f"{self.format.title} · {what}" if self.format else what

    @property
    def photo_key(self) -> str:
        """사진을 고를 때 쓰는 이름. 글감(감성 글)은 사진 이름과 견줄 것이 아니다."""
        return "" if self.topic.per == "themes" else self.key


# 감성 글의 글감. 숫자는 넣지 않는다(발행 전 검사가 가게 정보에 없는 숫자를 거른다).
THEMES: list[str] = [
    "바쁜 하루 사이의 짧은 쉼",
    "혼자 보내는 시간의 좋음",
    "오랜만에 만난 친구와의 수다",
    "한 주를 시작하는 마음",
    "퇴근길, 오늘도 수고한 나에게",
    "계절이 바뀌는 걸 느끼는 순간",
    "커피 향이 주는 위로",
    "창가 자리에서 멍하니 있는 시간",
    "작은 사치가 필요한 날",
    "책 한 권과 커피 한 잔",
    "주말의 느긋한 오후",
    "단골 가게가 있다는 것",
]

BUILTIN: list[Topic] = [
    Topic(
        "menu", "메뉴",
        "아래 메뉴 하나를 다룬다. 가게 정보에 적힌 설명·가격을 바탕으로, 어떤 사람에게 어울리는지, "
        "어떻게 즐기면 좋은지를 이야기한다.",
        ["메뉴", "음식", "상품"],
        per="menu",
    ),
    Topic(
        "feel", "글감",
        "아래 글감으로 읽는 사람이 공감할 글을 쓴다. 글감은 방향일 뿐이니 문장을 그대로 옮기지 않는다.",
        ["감성", "분위기", "내부", "매장", "좌석", "메뉴"],
        per="themes",
    ),
    Topic(
        "strength", "우리 가게가 지키는 것",
        "아래 한 가지를 중심으로, 왜 그렇게 하는지와 손님에게 어떤 점이 좋은지를 이야기한다.",
        ["작업", "재료", "매장", "내부"],
        per="strengths",
    ),
    Topic(
        "story", "가게 이야기",
        "가게를 열게 된 계기와 지금까지의 이야기를 가게 정보의 story 를 바탕으로 들려준다.",
        ["사장", "작업", "매장", "내부"],
        needs=["story"],
    ),
    Topic(
        "intro", "가게 소개",
        "이 가게를 처음 알게 된 사람에게 어떤 곳인지 소개한다. 무엇을 하는 가게이고 어떤 점이 "
        "다른지 가게 정보에 있는 내용으로 풀어 쓴다.",
        ["매장", "외관", "내부", "대표"],
    ),
    Topic(
        "mood", "공간·자리",
        "사진에 보이는 공간과 자리를 소개한다. 누구와 어떤 때 오기 좋은지 이야기한다.",
        ["내부", "매장", "인테리어", "좌석"],
    ),
    Topic(
        "directions", "오시는 길·주차",
        "처음 오는 사람이 헤매지 않게 위치·오시는 길·주차를 안내한다. 가게 정보에 적힌 것만 쓴다.",
        ["외관", "간판", "주차", "매장"],
        needs=["address"],
    ),
    Topic(
        "hours", "영업시간·휴무",
        "영업시간과 쉬는 날을 알기 쉽게 안내하고, 방문하기 좋은 때를 가게 정보 범위 안에서 권한다.",
        ["외관", "매장", "내부"],
        needs=["hours"],
    ),
    Topic(
        "season", "이번 계절",
        "지금 계절에 이 가게를 즐기는 방법을 가게 정보에 있는 메뉴·공간과 엮어 이야기한다. "
        "오늘 날씨를 단정하지 않는다.",
        ["메뉴", "매장", "내부"],
    ),
    Topic(
        "event", "이벤트",
        "아래 이벤트를 안내한다. 기간·조건·내용은 가게 정보에 적힌 그대로만 쓴다.",
        ["이벤트", "메뉴", "매장"],
        per="events",
    ),
]

FORMATS: list[Format] = [
    Format(
        "pick", "오늘의 추천 메뉴",
        "메뉴 하나를 '오늘의 추천'으로 권하는 글이다. 인스타그램 첫 줄과 블로그 제목에 '오늘의 추천'이라는 "
        "말과 메뉴 이름이 들어가게 쓴다. 이 메뉴가 어떤 순간, 어떤 사람에게 어울리는지와 맛있게 즐기는 "
        "방법을 가게 정보 범위 안에서 이야기한다. 설명서처럼 나열하지 말고 권하는 말투로.",
        ["menu"],
    ),
    Format(
        "feel", "감성 한 줄",
        "읽는 사람이 '내 얘기다' 하고 공감할 글이다. 가게 자랑이 아니라 읽는 사람의 하루에 말을 건넨다. "
        "인스타그램은 두 줄에서 네 줄의 짧은 글귀가 중심이고, 가게 이야기는 맨 끝에 한 줄만 덧붙인다. "
        "블로그는 짧은 수필처럼 쓰고, 끝에서 사진에 보이는 가게의 한 장면으로 자연스럽게 이어 준다. "
        "가격·영업시간 같은 정보는 본문에 넣지 않는다. 유명한 글귀·노래 가사·시를 가져오지 않고 직접 쓴다. "
        "읽는 사람의 처지를 단정하지 않고(누구나 힘들다는 식으로), 담담하게.",
        ["feel"],
        length=0.6,
    ),
    Format(
        "story", "카페 이야기",
        "가게 안쪽 이야기를 들려주는 글이다. 손님이 평소에 보지 못하는 준비 과정, 그렇게 하는 이유, "
        "사장님의 생각을 가게 정보에 적힌 범위 안에서 풀어 쓴다. 광고 문구보다 담담한 이야기체로. "
        "인스타그램 첫 줄은 궁금증이 생기는 한 문장으로.",
        ["strength", "story", "intro"],
    ),
    Format(
        "visit", "방문 안내·소식",
        "처음 오는 사람에게 도움이 되는 실용적인 글이다. 무엇이 어디에 있고 언제 오면 좋은지를 "
        "가게 정보에 적힌 대로 알기 쉽게 정리한다. 인스타그램은 저장해 두고 볼 만한 짧은 안내로.",
        ["mood", "directions", "hours", "season", "event"],
    ),
]
EVENT_TOPIC = "event"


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


def all_topics(cfg_topics: list[dict[str, Any]] | None = None, topics_off: list[str] | None = None) -> list[Topic]:
    topics = {t.id: t for t in BUILTIN}
    order = [t.id for t in BUILTIN]
    for raw in cfg_topics or []:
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
    off = topics_off or []
    return [topics[tid] for tid in order if tid not in off]


def resolve_formats(
    cfg_formats: list[Any] | None = None, cfg_topics: list[dict[str, Any]] | None = None
) -> list[Format]:
    """shop.yaml 의 formats(돌릴 형식과 순서)를 읽는다. 비어 있으면 기본 4가지.

    - 글자만 적으면 기본 형식의 id: [pick, feel, story, visit]
    - 새 형식은 {id, title, style, topics, length} 로.
    - 직접 더한 주제(topics:)는 format: 으로 넣을 형식을 정한다(안 적으면 story).
    잘못 적었으면 ValueError.
    """
    builtin = {f.id: f for f in FORMATS}
    formats: list[Format] = []
    for raw in cfg_formats or [f.id for f in FORMATS]:
        if isinstance(raw, str):
            if raw not in builtin:
                raise ValueError(f"formats 의 '{raw}' 는 없는 형식입니다. 쓸 수 있는 것: {', '.join(builtin)}")
            base = builtin[raw]
            fmt = Format(base.id, base.title, base.style, list(base.topics), base.length)
        elif isinstance(raw, dict) and raw.get("id"):
            base = builtin.get(str(raw["id"]))
            fmt = Format(
                id=str(raw["id"]),
                title=str(raw.get("title") or (base.title if base else raw["id"])),
                style=str(raw.get("style") or (base.style if base else "")),
                topics=[str(t) for t in (raw.get("topics") or (base.topics if base else []))],
                length=float(raw.get("length") or (base.length if base else 1.0)),
            )
            if not fmt.topics:
                raise ValueError(f"formats 의 '{fmt.id}' 에 topics(다룰 주제)가 없습니다.")
        else:
            raise ValueError("formats 는 형식 id 를 적거나 {id, title, style, topics} 로 적어야 합니다.")
        if any(f.id == fmt.id for f in formats):
            raise ValueError(f"formats 에 '{fmt.id}' 가 두 번 있습니다.")
        formats.append(fmt)
    if not formats:
        raise ValueError("formats 가 비어 있습니다.")

    for raw in cfg_topics or []:  # 직접 더한 주제를 형식에 넣는다
        if not isinstance(raw, dict) or not raw.get("id"):
            continue
        tid = str(raw["id"])
        if any(tid in f.topics for f in formats):
            continue
        want = str(raw.get("format") or "story")
        target = next((f for f in formats if f.id == want), formats[-1])
        target.topics.append(tid)
    return formats


def subjects_for(
    topic: Topic, shop: dict[str, Any], today: date, themes: list[str] | None = None
) -> list[Subject]:
    for need in topic.needs:
        if shop.get(need) in (None, "", [], {}):
            return []
    if not topic.per:
        return [Subject(topic)]
    items = (themes or THEMES) if topic.per == "themes" else (shop.get(topic.per) or [])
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
    cfg_formats: list[Any] | None = None,
    only_format: str | None = None,
    themes: list[str] | None = None,
) -> Subject:
    """가장 오래 안 쓴 형식 → 그 안에서 가장 오래 안 쓴 주제 → 가장 오래 안 쓴 항목."""
    topics = {t.id: t for t in all_topics(cfg_topics, topics_off)}
    formats = resolve_formats(cfg_formats, cfg_topics)
    if only_format:
        formats = [f for f in formats if f.id == only_format]
        if not formats:
            raise ValueError(f"'{only_format}' 라는 형식이 없습니다.")
    if only:
        if only not in topics:
            raise ValueError(f"'{only}' 라는 주제가 없습니다.")
        home = next((f for f in formats if only in f.topics), None) or Format("free", topics[only].title, "", [only])
        formats = [Format(home.id, home.title, home.style, [only], home.length)]

    format_last: dict[str, str] = {}
    topic_last: dict[str, str] = {}
    key_last: dict[tuple[str, str], str] = {}
    for post in posts:
        format_last[post.format_id] = max(format_last.get(post.format_id, ""), post.created_at)
        topic_last[post.topic_id] = max(topic_last.get(post.topic_id, ""), post.created_at)
        k = (post.topic_id, post.topic_key)
        key_last[k] = max(key_last.get(k, ""), post.created_at)

    def oldest(subs: list[Subject]) -> Subject:
        ranked = sorted(enumerate(subs), key=lambda p: (key_last.get((p[1].topic.id, p[1].key), ""), p[0]))
        return ranked[0][1]

    # 새 이벤트는 차례를 기다리지 않는다
    if not only and EVENT_TOPIC in topics:
        home = next((f for f in formats if EVENT_TOPIC in f.topics), None)
        if home is not None:
            fresh = [
                s for s in subjects_for(topics[EVENT_TOPIC], shop, today)
                if (EVENT_TOPIC, s.key) not in key_last
            ]
            if fresh:
                fresh[0].format = home
                return fresh[0]

    order = sorted(enumerate(formats), key=lambda p: (format_last.get(p[1].id, ""), p[0]))
    for _, fmt in order:
        candidates: list[tuple[str, int, list[Subject]]] = []
        for n, tid in enumerate(fmt.topics):
            topic = topics.get(tid)
            if topic is None:
                continue
            subs = subjects_for(topic, shop, today, themes)
            if subs:
                candidates.append((topic_last.get(tid, ""), n, subs))
        if not candidates:
            continue  # 이 형식으로 쓸 거리가 없다(예: 메뉴를 안 적음) → 다음 형식
        candidates.sort(key=lambda c: (c[0], c[1]))
        subject = oldest(candidates[0][2])
        subject.format = fmt
        return subject
    raise ValueError("쓸 수 있는 주제가 없습니다. shop.yaml 의 가게 정보를 채워 주세요.")
