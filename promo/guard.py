"""발행 전 자동 검사.

글은 사람이 확인하지 않고 그대로 올라간다. 그래서 AI 가 쓴 글에서 "가게 정보에 없는 사실"로
보이는 것을 기계적으로 걸러 낸다. 걸리면 고쳐 쓰게 하고, 끝내 못 고치면 올리지 않는다.

검사하는 것
- 숫자: 글에 나온 숫자는 가게 정보에 있는 숫자여야 한다(가격·시간·전화·기간·수량).
  틀린 가격이나 영업시간이 가게 이름으로 나가는 게 가장 곤란하다.
- 할인·이벤트·무료·증정 같은 말: 가게 정보(주로 events)에 그 말이 있을 때만.
- 손님인 척하는 후기 말투: 가게가 쓴 글이 후기처럼 보이면 소비자를 속이는 광고가 된다.
- 근거가 필요한 표현(1위, 최저가 …)과 shop.yaml 의 writer.banned_words.
- 모양: 채널 누락, 빈 제목, 없는 사진 번호, 길이.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from .config import BLOG_CHANNELS, shop_strings
from .models import Draft

PROMO_WORDS = ["할인", "이벤트", "무료", "공짜", "증정", "쿠폰", "1+1", "사은품", "덤으로", "특가", "세일", "프로모션"]
REVIEW_WORDS = ["내돈내산", "솔직후기", "솔직 후기", "방문후기", "방문 후기", "다녀왔", "가봤", "먹어봤", "재방문 의사"]
DEFAULT_BANNED = ["1위", "최저가", "유일한", "완치", "치료", "효능", "부작용", "100%", "보장합니다"]

IG_CAPTION_MAX = 2200
TITLE_MAX = 80

# 오전 8시 / 8시 30분 / 08:00
_TIME = re.compile(r"(\d{1,2})\s*:\s*(\d{2})|(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분|\s*반)?")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _digits(token: str) -> str:
    """4,500 → 4500, 08 → 8, 0.5 는 그대로."""
    t = token.replace(",", "")
    if "." in t:
        return t.rstrip("0").rstrip(".") or "0"
    return str(int(t)) if t.isdigit() else t


def numbers_in(text: str) -> set[str]:
    return {_digits(m.group(0)) for m in _NUMBER.finditer(text)}


def allowed_numbers(shop: dict[str, Any], today: date) -> set[str]:
    """글에 써도 되는 숫자: 가게 정보의 숫자 + 그 시각의 12시간 표기 + 오늘 날짜."""
    allowed: set[str] = set()
    for s in shop_strings(shop):
        allowed |= numbers_in(s)
        for m in _TIME.finditer(s):
            hour = int(m.group(1) or m.group(3))
            if 12 < hour <= 24:  # 21:00 → "밤 9시" 로 써도 같은 말
                allowed.add(str(hour - 12))
            if hour == 0:
                allowed.add("12")
    allowed |= {str(today.year), str(today.month), str(today.day)}
    return allowed


def _texts(draft: Draft, channels: list[str]) -> list[tuple[str, str]]:
    """(어디, 글) 목록."""
    out: list[tuple[str, str]] = []
    for blog in draft.blogs:
        if blog.channel not in channels:
            continue
        where = "네이버 글" if blog.channel == "naver" else "티스토리 글"
        out.append((f"{where} 제목", blog.title))
        for block in blog.blocks:
            if block.kind != "photo":
                out.append((where, block.text))
        out.append((f"{where} 태그", " ".join(blog.tags)))
    if "instagram" in channels:
        out.append(("인스타그램 글", draft.instagram_caption))
        out.append(("인스타그램 해시태그", " ".join(draft.instagram_hashtags)))
    return out


def check_draft(
    draft: Draft,
    shop: dict[str, Any],
    channels: list[str],
    photo_count: int,
    today: date,
    banned_words: list[str] | None = None,
) -> list[str]:
    """문제를 사람이 읽을 수 있는 문장 목록으로. 비어 있으면 통과."""
    problems: list[str] = []
    corpus = "\n".join(shop_strings(shop))
    allowed = allowed_numbers(shop, today)
    banned = DEFAULT_BANNED + [str(w) for w in (banned_words or []) if str(w).strip()]

    # ── 모양 ──
    for channel in channels:
        if channel not in BLOG_CHANNELS:
            continue
        name = "네이버" if channel == "naver" else "티스토리"
        blog = draft.blog(channel)
        if blog is None:
            problems.append(f"{name} 블로그 글이 없습니다(blogs 에 channel='{channel}' 글이 필요).")
            continue
        if not blog.title.strip():
            problems.append(f"{name} 글의 제목이 비어 있습니다.")
        if len(blog.title) > TITLE_MAX:
            problems.append(f"{name} 글의 제목이 너무 깁니다({len(blog.title)}자, {TITLE_MAX}자 이내로).")
        body = "".join(b.text for b in blog.blocks if b.kind == "text")
        if len(body) < 200:
            problems.append(f"{name} 글의 본문이 너무 짧습니다({len(body)}자).")
        used = [b.photo for b in blog.blocks if b.kind == "photo"]
        for idx in used:
            if not 1 <= idx <= photo_count:
                problems.append(f"{name} 글에 없는 사진 번호 {idx} 가 있습니다(사진은 1~{photo_count}번).")
        if len(set(used)) != len(used):
            problems.append(f"{name} 글에 같은 사진이 두 번 들어갔습니다.")
        for b in blog.blocks:
            if b.kind != "photo" and "#" in b.text:
                problems.append(f"{name} 글 본문에 # 이 있습니다. 태그는 tags 에만 넣어 주세요.")
                break
    if len(draft.blogs) != len({b.channel for b in draft.blogs}):
        problems.append("같은 채널의 블로그 글이 두 개 있습니다.")

    if "instagram" in channels:
        if not draft.instagram_caption.strip():
            problems.append("인스타그램 글이 비어 있습니다.")
        if len(draft.instagram_caption) > IG_CAPTION_MAX - 400:
            problems.append("인스타그램 글이 너무 깁니다(가게 정보·해시태그가 붙을 자리가 필요).")
        if "#" in draft.instagram_caption:
            problems.append("인스타그램 글 본문에 # 이 있습니다. 해시태그는 instagram_hashtags 에만 넣어 주세요.")

    # ── 내용 ──
    for where, text in _texts(draft, channels):
        extra = sorted(numbers_in(text) - allowed, key=lambda s: (len(s), s))
        if extra:
            problems.append(
                f"{where}에 가게 정보에 없는 숫자가 있습니다: {', '.join(extra)}. "
                "숫자는 가게 정보에 적힌 것만, 적힌 표기 그대로 쓰세요."
            )
        for word in PROMO_WORDS:
            if word in text and word not in corpus:
                problems.append(f"{where}에 '{word}' 가 있는데 가게 정보에는 그런 내용이 없습니다.")
        for word in REVIEW_WORDS:
            if word in text:
                problems.append(f"{where}에 손님 후기처럼 읽히는 표현 '{word}' 가 있습니다. 가게 입장에서 쓰세요.")
        for word in banned:
            if word in text and word not in corpus:
                problems.append(f"{where}에 쓰지 않기로 한 표현 '{word}' 가 있습니다.")

    # 같은 문제를 여러 번 말하지 않는다
    seen: list[str] = []
    for p in problems:
        if p not in seen:
            seen.append(p)
    return seen
