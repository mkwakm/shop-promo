"""초안을 채널별로 올릴 모양으로 조립한다.

주소·영업시간·전화번호 같은 가게 정보는 AI 가 쓰지 않고 **여기서 shop.yaml 값을 그대로** 붙인다.
틀리면 가장 곤란한 내용이라서 지어낼 여지를 두지 않는다.
"""
from __future__ import annotations

import html
import re
from typing import Any

from .models import BlogPost

IG_CAPTION_MAX = 2200
IG_HASHTAG_MAX = 5  # 인스타그램이 글 하나에 해시태그를 5개까지로 줄였다(2025-12)
NAVER_TAG_MAX = 30
TISTORY_TAG_MAX = 10


def _lines(value: Any) -> list[str]:
    if value in (None, "", [], {}):
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [str(value).strip()]


def info_rows(shop: dict[str, Any]) -> list[tuple[str, str]]:
    """글 끝에 붙는 가게 정보. (이름표, 값)."""
    rows: list[tuple[str, str]] = []

    def add(label: str, key: str, joiner: str = " / ") -> None:
        vals = _lines(shop.get(key))
        if vals:
            rows.append((label, joiner.join(vals)))

    add("주소", "address")
    add("오시는 길", "directions")
    add("영업시간", "hours")
    add("휴무", "closed")
    add("주차", "parking")
    add("전화", "phone")
    add("예약", "reservation")
    links = shop.get("links") or {}
    if isinstance(links, dict):
        names = {"naver_place": "네이버 지도", "instagram": "인스타그램", "homepage": "홈페이지", "kakao": "카카오톡 채널"}
        for key, value in links.items():
            if str(value or "").strip():
                rows.append((names.get(key, key), str(value).strip()))
    return rows


def clean_tag(tag: str) -> str:
    """'# 딸기 라떼!' → '딸기라떼'. 태그에는 글자·숫자·밑줄만."""
    return re.sub(r"[^\w]", "", str(tag), flags=re.UNICODE)


def merge_tags(*groups: list[str], limit: int) -> list[str]:
    out: list[str] = []
    for group in groups:
        for tag in group:
            t = clean_tag(tag)
            if t and t.lower() not in [x.lower() for x in out]:
                out.append(t)
    return out[:limit]


def blog_tags(blog: BlogPost, shop: dict[str, Any], limit: int) -> list[str]:
    """shop.yaml 의 hashtags(항상 붙일 것)를 앞에, AI 가 고른 것을 뒤에."""
    return merge_tags(_lines(shop.get("hashtags")), blog.tags, limit=limit)


# ── 티스토리: HTML ───────────────────────────────────────────


def blog_html(blog: BlogPost, photo_urls: list[str], shop: dict[str, Any]) -> str:
    """티스토리 본문. photo_urls[i] 가 비어 있으면 그 사진은 뺀다(공개 주소가 없을 때)."""
    e = html.escape
    parts: list[str] = []
    notice = str(shop.get("ad_notice") or "").strip()
    if notice:
        parts.append(f'<p style="color:#888;font-size:0.9em;">{e(notice)}</p>')
    for block in blog.blocks:
        if block.kind == "heading":
            parts.append(f"<h3>{e(block.text.strip())}</h3>")
        elif block.kind == "text":
            text = block.text.strip()
            if text:
                parts.append("<p>" + "<br>".join(e(line) for line in text.split("\n")) + "</p>")
        elif block.kind == "photo":
            idx = block.photo - 1
            if 0 <= idx < len(photo_urls) and photo_urls[idx]:
                alt = e(block.text.strip() or str(shop.get("name", "")))
                parts.append(
                    f'<p style="text-align:center;"><img src="{e(photo_urls[idx])}" alt="{alt}" '
                    'style="max-width:100%;height:auto;"></p>'
                )
    rows = info_rows(shop)
    if rows:
        parts.append("<hr>")
        parts.append(f"<h3>{e(str(shop.get('name', '')))}</h3>")
        items = []
        for label, value in rows:
            if re.match(r"https?://", value):
                items.append(f'<li>{e(label)}: <a href="{e(value)}">{e(value)}</a></li>')
            else:
                items.append(f"<li>{e(label)}: {e(value)}</li>")
        parts.append("<ul>" + "".join(items) + "</ul>")
    return "\n".join(parts)


# ── 네이버: 타자로 칠 순서 ────────────────────────────────────


def naver_steps(blog: BlogPost, photo_count: int, shop: dict[str, Any]) -> list[tuple[str, Any]]:
    """네이버 편집기에 넣을 순서. ('text', 한 줄) / ('blank', None) / ('photo', 사진 번호(0부터)).

    네이버 편집기는 HTML 을 받지 않아서 사람처럼 한 줄씩 넣는다. 태그는 맨 끝 줄에 '#태그' 로 —
    네이버 편집기가 본문의 #태그를 태그로 바꿔 준다.
    """
    steps: list[tuple[str, Any]] = []
    notice = str(shop.get("ad_notice") or "").strip()
    if notice:
        steps += [("text", notice), ("blank", None)]
    for block in blog.blocks:
        if block.kind == "heading":
            if steps and steps[-1][0] != "blank":
                steps.append(("blank", None))
            steps += [("text", f"▪ {block.text.strip()}"), ("blank", None)]
        elif block.kind == "text":
            for line in block.text.strip().split("\n"):
                if line.strip():
                    steps.append(("text", line.strip()))
            steps.append(("blank", None))
        elif block.kind == "photo":
            idx = block.photo - 1
            if 0 <= idx < photo_count:
                steps.append(("photo", idx))
    rows = info_rows(shop)
    if rows:
        steps += [("text", "━━━━━━━━━━"), ("text", str(shop.get("name", "")))]
        steps += [("text", f"{label}: {value}") for label, value in rows]
        steps.append(("blank", None))
    tags = blog_tags(blog, shop, NAVER_TAG_MAX)
    if tags:
        steps.append(("tags", tags))
    while steps and steps[-1][0] == "blank":
        steps.pop()
    return steps


# ── 인스타그램 ───────────────────────────────────────────────


def instagram_caption(caption: str, hashtags: list[str], shop: dict[str, Any]) -> str:
    """본문 + 가게 정보 몇 줄 + 해시태그. 2,200자를 넘으면 본문을 줄인다."""
    info: list[str] = []
    for icon, key in (("📍", "address"), ("⏰", "hours"), ("🚫", "closed"), ("📞", "phone")):
        vals = _lines(shop.get(key))
        if vals:
            info.append(f"{icon} {' / '.join(vals)}")
    if info:
        info.insert(0, str(shop.get("name", "")).strip())
    tags = merge_tags(_lines(shop.get("hashtags")), hashtags, limit=IG_HASHTAG_MAX)
    tag_line = " ".join(f"#{t}" for t in tags)
    notice = str(shop.get("ad_notice") or "").strip()

    tail = "\n\n".join(part for part in ("\n".join(info), tag_line) if part)
    head = notice + "\n\n" if notice else ""
    body = caption.strip()
    room = IG_CAPTION_MAX - len(head) - len(tail) - 2
    if len(body) > room:
        body = body[: max(0, room - 1)].rstrip() + "…"
    return (head + body + ("\n\n" + tail if tail else "")).strip()


# ── 미리보기 ─────────────────────────────────────────────────


def preview_html(title: str, sections: list[tuple[str, str]]) -> str:
    """output/ 에 떨어뜨리는 한 장짜리 미리보기."""
    e = html.escape
    body = "".join(f"<section><h2>{e(name)}</h2>{content}</section>" for name, content in sections)
    return (
        "<!doctype html><html lang='ko'><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(title)}</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:720px;margin:24px auto;padding:0 16px;"
        "line-height:1.7}section{border:1px solid #ddd;border-radius:12px;padding:16px 20px;margin:20px 0}"
        "h2{font-size:15px;color:#666;margin:0 0 12px}img{max-width:100%;border-radius:8px}"
        "pre{white-space:pre-wrap;font-family:inherit}</style>"
        f"<h1>{e(title)}</h1>{body}</html>"
    )
