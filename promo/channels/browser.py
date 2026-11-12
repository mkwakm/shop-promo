"""네이버·티스토리용 브라우저.

두 곳 모두 공식 글쓰기 API 가 없어서(네이버 2020년, 티스토리 2024년 종료) 내 PC 의 브라우저를
대신 조종해 올린다. 로그인은 사람이 한 번 직접 하고(`python -m promo login naver`), 그 로그인 상태를
.browser/ 폴더에 남겨 다음부터 그대로 쓴다. 비밀번호는 어디에도 저장하지 않는다.

하지 않는 것: 자동 로그인, 보안문자(캡차) 풀기, 자동화 흔적 숨기기. 로그인이 풀렸거나 보안문자가
나오면 멈추고 사람에게 알린다.
"""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import Config
from . import PublishError


class Browser:
    """with Browser(cfg) as ctx: page = ctx.new_page() …"""

    def __init__(self, cfg: Config, *, headless: bool | None = None):
        self.cfg = cfg
        self.headless = bool(cfg.browser.get("headless")) if headless is None else headless
        self._pw: Any = None
        self.context: Any = None

    def __enter__(self) -> Any:
        from playwright.sync_api import Error, sync_playwright

        self.cfg.profile_dir.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        common: dict[str, Any] = dict(
            user_data_dir=str(self.cfg.profile_dir),
            headless=self.headless,
            locale="ko-KR",
            viewport={"width": 1280, "height": 900},
        )
        exe = str(self.cfg.browser.get("executable_path") or "").strip()
        channel = str(self.cfg.browser.get("channel") or "").strip()
        attempts: list[dict[str, Any]] = []
        if exe:
            attempts.append({"executable_path": exe})
        elif channel:
            attempts.append({"channel": channel})  # PC 에 깔린 크롬
        attempts.append({})  # 없으면 playwright 가 받은 크로미움
        last: Exception | None = None
        for extra in attempts:
            try:
                self.context = self._pw.chromium.launch_persistent_context(**common, **extra)
                break
            except Error as e:
                last = e
        if self.context is None:
            self._pw.stop()
            raise PublishError(
                "브라우저를 열지 못했습니다. 이 프로그램이 띄운 브라우저 창이 아직 열려 있으면 닫아 주세요. "
                "크롬이 없으면 `python -m playwright install chromium` 을 한 번 실행해 주세요. "
                f"[{str(last).splitlines()[0] if last else ''}]"
            )
        self.context.set_default_timeout(15_000)
        return self.context

    def __exit__(self, *exc: Any) -> None:
        try:
            if self.context is not None:
                self.context.close()
        finally:
            if self._pw is not None:
                self._pw.stop()


def pause(scope: Any, seconds: float) -> None:
    """잠깐 기다린다. **time.sleep 을 쓰면 안 된다** — 그동안 브라우저에서 온 소식(주소가 바뀜, 경고 창이 뜸)이
    처리되지 않아서, 화면은 넘어갔는데 page.url 은 옛 주소로 남는다(실제로 났던 문제).
    scope 는 page 나 frame.
    """
    scope.wait_for_timeout(int(seconds * 1000))


def first_visible(scope: Any, selectors: list[str], what: str, timeout: float = 15.0) -> Any:
    """후보 선택자 가운데 먼저 보이는 것. 사이트가 클래스 이름을 바꿔도 하나만 맞으면 된다."""
    deadline = time.time() + timeout
    while True:
        for sel in selectors:
            try:
                loc = scope.locator(sel).first
                if loc.is_visible():
                    return loc
            except Exception:
                continue
        if time.time() >= deadline:
            raise PublishError(f"화면에서 '{what}' 을(를) 찾지 못했습니다. 사이트 화면이 바뀌었을 수 있습니다.")
        pause(scope, 0.2)


def click_if_visible(scope: Any, selectors: list[str], wait: float = 0.0) -> bool:
    """있으면 누르고, 없으면 그냥 지나간다(안내 창 닫기 같은 것)."""
    deadline = time.time() + wait
    while True:
        for sel in selectors:
            try:
                loc = scope.locator(sel).first
                if loc.is_visible():
                    loc.click()
                    return True
            except Exception:
                continue
        if time.time() >= deadline:
            return False
        pause(scope, 0.2)


def dump_debug(page: Any, cfg: Config, name: str) -> Path | None:
    """실패했을 때 화면과 HTML 을 logs/debug/ 에 남긴다. 무엇이 바뀌었는지 이걸 보고 고친다."""
    try:
        folder = cfg.logs_dir / "debug"
        folder.mkdir(parents=True, exist_ok=True)
        stem = folder / f"{datetime.now():%Y%m%d-%H%M%S}-{name}"
        page.screenshot(path=str(stem) + ".png", full_page=True)
        html = page.content()
        for frame in page.frames:
            if frame is page.main_frame:
                continue
            try:
                html += f"\n\n<!-- ===== frame: {frame.url} ===== -->\n" + frame.content()
            except Exception:
                pass
        Path(str(stem) + ".html").write_text(html, encoding="utf-8")
        return Path(str(stem) + ".png")
    except Exception:
        return None
