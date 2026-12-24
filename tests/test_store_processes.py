"""Tests with several real processes that write to one store at the same time."""

import multiprocessing
import tempfile
import unittest
from pathlib import Path

from doagent.core import FileSharedData, SqliteSharedData, new_record

WRITERS = 4
ROUNDS = 25


def _flush_often(folder, writer, start):
    """Write one record and flush, many times."""
    store = FileSharedData(folder)
    start.wait()
    for index in range(ROUNDS):
        store.write(new_record(actor=writer, kind="note", payload={"n": index}))
        store.flush()


def _write_groups(path, writer, start):
    """Write groups of two records, many times."""
    store = SqliteSharedData(path)
    start.wait()
    for index in range(ROUNDS):
        store.write_many([
            new_record(actor=writer, kind="note", payload={"n": index, "part": part})
            for part in range(2)
        ])
    store.close()


class StoreProcessTests(unittest.TestCase):
    def _start(self, target, path):
        """Start every writer at the same moment."""
        context = multiprocessing.get_context("spawn")
        start = context.Barrier(WRITERS + 1)
        workers = [
            context.Process(target=target, args=(str(path), f"w{index}", start))
            for index in range(WRITERS)
        ]
        for worker in workers:
            worker.start()
        start.wait(timeout=60)
        return workers

    def _finish(self, workers):
        for worker in workers:
            worker.join(timeout=120)
            self.assertEqual(worker.exitcode, 0)

    def test_file_flushes_keep_every_record(self):
        with tempfile.TemporaryDirectory() as folder:
            self._finish(self._start(_flush_often, folder))
            found = sorted(
                (record.actor, record.payload["n"]) for record in FileSharedData(folder).list()
            )
            expected = sorted((f"w{w}", n) for w in range(WRITERS) for n in range(ROUNDS))
            self.assertEqual(found, expected)

    def test_a_sqlite_reader_misses_nothing_while_others_write(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "store.sqlite"
            reader = SqliteSharedData(path)
            workers = self._start(_write_groups, path)
            seen, position = [], 0
            while any(worker.is_alive() for worker in workers):
                ids, position, _ = reader.ids_after(position, limit=3)
                seen.extend(ids)
            self._finish(workers)
            more = True
            while more:
                ids, position, more = reader.ids_after(position, limit=3)
                seen.extend(ids)
            records = list(reader.list())
            reader.close()
            self.assertEqual(seen, [record.id for record in records])
            self.assertEqual(len(seen), WRITERS * ROUNDS * 2)
            parts = [(r.actor, r.payload["n"], r.payload["part"]) for r in records]
            for first, second in zip(parts[::2], parts[1::2]):
                self.assertEqual((*first[:2], 1), second)


if __name__ == "__main__":
    unittest.main()
