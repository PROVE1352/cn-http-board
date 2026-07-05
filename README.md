# TCP 소켓 기반 HTTP 서버 — 로그인 + 게시판

프레임워크 없이 TCP 소켓으로 HTTP 프로토콜을 직접 구현하고, 그 위에 회원 / 세션 / 게시판 기능을 올린 서버, 클라이언트입니다.

---

## 1. 개요

- 언어 / 환경: Python 3.13, MySQL 8.0 (macOS)
- 구조: Client <-> (TCP 소켓) <-> Server <-> (SQL) <-> MySQL 의 3-tier 클라이언트–서버 구조입니다.
- http.server, Flask, FastAPI 같은 라이브러리를 사용하지 않고 `socket` 만으로 HTTP 요청/응답 메시지를 바이트 단위로 직접 파싱,생성했습니다.
- 백엔드 동작: 요청을 받아 MySQL에 실제 CRUD를 수행합니다. 
- 인증: 로그인 시 서버가 세션을 만들고 쿠키로 식별자를 발급하며, 이후 요청은 브라우저가 자동 전송하는 쿠키로 인증합니다.
- 클라이언트 2종:
  - `client.py` — 소켓으로 raw HTTP 요청을 보내는 테스트 클라이언트
  - `index.html` — 브라우저 UI

### 시스템 구조

```mermaid
flowchart LR
    B["브라우저<br/>index.html (fetch)"] -- HTTP / TCP --> S
    C["client.py<br/>(raw 소켓)"] -- HTTP / TCP --> S
    S["server.py<br/>TCP 소켓 서버<br/>파싱 · 라우팅 · 인증"] -- SQL --> DB[("MySQL<br/>users · posts")]
    DB -. 결과 .-> S
    S -- HTTP 응답 --> B
    S -- HTTP 응답 --> C
```

---

## 2. 요구 환경

| 항목      | 버전/비고                                   |
| ------- | --------------------------------------- |
| Python  | 3.10+ (f-string, `bytes\|str` 타입 힌트 사용) |
| MySQL   | 8.0 (로컬에서 실행 중이어야 함)                    |
| 파이썬 패키지 | `pymysql` (venv에 설치)                    |
| 패킷 분석   | Wireshark + Npcap, loopback 캡처 ON       |

---

## 3. 프로젝트 구조

```
cn-http-board/
├── server.py      # HTTP 서버 (소켓/파싱/라우팅/DB/응답)
├── client.py      # raw 소켓 테스트 클라이언트 (특수/오류 케이스 전송)
├── index.html     # 브라우저 UI (로그인/회원가입/글CRUD/탈퇴)
├── db.py          # MySQL 커넥션 헬퍼
├── config.py      # HOST/PORT/DB 설정 (비밀번호는 환경변수로 주입)
├── schema.sql     # DB·테이블 생성 + 시드 데이터
└── README.md
```

### DB 스키마
```sql
users (id PK, username UNIQUE, password)
posts (id PK, author, title, content, created_at)
```
- `users.username` 은 UNIQUE라서 회원가입 시 중복이면 409를 반환합니다.
- `posts.author` 에 글쓴이(username)를 저장해서, 수정/삭제 시 본인 확인(403)에 사용합니다.

---

## 4. 실행 방법

### (1) 최초 1회 세팅
```bash
cd ~/Documents/cn-http-board
python3 -m venv .venv
./.venv/bin/pip install pymysql
mysql -u root -p < schema.sql        # DB·테이블 생성 (root 비번 입력)
```

### (2) 서버 실행
```bash
export MYSQL_PW='본인의_MySQL_root_비번'   # 코드에 비번을 안 박고 환경변수로 주입
source .venv/bin/activate
python3 server.py
# [server] http://127.0.0.1:8080  (Ctrl+C 종료)
```

### (3) 사용 — 두 가지 방법
**A. 브라우저 (시연용)** : http://127.0.0.1:8080/ 에 접속하면 로그인/회원가입/글쓰기/수정/삭제/탈퇴 버튼을 사용할 수 있습니다.

**B. 터미널 (raw HTTP, Wireshark 캡처용)**
```bash
python3 client.py        # 브라우저로는 못 만드는 특수/오류 케이스(505·405·404·401)를 자동 전송
```
또는 curl 로 개별 테스트할 수 있습니다.
```bash
curl -c c.txt -X POST 127.0.0.1:8080/login -d 'username=alice&password=1234'  # 200 + Set-Cookie
curl -b c.txt -X POST 127.0.0.1:8080/posts -d 'title=첫글&content=내용'         # 201
curl 127.0.0.1:8080/posts                                                      # 200 목록
curl -b c.txt -X PUT 127.0.0.1:8080/posts/1 -d 'title=수정&content=바뀜'        # 200
curl -b c.txt -X DELETE 127.0.0.1:8080/posts/1                                 # 200
```

---

## 5. 주요 기능 (API 명세)


| #   | 메서드 · 경로             | 동작                            | 상태코드                        |
| --- | -------------------- | ----------------------------- | --------------------------- |
| 1   | `POST /signup`       | users 에 새 유저 INSERT (중복 검사)   | 201 / 409 - 중복 / 400 - 빈값   |
| 2   | `POST /login`        | users 조회 → 세션 생성 → Set-Cookie | 200 / 401 - 불일치             |
| 3   | `POST /logout`       | 세션 삭제 + 쿠키 만료                 | 200                         |
| 4   | `DELETE /account`    | 본인 계정 삭제 (로그인 필요)             | 200 / 401                   |
| 5   | `POST /posts`        | posts INSERT (로그인 필요)         | 201 / 401 / 400             |
| 6   | `GET /posts`         | 전체 글 목록 SELECT                | 200                         |
| 7   | `GET /posts/{id}`    | 글 1개 SELECT                   | 200 / 404 - 없는 글            |
| 8   | `HEAD /posts/{id}`   | 7과 동일하되 헤더만(바디X)              | 200 / 404                   |
| 9   | `PUT /posts/{id}`    | UPDATE (로그인+작성자 본인만)          | 200 / 404 / 403 - 남의글 / 401 |
| 10  | `DELETE /posts/{id}` | DELETE (로그인+작성자 본인만)          | 200 / 404 / 403 / 401       |
| +   | 정적                   | `GET /` → index.html          | 200                         |

- 생성 = POST
- 조회 = GET / HEAD
- 수정 = PUT
- 삭제 = DELETE 

---

## 6. HTTP 메시지 구조

### 요청 (Request) — `parse_request()` 가 분해
```
POST /login HTTP/2.0\r\n          ← 요청 줄: 메서드 URL 버전
Host: 127.0.0.1:8080\r\n          ┐
Content-Length: 28\r\n            ├ 헤더들 (각 줄 \r\n)
Cookie: sid=a3f9...\r\n           ┘
\r\n                              ← 빈 줄 = 헤더 끝
username=alice&password=1234      ← 바디
```

### 응답 (Response) — `build_response()` 가 조립
```
HTTP/1.1 200 OK\r\n               ← 상태 줄: 버전 코드 reason
Date: ...\r\n                     ┐
Content-Type: application/json\r\n├ 헤더들
Content-Length: 17\r\n           │
Set-Cookie: sid=a3f9...\r\n      ┘
\r\n
{"user": "alice"}                ← 바디(JSON)
```
- `\r\n`(CRLF) 이 HTTP의 줄바꿈 규칙이고, 헤더 끝은 `\r\n\r\n`(빈 줄)로 표시합니다.
- `Content-Length` 로 바디의 바이트 길이를 명시해서, 받는 쪽이 어디까지 읽어야 하는지 알 수 있게 합니다. (`recv_request()` 가 이 값만큼 바디를 마저 수신합니다.)
- 응답 바디가 dict면 JSON으로 직렬화하고 `Content-Type`을 자동으로 설정합니다.

**실제 캡처** — `POST /posts` 요청입니다. 위 구조(요청줄+헤더+빈줄+바디)가 그대로 보입니다.
![실제 요청 캡처](images/post-request.png)

---

## 7. 상태 코드 사용 정리

비정상(실패) 케이스를 다양하게 다뤄서 방어적으로 코딩했습니다.

| 코드                             | 의미       | 발생                            |
| ------------------------------ | -------- | ----------------------------- |
| 200 OK                         | 성공       | 조회/수정/삭제/로그인 성공               |
| 201 Created                    | 생성됨      | 회원가입·글작성 성공                   |
| 400 Bad Request                | 잘못된 요청   | 제목 누락, `/posts/abc` 처럼 잘못된 id |
| 401 Unauthorized               | 미인증      | 로그인 안 하고 글쓰기/수정/삭제/탈퇴, 로그인 실패 |
| 403 Forbidden                  | 권한 없음    | 남의 글 수정·삭제 시도                 |
| 404 Not Found                  | 없음       | 없는 글 조회/수정/삭제, 없는 경로          |
| 405 Method Not Allowed         | 안 되는 메서드 | PATCH 등 (Allow 헤더로 안내)        |
| 409 Conflict                   | 충돌       | 회원가입 시 이미 있는 아이디              |
| 500 Internal Server Error      | 서버 오류    | DB 예외 등 (try/except로 방어)      |
| 505 HTTP Version Not Supported | 버전 미지원   | `HTTP/9.9` 등 미지원 버전 요청        |

---

## 8. 세션 · 쿠키 인증 흐름

```mermaid
sequenceDiagram
    participant C as 클라이언트
    participant S as 서버
    participant DB as MySQL
    C->>S: POST /login (id/pw)
    S->>DB: SELECT users
    DB-->>S: 일치
    S->>S: sid 발급, SESSIONS[sid]=user
    S-->>C: 200 + Set-Cookie: sid=...
    Note over C: 쿠키 저장
    C->>S: POST /posts (Cookie: sid=...)
    S->>S: current_user(sid) 확인 (모르면 401)
    S->>DB: INSERT posts
    S-->>C: 201 Created
    C->>S: POST /logout
    S->>S: SESSIONS에서 sid 제거 + 쿠키 만료
```
- HTTP는 stateless 라서 요청마다 연결이 끊깁니다. 그래서 로그인 상태를 유지하려면 서버는 세션 장부를, 클라이언트는 쿠키를 들고 다녀야 합니다.
- 쿠키 옵션: `HttpOnly`(JS가 못 읽음 → 탈취 방지), `SameSite=Strict`(CSRF 완화)를 적용했습니다.
- 세션은 메모리에 보관하므로 서버 재시작 시 초기화됩니다.

**실제 캡처** — 로그인 응답의 `Set-Cookie: sid=...` 입니다. 
![Set-Cookie 캡처](images/login-setcookie.png)

---

## 9. 소켓 구현 포인트

### 요청 1건 처리 흐름

```mermaid
flowchart TD
    A["소켓 accept()<br/>연결 수락"] --> R["recv_request()<br/>바이트 끝까지 수신"]
    R --> P["parse_request()<br/>메서드·URL·헤더·바디 분해"]
    P --> H["handle()<br/>라우팅 + 인증 + DB 동작"]
    H --> BR["build_response()<br/>상태코드 + 헤더 + 바디"]
    BR --> SD["sendall()<br/>응답 전송 → 연결 close"]
```

- `socket(AF_INET, SOCK_STREAM)` 은 IPv4 + TCP입니다. 과제 요구대로 TCP를 사용했습니다.
- `SO_REUSEADDR` : 서버 재시작 시 포트가 `TIME_WAIT`(2~3분)이어도 즉시 재바인드할 수 있게 합니다.
- `listen(5)` : 동시 연결 대기 큐를 5칸으로 둡니다.
- `accept()` : 연결을 기다렸다가 클라이언트 전용 소켓 `conn` 과 주소를 반환합니다. (TCP 3-way handshake는 커널이 완료하고, accept는 완성된 연결을 건네줍니다.)
- `recv_request()` : TCP는 스트림이라 한 번에 다 안 올 수 있으므로, 헤더 끝(`\r\n\r\n`)까지 받은 뒤 `Content-Length`만큼 바디를 마저 수신합니다.
- 예외 방어 : `handle()` 호출을 try/except로 감싸서 DB 오류 등에서도 500을 반환하고 서버가 죽지 않게 했습니다.
- SQL 인젝션 방지 : 모든 쿼리에 `%s` 플레이스홀더를 사용하고 문자열을 직접 합성하지 않습니다.

실제 캡처 — 응답 후 `[FIN, ACK]`로 연결이 닫히고 다음 요청의 `[SYN]`이 시작됩니다. `Connection: close`라 요청마다 새 TCP 연결을 맺습니다.
![연결 종료와 새 연결](images/connection-close.png)

---

## 10. Wireshark 패킷 분석

### 캡처 환경
- 인터페이스: loopback — 서버가 `127.0.0.1`이라 트래픽이 밖으로 나가지 않ㅅ습니다.
- 필터: `tcp.port == 8080`
- 서버 실행 후 브라우저/`client.py`로 요청을 보내며 캡처합니다.

### 요청 1건의 TCP 생애주기 (아래 캡처들의 흐름)

```mermaid
sequenceDiagram
    participant C as 클라이언트
    participant S as 서버
    C->>S: SYN
    S-->>C: SYN-ACK
    C->>S: ACK
    Note over C,S: 3-way handshake 완료 (연결 성립)
    C->>S: HTTP 요청 (예: POST /posts)
    S-->>C: HTTP 응답 (예: 201 Created)
    C->>S: FIN / ACK
    Note over C,S: Connection: close → 요청마다 새 연결
```

### 10-1. TCP 3-way handshake + 로그인 + Set-Cookie
![login and set-cookie](images/login-setcookie.png)

한 번의 로그인 요청 전체가 잡힌 모습입니다. 위 패킷 목록에서 `[SYN]` → `[SYN, ACK]` → `[ACK]` 3-way handshake로 TCP 연결이 맺어진 뒤, 그 위에서 `POST /login` 요청과 `HTTP/1.1 200 OK` 응답이 오갑니다. HTTP가 TCP 위에서 동작한다는 것을 그대로 확인할 수 있습니다.
아래 상세 창의 응답 헤더에 `Set-Cookie: sid=4190ef812a64f487; Path=/; HttpOnly; SameSite=Strict` 가 보입니다 — 서버가 세션을 만들고 쿠키를 발급하는 순간입니다. (응답 바디는 `{"user":"alice"}`, Date 헤더로 캡처 날짜도 확인됩니다.)

### 10-2. 요청 메시지 구조 + 쿠키 전송 (`POST /posts`)
![post request with cookie](images/post-request.png)

`POST /posts HTTP/2.0` 요청을 펼친 모습입니다. 요청 줄(Method `POST` / URI `/posts` / Version `HTTP/2.0`), 헤더(`Host`, `Content-Length: 30`), 그리고 `Cookie: sid=4281383d80707ab6`가 보입니다. 로그인 때 받은 쿠키를 다음 요청에 되돌려 보내 인증하는 것입니다. 바디는 `title=hello&content=first post`이고, 서버는 `HTTP/1.1 201 Created`로 응답합니다.
10-1의 `Set-Cookie`와 10-2의 `Cookie`가 세션-쿠키 왕복을 이룹니다.

### 10-3. 글 작성 응답 (`201 Created`)
![post 201](images/post-201.png)

`POST /posts`에 대한 `201 Created` 응답으로, 새 글 생성 성공을 뜻합니다.

### 10-4. 수정 / 삭제 (PUT / DELETE)
![put](images/put.png)
![delete](images/delete.png)

`PUT /posts/{id}`(수정)와 `DELETE /posts/{id}`(삭제) 요청입니다. GET/POST와 달리 URL에 대상 id를 담아 특정 글을 지정합니다. 
PUT은 바디에 수정 내용을 싣고, DELETE는 바디가 없습니다.

### 10-5. 비정상 케이스 — 상태코드
![404 not found](images/404.png)
없는 글을 조회하면 404 Not Found 가 나옵니다.

![401 unauthorized](images/401.png)
로그인/쿠키 없이 보호된 요청을 보내면 401 Unauthorized 가 나옵니다.

![505 http version not supported](images/bad-version-505.png)
`GET /posts HTTP/9.9` 처럼 지원하지 않는 버전을 보내면 505 HTTP Version Not Supported 가 나옵니다. 

### 10-6. 요청마다 새 TCP 연결 (`Connection: close`)
![connection close](images/connection-close.png)

응답 후 `[FIN, ACK]` 로 연결이 종료되고, 곧바로 다음 요청의 `[SYN]`(패킷 26560)이 시작됩니다. 이 서버는 `Connection: close`라 요청 1건마다 TCP 연결을 새로 맺고 끊는다는 것을 보여줍니다.

### 분석 요약
- TCP 위의 HTTP: 모든 HTTP 교환은 3-way handshake로 연결을 맺은 뒤 이뤄집니다.
- 세션-쿠키: `Set-Cookie`(응답) ↔ `Cookie`(요청)의 같은 `sid`로 로그인 상태가 유지됩니다.
- 평문 노출: 쿠키·바디가 암호화 없이 그대로 캡처됩니다 -> 실서비스는 HTTPS(TLS) 가 필요합니다.
- 다양한 상태코드: 200/201/401/404/505 등을 패킷 레벨에서 확인할 수 있습니다.

---

## 11. 한계 및 확장 여지

- 단일 처리 : 한 번에 한 연결만 순차로 처리합니다. 동시 다중 접속은 `accept()`한 `conn`을 스레드/비동기로 처리하면 확장할 수 있습니다.
- 비밀번호 평문 저장 : 과제 단순화를 위한 것으로, 실서비스라면 `bcrypt`/해시 + salt가 필요합니다.
- 세션 메모리 저장 : 재시작 시 소실됩니다. 실서비스는 Redis/DB에 보관합니다.

---

## 부록. 빠른 동작 검증 (curl)
```bash
curl -i -X POST 127.0.0.1:8080/signup -d 'username=neo&password=pw'    # 201
curl -i -X POST 127.0.0.1:8080/signup -d 'username=alice&password=x'  # 409
curl -i -X POST 127.0.0.1:8080/login  -d 'username=alice&password=zz' # 401
printf 'GET /posts HTTP/9.9\r\nHost: x\r\n\r\n' | nc 127.0.0.1 8080    # 505
printf 'PATCH /posts HTTP/1.1\r\nHost: x\r\n\r\n' | nc 127.0.0.1 8080  # 405
# 남의 글 삭제 → 403
curl -c b.txt -X POST 127.0.0.1:8080/login -d 'username=bob&password=pw'
curl -b b.txt -i -X DELETE 127.0.0.1:8080/posts/1   # 1번이 alice 글이면 403
```
