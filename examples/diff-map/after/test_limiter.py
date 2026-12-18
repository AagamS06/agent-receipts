from limiter import TokenBucket


def test_burst_is_capped() -> None:
    bucket = TokenBucket(rate=1, capacity=2)
    bucket.refill(60)
    assert [bucket.take() for _ in range(3)] == [True, True, False]
