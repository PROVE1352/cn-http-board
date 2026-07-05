"""서버 설정. 비밀번호는 코드에 박지 말고 환경변수로 주입.
   실행 전:  export MYSQL_PW='너의_root_비번'
"""
import os

HOST = "127.0.0.1"   # localhost(loopback) — Wireshark loopback 캡처 켜면 잡힘
PORT = 8080

DB = dict(
    host="127.0.0.1",
    port=3306,
    user="root",
    password=os.environ.get("MYSQL_PW", ""),  # ← export MYSQL_PW=... 로 주입
    database="cn_http",
    charset="utf8mb4",
)
