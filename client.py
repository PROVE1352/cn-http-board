"""
테스트용 HTTP 클라이언트 (소켓으로 raw HTTP 직접 전송).
정상 CRUD(로그인·글쓰기·수정·삭제)는 브라우저로 직접 시연하고,
여기엔 **브라우저로는 못 만드는 특수/오류 케이스만** 둔다. (Wireshark 캡처용)
서버 켜둔 상태에서:  python3 client.py
"""
import socket
import config


def request(method, target, body="", headers=None, version="HTTP/2.0"):
    """raw HTTP 요청 1개를 보내고 응답 전체를 받아서 출력/반환."""
    headers = headers or {}
    body_bytes = body.encode("utf-8")
    lines = [f"{method} {target} {version}",
             f"Host: {config.HOST}:{config.PORT}",
             f"Content-Length: {len(body_bytes)}"]
    for k, v in headers.items():
        lines.append(f"{k}: {v}")
    raw = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + body_bytes

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.connect((config.HOST, config.PORT))
        s.sendall(raw)
        resp = b""
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            resp += chunk

    print(f"\n>>> {method} {target} {version}  (body={body!r})")
    print(resp.decode("utf-8", errors="replace"))
    return resp


if __name__ == "__main__":
    # 브라우저 UI로는 만들기 어려운 케이스들만 raw 소켓으로 직접 전송
    request("GET", "/posts", version="HTTP/9.9")                     # 505 (잘못된 버전 — 브라우저는 항상 정상 버전)
    request("PATCH", "/posts")                                       # 405 (지원 안 하는 메서드)
    request("GET", "/posts/999")                                     # 404 (없는 글)
    request("POST", "/posts", body="title=x&content=y")              # 401 (쿠키 없이 글쓰기)
    request("POST", "/login", body="username=alice&password=WRONG")  # 401 (로그인 실패)
