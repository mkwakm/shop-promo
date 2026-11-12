"""네이버 블로그: 스마트에디터 ONE 을 브라우저로 조종해 올린다.

⚠ 이 파일의 선택자(SEL)는 네이버 화면 구조에 기대고 있다. 네이버가 화면을 바꾸면 여기만 고치면 된다.
   실패하면 logs/debug/ 에 그때의 화면(png)과 HTML 이 남는다.

흐름: 글쓰기 화면 열기 → (로그인 풀렸으면 멈춤) → 안내 창 닫기 → 제목 → 본문을 한 줄씩, 사진은 그 자리에
업로드 → 맨 끝 줄에 #태그 → 발행(또는 임시저장).
편집기가 HTML 을 받지 않아서 사람이 치듯 글자를 넣는다.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from . import PublishError, PublishResult
from .browser import click_if_visible, first_visible, pause

BASE = "https://blog.naver.com"

SEL = {
    # 편집기가 떴는지 알아보는 표시
    "editor": ".se-documentTitle, .se-title-text",
    "title": [".se-documentTitle .se-text-paragraph", ".se-title-text", ".se-documentTitle"],
    # 본문(제목이 아닌 글 상자)의 문단
    "body": [".se-component.se-text .se-text-paragraph", ".se-main-container .se-text-paragraph"],
    # "작성 중인 글이 있습니다" → 취소(새로 쓰기)
    "popup_cancel": [".se-popup-button-cancel", ".se-popup-alert button:has-text('취소')"],
    "help_close": [".se-help-panel-close-button", "button[class*='help'][class*='close']"],
    "image_button": ["button.se-image-toolbar-button", "button[data-name='image']"],
    "image": ".se-component.se-image",
    "publish_open": ["button[class*='publish_btn']", "button:text-is('발행')"],
    "publish_confirm": ["button[class*='confirm_btn']", "[class*='layer'] button:text-is('발행')"],
    "save": ["button[class*='save_btn']", "button:text-is('저장')"],
    "category_open": ["button[class*='selectbox_button']"],
}

TYPE_DELAY = 8  # 글자 사이(ms). 편집기가 글자를 놓치지 않을 만큼만.
EDITOR_TIMEOUT = 40.0  # 글쓰기 화면이 뜨기까지(초)
RESULT_TIMEOUT = 45.0  # 발행을 누른 뒤 글 주소로 넘어가기까지(초)


def _is_login(url: str) -> bool:
    return "nid.naver.com" in url or "nidlogin" in url


def editor_scope(page: Any, timeout: float | None = None) -> Any:
    """편집기가 들어 있는 프레임. 네이버는 주소에 따라 편집기를 iframe(mainFrame) 안에 넣기도 한다."""
    deadline = time.time() + (EDITOR_TIMEOUT if timeout is None else timeout)
    while time.time() < deadline:
        if _is_login(page.url):
            raise PublishError(
                "네이버 로그인이 풀렸습니다. `python -m promo login naver` 로 다시 로그인해 주세요.",
                need_login=True,
            )
        for frame in page.frames:
            try:
                if frame.locator(SEL["editor"]).count() > 0:
                    return frame
            except Exception:
                continue
        pause(page, 0.3)
    raise PublishError("네이버 글쓰기 화면이 열리지 않았습니다(편집기를 찾지 못함).")


def _focus_end(scope: Any, page: Any) -> None:
    """글 맨 끝에 커서를 둔다(사진을 넣은 뒤 이어서 쓰려고)."""
    paragraphs = scope.locator(SEL["body"][0])
    if paragraphs.count() == 0:
        paragraphs = scope.locator(SEL["body"][1])
    paragraphs.last.click()
    page.keyboard.press("Control+End")


def _upload_photo(scope: Any, page: Any, path: Path) -> None:
    before = scope.locator(SEL["image"]).count()
    button = first_visible(scope, SEL["image_button"], "사진 넣기 버튼")
    with page.expect_file_chooser(timeout=15_000) as chooser:
        button.click()
    chooser.value.set_files(str(path))
    deadline = time.time() + 60
    while scope.locator(SEL["image"]).count() <= before:
        if time.time() > deadline:
            raise PublishError(f"사진이 편집기에 들어가지 않았습니다: {path.name}")
        pause(page, 0.3)
    pause(page, 1.0)  # 업로드가 마무리될 틈
    _focus_end(scope, page)


def _choose_category(scope: Any, category: str) -> None:
    """발행 창에서 카테고리 고르기. 못 골라도 발행은 한다(기본 카테고리로 올라간다)."""
    try:
        opener = scope.locator(SEL["category_open"][0]).first
        if not opener.is_visible():
            return
        opener.click()
        scope.locator(f"[class*='option'] :text-is('{category}'), label:has-text('{category}')").first.click(
            timeout=3_000
        )
    except Exception:
        pass


def publish(
    page: Any,
    *,
    blog_id: str,
    title: str,
    steps: list[tuple[str, Any]],
    photo_paths: list[Path],
    mode: str = "publish",
    category: str = "",
    base: str = BASE,
) -> PublishResult:
    """steps 는 render.naver_steps 가 만든 것."""
    page.goto(f"{base}/{blog_id}/postwrite", wait_until="domcontentloaded")
    scope = editor_scope(page)

    # 안내 창들. 조금 늦게 뜨기도 해서 잠깐 기다려 본다.
    click_if_visible(scope, SEL["popup_cancel"], wait=3.0)
    click_if_visible(scope, SEL["help_close"], wait=1.0)

    # 제목
    first_visible(scope, SEL["title"], "제목 칸").click()
    page.keyboard.type(title, delay=TYPE_DELAY)

    # 본문
    first_visible(scope, SEL["body"], "본문 칸").click()
    for kind, value in steps:
        if kind == "text":
            page.keyboard.type(str(value), delay=TYPE_DELAY)
            page.keyboard.press("Enter")
        elif kind == "blank":
            page.keyboard.press("Enter")
        elif kind == "photo":
            idx = int(value)
            if 0 <= idx < len(photo_paths):
                _upload_photo(scope, page, photo_paths[idx])
        elif kind == "tags":
            for tag in value:
                # '#태그' 뒤에 한 칸을 띄우면 편집기가 태그로 바꾼다
                page.keyboard.type(f"#{tag} ", delay=TYPE_DELAY)
    click_if_visible(scope, SEL["popup_cancel"])  # 쓰는 도중 뜬 안내 창

    if mode == "draft":
        first_visible(scope, SEL["save"], "저장 버튼").click()
        pause(page, 2.0)
        return PublishResult(status="drafted")

    first_visible(scope, SEL["publish_open"], "발행 버튼").click()
    confirm = first_visible(scope, SEL["publish_confirm"], "발행 확인 버튼")
    if category:
        _choose_category(scope, category)

    # ── 여기부터는 실패해도 글이 올라갔을 수 있다 ──
    confirm.click()
    try:
        pattern = re.compile(rf"/{re.escape(blog_id)}/\d+|logNo=\d+")
        deadline = time.time() + RESULT_TIMEOUT
        while time.time() < deadline:
            if pattern.search(page.url) and "postwrite" not in page.url:
                return PublishResult(status="published", url=page.url)
            pause(page, 0.3)
    except Exception as e:
        raise PublishError(
            f"발행 버튼을 누른 뒤 문제가 생겼습니다({e.__class__.__name__}). 블로그에서 글이 올라갔는지 확인해 주세요.",
            sent_maybe=True,
        ) from e
    raise PublishError(
        "발행 버튼을 눌렀지만 글 주소로 넘어가지 않았습니다. 블로그에서 글이 올라갔는지 확인해 주세요.",
        sent_maybe=True,
    )


def is_logged_in(page: Any, blog_id: str, base: str = BASE) -> bool:
    """글쓰기 화면이 로그인 화면으로 튕기지 않는지."""
    page.goto(f"{base}/{blog_id}/postwrite", wait_until="domcontentloaded")
    try:
        editor_scope(page, timeout=20.0)
        return True
    except PublishError:
        return False
