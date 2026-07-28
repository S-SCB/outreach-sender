import random
from datetime import datetime, timedelta
from app.services.jitter import apply_jitter

def test_jitter_within_bounds_both_directions():
    base = datetime(2026, 1, 1, 9, 0, 0)
    seen_signs = set()
    for seed in range(50):
        jittered, minutes = apply_jitter(base, rng=random.Random(seed))
        assert 15 <= abs(minutes) <= 30
        assert jittered == base + timedelta(minutes=minutes)
        seen_signs.add(minutes > 0)
    assert seen_signs == {True, False}
