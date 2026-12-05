import concurrent.futures,tempfile,threading,unittest
from pathlib import Path
from . import auth
class Throttle(unittest.TestCase):
    def test_concurrent_limit(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'control.sqlite';db=auth.dbopen(path);auth.init(db)
            barrier=threading.Barrier(12)
            def attempt(_):
                c=auth.dbopen(path)
                try:
                    barrier.wait(timeout=5)
                    try:auth.throttle(c,'parallel',4);return 200
                    except auth.Denied as e:return e.status
                finally:c.close()
            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:res=list(ex.map(attempt,range(12)))
            self.assertEqual((res.count(200),res.count(429)),(4,8))
            self.assertEqual(db.execute('SELECT count(*) FROM attempts').fetchone()[0],4)
            db.close()
