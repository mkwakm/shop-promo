"""네이버·티스토리 발행 흐름. 진짜 브라우저로 **가짜** 편집 화면(tests/fake_sites.py)을 조종한다.

⚠ 여기서 통과한다고 진짜 사이트에서 된다는 뜻은 아니다. 가짜 화면은 우리가 아는 구조대로 만든 것이라
   흐름(순서·안내 창·로그인 풀림·결과 확인)만 검증한다. 진짜 화면의 선택자는 실제 계정으로 확인해야 한다.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import SHOP, chrome_path, good_draft, make_image
from promo import render
from promo.channels import PublishError, naver, tistory
from promo.channels.browser import Browser, click_if_visible, dump_debug, first_visible
from promo.config import load_config


@pytest.fixture
def photo_files(tmp_path: Path) -> list[Path]:
    return [make_image(tmp_path / f"photo{i}.jpg", size=(400, 400)) for i in (1, 2)]


def naver_publish(page, sites, photo_files, **kw):
    blog = good_draft(2).blog("naver")
    steps = render.naver_steps(blog, 2, SHOP)
    return naver.publish(
        page, blog_id="moonlight", title=blog.title, steps=steps, photo_paths=photo_files, base=sites.url, **kw
    )


# ── 네이버 ────────────────────────────────────────────────────


def check_naver_post(post: dict) -> None:
    assert post["title"] == "달빛동 카페 달빛카페의 고소한 아메리카노"
    items = post["items"]
    texts = [i["text"] for i in items if "text" in i]
    images = [i["image"] for i in items if "image" in i]
    assert images == ["photo1.jpg", "photo2.jpg"]
    # 사진이 글 사이 제자리에 들어갔다: 첫 문단 → 사진1 → 소제목 … → 사진2 → 마무리
    order = [("image" if "image" in i else i["text"][:12]) for i in items if "image" in i or i.get("text")]
    assert order[0].startswith("안녕하세요, 달빛카페")
    assert order.index("image") == 1
    assert order.index("▪ 고소한 아메리카노") == 2
    second_image = [n for n, o in enumerate(order) if o == "image"][1]
    assert order[second_image + 1].startswith("천천히 쉬어 가세요")
    assert "아메리카노는 4,500원입니다." in " ".join(texts)
    assert "주소: 서울 마포구 달빛로 12, 1층" in texts and "전화: 02-123-4567" in texts
    assert texts[-1].strip() == "#달빛동카페 #아메리카노 #동네카페"


def test_naver_publish_flow(page, sites, photo_files):
    result = naver_publish(page, sites, photo_files)
    assert result.status == "published"
    assert result.url == f"{sites.url}/moonlight/223000000001"
    assert len(sites.published) == 1
    check_naver_post(sites.published[0])


def test_naver_editor_inside_iframe_and_draft_popup(page, sites, photo_files):
    sites.naver_frame = True  # 편집기가 iframe 안에 있는 화면
    sites.naver_popup = True  # "작성 중인 글이 있습니다" (조금 늦게 뜬다)
    result = naver_publish(page, sites, photo_files)
    assert result.url == f"{sites.url}/moonlight/223000000001"
    check_naver_post(sites.published[0])  # 예전 글을 불러오지 않고 새로 썼다


def test_naver_draft_mode_saves_without_publishing(page, sites, photo_files):
    result = naver_publish(page, sites, photo_files, mode="draft")
    assert (result.status, result.url) == ("drafted", "")
    assert sites.published == [] and len(sites.saved) == 1
    assert sites.saved[0]["title"] == "달빛동 카페 달빛카페의 고소한 아메리카노"


def test_naver_category(page, sites, photo_files):
    naver_publish(page, sites, photo_files, category="메뉴")
    assert sites.published[0]["category"] == "메뉴"
    naver_publish(page, sites, photo_files, category="없는카테고리")  # 못 골라도 발행은 한다
    assert len(sites.published) == 2 and sites.published[1]["category"] == ""


def test_naver_login_expired(page, sites, photo_files):
    sites.naver_logged_in = False
    with pytest.raises(PublishError, match="로그인이 풀렸습니다") as e:
        naver_publish(page, sites, photo_files)
    assert e.value.need_login and not e.value.sent_maybe
    assert sites.published == []
    assert naver.is_logged_in(page, "moonlight", base=sites.url) is False
    sites.naver_logged_in = True
    assert naver.is_logged_in(page, "moonlight", base=sites.url) is True


def test_naver_publish_click_without_navigation_is_unknown(page, sites, photo_files, monkeypatch):
    sites.naver_stuck = True
    monkeypatch.setattr(naver, "RESULT_TIMEOUT", 1.5)
    with pytest.raises(PublishError, match="글 주소로 넘어가지 않았습니다") as e:
        naver_publish(page, sites, photo_files)
    assert e.value.sent_maybe


# ── 티스토리 ──────────────────────────────────────────────────


def tistory_publish(page, sites, **kw):
    blog = good_draft(2).blog("tistory")
    html = render.blog_html(blog, ["https://img.example/1.jpg", "https://img.example/2.jpg"], SHOP)
    tags = render.blog_tags(blog, SHOP, render.TISTORY_TAG_MAX)
    return tistory.publish(page, blog="moonlight", title=blog.title, html=html, tags=tags, base=sites.url, **kw)


def check_tistory_post(post: dict, visibility: str = "public") -> None:
    assert post["title"] == "달빛카페 아메리카노를 소개합니다"
    assert post["visibility"] == visibility
    assert post["tags"] == ["달빛동카페", "아메리카노", "동네카페"]
    html = post["html"]
    assert "예전에 쓰던 글" not in html
    assert html.index("https://img.example/1.jpg") < html.index("<h3>고소한 아메리카노</h3>") < html.index("https://img.example/2.jpg")
    assert "<li>주소: 서울 마포구 달빛로 12, 1층</li>" in html


def test_tistory_publish_flow(page, sites):
    result = tistory_publish(page, sites)
    assert result.status == "published"
    assert result.url == f"{sites.url}/223000000001"  # 글 목록에서 방금 올린 글의 주소를 찾았다
    check_tistory_post(sites.published[0])


def test_tistory_dismisses_restore_dialog(page, sites):
    sites.tistory_flags["draft"] = True  # "저장된 글이 있습니다. 이어서 작성하시겠습니까?"
    tistory_publish(page, sites)
    check_tistory_post(sites.published[0])


def test_tistory_without_editor_object_falls_back_to_frame(page, sites, monkeypatch):
    sites.tistory_flags["no_tinymce"] = True
    monkeypatch.setattr(tistory, "EDITOR_TIMEOUT", 1.5)
    tistory_publish(page, sites)
    check_tistory_post(sites.published[0])


def test_tistory_draft_mode_is_private(page, sites):
    result = tistory_publish(page, sites, mode="draft")
    assert result.status == "drafted"
    check_tistory_post(sites.published[0], visibility="private")


def test_tistory_category(page, sites):
    tistory_publish(page, sites, category="메뉴")
    assert sites.published[0]["category"] == "메뉴"


def test_tistory_login_expired(page, sites):
    sites.tistory_logged_in = False
    with pytest.raises(PublishError, match="로그인이 풀렸습니다") as e:
        tistory_publish(page, sites)
    assert e.value.need_login and sites.published == []
    assert tistory.is_logged_in(page, "moonlight", base=sites.url) is False
    sites.tistory_logged_in = True
    assert tistory.is_logged_in(page, "moonlight", base=sites.url) is True


def test_tistory_alert_means_not_published(page, sites):
    blog = good_draft(0).blog("tistory")
    with pytest.raises(PublishError, match="제목을 입력하세요") as e:
        tistory.publish(page, blog="moonlight", title=" ", html="<p>본문</p>", tags=[], base=sites.url)
    assert not e.value.sent_maybe and sites.published == []
    assert blog.title  # (가짜 화면이 빈 제목을 거절하는지 본 것)


def test_tistory_publish_click_without_navigation_is_unknown(page, sites, monkeypatch):
    sites.tistory_flags["stuck"] = True
    monkeypatch.setattr(tistory, "RESULT_TIMEOUT", 1.5)
    with pytest.raises(PublishError, match="화면이 넘어가지 않았습니다") as e:
        tistory_publish(page, sites)
    assert e.value.sent_maybe


# ── 공통 도구 ─────────────────────────────────────────────────


def test_helpers_and_debug_dump(page, sites, cfg):
    page.goto(f"{sites.url}/moonlight/postwrite")
    assert first_visible(page, ["#nope", "button[class*='publish_btn']"], "발행 버튼").inner_text() == "발행"
    with pytest.raises(PublishError, match="'없는 것'"):
        first_visible(page, ["#nope"], "없는 것", timeout=0.5)
    assert click_if_visible(page, ["#nope"]) is False
    assert click_if_visible(page, [".se-help-panel-close-button"]) is True
    shot = dump_debug(page, cfg, "naver")
    assert shot is not None and shot.exists() and shot.with_suffix(".html").read_text(encoding="utf-8").count("se-documentTitle") >= 1


def in_thread(fn):
    """playwright 는 한 스레드에서 하나만 돌 수 있다. 테스트용 브라우저가 이미 떠 있으므로 따로 스레드에서 돌린다."""
    import threading

    box: dict = {}

    def work() -> None:
        try:
            box["value"] = fn()
        except BaseException as e:  # 테스트 스레드로 넘겨서 다시 던진다
            box["error"] = e

    t = threading.Thread(target=work)
    t.start()
    t.join(120)
    if "error" in box:
        raise box["error"]
    return box.get("value")


def test_browser_profile_keeps_login_between_runs(project, sites):
    """로그인 상태(.browser/)가 다음 실행까지 남는지. 쿠키로 확인한다."""
    import yaml

    exe = chrome_path()  # 없으면 playwright 가 받은 크로미움을 쓴다
    data = yaml.safe_load((project / "shop.yaml").read_text(encoding="utf-8"))
    data["browser"] = {"executable_path": exe or "", "channel": "", "headless": True}
    (project / "shop.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    cfg = load_config(project, env={})

    def first_run() -> None:
        with Browser(cfg) as ctx:
            ctx.add_cookies([{"name": "login", "value": "yes", "url": sites.url, "expires": 4102444800}])
            page = ctx.new_page()
            page.goto(f"{sites.url}/moonlight/postwrite")

    def second_run() -> dict:
        with Browser(cfg) as ctx:
            return {c["name"]: c["value"] for c in ctx.cookies(sites.url)}

    in_thread(first_run)
    assert (project / ".browser").exists()
    assert in_thread(second_run).get("login") == "yes"


def test_browser_open_failure_is_explained(project):
    import yaml

    data = yaml.safe_load((project / "shop.yaml").read_text(encoding="utf-8"))
    data["browser"] = {"executable_path": str(project / "no-such-chrome"), "headless": True}
    (project / "shop.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    cfg = load_config(project, env={})

    def open_it() -> str:
        try:
            with Browser(cfg):
                return "opened"
        except PublishError as e:
            return str(e)

    # 지정한 브라우저가 없으면 playwright 기본 브라우저로 넘어가고, 그것도 없으면 이유를 말한다
    assert in_thread(open_it) == "opened" or "브라우저를 열지 못했습니다" in in_thread(open_it)
