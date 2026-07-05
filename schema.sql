-- 컴퓨터네트워크 과제 — 로그인 + 게시판 DB 스키마
-- 실행:  mysql -u root -p < schema.sql   (비번 물어보면 입력)

CREATE DATABASE IF NOT EXISTS cn_http CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE cn_http;

-- 사용자 (로그인용). 과제 수준이라 비번은 평문 저장(실무라면 해시).
CREATE TABLE IF NOT EXISTS users (
  id        INT AUTO_INCREMENT PRIMARY KEY,
  username  VARCHAR(50)  NOT NULL UNIQUE,
  password  VARCHAR(255) NOT NULL
);

-- 게시물
CREATE TABLE IF NOT EXISTS posts (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  author      VARCHAR(50)  NOT NULL,        -- 글쓴이(username)
  title       VARCHAR(200) NOT NULL,
  content     TEXT,
  created_at  DATETIME     DEFAULT CURRENT_TIMESTAMP
);

-- 테스트용 시드 (로그인 테스트: alice/1234, bob/pw)
INSERT IGNORE INTO users (username, password) VALUES ('alice', '1234'), ('bob', 'pw');
INSERT IGNORE INTO posts (id, author, title, content)
  VALUES (1, 'alice', '첫 글', '안녕하세요 게시판 첫 글입니다.');
