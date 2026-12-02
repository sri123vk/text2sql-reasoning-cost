"""Multi-database question driver: the per-database barrier of run_concurrent.py, or work
stealing so no worker (and no GPU slot) idles while any database has questions left.

QuestionPool(by_db, mode)
  barrier  databases one at a time; all workers serve the current database and the next one
           starts only when every question of the current one has finished (today's
           run_concurrent.py with --parallel-dbs 1: the tail of each database idles workers)
  steal    a worker keeps its current database while it has queued questions (database
           affinity: warm prefix, warm DuckDB catalog), otherwise it moves to the database with
           the most queued questions per worker already on it. max_per_db caps the workers on
           one database (None: no cap; a capped database is still taken if nothing else is left)

Arrivals: closed loop (all questions available at start; workers pull) or open loop
(arrival_rate_per_min > 0: questions are released in a seeded shuffled order with Poisson
inter-arrival times, so question latency includes waiting for a worker).
"""
import random
import threading
import time
from collections import OrderedDict, deque


class QuestionPool:
    def __init__(self, by_db, mode="steal", max_per_db=None, arrival_rate_per_min=0.0, seed=0,
                 clock=time.monotonic):
        if mode not in ("steal", "barrier"):
            raise ValueError(mode)
        self.mode, self.max_per_db, self.clock = mode, max_per_db, clock
        self.order = list(by_db)
        self.queues = OrderedDict((d, deque()) for d in self.order)
        self.active = {d: 0 for d in self.order}     # questions of d being answered now
        self.workers_on = {d: 0 for d in self.order}
        self.remaining = sum(len(v) for v in by_db.values())
        self.cur = 0  # barrier mode: index of the current database
        self._cv = threading.Condition()
        self.t0 = clock()
        self.pending = deque()  # open loop: (release_time, db, task) not yet released
        if arrival_rate_per_min and arrival_rate_per_min > 0:
            rng = random.Random(seed)
            allq = [(d, t) for d, ts in by_db.items() for t in ts]
            rng.shuffle(allq)
            t = self.t0
            for d, task in allq:
                t += rng.expovariate(arrival_rate_per_min / 60.0)
                self.pending.append((t, d, task))
        else:
            for d, ts in by_db.items():
                for task in ts:
                    self.queues[d].append((self.t0, task))
        self.idle_s = 0.0  # summed time workers spent blocked in next() while work remained

    def _release_due(self, now):
        while self.pending and self.pending[0][0] <= now:
            t, d, task = self.pending.popleft()
            self.queues[d].append((t, task))

    def _pick_db(self, cur_db):
        if self.mode == "barrier":
            while self.cur < len(self.order):
                d = self.order[self.cur]
                if self.queues[d]:
                    return d
                if self.active[d] > 0 or any(p[1] == d for p in self.pending):
                    return None  # barrier: wait for the database's stragglers
                self.cur += 1
            return None
        if cur_db is not None and self.queues.get(cur_db):
            return cur_db
        cands = [d for d in self.order if self.queues[d]]
        if not cands:
            return None
        if self.max_per_db:
            under = [d for d in cands if self.workers_on[d] < self.max_per_db]
            cands = under or cands
        return max(cands, key=lambda d: (len(self.queues[d]) / (1 + self.workers_on[d]), -self.order.index(d)))

    def next(self, cur_db=None):
        """(db_id, task, arrival_time) or None when every question has been handed out."""
        with self._cv:
            t_block = None
            while True:
                now = self.clock()
                self._release_due(now)
                if self.remaining == 0:
                    return None
                d = self._pick_db(cur_db)
                if d is not None:
                    if t_block is not None:
                        self.idle_s += now - t_block
                    arr, task = self.queues[d].popleft()
                    self.remaining -= 1
                    self.active[d] += 1
                    if d != cur_db:
                        self.workers_on[d] += 1
                        if cur_db is not None and cur_db in self.workers_on:
                            self.workers_on[cur_db] = max(0, self.workers_on[cur_db] - 1)
                    return d, task, arr
                if t_block is None:
                    t_block = now
                wait = 0.5
                if self.pending:
                    wait = max(0.0, min(wait, self.pending[0][0] - now))
                self._cv.wait(wait)

    def done(self, db_id):
        with self._cv:
            self.active[db_id] -= 1
            self._cv.notify_all()

    def leave(self, db_id):
        with self._cv:
            if db_id in self.workers_on:
                self.workers_on[db_id] = max(0, self.workers_on[db_id] - 1)
            self._cv.notify_all()
