import argparse
import contextlib
import json
import pathlib
import platform
import sqlite3
import statistics
import sys
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from library import Library


class ReadOnlyLibrary(Library):
    def __init__(self, database):
        self.database = database.resolve(strict=True)
        self.host = platform.node()
        self.album_lock = threading.Lock()
        self.album_snapshot = None

    @contextlib.contextmanager
    def db(self):
        with contextlib.closing(sqlite3.connect(self.database.as_uri() + '?mode=ro', uri=True, timeout=20)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            yield db


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', type=pathlib.Path, required=True)
    parser.add_argument('--repeat', type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.repeat <= 30:
        parser.error('repeat must be between 1 and 30')
    library = ReadOnlyLibrary(args.database)
    status = library.status()
    result = {'photos': status['total'], 'favorites': status['favorite_total'], 'metadata': status['metadata'], 'repeats': args.repeat, 'queries_ms': {}}
    queries = {
        'photos_first': lambda: library.photos('', '', 0, 'timeline'),
        'photos_deep': lambda: library.photos('', '', max(0, status['total']-60), 'timeline'),
        'months': library.timeline,
        'status': library.status,
        'favorites_first': lambda: library.photos('', '', 0, 'timeline', favorites=True),
        'favorites_deep': lambda: library.photos('', '', max(0, status['favorite_total']-60), 'timeline', favorites=True),
        'favorites_months': lambda: library.timeline(favorites=True),
        'albums': library.album_view,
    }
    for name, query in queries.items():
        elapsed = []
        for _ in range(args.repeat):
            start = time.perf_counter()
            query()
            elapsed.append((time.perf_counter()-start)*1000)
        result['queries_ms'][name] = {'first': round(elapsed[0], 2), 'median': round(statistics.median(elapsed), 2), 'max': round(max(elapsed), 2)}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
