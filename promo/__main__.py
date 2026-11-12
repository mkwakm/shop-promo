"""python -m promo …"""
from __future__ import annotations

import sys
from pathlib import Path


def _fix_streams() -> None:
    """윈도우에서 두 가지를 막는다.

    - 예약 실행(pythonw)은 화면이 없어 stdout 이 None 이다 → print 에서 죽는다. 로그 파일로 돌린다.
    - 콘솔이 cp949 면 ✅ 같은 글자를 못 찍고 죽는다 → UTF-8 로, 못 찍는 글자는 ? 로.
    """
    if sys.stdout is None or sys.stderr is None:
        logs = Path(__file__).resolve().parent.parent / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stream = (logs / "console.log").open("a", encoding="utf-8")
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
        return
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


_fix_streams()

from .cli import main  # noqa: E402

sys.exit(main())
