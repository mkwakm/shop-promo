"""글 기록을 data/posts/ 에 글 하나당 파일 하나로 둔다.

파일을 글마다 나눈 이유: 회사 PC 와 집 PC 가 같은 저장소를 쓰므로, 한 파일에 몰아 두면
git 으로 합칠 때 충돌한다.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from .models import Post


def load_posts(posts_dir: Path) -> list[Post]:
    """오래된 것부터. 깨진 파일은 건너뛴다(하나 때문에 전체가 멈추면 안 된다)."""
    posts: list[Post] = []
    if not posts_dir.exists():
        return posts
    for path in sorted(posts_dir.glob("*.json")):
        try:
            posts.append(Post.from_json(json.loads(path.read_text(encoding="utf-8"))))
        except (ValueError, KeyError, TypeError):
            continue
    posts.sort(key=lambda p: (p.created_at, p.id))
    return posts


def save_post(posts_dir: Path, post: Post) -> Path:
    """쓰다가 멈춰도 반쪽 파일이 남지 않게 임시 파일에 쓴 뒤 바꿔치기한다."""
    posts_dir.mkdir(parents=True, exist_ok=True)
    path = posts_dir / f"{post.id}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(post.to_json(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def new_post_id(posts_dir: Path, now: datetime, topic_id: str) -> str:
    base = f"{now:%Y-%m-%d-%H%M}-{topic_id}"
    candidate, n = base, 2
    while (posts_dir / f"{candidate}.json").exists():
        candidate = f"{base}-{n}"
        n += 1
    return candidate


def recent_titles(posts: list[Post], limit: int = 12) -> list[str]:
    titles: list[str] = []
    for post in reversed(posts):
        for blog in (post.draft or {}).get("blogs") or []:
            title = str(blog.get("title") or "").strip()
            if title and title not in titles:
                titles.append(title)
        if len(titles) >= limit:
            break
    return titles[:limit]


def photo_use_counts(posts: list[Post]) -> dict[str, tuple[int, str]]:
    """사진 파일 이름 → (쓴 횟수, 마지막으로 쓴 때)."""
    counts: dict[str, tuple[int, str]] = {}
    for post in posts:
        for name in post.photos:
            n, _ = counts.get(name, (0, ""))
            counts[name] = (n + 1, post.created_at)
    return counts
