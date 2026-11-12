"""인스타그램: Meta 의 공식 API(Instagram API with Instagram Login)로 올린다.

필요한 것
- 프로페셔널 계정(비즈니스 또는 크리에이터). 개인 계정은 API 로 못 올린다.
- 액세스 토큰(.env 의 INSTAGRAM_ACCESS_TOKEN). 60일짜리라서 쓸 때마다 알아서 늘린다.
- 사진의 **공개 주소**. 파일을 직접 보내는 게 아니라 Meta 서버가 그 주소에서 받아 간다. JPEG 만.

흐름: 사진마다 컨테이너 만들기 → (여러 장이면 묶음 컨테이너) → 처리 끝날 때까지 기다리기 → 발행.
문서: https://developers.facebook.com/docs/instagram-platform/content-publishing
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import requests

from . import PublishError, PublishResult

API = "https://graph.instagram.com"
VERSION = "v27.0"
TIMEOUT = 30
REFRESH_AFTER_DAYS = 7  # 토큰을 받은 지 이만큼 지나면 늘린다(24시간이 지나야 늘릴 수 있다)
MAX_CAROUSEL = 10


class Instagram:
    def __init__(
        self,
        token: str,
        tokens_dir: Path,
        *,
        session: Any = None,
        api: str = API,
        version: str = VERSION,
        sleep: Any = time.sleep,
        now: Any = datetime.now,
    ):
        self.env_token = (token or "").strip()
        self.tokens_dir = tokens_dir
        self.http = session or requests.Session()
        self.base = f"{api}/{version}"
        self.api = api
        self.sleep = sleep
        self.now = now
        self._state: dict[str, Any] | None = None

    # ── 토큰 ──────────────────────────────────────────────
    @property
    def _state_path(self) -> Path:
        return self.tokens_dir / "instagram.json"

    def _load_state(self) -> dict[str, Any]:
        """늘린 토큰은 .tokens/instagram.json 에 둔다(.env 는 사람이 적는 파일이라 건드리지 않는다).

        .env 의 토큰을 새로 바꿔 적었으면(seed 가 달라짐) 저장해 둔 것을 버리고 새 토큰을 쓴다.
        """
        if self._state is not None:
            return self._state
        state: dict[str, Any] = {}
        try:
            state = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        if state.get("seed") != self.env_token or not state.get("token"):
            state = {"seed": self.env_token, "token": self.env_token, "obtained": ""}
        self._state = state
        return state

    def _save_state(self) -> None:
        self.tokens_dir.mkdir(parents=True, exist_ok=True)
        self._state_path.write_text(json.dumps(self._state, indent=2), encoding="utf-8")

    @property
    def token(self) -> str:
        if not self.env_token:
            raise PublishError(
                "INSTAGRAM_ACCESS_TOKEN 이 없습니다. .env 에 인스타그램 액세스 토큰을 적어 주세요 "
                "(받는 방법: docs/인스타그램_설정.md)."
            )
        return self._load_state()["token"]

    def refresh_if_needed(self) -> bool:
        """오래된 토큰을 60일 더 늘린다. 실패해도 발행은 계속한다(아직 살아 있을 수 있다)."""
        state = self._load_state()
        if not self.env_token:
            return False
        now = self.now()
        obtained = state.get("obtained") or ""
        if not obtained:  # 처음 본 토큰: 언제 받았는지 모르므로 지금으로 적어 두고 다음에 늘린다
            state["obtained"] = now.isoformat(timespec="seconds")
            self._save_state()
            return False
        try:
            age = now - datetime.fromisoformat(obtained)
        except ValueError:
            age = timedelta(days=REFRESH_AFTER_DAYS + 1)
        if age < timedelta(days=REFRESH_AFTER_DAYS):
            return False
        try:
            r = self.http.get(
                f"{self.api}/refresh_access_token",
                params={"grant_type": "ig_refresh_token", "access_token": state["token"]},
                timeout=TIMEOUT,
            )
            data = r.json()
        except (requests.RequestException, ValueError):
            return False
        new = data.get("access_token") if isinstance(data, dict) else None
        if not new:
            return False
        state["token"] = new
        state["obtained"] = now.isoformat(timespec="seconds")
        self._save_state()
        return True

    # ── 요청 ──────────────────────────────────────────────
    def _request(self, method: str, path: str, **params: Any) -> dict[str, Any]:
        params["access_token"] = self.token
        url = f"{self.base}/{path.lstrip('/')}"
        try:
            if method == "GET":
                r = self.http.get(url, params=params, timeout=TIMEOUT)
            else:
                r = self.http.post(url, data=params, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise PublishError(f"인스타그램에 연결하지 못했습니다: {e.__class__.__name__}", network=True) from e
        try:
            data = r.json()
        except ValueError:
            raise PublishError(f"인스타그램이 알 수 없는 답을 보냈습니다(HTTP {r.status_code}).") from None
        if isinstance(data, dict) and data.get("error"):
            raise PublishError(self._explain(data["error"]))
        if r.status_code >= 400:
            raise PublishError(f"인스타그램 요청이 실패했습니다(HTTP {r.status_code}).")
        return data

    @staticmethod
    def _explain(err: dict[str, Any]) -> str:
        code = err.get("code")
        msg = str(err.get("error_user_msg") or err.get("message") or "").strip()
        if code == 190:
            return (
                "인스타그램 토큰이 만료됐거나 맞지 않습니다. 토큰을 새로 받아 .env 의 "
                "INSTAGRAM_ACCESS_TOKEN 을 바꿔 주세요(docs/인스타그램_설정.md). "
                f"[{msg}]"
            )
        if code in (10, 200) or "permission" in msg.lower():
            return (
                "인스타그램 토큰에 글 올리기 권한(instagram_business_content_publish)이 없습니다. "
                f"토큰을 만들 때 권한을 확인해 주세요. [{msg}]"
            )
        if code in (4, 17, 32, 613) or "limit" in msg.lower():
            return f"인스타그램 사용 한도에 걸렸습니다. 나중에 다시 시도합니다. [{msg}]"
        return f"인스타그램 오류({code}): {msg}"

    def account(self) -> tuple[str, str]:
        """(계정 id, 사용자 이름). 토큰이 맞는지 확인하는 데도 쓴다."""
        state = self._load_state()
        if state.get("user_id"):
            return str(state["user_id"]), str(state.get("username", ""))
        data = self._request("GET", "me", fields="user_id,username")
        row = data["data"][0] if isinstance(data.get("data"), list) and data["data"] else data
        user_id = str(row.get("user_id") or row.get("id") or "")
        if not user_id:
            raise PublishError("인스타그램 계정 정보를 읽지 못했습니다. 프로페셔널 계정의 토큰인지 확인해 주세요.")
        state["user_id"], state["username"] = user_id, str(row.get("username", ""))
        self._save_state()
        return user_id, state["username"]

    # ── 발행 ──────────────────────────────────────────────
    def _wait_ready(self, container_id: str, tries: int = 30) -> None:
        """Meta 가 사진을 받아 처리할 때까지 기다린다."""
        for _ in range(tries):
            data = self._request("GET", container_id, fields="status_code,status")
            code = data.get("status_code")
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise PublishError(
                    f"인스타그램이 사진을 처리하지 못했습니다({code}: {data.get('status', '')}). "
                    "사진 주소가 공개돼 있는지, JPEG 인지 확인해 주세요."
                )
            self.sleep(2)
        raise PublishError("인스타그램이 사진을 처리하는 데 너무 오래 걸립니다. 다음에 다시 시도합니다.")

    def publish(self, image_urls: list[str], caption: str) -> PublishResult:
        if not image_urls:
            raise PublishError("인스타그램은 사진 없이 올릴 수 없습니다. photos/ 폴더에 사진을 넣어 주세요.")
        image_urls = image_urls[:MAX_CAROUSEL]
        self.refresh_if_needed()
        user_id, _ = self.account()

        if len(image_urls) == 1:
            container = self._request("POST", f"{user_id}/media", image_url=image_urls[0], caption=caption)["id"]
        else:
            children = []
            for url in image_urls:
                child = self._request("POST", f"{user_id}/media", image_url=url, is_carousel_item="true")["id"]
                children.append(child)
            for child in children:
                self._wait_ready(child)
            container = self._request(
                "POST", f"{user_id}/media", media_type="CAROUSEL", children=",".join(children), caption=caption
            )["id"]
        self._wait_ready(container)

        # 발행 요청의 답을 못 받았으면(연결 끊김) 올라갔는지 알 수 없다 — 같은 글을 두 번 올리지 않게
        # 표시한다. 인스타그램이 "안 된다"고 분명히 답한 경우는 안 올라간 것이라 다음에 다시 시도한다.
        try:
            media_id = self._request("POST", f"{user_id}/media_publish", creation_id=container)["id"]
        except PublishError as e:
            if e.network:
                raise PublishError(str(e), sent_maybe=True, network=True) from e
            raise
        url = ""
        try:
            url = str(self._request("GET", str(media_id), fields="permalink").get("permalink", ""))
        except PublishError:
            pass  # 주소를 못 얻었을 뿐 글은 올라갔다
        return PublishResult(status="published", url=url)


def check_image_url(url: str, session: Any = None) -> str:
    """Meta 가 받아 갈 수 있는 주소인지 미리 본다. 문제가 있으면 그 이유를, 없으면 빈 글을 돌려준다."""
    http = session or requests
    try:
        r = http.get(url, timeout=TIMEOUT, stream=True)
        status, ctype = r.status_code, r.headers.get("content-type", "")
        r.close()
    except requests.RequestException as e:
        return f"사진 주소에 연결하지 못했습니다({e.__class__.__name__})."
    if status == 404:
        return "사진 주소가 없습니다(404). 저장소가 비공개이거나 사진이 아직 GitHub 에 올라가지 않았습니다."
    if status != 200:
        return f"사진 주소가 열리지 않습니다(HTTP {status})."
    if "image/jpeg" not in ctype and "image/jpg" not in ctype:
        return f"사진 주소가 JPEG 로 열리지 않습니다(content-type: {ctype or '없음'})."
    return ""
