"""테스트 공통 준비물.

밖으로 나가는 것은 전부 가짜다: Claude(가짜 클라이언트), 인스타그램(가짜 HTTP), 네이버·티스토리
(tests/fake_sites.py 가 띄우는 가짜 편집 화면), git(임시 저장소). 실제 계정·키 없이 돌아간다.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from promo.config import Config, load_config  # noqa: E402
from promo.models import Block, BlogPost, Draft  # noqa: E402

SHOP = {
    "name": "달빛카페",
    "category": "카페",
    "one_line": "직접 볶은 원두로 내리는 동네 카페",
    "address": "서울 마포구 달빛로 12, 1층",
    "directions": "달빛역 3번 출구에서 걸어서 5분",
    "parking": "가게 앞 2대",
    "phone": "02-123-4567",
    "hours": ["평일 08:00~21:00", "주말 10:00~22:00"],
    "closed": "매주 월요일",
    "story": "좋아하던 커피를 업으로 삼았습니다. 매주 화요일에 원두를 직접 볶습니다.",
    "strengths": ["매주 화요일 직접 볶는 원두", "매일 아침 굽는 스콘"],
    "menu": [
        {"name": "아메리카노", "price": "4,500원", "note": "산미가 적고 고소한 원두"},
        {"name": "플레인 스콘", "price": "3,800원", "note": "매일 아침 굽는다"},
    ],
    "events": [],
    "tone": "친근하고 담백하게",
    "hashtags": ["달빛동카페"],
    "ad_notice": "",
}

BASE = {
    "schedule": {"days": ["mon", "wed", "fri"], "time": "11:00", "catch_up_days": 2},
    "channels": {
        "instagram": {"enabled": True},
        "naver": {"enabled": True, "blog_id": "moonlight", "mode": "publish"},
        "tistory": {"enabled": True, "blog": "moonlight", "mode": "publish"},
    },
    "git": {"sync": False},
    "writer": {"source": "api"},  # 대부분의 테스트는 "그때그때 쓰기"로. 글 창고는 test_stock.py
}


def make_image(path: Path, size: tuple[int, int] = (1200, 900), color: tuple[int, int, int] = (200, 120, 60)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def write_project(root: Path, *, shop: dict | None = None, extra: dict | None = None, photos: bool = True) -> None:
    data: dict[str, Any] = {"shop": dict(SHOP if shop is None else shop)}
    for key, value in BASE.items():
        data[key] = {k: (dict(v) if isinstance(v, dict) else v) for k, v in value.items()}
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(data.get(key), dict):
            for k, v in value.items():
                if isinstance(v, dict) and isinstance(data[key].get(k), dict):
                    data[key][k].update(v)
                else:
                    data[key][k] = v
        else:
            data[key] = value
    (root / "shop.yaml").write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    if photos:
        make_image(root / "photos" / "메뉴" / "아메리카노.jpg", color=(90, 60, 40))
        make_image(root / "photos" / "메뉴" / "플레인 스콘.jpg", color=(220, 190, 140))
        make_image(root / "photos" / "매장" / "IMG_0001.jpg", color=(120, 140, 160))
        make_image(root / "photos" / "매장" / "창가 좌석.png", size=(900, 1600), color=(180, 180, 150))
        make_image(root / "photos" / "외관" / "간판.jpg", size=(2400, 900), color=(60, 80, 100))


@pytest.fixture
def project(tmp_path: Path) -> Path:
    write_project(tmp_path)
    return tmp_path


@pytest.fixture
def cfg(project: Path) -> Config:
    return load_config(project, env={"ANTHROPIC_API_KEY": "test-key", "INSTAGRAM_ACCESS_TOKEN": "IGTOKEN"})


def good_draft(photo_count: int = 3, channels: tuple[str, ...] = ("naver", "tistory", "instagram")) -> Draft:
    """검사를 통과하는 초안(가게 정보에 있는 숫자만 쓴다)."""

    def blog(channel: str, title: str) -> BlogPost:
        photos = [Block(kind="photo", text="가게 사진", photo=i) for i in range(1, photo_count + 1)]
        blocks = [
            Block(kind="text", text="안녕하세요, 달빛카페입니다. " + "저희는 매주 화요일에 원두를 직접 볶습니다. " * 6, photo=0),
            *photos[:1],
            Block(kind="heading", text="고소한 아메리카노", photo=0),
            Block(kind="text", text="산미가 적고 고소한 원두로 내립니다. 아메리카노는 4,500원입니다. " * 4, photo=0),
            *photos[1:],
            Block(kind="text", text="천천히 쉬어 가세요.", photo=0),
        ]
        return BlogPost(channel=channel, title=title, blocks=blocks, tags=["아메리카노", "동네카페"])

    blogs = []
    if "naver" in channels:
        blogs.append(blog("naver", "달빛동 카페 달빛카페의 고소한 아메리카노"))
    if "tistory" in channels:
        blogs.append(blog("tistory", "달빛카페 아메리카노를 소개합니다"))
    return Draft(
        blogs=blogs,
        instagram_caption="고소한 한 잔이 생각나는 날 ☕\n달빛카페 아메리카노 어떠세요?" if "instagram" in channels else "",
        instagram_hashtags=["아메리카노", "카페추천", "동네카페", "커피", "원두", "스콘"] if "instagram" in channels else [],
    )


def chrome_path() -> str | None:
    """테스트에 쓸 크로미움. 없으면 None(브라우저 테스트는 건너뛴다)."""
    env = os.environ.get("CHROME_PATH")
    if env and Path(env).exists():
        return env
    base = Path("/opt/pw-browsers")
    if base.exists():
        for pattern in ("chromium-*/chrome-linux64/chrome", "chromium-*/chrome-linux/chrome"):
            found = sorted(base.glob(pattern))
            if found:
                return str(found[-1])
    return None


@pytest.fixture(scope="session")
def browser():
    """가짜 사이트를 조종할 브라우저 하나를 테스트 전체가 같이 쓴다."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright 가 설치되어 있지 않습니다")
    pw = sync_playwright().start()
    exe = chrome_path()
    try:
        b = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
    except Exception as e:  # 브라우저가 없는 환경
        pw.stop()
        pytest.skip(f"브라우저를 띄울 수 없습니다: {e}")
    yield b
    b.close()
    pw.stop()


@pytest.fixture
def page(browser):
    ctx = browser.new_context(locale="ko-KR", viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8_000)
    p = ctx.new_page()
    yield p
    ctx.close()


@pytest.fixture
def sites():
    from fake_sites import FakeSites

    s = FakeSites()
    s.start()
    yield s
    s.stop()
