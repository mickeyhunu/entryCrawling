import unittest

from entry_db import (
    INSERT_ALLDAY, INSERT_TODAY, SELECT_STORES, build_store_map, load_store_map, save_entries,
)


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        self.conn.calls.append((sql, None))

    def fetchall(self):
        return self.conn.records

    def executemany(self, sql, params):
        if self.conn.fail:
            raise RuntimeError("db error")
        self.conn.calls.append((sql, list(params)))


class FakeConn:
    def __init__(self, fail=False, records=()):
        self.fail = fail
        self.records = list(records)
        self.calls = []
        self.committed = self.rolled_back = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


ROWS = [{"storeNo": 100, "workerName": "가희"}, {"storeNo": 101, "workerName": "채빈"}]


class SaveEntriesTest(unittest.TestCase):
    def test_inserts_into_both_tables_and_commits(self):
        conn = FakeConn()
        self.assertEqual(save_entries(ROWS, conn), 2)
        expected = [(100, "가희"), (101, "채빈")]
        self.assertEqual(conn.calls, [(INSERT_TODAY, expected), (INSERT_ALLDAY, expected)])
        self.assertTrue(conn.committed)

    def test_rolls_back_on_error(self):
        conn = FakeConn(fail=True)
        with self.assertRaises(RuntimeError):
            save_entries(ROWS, conn)
        self.assertTrue(conn.rolled_back)
        self.assertFalse(conn.committed)

    def test_no_rows_is_noop(self):
        conn = FakeConn()
        self.assertEqual(save_entries([], conn), 0)
        self.assertEqual(conn.calls, [])


class StoreMapTest(unittest.TestCase):
    def test_store_name_and_comma_separated_old_names(self):
        mapping = build_store_map([
            (1, "달토", None),
            (6, "제우스", "다소다,줄리아나"),
            (100, "바빌론", "타이밍, 어게인"),
            (7, " 쎄미 ", ""),
        ])
        self.assertEqual(mapping, {
            "달토": 1, "제우스": 6, "다소다": 6, "줄리아나": 6,
            "바빌론": 100, "타이밍": 100, "어게인": 100, "쎄미": 7,
        })

    def test_name_shared_by_two_stores_is_dropped(self):
        with self.assertLogs("entry_db", "WARNING"):
            mapping = build_store_map([(1, "가게A", "아우라"), (2, "가게B", "아우라,굿데이"),
                                       (3, "가게C", "아우라")])
        self.assertEqual(mapping, {"가게A": 1, "가게B": 2, "굿데이": 2, "가게C": 3})

    def test_load_store_map_reads_info_store(self):
        conn = FakeConn(records=[(2, "엘리트", "사라있네")])
        self.assertEqual(load_store_map(conn), {"엘리트": 2, "사라있네": 2})
        self.assertEqual(conn.calls, [(SELECT_STORES, None)])


if __name__ == "__main__":
    unittest.main()
