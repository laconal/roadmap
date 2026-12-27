# 7. Типы: договор, который проверяет машина

Аннотации в Python не влияют на выполнение: `def f(x: int)` спокойно примет строку. Проверяет их отдельная программа до запуска. Польза в том, что ошибка «передали `None` туда, где ждут заказ» находится в редакторе, а не у пользователя. Глава о том, как описывать типы так, чтобы они помогали, а не мешали.

Полезно представлять себе двух читателей вашего кода. Первый — интерпретатор: он выполняет строки и на аннотации не смотрит. Второй — анализатор: он ничего не выполняет, зато прочитывает **все** ветви сразу, включая те, до которых тест не дошёл. Аннотации написаны для второго и для людей.

Проверка данных во время работы (Pydantic) — в [[fastapi]], типы как часть компиляции — в [[compilers#6. Типы|compilers]]. Вывод проверок ниже — настоящий: mypy 2.5 в режиме `--strict`.

---

## 7.1. Что это даёт

Представьте функцию, которая считает сумму со скидкой. Скидки может не быть — автор честно указал `float | None`. И забыл об этом строкой ниже:

```python
def total(prices: list[int], discount: float | None = None) -> float:
    return sum(prices) * (1 - discount)

total(["100", 200])
```

```
строка 2: error: Unsupported operand types for - ("int" and "None")  [operator]
строка 2: note: Right operand is of type "float | None"
строка 4: error: List item 0 has incompatible type "str"; expected "int"  [list-item]
```

Две ошибки до запуска: забыли, что скидки может не быть, и передали строку. Аннотации ещё и работают как документация, которая не устаревает, и дают редактору подсказки.

Такую ошибку трудно найти глазами, потому что код выглядит разумно, и тест со скидкой проходит. Упадёт он только на заказе без скидки. Проверяющий рассуждает иначе: он не выполняет программу, а смотрит на **все возможные** значения. Если среди них есть `None`, он требует, чтобы этот случай был учтён.

**Постепенность.** Неаннотированное считается `Any` и не проверяется. Поэтому начинать можно с одного модуля.

Окупаются типы не сразу и не везде одинаково. Больше всего пользы там, где код долго живёт, его пишут несколько человек и данные проходят много слоёв. При переименовании поля анализатор за секунды покажет все сорок мест, которые нужно поправить. Без него вы найдёте тридцать восемь, а два — пользователи.

### Какой проверяющий выбрать

| | Особенность |
|---|---|
| **mypy** | самый распространённый, есть плагины (Django, SQLAlchemy) |
| **pyright** | быстрее, строже выводит типы, встроен в VS Code (Pylance) |
| **ty**, **pyrefly** | новые, на Rust, очень быстрые; проверяйте зрелость под свой проект |

Их выводы иногда расходятся. В CI выбирают один.

---

## 7.2. Основы

```python
from collections.abc import Callable, Iterable, Mapping, Sequence

def send(to: str, tags: Sequence[str] = (), headers: Mapping[str, str] | None = None) -> bool: ...

handler: Callable[[str, int], None]        # функция от строки и числа, ничего не возвращает
pair: tuple[int, str]                      # ровно два
many: tuple[int, ...]                      # сколько угодно
cache: dict[str, list[int]] = {}
```

**Принимайте широкое, возвращайте точное.** Параметр `Sequence[str]` подойдёт и для списка, и для кортежа. `list[str]` в параметре требует список без причины. А вот результат лучше указать точно: `list[str]`.

Почему в двух направлениях разные правила? Параметр — это **требование** к вызывающему: чем оно мягче, тем проще вас использовать. Результат — это **обещание**: чем оно точнее, тем больше с ним можно сделать. Функция, которая требует `list`, не примет кортеж, хотя ей всё равно. Функция, которая обещает `Iterable`, лишает вызывающего `len()`, хотя вернула список.

**`Iterable[str]` и строка.** Строка — тоже последовательность строк. `send("a", tags="срочно")` пройдёт проверку и разошлёт шесть тегов по одной букве. Типы здесь не помогут, поможет проверка в коде.

Полезная привычка — читать аннотацию как предложение. `Callable[[str, int], None]`: «функция от строки и числа, ничего не возвращает». `dict[str, list[int]]`: «по строке находим список чисел». Если прочитать вслух не получается, читателю тоже будет трудно, и сложному типу стоит дать имя через `type`.

### `Any` и `object`

```python
from typing import Any

def first(value: Any) -> int:
    return value.anything.goes          # проверка выключена

def second(value: object) -> int:
    return value.anything               # object требует сначала выяснить тип
```

```
строка 4: error: Returning Any from function declared to return "int"  [no-any-return]
строка 7: error: Returning Any from function declared to return "int"  [no-any-return]
строка 7: error: "object" has no attribute "anything"  [attr-defined]
```

Сравните две ошибки. В первой функции строка `value.anything.goes` — полная бессмыслица, но проверяющий возразил только против возврата `Any` в строгом режиме. Во второй он сразу сказал: у `object` нет атрибута `anything`. `Any` отключает мышление, `object` заставляет сначала проверить через `isinstance`.

`Any` — «не проверяй», и он заразен: всё, что получено из него, тоже `Any`. `object` — «может быть что угодно, поэтому трогать нельзя». Для неизвестного входа правильнее второй.

Откуда `Any` берётся, если его никто не писал? Из библиотек без типов, из `json.loads`, из функций без аннотаций. Одно такое значение, пройдя через пять функций, отключает проверку во всех. Поэтому данные извне превращают в точный тип **сразу на входе**: разобрали JSON — тут же проверили через Pydantic, и дальше `Any` не идёт.

---

## 7.3. Сужение

Проверяющий следит за условиями.

Если значение может быть одного из нескольких типов, работать с ним сразу нельзя: у числа и строки разные методы. Нужно сначала выяснить, что пришло. Проверяющий читает эти проверки вместе с вами и на каждой ветви знает о типе всё больше:

```python
from typing import assert_never, reveal_type

def show(value: int | str | None) -> str:
    if value is None:
        return "пусто"
    if isinstance(value, int):
        reveal_type(value)
        return f"{value:04d}"
    reveal_type(value)
    return value.upper()
```

```
строка 7: note: Revealed type is "int"
строка 9: note: Revealed type is "str"
```

В начале `value` — одно из трёх. После `if value is None: return` остаются два варианта: дальше `None` дойти не может. После `isinstance(value, int)` внутри ветви — число, а **после** неё — только строка, потому что два других случая уже ушли через `return`. Это называется **сужением типа**, и ранние выходы помогают ему лучше всего.

`reveal_type` показывает, что думает проверяющий; удобно при отладке.

### Исчерпывающий разбор

Добавили новый статус — компилятор покажет все места, где его забыли:

```python
from enum import Enum
from typing import assert_never

class Status(Enum):
    NEW = 1
    PAID = 2
    CANCELLED = 3                         # добавили недавно

def label(status: Status) -> str:
    match status:
        case Status.NEW:
            return "новый"
        case Status.PAID:
            return "оплачен"
        case _:
            assert_never(status)
```

```
строка 16: error: Argument 1 to "assert_never" has incompatible type "Literal[Status.CANCELLED]"; expected "Never"  [arg-type]
```

Функция `assert_never` принимает тип `Never` — «такого значения не бывает». Если все варианты разобраны, до последней ветви действительно ничего не доходит, и всё в порядке. Но `CANCELLED` остался неразобранным, и проверяющий называет его по имени. Добавьте новый статус — и получите список всех мест, которые нужно дописать. Без этого забытое место обнаружит пользователь.

### Своя проверка

Иногда проверку выносят в отдельную функцию, и тогда анализатор теряет нить: он не знает, что `is_strings(x)` что-то говорит о типе `x`. Это можно ему сообщить:

```python
from typing import TypeIs

def is_strings(value: list[object]) -> TypeIs[list[str]]:
    return all(isinstance(item, str) for item in value)

def split(value: int | list[int]) -> int:
    def is_list(x: int | list[int]) -> TypeIs[list[int]]:
        return isinstance(x, list)
    if is_list(value):
        return value[0]
    return value + 1
```

```
строка 3: error: Narrowed type "list[str]" is not a subtype of input type "list[object]"  [narrowed-type-not-subtype]
```

Первая функция показывает, что проверяющий защищает и от неверных проверок: `list[str]` не является разновидностью `list[object]`. Почему — в разделе 7.8. **`TypeIs`** (3.13) сужает обе ветви, старый `TypeGuard` — только положительную.

Прибегать к своим функциям сужения стоит редко. Обычный `isinstance` анализатор понимает без подсказок. А `TypeIs` — это обещание, которое он **не проверяет**: ошибётесь в условии, и неверный тип разойдётся по коду с видом доказанного.

---

## 7.4. Дженерики

Функция возвращает то же, что получила, и это надо выразить.

Как описать функцию, которая возвращает первый элемент списка? Написать `list[int] -> int` — слишком узко. `list[object] -> object` — потеряем тип: из списка чисел получим «что-то». Нужно сказать: **какой тип в списке, такой и в результате**, неважно какой именно.

```python
def first[T](items: list[T], default: T) -> T:      # синтаксис с 3.12
    return items[0] if items else default

class Repository[Key, Entity]:
    def __init__(self) -> None:
        self._items: dict[Key, Entity] = {}

    def add(self, key: Key, entity: Entity) -> None:
        self._items[key] = entity

    def get(self, key: Key) -> Entity | None:
        return self._items.get(key)

orders = Repository[int, str]()
orders.add(1, "чай")
print(orders.get(1), first([], 0))

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None      # рекурсивный псевдоним
print(Json.__name__, Json.__value__ is not None)
```

```
чай 0
Json True
```

Буква `T` в квадратных скобках объявляет переменную типа. Для `Repository[int, str]` проверяющий мысленно подставляет `Key = int`, `Entity = str` во все методы и дальше следит за ними: `orders.add("x", "чай")` станет ошибкой. На выполнение это не влияет.

`type Json = ...` даёт имя сложному типу и позволяет ссылаться на самого себя: JSON — это словарь, внутри которого снова JSON.

`T` здесь — **переменная типа**. До 3.12 её создавали явно, через `TypeVar("T")` и `Generic[T]`; как это читать и что ещё она умеет — в разделе 7.5.

Как понять, что пора делать функцию обобщённой? Признак один: вы вынуждены выбирать между «слишком узко» и `Any`. Если функция внутри не заглядывает в элементы, а только перекладывает их, ей всё равно, какие они, и тип стоит сделать переменной.

Ограничения:

```python
from collections.abc import Sized

def longest[T: Sized](a: T, b: T) -> T:             # граница: любой тип с len
    return a if len(a) >= len(b) else b

def add[N: (int, float)](a: N, b: N) -> N:          # один из перечисленных
    return a + b

longest([1], [2, 3])
longest(1, 2)
```

```
строка 10: error: Value of type variable "T" of "longest" cannot be "int"  [type-var]
```

Без границы внутри `longest` нельзя было бы вызвать `len(a)`: о совершенно произвольном типе ничего не известно. Граница `Sized` сообщает две вещи сразу. Функции — что `len` точно есть. Вызывающему — что число передать нельзя.

### Декоратор, который не теряет сигнатуру

```python
import functools
from collections.abc import Callable
from typing import reveal_type

def logged[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(function)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        print(function.__name__)
        return function(*args, **kwargs)
    return wrapper

@logged
def pay(order_id: int, *, amount: float) -> bool:
    return True

pay(1, amount=5.0)
pay("1", amount=5.0)
```

```
строка 17: error: Argument 1 to "pay" has incompatible type "str"; expected "int"  [arg-type]
```

Вызов `pay("1", ...)` отвергнут, хотя `pay` — уже не исходная функция, а `wrapper`, который принимает `*args, **kwargs`. Проверяющий знает настоящие параметры только потому, что `Callable[P, R] -> Callable[P, R]` пообещал их сохранить.

`**P` — это **`ParamSpec`**: весь список параметров целиком. Подробно, вместе с `Concatenate` и асинхронными декораторами, — в разделе 7.7.

---

## 7.5. TypeVar: переменная для типа

**`TypeVar`** — переменная, значение которой не число и не строка, а **тип**. Она связывает места в сигнатуре: «какой тип вошёл, такой и вышел». Синтаксис `def f[T]` из прошлого раздела создаёт именно её, только короче. В коде до Python 3.12 и во многих библиотеках вы увидите явную запись, поэтому её нужно уметь читать.

### Какую задачу решает

Посмотрим на две одинаковые функции. Обе возвращают первый элемент, но одна описана через `Any`, другая — через `TypeVar`:

```python
from typing import Any, TypeVar, reveal_type

T = TypeVar("T")                          # имя в кавычках обязано совпадать с именем переменной

def first_any(items: list[Any]) -> Any:   # связь потеряна
    return items[0]

def first(items: list[T]) -> T:           # T на входе и на выходе — одно и то же
    return items[0]

reveal_type(first_any([1, 2]))
reveal_type(first([1, 2]))
reveal_type(first(["a"]))

first([1, 2]).upper()                     # ошибка поймана
first_any([1, 2]).upper()                 # а здесь она доживёт до запуска
```

```
строка 11: note: Revealed type is "Any"
строка 12: note: Revealed type is "int"
строка 13: note: Revealed type is "str"
строка 15: error: "int" has no attribute "upper"  [attr-defined]
```

При каждом вызове анализатор **подбирает** T по аргументам: для `[1, 2]` это `int`, для `["a"]` — `str`. Затем подставляет найденное в результат.

Можно думать о `T` как о неизвестном в уравнении. Параметр `items: list[T]` и аргумент `[1, 2]` дают уравнение `list[T] = list[int]`, откуда `T = int`. Результат объявлен как `T`, значит, это `int`. Если уравнения противоречат друг другу, анализатор сообщает об ошибке.

### Старая и новая запись

```python
from typing import Generic, TypeVar

# до 3.12
T = TypeVar("T")
K = TypeVar("K")
V = TypeVar("V")

def first(items: list[T]) -> T: ...

class Cache(Generic[K, V]):               # класс объявляет свои переменные через Generic
    def get(self, key: K) -> V | None: ...

# с 3.12 — то же самое
def first_new[T](items: list[T]) -> T: ...

class CacheNew[K, V]:
    def get(self, key: K) -> V | None: ...
```

| | `TypeVar` + `Generic` | `[T]` |
|---|---|---|
| Где объявлена | на уровне модуля, одна на многих | прямо там, где нужна |
| Граница | `TypeVar("T", bound=Base)` | `[T: Base]` |
| Перечень | `TypeVar("T", int, str)` | `[T: (int, str)]` |
| По умолчанию (3.13) | `TypeVar("T", default=int)` | `[T = int]` |
| Вариантность | `covariant=True` вручную | выводится сама |

Одна и та же `T` в двух функциях — **не общая**: у каждого вызова своё значение. Смешивать в одном классе старую и новую запись нельзя. Ruff переводит старую в новую правилами `UP046` и `UP047`.

Имена принято давать короткие: `T` — просто тип, `K` и `V` — ключ и значение, `R` — результат, `E` — сущность. Если переменных больше двух, лучше полные слова: `Key`, `Entity`. В старом коде встречаются суффиксы `T_co` и `T_contra`: так помечали вариантность.

### Граница и перечень — разные вещи

Обе возможности ограничивают T, но отвечают на разные вопросы. Граница: «что этот тип как минимум умеет?» Перечень: «какой из этих нескольких типов выбран?»

```python
from typing import TypeVar, reveal_type

class Entity:
    id: int = 0

class User(Entity):
    name: str = ""

E = TypeVar("E", bound=Entity)            # граница: Entity или любой наследник
S = TypeVar("S", str, bytes)              # перечень: ровно str или ровно bytes

def refresh(entity: E) -> E:
    print(entity.id)                      # внутри доступно всё, что есть у границы
    return entity

def refresh_plain(entity: Entity) -> Entity:
    return entity

def concat(a: S, b: S) -> S:
    return a + b

class Name(str): ...

reveal_type(refresh(User()))              # тип сохранён
reveal_type(refresh_plain(User()))        # забыли, что это User
reveal_type(concat(Name("a"), Name("b"))) # перечень: результат str, а не Name
concat("a", b"b")
refresh("строка")
```

```
строка 24: note: Revealed type is "app.User"
строка 25: note: Revealed type is "app.Entity"
строка 26: note: Revealed type is "str"
строка 27: error: Value of type variable "S" of "concat" cannot be "Sequence[object]"  [type-var]
строка 28: error: Value of type variable "E" of "refresh" cannot be "str"  [type-var]
```

Самое поучительное — первые две строки вывода. Обе функции принимают `User`, но `refresh` помнит, что это `User`, а `refresh_plain` вернула `Entity`. После неё `user.name` стал бы ошибкой, хотя объект тот же самый. Если функция возвращает **то же, что получила**, нужна переменная типа, а не базовый класс.

Третья строка показывает особенность перечня: `Name` — наследник `str`, но результат стал просто `str`. Перечень выбирает один из записанных вариантов и о наследнике забывает.

- **`bound`** — «этот тип или его наследник», и точный тип сохраняется. Нужен чаще всего.
- **Перечень** — «один из этих, без смешивания». Нужен редко: `str` или `bytes`, `int` или `Decimal`.
- `concat(a: str | bytes, b: str | bytes)` — **другое**: разрешает смешать строку с байтами.

Как выбрать? Задайте вопрос: «может ли появиться новый подходящий тип, о котором я сейчас не знаю?» Для сущностей — да, их будут добавлять, нужна граница. Для «строка или байты» — нет, список закрыт навсегда, подойдёт перечень.

### Обобщённый репозиторий

Самое частое применение в backend — общий репозиторий. Хранение и поиск одинаковы для заказов, пользователей и товаров, меняется лишь тип сущности. Без дженериков пришлось бы либо копировать класс, либо возвращать `Entity` и приводить тип в каждом месте.

```python
from typing import Generic, TypeVar, reveal_type

class Entity:
    def __init__(self, id: int) -> None:
        self.id = id

class Order(Entity):
    total: int = 0

E = TypeVar("E", bound=Entity)

class Repository(Generic[E]):
    def __init__(self, model: type[E]) -> None:      # type[E] — сам класс, а не экземпляр
        self.model = model
        self.items: dict[int, E] = {}

    def add(self, entity: E) -> None:
        self.items[entity.id] = entity

    def get(self, id: int) -> E | None:
        return self.items.get(id)

    def create(self, id: int) -> E:
        return self.model(id)

orders = Repository(Order)                           # E выведен из аргумента
reveal_type(orders)
reveal_type(orders.get(1))
orders.create(1).total
orders.add(Entity(5))                                # не Order
```

```
строка 27: note: Revealed type is "app.Repository[app.Order]"
строка 28: note: Revealed type is "app.Order | None"
строка 30: error: Argument 1 to "add" of "Repository" has incompatible type "Entity"; expected "Order"  [arg-type]
```

Строка `Repository(Order)` не содержит слова `int` или `Order` в скобках, но тип выведен: `model: type[E]` получил класс `Order`, следовательно, `E = Order`. Дальше всё известно: `get` вернёт `Order | None`, `create` — `Order`, у которого есть `total`. Попытка положить обычный `Entity` отвергнута.

Один класс — и точные типы для каждой сущности. Так устроены `Mapped[int]` в SQLAlchemy и `Page[T]` в библиотеках для FastAPI.

Обратите внимание на приём `model: type[E]`. Во время работы переменная типа не существует, поэтому написать `E(id)` внутри класса нельзя: Python не знает, что такое `E`. Сам класс приходится передавать как обычный аргумент. Заодно по нему выводится и тип.

### Что остаётся во время работы

Почти ничего: типы стираются. Python не проверяет, что лежит в `Box[int]`.

```python
from typing import Generic, TypeVar, get_args

T = TypeVar("T")

class Box(Generic[T]):
    def __init__(self, value: T): self.value = value

print(Box[int]("строка").value)                      # никто не возразил
print(type(Box[int](1)) is Box, get_args(Box[int]))  # но параметр можно узнать

class IntBox(Box[int]): ...
print(get_args(IntBox.__orig_bases__[0]))            # так Pydantic и FastAPI узнают тип

try:
    isinstance([1], list[int])
except TypeError as error:
    print(error)
```

```
строка
True (<class 'int'>,)
(<class 'int'>,)
isinstance() argument 2 cannot be a parameterized generic
```

Это называется **стиранием типов**. Квадратные скобки при выполнении почти ничего не значат: `Box[int]` — тот же класс `Box`, к которому приложена записка «параметр — int». Python её не читает, но прочитать можете вы. Pydantic, увидев `Page[Order]`, достаёт `Order` из этой записки и проверяет по нему данные.

### Ошибки с TypeVar

```python
from typing import TypeVar

T = TypeVar("T")

def show(value: T) -> None:              # T встречается один раз: связывать нечего
    print(value)

def make() -> T:                         # неоткуда узнать T
    raise NotImplementedError

def default(items: list[T]) -> T:
    return items[0] if items else None   # None — это не T
```

```
строка 8: error: A function returning TypeVar should receive at least one argument containing the same TypeVar  [type-var]
строка 12: error: Incompatible return value type (got "T | None", expected "T")  [return-value]
```

Простая проверка: переменная типа должна встречаться **минимум дважды**. Её смысл — связать два места. Если место одно, связывать нечего. Функция `make` нарушает это с другой стороны: `T` есть только в результате, и никакой аргумент не подскажет, каким он должен быть. Вызывающий может «потребовать» любой тип, а функция его не обеспечит.

- **Встречается один раз — не нужен.** Пишите `object`: `def show(value: object)`. Mypy об этом молчит, но смысла в такой переменной нет.
- **Только в результате** — обман: функция обещает вернуть что угодно.
- **`-> T | None`**, если значения может не быть.

**Родственники.** `ParamSpec` — переменная для **списка параметров**, `TypeVarTuple` — для произвольного числа типов; обоим посвящён раздел 7.7. `Self` — короткая замена `TypeVar` для «тип этого же класса» (раздел 7.9).

---

## 7.6. Протоколы

**`Protocol`** описывает, что объект **умеет**, а не от кого происходит. Класс подходит, если у него есть нужные методы с нужными сигнатурами. Наследовать ничего не надо.

Обычная жизненная аналогия — розетка. Ей неважно, кто изготовил прибор и есть ли у него сертификат от производителя розеток. Важно, что вилка подходит по форме. ABC требует сертификат, протокол смотрит на вилку.

Это «утиная типизация» — «крякает как утка, значит утка», — но проверенная до запуска. Научное название — **структурная** типизация. Обычные классы и ABC проверяются **номинально**: по имени в списке предков (см. [[py-04-classes#4.7. Абстрактные классы ABC|раздел 4.7]]).

### Основа

Нужно отправлять уведомления: сегодня по почте, завтра через SMS. Функции `notify` всё равно, как именно, лишь бы у объекта был метод `send`. Запишем это требование:

```python
from typing import Protocol

class Sender(Protocol):
    def send(self, to: str, text: str) -> bool: ...

class Email:                                         # не знает о Sender
    def send(self, to: str, text: str) -> bool:
        return True

class Broken:
    def send(self, to: str) -> bool:                 # не хватает параметра
        return True

def notify(sender: Sender) -> None:
    sender.send("a@x", "привет")

notify(Email())
notify(Broken())
```

```
строка 18: error: Argument 1 to "notify" has incompatible type "Broken"; expected "Sender"  [arg-type]
строка 18: note: Following member(s) of "Broken" have conflicts:
строка 18: note:     Expected:
строка 18: note:         def send(self, to: str, text: str) -> bool
строка 18: note:     Got:
строка 18: note:         def send(self, to: str) -> bool
```

Класс `Email` ни разу не упомянул `Sender`, не импортировал его и может находиться в чужой библиотеке. Он подошёл, потому что у него есть метод с той же сигнатурой. `Broken` тоже имеет метод `send`, но с другими параметрами, и проверяющий показал обе сигнатуры рядом.

Анализатор не только отказал, но и показал, чем сигнатуры различаются. ABC во время работы заметил бы лишь отсутствие имени.

### Договор пишет тот, кто пользуется

Это главное отличие в мышлении.

Привычный порядок обратный: автор репозитория объявляет интерфейс со всеми методами, а пользователи подстраиваются. Но автор не знает, кому что понадобится, и интерфейс растёт. Если же каждый потребитель описывает **своё**, получается несколько маленьких договоров, и любой из них легко выполнить. Это четвёртая буква из SOLID, разделение интерфейсов, только без церемоний.

Сервису заказов нужно только найти пользователя, и он объявляет **ровно это**, хотя у репозитория тридцать методов:

```python
from dataclasses import dataclass
from typing import Protocol

@dataclass
class User:
    id: int
    email: str

# --- orders/service.py: сервис говорит, что ему нужно ---
class UserFinder(Protocol):
    def find(self, user_id: int) -> User | None: ...

class Notifier(Protocol):
    def __call__(self, email: str, text: str) -> None: ...     # подойдёт и обычная функция

class OrderService:
    def __init__(self, users: UserFinder, notify: Notifier) -> None:
        self.users, self.notify = users, notify

    def create(self, user_id: int) -> str:
        user = self.users.find(user_id)
        if user is None:
            return "нет такого пользователя"
        self.notify(user.email, "заказ создан")
        return "создан"

# --- infrastructure: настоящий класс ничего не знает о сервисе ---
class SqlUserRepository:
    def find(self, user_id: int) -> User | None: ...
    def save(self, user: User) -> None: ...
    def delete(self, user_id: int) -> None: ...

# --- тест: заглушка в три строки, без библиотеки моков ---
class FakeUsers:
    def find(self, user_id: int) -> User | None:
        return User(1, "a@x") if user_id == 1 else None

sent = []
service = OrderService(FakeUsers(), lambda email, text: sent.append(email))
print(service.create(1), service.create(2), sent)
```

```
создан нет такого пользователя ['a@x']
```

Посмотрите, кто от кого зависит. `OrderService` знает только о двух маленьких протоколах, объявленных **рядом с ним**. `SqlUserRepository` не знает ни о сервисе, ни о протоколах. Соединяет их тот, кто запускает программу. Поэтому сервис можно проверить без базы, а базу заменить, не открывая его код.

`Notifier` показывает ещё одну возможность: протокол с методом `__call__` описывает вызываемое. Вместо класса мы передали `lambda`, и это законно.

Что это дало:

- сервис **не импортирует** базу: зависимость направлена внутрь, как требует чистая архитектура (см. [[architecture/architecture|architecture]]);
- заглушка реализует один метод, а не тридцать;
- по протоколу сразу видно, что сервису нужно.

Когда протокол не нужен? Когда реализация одна, подменять её незачем, а импортировать можно напрямую. Протокол ради протокола добавляет прыжок при чтении: вместо перехода к коду редактор приводит к пустому описанию.

### Атрибуты и свойства

Протокол может требовать не только методы, но и поля. Здесь есть тонкость: одно дело — прочитать имя, другое — его поменять.

```python
from dataclasses import dataclass
from typing import Protocol

class HasName(Protocol):
    name: str                                        # можно и читать, и менять

class ReadableName(Protocol):
    @property
    def name(self) -> str: ...                       # достаточно чтения

@dataclass(frozen=True)
class Tag:
    name: str

def rename(target: HasName) -> None:
    target.name = "новое"

def show(source: ReadableName) -> str:
    return source.name

show(Tag("a"))
rename(Tag("a"))                                     # поле неизменяемое
```

```
строка 22: error: Argument 1 to "rename" has incompatible type "Tag"; expected "HasName"  [arg-type]
строка 22: note: Protocol member HasName.name expected settable variable, got read-only attribute
```

Логика такая. `HasName` обещает, что имя можно **менять**: функция `rename` этим пользуется. У замороженного `Tag` менять нельзя, значит, обещание не выполнено. `ReadableName` просит только читать, и `Tag` подходит. Чем меньше протокол требует, тем больше классов ему соответствует.

**Если нужно только читать, объявляйте свойство.** Простой атрибут требует, чтобы его можно было и менять, поэтому неизменяемые классы не подойдут.

### Обобщённый протокол

```python
from typing import Protocol, reveal_type

class Entity(Protocol):
    @property
    def id(self) -> int: ...

class Repository[T: Entity](Protocol):
    def get(self, id: int) -> T | None: ...
    def add(self, item: T) -> None: ...

class Order:
    def __init__(self, id: int) -> None:
        self.id = id

class MemoryOrders:
    def __init__(self) -> None:
        self.data: dict[int, Order] = {}
    def get(self, id: int) -> Order | None:
        return self.data.get(id)
    def add(self, item: Order) -> None:
        self.data[item.id] = item

def copy_all[T: Entity](source: Repository[T], target: Repository[T], ids: list[int]) -> None:
    for id in ids:
        if (item := source.get(id)) is not None:
            target.add(item)

orders = MemoryOrders()
copy_all(orders, orders, [1])                        # T подобран: Order
repo: Repository[Order] = orders
reveal_type(repo.get(1))
```

```
строка 31: note: Revealed type is "app.Order | None"
```

Здесь соединились обе идеи. Функция `copy_all` говорит: «дайте два хранилища **одного и того же** вида сущностей». Вид неважен, лишь бы у него был `id`. Хранилища тоже любые, лишь бы умели `get` и `add`. Передать хранилище заказов и хранилище пользователей вместе не получится, потому что `T` должен быть один.

`TypeVar` и `Protocol` работают вместе: первый связывает типы, второй говорит, что они умеют.

### Проверка во время работы

Всё сказанное выше происходит до запуска. А если вид объекта нужно узнать **во время** работы, например закрыть только то, что закрывается?

Обычный протокол в `isinstance` запрещён.

`@runtime_checkable` разрешает, но смотрит **только на имена**:

```python
from typing import Protocol, runtime_checkable

class Plain(Protocol):
    def close(self) -> None: ...

@runtime_checkable
class Closable(Protocol):
    def close(self) -> None: ...

class Shop:
    def close(self, reason, at): ...                 # совсем другой close

print(isinstance(Shop(), Closable), isinstance(1, Closable))
try:
    isinstance(Shop(), Plain)
except TypeError as error:
    print(error)
```

```
True False
Instance and class checks can only be used with @runtime_checkable protocols
```

Почему проверка такая слабая? Во время работы Python не хранит удобного способа сравнить сигнатуры, и делать это при каждом `isinstance` было бы медленно. Поэтому он смотрит на имена. Настоящую проверку уже выполнил анализатор до запуска.

`Shop` прошёл проверку, хотя вызов `close()` без аргументов упадёт. Поэтому `isinstance` с протоколом — грубый фильтр, а не гарантия.

### Явное наследование

Наследовать протокол **можно**, если хочется, чтобы анализатор проверил класс на месте, а не там, где его используют:

```python
from typing import Protocol

class Storage(Protocol):
    def get(self, key: str) -> bytes: ...
    def put(self, key: str, data: bytes) -> None: ...

class S3(Storage):                                   # явно: «я собираюсь быть хранилищем»
    def get(self, key: str) -> str:
        return ""

S3()
```

```
строка 8: error: Return type "str" of "get" incompatible with return type "bytes" in supertype "Storage"  [override]
строка 11: error: Cannot instantiate abstract class "S3" with abstract attribute "put"  [abstract]
строка 11: note: "put" is implicitly abstract because it has an empty function body. If it is not meant to be abstract, explicitly `return` or `return None`.
```

Без явного наследования ошибка появилась бы только там, где `S3` передают в функцию, ожидающую `Storage`, возможно, в другом файле. С ним проверяющий сразу указал на оба расхождения: `get` возвращает не тот тип, а `put` не написан вовсе.

Другой способ, без наследования, — строка-проверка рядом с классом: `_: type[Storage] = S3`.

### Где протоколы уже есть

Вы пользовались ими, не замечая: `Iterable`, `Sized`, `Hashable`, `Callable`, `SupportsInt`, `SupportsAbs`. Поэтому `for` работает с любым объектом, у которого есть `__iter__`.

### Частые ошибки

- **Имя параметра — часть договора.** Протокол с `find(self, user_id)` и класс с `find(self, id)` не совпадут: вызвать могли бы и `find(user_id=1)`. Если имя неважно, сделайте параметр позиционным: `def find(self, user_id: int, /)`.
- **`async def` и `def` — разные методы.** Первый возвращает корутину.
- **Слишком широкий протокол** теряет смысл. Один-три метода — обычный размер. Большой собирают из маленьких: `class ReadWrite(Reader, Writer, Protocol): ...` — слово `Protocol` в конце обязательно, иначе получится обычный класс.
- **Протокол на каждый класс «для порядка».** Нужен там, где реализаций две или больше, считая заглушку в тесте.

---

## 7.7. ParamSpec и TypeVarTuple

`TypeVar` заменяет **один** тип. Но бывает, что переменной должно стать нечто большее:

| | Что обозначает | Новая запись | До 3.12 |
|---|---|---|---|
| `TypeVar` | один тип | `[T]` | `TypeVar("T")` |
| **`ParamSpec`** | **все параметры функции**: имена, типы, значения по умолчанию | `[**P]` | `ParamSpec("P")` |
| **`TypeVarTuple`** | **несколько типов подряд**, сколько угодно | `[*Ts]` | `TypeVarTuple("Ts")` |

Звёздочки те же, что в вызове функции: `*` — позиционное, `**` — параметры целиком.

### ParamSpec: какую задачу решает

Декоратор возвращает другую функцию. Без `ParamSpec` о её параметрах нечего сказать, кроме «любые».

Напишем два одинаковых по поведению декоратора. Они ничего не делают, просто возвращают функцию. Разница только в аннотациях:

```python
from collections.abc import Callable
from typing import reveal_type

def loose[R](function: Callable[..., R]) -> Callable[..., R]:      # «...» — любые параметры
    return function

def exact[**P, R](function: Callable[P, R]) -> Callable[P, R]:     # P запоминает их все
    return function

@loose
def pay(order_id: int, *, amount: float = 1.0) -> bool:
    return True

@exact
def refund(order_id: int, *, amount: float = 1.0) -> bool:
    return True

reveal_type(pay)
reveal_type(refund)

pay("не число", amuont=5)                 # две ошибки, и обе не замечены
refund("не число", amuont=5)
```

```
строка 18: note: Revealed type is "def (*Any, **Any) -> bool"
строка 19: note: Revealed type is "def (order_id: int, *, amount: float =) -> bool"
строка 22: error: Unexpected keyword argument "amuont" for "refund"; did you mean "amount"?  [call-arg]
строка 22: error: Argument 1 to "refund" has incompatible type "str"; expected "int"  [arg-type]
```

После `loose` тип функции стал `def (*Any, **Any) -> bool`: «принимает что угодно». Поэтому вызов с двумя ошибками прошёл молча. После `exact` тип остался прежним, вплоть до имени `amount` и его значения по умолчанию, и анализатор даже подсказал исправление опечатки.

Декоратор с `Callable[..., R]` **выключает проверку** у всего, что украшает. Если таким сделан общий `@logged`, непроверяемым становится весь сервис. С `ParamSpec` остаются даже имена параметров, поэтому работают и подсказки в редакторе.

Это незаметная беда. Проект может гордиться строгим mypy, но стоит украсить обработчики общим `@logged` без `ParamSpec`, и половина вызовов не проверяется, причём никакого предупреждения не будет. Проверить свой проект просто: `reveal_type` на любой украшенной функции. Видите `(*Any, **Any)` — декоратор пора исправить.

### `P.args` и `P.kwargs`

Внутри обёртки параметры принимают и передают дальше особой парой. Она неделима: только вместе и только в таком виде.

```python
import functools
import time
from collections.abc import Callable

def timed[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(function)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        started = time.perf_counter()
        try:
            return function(*args, **kwargs)
        finally:
            print(function.__name__, time.perf_counter() - started)
    return wrapper

def broken[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        return function(*args)            # забыли kwargs
    return wrapper
```

```
строка 17: error: Too few arguments  [call-arg]
```

Анализатор поймал забытые `kwargs`, хотя о параметрах будущей функции ничего не известно. Он рассуждает так: `P` — это **все** параметры, а передана только позиционная часть, значит, чего-то может не хватить. Правило простое: получили пару — передайте пару.

### Декоратор с параметрами

Здесь три уровня: `retry(times=3)` возвращает декоратор, тот — обёртку. В момент вызова `retry(times=3)` украшаемая функция ещё неизвестна, поэтому `P` и `R` должны дождаться следующего шага.

```python
import functools
from collections.abc import Callable
from typing import reveal_type

def retry[**P, R](times: int) -> Callable[[Callable[P, R]], Callable[P, R]]:
    def decorator(function: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(function)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            for _ in range(times - 1):
                try:
                    return function(*args, **kwargs)
                except ConnectionError:
                    continue
            return function(*args, **kwargs)
        return wrapper
    return decorator

@retry(times=3)
def load(url: str, timeout: float = 5) -> bytes:
    return b""

reveal_type(load)
load(url=1)
```

```
строка 22: note: Revealed type is "def (url: str, timeout: float =) -> bytes"
строка 23: error: Argument "url" to "load" has incompatible type "int"; expected "str"  [arg-type]
```

Анализатор видит, что `P` и `R` встречаются только в **результате** `retry`, и откладывает подстановку до применения декоратора. Длинный тип из вложенных `Callable` приходится повторять в каждом таком декораторе. Его можно назвать один раз — протоколом с обобщённым `__call__`:

```python
import functools
from collections.abc import Callable
from typing import Protocol, reveal_type

class Decorator(Protocol):                           # «сохраняет любую функцию как есть»
    def __call__[**P, R](self, function: Callable[P, R], /) -> Callable[P, R]: ...

def retry(times: int) -> Decorator:
    def decorator[**P, R](function: Callable[P, R], /) -> Callable[P, R]:
        @functools.wraps(function)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            return function(*args, **kwargs)
        return wrapper
    return decorator

@retry(times=3)
def load(url: str, timeout: float = 5) -> bytes:
    return b""

reveal_type(load)
```

```
строка 20: note: Revealed type is "def (url: str, timeout: float =) -> bytes"
```

Протокол `Decorator` читается: «это нечто, что можно вызвать с функцией, и оно вернёт функцию с **теми же** параметрами и результатом». Важно, что `**P` и `R` стоят у метода `__call__`, а не у самого класса: для каждой украшаемой функции они свои. Теперь `retry`, `timed`, `logged` и любой другой декоратор, сохраняющий сигнатуру, описываются одним словом.

### Concatenate: добавить или убрать параметр

Частый случай — декоратор сам подставляет первый аргумент: соединение, сессию, пользователя. Снаружи этого параметра быть уже не должно.

Функции для работы с базой почти всегда принимают сессию первым параметром. Открывать и закрывать её в каждом месте вызова утомительно, поэтому хочется декоратор, который сделает это сам:

```python
import functools
from collections.abc import Callable
from typing import Concatenate, reveal_type

class Session:
    def commit(self) -> None: ...

def in_transaction[**P, R](function: Callable[Concatenate[Session, P], R]) -> Callable[P, R]:
    @functools.wraps(function)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        session = Session()
        result = function(session, *args, **kwargs)        # подставили первым
        session.commit()
        return result
    return wrapper

@in_transaction
def create_order(session: Session, user_id: int, note: str = "") -> int:
    return user_id

reveal_type(create_order)
create_order(7, note="срочно")
create_order(Session(), 7)                                 # сессию передавать больше нельзя
```

```
строка 21: note: Revealed type is "def (user_id: int, note: str =) -> int"
строка 23: error: Argument 1 to "create_order" has incompatible type "Session"; expected "int"  [arg-type]
строка 23: error: Argument 2 to "create_order" has incompatible type "int"; expected "str"  [arg-type]
```

Проследите путь параметров. Исходная функция хочет `(session, user_id, note)`. Тип аргумента декоратора разделяет их: `Session` отдельно, остальное — `P`. Возвращается функция только с `P`, то есть `(user_id, note)`. Поэтому для вызывающего параметра `session` не существует, и попытка его передать стала ошибкой.

Так анализатор понимает зависимости, которые вы подставляете сами. Без `Concatenate` пришлось бы либо отключить проверку, либо делать `session` необязательным и бояться, что его забудут.

`Concatenate[Session, P]` читается «сначала `Session`, потом всё остальное». Наоборот, `Callable[P, R]` → `Callable[Concatenate[User, P], R]` **добавляет** параметр. Работает только с **позиционными в начале**: именованный параметр так не добавить.

### Асинхронные функции

У `async def` результат — корутина, поэтому в типе стоит `Awaitable`:

```python
import asyncio
import functools
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, reveal_type

def limited[**P, R](seconds: float) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Coroutine[Any, Any, R]]]:
    def decorator(function: Callable[P, Awaitable[R]]) -> Callable[P, Coroutine[Any, Any, R]]:
        @functools.wraps(function)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            async with asyncio.timeout(seconds):
                return await function(*args, **kwargs)
        return wrapper
    return decorator

@limited(seconds=2)
async def fetch(url: str) -> bytes:
    return b""

async def main() -> None:
    reveal_type(await fetch("a"))
    await fetch(1)
```

```
строка 20: note: Revealed type is "bytes"
строка 21: error: Argument 1 to "fetch" has incompatible type "int"; expected "str"  [arg-type]
```

Проверка сработала сквозь два слоя: `limited(seconds=2)` вернул декоратор, тот — обёртку, а `fetch(1)` всё равно отвергнут. Результат `await` определён как `bytes`, то есть `R` — это то, что получится **после** ожидания, а не сама корутина.

**Принимают широкое** (`Awaitable`), **возвращают точное** (`Coroutine`): корутину можно отдать в `create_task`, а произвольный `Awaitable` — нет.

Один декоратор и для синхронных, и для асинхронных функций описать можно двумя перегрузками, но читается это тяжело. Чаще делают два декоратора с понятными именами либо оставляют только асинхронный: в асинхронном сервисе синхронных обработчиков обычно единицы.

### Не только декораторы

`ParamSpec` описывает любую функцию, которая вызывает другую «с её же аргументами». Так объявлены `asyncio.to_thread`, `executor.submit`, `contextvars.Context.run`:

```python
from collections.abc import Callable

class Task[**P, R]:                                        # как задача в Celery
    def __init__(self, function: Callable[P, R]) -> None:
        self.function = function
        self.queue: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def __call__(self, *args: P.args, **kwargs: P.kwargs) -> R:
        return self.function(*args, **kwargs)              # выполнить сейчас

    def delay(self, *args: P.args, **kwargs: P.kwargs) -> None:
        self.queue.append((args, kwargs))                  # отложить — с той же проверкой

def run[**P, R](function: Callable[P, R], *args: P.args, **kwargs: P.kwargs) -> R:
    return function(*args, **kwargs)

@Task
def send_email(to: str, urgent: bool = False) -> int:
    return 1

send_email.delay("a@x", urgent=True)
send_email.delay("a@x", urgnet=True)                       # опечатка поймана до очереди
run(send_email, 5)
```

```
строка 22: error: Unexpected keyword argument "urgnet" for "delay" of "Task"; did you mean "urgent"?  [call-arg]
строка 23: error: Argument 2 to "run" has incompatible type "int"; expected "str"  [arg-type]
```

Один и тот же `P` использован в двух методах, `__call__` и `delay`. Поэтому «выполнить сейчас» и «отложить» гарантированно принимают одинаковые аргументы. Переименуете параметр функции — и анализатор покажет все устаревшие вызовы `delay`, включая те, что в других модулях.

Последнее ценно на практике: у обычного `delay(*args, **kwargs)` опечатка обнаружилась бы в воркере, уже после ответа пользователю.

Настоящий `delay` в Celery типизирован слабо, и многие проекты пишут над ним тонкую обёртку вроде этой. Двадцать строк один раз избавляют от целого вида ошибок: задача поставлена с неверными аргументами, упала в воркере и оказалась в очереди повторов.

**Чего `ParamSpec` не умеет:**

- изменить или убрать параметр **из середины**, добавить именованный;
- узнать о параметрах по отдельности: внутри обёртки `args` непрозрачен;
- проверить что-то во время работы: это только для анализатора.

---

### TypeVarTuple: сколько угодно типов

`tuple[T, ...]` — много значений **одного** типа. А как описать «кортеж из тех же типов, что у аргументов», если их число неизвестно?

```python
from typing import reveal_type

def pack_loose[T](*items: T) -> tuple[T, ...]:
    return items

def pack[*Ts](*items: *Ts) -> tuple[*Ts]:                  # каждый тип и его место сохранены
    return items

reveal_type(pack_loose(1, "a", 2.5))
reveal_type(pack(1, "a", 2.5))

number, text, rate = pack(1, "a", 2.5)
text.upper()
number.upper()
```

```
строка 9: note: Revealed type is "tuple[object, ...]"
строка 10: note: Revealed type is "tuple[Literal[1]?, Literal['a']?, float]"
строка 14: error: "int" has no attribute "upper"  [attr-defined]
```

Первая функция вынуждена подобрать **один** тип для числа, строки и дроби, и общим оказался только `object`: пользы от него мало. Вторая запомнила три типа по порядку, поэтому после распаковки известно, что `text` — строка, а `number` — число.

`*Ts` — это **список типов**, который раскрывается на месте, как `*args` в вызове. К нему можно добавлять соседей.

Попробуйте объяснить себе разницу так. `tuple[T, ...]` — коробка с неизвестным числом **одинаковых** предметов. `tuple[*Ts]` — поднос, на котором у каждого места свой предмет, и вы помните, что где стоит.

Два типичных преобразования — приписать столбец слева и отбросить первый:

```python
from typing import reveal_type

def with_id[*Ts](id: int, row: tuple[*Ts]) -> tuple[int, *Ts]:
    return (id, *row)

def drop_first[T, *Ts](row: tuple[T, *Ts]) -> tuple[*Ts]:
    return row[1:]

row = with_id(7, ("Анна", True))
reveal_type(row)
reveal_type(drop_first(row))
```

```
строка 10: note: Revealed type is "tuple[int, str, bool]"
строка 11: note: Revealed type is "tuple[str, bool]"
```

Читайте `tuple[int, *Ts]` как «сначала `int`, потом всё, что было». Функции меняют **форму** кортежа, и анализатор следит за каждым местом: добавили `int` в начало, убрали первый — остались `str` и `bool`.

### Где встречается

**Функция и её позиционные аргументы.** Так описан, например, `loop.call_soon`, который принимает только позиционные:

```python
from collections.abc import Callable

def call_later[*Ts](delay: float, function: Callable[[*Ts], None], *args: *Ts) -> None: ...

def notify(user_id: int, text: str) -> None: ...

call_later(5, notify, 1, "готово")
call_later(5, notify, "готово", 1)                         # перепутаны местами
call_later(5, notify, 1)                                   # не хватает
```

```
строка 8: error: Argument 2 to "call_later" has incompatible type "Callable[[int, str], None]"; expected "Callable[[str, int], None]"  [arg-type]
строка 9: error: Argument 2 to "call_later" has incompatible type "Callable[[int, str], None]"; expected "Callable[[int], None]"  [arg-type]
```

Обе ошибки были бы обнаружены только через пять секунд, когда таймер сработает и попытается вызвать `notify`. Причём трассировка указала бы внутрь планировщика, а не на строку, где перепутали аргументы. Проверка типов переносит находку туда, где ошибка сделана.

**Строка результата запроса**, у которой число и типы столбцов зависят от запроса:

```python
from typing import reveal_type

class Column[T]:
    def __init__(self, name: str) -> None:
        self.name = name

class Result[*Ts]:
    def one(self) -> tuple[*Ts]: ...  # type: ignore[empty-body]

class Query[*Ts]:
    def add[T](self, column: Column[T]) -> "Query[*Ts, T]": ...  # type: ignore[empty-body]
    def execute(self) -> Result[*Ts]: ...  # type: ignore[empty-body]

query: Query[()] = Query()
id, name = Column[int]("id"), Column[str]("name")
reveal_type(query.add(id).add(name).execute().one())
```

```
строка 16: note: Revealed type is "tuple[int, str]"
```

Каждый вызов `add` возвращает **новый тип** запроса, в котором на один столбец больше. В итоге `one()` знает, что вернёт пару «число, строка». Внутри это обычный конструктор запроса, вся работа происходит в аннотациях.

Каждый `add` дописывает тип в конец. Ещё одно применение — библиотеки массивов: там `*Ts` описывает размерности.

**Ограничения:**

- в одном списке параметров может быть только **один** `TypeVarTuple`: иначе неясно, где кончается первый;
- нельзя преобразовать каждый элемент: «получить `Awaitable[T1], Awaitable[T2]…`, вернуть `T1, T2…`» не выразить. Поэтому `asyncio.gather` до сих пор описан набором перегрузок для одного, двух, трёх… аргументов.

### Unpack: точные `**kwargs`

Рядом живёт полезный приём: описать именованные аргументы через `TypedDict`.

Обёртка над HTTP-клиентом принимает адрес и передаёт остальное дальше через `**options`. Удобно писать, но для анализатора это «любые параметры любого типа».

```python
from typing import NotRequired, TypedDict, Unpack

class RequestOptions(TypedDict):
    timeout: NotRequired[float]
    retries: NotRequired[int]
    token: str

def request(url: str, **options: Unpack[RequestOptions]) -> None: ...

def get(url: str, **options: Unpack[RequestOptions]) -> None:
    request(url, **options)                                # пробросить без потери проверки

get("/a", token="x", timeout=5)
get("/a", timeuot=5)
```

```
строка 14: error: Unexpected keyword argument "timeuot" for "get"; did you mean "timeout"?  [call-arg]
```

Опечатка `timeuot` поймана в самой внешней обёртке. Без `Unpack` функция `get(url, **options)` приняла бы всё, передала дальше, и ошибка возникла бы в глубине или, хуже, лишний параметр молча проигнорировали бы: запрос ушёл бы без таймаута.

`**options: int` означало бы «все значения — `int`». `Unpack` даёт имя и тип **каждому**, и не нужно повторять двадцать параметров в пяти обёртках над одним вызовом.

Приём удобен и для настроек с десятком необязательных полей: описание живёт в одном `TypedDict`, а функции-обёртки ссылаются на него. Добавили настройку — изменилось одно место.

### Когда это нужно

| Пишете | Нужно |
|---|---|
| обычный код сервиса | почти никогда |
| декоратор для команды | **`ParamSpec` — всегда** |
| обёртку «вызови функцию с этими аргументами» | `ParamSpec` |
| декоратор, подставляющий зависимость | `Concatenate` |
| обёртку над функцией с длинным списком настроек | `Unpack` |
| библиотеку с кортежами переменной длины | `TypeVarTuple` |

---

## 7.8. Вариантность

Кошка — животное. Список кошек — список животных? **Нет**, если список можно менять:

```python
from collections.abc import Sequence

class Animal: ...
class Cat(Animal): ...
class Dog(Animal): ...

def adopt(animals: list[Animal]) -> None:
    animals.append(Dog())                            # законно для списка животных

def count(animals: Sequence[Animal]) -> int:
    return len(animals)                              # только читает

cats: list[Cat] = [Cat()]
count(cats)
adopt(cats)                                          # иначе среди кошек оказалась бы собака
```

```
строка 15: error: Argument 1 to "adopt" has incompatible type "list[Cat]"; expected "list[Animal]"  [arg-type]
строка 15: note: "list" is invariant -- see https://mypy.readthedocs.io/en/stable/common_issues.html#variance
строка 15: note: Consider using "Sequence" instead, which is covariant
```

Разберите это как спор. «Кошка — животное, значит, список кошек — список животных». Возражение — в теле `adopt`: функция имеет полное право добавить в список животных собаку. Если бы вызов разрешили, в переменной `cats`, объявленной как список кошек, лежала бы собака. Запрет защищает **владельца списка**.

`Sequence` добавлять не умеет, поэтому спорить не о чем, и `count(cats)` проходит.

| | Смысл | Примеры |
|---|---|---|
| **ковариантно** | отдаёт: `Seq[Cat]` годится вместо `Seq[Animal]` | `Sequence`, `Iterable`, `tuple`, результат функции |
| **инвариантно** | и отдаёт, и принимает: только точное совпадение | `list`, `dict`, `set` |
| **контравариантно** | принимает: обработчик животных годится для кошек | параметры `Callable` |

Термины пугают, но запоминать их не нужно. Запомните вопрос: **могут ли через эту переменную положить что-то внутрь?** Если могут — тип обязан совпадать точно. Если только достают — годится и более узкий. А для обработчиков всё наоборот: тому, кто умеет обращаться с любым животным, можно поручить и кошек.

В новом синтаксисе (`class Box[T]`) вариантность выводится сама.

Практический вывод прост: «`list[A]` не подходит под `list[B]`» обычно лечится заменой `list` на `Sequence` в **параметре**.

---

## 7.9. Точные типы

Большинство ошибок с типами — не «строка вместо числа», а «**не то** число» или «**не та** строка». Идентификатор пользователя вместо номера заказа, `"rw"` вместо `"r"`, ключ с опечаткой. Для каждого случая есть точный инструмент:

```python
from typing import Final, Literal, NewType, NotRequired, TypedDict

UserId = NewType("UserId", int)                      # во время работы — обычный int
OrderId = NewType("OrderId", int)

def cancel(order: OrderId, by: UserId) -> None: ...

user, order = UserId(1), OrderId(2)
cancel(user, order)                                  # перепутаны местами

def open_file(mode: Literal["r", "w"]) -> None: ...
open_file("rw")

class Event(TypedDict):                              # обычный словарь с известными ключами
    id: int
    kind: str
    note: NotRequired[str]

event: Event = {"id": 1, "knid": "order"}

LIMIT: Final = 10
LIMIT = 20
```

```
строка 9: error: Argument 1 to "cancel" has incompatible type "UserId"; expected "OrderId"  [arg-type]
строка 9: error: Argument 2 to "cancel" has incompatible type "OrderId"; expected "UserId"  [arg-type]
строка 12: error: Argument 1 to "open_file" has incompatible type "Literal['rw']"; expected "Literal['r', 'w']"  [arg-type]
строка 19: error: Missing key "kind" for TypedDict "Event"  [typeddict-item]
строка 19: error: Extra key "knid" for TypedDict "Event"  [typeddict-unknown-key]
строка 22: error: Cannot assign to final name "LIMIT"  [misc]
```

Пять пойманных ошибок — пять разных видов путаницы. Перепутанные местами идентификаторы особенно поучительны: оба — числа, программа не упадёт, она отменит **не тот заказ**. Ни один обычный тест этого не заметит, если в нём `user_id` и `order_id` случайно равны единице.

- **`NewType`** стоит ноль во время работы и ловит перепутанные идентификаторы. Одна из самых недооценённых возможностей.
- **`TypedDict`** — для JSON, который остаётся словарём. Данные он **не проверяет**: пришедшее извне пропускайте через Pydantic.
- **`Annotated[int, Gt(0)]`** — тип плюс сведения для библиотек. На нём стоит FastAPI: `Annotated[Session, Depends(get_db)]`.

Вводить `NewType` лучше сразу для всех идентификаторов, а не для одного. Тогда путаница становится невозможной между любыми двумя. Создают такие значения в одном месте, обычно при чтении из базы или запроса, а дальше они переходят по программе уже с правильным именем.

### Перегрузка и `Self`

Встроенная `open` возвращает текст или байты в зависимости от режима. Как описать такое одной сигнатурой? Никак, нужно несколько:

```python
from typing import Literal, Self, overload, reveal_type

@overload
def read(path: str, binary: Literal[True]) -> bytes: ...
@overload
def read(path: str, binary: Literal[False] = False) -> str: ...
def read(path: str, binary: bool = False) -> bytes | str:
    return b"" if binary else ""

reveal_type(read("a"))
reveal_type(read("a", True))

class Query:
    def where(self, condition: str) -> Self:         # подкласс вернёт подкласс
        return self

class UserQuery(Query): ...
reveal_type(UserQuery().where("id = 1"))
```

```
строка 10: note: Revealed type is "str"
строка 11: note: Revealed type is "bytes"
строка 18: note: Revealed type is "app.UserQuery"
```

Перегрузка описывает связь, которую одной сигнатурой не выразить: тип результата зависит от **значения** аргумента. Для вызывающего `read("a")` — строка, `read("a", True)` — байты, и проверять тип результата не нужно. Объявления с `@overload` не выполняются, это только описание, а работает последняя функция.

`Self` решает другую задачу. Если бы `where` возвращал `Query`, то после `UserQuery().where(...)` методы наследника стали бы недоступны.

---

## 7.10. Аннотации во время работы

Аннотации доступны программе, и этим пользуются Pydantic, FastAPI, dataclass. До 3.14 они вычислялись при определении, поэтому ссылка на ещё не объявленный класс требовала кавычек. С 3.14 вычисление **отложено**.

Узел дерева ссылается на другие узлы, то есть на класс, который ещё не закончил создаваться. Посмотрим, как с этим справляется Python 3.14:

```python
import annotationlib

class Node:
    next: Node | None = None                 # класс упоминает сам себя без кавычек
    owner: Unknown = None                    # такого имени нет, и это ещё не ошибка

try:
    Node.__annotations__
except NameError as error:
    print("при вычислении:", error)
print(annotationlib.get_annotations(Node, format=annotationlib.Format.STRING))
```

```
при вычислении: name 'Unknown' is not defined
{'next': 'Node | None', 'owner': 'Unknown'}
```

Класс создан, хотя имени `Unknown` не существует. Аннотация теперь не вычисляется при определении, а хранится как «рецепт», который выполнят, когда спросят. Формат `STRING` позволяет прочитать её как текст, даже если имя так и не появилось.

`from __future__ import annotations` решал ту же задачу иначе: превращал все аннотации в строки. Библиотеки с этим мучились, и в новом коде он не нужен.

Прикладному программисту из всего этого важно одно: в 3.14 кавычки вокруг имён классов больше не нужны. Подробности понадобятся, если вы пишете библиотеку, которая сама читает аннотации: обращаться к ним напрямую через `__annotations__` теперь не лучший способ, для этого есть `annotationlib`.

**Импорт только ради типа** прячут, чтобы избежать цикла и не замедлять запуск:

```python
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models import Order            # во время работы не выполняется
```

Осторожно с FastAPI и Pydantic: им тип нужен **во время работы**, такой импорт приведёт к ошибке.

---

## 7.11. В проекте

```toml
[tool.mypy]
strict = true
warn_unreachable = true
plugins = ["pydantic.mypy"]

[[tool.mypy.overrides]]
module = "legacy.*"
ignore_errors = true                         # старое подтягиваем постепенно

[[tool.mypy.overrides]]
module = "somelib.*"
ignore_missing_imports = true                # у библиотеки нет типов
```

Главная ошибка внедрения — включить `strict` на старом проекте, увидеть четыре тысячи сообщений и выключить навсегда. Двигаться стоит от мест, где ошибка дороже всего: деньги, права, работа с базой. Там типы окупаются за неделю, а в скрипте для разовой выгрузки могут не окупиться никогда.

Как вводить в существующий проект:

1. Запустить без строгости, исправить настоящие ошибки: их найдётся несколько сразу.
2. Включить `strict` для новых модулей и ядра.
3. Добавить в CI. Проверка, которую можно не заметить, не работает.
4. Сокращать список исключений.

Правила:

- **`# type: ignore[код]`** — всегда с кодом и пояснением. `warn_unused_ignores` подскажет, когда он стал лишним.
- **`cast(T, x)`** ничего не проверяет: это обещание. Если обещание можно проверить через `isinstance`, проверяйте.
- **Сложный тип на пять строк** означает, что сложен код, а не типы.
- **Типы не заменяют тесты.** Они знают, что вернётся `int`, но не знают, тот ли.
- **Библиотека** с типами кладёт в пакет пустой файл `py.typed`, иначе проверяющий их не увидит.

---

## Практические задания

1. Включить mypy на одном модуле своего проекта. Разделить находки на настоящие ошибки и шум.
2. Ввести `NewType` для всех идентификаторов в одном сервисе.
3. Заменить абстрактный репозиторий на `Protocol` и убрать наследование.
4. Типизировать декоратор `retry` из [[py-03-functions#3.4. Декораторы|главы 3]] для синхронных и асинхронных функций через `overload`.
5. Описать ответ внешнего API через `TypedDict`, затем через Pydantic. Прислать неверные данные и сравнить.
6. Добавить в `Enum` значение и найти через `assert_never` все забытые места.
7. Написать `Page[T]` для ответов API: список и курсор. Сначала через `TypeVar` и `Generic`, затем новым синтаксисом.
8. Найти в проекте класс, которому передают весь репозиторий ради одного метода, и сузить зависимость протоколом.
9. Типизировать все декораторы проекта через `ParamSpec` и посчитать, сколько ошибок в вызовах открылось.
10. Написать `@with_user`, который подставляет текущего пользователя первым аргументом, через `Concatenate`.

## Вопросы для самопроверки

1. Что произойдёт при запуске, если передать строку в `x: int`?
2. Чем `Any` отличается от `object`?
3. Почему `list[Cat]` нельзя передать как `list[Animal]`, а `Sequence[Cat]` — можно?
4. Что теряет декоратор с `Callable[..., R]`?
5. Чем `Protocol` отличается от абстрактного класса?
6. Чем граница (`bound`) отличается от перечня типов?
7. Почему `TypeVar`, встречающийся в сигнатуре один раз, не нужен?
8. Почему протокол объявляет тот, кто пользуется?
9. Что проверяет `isinstance` с `@runtime_checkable`?
10. Что даёт `NewType` и сколько он стоит?
11. Почему импорт под `TYPE_CHECKING` ломает FastAPI?
12. Проверяет ли что-нибудь `cast`?
13. Что делает `Concatenate` и чего он не может?
14. Чем `tuple[*Ts]` отличается от `tuple[T, ...]`?
15. Почему `asyncio.gather` не описать через `TypeVarTuple`?

**Дальше:** [[py-08-asyncio]] — асинхронность.
