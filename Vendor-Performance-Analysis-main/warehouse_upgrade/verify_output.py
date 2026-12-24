import argparse, sqlite3
from pathlib import Path
from etl import verify
p=argparse.ArgumentParser()
p.add_argument("--db", required=True, type=Path)
a=p.parse_args()
with sqlite3.connect(a.db.resolve().as_uri()+"?mode=ro",uri=True) as db:
    print(verify(db))
