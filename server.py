"""
컴퓨터네트워크 과제 — 선택 1 (구현)
TCP 소켓 기반 HTTP 서버 :: 로그인 + 게시판 (MySQL).

구조 한눈에:
    [클라/브라우저] --TCP소켓--> recv_request() : 들어온 바이트를 다 받음
                                parse_request() : 바이트 → (메서드/URL/버전/헤더/바디)
                                handle()        : 라우팅 → DB 동작 → 응답 만들기
                                build_response(): (상태코드,바디) → HTTP 응답 바이트
                     <--TCP소켓-- sendall()      : 응답 바이트 전송
실행:  export MYSQL_PW='비번' && python3 server.py   (종료: Ctrl+C)
"""

import socket                              # TCP 소켓 (저수준 네트워크 통신)
import json                                # dict/list → JSON 문자열 (응답 바디용)
import os                                  # 파일 경로 (index.html 읽기)
import secrets                             # 안전한 랜덤 토큰 생성 (세션 sid)
from datetime import datetime, timezone    # Date 헤더용 현재시각(GMT)
from urllib.parse import parse_qs          # 'a=1&b=2' 폼 문자열 파싱

import config                              # HOST/PORT/DB 설정
from db import get_conn                    # MySQL 커넥션 헬퍼

# 이 server.py 가 있는 폴더의 절대경로 (index.html 을 어디서 실행해도 찾게)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 서버가 받아주는 HTTP 버전. 이 목록에 없으면 505 로 거절 (잘못된 버전 케이스)
SUPPORTED_VERSIONS = {"HTTP/1.0", "HTTP/1.1", "HTTP/2.0"}
# 받아주는 메서드. 이외(PATCH 등)는 405
ALLOWED_METHODS = {"GET", "HEAD", "POST", "PUT", "DELETE"}

# 상태코드(숫자) → reason phrase(문구) 표준 매핑표. status line 만들 때 사용.
REASON = {
    200: "OK", 201: "Created", 204: "No Content",
    301: "Moved Permanently",
    400: "Bad Request", 401: "Unauthorized", 403: "Forbidden",
    404: "Not Found", 405: "Method Not Allowed", 409: "Conflict",
    500: "Internal Server Error", 505: "HTTP Version Not Supported",
}

# 로그인 세션 장부: { sid(쿠키값): username }. 서버 메모리에 보관(재시작하면 초기화).
SESSIONS = {}


def http_date() -> str:
    """HTTP Date 헤더 형식의 현재 GMT 시각. 예: 'Sat, 27 Jun 2026 02:52:55 GMT'."""
    return datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")


def build_response(status: int, body=b"", head_only=False, extra_headers=None) -> bytes:
    """(상태코드, 바디) → 실제 소켓에 보낼 HTTP 응답 '바이트'로 직렬화.
       소켓은 bytes 만 보낼 수 있어서 최종 결과는 항상 bytes.
       body 는 bytes / str / dict / list 아무거나 받음 (아래에서 알아서 변환)."""
    ctype = "text/plain; charset=utf-8"                 # 기본 Content-Type
    # dict/list 면 JSON 문자열로 변환 + 타입도 JSON 으로 (default=str → datetime 등도 처리)
    if isinstance(body, dict) or isinstance(body, list):
        body = json.dumps(body, ensure_ascii=False, indent=2, default=str)
        ctype = "application/json; charset=utf-8"
    # str 이면 bytes 로 인코딩 (소켓은 bytes 만 전송 가능)
    if isinstance(body, str):
        body = body.encode("utf-8")

    reason = REASON.get(status, "OK")                   # 숫자코드 → 문구 (없으면 "OK")
    headers = {
        "Date": http_date(),                            # 응답 생성 시각
        "Server": "BoardHTTP/1.0",                      # 서버 이름(자유)
        "Content-Type": ctype,                          # 바디 타입
        "Content-Length": str(len(body)),               # 바디 '바이트 수' (받는 쪽이 끝을 앎)
        "Connection": "close",                          # 응답 후 연결 닫음
    }
    if extra_headers:                                   # Set-Cookie/Location/Allow 등 추가
        headers.update(extra_headers)                   # 같은 키면 덮어씀

    # ── 응답 조립: status line + 헤더들 + 빈 줄(헤더끝) ──  (HTTP 줄바꿈은 반드시 \r\n)
    head = f"HTTP/1.1 {status} {reason}\r\n"             # ① status line
    head += "".join(f"{k}: {v}\r\n" for k, v in headers.items())  # ② 헤더 한 줄씩
    head += "\r\n"                                      # ③ 빈 줄 = "여기부터 바디"
    data = head.encode("utf-8")                         # 헤더(문자열) → bytes
    if not head_only:                                   # HEAD 요청이면 바디 생략(헤더만)
        data += body                                    # 헤더 bytes + 바디 bytes
    return data


def cookie_sid(headers: dict) -> str:
    """Cookie 헤더에서 sid 값만 추출. 'sid=a3f9; theme=dark' → 'a3f9'. 없으면 ''."""
    for part in headers.get("cookie", "").split(";"):   # 쿠키는 ; 로 여러 개 구분
        k, _, v = part.strip().partition("=")           # 'sid=a3f9' → ('sid','=','a3f9')
        if k == "sid":
            return v
    return ""


def current_user(headers: dict):
    """쿠키(sid)로 로그인한 username 을 돌려준다. 없으면 None.
       브라우저는 로그인 때 받은 Set-Cookie 를 이후 모든 요청에 자동으로 다시 보낸다."""
    return SESSIONS.get(cookie_sid(headers))            # 모르는 sid면 None (= 비로그인)


# ───────────────────── 라우팅: 요청 1건 → 응답 바이트 ─────────────────────
def handle(method, target, version, headers, body) -> bytes:
    # 0) HTTP 버전 검증 — 지원 목록에 없으면 505 (잘못된 버전 케이스, 가점)
    if version not in SUPPORTED_VERSIONS:
        return build_response(505, f"version {version} not supported\n")
    # 0-1) 허용 메서드 검증 → 405 (+ 어떤 메서드 되는지 Allow 헤더로 알려줌)
    if method not in ALLOWED_METHODS:
        return build_response(405, "method not allowed\n",
                              extra_headers={"Allow": ", ".join(sorted(ALLOWED_METHODS))})

    # URL 을 토막내기. '?쿼리'는 버리고 '/' 기준 분해.
    # 예: '/posts/3' → ['posts','3'],  '/login' → ['login'],  '/' → []
    parts = [p for p in target.split("?")[0].split("/") if p]
    body_text = body.decode("utf-8", errors="replace")  # 바디 바이트 → 문자열 (폼 파싱용)

    # ── 정적 프론트: GET / → index.html 내려주기 (브라우저 UI) ──
    if method in ("GET", "HEAD") and parts == []:
        try:
            with open(os.path.join(BASE_DIR, "index.html"), "rb") as f:
                html = f.read()
        except FileNotFoundError:
            return build_response(404, "index.html not found\n")
        return build_response(200, html, head_only=(method == "HEAD"),
                              extra_headers={"Content-Type": "text/html; charset=utf-8"})

    # ── 로그아웃: 서버 장부에서 세션 지우고 쿠키 만료(Max-Age=0)시킴 ──
    if method == "POST" and parts == ["logout"]:
        SESSIONS.pop(cookie_sid(headers), None)         # 없는 sid여도 에러 안 나게 pop(...,None)
        return build_response(200, {"ok": True},
                              extra_headers={"Set-Cookie": "sid=; Path=/; Max-Age=0"})

    # ===== POST /signup : 회원가입 (새 유저 생성) =====
    if method == "POST" and parts == ["signup"]:
        form = parse_qs(body_text)
        u = form.get("username", [""])[0]
        p = form.get("password", [""])[0]
        if not u or not p:                          # 빈 값 → 400
            return build_response(400, "username/password required\n")
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username=%s", (u,))
            if cur.fetchone():                      # 이미 있는 아이디 → 409 Conflict
                return build_response(409, "username already exists\n")
            cur.execute("INSERT INTO users (username, password) VALUES (%s, %s)", (u, p))
        return build_response(201, {"user": u})     # 가입 성공 → 201 Created

    # ===== DELETE /account : 회원 탈퇴 (로그인 필요, 본인 계정 삭제) =====
    if method == "DELETE" and parts == ["account"]:
        user = current_user(headers)
        if not user:                                # 비로그인 → 탈퇴 불가
            return build_response(401, "login required\n")
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE username=%s", (user,))
        SESSIONS.pop(cookie_sid(headers), None)     # 세션 장부에서도 제거(자동 로그아웃)
        return build_response(200, {"deleted_user": user},
                              extra_headers={"Set-Cookie": "sid=; Path=/; Max-Age=0"})  # 쿠키 만료

    # ===== 1) POST /login : 로그인 → 세션 생성 + 쿠키 발급 =====
    if method == "POST" and parts == ["login"]:
        form = parse_qs(body_text)                      # 'username=a&password=b' → {'username':['a'],...}
        u = form.get("username", [""])[0]               # 값은 list 라 [0] 으로 꺼냄
        p = form.get("password", [""])[0]

        # users 에서 아이디+비번 일치하는 행 조회 (%s = SQL 인젝션 방지 자리표시자)
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE username=%s AND password=%s", (u, p))
            row = cur.fetchone()                        # 일치하면 dict, 없으면 None

        if row:                                         # 로그인 성공
            sid = secrets.token_hex(8)                  # 추측 불가한 랜덤 세션키
            SESSIONS[sid] = u                           # ← 서버 장부에 "이 sid = 이 유저" 기록
            # Set-Cookie 로 sid 를 브라우저에 저장시킴
            #   HttpOnly=JS가 못 읽음(탈취방지) / SameSite=Strict=CSRF 완화 / Path=/=전 경로 전송
            return build_response(200, {"user": u}, extra_headers={
                "Set-Cookie": f"sid={sid}; Path=/; HttpOnly; SameSite=Strict"})
        return build_response(401, "login failed\n")    # 불일치 → 401

    # ===== 2) POST /posts : 글 작성 (로그인 필요) =====
    if method == "POST" and parts == ["posts"]:
        user = current_user(headers)                    # 쿠키로 로그인 확인
        if not user:                                    # 비로그인 → 글 못 씀
            return build_response(401, "login required\n")

        form = parse_qs(body_text)
        title = form.get("title", [""])[0]
        content = form.get("content", [""])[0]
        if not title:                                   # 제목 없으면 400 (방어적)
            return build_response(400, "title required\n")

        # author 는 클라가 보낸 값이 아니라 '세션의 user' 로 박음 (사칭 방지)
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO posts (author, title, content) VALUES (%s, %s, %s)",
                (user, title, content))
            new_id = cur.lastrowid                      # AUTO_INCREMENT 로 방금 생긴 글 id
        return build_response(201, {"id": new_id, "author": user, "title": title})  # 201 Created

    # ===== 3) GET /posts & GET /posts/{id} & HEAD : 조회 (로그인 불필요) =====
    if method in ("GET", "HEAD") and parts and parts[0] == "posts":
        head_only = (method == "HEAD")                  # HEAD면 헤더만(바디X)
        cols = "id, author, title, content, created_at"

        # /posts → 전체 목록 (최신순)
        if len(parts) == 1:
            with get_conn() as conn, conn.cursor() as cur:
                cur.execute(f"SELECT {cols} FROM posts ORDER BY id DESC")
                rows = cur.fetchall()                   # 여러 행 → list (JSON 배열로 응답)
            return build_response(200, rows, head_only=head_only)

        # /posts/{id} → 글 1개
        if len(parts) == 2:
            pid = parts[1]
            if not pid.isdigit():                       # /posts/abc 같은 비정상 → 400
                return build_response(400, "invalid post id\n")
            with get_conn() as conn, conn.cursor() as cur:
                cur.execute(f"SELECT {cols} FROM posts WHERE id=%s", (pid,))
                row = cur.fetchone()                    # 있으면 dict, 없으면 None
            if row:
                return build_response(200, row, head_only=head_only)
            return build_response(404, "post not found\n", head_only=head_only)  # 없는 글 → 404

    # ===== 4) PUT /posts/{id} : 수정 (로그인 필요) =====
    if method == "PUT" and len(parts) == 2 and parts[0] == "posts":
        user = current_user(headers)
        if not user:
            return build_response(401, "login required\n")
        pid = parts[1]
        if not pid.isdigit():
            return build_response(400, "invalid post id\n")

        form = parse_qs(body_text)
        title = form.get("title", [""])[0]
        content = form.get("content", [""])[0]

        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT author FROM posts WHERE id=%s", (pid,))
            row = cur.fetchone()
            if row is None:                             # 글 없으면 404
                return build_response(404, "post not found\n")
            if row["author"] != user:                   # 내 글 아니면 403 (남의 글 수정 금지)
                return build_response(403, "not your post\n")
            cur.execute("UPDATE posts SET title=%s, content=%s WHERE id=%s",
                        (title, content, pid))
        return build_response(200, {"id": int(pid), "title": title})  # 수정 성공 200

    # ===== 5) DELETE /posts/{id} : 삭제 (로그인 필요) =====
    if method == "DELETE" and len(parts) == 2 and parts[0] == "posts":
        user = current_user(headers)
        if not user:
            return build_response(401, "login required\n")
        pid = parts[1]
        if not pid.isdigit():
            return build_response(400, "invalid post id\n")

        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT author FROM posts WHERE id=%s", (pid,))
            row = cur.fetchone()
            if row is None:                             # 글 없으면 404
                return build_response(404, "nothing to delete\n")
            if row["author"] != user:                   # 내 글 아니면 403 (남의 글 삭제 금지)
                return build_response(403, "not your post\n")
            cur.execute("DELETE FROM posts WHERE id=%s", (pid,))
        return build_response(200, {"deleted": int(pid)})      # 삭제 성공 200

    # 위 어디에도 안 걸리면 잘못된 경로 → 404
    return build_response(404, "no such route\n")


# ───────────────── 요청 받기/파싱 ─────────────────
def recv_request(conn) -> bytes:
    """TCP는 '스트림'이라 한 번의 recv로 다 온다는 보장이 없음.
       그래서 (1) 헤더 끝(\\r\\n\\r\\n)까지 받고 (2) Content-Length 만큼 바디를 마저 받는다."""
    buf = b""
    while b"\r\n\r\n" not in buf:                       # ① 헤더가 다 올 때까지
        chunk = conn.recv(4096)                         # 최대 4096바이트씩 읽기
        if not chunk:                                   # 상대가 연결 끊으면 종료
            return buf
        buf += chunk
    head, _, rest = buf.partition(b"\r\n\r\n")          # 헤더부 / 이미 받은 바디 일부 분리

    length = 0                                          # ② 바디 길이 = Content-Length 헤더값
    for line in head.decode("iso-8859-1").split("\r\n"):
        if line.lower().startswith("content-length:"):
            try:
                length = int(line.split(":", 1)[1].strip() or 0)
            except ValueError:
                length = 0

    body = rest
    while len(body) < length:                           # 바디가 모자라면 더 받기
        chunk = conn.recv(4096)
        if not chunk:
            break
        body += chunk
    return head + b"\r\n\r\n" + body                    # 헤더+바디 전체 원본 반환


def parse_request(raw: bytes):
    """원시 바이트 → (method, target, version, headers, body)."""
    head, _, body = raw.partition(b"\r\n\r\n")          # 헤더부/바디 분리
    lines = head.decode("iso-8859-1").split("\r\n")     # 헤더부를 줄 단위로
    parts = lines[0].split()                            # 첫 줄 = 'METHOD URL VERSION'
    if len(parts) != 3:                                 # 3토막 아니면 형식오류 → None 반환
        return None, None, None, {}, b""
    method, target, version = parts
    headers = {}                                        # 나머지 줄 = 헤더들 (key 소문자로 통일)
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)                   # 'Host: x' → ('Host',' x')
            headers[k.strip().lower()] = v.strip()
    return method.upper(), target, version, headers, body


# ───────────────────── 메인 루프 ─────────────────────
def main():
    # AF_INET=IPv4, SOCK_STREAM=TCP. 이 srv는 '듣기 전용'(welcoming) 소켓.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        # SO_REUSEADDR: 서버 끈 직후 포트가 TIME_WAIT(2~3분)이어도 바로 재bind 허용
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((config.HOST, config.PORT))            # 이 IP:포트(127.0.0.1:8080)에 소켓 붙이기
        srv.listen(5)                                   # 연결 받기 시작 (대기열 5칸)
        print(f"[server] http://{config.HOST}:{config.PORT}  (Ctrl+C 종료)")
        try:
            while True:
                # accept(): 손님 올 때까지 대기 → 그 손님 '전용' 소켓 conn 과 주소 addr 반환
                # (TCP 3-way handshake는 커널이 이미 끝내놓고, accept는 완성된 연결을 건네줄 뿐)
                conn, addr = srv.accept()
                with conn:                              # 이 손님과의 대화 (끝나면 conn.close())
                    raw = recv_request(conn)            # 요청 바이트 다 받기
                    if not raw:
                        continue
                    method, target, version, hdrs, body = parse_request(raw)
                    if method is None:                  # 요청 줄 형식 깨짐 → 400
                        conn.sendall(build_response(400, "malformed request line\n"))
                        continue
                    try:
                        resp = handle(method, target, version, hdrs, body)
                    except Exception as e:              # DB 오류 등 예외 → 500 (방어적)
                        resp = build_response(500, f"server error: {e}\n")
                    conn.sendall(resp)                  # 응답 전송
                    # 서버 콘솔 로그: 무슨 요청에 무슨 코드 줬는지
                    status_line = resp.split(b"\r\n", 1)[0].decode("latin1")
                    print(f"[server] {method} {target} {version} → {status_line}")
        except KeyboardInterrupt:                       # Ctrl+C → 깔끔히 종료
            print("\n[server] bye")


if __name__ == "__main__":
    main()
