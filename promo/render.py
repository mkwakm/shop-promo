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


# ── 반자동: 앱에 붙여 넣을 글 ────────────────────────────────


def paste_text(steps: list[tuple[str, Any]], tag_style: str = "hash") -> str:
    """naver_steps 를 휴대폰 앱에 그대로 붙여 넣을 글로. 사진 자리는 [사진 1] 처럼 표시한다.

    tag_style: 'hash' = 맨 끝 줄에 #태그 (네이버 앱은 본문의 #태그를 태그로 바꾼다)
               'none' = 태그를 본문에 넣지 않는다(티스토리는 태그 칸이 따로 있다)
    """
    lines: list[str] = []
    for kind, value in steps:
        if kind == "text":
            lines.append(str(value))
        elif kind == "blank":
            if lines and lines[-1] != "":
                lines.append("")
        elif kind == "photo":
            if lines and lines[-1] != "":
                lines.append("")
            lines += [f"[사진 {int(value) + 1}]", ""]
        elif kind == "tags" and tag_style == "hash":
            if lines and lines[-1] != "":
                lines.append("")
            lines.append(" ".join(f"#{t}" for t in value))
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def manual_kit(post_title: str, draft: Any, channels: list[str], photo_count: int, shop: dict[str, Any]) -> str:
    """반자동 메일 본문: 채널마다 제목 · 본문 · 태그를 복사하기 좋게."""
    bar = "━" * 14
    out: list[str] = [
        f"{shop.get('name', '')} 블로그에 올릴 글입니다 — {post_title}",
        "",
        "올리는 법",
        "1) 첨부한 사진을 휴대폰에 저장합니다(사진 번호 = 첨부 순서).",
        "2) 블로그 앱에서 새 글을 열고 아래 제목과 본문을 붙여 넣습니다.",
        "3) [사진 1] 같은 표시가 있는 자리에 그 사진을 넣고, 표시 글자는 지웁니다.",
        "4) 발행(또는 예약 발행)을 누릅니다.",
    ]
    if photo_count == 0:
        out[3] = "1) 이번 글에는 사진이 없습니다."
    for channel in channels:
        blog = draft.blog(channel)
        if blog is None:
            continue
        name = "네이버 블로그" if channel == "naver" else "티스토리"
        steps = naver_steps(blog, photo_count, shop)
        out += ["", bar, f"■ {name}", bar, "", "[제목]", blog.title, "", "[본문]"]
        if channel == "naver":
            out.append(paste_text(steps, "hash"))
        else:
            out.append(paste_text(steps, "none"))
            tags = blog_tags(blog, shop, TISTORY_TAG_MAX)
            if tags:
                out += ["", "[태그] (태그 칸에 하나씩)", ", ".join(tags)]
    return "\n".join(out).strip() + "\n"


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
