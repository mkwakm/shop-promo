"""한 번의 실행: 올릴 때가 됐는지 보고 → 글을 쓰고 → 채널마다 올리고 → 기록한다.

같은 글이 두 번 올라가지 않게 하는 규칙
- 채널에 올리기 **직전에** 그 채널을 'attempting'(올리는 중)으로 적어 저장한다.
- 올리다가 프로그램이 죽거나, 발행 버튼을 누른 뒤 결과를 확인하지 못하면 'attempting' 으로 남는다.
  이 상태는 "올라갔는지 모른다"는 뜻이라 **자동으로 다시 올리지 않고** 사람에게 알린다.
- 분명히 안 올라간 실패('failed')만 다음 실행 때 다시 시도한다(글 하나에 채널당 3번까지).
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from . import gitsync, notify, render, stock
from .channels import PublishError, PublishResult
from .config import ALL_CHANNELS, Config
from .models import ChannelResult, Post
from .photos import Photo, pick_photos, sync_media
from .schedule import due_slot, next_slot
from .store import load_posts, new_post_id, photo_use_counts, recent_titles, save_post
from .topics import pick_subject, subjects_for
from .writer import WriteResult, WriterError, write_draft

NAMES = {"instagram": "인스타그램", "naver": "네이버 블로그", "tistory": "티스토리"}
MARK = {"published": "✅", "drafted": "📝", "failed": "❌", "attempting": "❓", "skipped": "➖", "pending": "…", "sent": "📨"}
LOCK_STALE = 45 * 60  # 초


@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    post: Post | None = None
    ok: bool = True  # 사람이 봐야 할 문제가 없으면 True
    acted: bool = False  # 무언가 올리려고 했으면 True
    notice: bool = False  # 잘 됐어도 알릴 일이 있으면 True(글 창고가 바닥나 감)
    stock_path: Path | None = None  # 이번에 글 창고에서 꺼낸 파일

    def say(self, line: str) -> None:
        self.lines.append(line)

    def text(self) -> str:
        return "\n".join(self.lines)


class Deps:
    """밖으로 나가는 일들. 테스트에서는 가짜로 바꿔 끼운다."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._browser: Any = None
        self._context: Any = None

    # ── 글쓰기 ──
    def write(self, subject: Any, photos: list[Photo], recent: list[str], today: Any, channels: list[str]) -> WriteResult:
        return write_draft(self.cfg, subject, photos, recent, today, channels)

    # ── git ──
    def git_pull(self) -> str:
        return gitsync.pull(self.cfg.root) if self.cfg.git.get("sync") else ""

    def git_push(self, message: str, paths: list[str] | None = None) -> str:
        return gitsync.push(self.cfg.root, message, paths) if self.cfg.git.get("sync") else ""

    def media_base(self) -> str:
        return gitsync.public_media_base(self.cfg.root, str(self.cfg.git.get("image_base_url") or ""))

    def check_url(self, url: str) -> str:
        from .channels.instagram import check_image_url

        return check_image_url(url)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    # ── 발행 ──
    def publish_instagram(self, urls: list[str], caption: str) -> PublishResult:
        from .channels.instagram import Instagram

        ig = Instagram(self.cfg.env.get("INSTAGRAM_ACCESS_TOKEN", ""), self.cfg.tokens_dir)
        return ig.publish(urls, caption)

    def _page(self) -> Any:
        """네이버·티스토리가 같은 브라우저 창을 쓴다."""
        if self._context is None:
            from .channels.browser import Browser

            self._browser = Browser(self.cfg)
            self._context = self._browser.__enter__()
        return self._context.new_page()

    def _guarded(self, name: str, fn: Callable[[Any], PublishResult]) -> PublishResult:
        from .channels.browser import dump_debug

        page = self._page()
        try:
            return fn(page)
        except PublishError as e:
            shot = dump_debug(page, self.cfg, name)
            if shot and not e.need_login:
                raise PublishError(
                    f"{e} (그때 화면: {shot})", sent_maybe=e.sent_maybe, need_login=e.need_login
                ) from e
            raise
        except Exception as e:
            # 발행 버튼을 누르기 전에 난 오류다(누른 뒤의 오류는 발행 함수가 sent_maybe 로 바꿔 던진다)
            shot = dump_debug(page, self.cfg, name)
            first = str(e).splitlines()[0][:200] if str(e) else e.__class__.__name__
            raise PublishError(f"화면을 다루다 멈췄습니다: {first} (그때 화면: {shot})") from e
        finally:
            try:
                page.close()
            except Exception:
                pass

    def publish_naver(self, title: str, steps: list[tuple[str, Any]], photo_paths: list[Path]) -> PublishResult:
        from .channels import naver

        ch = self.cfg.channels["naver"]
        return self._guarded(
            "naver",
            lambda page: naver.publish(
                page,
                blog_id=str(ch["blog_id"]),
                title=title,
                steps=steps,
                photo_paths=photo_paths,
                mode=ch["mode"],
                category=str(ch.get("category") or ""),
            ),
        )

    def publish_tistory(self, title: str, html: str, tags: list[str]) -> PublishResult:
        from .channels import tistory

        ch = self.cfg.channels["tistory"]
        return self._guarded(
            "tistory",
            lambda page: tistory.publish(
                page,
                blog=str(ch["blog"]),
                title=title,
                html=html,
                tags=tags,
                mode=ch["mode"],
                category=str(ch.get("category") or ""),
            ),
        )

    def send_kit(self, subject: str, body: str, photos: list[Path]) -> str:
        """반자동 글을 메일로. 문제가 있으면 이유를 돌려준다."""
        return notify.send(self.cfg, subject, body, photos, required=True)

    def close(self) -> None:
        if self._browser is not None:
            try:
                self._browser.__exit__(None, None, None)
            finally:
                self._browser = self._context = None


# ── 한 번에 하나만 ───────────────────────────────────────────


def acquire_lock(root: Path) -> bool:
    """예약 실행과 손으로 돌린 실행이 겹치면 같은 글이 두 번 올라갈 수 있다."""
    lock = root / ".run.lock"
    try:
        if lock.exists() and time.time() - lock.stat().st_mtime < LOCK_STALE:
            return False
        lock.write_text(str(os.getpid()), encoding="utf-8")
        return True
    except OSError:
        return True  # 잠금 파일을 못 써도 실행은 한다


def release_lock(root: Path) -> None:
    try:
        (root / ".run.lock").unlink()
    except OSError:
        pass


# ── 새 글 만들기 ─────────────────────────────────────────────


def _other_keys(cfg: Config, subject: Any, now: datetime) -> list[str]:
    """이번 글이 다루지 않는 메뉴들의 이름. 그 메뉴의 사진은 이 글에 싣지 않는다.

    메뉴를 다루지 않는 글(감성 글, 가게 이야기 등)에는 어느 메뉴 사진이든 실어도 된다.
    """
    if subject.topic.per != "menu":
        return []
    return [s.key for s in subjects_for(subject.topic, cfg.shop, now.date())]


def create_post(
    cfg: Config,
    deps: Deps,
    posts: list[Post],
    photos: list[Photo],
    now: datetime,
    slot: datetime,
    channels: list[str],
    topic: str | None,
    report: Report,
    fmt: str | None = None,
) -> tuple[Post, list[Photo]]:
    subject = pick_subject(
        cfg.shop, posts, now.date(), cfg.topics, cfg.topics_off,
        only=topic, cfg_formats=cfg.formats, only_format=fmt, themes=cfg.feel_themes,
    )
    if str(cfg.writer.get("source", "stock")) == "stock":
        # 미리 써 둔 글을 꺼낸다(API 사용료 0원). 로테이션이 고른 것과 가장 가까운 글을 쓴다.
        entry, notes = stock.take(cfg, subject, photos, channels, now.date())
        for note in notes:
            report.say(f"⚠ {note}")
        if entry is None:
            raise WriterError(
                "글 창고(drafts/)에 올릴 글이 없습니다. Claude Code 에서 \"글 창고 채워 줘\"라고 요청해 주세요."
            )
        subject = stock.to_subject(cfg, entry)
        by_file = {p.file: p for p in photos}
        chosen = [by_file[name] for name in entry.photos]
        draft = entry.draft
        report.stock_path = entry.path
        report.say(f"형식: {subject.format.title} / 주제: {subject.title} / 사진 {len(chosen)}장 (글 창고: {entry.path.name})")
    else:
        chosen = pick_photos(
            photos,
            subject.topic.photo_tags,
            subject.photo_key,
            photo_use_counts(posts),
            int(cfg.photos["per_post"]),
            other_keys=_other_keys(cfg, subject, now),
        )
        report.say(f"형식: {subject.format.title if subject.format else '-'} / 주제: {subject.title} / 사진 {len(chosen)}장")
        result = deps.write(subject, chosen, recent_titles(posts), now.date(), channels)
        report.say(
            f"글 작성 완료(시도 {result.attempts}번, 입력 {result.usage.get('input_tokens', 0):,} · "
            f"출력 {result.usage.get('output_tokens', 0):,} 토큰)"
        )
        draft = result.draft
    post = Post(
        id=new_post_id(cfg.posts_dir, now, subject.topic.id),
        created_at=now.isoformat(timespec="seconds"),
        slot=slot.isoformat(timespec="minutes"),
        topic_id=subject.topic.id,
        topic_key=subject.key,
        topic_title=subject.label,
        photos=[p.file for p in chosen],
        draft=draft.model_dump(),
        channels={c: ChannelResult() for c in channels},
        format_id=subject.format.id if subject.format else "",
    )
    return post, chosen


# ── 올리기 ───────────────────────────────────────────────────


def _photo_urls(cfg: Config, deps: Deps, post: Post, report: Report) -> tuple[list[str], str]:
    """사진의 공개 주소와, 열리지 않으면 그 이유."""
    if not post.photos:
        return [], ""
    base = deps.media_base()
    if not base:
        return [], (
            "사진의 공개 주소를 알 수 없습니다. 이 폴더를 GitHub 저장소(공개)에 올리거나 "
            "shop.yaml 의 git.image_base_url 을 적어 주세요."
        )
    urls = [base + name for name in post.photos]
    problem = ""
    for attempt in range(6):  # 방금 올린 사진이 주소에 뜨기까지 잠깐 걸린다
        problem = next((p for p in (deps.check_url(u) for u in urls) if p), "")
        if not problem:
            return urls, ""
        if attempt < 5:
            deps.sleep(10)
    return urls, problem


def publish_post(cfg: Config, deps: Deps, post: Post, todo: list[str], now: datetime, report: Report) -> None:
    draft = post.get_draft()
    photo_paths = [cfg.media_dir / name for name in post.photos]
    photo_paths = [p for p in photo_paths if p.exists()]

    urls: list[str] = []
    url_problem = ""
    manual = [c for c in todo if cfg.manual(c)]
    todo = [c for c in todo if c not in manual]
    if manual:
        send_manual(cfg, deps, post, manual, photo_paths, now, report)

    if post.photos and ("instagram" in todo or "tistory" in todo):
        # 사진만 먼저 올린다. 기록(data/)은 다 올린 뒤에 — 올리는 도중의 기록을 다른 PC 가 받아 가면
        # 그 PC 도 같은 글을 올리려 들 수 있다.
        warn = deps.git_push(f"사진 추가: {post.id}", ["media"])
        if warn:
            report.say(f"⚠ {warn}")
        urls, url_problem = _photo_urls(cfg, deps, post, report)

    for channel in todo:
        res = post.channels[channel]
        name = NAMES[channel]

        # 준비(여기서 나는 문제는 "안 올라간 것"이 분명하다)
        try:
            if channel == "instagram":
                if not post.photos:
                    raise PublishError("인스타그램은 사진 없이 올릴 수 없습니다. photos/ 폴더에 사진을 넣어 주세요.")
                if url_problem:
                    raise PublishError(url_problem)
                caption = render.instagram_caption(draft.instagram_caption, draft.instagram_hashtags, cfg.shop)
                job: Callable[[], PublishResult] = lambda: deps.publish_instagram(urls, caption)
            else:
                blog = draft.blog(channel)
                if blog is None:
                    raise PublishError(f"이 글에는 {name}용 본문이 없습니다.")
                if channel == "naver":
                    steps = render.naver_steps(blog, len(photo_paths), cfg.shop)
                    job = lambda: deps.publish_naver(blog.title, steps, photo_paths)
                else:
                    if url_problem:
                        report.say(f"⚠ 티스토리 글은 사진 없이 올립니다: {url_problem}")
                    html = render.blog_html(blog, [] if url_problem else urls, cfg.shop)
                    tags = render.blog_tags(blog, cfg.shop, render.TISTORY_TAG_MAX)
                    job = lambda: deps.publish_tistory(blog.title, html, tags)
        except PublishError as e:
            res.status, res.error = "failed", str(e)
            res.attempts += 1
            res.at = now.isoformat(timespec="seconds")
            save_post(cfg.posts_dir, post)
            report.say(f"❌ {name}: {e}")
            report.ok = False
            continue

        # 올리기 직전에 '올리는 중'으로 적어 둔다
        res.status, res.error = "attempting", ""
        res.attempts += 1
        res.at = now.isoformat(timespec="seconds")
        save_post(cfg.posts_dir, post)
        try:
            result = job()
            res.status, res.url = result.status, result.url
            word = "임시저장(비공개)" if result.status == "drafted" else "발행"
            report.say(f"{MARK[result.status]} {name}: {word} {result.url}".rstrip())
        except PublishError as e:
            report.ok = False
            if e.sent_maybe:
                res.status, res.error = "attempting", str(e)
                report.say(f"❓ {name}: {e} — 두 번 올라가지 않게 자동 재시도는 하지 않습니다.")
            else:
                res.status, res.error = "failed", str(e)
                left = "다음 실행 때 다시 시도합니다." if res.attempts < 3 else "세 번 실패해 이 글은 더 시도하지 않습니다."
                report.say(f"❌ {name}: {e} — {left}")
        except Exception as e:  # 예상하지 못한 오류: 올라갔는지 알 수 없다
            report.ok = False
            res.status, res.error = "attempting", f"{e.__class__.__name__}: {e}"
            report.say(f"❓ {name}: 예상하지 못한 오류({e.__class__.__name__}). 올라갔는지 확인해 주세요.")
        save_post(cfg.posts_dir, post)


def send_manual(
    cfg: Config, deps: Deps, post: Post, channels: list[str], photo_paths: list[Path], now: datetime, report: Report
) -> None:
    """반자동 채널(네이버·티스토리)의 글과 사진을 메일 한 통으로 보낸다. 보냈으면 'sent'.

    메일은 두 번 가도 피해가 없으므로(같은 글을 두 번 받을 뿐) 못 보냈으면 'failed' 로 다음에 다시 보낸다.
    """
    draft = post.get_draft()
    names = " · ".join(NAMES[c] for c in channels)
    missing = [c for c in channels if draft.blog(c) is None]
    for c in missing:
        res = post.channels[c]
        res.status, res.error, res.attempts = "failed", f"이 글에는 {NAMES[c]}용 본문이 없습니다.", res.attempts + 1
        report.say(f"❌ {NAMES[c]}: {res.error}")
        report.ok = False
    channels = [c for c in channels if c not in missing]
    if not channels:
        save_post(cfg.posts_dir, post)
        return
    body = render.manual_kit(post.topic_title, draft, channels, len(photo_paths), cfg.shop)
    when = f"{now:%m/%d}({'월화수목금토일'[now.weekday()]})"
    subject = f"[{cfg.shop.get('name', '가게')}] 블로그에 올릴 글 {when} — {post.topic_title}"
    problem = deps.send_kit(subject, body, photo_paths)
    for c in channels:
        res = post.channels[c]
        res.attempts += 1
        res.at = now.isoformat(timespec="seconds")
        if problem:
            res.status, res.error = "failed", problem
        else:
            res.status, res.error = "sent", ""
    if problem:
        report.ok = False
        report.say(f"❌ {names}: {problem}")
    else:
        report.say(f"📨 {names}: 올릴 글과 사진을 메일로 보냈습니다(앱에 붙여 넣어 발행해 주세요).")
    save_post(cfg.posts_dir, post)


# ── 실행 ─────────────────────────────────────────────────────


def run(
    cfg: Config,
    *,
    now: datetime | None = None,
    force: bool = False,
    only: list[str] | None = None,
    topic: str | None = None,
    fmt: str | None = None,
    deps: Deps | None = None,
) -> Report:
    now = now or datetime.now()
    report = Report()
    own_deps = deps is None
    deps = deps or Deps(cfg)

    if not acquire_lock(cfg.root):
        report.say("다른 실행이 아직 돌고 있습니다. 이번 실행은 건너뜁니다.")
        return report
    try:
        warn = deps.git_pull()
        if warn:
            report.say(f"⚠ {warn}")
            report.ok = False

        posts = load_posts(cfg.posts_dir)
        photos, problems = sync_media(cfg.photos_dir, cfg.media_dir)
        for p in problems:
            report.say(f"⚠ 사진: {p}")

        wanted = [c for c in cfg.enabled_channels() if not only or c in only]
        if not wanted:
            report.say("켜져 있는 채널이 없습니다. shop.yaml 의 channels 에서 enabled: true 로 바꿔 주세요.")
            report.ok = False
            return report

        # 올라갔는지 모르는 채널이 남아 있으면 계속 알린다
        latest = posts[-1] if posts else None
        if latest is not None and latest.stuck():
            names = ", ".join(NAMES[c] for c in latest.stuck())
            report.say(
                f"❓ 지난 글({latest.id})의 {names}: 올라갔는지 확인되지 않았습니다. "
                "직접 확인한 뒤 `python -m promo mark` 로 정리해 주세요."
            )

        slot = now if force else due_slot(now, posts, cfg.schedule)
        target: Post | None = None
        todo: list[str] = []
        if slot is not None:
            try:
                target, _ = create_post(cfg, deps, posts, photos, now, slot, wanted, topic, report, fmt)
            except (WriterError, ValueError) as e:
                report.say(f"❌ 글을 만들지 못했습니다: {e}")
                report.ok = False
                report.acted = True
                return report
            save_post(cfg.posts_dir, target)
            if report.stock_path is not None:
                # 기록에 담았으니 창고에서 뺀다(같은 글을 다시 꺼내지 않게). 얼마 안 남았으면 알린다.
                try:
                    report.stock_path.unlink()
                except OSError:
                    pass
                left = stock.remaining(cfg)
                if left <= stock.LOW:
                    report.notice = True
                    report.say(
                        f"📦 글 창고에 {left}편 남았습니다. Claude Code 에서 \"글 창고 채워 줘\"라고 요청해 주세요."
                    )
            todo = list(target.channels)
        elif latest is not None:
            age = now - datetime.fromisoformat(latest.created_at)
            retry = [c for c in latest.todo() if c in wanted]
            if retry and age <= timedelta(days=cfg.schedule.catch_up_days, hours=12):
                target, todo = latest, retry
                report.say(f"지난 글({latest.id})에서 못 올린 채널을 다시 시도합니다: {', '.join(NAMES[c] for c in retry)}")

        if target is None:
            nxt = next_slot(now, cfg.schedule)
            when = f" 다음 예정: {nxt:%m/%d}({'월화수목금토일'[nxt.weekday()]}) {nxt:%H:%M}" if nxt else ""
            report.say("지금은 올릴 글이 없습니다." + when)
            return report

        report.post, report.acted = target, True
        publish_post(cfg, deps, target, todo, now, report)

        warn = deps.git_push(f"글 기록: {target.id}")
        if warn:
            report.say(f"⚠ {warn}")
        return report
    finally:
        if own_deps:
            deps.close()
        release_lock(cfg.root)


def summary_subject(cfg: Config, report: Report) -> str:
    shop = str(cfg.shop.get("name", "가게"))
    if report.post is None:
        return f"[{shop} 홍보] 실행 결과"
    marks = " ".join(f"{NAMES[c]} {MARK.get(r.status, '?')}" for c, r in report.post.channels.items())
    return f"[{shop} 홍보] {report.post.topic_title} — {marks}"


def notify_result(cfg: Config, report: Report) -> None:
    """문제가 있으면 항상, 잘 됐으면 notify.on_success 일 때만 알린다."""
    if not report.acted:
        return
    if report.ok and not report.notice and not cfg.notify.get("on_success"):
        return
    warn = notify.send(cfg, summary_subject(cfg, report), report.text())
    if warn:
        report.say(f"⚠ {warn}")


def preview(
    cfg: Config,
    *,
    now: datetime | None = None,
    topic: str | None = None,
    fmt: str | None = None,
    deps: Deps | None = None,
) -> Path:
    """글을 써서 output/ 에 미리보기만 만든다. 올리지 않고 기록도 남기지 않는다."""
    import html as html_lib

    now = now or datetime.now()
    deps = deps or Deps(cfg)
    posts = load_posts(cfg.posts_dir)
    photos, _ = sync_media(cfg.photos_dir, cfg.media_dir)
    channels = cfg.enabled_channels() or list(ALL_CHANNELS)
    report = Report()
    post, chosen = create_post(cfg, deps, posts, photos, now, now, channels, topic, report, fmt)
    draft = post.get_draft()

    local = [(cfg.media_dir / p.file).resolve().as_uri() for p in chosen]
    sections: list[tuple[str, str]] = []
    for channel in ("naver", "tistory"):
        blog = draft.blog(channel)
        if blog is None:
            continue
        tags = render.blog_tags(blog, cfg.shop, render.NAVER_TAG_MAX if channel == "naver" else render.TISTORY_TAG_MAX)
        body = f"<h3>{html_lib.escape(blog.title)}</h3>" + render.blog_html(blog, local, cfg.shop)
        body += "<p style='color:#36c'>" + html_lib.escape(" ".join(f"#{t}" for t in tags)) + "</p>"
        sections.append((NAMES[channel], body))
    if "instagram" in channels:
        imgs = "".join(f"<img src='{u}' style='width:32%;margin-right:1%'>" for u in local)
        cap = render.instagram_caption(draft.instagram_caption, draft.instagram_hashtags, cfg.shop)
        sections.append((NAMES["instagram"], imgs + f"<pre>{html_lib.escape(cap)}</pre>"))

    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.output_dir / f"preview-{post.id}.html"
    path.write_text(render.preview_html(f"미리보기 — {post.topic_title}", sections), encoding="utf-8")
    return path
