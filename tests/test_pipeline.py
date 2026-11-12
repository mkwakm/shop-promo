"""한 번의 실행 전체. 밖으로 나가는 일(글쓰기·발행·git)은 FakeDeps 로 대신한다.

가장 중요한 것: **같은 글이 두 번 올라가지 않는다.**
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from conftest import good_draft, write_project
from promo import pipeline
from promo.channels import PublishError, PublishResult
from promo.config import load_config
from promo.pipeline import Deps, notify_result, preview, run, summary_subject
from promo.store import load_posts
from promo.writer import WriteResult, WriterError

WED = datetime(2026, 11, 11, 11, 0)  # 수요일 = 올리는 날
THU = datetime(2026, 11, 12, 11, 0)
FRI = datetime(2026, 11, 13, 11, 0)


class FakeDeps(Deps):
    def __init__(self, cfg: Any):
        super().__init__(cfg)
        self.log: list[tuple] = []
        self.fail: dict[str, list[Exception]] = {}  # 채널 → 차례로 던질 오류
        self.write_error: Exception | None = None
        self.url_problem = ""
        self.base = "https://raw.example/media/"
        self.slept = 0.0

    def write(self, subject, photos, recent, today, channels):
        self.log.append(("write", subject.title, [p.source for p in photos], list(channels)))
        if self.write_error:
            raise self.write_error
        blogs = tuple(c for c in channels)
        return WriteResult(draft=good_draft(len(photos), blogs), attempts=1, usage={"input_tokens": 1, "output_tokens": 2})

    def git_pull(self) -> str:
        self.log.append(("pull",))
        return ""

    def git_push(self, message: str, paths=None) -> str:
        self.log.append(("push", tuple(paths) if paths else None))
        return ""

    def media_base(self) -> str:
        return self.base

    def check_url(self, url: str) -> str:
        return self.url_problem

    def sleep(self, seconds: float) -> None:
        self.slept += seconds

    def _do(self, channel: str, *payload: Any) -> PublishResult:
        self.log.append((channel, *payload))
        errors = self.fail.get(channel) or []
        if errors:
            raise errors.pop(0)
        return PublishResult(status="published", url=f"https://{channel}.example/1")

    def publish_instagram(self, urls, caption):
        return self._do("instagram", list(urls), caption)

    def publish_naver(self, title, steps, photo_paths):
        return self._do("naver", title, steps, [p.name for p in photo_paths])

    def publish_tistory(self, title, html, tags):
        return self._do("tistory", title, html, tags)

    def published(self, channel: str) -> int:
        return sum(1 for entry in self.log if entry[0] == channel)


@pytest.fixture
def deps(cfg):
    return FakeDeps(cfg)


def statuses(cfg) -> dict[str, str]:
    post = load_posts(cfg.posts_dir)[-1]
    return {c: r.status for c, r in post.channels.items()}


def test_posting_day_publishes_everywhere(cfg, deps):
    report = run(cfg, now=WED, deps=deps)
    assert report.ok and report.acted
    assert statuses(cfg) == {"instagram": "published", "naver": "published", "tistory": "published"}
    kinds = [e[0] for e in deps.log]
    assert kinds == ["pull", "write", "push", "instagram", "naver", "tistory", "push"]
    assert deps.log[2] == ("push", ("media",))  # 사진만 먼저. 올리는 도중의 기록은 내보내지 않는다
    assert deps.log[-1] == ("push", None)

    post = load_posts(cfg.posts_dir)[0]
    assert (post.format_id, post.topic_id, post.topic_key) == ("pick", "menu", "아메리카노")
    assert post.topic_title == "오늘의 추천 메뉴 · 아메리카노"
    assert post.slot == "2026-11-11T11:00" and len(post.photos) == 1  # 추천 메뉴 글에는 그 메뉴 사진만
    assert "형식: 오늘의 추천 메뉴 / 주제: 메뉴: 아메리카노 / 사진 1장" in report.text()
    ig = next(e for e in deps.log if e[0] == "instagram")
    assert ig[1] == [deps.base + name for name in post.photos]
    assert ig[2].startswith("고소한 한 잔이 생각나는 날") and "📍 서울 마포구 달빛로 12, 1층" in ig[2]
    naver = next(e for e in deps.log if e[0] == "naver")
    assert naver[1] == "달빛동 카페 달빛카페의 고소한 아메리카노" and naver[3] == post.photos
    tistory = next(e for e in deps.log if e[0] == "tistory")
    assert all(deps.base + name in tistory[2] for name in post.photos)
    assert tistory[3] == ["달빛동카페", "아메리카노", "동네카페"]
    assert "✅ 인스타그램: 발행 https://instagram.example/1" in report.text()


def test_same_day_second_run_does_nothing(cfg, deps):
    run(cfg, now=WED, deps=deps)
    again = FakeDeps(cfg)
    report = run(cfg, now=WED.replace(hour=15), deps=again)
    assert not report.acted and "지금은 올릴 글이 없습니다" in report.text() and "다음 예정: 11/13(금) 11:00" in report.text()
    assert [e[0] for e in again.log] == ["pull"]
    assert len(load_posts(cfg.posts_dir)) == 1


def test_non_posting_day_does_nothing(cfg, deps):
    run(cfg, now=WED, deps=deps)
    quiet = FakeDeps(cfg)
    report = run(cfg, now=THU, deps=quiet)
    assert not report.acted and quiet.published("instagram") == 0 and len(load_posts(cfg.posts_dir)) == 1


def test_formats_rotate_across_posting_days(cfg, deps):
    """올리는 날마다 형식이 바뀐다: 추천 메뉴 → 감성 → 이야기 → 안내 → 추천 메뉴(다른 메뉴)."""
    days = [WED, FRI, datetime(2026, 11, 16, 11, 0), datetime(2026, 11, 18, 11, 0), datetime(2026, 11, 20, 11, 0)]
    for day in days:
        assert run(cfg, now=day, deps=deps).ok
    posts = load_posts(cfg.posts_dir)
    assert [p.format_id for p in posts] == ["pick", "feel", "story", "visit", "pick"]
    assert [p.topic_title for p in posts] == [
        "오늘의 추천 메뉴 · 아메리카노",
        "감성 한 줄 · 바쁜 하루 사이의 짧은 쉼",
        "카페 이야기 · 매주 화요일 직접 볶는 원두",
        "방문 안내·소식 · 공간·자리",
        "오늘의 추천 메뉴 · 플레인 스콘",
    ]
    writes = [e for e in deps.log if e[0] == "write"]
    assert writes[0][2] == ["메뉴/아메리카노.jpg"] and writes[4][2] == ["메뉴/플레인 스콘.jpg"]  # 그 메뉴 사진만
    assert len(writes[1][2]) == 3 and len(writes[2][2]) == 3  # 메뉴 글이 아니면 사진을 넉넉히
    # 사진이 여러 장인 글은 인스타그램에 여러 장으로 간다
    ig = [e for e in deps.log if e[0] == "instagram"]
    assert [len(e[1]) for e in ig] == [1, 3, 3, 3, 1]


def test_photo_rules_differ_by_kind_of_post(tmp_path):
    """추천 메뉴 글은 그 메뉴 사진만. 감성 글·이야기 글은 어느 사진이든(메뉴 사진 포함) 넉넉히."""
    from conftest import make_image
    from promo.pipeline import _other_keys
    from promo.topics import pick_subject

    write_project(tmp_path, extra={"feel_themes": ["커피 향이 주는 위로"]})
    make_image(tmp_path / "photos" / "매장" / "커피.jpg", color=(70, 50, 30))
    cfg = load_config(tmp_path, env={})
    deps = FakeDeps(cfg)
    # 글감 "커피 향이 주는 위로"에 '커피'가 들어 있어도, 사진 이름 '커피'와 견줘 그 한 장만 고르지 않는다
    assert run(cfg, now=WED, fmt="feel", deps=deps).ok
    assert len(next(e for e in deps.log if e[0] == "write")[2]) == 3

    menu = pick_subject(cfg.shop, [], WED.date(), only="menu")
    strength = pick_subject(cfg.shop, [], WED.date(), only="strength")
    feel = pick_subject(cfg.shop, [], WED.date(), only_format="feel", themes=cfg.feel_themes)
    assert _other_keys(cfg, menu, WED) == ["아메리카노", "플레인 스콘"]  # 다른 메뉴 사진은 뺀다
    assert _other_keys(cfg, strength, WED) == [] and _other_keys(cfg, feel, WED) == []  # 뺄 사진이 없다


def test_failed_channel_is_retried_alone_and_others_not_reposted(cfg, deps):
    deps.fail["naver"] = [PublishError("네이버 로그인이 풀렸습니다.", need_login=True)]
    report = run(cfg, now=WED, deps=deps)
    assert not report.ok
    assert statuses(cfg) == {"instagram": "published", "naver": "failed", "tistory": "published"}
    assert "❌ 네이버 블로그: 네이버 로그인이 풀렸습니다. — 다음 실행 때 다시 시도합니다." in report.text()

    retry = FakeDeps(cfg)
    report = run(cfg, now=THU, deps=retry)  # 다음 날(올리는 날 아님)에도 못 올린 채널은 다시
    assert report.ok and "다시 시도합니다: 네이버 블로그" in report.text()
    assert (retry.published("naver"), retry.published("instagram"), retry.published("tistory")) == (1, 0, 0)
    assert not any(e[0] == "write" for e in retry.log)  # 글을 새로 쓰지 않는다(같은 글)
    assert statuses(cfg)["naver"] == "published"
    assert len(load_posts(cfg.posts_dir)) == 1


def test_gives_up_after_three_failures(cfg, deps):
    deps.fail["tistory"] = [PublishError("화면이 바뀜")] * 5
    run(cfg, now=WED, deps=deps)
    run(cfg, now=WED.replace(hour=13), deps=deps)
    report = run(cfg, now=WED.replace(hour=15), deps=deps)
    assert "세 번 실패해 이 글은 더 시도하지 않습니다" in report.text()
    assert deps.published("tistory") == 3
    report = run(cfg, now=WED.replace(hour=17), deps=deps)
    assert deps.published("tistory") == 3 and not report.acted


def test_unknown_outcome_is_never_retried_automatically(cfg, deps):
    """발행 버튼을 누른 뒤 결과를 못 봤다 → 올라갔을 수 있다 → 또 올리면 안 된다."""
    deps.fail["naver"] = [PublishError("발행 버튼을 눌렀지만 글 주소로 넘어가지 않았습니다.", sent_maybe=True)]
    report = run(cfg, now=WED, deps=deps)
    assert not report.ok and statuses(cfg)["naver"] == "attempting"
    assert "자동 재시도는 하지 않습니다" in report.text()

    later = FakeDeps(cfg)
    report = run(cfg, now=THU, deps=later)
    assert later.published("naver") == 0
    assert "올라갔는지 확인되지 않았습니다" in report.text() and "python -m promo mark" in report.text()


def test_crash_while_publishing_leaves_attempting_and_no_repost(cfg, deps):
    """올리는 도중에 프로그램이 죽어도(전원 꺼짐 등) 그 채널을 다시 올리지 않는다."""

    class Crash(BaseException):
        pass

    deps.fail["naver"] = [Crash()]
    with pytest.raises(Crash):
        run(cfg, now=WED, deps=deps)
    assert statuses(cfg) == {"instagram": "published", "naver": "attempting", "tistory": "pending"}
    assert not (cfg.root / ".run.lock").exists()  # 잠금은 풀린다

    after = FakeDeps(cfg)
    run(cfg, now=WED.replace(hour=12), deps=after)
    assert (after.published("instagram"), after.published("naver"), after.published("tistory")) == (0, 0, 1)
    assert statuses(cfg) == {"instagram": "published", "naver": "attempting", "tistory": "published"}


def test_unexpected_error_is_treated_as_unknown(cfg, deps):
    deps.fail["instagram"] = [RuntimeError("boom")]
    report = run(cfg, now=WED, deps=deps)
    assert statuses(cfg)["instagram"] == "attempting" and not report.ok
    assert statuses(cfg)["naver"] == "published"  # 나머지 채널은 계속 올린다


def test_writer_failure_publishes_nothing_and_retries_next_run(cfg, deps):
    deps.write_error = WriterError("AI 가 쓴 글이 발행 전 검사를 통과하지 못했습니다")
    report = run(cfg, now=WED, deps=deps)
    assert not report.ok and report.acted and "글을 만들지 못했습니다" in report.text()
    assert load_posts(cfg.posts_dir) == [] and deps.published("instagram") == 0
    deps.write_error = None
    assert run(cfg, now=WED.replace(hour=12), deps=deps).ok
    assert len(load_posts(cfg.posts_dir)) == 1


def test_missed_day_is_caught_up(cfg, deps):
    report = run(cfg, now=datetime(2026, 11, 12, 9, 0), deps=deps)  # 수요일에 PC 가 꺼져 있었다 → 목요일 아침
    assert report.acted and load_posts(cfg.posts_dir)[0].slot == "2026-11-11T11:00"
    report = run(cfg, now=FRI, deps=deps)  # 금요일 것은 금요일에 따로
    assert len(load_posts(cfg.posts_dir)) == 2


def test_force_and_only(cfg, deps):
    report = run(cfg, now=THU, force=True, only=["instagram"], topic="directions", deps=deps)
    assert report.ok
    post = load_posts(cfg.posts_dir)[0]
    assert post.topic_id == "directions" and list(post.channels) == ["instagram"]
    assert deps.published("naver") == 0
    write = next(e for e in deps.log if e[0] == "write")
    assert write[3] == ["instagram"]
    report = run(cfg, now=THU, force=True, topic="nope", deps=deps)
    assert not report.ok and "주제가 없습니다" in report.text()
    # 형식을 골라서 한 편
    assert run(cfg, now=THU.replace(hour=13), force=True, fmt="feel", deps=deps).ok
    assert load_posts(cfg.posts_dir)[-1].format_id == "feel"
    report = run(cfg, now=THU.replace(hour=14), force=True, fmt="nope", deps=deps)
    assert not report.ok and "형식이 없습니다" in report.text()


def test_private_repo_blocks_instagram_but_blogs_still_go(cfg, deps):
    deps.url_problem = "사진 주소가 없습니다(404). 저장소가 비공개이거나 사진이 아직 GitHub 에 올라가지 않았습니다."
    report = run(cfg, now=WED, deps=deps)
    assert statuses(cfg) == {"instagram": "failed", "naver": "published", "tistory": "published"}
    assert deps.published("instagram") == 0 and deps.slept == 50  # 잠깐 기다려 본 뒤 포기
    assert "티스토리 글은 사진 없이 올립니다" in report.text()
    tistory = next(e for e in deps.log if e[0] == "tistory")
    assert "<img" not in tistory[2]
    naver = next(e for e in deps.log if e[0] == "naver")
    post = load_posts(cfg.posts_dir)[0]
    assert naver[3] == post.photos and len(naver[3]) >= 1  # 네이버는 파일을 직접 올리므로 사진이 들어간다


def test_no_photos_at_all(tmp_path):
    write_project(tmp_path, photos=False)
    cfg = load_config(tmp_path, env={})
    deps = FakeDeps(cfg)
    report = run(cfg, now=WED, deps=deps)
    assert statuses(cfg) == {"instagram": "failed", "naver": "published", "tistory": "published"}
    assert "인스타그램은 사진 없이 올릴 수 없습니다" in report.text()
    assert ("push", ("media",)) not in deps.log


def test_no_channels_enabled(tmp_path):
    write_project(tmp_path, extra={"channels": {c: {"enabled": False} for c in ("instagram", "naver", "tistory")}})
    cfg = load_config(tmp_path, env={})
    report = run(cfg, now=WED, deps=FakeDeps(cfg))
    assert not report.ok and "켜져 있는 채널이 없습니다" in report.text()


def test_lock_prevents_overlapping_runs(cfg, deps):
    (cfg.root / ".run.lock").write_text("123")
    report = run(cfg, now=WED, deps=deps)
    assert "다른 실행이 아직 돌고 있습니다" in report.text() and deps.log == []
    assert (cfg.root / ".run.lock").exists()  # 남의 잠금은 지우지 않는다


def test_draft_mode_result(cfg, deps):
    deps._do = lambda channel, *a: PublishResult(status="drafted")  # type: ignore[method-assign]
    report = run(cfg, now=WED, deps=deps)
    assert report.ok and statuses(cfg)["naver"] == "drafted"
    assert "📝 네이버 블로그: 임시저장(비공개)" in report.text()
    assert not run(cfg, now=WED.replace(hour=12), deps=FakeDeps(cfg)).acted  # 임시저장도 "한 것"


def test_notify_only_when_needed(cfg, deps, monkeypatch):
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(pipeline.notify, "send", lambda c, subject, body: sent.append((subject, body)) or "")
    ok = run(cfg, now=WED, deps=deps)
    notify_result(cfg, ok)
    assert sent == []  # 잘 됐으면 조용히
    cfg.notify["on_success"] = True
    notify_result(cfg, ok)
    assert sent[0][0] == "[달빛카페 홍보] 오늘의 추천 메뉴 · 아메리카노 — 인스타그램 ✅ 네이버 블로그 ✅ 티스토리 ✅"
    cfg.notify["on_success"] = False

    deps.fail["tistory"] = [PublishError("로그인이 풀렸습니다")]
    bad = run(cfg, now=FRI, deps=deps)
    notify_result(cfg, bad)
    assert len(sent) == 2 and "티스토리 ❌" in sent[1][0] and "로그인이 풀렸습니다" in sent[1][1]

    quiet = run(cfg, now=FRI.replace(hour=20), deps=FakeDeps(cfg))  # 재시도해서 성공 → 조용히
    notify_result(cfg, quiet)
    assert len(sent) == 2
    assert summary_subject(cfg, pipeline.Report()) == "[달빛카페 홍보] 실행 결과"


def test_preview_writes_file_without_publishing_or_recording(cfg, deps):
    path = preview(cfg, now=WED, deps=deps)
    html = Path(path).read_text(encoding="utf-8")
    assert "달빛동 카페 달빛카페의 고소한 아메리카노" in html and "달빛카페 아메리카노를 소개합니다" in html
    assert "고소한 한 잔이 생각나는 날" in html and "file://" in html
    assert load_posts(cfg.posts_dir) == []
    assert deps.published("instagram") + deps.published("naver") + deps.published("tistory") == 0
