"""글 창고: 미리 써 둔 글을 꺼내 올린다(API 를 부르지 않는다)."""
from __future__ import annotations

from datetime import datetime

import pytest

from conftest import good_draft, write_project
from promo import pipeline, stock
from promo.config import ConfigError, load_config
from promo.models import Block
from promo.photos import sync_media
from promo.pipeline import notify_result, preview, run
from promo.store import load_posts
from test_pipeline import FRI, WED, FakeDeps


@pytest.fixture
def scfg(tmp_path):
    write_project(tmp_path, extra={"writer": {"source": "stock"}})
    return load_config(tmp_path, env={})  # API 키가 없다


def media(cfg) -> dict[str, str]:
    """원래 이름 → media 파일 이름."""
    photos, _ = sync_media(cfg.photos_dir, cfg.media_dir)
    return {p.source: p.file for p in photos}


def put(cfg, name: str, fmt: str, topic: str, key: str, photos: list[str], draft=None) -> None:
    draft = draft or good_draft(len(photos))
    stock.write_entry(cfg, name, {"format": fmt, "topic": topic, "key": key, "photos": photos, "draft": draft.model_dump()})


def fill(cfg) -> dict[str, str]:
    m = media(cfg)
    put(cfg, "01-feel", "feel", "feel", "바쁜 하루 사이의 짧은 쉼", [m["매장/창가 좌석.png"]])
    put(cfg, "02-pick-scone", "pick", "menu", "플레인 스콘", [m["메뉴/플레인 스콘.jpg"]])
    put(cfg, "03-pick-americano", "pick", "menu", "아메리카노", [m["메뉴/아메리카노.jpg"]])
    put(cfg, "04-story", "story", "strength", "매주 화요일 직접 볶는 원두", [m["매장/IMG_0001.jpg"], m["외관/간판.jpg"]])
    put(cfg, "05-visit", "visit", "mood", "", [m["매장/창가 좌석.png"]])
    return m


def test_default_source_is_stock_and_validated(tmp_path):
    write_project(tmp_path, extra={"writer": {}})
    assert load_config(tmp_path, env={}).writer["source"] == "api"  # (테스트 기본값)
    from pathlib import Path

    shipped = load_config(Path(__file__).resolve().parent.parent, env={})
    assert shipped.writer["source"] == "stock"  # 저장소의 기본은 0원 방식
    write_project(tmp_path, extra={"writer": {"source": "free"}})
    with pytest.raises(ConfigError, match="source"):
        load_config(tmp_path, env={})


def test_stock_posts_follow_rotation_without_calling_the_api(scfg):
    m = fill(scfg)
    deps = FakeDeps(scfg)
    days = [WED, FRI, datetime(2026, 11, 16, 11, 0), datetime(2026, 11, 18, 11, 0), datetime(2026, 11, 20, 11, 0)]
    for day in days:
        assert run(scfg, now=day, deps=deps).ok
    assert not any(e[0] == "write" for e in deps.log)  # AI 를 부르지 않았다
    posts = load_posts(scfg.posts_dir)
    # 파일 이름 순이 아니라 형식 로테이션 순으로, 로테이션이 고른 메뉴와 꼭 맞는 글부터
    assert [p.topic_title for p in posts] == [
        "오늘의 추천 메뉴 · 아메리카노",
        "감성 한 줄 · 바쁜 하루 사이의 짧은 쉼",
        "카페 이야기 · 매주 화요일 직접 볶는 원두",
        "방문 안내·소식 · 공간·자리",
        "오늘의 추천 메뉴 · 플레인 스콘",
    ]
    assert [p.format_id for p in posts] == ["pick", "feel", "story", "visit", "pick"]
    assert posts[0].photos == [m["메뉴/아메리카노.jpg"]] and posts[2].photos == [m["매장/IMG_0001.jpg"], m["외관/간판.jpg"]]
    assert posts[0].get_draft().blog("naver").title == "달빛동 카페 달빛카페의 고소한 아메리카노"
    assert deps.published("instagram") == 5 and deps.published("naver") == 5
    assert stock.remaining(scfg) == 0 and not list(stock.stock_dir(scfg).glob("*.json"))  # 쓴 글은 빠진다


def test_stock_falls_back_to_other_formats_and_then_reports_empty(scfg):
    m = media(scfg)
    put(scfg, "a-feel", "feel", "feel", "혼자 보내는 시간의 좋음", [m["매장/창가 좌석.png"]])
    deps = FakeDeps(scfg)
    report = run(scfg, now=WED, deps=deps)  # 로테이션은 추천 메뉴 차례지만 창고에는 감성 글뿐
    assert report.ok and load_posts(scfg.posts_dir)[0].format_id == "feel"
    assert "글 창고에 0편 남았습니다" in report.text() and report.notice

    report = run(scfg, now=FRI, deps=deps)
    assert not report.ok and "글 창고(drafts/)에 올릴 글이 없습니다" in report.text()
    assert len(load_posts(scfg.posts_dir)) == 1 and deps.published("naver") == 1


def test_low_stock_sends_a_notice_even_when_all_went_well(scfg, monkeypatch):
    fill(scfg)
    sent: list[str] = []
    monkeypatch.setattr(pipeline.notify, "send", lambda c, subject, body: sent.append(body) or "")
    deps = FakeDeps(scfg)
    first = run(scfg, now=WED, deps=deps)  # 5편 → 4편
    notify_result(scfg, first)
    assert sent == [] and not first.notice
    second = run(scfg, now=FRI, deps=deps)  # 4편 → 3편
    notify_result(scfg, second)
    assert second.ok and len(sent) == 1 and "글 창고에 3편 남았습니다" in sent[0]


def test_stale_stock_entry_is_skipped_not_published(scfg):
    """글을 써 둔 뒤 가격을 올렸다 → 옛 가격이 적힌 글은 올리지 않고 다음 글을 쓴다."""
    m = media(scfg)
    old = good_draft(1)
    old.blog("naver").blocks.append(Block(kind="text", text="아메리카노는 4,000원입니다.", photo=0))
    put(scfg, "01-old-price", "pick", "menu", "아메리카노", [m["메뉴/아메리카노.jpg"]], old)
    put(scfg, "02-missing-photo", "pick", "menu", "아메리카노", ["nope.jpg"])
    put(scfg, "03-good", "pick", "menu", "플레인 스콘", [m["메뉴/플레인 스콘.jpg"]])
    (stock.stock_dir(scfg) / "00-broken.json").write_text("{", encoding="utf-8")
    deps = FakeDeps(scfg)
    report = run(scfg, now=WED, deps=deps)
    assert load_posts(scfg.posts_dir)[0].topic_key == "플레인 스콘"
    text = report.text()
    assert "01-old-price.json 은 건너뜁니다" in text and "가게 정보에 없는 숫자" in text and "4000" in text
    assert "02-missing-photo.json 은 건너뜁니다: 사진이 media/ 에 없습니다" in text
    assert "00-broken.json: 읽지 못했습니다" in text
    assert (stock.stock_dir(scfg) / "01-old-price.json").exists()  # 건너뛴 글은 그대로 둔다(고쳐 쓸 수 있게)


def test_preview_does_not_consume_stock(scfg):
    fill(scfg)
    path = preview(scfg, now=WED, deps=FakeDeps(scfg))
    assert "달빛동 카페 달빛카페의 고소한 아메리카노" in path.read_text(encoding="utf-8")
    assert stock.remaining(scfg) == 5 and load_posts(scfg.posts_dir) == []


def test_stock_command_and_check(scfg, capsys, monkeypatch):
    from promo import cli

    m = fill(scfg)
    put(scfg, "09-bad", "pick", "menu", "아메리카노", [m["메뉴/아메리카노.jpg"]], good_draft(2))  # 사진 번호가 안 맞음
    monkeypatch.setattr(cli, "load_config", lambda: scfg)
    assert cli.main(["stock"]) == 1
    out = capsys.readouterr().out
    assert "✅ 03-pick-americano.json  오늘의 추천 메뉴 · 아메리카노  사진 1장" in out
    assert "❌ 09-bad.json" in out and "없는 사진 번호 2" in out
    assert "글 창고 6편 — feel 1, pick 3, story 1, visit 1" in out

    cli.main(["check", "--no-browser"])
    out = capsys.readouterr().out
    assert "✅ 글 창고 6편" in out and "Claude API" not in out  # 0원 방식에서는 API 키를 묻지 않는다
