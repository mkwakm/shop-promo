"""글 창고(drafts/): 미리 써 둔 글을 차례대로 꺼내 올린다 — API 사용료 0원.

사용자가 "돈이 안 드는 방법"을 물어 정한 방식(2026-11-16). 글은 Claude Code 대화(구독) 안에서 한두 달 치를
미리 써서 drafts/ 에 넣어 두고, PC 의 프로그램은 꺼내 올리기만 한다. API 키가 필요 없다.

파일 하나가 글 한 편: drafts/<아무 이름>.json
    {
      "format": "pick",                  글 형식 (pick · feel · story · visit)
      "topic": "menu",                   주제 id
      "key": "아메리카노",                 항목(메뉴 이름·글감 등, 없으면 "")
      "photos": ["ab12cd34ef56.jpg"],    media/ 의 사진 파일 이름. 본문의 사진 번호는 이 순서(1부터)
      "draft": { blogs: [...], instagram_caption: "...", instagram_hashtags: [...] }
    }

꺼내는 순서: 형식 로테이션이 고른 (형식, 주제, 항목)과 꼭 맞는 글 → 같은 형식의 글 → 아무 글.
(창고가 한쪽 형식만 남아도 올리기는 계속한다.) 같은 조건이면 파일 이름 순.
꺼낸 글도 **발행 전 검사(guard)를 다시 거친다** — 그 사이 가격이나 영업시간을 고쳤을 수 있다.
쓴 글은 파일을 지운다(내용은 data/posts/ 의 글 기록에 남는다).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from .config import Config
from .guard import check_draft
from .models import Draft
from .photos import Photo
from .topics import Format, Subject, Topic, all_topics, resolve_formats

LOW = 3  # 이만큼 남으면 채우라고 알린다


@dataclass
class Entry:
    path: Path
    format: str
    topic: str
    key: str
    photos: list[str]
    draft: Draft


def stock_dir(cfg: Config) -> Path:
    return cfg.root / "drafts"


def load_stock(cfg: Config) -> tuple[list[Entry], list[str]]:
    """(쓸 수 있는 글, 읽지 못한 파일 안내). 파일 이름 순."""
    entries: list[Entry] = []
    problems: list[str] = []
    folder = stock_dir(cfg)
    if not folder.exists():
        return entries, problems
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            entries.append(
                Entry(
                    path=path,
                    format=str(data["format"]),
                    topic=str(data["topic"]),
                    key=str(data.get("key") or ""),
                    photos=[str(p) for p in data.get("photos") or []],
                    draft=Draft.model_validate(data["draft"]),
                )
            )
        except Exception as e:  # 파일 하나가 깨져도 나머지는 쓴다
            problems.append(f"drafts/{path.name}: 읽지 못했습니다({e.__class__.__name__}).")
    return entries, problems


def to_subject(cfg: Config, entry: Entry) -> Subject:
    """창고 글의 (형식, 주제, 항목)을 Subject 로. 모르는 id 여도 올릴 수 있게 임시로 만든다."""
    topics = {t.id: t for t in all_topics(cfg.topics, [])}
    topic = topics.get(entry.topic) or Topic(entry.topic, entry.topic, "")
    formats = {f.id: f for f in resolve_formats(cfg.formats, cfg.topics)}
    fmt = formats.get(entry.format) or next(
        (f for f in resolve_formats(None, cfg.topics) if f.id == entry.format), Format(entry.format, entry.format, "")
    )
    return Subject(topic, entry.key, None, fmt)


def check_entry(cfg: Config, entry: Entry, photos: list[Photo], channels: list[str], today: date) -> list[str]:
    """이 글을 지금 올려도 되는지. 문제 목록(비면 통과)."""
    have = {p.file for p in photos}
    missing = [name for name in entry.photos if name not in have]
    if missing:
        return [f"사진이 media/ 에 없습니다: {', '.join(missing)}"]
    return check_draft(
        entry.draft, cfg.shop, channels, len(entry.photos), today, cfg.writer.get("banned_words") or []
    )


def take(
    cfg: Config, want: Subject, photos: list[Photo], channels: list[str], today: date
) -> tuple[Entry | None, list[str]]:
    """로테이션이 원하는 글에 가장 가까운, 검사를 통과한 글 하나. (글, 건너뛴 글 안내)."""
    entries, notes = load_stock(cfg)
    want_format = want.format.id if want.format else ""

    def rank(e: Entry) -> int:
        if e.format == want_format and e.topic == want.topic.id and e.key == want.key:
            return 0
        if e.format == want_format and e.topic == want.topic.id:
            return 1
        return 2 if e.format == want_format else 3

    for entry in sorted(entries, key=lambda e: (rank(e), e.path.name)):
        problems = check_entry(cfg, entry, photos, channels, today)
        if not problems:
            return entry, notes
        notes.append(f"drafts/{entry.path.name} 은 건너뜁니다: {problems[0]}")
    return None, notes


def counts(cfg: Config) -> dict[str, int]:
    out: dict[str, int] = {}
    for entry in load_stock(cfg)[0]:
        out[entry.format] = out.get(entry.format, 0) + 1
    return out


def remaining(cfg: Config) -> int:
    return len(load_stock(cfg)[0])


def write_entry(cfg: Config, name: str, data: dict[str, Any]) -> Path:
    """글 한 편을 창고에 넣는다(글을 채우는 쪽에서 쓴다)."""
    folder = stock_dir(cfg)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name if name.endswith(".json") else name + ".json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
