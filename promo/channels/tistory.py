"""티스토리: 글쓰기 화면을 브라우저로 조종해 올린다.

⚠ 이 파일의 선택자(SEL)는 티스토리 화면 구조에 기대고 있다. 화면이 바뀌면 여기만 고치면 된다.
   실패하면 logs/debug/ 에 그때의 화면(png)과 HTML 이 남는다.

흐름: 글쓰기 화면 열기 → (로그인 풀렸으면 멈춤) → 제목 → 본문 HTML 을 편집기(TinyMCE)에 넣기 →
태그 → 완료 → 공개(또는 비공개) → 발행.
사진은 HTML 의 <img src=공개 주소> 로 들어간다(인스타그램에 쓰는 것과 같은 주소).
"""
from __future__ import annotations

import time
from typing import Any

from . import PublishError, PublishResult
from .browser import first_visible, pause

SEL = {
    "title": ["#post-title-inp", "textarea[placeholder*='제목']"],
    "editor_frame": "#editor-tistory_ifr",
    "tag": ["#tagText", "input[placeholder*='태그']"],
    "publish_open": ["#publish-layer-btn", "button:text-is('완료')"],
    "public": ["#open20", "label:has-text('공개')"],
    "private": ["#open0", "label:has-text('비공개')"],
    "publish_confirm": ["#publish-btn", "button:has-text('발행')"],
    "category_open": ["#category-btn"],
}

EDITOR_TIMEOUT = 30.0  # 글쓰기 화면·편집기가 뜨기까지(초)
RESULT_TIMEOUT = 45.0  # 발행을 누른 뒤 화면이 넘어가기까지(초)

SET_CONTENT = """
(html) => {
  const ed = window.tinymce && window.tinymce.activeEditor;
  if (!ed) return false;
  ed.setContent(html);
  if (ed.fire) ed.fire('change');
  if (ed.save) ed.save();
  return true;
}
"""


def base_url(blog: str) -> str:
    return f"https://{blog}.tistory.com"


def _is_login(url: str) -> bool:
    return "accounts.kakao.com" in url or "/auth/login" in url or "kauth.kakao.com" in url


def _set_body(page: Any, html: str) -> None:
    deadline = time.time() + EDITOR_TIMEOUT
    while time.time() < deadline:
        try:
            if page.evaluate("() => !!(window.tinymce && window.tinymce.activeEditor)"):
                break
        except Exception:
            pass
        pause(page, 0.3)
    try:
        if page.evaluate(SET_CONTENT, html):
            return
    except Exception:
        pass
    # 편집기 객체를 못 찾으면 본문 프레임에 직접 넣는다
    try:
        body = page.frame_locator(SEL["editor_frame"]).locator("body")
        body.evaluate(
            "(el, html) => { el.innerHTML = html; el.dispatchEvent(new Event('input', {bubbles: true})); }", html
        )
    except Exception as e:
        raise PublishError("티스토리 본문 칸을 찾지 못했습니다. 화면이 바뀌었을 수 있습니다.") from e


def _choose_category(page: Any, category: str) -> None:
    try:
        opener = page.locator(SEL["category_open"][0]).first
        if not opener.is_visible():
            return
        opener.click()
        page.locator(f"[role='option']:has-text('{category}'), .mce-menu-item:has-text('{category}')").first.click(
            timeout=3_000
        )
    except Exception:
        pass


def publish(
    page: Any,
    *,
    blog: str,
    title: str,
    html: str,
    tags: list[str],
    mode: str = "publish",
    category: str = "",
    base: str | None = None,
) -> PublishResult:
    base = base or base_url(blog)
    alerts: list[str] = []

    def on_dialog(dialog: Any) -> None:
        if dialog.type == "beforeunload":  # "사이트에서 나가시겠습니까?" 는 받아 줘야 화면이 넘어간다
            dialog.accept()
            return
        # "저장된 글이 있습니다. 이어서 작성하시겠습니까?" → 아니오(새로 쓴다)
        alerts.append(dialog.message)
        dialog.dismiss()

    page.on("dialog", on_dialog)
    try:
        page.goto(f"{base}/manage/newpost/", wait_until="domcontentloaded")
        deadline = time.time() + EDITOR_TIMEOUT
        title_box = None
        while time.time() < deadline and title_box is None:
            if _is_login(page.url):
                raise PublishError(
                    "티스토리(카카오) 로그인이 풀렸습니다. `python -m promo login tistory` 로 다시 로그인해 주세요.",
                    need_login=True,
                )
            for sel in SEL["title"]:
                loc = page.locator(sel).first
                try:
                    if loc.is_visible():
                        title_box = loc
                        break
                except Exception:
                    continue
            if title_box is None:
                pause(page, 0.3)
        if title_box is None:
            raise PublishError("티스토리 글쓰기 화면이 열리지 않았습니다(제목 칸을 찾지 못함).")

        title_box.click()
        title_box.fill(title)
        if category:
            _choose_category(page, category)
        _set_body(page, html)

        if tags:
            tag_box = first_visible(page, SEL["tag"], "태그 칸")
            for tag in tags:
                tag_box.click()
                page.keyboard.type(tag, delay=8)
                page.keyboard.press("Enter")

        first_visible(page, SEL["publish_open"], "완료 버튼").click()
        first_visible(page, SEL["private" if mode == "draft" else "public"], "공개 설정").click()
        confirm = first_visible(page, SEL["publish_confirm"], "발행 버튼")

        # ── 여기부터는 실패해도 글이 올라갔을 수 있다 ──
        seen = len(alerts)
        confirm.click()
        try:
            deadline = time.time() + RESULT_TIMEOUT
            while "/manage/newpost" in page.url:
                if len(alerts) > seen:  # "제목을 입력하세요" 같은 경고 → 안 올라간 것
                    raise PublishError(f"티스토리가 발행을 받지 않았습니다: {alerts[-1]}")
                if time.time() > deadline:
                    raise PublishError(
                        "발행 버튼을 눌렀지만 화면이 넘어가지 않았습니다. 블로그에서 글이 올라갔는지 확인해 주세요.",
                        sent_maybe=True,
                    )
                pause(page, 0.3)
        except PublishError:
            raise
        except Exception as e:
            raise PublishError(
                f"발행 버튼을 누른 뒤 문제가 생겼습니다({e.__class__.__name__}). 블로그에서 글이 올라갔는지 확인해 주세요.",
                sent_maybe=True,
            ) from e

        url = ""
        try:  # 글 목록에서 방금 올린 글의 주소를 찾아본다(못 찾아도 발행은 된 것)
            link = page.locator("a", has_text=title).first
            link.wait_for(state="visible", timeout=5_000)
            href = link.get_attribute("href") or ""
            url = href if href.startswith("http") else base + href
        except Exception:
            url = base
        return PublishResult(status="drafted" if mode == "draft" else "published", url=url)
    finally:
        page.remove_listener("dialog", on_dialog)


def is_logged_in(page: Any, blog: str, base: str | None = None) -> bool:
    base = base or base_url(blog)
    page.once("dialog", lambda d: d.dismiss())
    page.goto(f"{base}/manage/newpost/", wait_until="domcontentloaded")
    deadline = time.time() + 20
    while time.time() < deadline:
        if _is_login(page.url):
            return False
        try:
            if page.locator(SEL["title"][0]).first.is_visible():
                return True
        except Exception:
            pass
        pause(page, 0.3)
    return False
