"""발행 전 검사(guard)와 글쓰기(writer). Claude 는 가짜 클라이언트로 대신한다."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import SHOP, good_draft
from promo.guard import allowed_numbers, check_draft, numbers_in
from promo.models import Block, Draft
from promo.photos import sync_media
from promo.topics import pick_subject
from promo.writer import SYSTEM, WriterError, build_request, season_of, write_draft

TODAY = date(2026, 11, 12)
ALL = ["instagram", "naver", "tistory"]


def check(draft: Draft, channels: list[str] = ALL, photo_count: int = 3, shop: dict | None = None, banned=None) -> list[str]:
    return check_draft(draft, shop or SHOP, channels, photo_count, TODAY, banned)


def with_text(text: str, channel: str = "naver") -> Draft:
    """통과하는 초안의 한 문단을 바꾼 것."""
    draft = good_draft()
    draft.blog(channel).blocks.append(Block(kind="text", text=text, photo=0))
    return draft


# ── 검사 ──────────────────────────────────────────────────────


def test_good_draft_passes():
    assert check(good_draft()) == []


def test_numbers_parsing():
    assert numbers_in("아메리카노 4,500원, 08:00부터 2대") == {"4500", "8", "0", "2"}
    allowed = allowed_numbers(SHOP, TODAY)
    assert {"4500", "3800", "8", "21", "9", "10", "22", "12", "5", "3", "2026", "11"} <= allowed
    assert "5000" not in allowed


@pytest.mark.parametrize(
    "text",
    [
        "아메리카노는 5,000원입니다.",       # 틀린 가격
        "20년 전통의 맛을 지켜 왔습니다.",    # 가게 정보에 없는 햇수
        "하루 100잔 한정으로 내립니다.",
        "밤 11시 30분까지 영업합니다.",       # 틀린 시간(30)
        "문의는 02-999-8888 로 주세요.",
        "좌석은 40석입니다.",
    ],
)
def test_invented_numbers_are_caught(text):
    problems = check(with_text(text))
    assert any("가게 정보에 없는 숫자" in p for p in problems), problems


@pytest.mark.parametrize(
    "text",
    [
        "아메리카노는 4,500원, 플레인 스콘은 3,800원입니다.",
        "평일은 아침 8시부터 밤 9시까지, 주말은 10시부터 22시까지 엽니다.",  # 21:00 → 밤 9시
        "달빛역 3번 출구에서 걸어서 5분이면 도착합니다. 가게 앞에 2대 주차할 수 있어요.",
        "전화는 02-123-4567 입니다.",
        "2026년 11월의 달빛카페 소식입니다.",   # 오늘 날짜
        "한 잔의 커피와 스콘 두 개로 여유를 즐겨 보세요.",  # 한글 숫자
    ],
)
def test_real_facts_pass(text):
    assert check(with_text(text)) == []


def test_promo_words_need_an_event():
    problems = check(with_text("지금 방문하시면 아메리카노를 할인해 드립니다."))
    assert any("'할인'" in p for p in problems)
    problems = check(with_text("스콘을 무료로 드리는 이벤트 중입니다."))
    assert any("'무료'" in p for p in problems) and any("'이벤트'" in p for p in problems)

    shop = dict(SHOP, events=[{"title": "개업 기념 이벤트", "detail": "스콘 구매 시 아메리카노 할인"}])
    assert check(with_text("개업 기념 이벤트로 아메리카노를 할인해 드립니다."), shop=shop) == []


def test_fake_review_voice_is_caught():
    for text in ["내돈내산 솔직후기 남겨요.", "주말에 다녀왔는데 정말 좋았어요."]:
        problems = check(with_text(text))
        assert any("손님 후기" in p for p in problems), text


def test_banned_words_default_and_custom():
    assert any("'1위'" in p for p in check(with_text("동네 카페 1위")))  # 숫자 검사와 별개로 표현도 걸린다
    assert any("'효능'" in p for p in check(with_text("커피의 효능을 느껴 보세요.")))
    assert any("'인생커피'" in p for p in check(with_text("인생커피를 만나 보세요."), banned=["인생커피"]))
    # 가게 정보에 있는 말이면 쓸 수 있다(업종에 따라 필요한 말일 수 있다)
    shop = dict(SHOP, one_line="피부 치료 전문")
    assert not any("'치료'" in p for p in check(with_text("피부 치료 전문입니다."), shop=shop))


def test_instagram_text_is_checked_too():
    draft = good_draft()
    draft.instagram_caption = "오픈 기념 50% 세일!"
    problems = check(draft)
    assert any("인스타그램 글에 가게 정보에 없는 숫자" in p and "50" in p for p in problems)
    assert any("'세일'" in p for p in problems)
    draft = good_draft()
    draft.instagram_caption = "고소한 한 잔 #아메리카노"
    assert any("본문에 # 이 있습니다" in p for p in check(draft))
    draft.instagram_caption = ""
    assert any("인스타그램 글이 비어" in p for p in check(draft))


def test_shape_problems():
    # 채널이 빠짐
    draft = good_draft(channels=("naver", "instagram"))
    assert any("티스토리 블로그 글이 없습니다" in p for p in check(draft))
    assert check(draft, channels=["instagram", "naver"]) == []  # 티스토리를 안 쓰면 문제 아님
    # 없는 사진 번호 / 같은 사진 두 번
    draft = good_draft(3)
    assert any("없는 사진 번호 3" in p for p in check(draft, photo_count=2))
    draft.blog("naver").blocks.append(Block(kind="photo", text="또", photo=1))
    assert any("같은 사진이 두 번" in p for p in check(draft))
    # 제목 / 본문 길이 / 본문의 #
    draft = good_draft()
    draft.blog("tistory").title = " "
    draft.blog("naver").title = "가" * 81
    draft.blog("naver").blocks = [Block(kind="text", text="짧은 글 #태그", photo=0)]
    problems = check(draft)
    assert any("티스토리 글의 제목이 비어" in p for p in problems)
    assert any("네이버 글의 제목이 너무 깁니다" in p for p in problems)
    assert any("네이버 글의 본문이 너무 짧습니다" in p for p in problems)
    assert any("네이버 글 본문에 # 이 있습니다" in p for p in problems)


def test_disabled_channels_are_not_checked():
    draft = good_draft(channels=("naver",))
    draft.instagram_caption = ""
    assert check(draft, channels=["naver"]) == []


# ── 글쓰기 ────────────────────────────────────────────────────


class FakeClaude:
    """client.beta.messages.parse(...) 를 흉내 낸다. 준비한 답을 차례로 돌려준다."""

    def __init__(self, replies: list[Any]):
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, Draft):
            return SimpleNamespace(
                parsed_output=reply, stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1000, output_tokens=500)
            )
        return reply


def prepare(cfg):
    photos, _ = sync_media(cfg.photos_dir, cfg.media_dir)
    subject = pick_subject(cfg.shop, [], TODAY, only="menu")
    return subject, photos[:2]


def test_request_contains_facts_photos_and_instructions(cfg):
    subject, photos = prepare(cfg)
    content = build_request(cfg, subject, photos, ["지난 글 제목"], TODAY, ALL)
    assert [c["type"] for c in content] == ["image", "image", "text"]
    assert content[0]["source"]["media_type"] == "image/jpeg" and len(content[0]["source"]["data"]) > 100
    text = content[-1]["text"]
    assert "[오늘] 2026-11-12 (목요일), 늦가을" in text
    assert "[이번 글 형식] 오늘의 추천 메뉴\n메뉴 하나를 '오늘의 추천'으로 권하는 글이다." in text
    assert "[이번 주제] 메뉴: 아메리카노" in text
    assert text.index("[이번 글 형식]") < text.index("[이번 주제]") < text.index("[가게 정보]")
    assert "본문 900자 안팎" in text
    assert "price: 4,500원" in text and "address: 서울 마포구 달빛로 12, 1층" in text
    assert f"1: {photos[0].label}" in text and f"2: {photos[1].label}" in text
    assert "- 지난 글 제목" in text
    assert "channel: naver" in text and "channel: tistory" in text and "인스타그램 글과 해시태그" in text
    assert "ad_notice" not in text and "events" not in text  # 빈 값은 보내지 않는다

    only_ig = build_request(cfg, subject, [], [], TODAY, ["instagram"])[-1]["text"]
    assert "이번 글에는 사진이 없습니다" in only_ig and "blogs 는 빈 목록" in only_ig


def test_request_changes_with_format(cfg):
    """형식마다 안내와 길이가 달라진다. 감성 글은 글감을 받고 짧게 쓴다."""
    photos, _ = sync_media(cfg.photos_dir, cfg.media_dir)
    feel = pick_subject(cfg.shop, [], TODAY, only_format="feel")
    text = build_request(cfg, feel, photos[:1], [], TODAY, ALL)[-1]["text"]
    assert "[이번 글 형식] 감성 한 줄" in text and "읽는 사람이 '내 얘기다' 하고 공감할 글이다." in text
    assert "[이번 주제] 글감: 바쁜 하루 사이의 짧은 쉼" in text
    assert "본문 540자 안팎" in text  # 900 × 0.6
    story = pick_subject(cfg.shop, [], TODAY, only_format="story")
    text = build_request(cfg, story, photos[:1], [], TODAY, ALL)[-1]["text"]
    assert "[이번 글 형식] 카페 이야기" in text and "매주 화요일 직접 볶는 원두" in text
    visit = pick_subject(cfg.shop, [], TODAY, only_format="visit")
    assert "[이번 글 형식] 방문 안내·소식" in build_request(cfg, visit, [], [], TODAY, ALL)[-1]["text"]
    assert "글 형식" in SYSTEM and "형식마다 말투와 짜임이 확실히 달라야" in SYSTEM


def test_season():
    assert season_of(date(2026, 1, 5)) == "겨울"
    assert season_of(date(2026, 4, 5)) == "봄"
    assert season_of(date(2026, 7, 5)) == "여름"
    assert season_of(date(2026, 10, 5)) == "가을"


def test_write_draft_passes_first_time(cfg):
    subject, photos = prepare(cfg)
    client = FakeClaude([good_draft(2)])
    result = write_draft(cfg, subject, photos, [], TODAY, ALL, client=client)
    assert result.attempts == 1 and result.usage == {"input_tokens": 1000, "output_tokens": 500}
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["system"] == SYSTEM
    assert call["output_format"] is Draft
    assert call["output_config"] == {"effort": "medium"}
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    assert "thinking" not in call and "temperature" not in call  # 이 모델은 둘 다 받지 않는다


def test_write_draft_asks_for_a_fix_then_succeeds(cfg):
    subject, photos = prepare(cfg)
    bad = good_draft(2)
    bad.blog("naver").blocks.append(Block(kind="text", text="아메리카노는 5,000원입니다.", photo=0))
    client = FakeClaude([bad, good_draft(2)])
    result = write_draft(cfg, subject, photos, [], TODAY, ALL, client=client)
    assert result.attempts == 2 and result.usage["output_tokens"] == 1000
    second = client.calls[1]["messages"]
    assert len(second) == 1 and second[0]["role"] == "user"  # 대화를 이어 붙이지 않고 새 요청 하나
    fix = second[0]["content"][-1]["text"]
    assert "가게 정보에 없는 숫자가 있습니다: 5000" in fix and "5,000원입니다" in fix
    assert second[0]["content"][0]["type"] == "image"  # 사진과 가게 정보도 다시 보낸다


def test_write_draft_gives_up_rather_than_publish_bad_text(cfg):
    subject, photos = prepare(cfg)
    bad = good_draft(2)
    bad.instagram_caption = "전 메뉴 50% 할인"
    client = FakeClaude([bad, bad, bad])
    with pytest.raises(WriterError, match="검사를 통과하지 못했습니다"):
        write_draft(cfg, subject, photos, [], TODAY, ALL, client=client)
    assert len(client.calls) == 3


def test_write_draft_handles_refusal_and_truncation(cfg):
    subject, photos = prepare(cfg)
    refusal = SimpleNamespace(parsed_output=None, stop_reason="refusal", usage=None)
    with pytest.raises(WriterError, match="거절"):
        write_draft(cfg, subject, photos, [], TODAY, ALL, client=FakeClaude([refusal]))
    cut = SimpleNamespace(parsed_output=None, stop_reason="max_tokens", usage=None)
    with pytest.raises(WriterError, match="끊겼습니다"):
        write_draft(cfg, subject, photos, [], TODAY, ALL, client=FakeClaude([cut]))


def test_write_draft_explains_api_errors(cfg):
    import anthropic
    import httpx2

    subject, photos = prepare(cfg)
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    auth = anthropic.AuthenticationError("bad key", response=httpx2.Response(401, request=req), body=None)
    with pytest.raises(WriterError, match="ANTHROPIC_API_KEY"):
        write_draft(cfg, subject, photos, [], TODAY, ALL, client=FakeClaude([auth]))
    with pytest.raises(WriterError, match="연결하지 못했습니다"):
        write_draft(cfg, subject, photos, [], TODAY, ALL, client=FakeClaude([anthropic.APIConnectionError(request=req)]))


def test_missing_api_key_is_explained(project):
    from promo.config import load_config
    from promo.writer import make_client

    with pytest.raises(WriterError, match="ANTHROPIC_API_KEY"):
        make_client(load_config(project, env={}))


def test_real_sdk_accepts_our_request_shape(cfg):
    """진짜 SDK 로 요청을 만들어 본다(보내지는 않는다). 인자 이름이 틀리면 여기서 걸린다."""
    import anthropic
    import httpx2

    seen: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        import json

        seen["body"] = json.loads(request.content)
        seen["beta"] = request.headers.get("anthropic-beta", "")
        draft = good_draft(2)
        return httpx2.Response(
            200,
            json={
                "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                "content": [{"type": "text", "text": draft.model_dump_json()}],
                "stop_reason": "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 20},
            },
        )

    client = anthropic.Anthropic(
        api_key="test", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    )
    subject, photos = prepare(cfg)
    result = write_draft(cfg, subject, photos, [], TODAY, ALL, client=client)
    assert result.draft.blog("naver").title
    body = seen["body"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "server-side-fallback-2026-07-01" in seen["beta"]
    schema = body["output_config"]["format"]["schema"]
    assert set(schema["properties"]) == {"blogs", "instagram_caption", "instagram_hashtags"}
