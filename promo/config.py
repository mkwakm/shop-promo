"""shop.yaml(가게 정보·설정)과 .env(비밀 값)를 읽는다.

비밀 값(API 키, 토큰, 메일 비밀번호)은 .env 에만 둔다. shop.yaml 은 저장소에 올라간다.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_ALIASES = {
    "월": "mon", "화": "tue", "수": "wed", "목": "thu", "금": "fri", "토": "sat", "일": "sun",
    "monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu",
    "friday": "fri", "saturday": "sat", "sunday": "sun",
}
BLOG_CHANNELS = ["naver", "tistory"]
ALL_CHANNELS = ["instagram", "naver", "tistory"]


class ConfigError(Exception):
    """설정이 잘못됐을 때. 메시지는 사용자가 그대로 읽는다."""


@dataclass
class Schedule:
    days: list[str]
    hour: int
    minute: int
    catch_up_days: int = 2


@dataclass
class Config:
    root: Path
    shop: dict[str, Any]
    schedule: Schedule
    channels: dict[str, dict[str, Any]]
    writer: dict[str, Any]
    photos: dict[str, Any]
    git: dict[str, Any]
    notify: dict[str, Any]
    browser: dict[str, Any]
    topics: list[dict[str, Any]] = field(default_factory=list)
    topics_off: list[str] = field(default_factory=list)
    formats: list[Any] = field(default_factory=list)  # 돌릴 글 형식과 순서(비면 기본 4가지)
    feel_themes: list[str] = field(default_factory=list)  # 감성 글의 글감(비면 기본 목록)
    env: dict[str, str] = field(default_factory=dict)

    # ── 경로 ──────────────────────────────────────────────
    @property
    def photos_dir(self) -> Path:
        return self.root / "photos"

    @property
    def media_dir(self) -> Path:
        return self.root / "media"

    @property
    def posts_dir(self) -> Path:
        return self.root / "data" / "posts"

    @property
    def profile_dir(self) -> Path:
        return self.root / ".browser"

    @property
    def tokens_dir(self) -> Path:
        return self.root / ".tokens"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def output_dir(self) -> Path:
        return self.root / "output"

    # ── 채널 ──────────────────────────────────────────────
    def enabled(self, channel: str) -> bool:
        return bool(self.channels.get(channel, {}).get("enabled"))

    def enabled_channels(self) -> list[str]:
        return [c for c in ALL_CHANNELS if self.enabled(c)]

    def enabled_blogs(self) -> list[str]:
        return [c for c in BLOG_CHANNELS if self.enabled(c)]

    def manual(self, channel: str) -> bool:
        """반자동: 글과 사진을 메일로 보내고 사람이 앱에서 발행한다(PC·브라우저가 필요 없다)."""
        return self.enabled(channel) and self.channels[channel].get("mode") == "manual"

    def browser_channels(self) -> list[str]:
        """내 PC 의 브라우저로 올리는 채널."""
        return [c for c in BLOG_CHANNELS if self.enabled(c) and not self.manual(c)]


def _dict(value: Any, where: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"shop.yaml 의 '{where}' 는 항목: 값 형태여야 합니다.")
    return value


def _parse_schedule(raw: dict) -> Schedule:
    days_raw = raw.get("days") or ["mon", "wed", "fri"]
    if isinstance(days_raw, str):
        days_raw = [d for d in re.split(r"[,\s]+", days_raw) if d]
    days: list[str] = []
    for d in days_raw:
        key = str(d).strip().lower()
        key = DAY_ALIASES.get(key, key)
        if key not in DAYS:
            raise ConfigError(
                f"schedule.days 의 '{d}' 를 요일로 읽을 수 없습니다. mon~sun 또는 월~일 로 적어 주세요."
            )
        if key not in days:
            days.append(key)
    if not days:
        raise ConfigError("schedule.days 에 요일이 하나도 없습니다.")

    time_raw = str(raw.get("time", "11:00")).strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", time_raw)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ConfigError(f"schedule.time '{time_raw}' 는 \"11:00\" 같은 모양이어야 합니다.")
    catch_up = int(raw.get("catch_up_days", 2))
    return Schedule(days=days, hour=int(m.group(1)), minute=int(m.group(2)), catch_up_days=max(0, catch_up))


def load_config(root: Path | None = None, *, env: dict[str, str] | None = None) -> Config:
    """shop.yaml 과 .env 를 읽어 Config 를 만든다. 잘못된 곳은 ConfigError 로 알려 준다."""
    root = Path(root) if root else ROOT
    path = root / "shop.yaml"
    if not path.exists():
        raise ConfigError(f"{path} 가 없습니다. 가게 정보를 적은 shop.yaml 이 필요합니다.")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"shop.yaml 을 읽지 못했습니다(들여쓰기·따옴표를 확인해 주세요): {e}") from e
    if not isinstance(raw, dict):
        raise ConfigError("shop.yaml 맨 위에는 shop:, schedule: 같은 항목이 와야 합니다.")

    shop = _dict(raw.get("shop"), "shop")
    if not str(shop.get("name") or "").strip():
        raise ConfigError("shop.yaml 의 shop.name(가게 이름)을 적어 주세요.")
    if not str(shop.get("category") or "").strip():
        raise ConfigError("shop.yaml 의 shop.category(업종, 예: 카페)를 적어 주세요.")

    channels_raw = _dict(raw.get("channels"), "channels")
    channels: dict[str, dict[str, Any]] = {}
    for name in ALL_CHANNELS:
        ch = dict(_dict(channels_raw.get(name), f"channels.{name}"))
        ch.setdefault("enabled", False)
        mode = str(ch.get("mode", "publish"))
        allowed = ("publish", "draft", "manual") if name in BLOG_CHANNELS else ("publish",)
        if mode not in allowed:
            raise ConfigError(f"channels.{name}.mode 는 {' 또는 '.join(allowed)} 여야 합니다(지금: {mode}).")
        ch["mode"] = mode
        channels[name] = ch
    # 반자동(manual)은 브라우저로 들어가지 않으니 블로그 주소가 없어도 된다
    if channels["naver"]["enabled"] and channels["naver"]["mode"] != "manual" and not str(channels["naver"].get("blog_id") or "").strip():
        raise ConfigError(
            "channels.naver.blog_id 가 비어 있습니다. 블로그 주소 blog.naver.com/○○○ 의 ○○○ 를 적어 주세요."
        )
    if channels["tistory"]["enabled"] and channels["tistory"]["mode"] != "manual" and not str(channels["tistory"].get("blog") or "").strip():
        raise ConfigError(
            "channels.tistory.blog 가 비어 있습니다. 블로그 주소 ○○○.tistory.com 의 ○○○ 를 적어 주세요."
        )

    # source: stock = 미리 써 둔 글(drafts/)을 꺼내 올린다, 0원 / api = 그때그때 Claude API 로 쓴다(유료)
    writer = {"source": "stock", "model": "claude-opus-5-5", "effort": "medium", "blog_length": 900, "banned_words": []}
    writer.update(_dict(raw.get("writer"), "writer"))
    if writer["source"] not in ("stock", "api"):
        raise ConfigError(f"writer.source 는 stock 또는 api 여야 합니다(지금: {writer['source']}).")

    photos = {"per_post": 3}
    photos.update(_dict(raw.get("photos"), "photos"))
    photos["per_post"] = max(0, min(10, int(photos["per_post"])))

    git = {"sync": True, "image_base_url": ""}
    git.update(_dict(raw.get("git"), "git"))

    notify = {"on_success": False}
    notify.update(_dict(raw.get("notify"), "notify"))

    browser = {"channel": "chrome", "headless": False}
    browser.update(_dict(raw.get("browser"), "browser"))

    topics = raw.get("topics") or []
    if not isinstance(topics, list):
        raise ConfigError("shop.yaml 의 topics 는 목록(- 로 시작)이어야 합니다.")

    formats = raw.get("formats") or []
    if not isinstance(formats, list):
        raise ConfigError("shop.yaml 의 formats 는 목록이어야 합니다. 예: [pick, feel, story, visit]")
    try:
        from .topics import resolve_formats

        resolve_formats(formats, topics)
    except ValueError as e:
        raise ConfigError(f"shop.yaml 의 {e}") from e
    feel_themes = raw.get("feel_themes") or []
    if not isinstance(feel_themes, list):
        raise ConfigError("shop.yaml 의 feel_themes 는 목록(- 로 시작)이어야 합니다.")

    if env is None:
        env = {k: v for k, v in dotenv_values(root / ".env").items() if v is not None}
        for key, value in os.environ.items():
            env.setdefault(key, value)

    return Config(
        root=root,
        shop=shop,
        schedule=_parse_schedule(_dict(raw.get("schedule"), "schedule")),
        channels=channels,
        writer=writer,
        photos=photos,
        git=git,
        notify=notify,
        browser=browser,
        topics=topics,
        topics_off=[str(t) for t in (raw.get("topics_off") or [])],
        formats=formats,
        feel_themes=[str(t).strip() for t in feel_themes if str(t).strip()],
        env=env,
    )


def shop_facts_yaml(shop: dict[str, Any]) -> str:
    """가게 정보를 글쓴이(AI)에게 보여 줄 글로. 빈 값은 뺀다(빈 칸을 채워 넣으려 들지 않게)."""

    def prune(v: Any) -> Any:
        if isinstance(v, dict):
            out = {k: prune(x) for k, x in v.items()}
            return {k: x for k, x in out.items() if x not in (None, "", [], {})}
        if isinstance(v, list):
            out_list = [prune(x) for x in v]
            return [x for x in out_list if x not in (None, "", [], {})]
        return v

    return yaml.safe_dump(prune(shop), allow_unicode=True, sort_keys=False, width=1000).strip()


def shop_strings(shop: Any) -> list[str]:
    """가게 정보에 들어 있는 모든 글자·숫자 값(사실 검사에 쓴다)."""
    out: list[str] = []
    if isinstance(shop, dict):
        for v in shop.values():
            out.extend(shop_strings(v))
    elif isinstance(shop, list):
        for v in shop:
            out.extend(shop_strings(v))
    elif shop is not None and shop != "":
        out.append(str(shop))
    return out
