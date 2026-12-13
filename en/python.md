# 1. The Programming Language (Python)

A Middle should not just write Python code, but understand how the language works "under the hood" and why it behaves the way it does. This file is an in-depth version: besides the basic concepts, it covers the internals of CPython (the reference implementation of Python, written in C — it's what people usually mean when they simply say "Python"), less obvious mechanisms and typical Middle/Middle+ interview questions. Each special term is explained in parentheses at first use.

## Python Core: data types, collections, iterators, generators

### Data types and the CPython object model

Python divides types into **mutable** and **immutable**:

- Immutable (the value of the object can't be changed after creation; you can only create a new object): `int`, `float`, `str`, `tuple`, `frozenset`, `bytes`
- Mutable (the value can be changed "in place", without creating a new object): `list`, `dict`, `set`, `bytearray`

Every object in CPython is a `PyObject` structure (the basic C-level header that every Python object has), containing at least:
- a reference count (`ob_refcnt`) — how many places in the program currently refer to this object; used for reference counting (see the section on garbage collection);
- a pointer to the type (`ob_type`) — that's why `type(x)` is fast, O(1) (the execution time doesn't depend on the size of the data);
- the object's data itself.

```python
import sys
print(sys.getsizeof(42))        # 28 bytes — even a small number isn't "free" in terms of memory
print(sys.getsizeof("abc"))     # the overhead of the object header (PyObject) is added to any value
```

**Identity vs equality**: `is` compares the identity of objects (literally — whether the address in memory matches, that is, whether it's the same object), `==` calls the `__eq__` method and compares values. A common mistake is comparing with `is` where `==` is what's meant:

```python
a = 1000
b = 1000
print(a is b)   # False (as a rule) — these are two different objects with the same value
print(a == b)   # True — the values are equal
```

**Small int caching and string interning**: CPython creates and caches in advance (keeps one instance for reuse) the integers from -5 to 256 as singleton objects (objects that exist in a single instance for the whole process), and interns some strings (variable identifiers, short literals) — so `is` may unexpectedly return `True` for them, although formally this is an implementation detail, not a language guarantee:

```python
x = 100
y = 100
print(x is y)   # True — both names refer to the same cached object from -5..256

s1 = "hello"
s2 = "hello"
print(s1 is s2)  # True — an interned string literal: one object for all identical string literals
```

You must not rely on this behavior in code (it's not specified by the language, only by CPython's behavior) — always use `==` to compare values.

**Hashability (an object's ability to have a stable `hash()`, required for use as a dictionary key/set element) and immutability**: the `__hash__`/`__eq__` contract requires that if `a == b`, then `hash(a) == hash(b)`. That's why mutable objects (`list`, `dict`) don't implement `__hash__` — if an object could be changed after being placed into a dictionary as a key, its hash would "drift away" from the position in the hash table (a data structure for fast lookup by key by computing a numeric "fingerprint" of the value) where it physically sits, and the object would become impossible to find.

### Collections: internal structure

| Collection | Internal structure | Access by index/key | Insertion at the beginning/arbitrary position |
|---|---|---|---|
| `list` | a dynamic array with overallocation (allocating memory "with a reserve" in advance) | O(1) | O(n) |
| `dict` | an open-addressing (a method of resolving collisions in a hash table) hash table + a compact array for order | O(1) amortized (on average, accounting for rare expensive operations) | O(1) for insertion by key |
| `set` | a hash table (like dict, but without values — only keys) | O(1) membership check | — |
| `deque` (double-ended queue, "deck") | a doubly linked list of fixed-size blocks | O(n) by index | O(1) at both ends |

**list**: on `append()`, the list allocates memory "with a reserve" (overallocation — more than is needed right now, so as not to reallocate memory for every new element), which is why `append` is an amortized O(1) operation (fast on average, although occasionally, when the reserve runs out, it requires a more expensive reallocation — allocating a new, larger chunk of memory and copying). But `insert(0, x)` (insertion at the beginning) or `pop(0)` (removing the first element) is O(n), since all the other elements are physically shifted in memory. If you need frequent work with both ends of a sequence, use `collections.deque`.

**dict**: since Python 3.6+ (guaranteed by the language since 3.7), dictionaries preserve the insertion order of elements. This was achieved through the "compact dict" — a separate dense array of `(hash, key, value)` in insertion order, plus a sparse (with "empty slots") hash table that stores only indices into this dense array, not the data itself. This design both sped up iteration (traversing all elements) and reduced memory consumption compared to the old dict implementation (before Python 3.6).

```python
from collections import defaultdict, Counter, deque, namedtuple, ChainMap

groups = defaultdict(list)  # defaultdict: a dictionary that itself creates a default value for a missing key
groups["python"].append("fastapi")  # no need to check whether the key exists — list() is created automatically

counts = Counter(["a", "b", "a", "c", "a"])  # Counter: a specialized counting dictionary
# Counter({'a': 3, 'b': 1, 'c': 1})
counts.most_common(2)  # [('a', 3), ('b', 1)] — the 2 most frequent elements

queue = deque(maxlen=3)  # a size-limited queue — old elements are pushed out by new ones automatically

# ChainMap — combines several dicts into one logical layer WITHOUT copying data
config = ChainMap(user_overrides, defaults)  # lookup goes first to user_overrides, then to defaults
```

### Iterators: the protocol and `itertools`

An **iterator** is an object implementing the protocol (here: a mandatory set of methods) of `__iter__` (returns `self`) and `__next__` (returns the next element or raises the `StopIteration` exception, signaling the end of the sequence). The `for` loop is syntactic sugar (a simplified notation hiding more verbose code) for:

```python
# for x in iterable: ...
# is equivalent to:
it = iter(iterable)       # we get an iterator via the built-in iter() function
while True:
    try:
        x = next(it)       # the built-in next() function calls the iterator's __next__
    except StopIteration:
        break
    ...
```

**Iterable vs Iterator** — the key difference: an iterable is an object that has `__iter__`, and each call to `iter()` on it returns a *new* iterator starting from the beginning (that's why a `list` can be looped over with `for` many times in a row). An iterator is a one-shot object: it stores the current position and after a full pass is "exhausted" — a repeated traversal gives an empty result:

```python
class CountUp:
    def __init__(self, limit):
        self.limit = limit

    def __iter__(self):
        self.current = 0  # a new iterator starts from 0 on each iter() call
        return self

    def __next__(self):
        if self.current >= self.limit:
            raise StopIteration
        self.current += 1
        return self.current
```

The `itertools` module is the standard toolkit for lazy (computing values on demand rather than all at once) combinations of iterators without creating intermediate lists in memory:

```python
from itertools import islice, chain, groupby, tee, zip_longest

islice(infinite_gen(), 5)             # take the first 5 elements without materializing (building in memory) the whole sequence
chain(list1, list2, list3)            # combine several iterables into one stream lazily, without copying
groupby(sorted_data, key=lambda x: x.category)  # grouping adjacent elements (requires prior sorting by the same key!)
tee(iterator, 2)                      # a "fork" of one iterator into two independent ones (each can be traversed separately)
```

### Generators: the coroutine protocol before async/await

```python
def count_up(limit):
    current = 0
    while current < limit:
        current += 1
        yield current   # yield — suspends the function and returns a value, preserving all local state
```

**`send()`, `throw()`, `close()`** — generators aren't just "lazy lists" but full-fledged coroutines (a coroutine is a function whose execution can be suspended and resumed, unlike an ordinary function, which runs from start to finish in one call) that can receive values from the outside while they run:

```python
def echo():
    while True:
        received = yield          # suspension; waiting for a value passed via send()
        print(f"got: {received}")

gen = echo()
next(gen)          # advance execution to the first yield
gen.send("hello")  # got: hello — send a value into the generator; execution continues after yield
gen.throw(ValueError("stop"))  # raises an exception INSIDE the generator at the point where it's currently suspended (at yield)
```

It was precisely this mechanism (`yield` as a two-way data channel) that underlay libraries like `gevent` and early implementations of asynchrony **before** the `async`/`await` keywords appeared — `yield from` was historically a way to delegate execution to a nested generator and transparently pass `send`/`throw`/the completion result (`StopIteration` with the final value) through it:

```python
def inner():
    yield 1
    yield 2
    return "done"

def outer():
    result = yield from inner()  # delegates control to the inner() generator, receives its return value
    print(result)  # "done"
```

**Generator expressions** `(x**2 for x in range(n))` — an analog of a list comprehension (`[x**2 for x in range(n)]`), but in parentheses — they're lazy and don't keep the whole result in memory at once, which is critical when processing large volumes of data line by line.

**Asynchronous generators** (an `async def` function containing `yield`) are used together with `async for` — useful for streaming processing of asynchronous data sources (for example, a paginated export from the DB without loading the whole result into memory at once):

```python
async def fetch_pages(query):
    offset = 0
    while True:
        page = await db.fetch(query, offset=offset, limit=100)
        if not page:
            break
        for row in page:
            yield row
        offset += 100

async for row in fetch_pages(query):
    process(row)
```

---

## OOP: inheritance, composition, polymorphism, abstractions — in depth

### MRO (Method Resolution Order) and `super()`

With multiple inheritance (a class inherits from several parents at once), Python determines the order of method lookup using the **C3 linearization** algorithm (an algorithm that builds a single, consistent order for traversing all of a class's ancestors). You can see this order via the `__mro__` attribute:

```python
class A:
    def greet(self): return "A"

class B(A):
    def greet(self): return "B -> " + super().greet()

class C(A):
    def greet(self): return "C -> " + super().greet()

class D(B, C):
    def greet(self): return "D -> " + super().greet()

print(D().greet())      # D -> B -> C -> A
print(D.__mro__)        # (D, B, C, A, object)
```

The key point: `super()` doesn't call "the parent class" in the literal sense — it calls **the next class in the MRO** (not necessarily the direct parent of the current class), which in diamond inheritance (the situation where B and C both inherit from A, and D inherits from both B and C) guarantees that `A.greet()` is called only once, not twice. This is called **cooperative multiple inheritance** — a pattern used, for example, in the mixins (a mixin is a small class intended only for adding functionality through multiple inheritance, not for standalone use) of Django's class-based views.

### Dunder methods (from "double underscore" — methods of the form `__method__`) and the data model

The behavior of built-in operators is defined by "magic" methods:

```python
from functools import total_ordering

@total_ordering  # fills in __le__, __gt__, __ge__ automatically from __eq__ and __lt__
class Money:
    def __init__(self, amount: int):
        self.amount = amount

    def __eq__(self, other):
        return self.amount == other.amount

    def __lt__(self, other):
        return self.amount < other.amount

    def __repr__(self):  # __repr__ — the "technical" string representation of the object, for the developer/debugging
        return f"Money({self.amount})"
```

**`__slots__`** — a memory optimization: by default, each instance of a class has a `__dict__` (its own attribute dictionary) for storing arbitrary attributes, which consumes additional memory per object. `__slots__` explicitly fixes the set of attributes and removes `__dict__`, saving memory (important when creating millions of objects — for example, rows of data fetched from the DB):

```python
class Point:
    __slots__ = ("x", "y")  # you can't dynamically add point.z = 1 — only the listed attributes

    def __init__(self, x, y):
        self.x = x
        self.y = y
```

### Descriptors

A descriptor is an object defining the special methods `__get__`/`__set__`/`__delete__` that controls access to a class attribute (that is, it "intercepts" the ordinary reading/writing/deleting of an attribute and replaces it with its own logic). This is the mechanism on which the built-in `property` and ordinary class methods are built, and — importantly for a backend developer — ORM fields (Object-Relational Mapping; for example, `Column` in SQLAlchemy, `Field` in Pydantic):

```python
class PositiveNumber:
    def __set_name__(self, owner, name):  # called automatically when the descriptor is assigned to a class attribute
        self.name = "_" + name

    def __get__(self, instance, owner):
        return getattr(instance, self.name)

    def __set__(self, instance, value):
        if value <= 0:
            raise ValueError(f"{self.name} must be positive")
        setattr(instance, self.name, value)

class Product:
    price = PositiveNumber()  # the descriptor controls EVERY assignment to this attribute

    def __init__(self, price):
        self.price = price  # actually calls PositiveNumber.__set__(self, instance=self, value=price)
```

A **data descriptor** (one that defines `__set__`) takes precedence over the instance's `__dict__` in attribute lookup; a **non-data descriptor** (one with only `__get__`, like an ordinary function/method) — on the contrary, yields precedence to the instance's `__dict__`. This explains why the assignment `instance.__dict__['method'] = lambda: ...` overrides an ordinary class method for that instance (a function is a non-data descriptor), while a `property` can't be bypassed this way (it's a data descriptor). An ordinary (non-descriptor) attribute set via `self.x = ...` simply lands in the instance's `__dict__`, as expected.

### Metaclasses

A **metaclass** is the "class of a class": what creates a class in exactly the same way a class creates its instances. By default, the metaclass of any class is the built-in `type`.

```python
class AutoRegisterMeta(type):
    registry = {}

    def __new__(mcs, name, bases, namespace):  # called at the moment the CLASS (not an instance) is created
        cls = super().__new__(mcs, name, bases, namespace)
        AutoRegisterMeta.registry[name] = cls  # automatic registration when any class with this metaclass is created
        return cls

class Plugin(metaclass=AutoRegisterMeta):
    pass

class MyPlugin(Plugin):
    pass

print(AutoRegisterMeta.registry)  # {'Plugin': <class Plugin>, 'MyPlugin': <class MyPlugin>}
```

Why a Middle developer should know this: it's precisely metaclasses (more precisely, `ModelMetaclass` in Pydantic and `DeclarativeMeta` in SQLAlchemy) that turn ordinary class annotations (`name: str`) into full-fledged managed fields with validation/mapping onto a DB column — without metaclasses, the construct `class User(BaseModel): name: str` couldn't "magically" become a validated data schema.

### Abstractions: ABC and `Protocol`

```python
from abc import ABC, abstractmethod

class Repository(ABC):  # ABC = Abstract Base Class
    @abstractmethod
    def get_by_id(self, id: int) -> dict: ...

Repository()  # TypeError: Can't instantiate abstract class — you can't create an instance without implementing all methods
```

`ABC` uses a special metaclass, `ABCMeta`, which at instance creation time checks that all methods marked `@abstractmethod` are implemented in the concrete class. It also supports **virtual subclass registration** (via `register()`) — a class can formally be considered a subclass of an ABC without actually inheriting from it (used, for example, for built-in types: `list` is registered as a "virtual" subclass of `collections.abc.MutableSequence`, although it doesn't physically inherit from it).

---

## Decorators — in depth

### Class-based decorators

A decorator doesn't have to be a function — any callable (a callable object — something you can apply the call parentheses `()` to) will do, including a class with a `__call__` method:

```python
class CountCalls:
    def __init__(self, func):
        self.func = func
        self.count = 0

    def __call__(self, *args, **kwargs):  # makes a class instance callable like a function
        self.count += 1
        print(f"Call #{self.count}")
        return self.func(*args, **kwargs)

@CountCalls
def greet():
    print("Hello")
```

### The order of application with several decorators

```python
@decorator_a
@decorator_b
def func(): ...
# equivalent to: func = decorator_a(decorator_b(func))
# that is, decorator_b is applied FIRST (it's closer to the function), decorator_a is on the outside and applied last
```

### `functools.lru_cache` — how caching works

```python
from functools import lru_cache

@lru_cache(maxsize=128)
def expensive_computation(n: int) -> int:
    ...
```

Inside `lru_cache` (LRU = Least Recently Used — a strategy for evicting old entries from the cache) there's a dictionary whose key is built from the call's arguments (that's why the arguments must be hashable — see the section on data types above), and a structure for tracking the order in which entries were used, for evicting old ones when `maxsize` (the maximum cache size) is exceeded. **An important trap**: `lru_cache` applied to a class method keeps a reference to `self` inside its cache, which can prevent garbage collection (the automatic freeing of memory from unused objects, see below) of the instance even after it's no longer needed anywhere else in the program — a memory leak for short-lived objects.

### `functools.singledispatch` — polymorphism by argument type

```python
from functools import singledispatch

@singledispatch
def render(obj):
    raise NotImplementedError

@render.register
def _(obj: int):
    return f"int: {obj}"

@render.register
def _(obj: str):
    return f"str: {obj}"
```

Lets you implement the pattern "a function that behaves differently depending on the argument's type" without an explicit chain of `isinstance(obj, ...)` checks.

---

## Context managers — in depth

### Suppressing exceptions via `__exit__`

```python
class SuppressError:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is ValueError:
            print(f"Suppressed: {exc_value}")
            return True   # True = the exception is suppressed and doesn't propagate further
        return False       # False/None = the exception keeps propagating as usual

with SuppressError():
    raise ValueError("oops")  # suppressed by __exit__; the code after the with block continues to run

print("still running")
```

A ready-made equivalent for the common case is `contextlib.suppress`:

```python
from contextlib import suppress

with suppress(FileNotFoundError):
    os.remove("maybe_missing.txt")
```

### `ExitStack` — a dynamic number of context managers

When the number of resources that need to be opened and guaranteed to be closed isn't known in advance (for example, a variable-length list of files):

```python
from contextlib import ExitStack

def process_files(filenames):
    with ExitStack() as stack:  # ExitStack — a "stack of exits" that accumulates context managers dynamically
        files = [stack.enter_context(open(fname)) for fname in filenames]
        # all the files will be closed on leaving the block, whether there are 10 or 0
        ...
```

### Asynchronous context managers

```python
class AsyncDBConnection:
    async def __aenter__(self):  # the asynchronous analog of __enter__
        self.conn = await asyncpg.connect(...)
        return self.conn

    async def __aexit__(self, exc_type, exc_value, traceback):  # the asynchronous analog of __exit__
        await self.conn.close()

async with AsyncDBConnection() as conn:
    await conn.execute("SELECT 1")
```

Used everywhere in async backend code: asynchronous SQLAlchemy sessions, HTTP clients (`httpx.AsyncClient`), Redis connections.

---

## Type Hints, Generics, Protocol, TypedDict — in depth

### Variance of generic types

**Generics** let you write code parameterized by a type (that is, the same code works with different types while preserving type safety — the ability of a static analyzer to check type consistency):

```python
from typing import TypeVar, Generic

T_co = TypeVar("T_co", covariant=True)      # covariant: Container[Dog] can be used as Container[Animal]
T_contra = TypeVar("T_contra", contravariant=True)  # contravariant: works in the opposite direction

class ReadOnlyBox(Generic[T_co]):
    def get(self) -> T_co: ...

class WriteOnlySink(Generic[T_contra]):
    def put(self, item: T_contra) -> None: ...
```

By default a `TypeVar` is **invariant** (no direction of subtype substitution is allowed): `list[Dog]` isn't considered a subtype of `list[Animal]` by a static type checker (even with real inheritance `Dog(Animal)` in the class hierarchy), because `list` is a mutable container, and assigning a list of dogs to a variable of type `list[Animal]` would be unsafe (through such a reference you could add, say, a `Cat` to the list, breaking the expectation "this is a list of dogs").

### `@overload` — multiple signatures

```python
from typing import overload

@overload
def process(value: int) -> int: ...
@overload
def process(value: str) -> str: ...
def process(value):
    return value  # the real implementation; the overload signatures above are only hints for the static type checker
```

### `ParamSpec` — typing decorators that preserve the signature

```python
from typing import ParamSpec, TypeVar, Callable

P = ParamSpec("P")
R = TypeVar("R")

def logged(func: Callable[P, R]) -> Callable[P, R]:
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        print(f"Calling {func.__name__}")
        return func(*args, **kwargs)
    return wrapper
```

Without `ParamSpec`, a static analyzer would "lose" the function's original signature (its set of parameters and their types) after the decorator is applied — to the calling code, the decorated function would look like it accepts arbitrary `*args, **kwargs` without type checking.

### `Final`, `Literal`, `NewType`, `runtime_checkable`

```python
from typing import Final, Literal, NewType, Protocol, runtime_checkable

MAX_RETRIES: Final = 3           # Final — forbids redefining the value anywhere else (checked statically)

Mode = Literal["read", "write"]  # Literal — only these specific string values are allowed, nothing else

UserId = NewType("UserId", int)  # NewType — UserId is technically an int, but the static analyzer distinguishes them

@runtime_checkable  # without this decorator, isinstance() with a Protocol won't work
class Flushable(Protocol):
    def flush(self) -> None: ...

isinstance(obj, Flushable)  # works only if the Protocol is marked @runtime_checkable
```

**`Protocol`** (structural typing, an analog of "duck typing" — "if it looks like a duck and quacks like a duck, it's a duck" — but checked statically) describes which methods/attributes an object must have, without requiring explicit inheritance from a specific base class:

```python
class Comparable(Protocol):
    def __lt__(self, other) -> bool: ...

def my_sort(items: list[Comparable]) -> list[Comparable]:
    ...
```

Any object that has a `__lt__` method fits `Comparable`, without requiring explicit inheritance from `Comparable` — especially useful for describing interfaces (for example, "any object with a `.save()` method") when you don't want to create a rigid hierarchy via ABC.

**`TypedDict`** — lets you type dictionaries with a fixed, known-in-advance structure (an analog of an interface for JSON-like data):

```python
from typing import TypedDict

class UserDict(TypedDict):
    id: int
    name: str
    email: str
```

Unlike Pydantic models, a `TypedDict` is an ordinary `dict` at program runtime (with no data checking at runtime — during actual execution); type checking is only static (at the code analysis stage, by a tool like `mypy`).

---

## Exceptions — in depth

### Exception chaining: `__cause__` vs `__context__`

```python
try:
    1 / 0
except ZeroDivisionError as e:
    raise ValueError("calculation failed") from e  # explicit chaining: e becomes the new exception's __cause__
```

- `raise X from Y` — an explicit indication of the cause (stored in the `__cause__` attribute); the traceback (the display of the call stack that led to the error) will show "The above exception was the direct cause of the following exception".
- If a new exception arises **inside** an `except` block without an explicit `from`, Python automatically remembers the original exception in `__context__` (implicit chaining) — the traceback will show "During handling of the above exception, another exception occurred".

```python
raise ValueError("new error") from None  # explicitly hide the chain of causes — don't show the original cause in the traceback
```

### Exception Groups (Python 3.11+)

For scenarios where several errors can occur at once (for example, during parallel execution via `asyncio.TaskGroup` — see the asyncio section below):

```python
try:
    raise ExceptionGroup("multiple failures", [ValueError("a"), TypeError("b")])
except* ValueError as eg:   # except* — special syntax for handling an exception group by type
    print("Handled ValueError(s):", eg.exceptions)
except* TypeError as eg:
    print("Handled TypeError(s):", eg.exceptions)
```

### Designing an exception hierarchy for a layered application

```python
class AppError(Exception):
    """The base domain error (of the application's subject area)."""

class DomainError(AppError):
    """A business rule error (at the HTTP level — corresponds to code 409/400)."""

class NotFoundError(AppError):
    """Resource not found (HTTP 404)."""

class InfrastructureError(AppError):
    """An external dependency error — the DB is unavailable, a timeout (HTTP 500/503)."""
```

Such a hierarchy lets the application's top layer (the API layer — the layer responsible for HTTP) handle errors by category via `isinstance`/multiple `except` clauses, without being tied to specific classes, and explicitly separates "expected" business errors from "unexpected" infrastructure failures.

---

## Asyncio — in depth

### The event loop: what happens inside

The event loop in CPython is by default built on I/O multiplexing system calls (I/O — operations of reading/writing to the network, files, etc.), such as `epoll` on Linux (an OS kernel mechanism that lets one thread efficiently track the readiness of many network connections without polling each one individually) or `select`/`IOCP` on other platforms. Its basic cycle:

1. Check which file descriptors (sockets — the OS-level abstraction of a network connection) are ready for reading/writing — via the `epoll_wait` system call with the appropriate timeout.
2. Run the callbacks bound to the ready descriptors — this "unblocks" the corresponding coroutines that were waiting for that event.
3. Run all scheduled tasks (`Task`) that are ready to run (in the ready queue), up to the next `await` point, where they suspend again.
4. Repeat the cycle.

### `__await__` — the protocol underlying `await`

`await expr` works with any object that has an `__await__` method returning an iterator (see the section on iterators above). Coroutines (functions declared with `async def`) implement this protocol automatically. That's why `Future` (see below) and `Task` are "awaitable" (objects you can use `await` with), while an ordinary generator is not (unless it's wrapped in a special way or is an `async def`).

### Tasks and their lifecycle

```python
async def main():
    task = asyncio.create_task(fetch_user(1))  # scheduled in the event loop IMMEDIATELY, in the background
    # the task exists independently, even if it's not awaited right on this line
    await asyncio.sleep(0)  # give the event loop a chance to switch and let the task start running
    result = await task
```

**An important trap — "fire and forget" tasks and garbage collection**: if no reference to a `Task` object remains anywhere in the code, the garbage collector may delete it before it finishes executing, silently interrupting the work (with only a warning in the logs, without an explicit error in the main flow of execution). The recommended pattern is to keep references to background tasks:

```python
background_tasks: set[asyncio.Task] = set()

def fire_and_forget(coro):
    task = asyncio.create_task(coro)
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)  # remove the reference only after the task completes
```

### Cancellation and timeouts

```python
async def main():
    task = asyncio.create_task(long_operation())
    try:
        await asyncio.wait_for(task, timeout=5)
    except asyncio.TimeoutError:
        print("timed out")  # task.cancel() is called AUTOMATICALLY inside wait_for when the timeout is exceeded

# Python 3.11+: a more readable syntax for the same thing
async def main():
    async with asyncio.timeout(5):
        await long_operation()
```

Cancelling a task (`task.cancel()`) raises an `asyncio.CancelledError` exception inside the coroutine exactly at the point where it's currently suspended on `await`. The code must be ready to handle this correctly (close resources in a `finally` block), rather than swallowing `CancelledError` with an ordinary `except Exception` — since Python 3.8+, `CancelledError` inherits from `BaseException` (not from `Exception`) precisely so that it isn't caught accidentally by a broad `except Exception`.

**`asyncio.shield`** protects a coroutine from cancellation by an outer task — for example, a critical DB write shouldn't be interrupted even if the client's HTTP request that initiated it was cancelled (the client closed the connection):

```python
async def save_critical_data(data):
    await asyncio.shield(db.save(data))  # won't be interrupted when the outer task that initiated the call is cancelled
```

### Structured concurrency: `TaskGroup` (3.11+)

```python
async def main():
    async with asyncio.TaskGroup() as tg:
        tg.create_task(fetch_user(1))
        tg.create_task(fetch_user(2))
    # by this line all tasks are GUARANTEED to have completed (or all been cancelled if one of them failed)
```

Unlike `asyncio.gather` (a function for waiting on several coroutines in parallel), `TaskGroup` guarantees: if one of the group's tasks fails with an exception, all the other tasks of the same group are automatically cancelled, and all the exceptions that occurred are collected into a single `ExceptionGroup` (see above). This is "structured concurrency" — the principle by which the lifecycle of child tasks is strictly tied to the block of code that spawned them (`async with`) and can't "leak" beyond it unfinished.

### Synchronization primitives in asyncio

`asyncio.Lock` (guarantees that only one coroutine executes a protected section of code at a time), `asyncio.Semaphore` (limits the number of simultaneous "holders" of a resource to a given number), `asyncio.Event` (a simple "happened/didn't happen" flag that can be waited on) — similar to their counterparts in the `threading` module, but they work within one event loop (not between OS threads/processes) and don't block the whole thread while waiting — instead, they pass control to other coroutines:

```python
semaphore = asyncio.Semaphore(10)  # no more than 10 concurrent requests to an external API at once

async def call_external_api(item):
    async with semaphore:
        return await http_client.get(f"/api/{item}")
```

### anyio — the abstraction FastAPI/Starlette is built on

FastAPI (through the Starlette library) uses the `anyio` library, which abstracts (hides the differences) between `asyncio` and the alternative `trio` library under a single API. This provides, for example, the `run_in_threadpool` function (running synchronous, blocking code in a separate thread pool without blocking the main event loop) and concurrency limit management for synchronous handlers — see [[fastapi]] for details.

---

## GIL (Global Interpreter Lock), multiprocessing, threading — in depth

### How exactly the GIL works

The GIL is a mutex (mutual exclusion — a mechanism guaranteeing that only one thread can execute protected code at any moment) around the execution of the interpreter's bytecode (an intermediate, simplified representation of code that the Python virtual machine actually executes — see the section on the runtime below). The reason it exists is that **reference counting isn't atomic** without a lock: if two threads simultaneously increment/decrement the reference count (`ob_refcnt`) of the same object, a race condition is possible (a situation where the result depends on the unpredictable order of parallel operations), leading to a memory leak or an interpreter crash (a double free — freeing already freed memory again). Instead of making every reference count operation atomic individually (expensive for performance), CPython uses one global lock for the whole interpreter.

A thread holds the GIL until one of the following happens:
- The "check interval" has expired (configured via `sys.setswitchinterval()`, 5 ms by default) — the interpreter forcibly asks the current thread to hand the GIL over to another waiting thread.
- The thread performs a blocking I/O operation (a file, the network) — extensions written in C explicitly release the GIL before a system call that will be waiting for the OS to respond anyway.

```python
import sys
print(sys.getswitchinterval())  # 0.005 (5 ms) by default
```

### PEP 703 — Free-threaded CPython (3.13+)

PEP (Python Enhancement Proposal — a formal proposal for changing the language/standard library) 703 introduced in version 3.13 an experimental (increasingly stable since 3.14) **free-threaded** build of CPython without the GIL (run as `python3.13t`), which uses finer-grained mechanisms for safe multithreaded reference counting (biased reference counting — optimized for the typical pattern of access from one "owning" thread). This potentially opens up true parallelism (parallel execution on several CPU cores at once, as opposed to the pseudo-parallel concurrency under the GIL) for threads running pure Python code, but for now it requires a separate interpreter build, and many C extensions (including parts of the data analysis ecosystem) aren't yet fully compatible with it. For production backend development as of 2026, the GIL in the standard build remains the norm, but it's important to know about the trend.

### `concurrent.futures` — a higher-level API

```python
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor

with ThreadPoolExecutor(max_workers=10) as executor:  # a thread pool — for I/O-bound tasks (limited by I/O speed)
    futures = [executor.submit(io_bound_task, url) for url in urls]
    results = [f.result() for f in futures]

with ProcessPoolExecutor(max_workers=4) as executor:  # a process pool — for CPU-bound tasks (limited by computation speed)
    results = list(executor.map(cpu_bound_task, data_chunks))
```

For `ProcessPoolExecutor`/`multiprocessing`, the arguments and results must be **picklable** (serializable with the `pickle` module — able to be converted into a byte stream and back) — lambdas and functions defined locally inside another function won't do; you need functions defined at module level. Data between processes is copied (via pickle + IPC — Inter-Process Communication), unlike threads, which share the process's memory — hence the overhead of transferring large volumes of data between processes, which `multiprocessing.shared_memory` exists to mitigate (a memory region directly accessible to several processes without copying).

---

## Memory management, garbage collection — in depth

### pymalloc and allocation of small objects

CPython uses its own memory allocator (the component responsible for allocating and freeing chunks of memory), `pymalloc`, for small objects (under 512 bytes); it works on top of the system `malloc` (the standard OS function for allocating memory) and reduces fragmentation (the breaking up of free memory into small, unusable pieces) by using pools (blocks allocated in advance) of a fixed size — one of the reasons why Python objects are relatively "expensive" in memory compared to C, but creating/deleting small objects is fast.

### The generational garbage collector

Reference cycles (when object A refers to B, and B refers back to A) aren't freed by simple reference counting — the count will never reach zero on its own, even if neither A nor B is needed by the program anymore. For such cases, CPython uses a separate **generational GC** with three generations (0, 1, 2 — groups of objects by "age", that is, by how many collection cycles they've already survived):

- New objects go into generation 0.
- If an object survives a collection of generation 0 (that is, it wasn't deleted), it moves to generation 1, and then similarly to generation 2.
- Generation 0 is checked most often (a cheap, frequent check — it has the most "garbage", since short-lived objects usually die quickly), generation 2 — less often (an expensive but rare full check — long-lived objects rarely become garbage).

```python
import gc

print(gc.get_threshold())  # (700, 10, 10) — thresholds on the number of objects that trigger collection of each generation
gc.collect()                # a forced full collection cycle across all generations
gc.disable()                 # sometimes used for short-lived batch scripts where collection isn't needed
```

**The practical consequence**: disabling the GC (`gc.disable()`) can give a performance gain for scripts with a large number of small objects that don't form reference cycles (for example, batch data processing — processing a large volume of data in one pass), but it's dangerous for long-running server processes — accumulated reference cycles will simply keep growing in memory without limit.

### `weakref` — references that don't prevent collection

```python
import weakref

class Cache:
    def __init__(self):
        self._data = weakref.WeakValueDictionary()  # entries are removed automatically when the object is no longer used anywhere else

    def get_or_create(self, key, factory):
        if key not in self._data:
            self._data[key] = factory()
        return self._data[key]
```

A **weak reference** is a reference to an object that doesn't increase its reference count and, accordingly, doesn't prevent garbage collection. It's used for caches that shouldn't themselves be the reason an object stays in memory (for example, a cache of model objects that shouldn't "keep in memory" objects that nothing else in the program really refers to anymore).

### `__del__` — pitfalls

The finalizer (a method called before an object is deleted) `__del__` is called when an object is deleted, but:
- The moment of the call isn't precisely guaranteed for objects in cycles (it depends on when the generational GC kicks in).
- Exceptions inside `__del__` are ignored by the interpreter (printed to stderr — the stream for error messages — but they don't interrupt the program).
- This is one of the reasons `__del__` is considered an antipattern for resource management — a context manager (see above) should be used instead; it's called reliably and predictably via `with`.

---

## Understanding the specifics of the Python runtime — in depth

### Compilation and bytecode

```python
import dis  # dis = disassembler — a module for viewing bytecode

def add(a, b):
    return a + b

dis.dis(add)
# LOAD_FAST                a
# LOAD_FAST                b
# BINARY_OP                0 (+)
# RETURN_VALUE
```

The pipeline (the sequence of processing stages): source code → AST (Abstract Syntax Tree — a structured representation of the code) → CPython bytecode (a set of simple, low-level instructions) → execution by the virtual machine (a software emulator of a processor; here — a stack-based one, that is, working through a data stack rather than named registers like a real processor). Bytecode is cached in `__pycache__/*.pyc` files so the source code doesn't have to be parsed again on each program run.

### PEP 659 — Specializing Adaptive Interpreter (3.11+)

Since Python 3.11, the interpreter "specializes" (adapts to a specific, frequently occurring situation) frequently executed bytecode for the specific types encountered at runtime (for example, if the `BINARY_OP +` instruction always sees operands of type `int`, it's replaced with a faster version specialized precisely for adding `int`s). This gives a significant performance gain (3.11 was on average 10–60% faster than 3.10 on typical code) without any changes to the code written by the programmer.

### CPython vs alternative implementations

- **CPython** — the reference (standard, "official") implementation, with the GIL and the C API (the interface for writing extensions in C — NumPy and Pydantic's validation core, in particular, are built on it).
- **PyPy** — an implementation with JIT compilation (Just-In-Time — compilation "on the fly", during execution, rather than in advance), significantly faster for long-running pure Python code, but less compatible with C extensions.
- **GraalPy** — an implementation on the GraalVM platform, also with a JIT.

For backend development with FastAPI/Django, CPython is used in 99% of cases because of the ecosystem's deep dependence on C extensions (`asyncpg`, `psycopg`, `uvloop`, etc.).

### The import system

`import module` is not just including a file, but executing the module's code once and caching the result in `sys.modules` (the process-wide dictionary of already loaded modules). A repeated `import` of the same module anywhere else in the program doesn't execute its code again; it simply returns the already cached module object — hence module-level side effects (global variables, DB connections initialized right in the body of the module when it's loaded) are executed exactly once per process, no matter how many times the module is imported from different places.

---

## Dependency management: uv, Poetry — in depth

### PEP 517/518 and build backends

A modern Python package is described by a `pyproject.toml` file that specifies a **build backend** (for example, `hatchling`, `setuptools`, `poetry-core`) — this is a standardized interface (defined in PEP 517) that lets any tool (`pip`, `uv`, `build`) build the package in the same way, regardless of which particular backend describes its build.

### Lock files and reproducibility

```toml
[tool.poetry.dependencies]
python = "^3.12"
fastapi = "^0.115.0"
```

A lock file (`poetry.lock`, `uv.lock`) pins the **exact** versions of the whole dependency tree (including transitive ones — that is, the dependencies of the dependencies) together with package hashes (checksums confirming that the downloaded file is exactly the one expected) — this protects not only against the "works on my machine but not on the server" situation caused by different library versions, but also against supply-chain attacks (attacks through compromising the software supply chain): if the hash of a downloaded package doesn't match the one pinned in the lock file, installation is aborted with an error.

### uv — the architectural reasons for its speed

`uv` (written in Rust) avoids the typical bottlenecks of `pip`/`poetry`:
- Parallel dependency resolution (the resolver — the process of selecting compatible versions of all packages) and parallel package downloads.
- A global package cache at the file system level with hardlinks (a way to "reference" the same file on disk from several places without physically copying the data) — installing the same package into different virtual environments doesn't copy the files again.
- Its own fast dependency resolver (a SAT solver — an algorithm for solving the Boolean satisfiability problem, applied to selecting compatible package versions), rather than classic pip's slow backtracking algorithm (one that tries an option and, if it doesn't fit, rolls back and tries another).

```bash
uv add fastapi
uv sync          # install strictly from the lock file — a guaranteed reproducible environment
uv run pytest    # run a command in the right virtualenv without explicitly activating it
```

---

## Additionally: what else a Middle should know

### dataclasses vs Pydantic vs attrs — what to use when

```python
from dataclasses import dataclass, field

@dataclass(frozen=True, slots=True)  # frozen — immutable; slots — memory savings (see __slots__ above)
class Money:
    amount: int
    currency: str = "USD"
    tags: list[str] = field(default_factory=list)  # NOT tags: list = [] — the same mutable default trap
```

- **`dataclasses`** (standard library) — generates `__init__`, `__repr__`, `__eq__` from annotations. It **doesn't validate** data: `Money(amount="abc")` will be created without complaint. Suitable for internal domain objects (Value Object, Entity — see [[architecture]]) where the data has already been checked.
- **Pydantic** — validation and type coercion at runtime. Suitable for **system boundaries**: API input, configuration, messages from queues.
- **attrs** — a third-party library, the "ancestor" of dataclasses, with richer capabilities (validators, converters).

The rule: Pydantic at the boundaries, dataclasses inside the domain. Using Pydantic models everywhere inside business logic means unnecessary validation costs and coupling the domain to the library.

### Structural pattern matching — `match`/`case` (Python 3.10+)

Not just a `switch`, but matching against the **structure** of data (with destructuring):

```python
def handle_event(event: dict) -> str:
    match event:
        case {"type": "order_placed", "order_id": int(order_id)}:
            return f"new order {order_id}"
        case {"type": "payment_failed", "reason": reason} if reason != "timeout":  # a guard — an additional condition
            return f"payment failed: {reason}"
        case {"type": str(t)}:
            return f"unknown event type {t}"
        case _:  # wildcard — everything else
            return "invalid event"
```

Convenient for parsing messages/events of different shapes (see [[distributed-systems]]), ASTs, commands.

### Money: never `float`

```python
0.1 + 0.2 == 0.3          # False! float is a binary fraction; 0.1 can't be represented exactly in it
from decimal import Decimal
Decimal("0.1") + Decimal("0.2") == Decimal("0.3")  # True
```

`float` stores numbers in binary floating point (the IEEE 754 standard), so most decimal fractions are stored approximately, and rounding errors accumulate. For money — `Decimal` (create it from a **string**, not from a float: `Decimal(0.1)` would inherit the imprecision) or an integer number of minor units (cents/kopecks). In the DB — `NUMERIC` (see [[database]]).

### Date and time: naive vs aware

- **Naive datetime** — without time zone information: it's unclear whether it's 10:00 UTC or Moscow time.
- **Aware datetime** — with a time zone (`tzinfo`).

```python
from datetime import datetime, timezone
from zoneinfo import ZoneInfo  # standard library since 3.9, the IANA time zone database

datetime.utcnow()                    # DEPRECATED since 3.12: returns a naive datetime that's easy to confuse with local time
datetime.now(timezone.utc)           # correct: an aware datetime in UTC
datetime.now(ZoneInfo("Europe/Moscow"))
```

Rules: store and transmit time in UTC (in PostgreSQL — `TIMESTAMPTZ`, see [[database]]), convert to the user's local time zone only for display; never compare naive and aware datetimes (Python raises a `TypeError`); remember daylight saving time — "add 1 day" and "add 24 hours" in a local time zone are not the same thing.

### logging — logging properly

```python
import logging

logger = logging.getLogger(__name__)  # a logger per module — the name shows where a message came from

logger.info("Order %s created for user %s", order.id, user.id)  # lazy formatting: the string is built only if the level is enabled
logger.exception("Payment failed")  # inside except: automatically adds the traceback
```

- Levels: `DEBUG` < `INFO` < `WARNING` < `ERROR` < `CRITICAL`. Usually `INFO` in production.
- Don't use `print()` in server code — no levels, time, or source, and output can't be controlled centrally.
- Configure logging **once** at the application's entry point, not in every module. Libraries shouldn't set up handlers themselves — only get loggers.
- In production — structured JSON logs (see [[devops]]).

### Profiling — measure, don't guess

- **cProfile** (standard library) — a deterministic profiler: counts calls and the time of each function. Slows execution down significantly.
- **py-spy** — a sampling profiler (it periodically "photographs" the call stack rather than intercepting every call) — almost no overhead; it can **attach to an already running production process** without a restart and build a flame graph (a visualization where the width of a block = the share of time spent in the function).
- **tracemalloc** (standard library) — tracks where memory is allocated: the main tool for finding memory leaks.

```bash
py-spy top --pid 12345                          # "top" for Python functions in a live process
py-spy record -o profile.svg --pid 12345        # flame graph
```

Before optimizing code — profile it (see [[soft-skills]] on premature optimization). In backend services, the bottleneck is most often not in Python code but in DB queries (see [[database]] on `EXPLAIN ANALYZE`) and network calls.

### Scopes (LEGB) and closures

Python looks up a variable name in **LEGB** order: **L**ocal (inside the current function) → **E**nclosing (in outer functions, if the function is nested) → **G**lobal (module level) → **B**uilt-in (built-in names: `len`, `print`).

```python
counter = 0

def increment():
    global counter       # without global, the assignment would create a NEW local variable
    counter += 1

def make_counter():
    count = 0
    def inc():
        nonlocal count   # nonlocal — modify a variable from the outer (enclosing) function
        count += 1
        return count
    return inc           # inc is a closure: it "remembers" count after make_counter has finished
```

**Late binding in closures** — a classic interview question:

```python
funcs = [lambda: i for i in range(3)]
print([f() for f in funcs])   # [2, 2, 2] — not [0, 1, 2]!
```

The closure holds a reference to the **variable** `i`, not to its value at the moment the lambda was created; by the time it's called, the loop has finished and `i == 2`. The fix is to "freeze" the value via a default argument (`lambda i=i: i`) or `functools.partial`.

### Argument passing: "call by sharing"

Python passes arguments neither "by value" nor "by reference" in the C++ sense. The function receives a reference to **the same object** (call by sharing):

```python
def add_item(items):
    items.append(1)     # modifies the caller's object — it's the same one

def replace(items):
    items = [1]         # binds the LOCAL name to a new object — the caller won't notice anything

data = []
add_item(data)  # data == [1]
replace(data)   # data is still [1]
```

Hence the importance of immutable objects and of being careful about modifying passed-in collections: a function that implicitly modifies its argument is a source of elusive bugs.

### `@classmethod`, `@staticmethod`, `@property`, `__new__` vs `__init__`

```python
class Money:
    def __init__(self, amount: int, currency: str):
        self._amount = amount
        self.currency = currency

    @classmethod
    def from_string(cls, raw: str) -> "Money":   # an alternative constructor: receives the class (cls), not an instance
        amount, currency = raw.split()
        return cls(int(amount), currency)          # cls rather than Money — works correctly for subclasses too

    @staticmethod
    def is_valid_currency(code: str) -> bool:      # just a function in the class's namespace, without self/cls
        return len(code) == 3

    @property
    def amount(self) -> int:                       # a computed/protected attribute: read like a field, without parentheses
        return self._amount
```

**`__new__` vs `__init__`**: `__new__` **creates** the object (allocates it and returns it), `__init__` **initializes** an already created object. You rarely need to override `__new__`: when inheriting from immutable types (`int`, `str`, `tuple` — their value is set at creation, and in `__init__` it's already too late), for singletons, for caching instances.

### Enum — instead of "magic strings"

```python
from enum import StrEnum  # Python 3.11+

class OrderStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    CANCELLED = "cancelled"

order.status = OrderStatus.PAID    # the typo "piad" is impossible — the error is visible immediately, to the type checker too
OrderStatus("paid") is OrderStatus.PAID  # True — creation from a string (for example, from the DB/JSON)
```

`StrEnum` values behave like strings — convenient for serializing to JSON and storing in the DB. Pydantic and SQLAlchemy understand Enum directly.

### contextvars — the "request context" in asynchronous code

In multithreaded code, the current request's data (request ID, current user, tenant) was stored in `threading.local`. In asyncio this **doesn't work**: all coroutines run in one thread, and `threading.local` is shared among them. The solution is `contextvars`: each `Task` gets its own copy of the context:

```python
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

async def handle_request(request_id: str):
    request_id_var.set(request_id)   # visible only in this task and in tasks created from it
    await process()

async def process():
    logger.info("processing", extra={"request_id": request_id_var.get()})  # without passing it through all the arguments
```

Used for the request ID in logs (see [[devops]]), the tenant identifier (see [[architecture]] on multi-tenancy), tracing. Don't overuse it: implicit context is "hidden global variables"; business data is better passed explicitly.

### asyncio.Queue — producer/consumer within a process

```python
import asyncio

async def producer(queue: asyncio.Queue, urls: list[str]):
    for url in urls:
        await queue.put(url)          # waits when the queue is full — natural backpressure

async def worker(queue: asyncio.Queue):
    while True:
        url = await queue.get()
        try:
            await download(url)
        finally:
            queue.task_done()         # mark the item as processed

async def main(urls):
    queue: asyncio.Queue[str] = asyncio.Queue(maxsize=100)  # a bounded queue won't eat all the memory
    workers = [asyncio.create_task(worker(queue)) for _ in range(10)]  # no more than 10 concurrent downloads
    await producer(queue, urls)
    await queue.join()                # wait until all items are processed
    for w in workers:
        w.cancel()
```

A pattern for limiting concurrency when processing a large number of items (exports, mass API calls). This is a queue **in the memory of a single process**: if the process crashes, its contents are lost — for reliability you need a broker (see [[distributed-systems]]).
