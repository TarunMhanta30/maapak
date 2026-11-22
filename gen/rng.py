"""Seeded random numbers that give the same sequence on every Python version.

Python only guarantees that ``random.Random(seed).random()`` produces the same sequence across
versions; helpers such as ``randint``, ``choice`` and ``shuffle`` may change. Every helper here is
built on ``random()`` alone, so a task rebuilt from its seed is identical on any machine.
"""
from __future__ import annotations

import hashlib
import math
import random
from typing import Sequence, TypeVar

T = TypeVar("T")


def derive_seed(*parts: object) -> int:
    """A 63-bit seed from any parts (stable: SHA-256 of their text)."""
    text = "|".join(str(p) for p in parts)
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big") >> 1


class StableRNG:
    def __init__(self, seed: int):
        self.seed = int(seed)
        self._r = random.Random(self.seed)

    def random(self) -> float:
        return self._r.random()

    def uniform(self, a: float, b: float) -> float:
        return a + (b - a) * self.random()

    def randint(self, a: int, b: int) -> int:
        """Integer in [a, b], both ends included."""
        if b < a:
            raise ValueError("empty range")
        return min(b, a + int(self.random() * (b - a + 1)))

    def chance(self, p: float) -> bool:
        return self.random() < p

    def choice(self, seq: Sequence[T]) -> T:
        if not seq:
            raise ValueError("empty sequence")
        return seq[min(len(seq) - 1, int(self.random() * len(seq)))]

    def shuffle(self, items: list) -> list:
        """Fisher-Yates in place; returns the list."""
        for i in range(len(items) - 1, 0, -1):
            j = self.randint(0, i)
            items[i], items[j] = items[j], items[i]
        return items

    def sample(self, seq: Sequence[T], k: int) -> list:
        pool = list(seq)
        self.shuffle(pool)
        return pool[:k]

    def normal(self, mu: float = 0.0, sigma: float = 1.0) -> float:
        u1 = max(self.random(), 1e-12)
        u2 = self.random()
        return mu + sigma * math.sqrt(-2.0 * math.log(u1)) * math.cos(2 * math.pi * u2)

    def child(self, *parts: object) -> "StableRNG":
        return StableRNG(derive_seed(self.seed, *parts))
