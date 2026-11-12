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
from promo.topics import pick_subject


def post_at(when: str, topic_id: str = "intro", key: str = "", photos: list[str] | None = None) -> Post:
    return Post(
        id=f"{when[:10]}-{topic_id}-{key}", created_at=when, slot=when[:16], topic_id=topic_id, topic_key=key,
        topic_title=topic_id, photos=photos or [], draft={}, channels={},
    )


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


# ── 주제 ──────────────────────────────────────────────────────


def test_topics_rotate_without_repeating():
    today = date(2026, 11, 12)
    posts: list[Post] = []
    seen: list[tuple[str, str]] = []
    for i in range(12):
        s = pick_subject(SHOP, posts, today)
        seen.append((s.topic.id, s.key))
        posts.append(post_at(f"2026-11-{i + 1:02d}T11:00:00", s.topic.id, s.key))
    ids = [t for t, _ in seen]
    # event 는 가게 정보에 이벤트가 없어서 안 나온다
    assert "event" not in ids
    # 처음 한 바퀴는 주제가 모두 다르다
    first_round = ids[:8]
    assert len(set(first_round)) == 8
    # 메뉴 글은 항목을 번갈아 다룬다
    menus = [k for t, k in seen if t == "menu"]
    assert menus[:2] == ["아메리카노", "플레인 스콘"]
    strengths = [k for t, k in seen if t == "strength"]
    assert strengths[:2] == ["매주 화요일 직접 볶는 원두", "매일 아침 굽는 스콘"]


def test_topics_skip_what_shop_lacks_and_expired_events():
    today = date(2026, 11, 12)
    shop = {"name": "가게", "category": "꽃집", "events": [
        {"title": "지난 행사", "until": "2026-10-31"},
        {"title": "연말 행사", "until": "2026-12-31"},
    ]}
    posts: list[Post] = []
    seen = []
    for i in range(6):
        s = pick_subject(shop, posts, today)
        seen.append((s.topic.id, s.key))
        posts.append(post_at(f"2026-11-{i + 1:02d}T11:00:00", s.topic.id, s.key))
    ids = {t for t, _ in seen}
    assert ids == {"intro", "mood", "event", "season"}  # 메뉴·주소·영업시간·이야기가 없으니 그 주제는 없다
    assert ("event", "연말 행사") in seen and ("event", "지난 행사") not in seen


def test_topics_only_off_and_custom():
    today = date(2026, 11, 12)
    assert pick_subject(SHOP, [], today, only="directions").topic.id == "directions"
    with pytest.raises(ValueError):
        pick_subject(SHOP, [], today, only="nope")
    s = pick_subject(SHOP, [], today, topics_off=["intro"])
    assert s.topic.id == "menu"
    custom = [{"id": "gift", "title": "선물 포장", "brief": "포장을 소개", "photo_tags": ["포장"]}]
    assert pick_subject(SHOP, [], today, cfg_topics=custom, only="gift").title == "선물 포장"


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
    # 스콘 사진이 없다 → 아메리카노 사진은 빼고, 메뉴 태그가 맞는 진열대만
    picked = pick_photos(photos, ["메뉴"], "플레인 스콘", {}, 3, other_keys=["아메리카노", "플레인 스콘"])
    assert [p.source for p in picked] == ["메뉴/진열대.jpg"]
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
