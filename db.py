"""MySQL 접속 헬퍼. handle()에서 with get_conn() as conn: 처럼 쓰면 된다."""
import pymysql
import config


def get_conn():
    """새 DB 커넥션. DictCursor라서 row가 {'id':1,'title':...} dict로 나온다.
       autocommit=True 라 INSERT/UPDATE/DELETE 후 따로 commit() 안 해도 됨."""
    return pymysql.connect(
        **config.DB,
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )
