import os
import time

import psycopg

while True:
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("select 1 from demo limit 1")
    time.sleep(5)
