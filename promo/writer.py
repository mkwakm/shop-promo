"""Claude 로 글 초안을 쓴다.

한 번의 요청으로 네이버·티스토리·인스타그램 글을 함께 받는다(같은 주제를 채널마다 다르게 쓰도록).
받은 초안은 guard.check_draft 로 검사하고, 걸리면 무엇이 문제인지 알려 주고 고쳐 쓰게 한다.
"""
from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from PIL import Image

from .config import BLOG_CHANNELS, Config, shop_facts_yaml
from .guard import check_draft
from .models import Draft
from .photos import Photo
from .topics import Subject

MAX_TOKENS = 16000
MAX_FIXES = 2  # 검사에 걸렸을 때 고쳐 쓰게 하는 횟수
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]

SYSTEM = """\
당신은 한 가게의 블로그와 인스타그램에 올릴 글을 가게 입장에서 쓰는 작가입니다.
쓴 글은 사람이 확인하지 않고 그대로 가게 이름으로 발행됩니다. 그래서 발행 전에 프로그램이 글을 검사하고, \
아래 기준에 어긋난 글은 올리지 않습니다.

화자
- 글쓴이는 가게(사장님·직원)입니다. "저희 가게", "저희"처럼 가게 입장에서 씁니다.
- 손님이 다녀와서 쓴 후기처럼 쓰지 않습니다(다녀왔어요, 내돈내산, 솔직후기 등). 가게가 쓴 글이 후기처럼 \
보이면 소비자를 속이는 광고가 됩니다.

사실
- 사실은 [가게 정보]에 적힌 것만 씁니다. 적혀 있지 않은 것은 지어내지 않습니다.
- 숫자(가격, 시간, 전화번호, 기간, 수량, 거리, 햇수)는 가게 정보에 적힌 것만, 적힌 표기 그대로 씁니다. \
가게 정보에 없는 숫자는 아라비아 숫자로 쓰지 않습니다. 개수를 말할 때는 "한 잔", "두 분"처럼 한글로 씁니다.
- 할인·이벤트·무료·증정·쿠폰은 가게 정보의 events 에 있을 때만 말합니다.
- 메뉴의 맛·재료·만드는 방법은 적힌 범위 안에서만 구체적으로 쓰고, 모르는 부분은 일반적인 말로 둡니다.
- 오늘 날씨처럼 확인할 수 없는 일을 단정하지 않습니다. 계절 이야기는 괜찮습니다.
- "최고", "1위", "유일", "100%"처럼 근거가 있어야 쓸 수 있는 말과 건강 효능을 내세우는 말은 쓰지 않습니다.
- 주소·영업시간·전화번호·오시는 길은 프로그램이 글 끝에 따로 붙입니다. 주제가 그것일 때가 아니면 \
본문에서 다시 늘어놓지 않아도 됩니다.

사진
- 함께 받은 사진이 이 글에 실립니다. 사진에 실제로 보이는 것을 글에서 자연스럽게 짚어 줍니다.
- 사진에 없는 것을 있는 것처럼 쓰지 않습니다. 사진 이름과 보이는 것이 주제와 다르면 다른 것인 척하지 않습니다.

채널
- 네이버 블로그(channel: naver): 휴대폰으로 읽는 사람이 많습니다. 문단은 두세 문장으로 짧게, 말투는 친근하게. \
제목에는 동네 이름·업종처럼 사람들이 검색할 말을 자연스럽게 넣습니다.
- 티스토리(channel: tistory): 같은 주제지만 네이버 글과 제목·도입·구성·문장을 다르게 씁니다. 두 글이 \
베낀 것처럼 비슷하면 검색에서 한쪽이 묻힙니다. 소제목으로 내용을 정리하는 차분한 정보 글로 씁니다.
- 인스타그램: 첫 줄은 눈길이 가는 한 문장, 전체는 세 줄에서 여섯 줄. 이모지는 과하지 않게.

글 형식
- 글마다 [이번 글 형식]이 주어집니다(추천 메뉴, 감성 글, 가게 이야기, 방문 안내 등이 번갈아 나옵니다). \
보는 사람이 지루하지 않게 형식마다 말투와 짜임이 확실히 달라야 합니다. 형식 안내가 위의 채널 안내와 \
다르면(예: 인스타그램 글의 길이) 형식 안내를 따릅니다. 사실에 관한 기준은 어떤 형식에서도 그대로입니다.

형식
- 블로그 글은 blocks 배열입니다. heading 은 소제목, text 는 문단 하나, photo 는 사진 한 장(photo 에 사진 \
번호, text 에 그 사진을 한 줄로 설명하는 글)입니다. heading·text 의 photo 는 0 입니다.
- 받은 사진은 블로그 글마다 모두 한 번씩, 글 흐름에 맞는 자리에 넣습니다.
- 본문과 인스타그램 글에는 # 을 쓰지 않습니다. 태그는 tags / instagram_hashtags 에 # 없이, 띄어쓰기 없이 넣습니다.
- 마크다운 기호(**, ##, - 목록)는 쓰지 않습니다. 그대로 글자로 보입니다.
- 쓰지 않는 채널이 있으면: 블로그는 blogs 에서 빼고, 인스타그램은 instagram_caption 을 빈 글로, \
instagram_hashtags 를 빈 목록으로 둡니다.
"""


class WriterError(Exception):
    pass


@dataclass
class WriteResult:
    draft: Draft
    attempts: int
    usage: dict[str, int]


def season_of(today: date) -> str:
    m, d = today.month, today.day
    if m in (3, 4, 5):
        return "봄" if not (m == 3 and d < 10) else "늦겨울에서 봄으로 넘어가는 때"
    if m in (6, 7, 8):
        return "여름"
    if m in (9, 10, 11):
        if m == 9 and d < 15:
            return "늦여름에서 가을로 넘어가는 때"
        return "늦가을" if m == 11 else "가을"
    return "겨울"


def image_block(path: Path, max_side: int = 1024) -> dict[str, Any]:
    """사진을 줄여서 보낸다(원본 크기로 보내면 토큰만 많이 든다)."""
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
    data = base64.standard_b64encode(buf.getvalue()).decode("ascii")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}


def build_request(
    cfg: Config,
    subject: Subject,
    photos: list[Photo],
    recent: list[str],
    today: date,
    channels: list[str],
) -> list[dict[str, Any]]:
    """첫 요청의 내용(글 + 사진)."""
    blogs = [c for c in channels if c in BLOG_CHANNELS]
    fmt = subject.format
    length = int(cfg.writer.get("blog_length", 900) * (fmt.length if fmt else 1.0))
    lines: list[str] = []
    lines.append(f"[오늘] {today.isoformat()} ({WEEKDAYS[today.weekday()]}요일), {season_of(today)}")
    lines.append("")
    if fmt is not None and fmt.style:
        # 글 형식은 글마다 돌아간다. 같은 가게 이야기라도 형식이 다르면 다른 글이 되어야 한다.
        lines.append(f"[이번 글 형식] {fmt.title}")
        lines.append(fmt.style)
        lines.append("")
    lines.append(f"[이번 주제] {subject.title}")
    lines.append(subject.topic.brief)
    if subject.item is not None:
        lines.append("이번에 다룰 항목:")
        lines.append(shop_facts_yaml({"항목": subject.item}))
    lines.append("")
    lines.append("[가게 정보]")
    lines.append(shop_facts_yaml(cfg.shop))
    lines.append("")
    if photos:
        lines.append("[사진] 번호 순서대로 첨부했습니다. 이름은 가게에서 붙인 것입니다.")
        for i, p in enumerate(photos, 1):
            lines.append(f"{i}: {p.label}")
    else:
        lines.append("[사진] 이번 글에는 사진이 없습니다. photo 블록을 쓰지 마세요.")
    lines.append("")
    if recent:
        lines.append("[최근에 올린 글 제목] 제목과 도입이 이것들과 겹치지 않게 써 주세요.")
        lines += [f"- {t}" for t in recent]
        lines.append("")
    lines.append("[쓸 것]")
    for b in blogs:
        name = "네이버 블로그" if b == "naver" else "티스토리"
        lines.append(f"- {name} 글 (channel: {b}): 본문 {length}자 안팎, 태그 5~10개")
    if "instagram" in channels:
        lines.append("- 인스타그램 글과 해시태그 3~5개")
    else:
        lines.append("- 인스타그램은 쓰지 않습니다(빈 값으로).")
    if not blogs:
        lines.append("- 블로그 글은 쓰지 않습니다(blogs 는 빈 목록).")

    content: list[dict[str, Any]] = []
    for p in photos:
        content.append(image_block(cfg.media_dir / p.file))
    content.append({"type": "text", "text": "\n".join(lines)})
    return content


def _call(client: Any, cfg: Config, messages: list[dict[str, Any]]) -> Any:
    return client.beta.messages.parse(
        model=str(cfg.writer.get("model", "claude-opus-5-5")),
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=messages,
        output_format=Draft,
        output_config={"effort": str(cfg.writer.get("effort", "medium"))},
        # 모델이 요청을 거절하면 다른 모델로 한 번 더 시도한다(서버가 알아서)
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )


def make_client(cfg: Config) -> Any:
    import anthropic

    key = cfg.env.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise WriterError(
            "ANTHROPIC_API_KEY 가 없습니다. .env 에 Claude API 키를 적어 주세요 "
            "(발급: https://console.anthropic.com → API keys)."
        )
    return anthropic.Anthropic(api_key=key)


def write_draft(
    cfg: Config,
    subject: Subject,
    photos: list[Photo],
    recent: list[str],
    today: date,
    channels: list[str],
    client: Any = None,
) -> WriteResult:
    """초안을 받아 검사까지 통과한 것만 돌려준다. 끝내 통과 못 하면 WriterError."""
    import anthropic

    client = client or make_client(cfg)
    request = build_request(cfg, subject, photos, recent, today, channels)
    messages: list[dict[str, Any]] = [{"role": "user", "content": request}]
    usage = {"input_tokens": 0, "output_tokens": 0}
    problems: list[str] = []

    for attempt in range(1, MAX_FIXES + 2):
        try:
            response = _call(client, cfg, messages)
        except anthropic.AuthenticationError as e:
            raise WriterError("Claude API 키가 맞지 않습니다. .env 의 ANTHROPIC_API_KEY 를 확인해 주세요.") from e
        except anthropic.PermissionDeniedError as e:
            raise WriterError(f"Claude API 키에 권한이 없습니다: {e.message}") from e
        except anthropic.NotFoundError as e:
            raise WriterError(
                f"모델 '{cfg.writer.get('model')}' 을 찾지 못했습니다. shop.yaml 의 writer.model 을 확인해 주세요."
            ) from e
        except anthropic.RateLimitError as e:
            raise WriterError("Claude API 사용량 한도에 걸렸습니다. 잠시 뒤 다시 시도합니다.") from e
        except anthropic.BadRequestError as e:
            raise WriterError(f"Claude API 요청이 거절됐습니다: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise WriterError(f"Claude API 오류({e.status_code}): {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise WriterError("Claude API 에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from e

        u = getattr(response, "usage", None)
        if u is not None:
            usage["input_tokens"] += int(getattr(u, "input_tokens", 0) or 0)
            usage["output_tokens"] += int(getattr(u, "output_tokens", 0) or 0)

        stop = getattr(response, "stop_reason", None)
        if stop == "refusal":
            raise WriterError("AI 가 이 글을 쓰기를 거절했습니다. 가게 정보에 문제가 될 내용이 없는지 확인해 주세요.")
        if stop == "max_tokens":
            raise WriterError("글이 너무 길어져 중간에 끊겼습니다. writer.blog_length 를 줄여 보세요.")
        draft = getattr(response, "parsed_output", None)
        if draft is None:
            raise WriterError("AI 의 답을 읽지 못했습니다(형식이 맞지 않음).")

        problems = check_draft(
            draft, cfg.shop, channels, len(photos), today, cfg.writer.get("banned_words") or []
        )
        if not problems:
            return WriteResult(draft=draft, attempts=attempt, usage=usage)

        # 무엇이 걸렸는지 알려 주고 고쳐 쓰게 한다. 대화를 이어 붙이지 않고 새 요청 하나로 보낸다
        # (앞 답의 생각 블록을 그대로 되돌려 보내야 하는 규칙을 신경 쓸 일이 없다).
        fix = (
            "\n\n[앞서 쓴 초안]\n"
            + draft.model_dump_json()
            + "\n\n[발행 전 검사에서 나온 문제]\n"
            + "\n".join(f"- {p}" for p in problems)
            + "\n\n위 초안에서 문제가 된 부분을 고쳐 전체를 다시 써 주세요. 나머지는 그대로 두어도 됩니다."
        )
        messages = [{"role": "user", "content": request + [{"type": "text", "text": fix}]}]

    raise WriterError("AI 가 쓴 글이 발행 전 검사를 통과하지 못했습니다:\n" + "\n".join(f"- {p}" for p in problems))
