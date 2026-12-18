"""A tiny token bucket (fictional example code)."""


class TokenBucket:
    def __init__(self, rate: float, capacity: float) -> None:
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity

    def refill(self, seconds: float) -> None:
        self.tokens = min(self.capacity, self.tokens + self.rate * seconds)

    def take(self) -> bool:
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True
