# 4. Классы: поиск атрибута, дескрипторы, метаклассы

Почему `user.name` в SQLAlchemy превращается в SQL, а `class User(BaseModel)` в Pydantic — в проверку данных? Магии нет: всё это стоит на одном механизме — как Python ищет атрибут. Глава идёт от него к дескрипторам, наследованию, dataclass и метаклассам. А в конце — о том, когда класс вообще не нужен.

Принципы проектирования (SOLID, композиция, паттерны) — в [[architecture/architecture|architecture]]. Протоколы и дженерики — в [[py-07-typing]].

---

## 4.1. Из чего состоит класс

Классы нужны не для того, чтобы «писать правильно», а для одной цели: держать вместе **данные и правила, по которым они меняются**. Баланс счёта не должен становиться отрицательным, у заказа не бывает оплаты до создания. Если данные лежат в словаре, правило придётся помнить в каждом месте, где их меняют. Если в классе — правило написано один раз, и обойти его трудно.

Класс — тоже объект. Экземпляр хранит свои данные в словаре `__dict__`, методы лежат в словаре класса.

Класс можно представить как две вещи сразу: чертёж и хранилище общего. Чертёж говорит, что делать при создании экземпляра. Хранилище содержит методы: они одни на всех, и незачем держать копию в каждом объекте. У экземпляра лежит только то, что у него **своё**.

```python
class User:
    role = "guest"                       # атрибут класса: один на всех

    def __init__(self, name):
        self.name = name                 # атрибут экземпляра

    def greet(self):
        return f"{self.name} ({self.role})"

anna, boris = User("Анна"), User("Борис")
print(vars(anna), "greet" in vars(User))
anna.role = "admin"                      # создан атрибут экземпляра, класс не тронут
print(anna.greet(), boris.greet(), vars(anna))
User.role = "user"
print(anna.greet(), boris.greet())
print(User.greet(boris) == boris.greet(), type(boris.greet), type(User.greet))
```

```
{'name': 'Анна'} True
Анна (admin) Борис (guest) {'name': 'Анна', 'role': 'admin'}
Анна (admin) Борис (user)
True <class 'method'> <class 'function'>
```

Проследите за `role`. У обоих пользователей собственного `role` нет, поэтому поиск продолжился в классе. Присваивание `anna.role = "admin"` не изменило класс: оно создало атрибут **в самой Анне**, и он заслонил общий. Когда затем поменяли `User.role`, Борис это увидел, а Анна — нет. Чтение ищет вверх, а обычная запись идёт в сам объект. Это правило объясняет большую часть главы; исключение из него, дескрипторы, разобрано ниже.

**`boris.greet()` — это `User.greet(boris)`.** Метод — обычная функция; привязка к объекту происходит при обращении через точку.

### Изменяемый атрибут класса

```python
class Cart:
    items = []                            # общий для всех корзин

    def add(self, item):
        self.items.append(item)           # не присваивание, а изменение общего объекта

a, b = Cart(), Cart()
a.add("чай")
print(b.items)
```

```
['чай']
```

Здесь, казалось бы, то же обращение к атрибуту класса, но результат другой. `self.items.append(...)` — это **чтение** `self.items` (нашли в классе) и изменение найденного списка. Записи в экземпляр не было, поэтому собственный список у корзины не появился. Обе корзины складывают товары в один.

Та же природа, что у списка в значении по умолчанию. Изменяемое создают в `__init__`.

### `__new__` и `__init__`

`Cls(...)` делает два шага: `__new__` **создаёт** объект, `__init__` **заполняет**. Первый переопределяют редко: для неизменяемых типов (в `__init__` менять уже поздно) и когда нужно вернуть существующий объект.

```python
class Percent(float):
    def __new__(cls, value):
        if not 0 <= value <= 100:
            raise ValueError("от 0 до 100")
        return super().__new__(cls, value)

    def __str__(self):
        return f"{float(self):g}%"

print(Percent(12.5), Percent(10) + 5)
```

```
12.5% 15.0
```

Почему нельзя было проверить в `__init__`? К моменту его вызова `float` уже создан, и поменять значение неизменяемого объекта нельзя. Проверка сработала бы, но округлить или исправить значение не вышло бы. Заметьте и вторую строку вывода: `Percent(10) + 5` дало обычный `float`, а не `Percent`. Операторы встроенных типов возвращают базовый тип, и наследование от них часто разочаровывает именно этим.

### Методы класса и статические

```python
class Money:
    def __init__(self, amount, currency):
        self.amount, self.currency = amount, currency

    @classmethod
    def parse(cls, text):                 # другой способ создать; cls работает и для подклассов
        amount, currency = text.split()
        return cls(int(amount), currency)

    @staticmethod
    def is_currency(code):                # просто функция, живущая рядом по смыслу
        return len(code) == 3 and code.isupper()

class Price(Money): ...

print(type(Price.parse("500 RUB")).__name__, Money.is_currency("rub"))
```

```
Price False
```

Разница между двумя видами — в том, что они получают первым аргументом. Методу класса передаётся **класс**, причём тот, через который его вызвали: `Price.parse` получил `Price` и создал именно `Price`. Напиши мы внутри `Money(...)`, подкласс возвращал бы объекты предка. Статический метод не получает ничего и нужен лишь для порядка: он лежит рядом с тем, к чему относится.

---

## 4.2. Специальные методы

Операторы и встроенные функции вызывают методы с двойным подчёркиванием. Определив их, объект ведёт себя как встроенный.

Это называется **моделью данных**, и в ней сила языка: ваш класс становится полноправным. `for` работает с вашим деревом, `in` — с вашей корзиной, `+` — с вашими деньгами. Пользователю класса не нужно запоминать названия методов: он пишет то же, что писал бы для списка или числа.

| Пишете | Вызывается |
|---|---|
| `len(x)`, `x[i]`, `i in x` | `__len__`, `__getitem__`, `__contains__` |
| `x + y`, `x += y` | `__add__` (или `y.__radd__`), `__iadd__` |
| `x == y`, `x < y`, `hash(x)` | `__eq__`, `__lt__`, `__hash__` |
| `x()`, `with x`, `for … in x` | `__call__`, `__enter__`/`__exit__`, `__iter__` |
| `print(x)`, `repr(x)` | `__str__`, `__repr__` |

```python
from functools import total_ordering

@total_ordering                           # достроит <=, >, >=
class Version:
    def __init__(self, text):
        self.parts = tuple(map(int, text.split(".")))

    def __repr__(self):
        return f"Version({'.'.join(map(str, self.parts))!r})"

    def __eq__(self, other):
        if not isinstance(other, Version):
            return NotImplemented         # «не знаю»: Python спросит второй операнд
        return self.parts == other.parts

    def __lt__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        return self.parts < other.parts

    def __hash__(self):
        return hash(self.parts)

print(sorted([Version("1.10"), Version("1.9"), Version("1.2.3")]))
print(Version("1.0") == Version("1.0"), Version("1.0") == "1.0", len({Version("1"), Version("1")}))
try:
    Version("1.0") < 5
except TypeError as error:
    print(error)
```

```
[Version('1.2.3'), Version('1.9'), Version('1.10')]
True False 1
'<' not supported between instances of 'Version' and 'int'
```

Почему `Version("1.0") == "1.0"` вернуло `False`, а сравнение `< 5` вызвало ошибку? В обоих случаях наш метод ответил `NotImplemented`. Для равенства у Python есть запасной ответ: не смогли сравнить — значит, не равны. Для порядка разумного ответа нет, и он сообщает об ошибке. Верни мы `False` сами, `Version < 5` молча давало бы ложь, и сортировка смешанного списка тихо ломалась бы.

Сортировка версий правильная, потому что сравниваются кортежи чисел. Строки `"1.10"` и `"1.9"` встали бы наоборот.

- **`NotImplemented` возвращают, а не бросают.** Это не `NotImplementedError`. Python попробует метод второго операнда, а затем сообщит понятную ошибку.
- **Определили `__eq__` — подумайте о `__hash__`.** Без него объекты станут нехешируемыми.
- **`__repr__` пишите всегда**: он виден в журнале, отладчике и внутри коллекций. По договорённости похож на код, создающий объект.
- **Специальные методы ищутся в классе, а не в экземпляре.** `x.__len__ = ...` на `len(x)` не повлияет.

Не увлекайтесь перегрузкой операторов. `+` уместен там, где читатель и без подсказки поймёт смысл: деньги, векторы, интервалы. `user + order` заставит открыть исходник. Самые полезные методы — скучные: `__repr__`, `__eq__`, `__len__`, `__iter__`, `__contains__`.

---

## 4.3. Как ищется атрибут

Точка в выражении `obj.name` выглядит как простейшая операция, но за ней стоит договор между несколькими участниками: словарём экземпляра, классом, его предками и особыми объектами-дескрипторами. Порядок их опроса и есть ответ на вопрос «почему атрибут ведёт себя так».

`obj.name` — это не чтение словаря, а алгоритм:

1. Найти `name` в **классе и его предках** (по MRO).
2. Нашли, и это **дескриптор данных** (есть `__set__`) — он главный.
3. Иначе посмотреть в `obj.__dict__`.
4. Иначе взять найденное в классе; если у него есть `__get__` — вызвать.
5. Ничего нет — вызвать `__getattr__`, если определён. Иначе `AttributeError`.

```python
class Demo:
    @property
    def fixed(self): return "свойство (дескриптор данных)"
    def method(self): return "метод (дескриптор без __set__)"
    def __getattr__(self, name): return f"__getattr__: {name}"

demo = Demo()
demo.__dict__["fixed"] = "в словаре"
demo.__dict__["method"] = "в словаре"
print(demo.fixed)                         # свойство важнее словаря
print(demo.method)                        # словарь важнее метода
print(demo.missing)
```

```
свойство (дескриптор данных)
в словаре
__getattr__: missing
```

Мы нарочно положили в словарь экземпляра одноимённые значения, чтобы увидеть, кто победит. Свойство `fixed` победило словарь: иначе проверку в сеттере легко было бы обойти. Метод проиграл: это позволяет подменить поведение одного объекта, чем пользуются тесты. Для отсутствующего имени вызвался `__getattr__`.

### `__getattribute__`: сам алгоритм

Всё, что описано выше, выполняет один метод — **`object.__getattribute__`**. Запись `obj.name` превращается в `type(obj).__getattribute__(obj, "name")`, а он уже обходит классы, дескрипторы и словарь.

Соберём его на Python и сравним с настоящим.

Прежде чем читать код, посмотрите на его план: сначала ищем имя в классах, затем решаем, кто важнее. Вся тонкость в том, что найденное в классе может быть «сильным» (дескриптор данных, шаг 2) или «слабым» (шаг 4), а между ними стоит словарь экземпляра.

```python
MISSING = object()

def lookup(obj, name):
    cls = type(obj)
    found = next((vars(base)[name] for base in cls.__mro__ if name in vars(base)), MISSING)   # 1. классы
    kind = type(found)
    if found is not MISSING and hasattr(kind, "__get__") and (hasattr(kind, "__set__") or hasattr(kind, "__delete__")):
        return kind.__get__(found, obj, cls)                       # 2. дескриптор данных
    if name in getattr(obj, "__dict__", {}):
        return obj.__dict__[name]                                  # 3. словарь экземпляра
    if found is not MISSING:
        return kind.__get__(found, obj, cls) if hasattr(kind, "__get__") else found            # 4. класс
    if hasattr(cls, "__getattr__"):
        return cls.__getattr__(obj, name)                          # 5. запасной путь
    raise AttributeError(name)

class Base:
    limit = 10
    def hello(self): return f"привет от {self.name}"

class User(Base):
    def __init__(self, name): self.name = name
    @property
    def title(self): return self.name.title()
    @classmethod
    def create(cls): return cls.__name__
    def __getattr__(self, name): return f"нет {name}"

user = User("анна")
user.__dict__.update(title="спрятано", limit=99)
for name in ("name", "limit", "title", "nope"):
    print(f"{name:6} {lookup(user, name)!r:14} совпало: {lookup(user, name) == getattr(user, name)}")
print(lookup(user, "hello")(), "|", lookup(user, "create")())
```

```
name   'анна'         совпало: True
limit  99             совпало: True
title  'Анна'         совпало: True
nope   'нет nope'     совпало: True
привет от анна | User
```

Функция из пятнадцати строк ответила так же, как сам Python, на всех случаях. Показательна строка `title`: в словаре лежало «спрятано», но свойство оказалось сильнее. А `limit` из словаря победил атрибут класса, потому что число — не дескриптор.

Последняя строка объясняет, откуда берутся привязанные методы. `hello` в классе — обычная функция. У функций есть `__get__`, и он возвращает новую функцию, в которую уже подставлен `self`. То есть привязка происходит **каждый раз при чтении атрибута**, а не при создании объекта.

Пятый шаг в действительности делает не сам `__getattribute__`, а интерпретатор: поймал `AttributeError` — вызвал `__getattr__`. Из этого следует ловушка, о которой ниже.

### `__getattr__` и `__getattribute__`

Имена похожи, поведение противоположное:

| | `__getattr__` | `__getattribute__` |
|---|---|---|
| Когда вызывается | обычный поиск **не удался** | **всегда**, при каждом обращении |
| Есть по умолчанию | нет | да, у `object` |
| Если ошибиться | лишь странные атрибуты | объект полностью неработоспособен |
| Цена | ноль для существующих | замедляет каждое обращение |
| Нужен | прокси, ленивая загрузка | почти никогда |

Увидеть разницу проще всего, если печатать каждое обращение. Класс ниже ничего не меняет в поведении, а только сообщает, о чём его спросили:

```python
class Watched:
    def __init__(self): self.x = 1
    def method(self): return self.x                       # self.x — тоже обращение

    def __getattribute__(self, name):
        print(f"  спросили {name}")
        return super().__getattribute__(name)             # обычный поиск поручить базе

    def __getattr__(self, name):
        return f"запасное значение для {name}"

w = Watched()
print("w.x =", w.x)
print("w.method() =", w.method())
print("w.missing =", w.missing)
```

```
  спросили x
w.x = 1
  спросили method
  спросили x
w.method() = 1
  спросили missing
w.missing = запасное значение для missing
```

Вызов одного метода дал два обращения: сначала `method`, потом `x` внутри него.

### Бесконечная рекурсия

Внутри `__getattribute__` **нельзя писать `self.что-то`**: это снова вызовет `__getattribute__`.

Почти каждый, кто впервые пишет этот метод, получает `RecursionError`. Причина в том, что слово «всегда» в описании нужно понимать буквально: любое обращение к атрибуту, в том числе сделанное внутри самого метода.

```python
class Wrong:
    def __init__(self): self.data = {"a": 1}
    def __getattribute__(self, name):
        return self.data[name]                            # self.data → __getattribute__("data") → …

class Right:
    def __init__(self): self.data = {"a": 1}
    def __getattribute__(self, name):
        data = object.__getattribute__(self, "data")      # в обход себя
        return data[name] if name in data else object.__getattribute__(self, name)

try:
    Wrong().a
except RecursionError as error:
    print("RecursionError:", error)
print(Right().a, Right().__class__.__name__)
```

```
RecursionError: maximum recursion depth exceeded
1 Right
```

В `Wrong` чтение `self.data` внутри `__getattribute__` снова вызывает `__getattribute__`, уже с именем `data`, а тот снова читает `self.data`. Остановиться негде. В `Right` словарь берётся через `object.__getattribute__`, то есть стандартным поиском, который о нашем методе не знает.

Всё нужное берут через `super().__getattribute__(...)` или `object.__getattribute__(self, ...)`.

С `__setattr__` та же история: он вызывается при **каждом** присваивании, и `self.x = 1` внутри него зациклится. Выход — `super().__setattr__(name, value)`:

```python
class Frozen:
    def __init__(self, **values):
        for name, value in values.items():
            super().__setattr__(name, value)              # мимо собственного запрета

    def __setattr__(self, name, value):
        raise AttributeError(f"{name}: объект неизменяемый")

    def __delattr__(self, name):
        raise AttributeError(f"{name}: удалять нельзя")

point = Frozen(x=1, y=2)
print(point.x)
try:
    point.x = 5
except AttributeError as error:
    print(error)
object.__setattr__(point, "x", 5)                         # запрет обходится всегда
print(point.x)
```

```
1
x: объект неизменяемый
5
```

Одна тонкость в конструкторе: `__init__` тоже присваивает атрибуты, и собственный запрет сработал бы и против него. Поэтому начальные значения записываются через `super().__setattr__`.

Именно так, через `__setattr__`, работает `dataclass(frozen=True)`. Последние строки напоминают: в Python это договорённость, а не защита.

### Что проходит мимо

`len(x)`, `x + y`, `x[0]`, `with x` ищут специальный метод **сразу в классе**, минуя `__getattribute__`. Поэтому прокси, построенный на нём, операторы не передаёт:

```python
class Proxy:
    def __init__(self, target): object.__setattr__(self, "_target", target)
    def __getattribute__(self, name):
        return getattr(object.__getattribute__(self, "_target"), name)

p = Proxy([3, 1, 2])
print(p.count(1), p.__len__())                            # явное обращение — работает
try:
    len(p)
except TypeError as error:
    print(error)

class FullProxy(Proxy):                                   # операторы перечисляют в классе
    def __len__(self): return len(object.__getattribute__(self, "_target"))
    def __getitem__(self, index): return object.__getattribute__(self, "_target")[index]

print(len(FullProxy([1, 2])), FullProxy([5, 6])[1], isinstance(p, list), type(p).__name__)
```

```
1 3
object of type 'Proxy' has no len()
2 6 True Proxy
```

Здесь видно, что обычные обращения прокси передаёт, а `len(p)` — нет. Функция `len` не пишет `p.__len__`, а смотрит сразу в `type(p)`. В классе `Proxy` такого метода нет, и содержимое `_target` никто не спросил.

Любопытна последняя строка: `isinstance` поверил прокси, потому что спросил `p.__class__` и получил `list`, а `type(p)` обмануть нельзя. На этом приёме держатся `Mock(spec=...)` и ленивые объекты Django.

Причина такого обхода — скорость и порядок: `hash(int)` должен спросить у **метакласса**, как хешировать класс, а не вызвать метод самого `int`.

### Ловушка: свойство и `__getattr__` вместе

```python
class Report:
    @property
    def total(self):
        return self.rowz                                  # опечатка внутри свойства

    def __getattr__(self, name):
        return f"<поле {name}>"

print(Report().total)

class Honest(Report):
    def __getattr__(self, name):
        raise AttributeError(f"у {type(self).__name__} нет поля {name}")

try:
    Honest().total
except AttributeError as error:
    print(error)
```

```
<поле rowz>
у Honest нет поля total
```

Представьте отладку: свойство возвращает странный текст вместо числа, ошибок нет. Или наоборот, Python утверждает, что поля `total` не существует, хотя вот оно, на экране. Оба случая отнимают часы, если не знать об этой связи.

В первом случае опечатка вернула строку вместо ошибки. Во втором сообщение жалуется на `total`, хотя виноват `rowz`: свойство бросило `AttributeError`, Python решил, что **самого `total` нет**, и пошёл запасным путём, а исходная ошибка потерялась. Если класс с `__getattr__` ведёт себя необъяснимо, проверяйте свойства первыми.

### Ловушка: копирование прокси

`copy` и `pickle` создают объект **без вызова `__init__`** и сразу спрашивают у него служебные методы.

Прокси-объект на `__getattr__` пишут часто: обёртка над соединением, ленивый клиент. Работает он хорошо, пока кто-нибудь не попробует его скопировать, передать в другой процесс или положить в кэш с `pickle`.

```python
import copy

class Lazy:
    def __init__(self, target): self._target = target
    def __getattr__(self, name): return getattr(self._target, name)

class Safe:
    def __init__(self, target): self._target = target
    def __getattr__(self, name):
        if name.startswith("_"):                          # служебное и собственное не делегировать
            raise AttributeError(name)
        return getattr(self._target, name)

for cls in (Lazy, Safe):
    try:
        print(cls.__name__, "скопирован:", copy.copy(cls([1, 2])).count(1))
    except RecursionError:
        print(cls.__name__, "RecursionError")
```

```
Lazy RecursionError
Safe скопирован: 1
```

Лекарство короткое: не отвечать на имена с подчёркиванием. Тогда на вопрос «умеешь ли ты копироваться по-особому?» прокси честно скажет «нет», и сработает обычный путь. Это правило стоит применять к любому `__getattr__`, даже если копировать объект вы не собираетесь: служебные вопросы задают и отладчики, и библиотеки проверки типов.

У пустого `Lazy` ещё нет `_target`, поиск `_target` ведёт в `__getattr__`, тот снова ищет `_target` — и так до предела.

### Сколько это стоит

Гибкость поиска не бесплатна. Измерим одно и то же чтение `obj.x` у четырёх классов:

```python
import timeit

class Plain:
    def __init__(self): self.x = 1

class WithGetattr(Plain):
    def __getattr__(self, name): raise AttributeError(name)

class WithProperty:
    @property
    def x(self): return 1

class WithGetattribute(Plain):
    def __getattribute__(self, name): return super().__getattribute__(name)

for cls in (Plain, WithGetattr, WithProperty, WithGetattribute):
    obj = cls()
    seconds = min(timeit.repeat("obj.x", globals={"obj": obj}, number=500_000, repeat=5)) / 500_000
    print(f"{cls.__name__:17} {seconds * 1e9:6.1f} нс")
```

```
Plain               27.3 нс
WithGetattr         28.1 нс
WithProperty        28.2 нс
WithGetattribute   122.2 нс
```

`__getattr__` существующим атрибутам не мешает. `__getattribute__` на Python замедляет **каждое** обращение, включая вызовы методов: интерпретатор уже не может запомнить, где лежит поле.

### Модуль тоже умеет

Функция `__getattr__` на уровне модуля вызывается, когда имени в нём нет. Так предупреждают о переименовании и откладывают тяжёлую загрузку.

Представьте библиотеку, в которой функцию переименовали. Просто удалить старое имя — сломать всех пользователей. Оставить оба — они останутся навсегда. Функция `__getattr__` в модуле позволяет старому имени работать, но с предупреждением:

```python
import importlib, pathlib, warnings

pathlib.Path("billing.py").write_text('''
import warnings

def create_invoice(): return "счёт"

def __getattr__(name):
    if name == "make_invoice":
        warnings.warn("make_invoice переименована в create_invoice", DeprecationWarning, stacklevel=2)
        return create_invoice
    raise AttributeError(f"в модуле нет {name}")
''')
importlib.invalidate_caches()

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    from billing import make_invoice
    print(make_invoice(), "|", caught[0].message)
```

```
счёт | make_invoice переименована в create_invoice
```

### Что выбрать

| Нужно | Инструмент |
|---|---|
| вычислить или проверить одно поле | `property` |
| одинаковое поведение многих полей | дескриптор |
| посчитать один раз | `functools.cached_property` |
| передать неизвестное другому объекту, загрузить по требованию | `__getattr__` |
| запретить изменение | `dataclass(frozen=True)`, затем `__setattr__` |
| вмешаться в чтение **существующих** полей всех сразу | `__getattribute__` |

Для последней строки настоящих поводов мало: отладочная слежка, полный прокси, запрет обращаться к закрытому объекту. Если рука тянется к `__getattribute__` в обычном коде, почти наверняка хватит дескриптора.

---

## 4.4. Дескрипторы

**Дескриптор** — объект в классе, который сам решает, что происходит при чтении и записи. `property`, методы, `classmethod`, поля ORM — всё это дескрипторы.

Зачем нужен ещё один механизм, если есть `property`? Свойство описывает **одно** поле. Если проверка «больше нуля» нужна цене, весу, количеству и скидке, придётся написать четыре одинаковых свойства. Дескриптор — это свойство, вынесенное в отдельный класс: написали один раз, применили сколько угодно.

```python
class Positive:
    def __set_name__(self, owner, name):          # Python сообщает, как нас назвали
        self.name = name

    def __get__(self, instance, owner=None):
        if instance is None:
            return self                           # обращение через класс
        return instance.__dict__[self.name]

    def __set__(self, instance, value):
        if value <= 0:
            raise ValueError(f"{self.name}: нужно больше нуля, получено {value}")
        instance.__dict__[self.name] = value

class Product:
    price = Positive()
    weight = Positive()

    def __init__(self, price, weight):
        self.price, self.weight = price, weight   # проходит через __set__

tea = Product(100, 5)
print(tea.price, vars(tea))
try:
    tea.weight = -1
except ValueError as error:
    print(error)
```

```
100 {'price': 100, 'weight': 5}
weight: нужно больше нуля, получено -1
```

Что происходит при `self.price = price` в конструкторе? Python находит в классе объект `Positive` с методом `__set__` и вызывает его, передав экземпляр и значение. Дескриптор проверяет и кладёт значение в словарь **этого** экземпляра под своим именем.

Частая ошибка — хранить значение в самом дескрипторе: `self.value = value`. Дескриптор один на весь класс, поэтому все товары получили бы одну цену. Данные должны лежать в экземпляре.

Имя поля дескриптор узнаёт через `__set_name__`: Python вызывает его при создании класса. До Python 3.6 имя приходилось повторять строкой: `price = Positive("price")`.

Теперь можно объяснить `User.age > 18` в SQLAlchemy: обращение **через класс** возвращает сам дескриптор, а его оператор `>` строит выражение.

```python
class Column:
    def __set_name__(self, owner, name): self.name = name
    def __get__(self, instance, owner=None):
        return self if instance is None else instance.__dict__.get(self.name)
    def __set__(self, instance, value): instance.__dict__[self.name] = value
    def __gt__(self, value): return f"{self.name} > {value!r}"

class User:
    age = Column()

user = User(); user.age = 30
print(User.age > 18, "|", user.age > 18)
```

```
age > 18 | True
```

Одно и то же имя `age` отвечает по-разному. Через экземпляр — числом 30, и сравнение даёт `True`. Через класс — самим объектом `Column`, у которого `>` возвращает не логическое значение, а **описание условия**. Именно поэтому в SQLAlchemy `select(User).where(User.age > 18)` превращается в SQL: Python ничего не сравнивал, он построил выражение.

### `property`

```python
class Temperature:
    def __init__(self, celsius):
        self.celsius = celsius

    @property
    def celsius(self): return self._celsius

    @celsius.setter
    def celsius(self, value):
        if value < -273.15:
            raise ValueError("ниже абсолютного нуля")
        self._celsius = value

    @property
    def fahrenheit(self): return self._celsius * 9 / 5 + 32

t = Temperature(20)
t.celsius = 25                            # обычное присваивание, но с проверкой
print(t.fahrenheit)
```

```
77.0
```

Обратите внимание на строку `self.celsius = celsius` в конструкторе: она тоже идёт через сеттер, поэтому проверка действует и при создании. Значение хранится в `_celsius`, а `fahrenheit` не хранится вовсе — вычисляется. Так не возникает двух полей, которые могут разойтись.

Поэтому в Python не пишут `get_x()` и `set_x()` заранее: начинают с обычного атрибута и превращают в свойство, когда понадобится логика. Вызывающий код не изменится.

Программистам, пришедшим из Java, это непривычно. Там поля закрывают методами заранее, потому что позже превратить поле в метод — значит сломать всех, кто им пользуется. В Python `t.celsius` может быть и полем, и свойством, а снаружи это неотличимо. Поэтому простое остаётся простым до тех пор, пока не понадобится проверка.

Свойство не должно удивлять: никаких сетевых запросов и тяжёлых расчётов за точкой.

---

## 4.5. `__slots__`

Словарь у каждого экземпляра дорог. `__slots__` заменяет его фиксированными местами.

Словарь — гибкая структура: в него можно добавить что угодно. За гибкость платят местом. Если все объекты класса имеют одни и те же два поля и никогда не получат третьего, гибкость не нужна.

Сколько стоит словарь, видно на ста тысячах одинаковых объектов:

```python
import sys, tracemalloc

class Plain:
    def __init__(self, x, y): self.x, self.y = x, y

class Slotted:
    __slots__ = ("x", "y")
    def __init__(self, x, y): self.x, self.y = x, y

for cls in (Plain, Slotted, dict):
    tracemalloc.start()
    items = [cls(x=i, y=i) for i in range(100_000)]
    print(f"{cls.__name__:8} {tracemalloc.get_traced_memory()[0] / 100_000:6.0f} байт на объект")
    tracemalloc.stop()

try:
    Slotted(1, 2).z = 3
except AttributeError as error:
    print(error)
```

```
Plain       128 байт на объект
Slotted      88 байт на объект
dict        224 байт на объект
'Slotted' object has no attribute 'z' and no __dict__ for setting new attributes
```

Разница в сорок байт кажется мелочью, но на десяти миллионах объектов это 400 мегабайт. Обычный словарь с теми же данными занимает ещё больше: в нём хранятся ключи и запас места.

Современный CPython хранит атрибуты обычного объекта без отдельного словаря, пока его не запросили, поэтому разрыв меньше, чем раньше. Но `vars(obj)` или `obj.__dict__` создадут словарь, и экономия пропадёт.

Когда включать слоты? Если класс создаётся в единичных экземплярах (сервис, настройки, клиент), экономия равна нулю, а неудобств прибавится. Если это строка таблицы, точка на карте или событие, которых миллионы, — включайте сразу. Проще всего через `@dataclass(slots=True)`.

Нужны слоты, когда объектов сотни тысяч. Побочная польза — опечатка в имени атрибута становится ошибкой. Плата: нельзя добавить атрибут на ходу, а при множественном наследовании слоты двух родителей конфликтуют.

---

## 4.6. Наследование и MRO

При нескольких родителях Python строит **один порядок обхода** (MRO) по алгоритму C3: потомок раньше предков, порядок родителей сохраняется.

Почему вообще возникает вопрос о порядке? Пока родитель один, всё просто: ищем вверх по цепочке. Но если `Logged` и `Cached` оба происходят от `Base`, а `Repository` — от них обоих, получается ромб, и к `Base` ведут две дороги. Какой `save` вызвать первым и сколько раз вызвать общий?

```python
class Base:
    def save(self): return ["Base"]

class Logged(Base):
    def save(self): return ["Logged"] + super().save()

class Cached(Base):
    def save(self): return ["Cached"] + super().save()

class Repository(Logged, Cached):
    def save(self): return ["Repository"] + super().save()

print(Repository().save())
print([cls.__name__ for cls in Repository.__mro__])

try:
    class Broken(Base, Logged): ...
except TypeError as error:
    print(str(error).splitlines()[0])
```

```
['Repository', 'Logged', 'Cached', 'Base']
['Repository', 'Logged', 'Cached', 'Base', 'object']
Cannot create a consistent method resolution order (MRO) for bases Base, Logged
```

Название этого порядка — **MRO**, method resolution order. Его можно посмотреть у любого класса в `__mro__`, и это первое, что стоит сделать, когда непонятно, чей метод вызвался.

Читая `Logged`, естественно подумать, что `super().save()` вызовет `Base.save`. Для самого `Logged` так и есть. Но у объекта `Repository` порядок другой: после `Logged` идёт `Cached`. `super()` смотрит на MRO **объекта**, а не класса, где написан.

Благодаря этому `Base.save` вызвался один раз, хотя к нему ведут два пути. Прямой вызов `Base.save(self)` в обоих классах выполнил бы его дважды: для подсчёта или записи в журнал это уже ошибка.

Последний пример невозможен логически: `Broken(Base, Logged)` требует, чтобы `Base` стоял раньше `Logged`, а `Logged` как потомок обязан стоять раньше `Base`. Python честно отказывается.

**`super()` — это не «родитель», а «следующий в MRO».** В `Logged` вызов `super().save()` попал в `Cached`, о котором `Logged` ничего не знает. На этом работают **миксины** — небольшие классы, добавляющие одно умение. Чтобы цепочка не рвалась, **каждый** обязан вызывать `super()`, а `__init__` — принимать и передавать дальше `**kwargs`.

### Наследование или композиция

Наследование связывает крепче всего: подкласс зависит от внутренностей предка. Проверка: верно ли, что B **является** A во всех случаях? `Stack(list)` унаследует `insert` и перестанет быть стеком. Лучше держать список внутри.

Проверить себя помогает вопрос «что случится, если предок изменится?» При композиции вы пользуетесь чужим классом через несколько методов, и внутренние перемены вас не касаются. При наследовании вы зависите от всего: от имён внутренних полей, от того, какой метод какой вызывает. Обновили библиотеку — и ваш переопределённый метод перестали вызывать.

Композиция ещё и гибче: внутренний объект можно заменить на ходу или передать другой в тесте, а предка не поменять.

Наследуют обычно: исключения, классы фреймворка, абстрактные базовые классы. В остальном — композиция и протоколы.

### Подключение подклассов без метакласса

```python
class Exporter:
    formats = {}

    def __init_subclass__(cls, /, format, **kwargs):      # вызывается при создании подкласса
        super().__init_subclass__(**kwargs)
        cls.formats[format] = cls

class CsvExporter(Exporter, format="csv"): ...
class JsonExporter(Exporter, format="json"): ...

print(Exporter.formats["csv"].__name__, sorted(Exporter.formats))
```

```
CsvExporter ['csv', 'json']
```

Раньше для такой регистрации писали метакласс. Теперь достаточно обычного метода класса, который Python вызывает сам, когда кто-то наследуется. Параметр `format="csv"` передаётся прямо в строке `class`, и список форматов собирается без единой строчки регистрации.

---

## 4.7. Абстрактные классы: ABC

**Абстрактный класс** описывает, что обязан уметь каждый наследник, но сам не является готовым: создать его экземпляр нельзя. Это договор: «кто назвался хранилищем, у того есть `get` и `put`». Модуль называется `abc` — **A**bstract **B**ase **C**lasses.

Почему бы просто не договориться устно? Потому что договорённость проверяется в неудачный момент. Новый разработчик пишет `RedisStorage`, забывает метод `delete`, всё работает, а через месяц срабатывает задача очистки — и падает. Абстрактный класс переносит обнаружение ошибки с момента **использования** на момент **создания**.

### Зачем: ошибка раньше

Без ABC договор часто пишут так:

```python
class Storage:
    def get(self, key):
        raise NotImplementedError

class MemoryStorage(Storage):
    def gett(self, key):                  # опечатка: метод не переопределён
        return "данные"

storage = MemoryStorage()                 # создаётся без возражений
print("создан, программа работает…")
try:
    storage.get("a")                      # ошибка всплывёт только здесь — может быть, через месяц
except NotImplementedError as error:
    print("ошибка при вызове:", repr(error))
```

```
создан, программа работает…
ошибка при вызове: NotImplementedError()
```

`raise NotImplementedError` сообщает правду, но поздно. Объект создан, передан в сервис, запрос обработан наполовину — и только здесь выясняется, что метод никто не написал.

С ABC та же ошибка обнаруживается при **создании объекта**, то есть обычно при запуске программы:

```python
from abc import ABC, abstractmethod

class Storage(ABC):
    @abstractmethod
    def get(self, key: str) -> str | None:
        """Вернуть значение или None, если ключа нет."""

    @abstractmethod
    def put(self, key: str, value: str) -> None: ...

class MemoryStorage(Storage):
    def __init__(self): self.data = {}
    def gett(self, key): return self.data.get(key)       # та же опечатка
    def put(self, key, value): self.data[key] = value

for cls in (Storage, MemoryStorage):
    try:
        cls()
    except TypeError as error:
        print(error)
print("не реализовано:", set(MemoryStorage.__abstractmethods__))
```

```
Can't instantiate abstract class Storage without an implementation for abstract methods 'get', 'put'
Can't instantiate abstract class MemoryStorage without an implementation for abstract method 'get'
не реализовано: {'get'}
```

Сообщение называет и класс, и недостающий метод: чинить можно сразу. Обратите внимание, что отказано и в создании самого `Storage`: у него нет реализации вовсе.

### Как это работает

Наследование от `ABC` подключает метакласс `ABCMeta` (см. [[py-04-classes#4.10. Метаклассы|раздел 4.10]]). При создании **класса** он собирает имена всех нереализованных методов в `__abstractmethods__`. При создании **экземпляра** `object.__new__` смотрит на это множество: не пусто — `TypeError`.

Почему проверка происходит при создании экземпляра, а не при определении класса? Потому что неполный класс — законная вещь: это может быть промежуточное звено, которое допишут наследники. Python не может знать ваших намерений, пока вы не попробовали создать объект.

Отсюда три следствия:

- **Проверяется только наличие имени.** Сигнатура может быть другой, и Python промолчит. Её сверяет mypy.
- **Промежуточный класс может остаться абстрактным**, реализовав часть методов. Это нормально.
- **`@abstractmethod` без `ABC` не делает ничего**: проверять некому. Частая ошибка.

```python
from abc import ABC, abstractmethod

class Forgotten:                          # забыли унаследовать ABC
    @abstractmethod
    def run(self): ...

print("создан:", type(Forgotten()).__name__)

class Job(ABC):
    @abstractmethod
    def run(self, name): ...

class Wrong(Job):
    def run(self): return "другая сигнатура"             # Python не возражает

print(Wrong().run())
```

```
создан: Forgotten
другая сигнатура
```

Первый случай опасен тем, что код выглядит правильно: декоратор стоит, намерение ясно. Но `@abstractmethod` лишь ставит на функцию отметку. Читает отметки метакласс, а у обычного класса его нет.

Второй случай показывает границу возможностей. Имя `run` есть, значит, договор формально выполнен. О том, что параметров не хватает, скажет mypy или первый же вызов.

### Абстрактный метод может иметь тело

Наследник обязан его переопределить, но может вызвать через `super()`. Так задают общую часть:

```python
from abc import ABC, abstractmethod

class Repository(ABC):
    @property
    @abstractmethod                       # @abstractmethod всегда ближе к функции
    def table(self) -> str: ...

    @classmethod
    @abstractmethod
    def connect(cls, dsn: str) -> "Repository": ...

    @abstractmethod
    def save(self, row: dict) -> list[str]:
        if "id" not in row:
            raise ValueError("нет id")
        return [f"проверено для {self.table}"]

class Orders(Repository):
    table = "orders"                      # свойство можно закрыть простым атрибутом

    @classmethod
    def connect(cls, dsn): return cls()

    def save(self, row):
        return super().save(row) + ["записано"]

print(Orders.connect("postgres://").save({"id": 1}))
```

```
['проверено для orders', 'записано']
```

Здесь три разных применения. `table` — абстрактное **свойство**: наследник обязан сказать, с какой таблицей работает, и может сделать это простым атрибутом. `connect` — абстрактный метод **класса**: другой способ создать объект. `save` имеет тело с общей проверкой, а наследник вызывает её через `super()` и добавляет своё. Порядок декораторов важен: `@abstractmethod` ставится последним, ближе к функции, иначе отметку поставят не на ту.

### Шаблонный метод

Главная сила ABC — не запреты, а **готовая логика поверх абстрактных шагов**.

Этот приём стоит узнавать в чужом коде, потому что на нём стоят фреймворки. `TestCase` в unittest, `View` в Django, `Thread` в стандартной библиотеке: вы наследуетесь, заполняете один-два метода, а когда и в каком порядке их вызвать, решает предок. Отсюда шуточное название — «принцип Голливуда»: не звоните нам, мы сами вам позвоним.

База задаёт порядок, наследник заполняет пропуски:

```python
from abc import ABC, abstractmethod

class Importer(ABC):
    def run(self, source: str) -> str:              # порядок действий общий для всех
        good = bad = 0
        for record in self.parse(source):
            if self.is_valid(record):
                good += 1
            else:
                bad += 1
        return f"{type(self).__name__}: принято {good}, отклонено {bad}"

    @abstractmethod
    def parse(self, source: str) -> list[dict]: ...  # обязан реализовать каждый

    def is_valid(self, record: dict) -> bool:        # крючок: можно переопределить, можно нет
        return bool(record.get("id"))

class CsvImporter(Importer):
    def parse(self, source):
        header, *rows = [line.split(",") for line in source.splitlines()]
        return [dict(zip(header, row)) for row in rows]

class StrictCsvImporter(CsvImporter):
    def is_valid(self, record):
        return super().is_valid(record) and record["sum"].isdigit()

text = "id,sum\n1,100\n,50\n3,много"
print(CsvImporter().run(text))
print(StrictCsvImporter().run(text))
```

```
CsvImporter: принято 2, отклонено 1
StrictCsvImporter: принято 1, отклонено 2
```

Разделите роли. `run` — неизменная часть: разобрать, проверить, посчитать. `parse` — дыра, которую обязан заполнить каждый. `is_valid` — необязательный крючок с разумным поведением по умолчанию.

`StrictCsvImporter` изменил только правило проверки. Ни подсчёт, ни чтение файла он не трогал и даже не знает о них. В этом и польза: изменение одного решения остаётся в одном месте.

Обратная сторона шаблонного метода — чтобы понять наследника, приходится читать предка. Два уровня терпимы, четыре — уже нет. Если вариантов поведения много, лучше передавать их снаружи как функции или объекты.

Новый формат — один метод, а подсчёт и порядок трогать не нужно.

### Готовые ABC: `collections.abc`

Стандартная библиотека содержит абстрактные классы для всех видов коллекций.

Реализуете несколько обязательных методов — получаете остальные бесплатно:

| Класс | Нужно написать | Получаете |
|---|---|---|
| `Iterable` | `__iter__` | — |
| `Sequence` | `__getitem__`, `__len__` | `in`, обход, `reversed`, `index`, `count` |
| `Mapping` | `__getitem__`, `__iter__`, `__len__` | `get`, `keys`, `items`, `in`, `==` |
| `MutableMapping` | ещё `__setitem__`, `__delitem__` | `pop`, `update`, `setdefault`, `clear` |
| `Set` | `__contains__`, `__iter__`, `__len__` | `&`, `\|`, `-`, `<=` |

Есть и вторая польза — для параметров функций. Аннотация `Mapping[str, str]` говорит читателю: «я буду только читать». `MutableMapping` предупреждает: «могу изменить». А `dict` требует именно словарь, хотя, возможно, это и не нужно.

Заголовки HTTP — хороший пример: ведут себя как словарь, но `Content-Type` и `content-type` — одно и то же.

```python
from collections.abc import MutableMapping

class Headers(MutableMapping):                     # заголовки HTTP: регистр не важен
    def __init__(self, **initial):
        self._data = {}
        self.update(initial)                       # update уже есть — из MutableMapping

    def __getitem__(self, name): return self._data[name.lower()][1]
    def __setitem__(self, name, value): self._data[name.lower()] = (name, value)
    def __delitem__(self, name): del self._data[name.lower()]
    def __iter__(self): return (original for original, _ in self._data.values())
    def __len__(self): return len(self._data)

headers = Headers(Accept="json")
headers["Content-Type"] = "text/html"
print(headers["content-type"], "ACCEPT" in headers, headers.get("X", "нет"))
print(headers.pop("accept"), dict(headers), headers.setdefault("ETag", "1"))
```

```
text/html True нет
json {'Content-Type': 'text/html'} 1
```

Мы написали пять коротких методов, а получили `get`, `pop`, `setdefault`, `update`, `in`, `==` и `dict(headers)`. Каждый из них реализован в `MutableMapping` через наши пять. Например, `headers.get("X", "нет")` вызывает наш `__getitem__` и ловит `KeyError`.

Внутри хранится пара: исходное имя и значение. Искать нужно без учёта регистра, а показывать — как написал пользователь.

**Почему не наследовать `dict`?** Встроенный `dict` написан на C, и его методы не вызывают ваши переопределения:

```python
class LowerDict(dict):
    def __setitem__(self, key, value):
        super().__setitem__(key.lower(), value)

d = LowerDict(A=1)                  # конструктор обошёл наш __setitem__
d.update(B=2)                       # и update тоже
d["C"] = 3
print(d)
```

```
{'A': 1, 'B': 2, 'c': 3}
```

Два способа из трёх обошли переопределённый метод. Встроенный `dict` не вызывает `__setitem__` из `update` и конструктора: ради скорости он пишет в таблицу напрямую. Половина ключей осталась в исходном регистре, и такой словарь хуже обычного: ведёт себя непредсказуемо. `MutableMapping` этим не страдает, потому что вся его логика написана через ваши методы.

### Проверка типа и виртуальные подклассы

`isinstance` с ABC умеет больше, чем с обычным классом.

До сих пор ABC отвечал на вопрос «кто от меня унаследован». Но иногда нужно признать подходящим класс, который о вашем ABC не знает: встроенный тип или класс из чужой библиотеки.

```python
from abc import ABC, abstractmethod
from collections.abc import Hashable, Iterable, MutableSequence, Sized

print(isinstance([], MutableSequence), MutableSequence in list.__mro__)    # подходит, но не наследует

class Bag:                                     # ничего не наследует
    def __iter__(self): return iter(())
    def __len__(self): return 0

print(isinstance(Bag(), Iterable), isinstance(Bag(), Sized), isinstance([], Hashable))

class Plugin(ABC):
    @abstractmethod
    def run(self): ...

class ThirdParty:                              # класс из чужой библиотеки, изменить нельзя
    def execute(self): ...

Plugin.register(ThirdParty)                    # «считай его плагином»
print(isinstance(ThirdParty(), Plugin), hasattr(ThirdParty(), "run"))
```

```
True False
True True False
True False
```

Первая строка кажется противоречием: `list` является `MutableSequence`, но в списке его предков такого класса нет. ABC позволяет ответить «да» на вопрос `isinstance` без наследования: либо класс **объявлен** подходящим, либо ABC сам проверяет наличие методов.

- **`register`** объявляет класс виртуальным наследником. Так `list` стал `MutableSequence`, не наследуя его. **Наличие методов при этом никто не проверяет**, как видно по последней строке.
- **`Iterable`, `Sized`, `Hashable`** проверяют наличие метода через `__subclasshook__`, поэтому `Bag` подошёл сам. `Sequence` и `Mapping` так не умеют: по методам их не различить, нужно наследование или `register`.

### Пример для backend: провайдер оплаты

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass

@dataclass(frozen=True)
class Receipt:
    provider: str
    amount: int

class PaymentProvider(ABC):
    name: str

    def charge(self, amount: int) -> Receipt:          # общие правила — в одном месте
        if amount <= 0:
            raise ValueError("сумма должна быть больше нуля")
        self._send(amount)
        return Receipt(self.name, amount)

    @abstractmethod
    def _send(self, amount: int) -> None: ...          # отличается только обмен с провайдером

class CardProvider(PaymentProvider):
    name = "card"
    def _send(self, amount): print(f"  POST /charge {amount}")

class FakeProvider(PaymentProvider):                    # для тестов
    name = "fake"
    def __init__(self): self.sent = []
    def _send(self, amount): self.sent.append(amount)

def contract(provider: PaymentProvider) -> None:       # один набор проверок для ВСЕХ реализаций
    assert provider.charge(100).amount == 100
    try:
        provider.charge(0)
    except ValueError:
        pass
    else:
        raise AssertionError("ноль должен быть отвергнут")

for provider in (CardProvider(), FakeProvider()):
    contract(provider)
    print(provider.name, "соблюдает договор")
```

```
  POST /charge 100
card соблюдает договор
fake соблюдает договор
```

Публичный метод `charge` не абстрактный, и это сознательное решение. Проверка суммы и формирование чека — правила **вашей** системы, и доверять их каждой реализации не стоит: кто-нибудь забудет. Наследнику остаётся только обмен с внешним сервисом, метод `_send`.

`contract` — важная часть. ABC проверяет **имена**, а поведение проверяют общие тесты, через которые проходит каждая реализация. Иначе заглушка в тестах постепенно начнёт вести себя не так, как настоящий провайдер.

Такой набор называют **контрактными тестами**. Их пишут один раз, а запускают для каждой реализации: настоящей, тестовой, новой. Если заглушка принимает ноль, а настоящий провайдер отвергает, контрактный тест покажет это сразу. Без него сервис, проверенный на заглушке, упадёт в production.

### ABC или Protocol

`Protocol` решает похожую задачу без наследования, ему посвящён [[py-07-typing#7.6. Протоколы|раздел 7.6]].

| | `ABC` | `Protocol` |
|---|---|---|
| Кто подходит | кто **унаследовал** (или зарегистрирован) | у кого есть нужные методы |
| Когда проверяется | при создании объекта | до запуска, анализатором типов |
| Общая реализация | да, это его сила | возможна, но не для этого |
| Чужой класс | `register` или обёртка | подойдёт сам |
| `isinstance` | да | с `@runtime_checkable`, только имена |
| Берите, когда | есть общая логика, пишете фреймворк или плагины | нужна граница между слоями, подмена в тестах |

**Частые ошибки:**

- **ABC ради одной реализации.** Абстракция «на будущее» только мешает читать. Второй вариант появится — тогда и выделите.
- **Слишком широкий договор.** Хранилище из двадцати методов никто не реализует честно, появятся `raise NotImplementedError`. Лучше несколько маленьких.
- **Состояние в базовом классе.** `__init__` с пятью параметрами связывает всех наследников.
- **Конфликт метаклассов**, если второй родитель имеет свой метакласс. `Protocol` или композиция его избегают.

---

## 4.8. dataclass

Генерирует `__init__`, `__repr__`, `__eq__` по аннотациям:

```python
from dataclasses import asdict, dataclass, field, replace

@dataclass(frozen=True, slots=True, kw_only=True, order=True)
class Order:
    priority: int
    id: int = field(compare=False)
    tags: list[str] = field(default_factory=list, compare=False)
    total: int = field(default=0, repr=False, compare=False)

    def __post_init__(self):                              # проверка после заполнения
        if self.total < 0:
            raise ValueError("сумма не может быть отрицательной")

first, second = Order(id=1, priority=5, total=100), Order(id=2, priority=1)
print(first, sorted([first, second])[0].id)
print(replace(first, priority=0), asdict(second))
try:
    first.id = 9
except AttributeError as error:
    print(type(error).__name__, error)
```

```
Order(priority=5, id=1, tags=[]) 2
Order(priority=0, id=1, tags=[]) {'priority': 1, 'id': 2, 'tags': [], 'total': 0}
FrozenInstanceError cannot assign to field 'id'
```

Настройка `compare=False` исключает поле из сравнения. Заказы сортируются только по приоритету, а `id` и метки на порядок не влияют. `repr=False` убирает сумму из печати. `__post_init__` вызывается после заполнения полей: это место для проверок, которые нельзя выразить типом.

`replace` создаёт копию с изменённым полем и заново прогоняет проверки. Так работают с неизменяемыми объектами: не меняют, а получают новый.

- **`frozen`** — неизменяемый и хешируемый. Лучший выбор для значений: деньги, координаты, период.
- **`kw_only`** — поля только по имени; снимает проблему «поле без значения после поля со значением».
- **Типы не проверяются.** `Order(id="x", priority=1)` создастся.
- **`tags: list = []`** dataclass отвергнет сам и предложит `default_factory`.

Полезно различать два вида объектов. **Значение** определяется содержимым: две суммы по 500 рублей неотличимы. **Сущность** определяется тождеством: два заказа с одинаковым содержимым — всё равно разные заказы. Для значений берите `frozen=True` и сравнение по полям. Для сущностей сравнение по всем полям, которое dataclass делает по умолчанию, обычно неверно: сравнивать нужно только идентификатор, остальные поля помечают `compare=False`.

| | dataclass | attrs | Pydantic |
|---|---|---|---|
| Проверка данных | нет | по желанию | да, с преобразованием |
| Где | стандартная библиотека | внешняя | внешняя |
| Для чего | объекты внутри программы | то же, больше возможностей | **граница**: API, конфигурация, очереди |

Правило: Pydantic на входе, dataclass внутри. Проверять одно и то же на каждом слое дорого и связывает логику с библиотекой.

Почему не использовать Pydantic везде? Проверка стоит времени, но главное не это. Если модель Pydantic доходит до глубины бизнес-логики, логика начинает зависеть от формата запроса: переименовали поле в API — правьте расчёт скидки. Две модели, внешняя и внутренняя, выглядят как повторение, но дают свободу менять одну, не трогая другую.

---

## 4.9. Enum

Сравните `if status == "piad"` и `if status == Status.PIAD`. Первое — опечатка, которая всегда ложна и никогда не обнаружится. Второе упадёт сразу и подчёркивается редактором. Перечисление превращает набор разрешённых значений в то, что можно проверить, показать и дополнить.

```python
from enum import Enum, Flag, StrEnum, auto

class Status(StrEnum):
    NEW = auto()                          # для StrEnum — имя строчными буквами
    PAID = auto()

    @property
    def is_final(self): return self is Status.PAID

print(Status.PAID, Status("paid") is Status.PAID, Status.NEW == "new", Status.PAID.is_final)
try:
    Status("piad")
except ValueError as error:
    print(error)

class Access(Flag):
    READ = auto(); WRITE = auto(); DELETE = auto()
    EDIT = READ | WRITE

mine = Access.EDIT
print(mine, Access.WRITE in mine, Access.DELETE in mine, list(Status))
```

```
paid True True True
'piad' is not a valid Status
Access.EDIT True False [<Status.NEW: 'new'>, <Status.PAID: 'paid'>]
```

`Status("paid")` ищет элемент по значению: так читают строку из базы или запроса, и неизвестное значение отвергается на входе. У элементов могут быть методы и свойства — здесь `is_final`, — поэтому правило живёт рядом с данными, а не разбросано по коду в виде `if status in (...)`.

`Flag` — другой случай: значения можно **сочетать**. Внутри это биты одного числа, поэтому набор прав хранится в одном столбце базы.

Каждый элемент существует в единственном экземпляре, поэтому сравнивать можно через `is`. `StrEnum` прозрачно сохраняется в JSON и базу.

В базе данных у перечислений есть своя тонкость. Тип `ENUM` в PostgreSQL компактен, но убрать из него значение нельзя, а добавление требует миграции. Поэтому часто хранят обычную строку с ограничением `CHECK`, а перечисление держат в Python.

---

## 4.10. Метаклассы

Класс создаётся вызовом `type(имя, предки, словарь)`. **Метакласс** — это то, что вызывается вместо `type`.

Если экземпляр создаёт класс, то кто создаёт сам класс? Раз класс — объект, у него тоже есть тип. Обычно это `type`. Оператор `class` — удобная запись вызова `type(имя, предки, содержимое)`:

```python
Dynamic = type("Dynamic", (), {"hello": lambda self: "собран на ходу"})
print(Dynamic().hello(), type(Dynamic))

class ModelMeta(type):
    def __new__(mcs, name, bases, namespace):
        cls = super().__new__(mcs, name, bases, namespace)
        cls.fields = {key: kind for base in reversed(cls.__mro__)
                      for key, kind in getattr(base, "__annotations__", {}).items()}
        return cls

class Model(metaclass=ModelMeta):
    def __init__(self, **data):
        for name, kind in self.fields.items():
            if name not in data:
                raise ValueError(f"нет поля {name}")
            setattr(self, name, kind(data[name]))         # преобразование к типу из аннотации

class User(Model):
    id: int
    name: str

user = User(id="7", name="Анна")
print(User.fields, repr(user.id))
try:
    User(id=1)
except ValueError as error:
    print(error)
```

```
собран на ходу <class 'type'>
{'id': <class 'int'>, 'name': <class 'str'>} 7
нет поля name
```

Метакласс `ModelMeta` вмешивается в момент, когда Python закончил читать тело класса и собирается создать объект-класс. В этот момент доступны все аннотации. Метакласс собирает их, включая унаследованные, в `cls.fields`, а общий `__init__` потом ими пользуется. Поэтому `User(id="7")` получил число: преобразование взято из аннотации `id: int`.

Обратите внимание на разделение по времени. Метакласс работает **один раз**, при определении класса. `__init__` — при каждом создании объекта. Всё, что можно подготовить заранее, выгодно делать в первом.

Это Pydantic в двадцать строк. Настоящий метакласс делает то же, но строит быстрый проверяющий код один раз при создании класса.

Чем плоха магия метаклассов? Код `class User(Model): id: int` выглядит как обычный класс, но ведёт себя иначе: появились `fields`, конструктор принимает что-то своё. Читатель не найдёт причину, пока не дойдёт до предка и его метакласса. Для библиотеки, которой пользуются тысячи, это оправданная цена за удобство. Для своего проекта — почти никогда.

**Нужен ли вам метакласс?** Почти никогда. По возрастанию сложности: функция → декоратор класса → `__init_subclass__` → дескриптор → метакласс. Останавливайтесь на первом подходящем. Два метакласса из разных библиотек к тому же конфликтуют.

---

## 4.11. Когда класс не нужен

- **Класс из `__init__` и одного метода** — это функция.
- **Класс из статических методов** — это модуль.
- **Класс без поведения** — dataclass.
- **Singleton** — переменная модуля: модуль и так существует в одном экземпляре.

Признак лишнего класса — имя, заканчивающееся на `-er` или `Manager`: `EmailSender`, `DataProcessor`. Часто за ним стоит глагол, то есть функция. `EmailSender(config).send(message)` превращается в `send_email(message, config)`, и читать становится нечего.

Класс оправдан, когда есть **состояние, которое меняется по правилам**, и эти правила надо охранять в одном месте.

---

## Практические задания

1. Написать `cached_property` как дескриптор без `__set__` и объяснить, почему второе обращение не вызывает функцию.
2. Сделать дескриптор `Typed(int)` и собрать на нём класс настроек. Затем заменить на `__init_subclass__`, читающий аннотации.
3. Нарисовать MRO для пяти классов с двумя ромбами, проверить себя.
4. Измерить память миллиона объектов: dict, обычный класс, слоты, `NamedTuple`.
5. Дописать мини-Pydantic: вложенные модели, `list[int]`, список всех ошибок сразу.
6. Найти в своём проекте класс, который лучше сделать функцией, и наоборот.
7. Описать хранилище файлов как ABC с шаблонным методом, сделать две реализации (память и диск) и один набор тестов для обеих. Затем переписать на `Protocol` и сравнить.
8. Написать на `collections.abc.Set` множество чисел, хранящее интервалы. Проверить, что `&` и `|` работают сами.
9. Дополнить `lookup` из раздела 4.3 обработкой `__slots__` и сверить с `getattr` на своих классах.
10. Написать обёртку над соединением, которая после `close()` запрещает любое обращение, двумя способами: через `__getattr__` и через `__getattribute__`.

## Вопросы для самопроверки

1. Что важнее при чтении: `__dict__` экземпляра или свойство класса? А метод?
2. Как функция становится методом?
3. Почему `super()` может вызвать класс, о котором автор не знал?
4. Почему `User.age` и `user.age` возвращают разное?
5. Чем `NotImplemented` отличается от `NotImplementedError`?
6. Когда `__slots__` почти ничего не даёт?
7. Что не проверяет dataclass?
8. Чем `__init_subclass__` лучше метакласса?
9. Когда ABC сообщит о нереализованном методе и о чём он не сообщит?
10. Почему `@abstractmethod` без `ABC` ничего не делает?
11. Почему лучше наследовать `MutableMapping`, а не `dict`?
12. Чем `__getattr__` отличается от `__getattribute__`?
13. Почему `len(proxy)` не работает, хотя `proxy.__len__()` работает?
14. Как свойство с опечаткой внутри и `__getattr__` прячут ошибку?

**Дальше:** [[py-05-iterators]] — итераторы и генераторы.
