"""반자동(mode: manual): 블로그 글과 사진을 메일로 보내고, 사람이 휴대폰 앱에서 발행한다."""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import SHOP, good_draft, write_project
from promo import notify, render
from promo.config import ConfigError, load_config
from promo.store import load_posts
from test_pipeline import FRI, WED, FakeDeps


class KitDeps(FakeDeps):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.kits: list[tuple[str, str, list[str]]] = []
        self.kit_problem = ""

    def send_kit(self, subject, body, photos):
        self.kits.append((subject, body, [p.name for p in photos]))
        return self.kit_problem


@pytest.fixture
def mcfg(tmp_path):
    write_project(tmp_path, extra={"channels": {
        "naver": {"mode": "manual", "blog_id": ""},
        "tistory": {"mode": "manual", "blog": ""},
    }})
    return load_config(tmp_path, env={})


def statuses(cfg):
    return {c: r.status for c, r in load_posts(cfg.posts_dir)[-1].channels.items()}


def test_manual_mode_needs_no_blog_address_and_no_browser(mcfg):
    assert mcfg.manual("naver") and mcfg.manual("tistory") and not mcfg.manual("instagram")
    assert mcfg.browser_channels() == []


def test_mode_validation(tmp_path):
    write_project(tmp_path, extra={"channels": {"instagram": {"mode": "manual"}}})
    with pytest.raises(ConfigError, match="instagram.mode"):
        load_config(tmp_path, env={})
    write_project(tmp_path, extra={"channels": {"naver": {"mode": "publish", "blog_id": ""}}})
    with pytest.raises(ConfigError, match="blog_id"):  # 브라우저로 올리려면 주소가 있어야 한다
        load_config(tmp_path, env={})


def test_blogs_are_mailed_instagram_is_published(mcfg):
    deps = KitDeps(mcfg)
    report = run_once(mcfg, deps)
    assert report.ok
    assert statuses(mcfg) == {"instagram": "published", "naver": "sent", "tistory": "sent"}
    assert deps.published("naver") == deps.published("tistory") == 0  # 브라우저를 쓰지 않았다
    assert deps.published("instagram") == 1
    assert len(deps.kits) == 1  # 두 블로그 글을 메일 한 통에
    subject, body, photos = deps.kits[0]
    post = load_posts(mcfg.posts_dir)[0]
    assert subject == "[달빛카페] 블로그에 올릴 글 11/11(수) — 오늘의 추천 메뉴 · 아메리카노"
    assert photos == post.photos
    assert "■ 네이버 블로그" in body and "■ 티스토리" in body
    assert "📨 네이버 블로그 · 티스토리: 올릴 글과 사진을 메일로 보냈습니다" in report.text()
    # 이미 보낸 글은 다시 보내지 않는다
    again = KitDeps(mcfg)
    assert not run_once(mcfg, again, hour=15).acted and again.kits == []


def run_once(cfg, deps, hour=11, day=WED):
    from promo.pipeline import run

    return run(cfg, now=day.replace(hour=hour), deps=deps)


def test_mail_failure_is_retried_next_run(mcfg):
    deps = KitDeps(mcfg)
    deps.kit_problem = "메일 설정(SMTP_USER·SMTP_PASSWORD·EMAIL_TO)이 없어 글을 보낼 수 없습니다."
    report = run_once(mcfg, deps)
    assert not report.ok and statuses(mcfg) == {"instagram": "published", "naver": "failed", "tistory": "failed"}
    assert "메일 설정" in report.text()
    retry = KitDeps(mcfg)
    assert run_once(mcfg, retry, hour=13).ok
    assert len(retry.kits) == 1 and retry.published("instagram") == 0  # 인스타그램은 다시 안 올린다
    assert statuses(mcfg) == {"instagram": "published", "naver": "sent", "tistory": "sent"}


def test_only_one_blog_manual(tmp_path):
    write_project(tmp_path, extra={"channels": {"tistory": {"mode": "manual"}}})
    cfg = load_config(tmp_path, env={})
    deps = KitDeps(cfg)
    run_once(cfg, deps)
    assert statuses(cfg) == {"instagram": "published", "naver": "published", "tistory": "sent"}
    assert deps.published("naver") == 1 and "■ 네이버 블로그" not in deps.kits[0][1]


def test_paste_text_marks_photo_places_and_tags():
    draft = good_draft(2)
    steps = render.naver_steps(draft.blog("naver"), 2, SHOP)
    naver = render.paste_text(steps, "hash")
    lines = naver.split("\n")
    assert lines[0].startswith("안녕하세요, 달빛카페입니다.")
    assert naver.index("[사진 1]") < naver.index("▪ 고소한 아메리카노") < naver.index("[사진 2]")
    assert "\n\n\n" not in naver  # 빈 줄이 겹치지 않는다
    assert lines[-1] == "#달빛동카페 #아메리카노 #동네카페"
    assert "주소: 서울 마포구 달빛로 12, 1층" in naver
    tistory = render.paste_text(steps, "none")
    assert "#달빛동카페" not in tistory and tistory.endswith("전화: 02-123-4567")


def test_manual_kit_layout():
    draft = good_draft(2)
    kit = render.manual_kit("오늘의 추천 메뉴 · 아메리카노", draft, ["naver", "tistory"], 2, SHOP)
    assert kit.startswith("달빛카페 블로그에 올릴 글입니다 — 오늘의 추천 메뉴 · 아메리카노")
    naver = kit[kit.index("■ 네이버 블로그"): kit.index("■ 티스토리")]
    tistory = kit[kit.index("■ 티스토리"):]
    assert "[제목]\n달빛동 카페 달빛카페의 고소한 아메리카노" in naver and "#달빛동카페 #아메리카노" in naver
    assert "[제목]\n달빛카페 아메리카노를 소개합니다" in tistory
    assert "[태그] (태그 칸에 하나씩)\n달빛동카페, 아메리카노, 동네카페" in tistory
    assert "첨부한 사진을 휴대폰에 저장" in kit
    assert "이번 글에는 사진이 없습니다" in render.manual_kit("t", good_draft(0), ["naver"], 0, SHOP)


def test_mail_with_attachments(mcfg, monkeypatch, tmp_path):
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, context=None, timeout=None):
            sent.append({"host": host, "port": port})

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, user, pw):
            sent[-1]["login"] = user

        def send_message(self, msg):
            sent[-1]["msg"] = msg

    monkeypatch.setattr(notify.smtplib, "SMTP_SSL", FakeSMTP)
    photo = tmp_path / "a.jpg"
    photo.write_bytes(b"\xff\xd8jpeg")
    assert "메일 설정" in notify.send(mcfg, "제목", "본문", [photo], required=True)
    assert notify.send(mcfg, "제목", "본문") == ""  # 알림은 설정이 없으면 조용히 건너뛴다

    mcfg.env.update({"SMTP_USER": "me@gmail.com", "SMTP_PASSWORD": "pw", "EMAIL_TO": "me@gmail.com"})
    assert notify.send(mcfg, "제목", "본문", [photo, photo], required=True) == ""
    msg = sent[-1]["msg"]
    files = [(p.get_filename(), p.get_content_type(), p.get_payload(decode=True)) for p in msg.iter_attachments()]
    assert files == [("사진1.jpg", "image/jpeg", b"\xff\xd8jpeg"), ("사진2.jpg", "image/jpeg", b"\xff\xd8jpeg")]
    assert msg.get_body(("plain",)).get_content().strip() == "본문"
    assert "첨부할 사진이 없습니다" in notify.send(mcfg, "제목", "본문", [tmp_path / "nope.jpg"], required=True)


def test_shipped_settings_are_phone_friendly():
    root = Path(__file__).resolve().parent.parent
    cfg = load_config(root, env={})
    assert cfg.channels["naver"]["mode"] == "manual" and cfg.channels["tistory"]["mode"] == "manual"
    wf = (root / ".github" / "workflows" / "post.yml").read_text(encoding="utf-8")
    assert "TZ: Asia/Seoul" in wf and "python -m promo run" in wf and "contents: write" in wf
    assert 'cron: "17 2 * * *"' in wf and cfg.schedule.hour * 60 + cfg.schedule.minute <= 11 * 60 + 17
