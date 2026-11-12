"""네이버·티스토리 글쓰기 화면을 흉내 낸 가짜 사이트(테스트용).

⚠ 이 화면들은 "우리 코드가 기대하는 구조"로 만든 것이다. 진짜 사이트와 같다는 보장은 없다.
   여기서 확인하는 것은 흐름(안내 창 닫기 → 제목 → 본문·사진 순서 → 발행 → 주소 얻기, 로그인 풀림,
   경고 창, 두 번 올리지 않기)이고, 진짜 화면의 선택자는 실제 계정으로 한 번 돌려 봐야 확인된다.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

NAVER_EDITOR = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>글쓰기</title>
<style>
  body{font-family:sans-serif;margin:0}
  header{display:flex;gap:8px;padding:8px;border-bottom:1px solid #ccc}
  .se-main-container{max-width:700px;margin:20px auto}
  .se-component{margin:8px 0}
  [contenteditable]{min-height:28px;outline:1px dashed #ddd;padding:4px}
  .se-popup{position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:10;display:flex;align-items:center;justify-content:center}
  .se-popup>div{background:#fff;padding:20px}
  .se-help-panel{position:fixed;right:0;top:60px;width:260px;height:300px;background:#eee;z-index:5}
  #layer{position:fixed;right:10px;top:50px;background:#fff;border:1px solid #333;padding:16px;z-index:8}
  p{margin:0;min-height:1.4em}
</style>
<header>
  <button type="button" class="se-image-toolbar-button">사진</button>
  <input type="file" id="file" hidden>
  <span style="flex:1"></span>
  <button type="button" class="save_btn__T3Rk5">저장</button>
  <button type="button" class="publish_btn__m9KHH">발행</button>
</header>
<div class="se-main-container">
  <div class="se-component se-documentTitle"><div class="se-module" contenteditable="true"><p class="se-text-paragraph"><br></p></div></div>
  <div class="se-component se-text"><div class="se-module" contenteditable="true"><p class="se-text-paragraph"><br></p></div></div>
</div>
<div class="se-help-panel" id="help"><button type="button" class="se-help-panel-close-button">도움말 닫기</button></div>
<div class="layer_publish__x" id="layer" hidden>
  <button type="button" class="selectbox_button__q">카테고리</button>
  <div id="cats" hidden><label><input type="radio" name="cat" value="공지">공지</label><label><input type="radio" name="cat" value="메뉴">메뉴</label></div>
  <button type="button" class="confirm_btn__WEaBq">발행</button>
</div>
<script>
const q = new URLSearchParams(__QUERY__);
const blogId = q.get('blog') || 'blog';
let lastModule = null;
document.addEventListener('focusin', e => { const m = e.target.closest('.se-component.se-text .se-module'); if (m) lastModule = m; });

if (q.get('popup')) setTimeout(() => {
  const pop = document.createElement('div'); pop.className = 'se-popup';
  pop.innerHTML = '<div>작성 중인 글이 있습니다. 이어서 작성하시겠습니까? ' +
    '<button type="button" class="se-popup-button-confirm">확인</button> ' +
    '<button type="button" class="se-popup-button-cancel">취소</button></div>';
  document.body.appendChild(pop);
  pop.querySelector('.se-popup-button-cancel').onclick = () => pop.remove();
  pop.querySelector('.se-popup-button-confirm').onclick = () => {   // 예전 글을 불러온다(누르면 안 되는 버튼)
    document.querySelector('.se-documentTitle p').textContent = '예전에 쓰던 글';
    pop.remove();
  };
}, 600);
document.querySelector('.se-help-panel-close-button').onclick = () => document.getElementById('help').remove();

// 사진: 지금 쓰던 글 상자 뒤에 사진을 넣고, 그 뒤에 빈 글 상자를 하나 만든다. 커서는 어디에도 두지 않는다.
const file = document.getElementById('file');
document.querySelector('.se-image-toolbar-button').onclick = () => file.click();
file.onchange = () => {
  const f = file.files[0]; if (!f) return;
  const after = (lastModule && lastModule.closest('.se-component')) || [...document.querySelectorAll('.se-component')].pop();
  const img = document.createElement('div'); img.className = 'se-component se-image'; img.dataset.name = f.name;
  img.textContent = '[사진 ' + f.name + ']';
  const text = document.createElement('div'); text.className = 'se-component se-text';
  text.innerHTML = '<div class="se-module" contenteditable="true"><p class="se-text-paragraph"><br></p></div>';
  setTimeout(() => { after.after(img); img.after(text); if (document.activeElement) document.activeElement.blur(); file.value = ''; }, 300);
};

function collect() {
  const items = [];
  for (const c of document.querySelectorAll('.se-main-container > .se-component')) {
    if (c.classList.contains('se-documentTitle')) continue;
    if (c.classList.contains('se-image')) { items.push({image: c.dataset.name}); continue; }
    for (const p of c.querySelectorAll('p')) items.push({text: p.textContent});
  }
  const cat = document.querySelector('input[name=cat]:checked');
  return { title: document.querySelector('.se-documentTitle').innerText.trim(), items, category: cat ? cat.value : '' };
}
document.querySelector('[class*=save_btn]').onclick = async () => {
  await fetch('/__saved', {method: 'POST', body: JSON.stringify(collect())});
};
document.querySelector('[class*=publish_btn]').onclick = () => { document.getElementById('layer').hidden = false; };
document.querySelector('[class*=selectbox_button]').onclick = () => { document.getElementById('cats').hidden = false; };
document.querySelector('[class*=confirm_btn]').onclick = async () => {
  if (q.get('stuck')) return;                       // 눌러도 넘어가지 않는 경우
  const r = await fetch('/__published?site=naver', {method: 'POST', body: JSON.stringify(collect())});
  const { id } = await r.json();
  top.location.href = '/' + blogId + '/' + id;
};
</script></html>"""

NAVER_FRAME = """<!doctype html><meta charset="utf-8"><title>블로그</title>
<iframe id="mainFrame" name="mainFrame" src="/naver-editor?{query}" style="width:100%;height:880px;border:0"></iframe>"""

TISTORY_EDITOR = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>글쓰기</title>
<style>body{font-family:sans-serif} #layer{border:1px solid #333;padding:12px;margin-top:8px}</style>
<textarea id="post-title-inp" placeholder="제목을 입력하세요" rows="1" style="width:90%"></textarea>
<div><button type="button" id="category-btn">카테고리</button>
  <div id="cats" hidden><div role="option">공지</div><div role="option">메뉴</div></div></div>
<iframe id="editor-tistory_ifr" style="width:90%;height:200px"></iframe>
<input id="tagText" placeholder="#태그입력"><div id="tags"></div>
<button type="button" id="publish-layer-btn">완료</button>
<div id="layer" hidden>
  <input type="radio" name="open" id="open20" value="public"><label for="open20">공개</label>
  <input type="radio" name="open" id="open0" value="private" checked><label for="open0">비공개</label>
  <button type="button" id="publish-btn">발행</button>
</div>
<script>
const q = new URLSearchParams(location.search);
const flags = __FLAGS__;
const frame = document.getElementById('editor-tistory_ifr');
frame.contentDocument.open(); frame.contentDocument.write('<body id="tinymce"></body>'); frame.contentDocument.close();
const body = () => frame.contentDocument.body;
let category = '';
const tags = [];

// 임시저장 글이 있으면 물어본다. "확인"을 누르면 예전 글이 불려 온다(누르면 안 된다).
const restored = flags.draft ? confirm('저장된 글이 있습니다. 이어서 작성하시겠습니까?') : false;
setTimeout(() => {
  if (restored) { body().innerHTML = '<p>예전에 쓰던 글</p>'; tags.push('예전태그'); }  // 본문은 덮어써져도 태그는 남는다
  if (!flags.no_tinymce) window.tinymce = { activeEditor: {
    setContent(h) { body().innerHTML = h; }, getContent() { return body().innerHTML; }, fire() {}, save() {} } };
}, 400);

document.getElementById('tagText').addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  const v = e.target.value.trim(); if (v) { tags.push(v); document.getElementById('tags').textContent = tags.join(', '); }
  e.target.value = '';
});
document.getElementById('category-btn').onclick = () => { document.getElementById('cats').hidden = false; };
for (const o of document.querySelectorAll('[role=option]')) o.onclick = () => { category = o.textContent; };
document.getElementById('publish-layer-btn').onclick = () => { document.getElementById('layer').hidden = false; };
document.getElementById('publish-btn').onclick = async () => {
  const title = document.getElementById('post-title-inp').value.trim();
  if (!title) { alert('제목을 입력하세요.'); return; }
  if (flags.stuck) return;
  const visibility = document.querySelector('input[name=open]:checked').value;
  await fetch('/__published?site=tistory', {method: 'POST',
    body: JSON.stringify({ title, html: body().innerHTML, tags, visibility, category })});
  window.onbeforeunload = null;
  location.href = '/manage/posts/';
};
</script></html>"""

LOGIN_PAGE = "<!doctype html><meta charset='utf-8'><title>로그인</title><form><input name='id'><input name='pw' type='password'></form>"


class FakeSites:
    """한 서버가 네이버(/<blog>/postwrite)와 티스토리(/manage/newpost/)를 함께 흉내 낸다."""

    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []
        self.saved: list[dict[str, Any]] = []
        self.naver_logged_in = True
        self.tistory_logged_in = True
        self.naver_frame = False  # 편집기를 iframe 안에 넣기
        self.naver_popup = False  # "작성 중인 글이 있습니다" 창
        self.naver_stuck = False  # 발행을 눌러도 넘어가지 않음
        self.tistory_flags: dict[str, bool] = {"draft": False, "no_tinymce": False, "stuck": False}
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def start(self) -> None:
        sites = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # 조용히
                pass

            def _send(self, body: str, status: int = 200, ctype: str = "text/html; charset=utf-8") -> None:
                data = body.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _redirect(self, to: str) -> None:
                self.send_response(302)
                self.send_header("Location", to)
                self.end_headers()

            def do_GET(self) -> None:
                u = urlparse(self.path)
                parts = [p for p in u.path.split("/") if p]
                if u.path.startswith("/nidlogin") or u.path.startswith("/auth/login"):
                    return self._send(LOGIN_PAGE)
                if u.path == "/naver-editor":
                    return self._send(NAVER_EDITOR.replace("__QUERY__", json.dumps(u.query)))
                if len(parts) == 2 and parts[1] == "postwrite":
                    if not sites.naver_logged_in:
                        return self._redirect("/nidlogin.login?url=" + u.path)
                    query = f"blog={parts[0]}"
                    if sites.naver_popup:
                        query += "&popup=1"
                    if sites.naver_stuck:
                        query += "&stuck=1"
                    if sites.naver_frame:
                        return self._send(NAVER_FRAME.replace("{query}", query))
                    return self._send(NAVER_EDITOR.replace("__QUERY__", json.dumps(query)))
                if len(parts) == 2 and parts[1].isdigit():  # 발행된 네이버 글
                    return self._send(f"<!doctype html><meta charset='utf-8'><h1>글 {parts[1]}</h1>")
                if u.path.rstrip("/") == "/manage/newpost":
                    if not sites.tistory_logged_in:
                        return self._redirect("/auth/login?redirectUrl=" + u.path)
                    return self._send(TISTORY_EDITOR.replace("__FLAGS__", json.dumps(sites.tistory_flags)))
                if u.path.rstrip("/") == "/manage/posts":
                    rows = "".join(
                        f"<li><a href='/{p['id']}'>{p['title']}</a></li>"
                        for p in reversed(sites.published)
                        if p.get("site") == "tistory"
                    )
                    return self._send(f"<!doctype html><meta charset='utf-8'><ul>{rows}</ul>")
                self._send("not found", 404)

            def do_POST(self) -> None:
                u = urlparse(self.path)
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                if u.path == "/__published":
                    data["site"] = (parse_qs(u.query).get("site") or [""])[0]
                    data["id"] = 223000000000 + len(sites.published) + 1
                    sites.published.append(data)
                    return self._send(json.dumps({"id": data["id"]}), ctype="application/json")
                if u.path == "/__saved":
                    sites.saved.append(data)
                    return self._send("{}", ctype="application/json")
                self._send("not found", 404)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
