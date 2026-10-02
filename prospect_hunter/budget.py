"""Spending is enforced here, not in instructions: a paid stage asks before it spends and records what it spent."""
import json
import os
import time


class BudgetExceeded(Exception):
    pass


class Budget:
    def __init__(self, run_dir, approved_usd):
        self.path = os.path.join(run_dir, "spend.json")
        self.approved = float(approved_usd or 0)
        self.log = json.load(open(self.path)) if os.path.exists(self.path) else {"entries": []}

    @property
    def spent(self):
        return round(sum(e["usd"] for e in self.log["entries"]), 4)

    @property
    def remaining(self):
        return round(self.approved - self.spent, 4)

    def check(self, stage, estimate_usd):
        """Raise unless the estimate fits in what is left of the approved budget."""
        if estimate_usd > self.remaining + 1e-9:
            raise BudgetExceeded(f"{stage}: needs ~${estimate_usd:.3f}, budget left ${self.remaining:.3f} "
                                 f"(approved ${self.approved:.2f}, spent ${self.spent:.3f})")

    def charge(self, stage, usd, note=""):
        self.log["entries"].append({"stage": stage, "usd": round(float(usd or 0), 5), "note": note,
                                    "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        json.dump(self.log, open(self.path, "w"), indent=1)
