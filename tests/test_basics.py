"""설정 · 일정 · 주제 · 사진 · 조립."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest
from PIL import Image

from conftest import SHOP, good_draft, make_image, write_project
from promo import render
from promo.config import ConfigError, load_config, shop_facts_yaml
from promo.models import ChannelResult, Post
from promo.photos import MAX_RATIO, MAX_SIDE, MIN_RATIO, Photo, fit_box, pick_photos, sync_media, tags_of
from promo.schedule import due_slot, latest_slot, next_slot
from promo.store import load_posts, new_post_id, photo_use_counts, recent_titles, save_post
from promo.topics import THEMES, pick_subject, resolve_formats


def post_at(when: str, topic_id: str = "intro", key: str = "", photos: list[str] | None = None, fmt: str = "") -> Post:
    return Post(
        id=f"{when[:10]}-{topic_id}-{key}", created_at=when, slot=when[:16], topic_id=topic_id, topic_key=key,
        topic_title=topic_id, photos=photos or [], draft={}, channels={}, format_id=fmt,
    )


def rotate(shop: dict, n: int, today: date = date(2026, 11, 12), **kw) -> list[tuple[str, str, str]]:
    """글을 n 번 연달아 골라 (형식, 주제, 항목)을 모은다."""
    posts: list[Post] = []
    seen: list[tuple[str, str, str]] = []
    for i in range(n):
        s = pick_subject(shop, posts, today, **kw)
        seen.append((s.format.id, s.topic.id, s.key))
        posts.append(post_at(f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}T11:00:00", s.topic.id, s.key, fmt=s.format.id))
    return seen


# ── 설정 ──────────────────────────────────────────────────────


def test_config_loads_and_defaults(cfg):
    assert cfg.shop["name"] == "달빛카페"
    assert cfg.enabled_channels() == ["instagram", "naver", "tistory"]
    assert cfg.enabled_blogs() == ["naver", "tistory"]
    assert (cfg.schedule.days, cfg.schedule.hour, cfg.schedule.minute) == (["mon", "wed", "fri"], 11, 0)
    assert cfg.writer["model"] == "claude-opus-5-5"
    assert cfg.photos["per_post"] == 3


def test_config_korean_days_and_errors(tmp_path):
    write_project(tmp_path, extra={"schedule": {"days": ["월", "수", "토"], "time": "9:30"}})
    cfg = load_config(tmp_path, env={})
    assert cfg.schedule.days == ["mon", "wed", "sat"]
    assert (cfg.schedule.hour, cfg.schedule.minute) == (9, 30)

    write_project(tmp_path, extra={"schedule": {"days": ["funday"]}})
    with pytest.raises(ConfigError, match="funday"):
        load_config(tmp_path, env={})
    write_project(tmp_path, extra={"schedule": {"time": "25:00"}})
    with pytest.raises(ConfigError, match="25:00"):
        load_config(tmp_path, env={})


def test_config_requires_blog_ids_only_when_enabled(tmp_path):
    write_project(tmp_path, extra={"channels": {"naver": {"blog_id": ""}}})
    with pytest.raises(ConfigError, match="blog_id"):
        load_config(tmp_path, env={})
    write_project(tmp_path, extra={"channels": {"naver": {"blog_id": "", "enabled": False}}})
    assert load_config(tmp_path, env={}).enabled_channels() == ["instagram", "tistory"]
    write_project(tmp_path, extra={"channels": {"tistory": {"mode": "secret"}}})
    with pytest.raises(ConfigError, match="mode"):
        load_config(tmp_path, env={})


def test_config_requires_shop_name(tmp_path):
    shop = dict(SHOP, name="")
    write_project(tmp_path, shop=shop)
    with pytest.raises(ConfigError, match="name"):
        load_config(tmp_path, env={})


def test_shipped_shop_yaml_is_valid():
    """저장소에 들어 있는 예시 shop.yaml 이 그대로 읽혀야 한다(처음 받은 사람이 바로 막히지 않게)."""
    root = Path(__file__).resolve().parent.parent
    cfg = load_config(root, env={})
    assert cfg.enabled_channels() == []  # 준비 전에는 아무 데도 올리지 않는다
    assert cfg.shop["menu"][0]["name"]


def test_facts_yaml_drops_empty_values():
    text = shop_facts_yaml({"name": "가게", "reservation": "", "events": [], "links": {"homepage": ""}})
    assert "name: 가게" in text
    assert "reservation" not in text and "events" not in text and "links" not in text


# ── 일정 ──────────────────────────────────────────────────────


def test_latest_and_next_slot(cfg):
    s = cfg.schedule  # 월·수·금 11:00
    wed_noon = datetime(2026, 11, 11, 12, 0)
    assert latest_slot(wed_noon, s) == datetime(2026, 11, 11, 11, 0)
    assert latest_slot(datetime(2026, 11, 11, 10, 59), s) == datetime(2026, 11, 9, 11, 0)  # 아직 11시 전 → 월요일
    assert next_slot(wed_noon, s) == datetime(2026, 11, 13, 11, 0)


def test_due_only_once_per_slot(cfg):
    s = cfg.schedule
    wed = datetime(2026, 11, 11, 11, 0)
    assert due_slot(wed, [], s) == wed
    assert due_slot(datetime(2026, 11, 11, 10, 0), [post_at("2026-11-09T11:00:05")], s) is None  # 월요일 것은 이미 함
    assert due_slot(wed, [post_at("2026-11-09T11:00:05")], s) == wed
    assert due_slot(datetime(2026, 11, 11, 15, 0), [post_at("2026-11-11T11:00:05")], s) is None  # 오늘 것 했음
    # 올리는 날 아침에 손으로 한 편 올렸으면 그 날 몫은 한 것
    assert due_slot(wed, [post_at("2026-11-11T08:00:00")], s) is None


def test_due_catches_up_then_gives_up(cfg):
    s = cfg.schedule  # catch_up_days=2
    done = [post_at("2026-11-11T11:00:05")]
    # 금요일(13일)에 PC 가 꺼져 있었다 → 토요일에 켜면 올린다
    assert due_slot(datetime(2026, 11, 14, 9, 0), done, s) == datetime(2026, 11, 13, 11, 0)
    # 일요일 밤까지도 봐준다(2일 + 반나절)
    assert due_slot(datetime(2026, 11, 15, 22, 0), done, s) == datetime(2026, 11, 13, 11, 0)
    # 올리는 날이 아닌 화요일 → 월요일 것을 했으면 없음
    assert due_slot(datetime(2026, 11, 10, 11, 0), [post_at("2026-11-09T11:00:05")], s) is None


def test_due_gives_up_when_too_old(tmp_path):
    write_project(tmp_path, extra={"schedule": {"days": ["mon"], "catch_up_days": 2}})
    s = load_config(tmp_path, env={}).schedule
    assert due_slot(datetime(2026, 11, 12, 9, 0), [], s) is None  # 월요일(9일) 것을 목요일에? 너무 늦었다
    assert due_slot(datetime(2026, 11, 10, 9, 0), [], s) == datetime(2026, 11, 9, 11, 0)


# ── 글 형식 로테이션 ──────────────────────────────────────────


def test_four_formats_rotate_in_order():
    """추천 메뉴 → 감성 → 이야기 → 안내 → 다시 추천 메뉴. 같은 형식이 연달아 나오지 않는다."""
    seen = rotate(SHOP, 16)
    assert [f for f, _, _ in seen] == ["pick", "feel", "story", "visit"] * 4
    # 추천 메뉴는 메뉴를 번갈아
    assert [k for f, _, k in seen if f == "pick"] == ["아메리카노", "플레인 스콘", "아메리카노", "플레인 스콘"]
    # 감성 글은 글감이 매번 다르다
    feels = [k for f, _, k in seen if f == "feel"]
    assert feels == THEMES[:4] and len(set(feels)) == 4
    # 카페 이야기는 그 안의 주제를 돌아가며: 지키는 것 → 가게 이야기 → 가게 소개 → 지키는 것(다음 항목)
    assert [(t, k) for f, t, k in seen if f == "story"] == [
        ("strength", "매주 화요일 직접 볶는 원두"), ("story", ""), ("intro", ""), ("strength", "매일 아침 굽는 스콘"),
    ]
    # 방문 안내도 마찬가지. 이벤트는 가게 정보에 없으니 안 나온다
    assert [t for f, t, _ in seen if f == "visit"] == ["mood", "directions", "hours", "season"]


def test_themes_run_out_then_repeat_oldest():
    seen = rotate(SHOP, 4 * (len(THEMES) + 1))
    feels = [k for f, _, k in seen if f == "feel"]
    assert feels[: len(THEMES)] == THEMES and feels[len(THEMES)] == THEMES[0]


def test_custom_themes_and_format_order():
    seen = rotate(SHOP, 4, cfg_formats=["feel", "pick"], themes=["첫 손님을 기다리는 아침", "마감 뒤의 조용한 가게"])
    assert seen == [
        ("feel", "feel", "첫 손님을 기다리는 아침"), ("pick", "menu", "아메리카노"),
        ("feel", "feel", "마감 뒤의 조용한 가게"), ("pick", "menu", "플레인 스콘"),
    ]


def test_format_with_nothing_to_write_is_skipped():
    """메뉴를 안 적은 가게: 추천 메뉴 형식은 건너뛰고 나머지 셋이 돈다."""
    shop = {"name": "가게", "category": "꽃집"}
    seen = rotate(shop, 6)
    assert [f for f, _, _ in seen] == ["feel", "story", "visit", "feel", "story", "visit"]
    assert [t for f, t, _ in seen if f == "story"] == ["intro", "intro"]  # 이야기·강점이 없으면 소개만
    assert [t for f, t, _ in seen if f == "visit"] == ["mood", "season"]  # 주소·영업시간이 없으면 그 글은 없다


def test_new_event_jumps_the_queue_once():
    today = date(2026, 11, 12)
    shop = dict(SHOP, events=[
        {"title": "지난 행사", "until": "2026-10-31"},
        {"title": "연말 행사", "until": "2026-12-31"},
    ])
    seen = rotate(shop, 6, today=today)
    assert seen[0] == ("visit", "event", "연말 행사")  # 새 이벤트는 차례를 기다리지 않는다
    assert [f for f, _, _ in seen[1:]] == ["pick", "feel", "story", "visit", "pick"]  # 그 뒤로는 원래 순서
    assert ("visit", "event", "지난 행사") not in seen  # 끝난 이벤트는 안 쓴다
    assert seen[4][1] == "mood"  # 안내 차례에는 방금 쓴 이벤트 말고 다른 주제


def test_pick_by_hand_and_errors():
    today = date(2026, 11, 12)
    s = pick_subject(SHOP, [], today, only="directions")
    assert (s.format.id, s.topic.id, s.label) == ("visit", "directions", "방문 안내·소식 · 오시는 길·주차")
    s = pick_subject(SHOP, [], today, only_format="feel")
    assert (s.format.id, s.label, s.photo_key) == ("feel", f"감성 한 줄 · {THEMES[0]}", "")
    s = pick_subject(SHOP, [], today)
    assert (s.label, s.title, s.photo_key) == ("오늘의 추천 메뉴 · 아메리카노", "메뉴: 아메리카노", "아메리카노")
    with pytest.raises(ValueError, match="주제"):
        pick_subject(SHOP, [], today, only="nope")
    with pytest.raises(ValueError, match="형식"):
        pick_subject(SHOP, [], today, only_format="nope")
    assert pick_subject(SHOP, [], today, topics_off=["menu"]).format.id == "feel"


def test_custom_topic_and_custom_format():
    today = date(2026, 11, 12)
    custom = [{"id": "gift", "title": "선물 포장", "brief": "포장을 소개", "photo_tags": ["포장"], "format": "visit"}]
    s = pick_subject(SHOP, [], today, cfg_topics=custom, only="gift")
    assert (s.format.id, s.title) == ("visit", "선물 포장")
    assert "gift" in resolve_formats(None, custom)[3].topics
    assert "gift" in resolve_formats(None, [{"id": "gift"}])[2].topics  # 형식을 안 적으면 '카페 이야기'에

    quiz = {"id": "quiz", "title": "오늘의 질문", "style": "질문 하나로 말을 건다", "topics": ["feel"], "length": 0.5}
    formats = resolve_formats(["pick", quiz])
    assert [(f.id, f.title, f.length) for f in formats] == [("pick", "오늘의 추천 메뉴", 1.0), ("quiz", "오늘의 질문", 0.5)]
    assert [f for f, _, _ in rotate(SHOP, 4, cfg_formats=["pick", quiz])] == ["pick", "quiz", "pick", "quiz"]
    for bad in (["nope"], ["pick", "pick"], [{"id": "x"}], [123]):
        with pytest.raises(ValueError):
            resolve_formats(bad)


def test_config_reads_formats_and_themes(tmp_path):
    write_project(tmp_path, extra={"formats": ["feel", "pick"], "feel_themes": ["마감 뒤의 조용한 가게", " "]})
    cfg = load_config(tmp_path, env={})
    assert cfg.formats == ["feel", "pick"] and cfg.feel_themes == ["마감 뒤의 조용한 가게"]
    write_project(tmp_path, extra={"formats": ["pick", "emotion"]})
    with pytest.raises(ConfigError, match="emotion"):
        load_config(tmp_path, env={})


# ── 사진 ──────────────────────────────────────────────────────


def test_tags_from_path():
    assert tags_of(Path("메뉴/딸기라떼.jpg")) == ["메뉴", "딸기라떼"]
    assert tags_of(Path("메뉴/플레인 스콘 (2).jpg")) == ["메뉴", "플레인", "스콘"]
    assert tags_of(Path("매장/IMG_0001.jpg")) == ["매장"]
    assert tags_of(Path("매장/내부/창가_좌석-01.png")) == ["매장", "내부", "창가", "좌석"]
    assert tags_of(Path("20261112_101010.jpg")) == []


def test_fit_box_keeps_instagram_ratio():
    for w, h in [(900, 1600), (2400, 900), (1000, 1000), (1080, 1350), (1910, 1000), (600, 3000)]:
        left, top, right, bottom = fit_box(w, h)
        ratio = (right - left) / (bottom - top)
        assert MIN_RATIO - 0.01 <= ratio <= MAX_RATIO + 0.01, (w, h, ratio)
        assert 0 <= left < right <= w and 0 <= top < bottom <= h
    assert fit_box(1200, 900) == (0, 0, 1200, 900)  # 범위 안이면 안 자른다


def test_sync_media_normalizes(cfg):
    photos, problems = sync_media(cfg.photos_dir, cfg.media_dir)
    assert problems == []
    assert len(photos) == 5
    by_source = {p.source: p for p in photos}
    for p in photos:
        path = cfg.media_dir / p.file
        with Image.open(path) as im:
            assert im.format == "JPEG"
            assert max(im.size) <= MAX_SIDE
            assert MIN_RATIO - 0.01 <= im.size[0] / im.size[1] <= MAX_RATIO + 0.01
    tall = by_source["매장/창가 좌석.png"]
    assert abs(tall.width / tall.height - 0.8) < 0.01  # 9:16 → 4:5 로 잘림
    wide = by_source["외관/간판.jpg"]
    assert abs(wide.width / wide.height - 1.91) < 0.02 and wide.width == MAX_SIDE
    assert by_source["메뉴/아메리카노.jpg"].tags == ["메뉴", "아메리카노"]

    # 다시 돌려도 같은 파일(새로 만들지 않는다)
    before = {p.file: (cfg.media_dir / p.file).stat().st_mtime_ns for p in photos}
    again, _ = sync_media(cfg.photos_dir, cfg.media_dir)
    assert {p.file: (cfg.media_dir / p.file).stat().st_mtime_ns for p in again} == before


def test_sync_media_strips_gps_and_fixes_rotation(cfg):
    src = cfg.photos_dir / "매장" / "gps.jpg"
    im = Image.new("RGB", (1600, 1200), (10, 200, 10))
    exif = Image.Exif()
    exif[0x0112] = 6  # 휴대폰을 세워 찍은 사진(시계 방향으로 돌려 보여 줘야 함)
    exif[0x010F] = "PhoneMaker"
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2] = "N", (37.0, 33.0, 0.0)
    im.save(src, exif=exif)

    photos, _ = sync_media(cfg.photos_dir, cfg.media_dir)
    out = next(p for p in photos if p.source == "매장/gps.jpg")
    with Image.open(cfg.media_dir / out.file) as result:
        assert result.size[0] < result.size[1]  # 세워졌다
        e = result.getexif()
        assert dict(e.get_ifd(0x8825)) == {}  # 위치 정보 없음
        assert 0x010F not in e


def test_sync_media_reports_bad_and_tiny_files(cfg):
    (cfg.photos_dir / "깨진.jpg").write_bytes(b"not an image")
    make_image(cfg.photos_dir / "작은.jpg", size=(100, 100))
    (cfg.photos_dir / "메모.txt").write_text("사진 아님", encoding="utf-8")
    photos, problems = sync_media(cfg.photos_dir, cfg.media_dir)
    assert len(photos) == 5
    assert len(problems) == 2
    assert any("깨진.jpg" in p for p in problems) and any("작은.jpg" in p and "작습니다" in p for p in problems)


def test_media_is_the_library_other_pcs_need_no_originals(cfg):
    """원본(photos/)은 이 PC 에만 있다. 다른 PC 는 media/ 만 받아도 같은 사진 목록을 본다."""
    import shutil

    photos, _ = sync_media(cfg.photos_dir, cfg.media_dir)
    files = sorted(p.name for p in cfg.media_dir.iterdir())
    assert len([f for f in files if f.endswith(".jpg")]) == 5 and len([f for f in files if f.endswith(".json")]) == 5
    shutil.rmtree(cfg.photos_dir)  # 다른 PC: 원본 폴더가 없다
    again, problems = sync_media(cfg.photos_dir, cfg.media_dir)
    assert problems == [] and [(p.file, p.source, p.tags) for p in again] == [(p.file, p.source, p.tags) for p in photos]


def test_rename_updates_tags_and_remove_stays_removed(cfg):
    from promo.photos import remove_photos

    sync_media(cfg.photos_dir, cfg.media_dir)
    (cfg.photos_dir / "매장" / "IMG_0001.jpg").rename(cfg.photos_dir / "매장" / "단체석.jpg")
    photos, _ = sync_media(cfg.photos_dir, cfg.media_dir)
    assert len(photos) == 5  # 같은 사진이므로 늘지 않는다
    assert any(p.source == "매장/단체석.jpg" and p.tags == ["매장", "단체석"] for p in photos)

    gone = remove_photos(cfg.media_dir, "간판")
    assert [p.source for p in gone] == ["외관/간판.jpg"]
    assert not (cfg.media_dir / gone[0].file).exists()
    photos, _ = sync_media(cfg.photos_dir, cfg.media_dir)  # 원본이 남아 있어도 되살아나지 않는다
    assert len(photos) == 4 and all("간판" not in p.source for p in photos)
    assert remove_photos(cfg.media_dir, "없는사진") == [] and remove_photos(cfg.media_dir, " ") == []


def test_gitignore_keeps_originals_and_secrets_out():
    text = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
    for line in ("photos/*", "!photos/README.md", ".env", ".tokens/", ".browser/"):
        assert line in text.splitlines(), line


def _photo(source: str) -> Photo:
    return Photo(file=source.replace("/", "_") + ".jpg", source=source, tags=tags_of(Path(source)), width=1000, height=1000)


def test_pick_photos_for_menu_item_uses_only_its_own():
    photos = [_photo("메뉴/아메리카노.jpg"), _photo("메뉴/아메리카노2.jpg"), _photo("메뉴/플레인 스콘.jpg"), _photo("매장/내부.jpg")]
    picked = pick_photos(photos, ["메뉴"], "아메리카노", {}, 3, other_keys=["아메리카노", "플레인 스콘"])
    assert [p.source for p in picked] == ["메뉴/아메리카노.jpg", "메뉴/아메리카노2.jpg"]
    # 띄어쓰기가 달라도 같은 메뉴
    picked = pick_photos(photos, ["메뉴"], "플레인스콘", {}, 3, other_keys=["아메리카노", "플레인스콘"])
    assert [p.source for p in picked] == ["메뉴/플레인 스콘.jpg"]


def test_pick_photos_never_shows_another_items_photo_when_avoidable():
    photos = [_photo("메뉴/아메리카노.jpg"), _photo("메뉴/진열대.jpg"), _photo("매장/내부.jpg")]
    # 스콘 사진이 없다 → 아메리카노 사진은 빼고, 메뉴 태그가 맞는 진열대부터 + 나머지 중립 사진
    picked = pick_photos(photos, ["메뉴"], "플레인 스콘", {}, 3, other_keys=["아메리카노", "플레인 스콘"])
    assert [p.source for p in picked] == ["메뉴/진열대.jpg", "매장/내부.jpg"]
    # 메뉴 태그 사진이 다른 메뉴 것뿐이면 → 중립적인 매장 사진
    picked = pick_photos(photos[:1] + photos[2:], ["메뉴"], "플레인 스콘", {}, 3, other_keys=["아메리카노", "플레인 스콘"])
    assert [p.source for p in picked] == ["매장/내부.jpg"]
    # 그것조차 없으면 있는 사진이라도(인스타그램은 사진이 꼭 있어야 한다)
    picked = pick_photos(photos[:1], ["메뉴"], "플레인 스콘", {}, 3, other_keys=["아메리카노", "플레인 스콘"])
    assert [p.source for p in picked] == ["메뉴/아메리카노.jpg"]


def test_pick_photos_prefers_less_used():
    photos = [_photo("매장/a.jpg"), _photo("매장/b.jpg"), _photo("매장/c.jpg"), _photo("외관/d.jpg")]
    counts = {photos[0].file: (2, "2026-11-10"), photos[1].file: (1, "2026-11-09"), photos[2].file: (1, "2026-11-01")}
    picked = pick_photos(photos, ["매장"], "", counts, 2)
    assert [p.source for p in picked] == ["매장/c.jpg", "매장/b.jpg"]  # 덜 쓴 것, 그중 오래 전에 쓴 것부터
    # 태그가 맞는 사진(셋)이 모자라면 나머지 사진으로 채운다
    assert [p.source for p in pick_photos(photos, ["매장"], "", counts, 4)][-1] == "외관/d.jpg"
    assert pick_photos(photos, ["매장"], "", counts, 0) == []
    assert pick_photos([], ["매장"], "", {}, 3) == []


# ── 기록 ──────────────────────────────────────────────────────


def test_store_roundtrip_and_helpers(tmp_path):
    d = tmp_path / "posts"
    now = datetime(2026, 11, 11, 11, 0)
    pid = new_post_id(d, now, "menu")
    assert pid == "2026-11-11-1100-menu"
    post = Post(
        id=pid, created_at=now.isoformat(), slot="2026-11-11T11:00", topic_id="menu", topic_key="아메리카노",
        topic_title="메뉴 소개: 아메리카노", photos=["a.jpg", "b.jpg"], draft=good_draft().model_dump(),
        channels={"naver": ChannelResult(status="published", url="https://x", attempts=1), "instagram": ChannelResult()},
    )
    save_post(d, post)
    assert new_post_id(d, now, "menu") == "2026-11-11-1100-menu-2"
    (d / "broken.json").write_text("{not json", encoding="utf-8")

    loaded = load_posts(d)
    assert len(loaded) == 1
    assert loaded[0].channels["naver"].status == "published" and loaded[0].channels["naver"].url == "https://x"
    assert loaded[0].todo() == ["instagram"]
    assert loaded[0].get_draft().blog("tistory").title == "달빛카페 아메리카노를 소개합니다"
    assert recent_titles(loaded) == ["달빛동 카페 달빛카페의 고소한 아메리카노", "달빛카페 아메리카노를 소개합니다"]
    assert photo_use_counts(loaded) == {"a.jpg": (1, now.isoformat()), "b.jpg": (1, now.isoformat())}


def test_post_todo_rules():
    post = post_at("2026-11-11T11:00:00")
    post.channels = {
        "instagram": ChannelResult(status="failed", attempts=1),
        "naver": ChannelResult(status="failed", attempts=3),   # 세 번 실패 → 그만
        "tistory": ChannelResult(status="attempting", attempts=1),  # 올라갔는지 모름 → 자동 재시도 안 함
    }
    assert post.todo() == ["instagram"]
    assert post.stuck() == ["tistory"]


# ── 조립 ──────────────────────────────────────────────────────


def test_blog_html_escapes_and_places_photos():
    draft = good_draft(2)
    blog = draft.blog("tistory")
    blog.blocks[0].text = "첫 줄 <b>굵게</b> & 끝\n둘째 줄"
    html = render.blog_html(blog, ["https://img/1.jpg", "https://img/2.jpg"], SHOP)
    assert "&lt;b&gt;굵게&lt;/b&gt; &amp; 끝<br>둘째 줄" in html
    assert html.index("https://img/1.jpg") < html.index("<h3>고소한 아메리카노</h3>") < html.index("https://img/2.jpg")
    assert "<li>주소: 서울 마포구 달빛로 12, 1층</li>" in html
    assert "<li>영업시간: 평일 08:00~21:00 / 주말 10:00~22:00</li>" in html
    # 사진 주소가 없으면 사진은 빼고 글은 그대로
    no_img = render.blog_html(blog, [], SHOP)
    assert "<img" not in no_img and "고소한 아메리카노" in no_img


def test_blog_html_ad_notice_and_links():
    shop = dict(SHOP, ad_notice="이 글은 달빛카페로부터 대가를 받고 작성한 광고입니다.", links={"naver_place": "https://naver.me/abc"})
    html = render.blog_html(good_draft(0).blog("naver"), [], shop)
    assert html.startswith('<p style="color:#888;font-size:0.9em;">이 글은 달빛카페로부터 대가를 받고 작성한 광고입니다.</p>')
    assert '<a href="https://naver.me/abc">https://naver.me/abc</a>' in html


def test_naver_steps_order():
    draft = good_draft(2)
    steps = render.naver_steps(draft.blog("naver"), 2, SHOP)
    kinds = [k for k, _ in steps]
    assert kinds.count("photo") == 2
    assert [v for k, v in steps if k == "photo"] == [0, 1]
    texts = [v for k, v in steps if k == "text"]
    assert "▪ 고소한 아메리카노" in texts
    assert "주소: 서울 마포구 달빛로 12, 1층" in texts and "전화: 02-123-4567" in texts
    assert steps[-1] == ("tags", ["달빛동카페", "아메리카노", "동네카페"])  # 가게 고정 태그가 앞
    # 사진이 한 장뿐이면 두 번째 사진 자리는 건너뛴다
    assert [v for k, v in render.naver_steps(draft.blog("naver"), 1, SHOP) if k == "photo"] == [0]


def test_instagram_caption_limits():
    cap = render.instagram_caption("오늘의 한 잔 ☕", ["아메리카노", "# 카페 추천!", "동네카페", "커피", "원두", "스콘"], SHOP)
    lines = cap.split("\n")
    assert lines[0] == "오늘의 한 잔 ☕"
    assert "📍 서울 마포구 달빛로 12, 1층" in cap and "⏰ 평일 08:00~21:00 / 주말 10:00~22:00" in cap
    tags = lines[-1].split()
    assert tags == ["#달빛동카페", "#아메리카노", "#카페추천", "#동네카페", "#커피"]  # 5개까지, 가게 고정 태그가 앞
    long = render.instagram_caption("가" * 5000, ["태그"], SHOP)
    assert len(long) <= render.IG_CAPTION_MAX and "#달빛동카페" in long and "…" in long
    noticed = render.instagram_caption("본문", [], dict(SHOP, ad_notice="#광고"))
    assert noticed.startswith("#광고\n\n본문")
