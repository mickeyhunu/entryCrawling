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


# 같은 경고를 확인 주기마다 반복해서 찍지 않도록 이미 알린 내용을 기억한다
_warned: set[tuple] = set()


def _warn_once(level: int, msg: str, *args) -> None:
    key = (msg, *args)
    if key not in _warned:
        _warned.add(key)
        log.log(level, msg, *args)


def _add_unique(mapping: dict[str, int], names, store_no: int, dropped: dict[str, set]) -> None:
    for name in names:
        if name in dropped:
            dropped[name].add(store_no)
        elif mapping.setdefault(name, store_no) != store_no:
            dropped[name] = {mapping.pop(name), store_no}


def build_store_map(records) -> dict[str, int]:
    """(storeNo, storeName, storeOldName) 행들로 {가게 이름/별칭: storeNo} 를 만든다.

    storeName(현재 이름)이 우선이다. storeOldName(쉼표 등으로 구분한 이전 이름)은
    어떤 가게의 현재 이름과도 겹치지 않을 때만 보조로 쓴다. 이전 이름끼리 여러 가게에
    겹치면 어느 가게인지 알 수 없으므로 그 이름만 뺀다.
    """
    records = [(int(no), (name or "").strip(), old or "") for no, name, old in records]

    # 1) 현재 이름
    current: dict[str, int] = {}
    dup_current: dict[str, set] = {}
    for store_no, store_name, _ in records:
        if store_name:
            _add_unique(current, [store_name], store_no, dup_current)
    for name, nos in dup_current.items():
        _warn_once(logging.WARNING, "storeName 이 여러 가게에 중복되어 제외: %s %s",
                   name, tuple(sorted(nos)))

    # 2) 이전 이름: 현재 이름(중복으로 뺀 것 포함)과 겹치면 무시
    taken = set(current) | set(dup_current)
    old: dict[str, int] = {}
    dup_old: dict[str, set] = {}
    for store_no, _, old_names in records:
        names = {n.strip() for n in ALIAS_SPLIT_RE.split(old_names)} - taken - {""}
        _add_unique(old, names, store_no, dup_old)
    for name, nos in dup_old.items():
        _warn_once(logging.INFO, "이전 이름이 여러 가게에 겹쳐 사용 안 함: %s %s",
                   name, tuple(sorted(nos)))

    return {**old, **current}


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
