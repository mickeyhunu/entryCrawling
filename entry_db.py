"""크롤링한 엔트리 행을 MySQL 의 ENTRY_TODAY / ENTRY_ALLDAY 테이블에 저장하고,
가게 이름 -> storeNo 매핑을 INFO_STORE 테이블에서 읽는다.

접속 정보는 환경 변수 또는 프로젝트 폴더의 .env 파일에서 읽는다:
    CHATBOT_MYSQL_HOST, CHATBOT_MYSQL_PORT, CHATBOT_MYSQL_USER,
    CHATBOT_MYSQL_PASSWORD, CHATBOT_MYSQL_DATABASE
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

log = logging.getLogger("entry_db")

INSERT_TODAY = """
INSERT INTO ENTRY_TODAY (storeNo, workerName)
VALUES (%s, %s)
ON DUPLICATE KEY UPDATE
  insertCount = insertCount + 1
"""

INSERT_ALLDAY = """
INSERT INTO ENTRY_ALLDAY (storeNo, workerName, lastAttendanceAt)
VALUES (%s, %s, CURRENT_TIMESTAMP)
ON DUPLICATE KEY UPDATE
  lastAttendanceAt = CURRENT_TIMESTAMP
"""

SELECT_STORES = "SELECT storeNo, storeName, storeOldName FROM INFO_STORE"

# storeOldName 에 여러 별칭을 적을 때 쓰는 구분자 (예: "다소다,줄리아나")
ALIAS_SPLIT_RE = re.compile(r"[,/|\n]+")

ENV_PREFIX = "CHATBOT_MYSQL_"


def load_db_config() -> dict:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).with_name(".env"))
    missing = [
        key for key in ("HOST", "USER", "PASSWORD", "DATABASE")
        if not os.getenv(ENV_PREFIX + key)
    ]
    if missing:
        names = ", ".join(ENV_PREFIX + k for k in missing)
        raise SystemExit(f"[error] DB 접속 정보가 없습니다: {names} (.env 파일을 확인하세요)")
    return {
        "host": os.environ[ENV_PREFIX + "HOST"],
        "port": int(os.getenv(ENV_PREFIX + "PORT", "3306")),
        "user": os.environ[ENV_PREFIX + "USER"],
        "password": os.environ[ENV_PREFIX + "PASSWORD"],
        "database": os.environ[ENV_PREFIX + "DATABASE"],
        "charset": "utf8mb4",
        "connect_timeout": 10,
    }


def _connect():
    import pymysql

    return pymysql.connect(**load_db_config())


def build_store_map(records) -> dict[str, int]:
    """(storeNo, storeName, storeOldName) 행들로 {가게 이름/별칭: storeNo} 를 만든다.

    storeOldName 은 쉼표 등으로 구분한 별칭 목록이다. 서로 다른 가게가 같은 이름을 쓰면
    어느 가게인지 알 수 없으므로 그 이름은 매핑에서 뺀다.
    """
    mapping: dict[str, int] = {}
    ambiguous: set[str] = set()
    for store_no, store_name, old_names in records:
        store_no = int(store_no)
        names = [store_name or ""] + ALIAS_SPLIT_RE.split(old_names or "")
        for name in (n.strip() for n in names):
            if not name or name in ambiguous:
                continue
            prev = mapping.get(name)
            if prev is not None and prev != store_no:
                log.warning("여러 가게가 같이 쓰는 이름이라 제외: %s (%s, %s)", name, prev, store_no)
                del mapping[name]
                ambiguous.add(name)
                continue
            mapping[name] = store_no
    return mapping


def load_store_map(conn=None) -> dict[str, int]:
    """INFO_STORE 테이블에서 가게 이름(별칭 포함) -> storeNo 매핑을 읽는다."""
    own_conn = conn is None
    if own_conn:
        conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute(SELECT_STORES)
            records = cur.fetchall()
    finally:
        if own_conn:
            conn.close()
    return build_store_map(records)


def save_entries(rows: list[dict], conn=None) -> int:
    """rows([{storeNo, workerName}, ...])를 두 테이블에 한 트랜잭션으로 저장한다."""
    if not rows:
        return 0

    own_conn = conn is None
    if own_conn:
        conn = _connect()
    params = [(r["storeNo"], r["workerName"]) for r in rows]
    try:
        with conn.cursor() as cur:
            cur.executemany(INSERT_TODAY, params)
            cur.executemany(INSERT_ALLDAY, params)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if own_conn:
            conn.close()
    return len(params)
