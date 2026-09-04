import logging
import random
from pathlib import Path

ENGINEER_DIR = Path(__file__).resolve().parent
COST_LOG = ENGINEER_DIR / "cost_log.md"
DAILY_BUDGET = 5.0  # USD (simulated API spend — not an x402 rail)


def monitor_costs():
    # Simulate usage (in a real scenario, fetch usage from APIs)
    usage = random.uniform(0.1, 0.8)

    with COST_LOG.open("a", encoding="utf-8") as f:
        f.write(f"Usage tracked: ${usage:.2f}\n")
    
    if usage > 0.7:
        print("ALERT: High cost detected.")
        # Trigger same escalation logic as sentinel
        
if __name__ == "__main__":
    monitor_costs()
