"""명령줄.

    python -m promo run              예약 실행이 부르는 것. 올리는 날이면 글을 써서 올린다
    python -m promo run --force      오늘이 올리는 날이 아니어도 지금 한 편 올린다
    python -m promo preview          글을 써서 미리보기만 만든다(올리지 않음)
    python -m promo login naver      브라우저를 열어 직접 로그인한다(tistory 도 같음)
    python -m promo check            설정·사진·로그인·토큰을 점검한다
    python -m promo photos           사진을 올릴 수 있는 모양으로 바꾸고 목록을 보여 준다
    python -m promo photos --remove 이름   사진을 뺀다
    python -m promo stock            글 창고(미리 써 둔 글)에 남은 글
    python -m promo status           최근 글과 채널별 결과
    python -m promo mark naver done  "올라갔는지 모름"으로 남은 채널을 정리한다(done | retry)
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from typing import Any

from . import gitsync, notify
from .config import ALL_CHANNELS, Config, ConfigError, load_config
from .models import ChannelResult
from .photos import remove_photos, sync_media
from .pipeline import MARK, NAMES, notify_result, preview, run
from .schedule import next_slot
from .store import load_posts, photo_use_counts, save_post
from .writer import WriterError

LOGIN_URL = {
    "naver": "https://nid.naver.com/nidlogin.login",
    "tistory": "https://www.tistory.com/auth/login",
}


def _log(cfg: Config, text: str) -> None:
    try:
        cfg.logs_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        with (cfg.logs_dir / f"{now:%Y-%m}.log").open("a", encoding="utf-8") as f:
            f.write(f"\n── {now:%Y-%m-%d %H:%M:%S} ──\n{text}\n")
    except OSError:
        pass


def cmd_run(cfg: Config, args: argparse.Namespace) -> int:
    only = [c.strip() for c in args.only.split(",") if c.strip()] if args.only else None
    if only:
        bad = [c for c in only if c not in ALL_CHANNELS]
        if bad:
            print(f"--only 에 모르는 채널이 있습니다: {', '.join(bad)} (쓸 수 있는 것: {', '.join(ALL_CHANNELS)})")
            return 2
    report = run(cfg, force=args.force, only=only, topic=args.topic, fmt=args.format)
    notify_result(cfg, report)
    print(report.text())
    _log(cfg, report.text())
    return 0 if report.ok else 1


def cmd_preview(cfg: Config, args: argparse.Namespace) -> int:
    try:
        path = preview(cfg, topic=args.topic, fmt=args.format)
    except (WriterError, ValueError) as e:
        print(f"미리보기를 만들지 못했습니다: {e}")
        return 1
    print(f"미리보기를 만들었습니다: {path}")
    return 0


def cmd_login(cfg: Config, args: argparse.Namespace) -> int:
    from .channels import PublishError, naver, tistory
    from .channels.browser import Browser

    site = args.site
    if not cfg.enabled(site):
        print(f"shop.yaml 에서 channels.{site}.enabled 가 꺼져 있습니다. 먼저 켜고 블로그 주소를 적어 주세요.")
        return 2
    print(f"브라우저를 엽니다. {NAMES[site]}에 직접 로그인해 주세요.")
    if site == "naver":
        print("※ 로그인할 때 '로그인 상태 유지'를 꼭 켜 주세요. 안 켜면 브라우저를 닫을 때 로그인이 풀립니다.")
    else:
        print("※ 카카오 로그인 화면에서 '로그인 상태 유지'를 꼭 켜 주세요.")
    try:
        with Browser(cfg, headless=False) as ctx:
            page = ctx.new_page()
            page.goto(LOGIN_URL[site], wait_until="domcontentloaded")
            input("로그인을 마쳤으면 이 창에서 Enter 를 눌러 주세요… ")
            if site == "naver":
                ok = naver.is_logged_in(page, str(cfg.channels["naver"]["blog_id"]))
            else:
                ok = tistory.is_logged_in(page, str(cfg.channels["tistory"]["blog"]))
    except PublishError as e:
        print(f"실패: {e}")
        return 1
    if ok:
        print(f"✅ {NAMES[site]} 글쓰기 화면이 열립니다. 로그인 상태를 저장했습니다.")
        return 0
    print(f"❌ {NAMES[site]} 글쓰기 화면이 열리지 않습니다. 로그인이 됐는지, shop.yaml 의 블로그 주소가 맞는지 확인해 주세요.")
    return 1


def cmd_photos(cfg: Config, args: argparse.Namespace) -> int:
    if args.remove:
        gone = remove_photos(cfg.media_dir, args.remove)
        for p in gone:
            print(f"뺐습니다: {p.source}")
        if not gone:
            print(f"'{args.remove}' 가 이름에 들어 있는 사진이 없습니다.")
        return 0 if gone else 1
    photos, problems = sync_media(cfg.photos_dir, cfg.media_dir)
    counts = photo_use_counts(load_posts(cfg.posts_dir))
    if not photos:
        print("photos/ 폴더에 사진이 없습니다. 폴더 이름이 태그가 됩니다(예: photos/메뉴/딸기라떼.jpg).")
    for p in photos:
        used = counts.get(p.file, (0, ""))[0]
        print(f"{p.source}  →  media/{p.file}  {p.width}×{p.height}  태그: {', '.join(p.tags) or '-'}  사용 {used}번")
    for p in problems:
        print(f"⚠ {p}")
    print(f"\n사진 {len(photos)}장")
    return 0


def cmd_status(cfg: Config, args: argparse.Namespace) -> int:
    posts = load_posts(cfg.posts_dir)
    if not posts:
        print("아직 올린 글이 없습니다.")
    for post in posts[-args.count :]:
        print(f"{post.created_at[:16].replace('T', ' ')}  {post.topic_title}  ({post.id})")
        for name, res in post.channels.items():
            extra = res.url or res.error
            print(f"    {MARK.get(res.status, '?')} {NAMES.get(name, name)}: {res.status} {extra}".rstrip())
    nxt = next_slot(datetime.now(), cfg.schedule)
    if nxt:
        print(f"\n다음 예정: {nxt:%m/%d}({'월화수목금토일'[nxt.weekday()]}) {nxt:%H:%M}")
    return 0


def cmd_stock(cfg: Config, args: argparse.Namespace) -> int:
    """글 창고의 글을 하나씩 검사해 보여 준다. 올릴 수 없는 글이 있으면 1."""
    from datetime import date

    from . import stock
    from .photos import load_media

    entries, problems = stock.load_stock(cfg)
    photos = load_media(cfg.media_dir)
    channels = cfg.enabled_channels() or list(ALL_CHANNELS)
    bad = len(problems)
    for p in problems:
        print(f"❌ {p}")
    for e in entries:
        issues = stock.check_entry(cfg, e, photos, channels, date.today())
        bad += bool(issues)
        print(f"{'❌' if issues else '✅'} {e.path.name}  {stock.to_subject(cfg, e).label}  사진 {len(e.photos)}장")
        for issue in issues:
            print(f"     {issue}")
    by_format = stock.counts(cfg)
    print(f"\n글 창고 {len(entries)}편" + (" — " + ", ".join(f"{k} {v}" for k, v in sorted(by_format.items())) if by_format else ""))
    return 1 if bad else 0


def cmd_mark(cfg: Config, args: argparse.Namespace) -> int:
    """'올라갔는지 모름'(attempting) 으로 남은 채널을 사람이 확인하고 정리한다."""
    posts = load_posts(cfg.posts_dir)
    post = next((p for p in reversed(posts) if not args.post or p.id == args.post), None)
    if post is None or args.channel not in post.channels:
        print("그런 글이나 채널을 찾지 못했습니다. `python -m promo status` 로 확인해 주세요.")
        return 1
    res: ChannelResult = post.channels[args.channel]
    if args.result == "done":
        res.status, res.error = "published", ""
    else:  # retry: 안 올라간 것을 확인했으니 다음 실행 때 다시 올린다
        res.status, res.error, res.attempts = "pending", "", 0
    save_post(cfg.posts_dir, post)
    print(f"{post.id} 의 {NAMES[args.channel]}: {res.status} 로 바꿨습니다.")
    return 0


def cmd_check(cfg: Config, args: argparse.Namespace) -> int:
    """하나씩 점검하고 ✅/❌ 로 보여 준다. 고칠 것이 있으면 끝에 1 을 돌려준다."""
    bad = 0

    def line(ok: bool | None, text: str) -> None:
        nonlocal bad
        if ok is False:
            bad += 1
        print(f"{'✅' if ok else ('➖' if ok is None else '❌')} {text}")

    line(True, f"가게: {cfg.shop.get('name')} ({cfg.shop.get('category')})")
    channels = cfg.enabled_channels()
    line(bool(channels), "켜진 채널: " + (", ".join(NAMES[c] for c in channels) or "없음"))
    nxt = next_slot(datetime.now(), cfg.schedule)
    line(True, f"일정: {', '.join(cfg.schedule.days)} {cfg.schedule.hour:02d}:{cfg.schedule.minute:02d}"
         + (f" (다음: {nxt:%m/%d %H:%M})" if nxt else ""))

    photos, problems = sync_media(cfg.photos_dir, cfg.media_dir)
    line(bool(photos), f"사진 {len(photos)}장" + ("" if photos else " — photos/ 폴더에 사진을 넣어 주세요"))
    for p in problems:
        line(False, f"사진: {p}")

    # 글: 창고(0원) 또는 Claude API
    key = cfg.env.get("ANTHROPIC_API_KEY", "").strip()
    if cfg.writer.get("source") == "stock":
        from . import stock

        left, by_format = stock.remaining(cfg), stock.counts(cfg)
        detail = ", ".join(f"{k} {v}" for k, v in sorted(by_format.items()))
        line(left > 0, f"글 창고 {left}편" + (f" ({detail})" if detail else " — Claude Code 에서 \"글 창고 채워 줘\"라고 요청해 주세요"))
    elif not key:
        line(False, "Claude API 키 없음 — .env 의 ANTHROPIC_API_KEY")
    else:
        try:
            import anthropic

            model = str(cfg.writer.get("model"))
            anthropic.Anthropic(api_key=key).models.retrieve(model)
            line(True, f"Claude API 키 확인, 모델 {model}")
        except Exception as e:
            line(False, f"Claude API 확인 실패: {e.__class__.__name__} — 키와 writer.model 을 확인해 주세요")

    # 사진 공개 주소
    base = gitsync.public_media_base(cfg.root, str(cfg.git.get("image_base_url") or ""))
    need_public = cfg.enabled("instagram") or "tistory" in cfg.browser_channels()
    if not base:
        line(False if need_public else None, "사진 공개 주소를 알 수 없음 — GitHub 저장소(공개)에 연결돼 있어야 합니다")
    elif photos:
        from .channels.instagram import check_image_url

        problem = check_image_url(base + photos[0].file)
        line(not problem if need_public else None,
             f"사진 공개 주소 {base}" + (f" — {problem} (새 사진은 첫 실행 때 자동으로 올라갑니다)" if problem else ""))

    if cfg.enabled("instagram"):
        from .channels import PublishError
        from .channels.instagram import Instagram

        try:
            ig = Instagram(cfg.env.get("INSTAGRAM_ACCESS_TOKEN", ""), cfg.tokens_dir)
            _ = ig.token
            ig._state = None  # 저장해 둔 계정 정보 말고 지금 토큰으로 다시 물어본다
            state = ig._load_state()
            state.pop("user_id", None)
            _, username = ig.account()
            line(True, f"인스타그램 토큰 확인: @{username}")
        except PublishError as e:
            line(False, f"인스타그램: {e}")

    if any(cfg.manual(c) for c in ("naver", "tistory")):
        names = ", ".join(NAMES[c] for c in ("naver", "tistory") if cfg.manual(c))
        line(notify.configured(cfg), f"{names}: 반자동(글·사진을 메일로)" + ("" if notify.configured(cfg) else " — 메일 설정이 꼭 필요합니다"))

    if not args.no_browser and cfg.browser_channels():
        from .channels import PublishError, naver, tistory
        from .channels.browser import Browser

        try:
            with Browser(cfg) as ctx:
                page = ctx.new_page()
                if "naver" in cfg.browser_channels():
                    ok = naver.is_logged_in(page, str(cfg.channels["naver"]["blog_id"]))
                    line(ok, "네이버 로그인" + ("" if ok else " 필요 — `python -m promo login naver`"))
                if "tistory" in cfg.browser_channels():
                    ok = tistory.is_logged_in(page, str(cfg.channels["tistory"]["blog"]))
                    line(ok, "티스토리 로그인" + ("" if ok else " 필요 — `python -m promo login tistory`"))
        except PublishError as e:
            line(False, f"브라우저: {e}")

    line(True if notify.configured(cfg) else None,
         "실패 알림 메일" + ("" if notify.configured(cfg) else " 꺼짐 — .env 에 SMTP_USER/SMTP_PASSWORD/EMAIL_TO 를 적으면 켜집니다"))
    print("\n모두 준비됐습니다." if not bad else f"\n고칠 곳이 {bad}군데 있습니다.")
    return 0 if not bad else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m promo", description="가게 홍보 글 자동 발행")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="올리는 날이면 글을 써서 올린다")
    p.add_argument("--force", action="store_true", help="올리는 날이 아니어도 지금 한 편 올린다")
    p.add_argument("--only", default="", help="이 채널만 (쉼표로: instagram,naver,tistory)")
    p.add_argument("--format", default=None, help="이 형식으로 (pick 추천 메뉴, feel 감성, story 이야기, visit 안내)")
    p.add_argument("--topic", default=None, help="이 주제로 (menu, feel, strength, story, intro, mood, directions, hours, season, event)")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("preview", help="글을 써서 미리보기만 만든다")
    p.add_argument("--format", default=None, help="이 형식으로 (pick, feel, story, visit)")
    p.add_argument("--topic", default=None)
    p.set_defaults(fn=cmd_preview)

    p = sub.add_parser("login", help="브라우저를 열어 직접 로그인한다")
    p.add_argument("site", choices=["naver", "tistory"])
    p.set_defaults(fn=cmd_login)

    p = sub.add_parser("check", help="설정·사진·로그인·토큰 점검")
    p.add_argument("--no-browser", action="store_true", help="브라우저 로그인 점검은 건너뛴다")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("photos", help="사진 목록")
    p.add_argument("--remove", default="", metavar="이름", help="이름에 이 글자가 들어 있는 사진을 뺀다")
    p.set_defaults(fn=cmd_photos)

    p = sub.add_parser("stock", help="글 창고(미리 써 둔 글)에 남은 글과 검사 결과")
    p.set_defaults(fn=cmd_stock)

    p = sub.add_parser("status", help="최근 글과 결과")
    p.add_argument("-n", "--count", type=int, default=5)
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("mark", help="'올라갔는지 모름' 채널 정리")
    p.add_argument("channel", choices=ALL_CHANNELS)
    p.add_argument("result", choices=["done", "retry"])
    p.add_argument("--post", default="", help="글 id (없으면 가장 최근 글)")
    p.set_defaults(fn=cmd_mark)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config()
    except ConfigError as e:
        print(f"설정 오류: {e}")
        return 2
    fn: Any = args.fn
    return int(fn(cfg, args))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
