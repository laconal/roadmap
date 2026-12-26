# Алгоритмы и структуры данных

Live coding (решение задачи в реальном времени при интервьюере) есть почти на каждом собеседовании backend-разработчика. Олимпиадный уровень не нужен — нужен уверенный уровень задач easy/medium: выбрать правильную структуру данных, оценить сложность, написать корректный код и проверить граничные случаи. Те же навыки нужны и в работе: `x in list` внутри цикла по 100 тысячам элементов — реальная причина медленных эндпоинтов. Каждый термин поясняется в скобках при первом использовании.

## Big-O — оценка сложности

**Big-O (О-большое)** описывает, как растёт время работы (time complexity — временная сложность) или потребление памяти (space complexity — пространственная сложность) алгоритма при росте размера входных данных `n`, отбрасывая константы и младшие слагаемые.

| Сложность | Название | Пример | n = 1 000 000 |
|---|---|---|---|
| O(1) | константная | доступ к `dict` по ключу | 1 операция |
| O(log n) | логарифмическая | бинарный поиск, B-Tree индекс (см. [[databases/database\|database]]) | ~20 |
| O(n) | линейная | проход по списку | 10⁶ |
| O(n log n) | линейно-логарифмическая | хорошая сортировка | ~2·10⁷ |
| O(n²) | квадратичная | вложенный цикл по тем же данным | 10¹² — недопустимо |
| O(2ⁿ) | экспоненциальная | перебор всех подмножеств | только для n ≈ 20–25 |

Ориентир для Python: порядка **10⁷ простых операций в секунду**. Отсюда, по ограничениям задачи, можно догадаться, какая сложность ожидается:

| Ограничение на n | Ожидаемая сложность |
|---|---|
| n ≤ 20 | O(2ⁿ), перебор |
| n ≤ 10³ | O(n²) |
| n ≤ 10⁵–10⁶ | O(n log n) или O(n) |
| n ≥ 10⁸ | O(log n) или O(1), математика |

Понятия, которые стоит различать:
- **Худший / средний / лучший случай**: поиск в `dict` — O(1) в среднем, но O(n) в худшем (если у всех ключей одинаковый хэш).
- **Амортизированная сложность** — средняя стоимость операции на длинной последовательности: `list.append` иногда требует копирования всего массива, но в среднем O(1) (см. [[python]] про overallocation).

### Сложность операций встроенных структур Python

| Операция | `list` | `dict` / `set` | `collections.deque` |
|---|---|---|---|
| доступ по индексу `a[i]` | O(1) | — | O(n) |
| `x in ...` | **O(n)** | **O(1)** | O(n) |
| добавить в конец | O(1)* | O(1)* | O(1) |
| добавить/удалить в начале | **O(n)** | — | **O(1)** |
| удалить из середины | O(n) | O(1) | O(n) |
| сортировка | O(n log n) | — | — |

\* амортизированно.

`heapq`: `heappush`/`heappop` — O(log n), `heapify` — O(n). `bisect.bisect_left` (бинарный поиск в отсортированном списке) — O(log n), но `bisect.insort` — O(n), так как вставка в список сдвигает элементы.

**Самая частая ошибка в реальном коде** — проверка вхождения в списке внутри цикла:

```python
# O(n·m): для каждого заказа линейный поиск по списку
blocked_ids = [u.id for u in blocked_users]
result = [o for o in orders if o.user_id not in blocked_ids]

# O(n + m): одно преобразование в set — и каждая проверка O(1)
blocked_ids = {u.id for u in blocked_users}
result = [o for o in orders if o.user_id not in blocked_ids]
```

---

## Хэш-таблицы: главный инструмент

Большинство задач уровня easy/medium решаются заменой вложенного цикла на `dict`/`set`: "запомнить, что уже видели".

```python
def two_sum(nums: list[int], target: int) -> tuple[int, int] | None:
    seen: dict[int, int] = {}            # значение -> индекс
    for i, x in enumerate(nums):
        if target - x in seen:            # нужная пара уже встречалась?
            return seen[target - x], i
        seen[x] = i
    return None
# O(n) вместо O(n²) перебора всех пар
```

```python
from collections import Counter, defaultdict

def is_anagram(a: str, b: str) -> bool:
    return Counter(a) == Counter(b)       # сравнение частот символов, O(n)

def group_anagrams(words: list[str]) -> list[list[str]]:
    groups: defaultdict[str, list[str]] = defaultdict(list)
    for w in words:
        groups["".join(sorted(w))].append(w)  # отсортированные буквы — общий ключ группы
    return list(groups.values())
```

## Два указателя (two pointers)

Два индекса движутся по массиву (навстречу друг другу или в одну сторону), заменяя перебор пар:

```python
def pair_with_sum_sorted(nums: list[int], target: int) -> tuple[int, int] | None:
    left, right = 0, len(nums) - 1        # массив отсортирован
    while left < right:
        s = nums[left] + nums[right]
        if s == target:
            return left, right
        if s < target:
            left += 1                      # нужна сумма больше — двигаем левый вправо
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

## Скользящее окно (sliding window)

Подмассив/подстрока `[start, i]`, которая расширяется вправо и сужается слева при нарушении условия. Каждый элемент входит и выходит из окна не более одного раза — O(n):

```python
def longest_unique_substring(s: str) -> int:
    last_seen: dict[str, int] = {}
    start = best = 0
    for i, ch in enumerate(s):
        if ch in last_seen and last_seen[ch] >= start:
            start = last_seen[ch] + 1      # повтор внутри окна — сдвигаем левую границу за него
        last_seen[ch] = i
        best = max(best, i - start + 1)
    return best
```

Та же идея лежит в основе rate limiter'а со скользящим окном (см. [[api]], [[databases/database|database]] про Redis Sorted Set).

## Префиксные суммы (prefix sums)

`prefix[i]` — сумма первых `i` элементов; тогда сумма любого отрезка `[l, r)` считается за O(1): `prefix[r] - prefix[l]`.

```python
def subarray_sum_equals_k(nums: list[int], k: int) -> int:
    """Сколько непрерывных подмассивов имеют сумму k."""
    count: defaultdict[int, int] = defaultdict(int)
    count[0] = 1                           # пустой префикс
    prefix = result = 0
    for x in nums:
        prefix += x
        result += count[prefix - k]        # сколько раньше было префиксов, дающих отрезок с суммой k
        count[prefix] += 1
    return result
```

## Бинарный поиск

Поиск в отсортированных данных за O(log n). Основной источник ошибок — границы ("off-by-one", ошибка на единицу). Надёжный шаблон — держать **инвариант** (условие, верное на каждой итерации):

```python
def lower_bound(a: list[int], target: int) -> int:
    """Первый индекс, где a[i] >= target (или len(a), если такого нет)."""
    lo, hi = 0, len(a)                     # ответ всегда в полуинтервале [lo, hi]
    while lo < hi:
        mid = (lo + hi) // 2
        if a[mid] < target:
            lo = mid + 1                    # mid точно не ответ
        else:
            hi = mid                        # mid может быть ответом
    return lo
# В стандартной библиотеке то же самое: bisect.bisect_left(a, target)
```

**Бинарный поиск по ответу** — когда ищем минимальное значение, при котором выполняется монотонное условие ("если подходит x, подходит и всё больше x"):

```python
def min_capacity(weights: list[int], days: int) -> int:
    """Минимальная грузоподъёмность, чтобы перевезти грузы по порядку за days дней."""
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

Та же идея в практике: `git bisect` (см. [[devops/git|git]]) — бинарный поиск по истории коммитов.

## Стек и очередь

**Стек (stack, LIFO — Last In, First Out)** — обычный `list` с `append`/`pop`. Задачи на вложенность и "ближайший предыдущий":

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
    """Монотонный стек: для каждого элемента — ближайший больший справа."""
    result = [-1] * len(nums)
    stack: list[int] = []                  # индексы элементов, для которых ответ ещё не найден
    for i, x in enumerate(nums):
        while stack and nums[stack[-1]] < x:
            result[stack.pop()] = x
        stack.append(i)
    return result
```

**Очередь (queue, FIFO — First In, First Out)** — `collections.deque` (не `list`: `pop(0)` у списка — O(n)). Основа BFS (см. графы ниже).

## Связные списки

На собеседованиях встречаются реже, чем раньше, но классику стоит уметь:

```python
class ListNode:
    def __init__(self, val: int, next: "ListNode | None" = None):
        self.val = val
        self.next = next

def reverse(head: ListNode | None) -> ListNode | None:
    prev = None
    while head:
        head.next, prev, head = prev, head, head.next   # развернуть указатель, сдвинуться дальше
    return prev

def has_cycle(head: ListNode | None) -> bool:
    """Алгоритм Флойда ("черепаха и заяц"): быстрый указатель догонит медленный, если есть цикл."""
    slow = fast = head
    while fast and fast.next:
        slow, fast = slow.next, fast.next.next
        if slow is fast:
            return True
    return False
```

## Деревья

```python
from collections import deque

class TreeNode:
    def __init__(self, val: int, left=None, right=None):
        self.val, self.left, self.right = val, left, right

def max_depth(root: TreeNode | None) -> int:          # DFS рекурсивно
    if root is None:
        return 0
    return 1 + max(max_depth(root.left), max_depth(root.right))

def level_order(root: TreeNode | None) -> list[list[int]]:  # BFS по уровням
    if root is None:
        return []
    result, queue = [], deque([root])
    while queue:
        level = []
        for _ in range(len(queue)):        # ровно столько узлов, сколько на текущем уровне
            node = queue.popleft()
            level.append(node.val)
            if node.left:
                queue.append(node.left)
            if node.right:
                queue.append(node.right)
        result.append(level)
    return result
```

- **Обходы в глубину (DFS — Depth-First Search)**: pre-order (узел → левое → правое), in-order (левое → узел → правое; для BST даёт отсортированный порядок), post-order (левое → правое → узел).
- **BST (Binary Search Tree — двоичное дерево поиска)**: всё в левом поддереве меньше узла, всё в правом — больше. Поиск O(h), где h — высота: O(log n) для сбалансированного дерева, O(n) для "вырожденного" в список. Отсюда смысл **сбалансированных** деревьев — и B-Tree в индексах БД (см. [[databases/database|database]]).
- **Рекурсия в Python**: лимит глубины по умолчанию ~1000 (`sys.getrecursionlimit()`). На глубоких структурах рекурсивный DFS падает с `RecursionError` — переписывать итеративно через явный стек.

## Кучи (heaps) и задачи top-k

**Куча (heap)** — дерево, где родитель не больше потомков (min-heap): минимум всегда наверху, доступ O(1), добавление/извлечение O(log n). В Python — модуль `heapq` поверх обычного списка, **только min-heap** (для max-heap кладут значения с минусом).

```python
import heapq

def top_k_frequent(words: list[str], k: int) -> list[str]:
    counts = Counter(words)
    return heapq.nlargest(k, counts, key=counts.get)   # O(n log k), а не полная сортировка O(n log n)

def merge_sorted(lists: list[list[int]]) -> list[int]:
    """Слияние k отсортированных списков — как объединение отсортированных выгрузок из шардов."""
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

Практическое применение: очереди с приоритетом, планировщики задач по времени (ближайшая задача — наверху), "топ-10 товаров" без сортировки всего каталога.

## Графы

**Граф** — вершины и рёбра между ними. В backend графы повсюду: зависимости задач, порядок миграций, порядок INSERT'ов в Unit of Work (см. [[databases/database|database]]), сети связей пользователей. Обычное представление — **список смежности** (adjacency list): `dict[вершина, list[соседи]]`.

```python
from collections import deque

def shortest_path_len(graph: dict[str, list[str]], start: str, goal: str) -> int:
    """BFS (Breadth-First Search — поиск в ширину): кратчайший путь в графе без весов."""
    visited = {start}
    queue = deque([(start, 0)])
    while queue:
        node, dist = queue.popleft()
        if node == goal:
            return dist
        for nxt in graph.get(node, []):
            if nxt not in visited:          # без visited — бесконечный цикл на графе с циклами
                visited.add(nxt)
                queue.append((nxt, dist + 1))
    return -1
```

**Топологическая сортировка** — упорядочить вершины так, чтобы каждая шла после всех, от кого зависит (порядок выполнения задач с зависимостями, порядок сборки пакетов). Алгоритм Кана:

```python
def topo_sort(deps: dict[str, list[str]]) -> list[str]:
    """deps[x] = список того, от чего зависит x."""
    nodes = set(deps) | {d for ds in deps.values() for d in ds}
    indegree = {n: 0 for n in nodes}            # сколько у вершины невыполненных зависимостей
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
        raise ValueError("cycle detected")      # циклическая зависимость — упорядочить невозможно
    return order
```

**Дейкстра** — кратчайшие пути в графе с неотрицательными весами рёбер (через кучу):

```python
def dijkstra(graph: dict[str, list[tuple[str, int]]], start: str) -> dict[str, int]:
    dist = {start: 0}
    heap = [(0, start)]
    while heap:
        d, node = heapq.heappop(heap)
        if d > dist.get(node, float("inf")):
            continue                            # устаревшая запись в куче
        for nxt, w in graph.get(node, []):
            nd = d + w
            if nd < dist.get(nxt, float("inf")):
                dist[nxt] = nd
                heapq.heappush(heap, (nd, nxt))
    return dist
```

## Сортировка

Встроенная сортировка Python — **Timsort**: O(n log n), **стабильная** (stable — равные элементы сохраняют исходный порядок), очень быстрая на частично упорядоченных данных. Писать свою сортировку в рабочем коде не нужно, но нужно уметь пользоваться ключами и стабильностью:

```python
orders.sort(key=lambda o: (o.status, -o.total))   # по статусу, внутри — по убыванию суммы
# Стабильность позволяет сортировать в несколько проходов: сначала по второстепенному ключу, потом по главному
```

На собеседовании могут спросить принцип merge sort (разделяй и властвуй, O(n log n) всегда, O(n) памяти) и quicksort (в среднем O(n log n), в худшем O(n²), без доп. памяти).

## Интервалы

Очень "бэкендовая" тема: бронирования, расписания, пересечения периодов подписок (см. [[practice]]).

```python
def merge_intervals(intervals: list[list[int]]) -> list[list[int]]:
    intervals.sort(key=lambda x: x[0])
    merged: list[list[int]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:       # пересекается с последним — расширяем его
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged

def overlaps(a_start, a_end, b_start, b_end) -> bool:
    return a_start < b_end and b_start < a_end      # полуинтервалы [start, end): классическая проверка пересечения
```

В PostgreSQL то же самое решают диапазонные типы и ограничение `EXCLUDE USING gist` — БД сама не даст создать пересекающиеся бронирования (см. [[databases/database|database]] про GiST).

## Динамическое программирование (DP)

Применимо, когда задача разбивается на **перекрывающиеся подзадачи** (одни и те же подзадачи встречаются много раз) с **оптимальной подструктурой** (оптимальный ответ строится из оптимальных ответов подзадач). Два способа:

```python
from functools import lru_cache

# 1. Мемоизация (сверху вниз): рекурсия + кэш результатов
@lru_cache(maxsize=None)
def climb_stairs(n: int) -> int:
    """Сколькими способами подняться на n ступенек шагами по 1 или 2."""
    if n <= 2:
        return n
    return climb_stairs(n - 1) + climb_stairs(n - 2)

# 2. Табуляция (снизу вверх): заполняем таблицу от маленьких подзадач к большим
def coin_change(coins: list[int], amount: int) -> int:
    """Минимальное число монет, дающих amount (-1, если невозможно)."""
    INF = float("inf")
    dp = [0] + [INF] * amount               # dp[a] — минимум монет для суммы a
    for a in range(1, amount + 1):
        for c in coins:
            if c <= a:
                dp[a] = min(dp[a], dp[a - c] + 1)
    return dp[amount] if dp[amount] != INF else -1
```

Ход мысли при DP: (1) что такое состояние `dp[i]`; (2) как оно выражается через меньшие состояния (переход); (3) базовые случаи; (4) порядок вычисления. Для начала достаточно задач одномерного DP и классики вроде LCS (наибольшая общая подпоследовательность — на этом построены `diff` и утилиты сравнения текстов).

## Жадные алгоритмы (greedy) и перебор с возвратом (backtracking)

- **Жадный алгоритм** — на каждом шаге выбирать локально лучший вариант. Работает не всегда (для `coin_change` с монетами [1, 3, 4] и суммой 6 жадный даст 4+1+1, а оптимум — 3+3), поэтому нужно уметь объяснить, **почему** жадность корректна в конкретной задаче. Пример корректной жадности: максимальное число непересекающихся встреч — сортировать по времени окончания и брать каждую, что не пересекается с предыдущей.
- **Backtracking** — перебор всех вариантов с отсечением заведомо неподходящих (все подмножества, перестановки, расстановки). Экспоненциальная сложность — только для маленьких n.

```python
def subsets(nums: list[int]) -> list[list[int]]:
    result: list[list[int]] = []
    def backtrack(start: int, current: list[int]) -> None:
        result.append(current[:])
        for i in range(start, len(nums)):
            current.append(nums[i])         # выбрать
            backtrack(i + 1, current)       # исследовать
            current.pop()                   # отменить выбор
    backtrack(0, [])
    return result
```

---

## Задачи "с бэкенд-оттенком"

Часто встречаются на собеседованиях именно на backend-позиции:

### LRU-кэш

```python
from collections import OrderedDict

class LRUCache:
    """get и put за O(1); при переполнении вытесняется давно не использованный ключ."""
    def __init__(self, capacity: int):
        self.capacity = capacity
        self.data: OrderedDict[int, int] = OrderedDict()   # хэш-таблица + двусвязный список порядка

    def get(self, key: int) -> int | None:
        if key not in self.data:
            return None
        self.data.move_to_end(key)          # отметить как недавно использованный
        return self.data[key]

    def put(self, key: int, value: int) -> None:
        self.data[key] = value
        self.data.move_to_end(key)
        if len(self.data) > self.capacity:
            self.data.popitem(last=False)   # удалить самый старый
```

Интервьюер может попросить реализацию без `OrderedDict`: `dict` (ключ → узел) + собственный двусвязный список. Именно так устроен `functools.lru_cache` (см. [[python]]).

### Token bucket rate limiter

```python
import time

class TokenBucket:
    def __init__(self, rate: float, capacity: int):
        self.rate = rate                    # токенов в секунду
        self.capacity = capacity            # максимальный "всплеск"
        self.tokens = float(capacity)
        self.updated = time.monotonic()     # monotonic, а не time.time(): не прыгает при смене системных часов

    def allow(self) -> bool:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)  # пополнение "лениво", при обращении
        self.updated = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False
```

Дополнительные вопросы интервьюера почти наверняка будут: "а если сервисов несколько?" (состояние в Redis, атомарность через Lua — см. [[databases/database|database]]), "а если Redis недоступен?" (fail-open — пропускать — или fail-closed — отказывать; выбор зависит от того, что хуже для бизнеса).

### Вероятностные структуры (знать идею)

- **Bloom filter (фильтр Блума)** — компактная структура для проверки "элемент **точно не** во множестве / **возможно** во множестве": ложноположительные ответы возможны, ложноотрицательные — нет. Применение: не ходить в БД/на диск за ключами, которых заведомо нет (используется внутри Cassandra, RocksDB), проверка "этот URL уже обходили".
- **HyperLogLog** — приблизительный подсчёт количества уникальных элементов (уникальные посетители за день) с погрешностью около 1% в фиксированных ~12 КБ памяти вместо хранения всех ID. Есть в Redis (`PFADD`/`PFCOUNT`).

---

## Как решать задачу на собеседовании

Интервьюер оценивает не только итоговый код, но и ход рассуждений:

1. **Уточнить условие**: размеры входных данных, могут ли быть пустые/отрицательные значения/дубликаты, что вернуть, если ответа нет. Это не трата времени, а часть оценки.
2. **Разобрать 1–2 примера вручную**, включая граничный.
3. **Озвучить наивное решение** и его сложность ("перебор всех пар — O(n²)") — это уже рабочий результат.
4. **Оптимизировать**: что повторно вычисляется? Поможет ли хэш-таблица, сортировка, два указателя, куча?
5. **Писать код, рассуждая вслух**. Понятные имена переменных, без лишней "оптимизации по символам".
6. **Протестировать своими руками**: пройти код на примере, проверить граничные случаи (пустой ввод, один элемент, все одинаковые).
7. **Назвать итоговую сложность** по времени и памяти.

Если застряли — сказать, о чём думаете: интервьюер часто подсказывает, и умение принять подсказку тоже оценивается.

## Как готовиться

- Решать задачи **по темам** (сначала все задачи на хэш-таблицы, потом на два указателя и т.д.), а не случайно — так формируются шаблоны.
- Ориентиры: известные подборки **Blind 75** и **NeetCode 150** на LeetCode покрывают почти все типовые паттерны. Для большинства собеседований достаточно уверенно решать easy и большую часть medium.
- Режим: 1–2 задачи в день стабильно лучше, чем 20 задач за выходные перед собеседованием.
- Если задача не решилась за 30–40 минут — разобрать решение, понять **идею**, и через несколько дней решить её снова самостоятельно.
- Тренировать решение **без IDE и автодополнения**, вслух — так, как будет на собеседовании.
