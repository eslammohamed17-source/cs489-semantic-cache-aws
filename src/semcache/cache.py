"""Cache implementations shared by the live service and the experiments.

* ExactMatchCache  - baseline: reuse an answer only when the normalized prompt text is identical.
* SemanticCache    - proposed: reuse an answer when the cosine similarity between the new prompt's
                     embedding and the nearest cached prompt is >= threshold (FAISS inner-product
                     search on L2-normalized vectors).

Both support a bounded capacity with LRU, LFU or FIFO eviction. A logical clock (one tick per
cache operation) is used for recency, so experiments are deterministic.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field

import faiss
import numpy as np

from .textnorm import exact_key

POLICIES = ("lru", "lfu", "fifo")


@dataclass
class Entry:
    id: int
    prompt: str
    response: str
    created: int
    last_access: int
    hits: int = 0
    meta: dict = field(default_factory=dict)


@dataclass
class LookupResult:
    hit: bool
    similarity: float | None  # similarity to the nearest cached prompt (None if cache empty)
    entry: Entry | None       # the matched entry on a hit, the nearest entry on a miss
    search_ms: float


class BaseCache:
    def __init__(self, capacity: int | None = None, policy: str = "lru"):
        policy = policy.lower()
        if policy not in POLICIES:
            raise ValueError(f"policy must be one of {POLICIES}")
        self.capacity = capacity if capacity and capacity > 0 else None
        self.policy = policy
        self.entries: dict[int, Entry] = {}
        self._order: OrderedDict[int, None] = OrderedDict()  # LRU: recency order, FIFO: insertion
        self._clock = 0
        self._next_id = 0
        self.evictions = 0
        self._lock = threading.RLock()

    def __len__(self) -> int:
        return len(self.entries)

    def _tick(self) -> int:
        self._clock += 1
        return self._clock

    def _touch(self, e: Entry) -> None:
        e.hits += 1
        e.last_access = self._tick()
        if self.policy == "lru":
            self._order.move_to_end(e.id)

    def _choose_victim(self) -> int:
        if self.policy in ("lru", "fifo"):
            return next(iter(self._order))
        # LFU: fewest hits; ties broken by least recent access
        return min(self.entries.values(), key=lambda e: (e.hits, e.last_access)).id

    def _add_entry(self, prompt: str, response: str, meta: dict | None) -> Entry:
        if self.capacity is not None:
            while len(self.entries) >= self.capacity:
                self._remove(self._choose_victim())
                self.evictions += 1
        now = self._tick()
        e = Entry(self._next_id, prompt, response, now, now, 0, dict(meta or {}))
        self._next_id += 1
        self.entries[e.id] = e
        self._order[e.id] = None
        return e

    def _remove(self, eid: int) -> None:
        e = self.entries.pop(eid)
        self._order.pop(eid, None)
        self._remove_from_index(e)

    def _remove_from_index(self, e: Entry) -> None:  # overridden
        pass

    def clear(self) -> None:
        with self._lock:
            for eid in list(self.entries):
                self._remove(eid)
            self.evictions = 0


class ExactMatchCache(BaseCache):
    def __init__(self, capacity: int | None = None, policy: str = "lru"):
        super().__init__(capacity, policy)
        self._keys: dict[str, int] = {}

    def lookup(self, prompt: str) -> LookupResult:
        t = time.perf_counter()
        with self._lock:
            eid = self._keys.get(exact_key(prompt))
            if eid is not None:
                e = self.entries[eid]
                self._touch(e)
                return LookupResult(True, 1.0, e, (time.perf_counter() - t) * 1e3)
            return LookupResult(False, None, None, (time.perf_counter() - t) * 1e3)

    def insert(self, prompt: str, response: str, meta: dict | None = None) -> Entry:
        with self._lock:
            key = exact_key(prompt)
            if key in self._keys:  # already cached (e.g. concurrent miss) - refresh answer
                e = self.entries[self._keys[key]]
                e.response = response
                return e
            e = self._add_entry(prompt, response, meta)
            e.meta["_key"] = key
            self._keys[key] = e.id
            return e

    def _remove_from_index(self, e: Entry) -> None:
        self._keys.pop(e.meta.get("_key"), None)


class SemanticCache(BaseCache):
    def __init__(self, dim: int, threshold: float = 0.8, capacity: int | None = None,
                 policy: str = "lru"):
        super().__init__(capacity, policy)
        self.dim = dim
        self.threshold = float(threshold)
        self.index = faiss.IndexIDMap2(faiss.IndexFlatIP(dim))

    @staticmethod
    def _as_row(vec) -> np.ndarray:
        return np.ascontiguousarray(np.asarray(vec, dtype=np.float32).reshape(1, -1))

    def lookup(self, vec) -> LookupResult:
        t = time.perf_counter()
        with self._lock:
            if self.index.ntotal == 0:
                return LookupResult(False, None, None, (time.perf_counter() - t) * 1e3)
            D, I = self.index.search(self._as_row(vec), 1)
            sim, eid = float(D[0, 0]), int(I[0, 0])
            e = self.entries.get(eid)
            if e is not None and sim >= self.threshold:
                self._touch(e)
                return LookupResult(True, sim, e, (time.perf_counter() - t) * 1e3)
            return LookupResult(False, sim, e, (time.perf_counter() - t) * 1e3)

    def insert(self, prompt: str, vec, response: str, meta: dict | None = None) -> Entry:
        with self._lock:
            e = self._add_entry(prompt, response, meta)
            self.index.add_with_ids(self._as_row(vec), np.array([e.id], dtype=np.int64))
            return e

    def _remove_from_index(self, e: Entry) -> None:
        self.index.remove_ids(np.array([e.id], dtype=np.int64))
