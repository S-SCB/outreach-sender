import random
from datetime import datetime, timedelta

def apply_jitter(base_time: datetime, rng: random.Random | None = None) -> tuple[datetime, int]:
    rng = rng or random
    minutes = rng.randint(15, 30)
    if rng.random() < 0.5:
        minutes = -minutes
    return base_time + timedelta(minutes=minutes), minutes
