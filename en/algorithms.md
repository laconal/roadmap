# Algorithms and Data Structures

Live coding (solving a problem in real time in front of an interviewer) is part of almost every Middle interview. Competitive-programming level isn't needed — what's needed is a confident level on easy/medium problems: choose the right data structure, estimate the complexity, write correct code and check edge cases. The same skills are needed at work: `x in list` inside a loop over 100 thousand elements is a real cause of slow endpoints. Each term is explained in parentheses at first use.

## Big-O — estimating complexity

**Big-O** describes how the running time (time complexity) or memory consumption (space complexity) of an algorithm grows as the input size `n` grows, discarding constants and lower-order terms.

| Complexity | Name | Example | n = 1,000,000 |
|---|---|---|---|
| O(1) | constant | `dict` access by key | 1 operation |
| O(log n) | logarithmic | binary search, B-Tree index (see [[database]]) | ~20 |
| O(n) | linear | a pass over a list | 10⁶ |
| O(n log n) | linearithmic | a good sort | ~2·10⁷ |
| O(n²) | quadratic | a nested loop over the same data | 10¹² — unacceptable |
| O(2ⁿ) | exponential | enumerating all subsets | only for n ≈ 20–25 |

A reference point for Python: roughly **10⁷ simple operations per second**. From this, given the problem's constraints, you can guess which complexity is expected:

| Constraint on n | Expected complexity |
|---|---|
| n ≤ 20 | O(2ⁿ), brute force |
| n ≤ 10³ | O(n²) |
| n ≤ 10⁵–10⁶ | O(n log n) or O(n) |
| n ≥ 10⁸ | O(log n) or O(1), math |

Concepts worth distinguishing:
- **Worst / average / best case**: lookup in a `dict` is O(1) on average, but O(n) in the worst case (if all keys have the same hash).
- **Amortized complexity** — the average cost of an operation over a long sequence: `list.append` sometimes requires copying the whole array, but on average it's O(1) (see [[python]] on overallocation).

### Complexity of operations on built-in Python structures

| Operation | `list` | `dict` / `set` | `collections.deque` |
|---|---|---|---|
| index access `a[i]` | O(1) | — | O(n) |
| `x in ...` | **O(n)** | **O(1)** | O(n) |
| append to the end | O(1)* | O(1)* | O(1) |
| add/remove at the beginning | **O(n)** | — | **O(1)** |
| remove from the middle | O(n) | O(1) | O(n) |
| sorting | O(n log n) | — | — |

\* amortized.

`heapq`: `heappush`/`heappop` — O(log n), `heapify` — O(n). `bisect.bisect_left` (binary search in a sorted list) — O(log n), but `bisect.insort` — O(n), since inserting into a list shifts elements.

**The most common mistake in real code** — a membership check against a list inside a loop:

```python
# O(n·m): a linear search through the list for each order
blocked_ids = [u.id for u in blocked_users]
result = [o for o in orders if o.user_id not in blocked_ids]

# O(n + m): one conversion to a set — and each check is O(1)
blocked_ids = {u.id for u in blocked_users}
result = [o for o in orders if o.user_id not in blocked_ids]
```

---

## Hash tables: the main tool

Most easy/medium problems are solved by replacing a nested loop with a `dict`/`set`: "remember what you've already seen".

```python
def two_sum(nums: list[int], target: int) -> tuple[int, int] | None:
    seen: dict[int, int] = {}            # value -> index
    for i, x in enumerate(nums):
        if target - x in seen:            # has the needed pair already appeared?
            return seen[target - x], i
        seen[x] = i
    return None
# O(n) instead of O(n²) enumeration of all pairs
```

```python
from collections import Counter, defaultdict

def is_anagram(a: str, b: str) -> bool:
    return Counter(a) == Counter(b)       # comparing character frequencies, O(n)

def group_anagrams(words: list[str]) -> list[list[str]]:
    groups: defaultdict[str, list[str]] = defaultdict(list)
    for w in words:
        groups["".join(sorted(w))].append(w)  # the sorted letters are the group's common key
    return list(groups.values())
```

## Two pointers

Two indices move along the array (toward each other or in the same direction), replacing the enumeration of pairs:

```python
def pair_with_sum_sorted(nums: list[int], target: int) -> tuple[int, int] | None:
    left, right = 0, len(nums) - 1        # the array is sorted
    while left < right:
        s = nums[left] + nums[right]
        if s == target:
            return left, right
        if s < target:
            left += 1                      # we need a larger sum — move the left one right
        else:
            right -= 1
    return None

def is_palindrome(s: str) -> bool:
    chars = [c.lower() for c in s if c.isalnum()]
    i, j = 0, len(chars) - 1
    while i < j:
        if chars[i] != chars[j]:
            return False
        i, j = i + 1, j - 1
    return True
```

## Sliding window

A subarray/substring `[start, i]` that expands to the right and shrinks from the left when a condition is violated. Each element enters and leaves the window at most once — O(n):

```python
def longest_unique_substring(s: str) -> int:
    last_seen: dict[str, int] = {}
    start = best = 0
    for i, ch in enumerate(s):
        if ch in last_seen and last_seen[ch] >= start:
            start = last_seen[ch] + 1      # a repeat inside the window — move the left boundary past it
        last_seen[ch] = i
        best = max(best, i - start + 1)
    return best
```

The same idea underlies a sliding window rate limiter (see [[api]], [[database]] on Redis Sorted Set).

## Prefix sums

`prefix[i]` — the sum of the first `i` elements; then the sum of any segment `[l, r)` is computed in O(1): `prefix[r] - prefix[l]`.

```python
def subarray_sum_equals_k(nums: list[int], k: int) -> int:
    """How many contiguous subarrays have sum k."""
    count: defaultdict[int, int] = defaultdict(int)
    count[0] = 1                           # the empty prefix
    prefix = result = 0
    for x in nums:
        prefix += x
        result += count[prefix - k]        # how many earlier prefixes give a segment with sum k
        count[prefix] += 1
    return result
```

## Binary search

Searching in sorted data in O(log n). The main source of errors is the boundaries ("off-by-one" errors). A reliable template is to maintain an **invariant** (a condition that holds on every iteration):

```python
def lower_bound(a: list[int], target: int) -> int:
    """The first index where a[i] >= target (or len(a) if there's none)."""
    lo, hi = 0, len(a)                     # the answer is always in the half-open interval [lo, hi]
    while lo < hi:
        mid = (lo + hi) // 2
        if a[mid] < target:
            lo = mid + 1                    # mid is definitely not the answer
        else:
            hi = mid                        # mid may be the answer
    return lo
# The standard library has the same thing: bisect.bisect_left(a, target)
```

**Binary search on the answer** — when we look for the minimal value at which a monotonic condition holds ("if x works, everything greater than x works too"):

```python
def min_capacity(weights: list[int], days: int) -> int:
    """The minimal capacity needed to ship the loads in order within `days` days."""
    def can_ship(cap: int) -> bool:
        need, load = 1, 0
        for w in weights:
            if load + w > cap:
                need, load = need + 1, 0
            load += w
        return need <= days

    lo, hi = max(weights), sum(weights)
    while lo < hi:
        mid = (lo + hi) // 2
        if can_ship(mid):
            hi = mid
        else:
            lo = mid + 1
    return lo
```

The same idea in practice: `git bisect` (see [[git]]) — a binary search through commit history.

## Stack and queue

**Stack (LIFO — Last In, First Out)** — an ordinary `list` with `append`/`pop`. Problems on nesting and "nearest previous":

```python
def is_valid_brackets(s: str) -> bool:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    for ch in s:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack

def next_greater(nums: list[int]) -> list[int]:
    """A monotonic stack: for each element — the nearest greater one to the right."""
    result = [-1] * len(nums)
    stack: list[int] = []                  # indices of elements whose answer hasn't been found yet
    for i, x in enumerate(nums):
        while stack and nums[stack[-1]] < x:
            result[stack.pop()] = x
        stack.append(i)
    return result
```

**Queue (FIFO — First In, First Out)** — `collections.deque` (not `list`: a list's `pop(0)` is O(n)). The basis of BFS (see graphs below).

## Linked lists

They come up in interviews less often than they used to, but the classics are worth knowing:

```python
class ListNode:
    def __init__(self, val: int, next: "ListNode | None" = None):
        self.val = val
        self.next = next

def reverse(head: ListNode | None) -> ListNode | None:
    prev = None
    while head:
        head.next, prev, head = prev, head, head.next   # reverse the pointer, move on
    return prev

def has_cycle(head: ListNode | None) -> bool:
    """Floyd's algorithm ("tortoise and hare"): the fast pointer catches up with the slow one if there's a cycle."""
    slow = fast = head
    while fast and fast.next:
        slow, fast = slow.next, fast.next.next
        if slow is fast:
            return True
    return False
```

## Trees

```python
from collections import deque

class TreeNode:
    def __init__(self, val: int, left=None, right=None):
        self.val, self.left, self.right = val, left, right

def max_depth(root: TreeNode | None) -> int:          # recursive DFS
    if root is None:
        return 0
    return 1 + max(max_depth(root.left), max_depth(root.right))

def level_order(root: TreeNode | None) -> list[list[int]]:  # BFS by level
    if root is None:
        return []
    result, queue = [], deque([root])
    while queue:
        level = []
        for _ in range(len(queue)):        # exactly as many nodes as there are on the current level
            node = queue.popleft()
            level.append(node.val)
            if node.left:
                queue.append(node.left)
            if node.right:
                queue.append(node.right)
        result.append(level)
    return result
```

- **Depth-first traversals (DFS — Depth-First Search)**: pre-order (node → left → right), in-order (left → node → right; for a BST it gives sorted order), post-order (left → right → node).
- **BST (Binary Search Tree)**: everything in the left subtree is less than the node, everything in the right is greater. Search is O(h), where h is the height: O(log n) for a balanced tree, O(n) for one "degenerated" into a list. Hence the point of **balanced** trees — and of B-Trees in DB indexes (see [[database]]).
- **Recursion in Python**: the default depth limit is ~1000 (`sys.getrecursionlimit()`). On deep structures, recursive DFS fails with `RecursionError` — rewrite it iteratively with an explicit stack.

## Heaps and top-k problems

**Heap** — a tree in which a parent is no greater than its children (a min-heap): the minimum is always on top, access is O(1), insertion/extraction is O(log n). In Python — the `heapq` module on top of an ordinary list, **min-heap only** (for a max-heap, values are pushed negated).

```python
import heapq

def top_k_frequent(words: list[str], k: int) -> list[str]:
    counts = Counter(words)
    return heapq.nlargest(k, counts, key=counts.get)   # O(n log k), not a full O(n log n) sort

def merge_sorted(lists: list[list[int]]) -> list[int]:
    """Merging k sorted lists — like combining sorted exports from shards."""
    heap = [(lst[0], i, 0) for i, lst in enumerate(lists) if lst]
    heapq.heapify(heap)
    result = []
    while heap:
        val, li, idx = heapq.heappop(heap)
        result.append(val)
        if idx + 1 < len(lists[li]):
            heapq.heappush(heap, (lists[li][idx + 1], li, idx + 1))
    return result
```

Practical uses: priority queues, time-based task schedulers (the nearest task is on top), "top 10 products" without sorting the whole catalog.

## Graphs

**Graph** — vertices and edges between them. Graphs are everywhere in the backend: task dependencies, migration order, INSERT order in a Unit of Work (see [[database]]), user relationship networks. The usual representation is an **adjacency list**: `dict[vertex, list[neighbors]]`.

```python
from collections import deque

def shortest_path_len(graph: dict[str, list[str]], start: str, goal: str) -> int:
    """BFS (Breadth-First Search): the shortest path in an unweighted graph."""
    visited = {start}
    queue = deque([(start, 0)])
    while queue:
        node, dist = queue.popleft()
        if node == goal:
            return dist
        for nxt in graph.get(node, []):
            if nxt not in visited:          # without visited — an infinite loop on a graph with cycles
                visited.add(nxt)
                queue.append((nxt, dist + 1))
    return -1
```

**Topological sort** — order the vertices so that each comes after everything it depends on (the order of executing tasks with dependencies, the order of building packages). Kahn's algorithm:

```python
def topo_sort(deps: dict[str, list[str]]) -> list[str]:
    """deps[x] = the list of things x depends on."""
    nodes = set(deps) | {d for ds in deps.values() for d in ds}
    indegree = {n: 0 for n in nodes}            # how many unfulfilled dependencies a vertex has
    dependents: defaultdict[str, list[str]] = defaultdict(list)
    for node, ds in deps.items():
        for d in ds:
            indegree[node] += 1
            dependents[d].append(node)
    queue = deque(n for n in nodes if indegree[n] == 0)
    order = []
    while queue:
        n = queue.popleft()
        order.append(n)
        for m in dependents[n]:
            indegree[m] -= 1
            if indegree[m] == 0:
                queue.append(m)
    if len(order) != len(nodes):
        raise ValueError("cycle detected")      # a circular dependency — ordering is impossible
    return order
```

**Dijkstra** — shortest paths in a graph with non-negative edge weights (using a heap):

```python
def dijkstra(graph: dict[str, list[tuple[str, int]]], start: str) -> dict[str, int]:
    dist = {start: 0}
    heap = [(0, start)]
    while heap:
        d, node = heapq.heappop(heap)
        if d > dist.get(node, float("inf")):
            continue                            # a stale entry in the heap
        for nxt, w in graph.get(node, []):
            nd = d + w
            if nd < dist.get(nxt, float("inf")):
                dist[nxt] = nd
                heapq.heappush(heap, (nd, nxt))
    return dist
```

## Sorting

Python's built-in sort is **Timsort**: O(n log n), **stable** (equal elements keep their original order), very fast on partially ordered data. You don't need to write your own sort in production code, but you do need to know how to use keys and stability:

```python
orders.sort(key=lambda o: (o.status, -o.total))   # by status, and within it — by descending total
# Stability lets you sort in several passes: first by the secondary key, then by the primary one
```

In an interview you may be asked about the principles of merge sort (divide and conquer, always O(n log n), O(n) memory) and quicksort (O(n log n) on average, O(n²) in the worst case, no extra memory).

## Intervals

A very "backend" topic: bookings, schedules, overlapping subscription periods (see [[practice]]).

```python
def merge_intervals(intervals: list[list[int]]) -> list[list[int]]:
    intervals.sort(key=lambda x: x[0])
    merged: list[list[int]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:       # overlaps with the last one — extend it
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged

def overlaps(a_start, a_end, b_start, b_end) -> bool:
    return a_start < b_end and b_start < a_end      # half-open intervals [start, end): the classic overlap check
```

In PostgreSQL the same thing is solved by range types and an `EXCLUDE USING gist` constraint — the DB itself won't let you create overlapping bookings (see [[database]] on GiST).

## Dynamic programming (DP)

Applicable when a problem breaks down into **overlapping subproblems** (the same subproblems occur many times) with **optimal substructure** (the optimal answer is built from the optimal answers of subproblems). Two approaches:

```python
from functools import lru_cache

# 1. Memoization (top-down): recursion + a cache of results
@lru_cache(maxsize=None)
def climb_stairs(n: int) -> int:
    """In how many ways can you climb n stairs taking steps of 1 or 2."""
    if n <= 2:
        return n
    return climb_stairs(n - 1) + climb_stairs(n - 2)

# 2. Tabulation (bottom-up): fill a table from small subproblems to large ones
def coin_change(coins: list[int], amount: int) -> int:
    """The minimal number of coins that make up amount (-1 if impossible)."""
    INF = float("inf")
    dp = [0] + [INF] * amount               # dp[a] — the minimum number of coins for sum a
    for a in range(1, amount + 1):
        for c in coins:
            if c <= a:
                dp[a] = min(dp[a], dp[a - c] + 1)
    return dp[amount] if dp[amount] != INF else -1
```

The train of thought for DP: (1) what the state `dp[i]` is; (2) how it's expressed through smaller states (the transition); (3) base cases; (4) the order of computation. At the Middle level, one-dimensional DP problems and classics like LCS (longest common subsequence — the basis of `diff` and text comparison utilities) are enough.

## Greedy algorithms and backtracking

- **Greedy algorithm** — at each step choose the locally best option. It doesn't always work (for `coin_change` with coins [1, 3, 4] and amount 6, greedy gives 4+1+1, while the optimum is 3+3), so you need to be able to explain **why** greed is correct in a particular problem. An example of correct greed: the maximum number of non-overlapping meetings — sort by end time and take each one that doesn't overlap with the previous.
- **Backtracking** — enumerating all options while pruning ones that obviously don't fit (all subsets, permutations, arrangements). Exponential complexity — only for small n.

```python
def subsets(nums: list[int]) -> list[list[int]]:
    result: list[list[int]] = []
    def backtrack(start: int, current: list[int]) -> None:
        result.append(current[:])
        for i in range(start, len(nums)):
            current.append(nums[i])         # choose
            backtrack(i + 1, current)       # explore
            current.pop()                   # undo the choice
    backtrack(0, [])
    return result
```

---

## Problems "with a backend flavor"

These come up often in interviews specifically for backend positions:

### LRU cache

```python
from collections import OrderedDict

class LRUCache:
    """get and put in O(1); on overflow the least recently used key is evicted."""
    def __init__(self, capacity: int):
        self.capacity = capacity
        self.data: OrderedDict[int, int] = OrderedDict()   # a hash table + a doubly linked list of order

    def get(self, key: int) -> int | None:
        if key not in self.data:
            return None
        self.data.move_to_end(key)          # mark as recently used
        return self.data[key]

    def put(self, key: int, value: int) -> None:
        self.data[key] = value
        self.data.move_to_end(key)
        if len(self.data) > self.capacity:
            self.data.popitem(last=False)   # remove the oldest one
```

The interviewer may ask for an implementation without `OrderedDict`: a `dict` (key → node) + your own doubly linked list. That's exactly how `functools.lru_cache` works (see [[python]]).

### Token bucket rate limiter

```python
import time

class TokenBucket:
    def __init__(self, rate: float, capacity: int):
        self.rate = rate                    # tokens per second
        self.capacity = capacity            # the maximum "burst"
        self.tokens = float(capacity)
        self.updated = time.monotonic()     # monotonic, not time.time(): doesn't jump when the system clock changes

    def allow(self) -> bool:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)  # refill "lazily", on access
        self.updated = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False
```

The interviewer's follow-up questions will almost certainly be: "what if there are several services?" (state in Redis, atomicity via Lua — see [[database]]), "what if Redis is unavailable?" (fail-open — let requests through — or fail-closed — reject them; the choice depends on what's worse for the business).

### Probabilistic structures (know the idea)

- **Bloom filter** — a compact structure for checking "the element is **definitely not** in the set / **possibly** in the set": false positives are possible, false negatives are not. Uses: not going to the DB/disk for keys that definitely don't exist (used inside Cassandra, RocksDB), checking "has this URL already been crawled".
- **HyperLogLog** — an approximate count of the number of unique elements (unique visitors per day) with an error of about 1% in a fixed ~12 KB of memory instead of storing all IDs. Available in Redis (`PFADD`/`PFCOUNT`).

---

## How to solve a problem in an interview

The interviewer evaluates not only the final code but also the reasoning:

1. **Clarify the problem**: input sizes, whether there can be empty/negative values/duplicates, what to return if there's no answer. This isn't a waste of time but part of the evaluation.
2. **Work through 1–2 examples by hand**, including an edge case.
3. **State the naive solution** and its complexity ("enumerating all pairs — O(n²)") — that's already a working result.
4. **Optimize**: what's being recomputed? Would a hash table, sorting, two pointers, a heap help?
5. **Write the code while reasoning out loud**. Clear variable names, no unnecessary "optimizing for characters".
6. **Test it by hand**: walk through the code on an example, check edge cases (empty input, one element, all the same).
7. **State the final complexity** in time and memory.

If you're stuck — say what you're thinking about: the interviewer often gives hints, and the ability to take a hint is also evaluated.

## How to prepare

- Solve problems **by topic** (first all the hash table problems, then two pointers, etc.), not at random — that's how patterns form.
- Reference points: the well-known **Blind 75** and **NeetCode 150** collections on LeetCode cover almost all the typical patterns. For the Middle level it's enough to confidently solve easy problems and most medium ones.
- Routine: 1–2 problems a day consistently is better than 20 problems over the weekend before an interview.
- If a problem wasn't solved in 30–40 minutes — study the solution, understand the **idea**, and a few days later solve it again on your own.
- Practice solving **without an IDE and autocompletion**, out loud — the way it will be in the interview.
