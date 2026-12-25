"""How a prediction is scored. Plain calculations, no database access."""

# In order, so that neighbours in this list are adjacent buckets.
BUCKETS = ("0-5", "6-10", "11+")

EXACT_POINTS = 10
ADJACENT_POINTS = 3


def bucket_for(runs: int) -> str:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def points_for(predicted: str, runs: int) -> int:
    distance = abs(BUCKETS.index(predicted) - BUCKETS.index(bucket_for(runs)))
    return {0: EXACT_POINTS, 1: ADJACENT_POINTS}.get(distance, 0)
