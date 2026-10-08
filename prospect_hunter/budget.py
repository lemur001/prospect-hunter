"""Spending is enforced here, not in instructions: a paid stage asks before it spends and records what it spent."""
import json
import os
import threading
import time


class BudgetExceeded(Exception):
    pass


class Budget:
    """Thread-safe: when paid calls run in parallel (one per state), each check() reserves its estimate until the same
    thread's charge() records the real cost, so parallel calls can't jointly go past the approved amount."""

    def __init__(self, run_dir, approved_usd):
        self.path = os.path.join(run_dir, "spend.json")
        self.approved = float(approved_usd or 0)
        self.log = json.load(open(self.path)) if os.path.exists(self.path) else {"entries": []}
        self._lock = threading.Lock()
        self._reserved = 0.0
        self._mine = threading.local()

    @property
    def spent(self):
        return round(sum(e["usd"] for e in self.log["entries"]), 4)

    @property
    def remaining(self):
        return round(self.approved - self.spent - self._reserved, 4)

    def check(self, stage, estimate_usd):
        """Raise unless the estimate fits in what is left of the approved budget; otherwise reserve it."""
        with self._lock:
            self._release()
            if estimate_usd > self.remaining + 1e-9:
                raise BudgetExceeded(f"{stage}: needs ~${estimate_usd:.3f}, budget left ${self.remaining:.3f} "
                                     f"(approved ${self.approved:.2f}, spent ${self.spent:.3f})")
            self._reserved += estimate_usd
            self._mine.held = estimate_usd

    def _release(self):
        held = getattr(self._mine, "held", 0.0)
        self._reserved = max(0.0, self._reserved - held)
        self._mine.held = 0.0

    def charge(self, stage, usd, note=""):
        with self._lock:
            self._release()
            self.log["entries"].append({"stage": stage, "usd": round(float(usd or 0), 5), "note": note,
                                        "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
            json.dump(self.log, open(self.path, "w"), indent=1)
