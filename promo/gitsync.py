"""git 으로 사진과 글 기록을 맞춘다.

왜 필요한가
- 인스타그램은 사진을 **공개 주소**에서 받아 간다. media/ 를 GitHub 에 올려 그 주소를 쓴다.
- 회사 PC 와 집 PC 가 같은 저장소를 쓰면, 한쪽이 올린 글을 다른 쪽이 또 올리면 안 된다.
  실행 전에 받고(pull) 끝나면 올린다(push).

git 이 없거나 원격 저장소가 없으면 조용히 건너뛴다. 실패해도 프로그램은 멈추지 않고 경고만 돌려준다.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

TRACKED = ["media", "data", "drafts"]  # drafts: 글 창고(쓴 글이 빠진 것을 다른 PC 에 알린다)


def _git(root: Path, *args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
    )


def has_remote(root: Path) -> bool:
    try:
        r = _git(root, "remote", "get-url", "origin", timeout=15)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and bool(r.stdout.strip())


def _identity(root: Path) -> list[str]:
    """git 에 이름·메일을 안 정해 둔 PC 에서도 커밋이 되게."""
    try:
        name = _git(root, "config", "user.name", timeout=15).stdout.strip()
        mail = _git(root, "config", "user.email", timeout=15).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return []
    extra: list[str] = []
    if not name:
        extra += ["-c", "user.name=shop-promo"]
    if not mail:
        extra += ["-c", "user.email=shop-promo@localhost"]
    return extra


def pull(root: Path) -> str:
    """다른 PC 에서 올린 것을 받는다. 문제가 있으면 경고 글을, 없으면 빈 글을 돌려준다."""
    if not has_remote(root):
        return ""
    try:
        r = _git(root, *_identity(root), "pull", "--rebase", "--autostash", "--quiet")
        if r.returncode != 0:
            _git(root, "rebase", "--abort", timeout=30)
            return f"다른 PC 의 기록을 받지 못했습니다(git pull 실패): {(r.stderr or r.stdout).strip()[:300]}"
    except (OSError, subprocess.SubprocessError) as e:
        return f"git pull 을 실행하지 못했습니다: {e.__class__.__name__}"
    return ""


def push(root: Path, message: str, paths: list[str] | None = None) -> str:
    """media/ 와 data/ 의 바뀐 것만 커밋해서 올린다. 다른 파일(shop.yaml 등)은 건드리지 않는다."""
    if not has_remote(root):
        return ""
    try:
        existing = [p for p in (paths or TRACKED) if (root / p).exists()]
        if existing:
            _git(root, "add", "--", *existing)
            staged = _git(root, "diff", "--cached", "--quiet", "--", *existing)
            if staged.returncode != 0:
                c = _git(root, *_identity(root), "commit", "-m", message, "--", *existing)
                if c.returncode != 0:
                    return f"기록을 커밋하지 못했습니다: {(c.stderr or c.stdout).strip()[:300]}"
        r = _git(root, "push", "--quiet", "-u", "origin", "HEAD")
        if r.returncode != 0:  # 다른 PC 가 먼저 올렸으면 받고 다시
            warn = pull(root)
            if warn:
                return warn
            r = _git(root, "push", "--quiet", "-u", "origin", "HEAD")
        if r.returncode != 0:
            return f"GitHub 에 올리지 못했습니다(git push 실패): {(r.stderr or r.stdout).strip()[:300]}"
    except (OSError, subprocess.SubprocessError) as e:
        return f"git 을 실행하지 못했습니다: {e.__class__.__name__}"
    return ""


def public_media_base(root: Path, override: str = "") -> str:
    """media/ 안의 파일이 공개되는 주소의 앞부분(끝에 / 포함). 알 수 없으면 빈 글.

    기본은 GitHub 의 raw 주소: https://raw.githubusercontent.com/<주인>/<저장소>/<브랜치>/media/
    저장소가 **공개**여야 열린다. 다른 곳에 사진을 두려면 shop.yaml 의 git.image_base_url 에 적는다.
    """
    override = (override or "").strip()
    if override:
        return override.rstrip("/") + "/"
    try:
        url = _git(root, "remote", "get-url", "origin", timeout=15).stdout.strip()
        branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD", timeout=15).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.search(r"(?:github\.com[:/]|/git/)([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", url)
    if not m or not branch or branch == "HEAD":
        return ""
    return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{branch}/media/"
