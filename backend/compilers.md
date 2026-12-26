# Компиляторы и интерпретаторы: как текст становится действием

Каждый день backend-разработчик пользуется десятком компиляторов: CPython, регулярные выражения, SQL-планировщик, Jinja, ORM, Pydantic. Все они устроены похоже: разобрать текст, построить дерево, преобразовать, выполнить. Понимание этой схемы объясняет сообщения об ошибках, поведение Python на горячем коде и помогает, когда нужен свой фильтр или формула — без `eval`.

Краткий путь CPython от кода до байт-кода описан в [[python]], многоуровневый JIT в V8 — в [[nodejs]], ART — в [[android-internals#5. ART как выполняется код|android-internals]]. Здесь — общее устройство и небольшой язык, собранный своими руками. Примеры выполнены на Python 3.13.

---

## 1. Общая схема

```
исходный текст
   │  лексер        "a + 2" → [a] [+] [2]
   ▼
токены
   │  парсер        проверяет грамматику
   ▼
AST (дерево)        +
   │               / \
   │              a   2
   │  проверки и оптимизации
   ▼
промежуточный код
   ├──► машинный код           компилятор: C, Rust, Go
   ├──► байт-код + интерпретатор    CPython
   └──► байт-код + JIT              V8, JVM, ART
```

«Компилируемый» и «интерпретируемый» — свойства **реализации**, а не языка. CPython сначала компилирует в байт-код, а затем его интерпретирует. Для C есть интерпретаторы, для Python — компиляторы.

| Способ | Старт | Скорость работы | Чем платим |
|---|---|---|---|
| заранее (AOT) | быстрый | высокая | сборка, отдельный файл под каждую платформу |
| интерпретация | быстрый | низкая | — |
| JIT | медленный «разогрев» | высокая на горячем коде | память, непредсказуемость |

Для короткого скрипта JIT бесполезен: он не успеет окупиться. Для сервера, работающего неделями, важнее скорость после разогрева.

---

## 2. Свой язык за сто строк

Задача из жизни: менеджер вводит правило скидки `total * 0.1 + max(0, items - 5) * 50`. Выполнить это через `eval` — дать менеджеру (и тому, кто украл его пароль) выполнение любого кода на сервере. Напишем вычислитель, который умеет только разрешённое.

### Лексер

Превращает символы в **токены**: число, имя, оператор.

```python
import re

TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<name>[a-z_]+)|(?P<op>[-+*/(),]))")

def tokenize(text: str) -> list[tuple[str, str]]:
    tokens, position = [], 0
    text = text.rstrip()
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            position += len(text[position:]) - len(text[position:].lstrip())
            raise SyntaxError(f"неожиданный символ {text[position]!r} на позиции {position}")
        tokens.append((match.lastgroup, match.group(match.lastgroup)))
        position = match.end()
    return tokens + [("end", "")]

print(tokenize("total * 0.1"))
# [('name', 'total'), ('op', '*'), ('num', '0.1'), ('end', '')]
```

### Парсер, компилятор и виртуальная машина

**Парсер** строит дерево. Приоритет операторов задаёт структура функций: сложение состоит из произведений, произведение — из чисел и скобок. Метод называется **рекурсивный спуск**. **Компилятор** обходит дерево и выдаёт команды для **стековой машины**. **Машина** их выполняет.

```python
import operator, re

TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<name>[a-z_]+)|(?P<op>[-+*/(),]))")
BINARY = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
FUNCTIONS = {"max": (max, 2), "min": (min, 2)}
MAX_DEPTH = 50

def tokenize(text):
    tokens, position, text = [], 0, text.rstrip()
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            position += len(text[position:]) - len(text[position:].lstrip())
            raise SyntaxError(f"неожиданный символ {text[position]!r} на позиции {position}")
        tokens.append((match.lastgroup, match.group(match.lastgroup)))
        position = match.end()
    return tokens + [("end", "")]

class Parser:
    def __init__(self, text):
        self.tokens, self.index, self.depth = tokenize(text), 0, 0

    def peek(self):
        return self.tokens[self.index][1]

    def take(self, expected=None):
        kind, value = self.tokens[self.index]
        if expected is not None and value != expected:
            raise SyntaxError(f"ожидалось {expected!r}, получено {value or 'конец строки'!r}")
        self.index += 1
        return kind, value

    def parse(self):
        node = self.expression()
        if self.tokens[self.index][0] != "end":
            raise SyntaxError(f"лишнее: {self.peek()!r}")
        return node

    def expression(self):                       # expression = term (("+" | "-") term)*
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise SyntaxError("слишком глубокая вложенность")
        node = self.term()
        while self.peek() in ("+", "-"):
            node = ("binary", self.take()[1], node, self.term())
        self.depth -= 1
        return node

    def term(self):                             # term = atom (("*" | "/") atom)*
        node = self.atom()
        while self.peek() in ("*", "/"):
            node = ("binary", self.take()[1], node, self.atom())
        return node

    def atom(self):                             # atom = число | имя | вызов | "(" expression ")"
        kind, value = self.take()
        if kind == "num":
            return ("number", float(value))
        if kind == "name" and self.peek() == "(":
            self.take("(")
            arguments = [self.expression()]
            while self.peek() == ",":
                self.take(",")
                arguments.append(self.expression())
            self.take(")")
            return ("call", value, arguments)
        if kind == "name":
            return ("variable", value)
        if value == "(":
            node = self.expression()
            self.take(")")
            return node
        raise SyntaxError(f"неожиданно: {value or 'конец строки'!r}")

def optimize(node):                             # свёртка констант
    if node[0] == "call":
        return ("call", node[1], [optimize(argument) for argument in node[2]])
    if node[0] != "binary":
        return node
    _, sign, left, right = node
    left, right = optimize(left), optimize(right)
    if left[0] == right[0] == "number" and not (sign == "/" and right[1] == 0):
        return ("number", BINARY[sign](left[1], right[1]))
    return ("binary", sign, left, right)

def compile_node(node, variables):
    match node:
        case ("number", value):
            return [("PUSH", value)]
        case ("variable", name):
            if name not in variables:
                raise NameError(f"нет переменной {name}")
            return [("LOAD", name)]
        case ("binary", sign, left, right):
            return compile_node(left, variables) + compile_node(right, variables) + [("BINARY", sign)]
        case ("call", name, arguments):
            if name not in FUNCTIONS or FUNCTIONS[name][1] != len(arguments):
                raise NameError(f"нет функции {name} с {len(arguments)} аргументами")
            code = [step for argument in arguments for step in compile_node(argument, variables)]
            return code + [("CALL", name)]

def run(code, values):
    stack = []
    for command, argument in code:
        if command == "PUSH":
            stack.append(argument)
        elif command == "LOAD":
            stack.append(values[argument])
        elif command == "BINARY":
            right, left = stack.pop(), stack.pop()
            stack.append(BINARY[argument](left, right))
        elif command == "CALL":
            function, count = FUNCTIONS[argument]
            arguments = [stack.pop() for _ in range(count)][::-1]
            stack.append(function(*arguments))
    return stack.pop()

rule = "total * (0.05 + 0.05) + max(0, items - 5) * 50"
code = compile_node(optimize(Parser(rule).parse()), {"total", "items"})
for step in code:
    print(*step)
print("скидка:", run(code, {"total": 2000, "items": 8}))        # скидка: 350.0

for bad in ("total +", "total ** 2", "__import__", "secret * 2", "2 $ 2"):
    try:
        compile_node(Parser(bad).parse(), {"total", "items"})
    except (SyntaxError, NameError) as error:
        print(f"{bad!r}: {error}")
```

Вывод программы:

```
LOAD total
PUSH 0.1
BINARY *
PUSH 0.0
LOAD items
PUSH 5.0
BINARY -
CALL max
PUSH 50.0
BINARY *
BINARY +
скидка: 350.0
'total +': неожиданно: 'конец строки'
'total ** 2': неожиданно: '*'
'__import__': нет переменной __import__
'secret * 2': нет переменной secret
'2 $ 2': неожиданный символ '$' на позиции 2
```

Что здесь показано:

- **`0.05 + 0.05` посчитано один раз**, при компиляции. Это **свёртка констант**, и CPython делает то же самое: `2*60*60` в вашем коде уже лежит числом `7200`.
- **Ошибка обнаруживается до запуска.** Правило можно проверить при сохранении, а не ночью при расчёте.
- **Язык безопасен по построению.** В нём нет способа обратиться к файлу, потому что такой команды не существует. Это надёжнее, чем запрещать опасное в `eval`.
- **Глубина ограничена.** Без этого тысяча открывающих скобок исчерпает стек.
- **Компиляция один раз, запуск много раз** — так же работают `re.compile` и подготовленные запросы SQL.

Для денег вместо `float` здесь нужен `Decimal` (см. [[payments#7. Учёт двойная запись|payments]]).

### Когда писать самому

Для простых выражений — можно. Для грамматики побольше берут генераторы и библиотеки: **Lark**, **ANTLR**, **tree-sitter**. Часто язык не нужен вовсе: хватает правил в JSON или готового решения вроде CEL. Для SQL есть **sqlglot**, для Python — встроенный `ast`.

---

## 3. CPython изнутри

Те же этапы можно увидеть у настоящего языка:

```bash
python3 -m tokenize файл.py        # токены
python3 -m ast файл.py             # дерево
python3 -m dis файл.py             # байт-код
```

```python
import ast

print(ast.dump(ast.parse("a + b * 2", mode="eval").body, indent=1))
```

`*` связывает сильнее, поэтому `b * 2` оказывается глубже, чем `+`. Отступы и переводы строк лексер превращает в отдельные токены `INDENT` и `DEDENT`: для парсера это такие же скобки.

Имена разрешаются **при компиляции**. Компилятор решает, локальная переменная или глобальная, просматривая функцию целиком. Отсюда `UnboundLocalError`: присваивание в конце функции делает имя локальным и в её начале.

### Адаптивный байт-код

С версии 3.11 интерпретатор переписывает собственный байт-код под встреченные типы:

```python
import dis

def total(items):
    result = 0
    for price, count in items:
        result += price * count
    return result

for _ in range(5000):
    total([(1, 2), (3, 4)])

print([i.opname for i in dis.get_instructions(total, adaptive=True) if i.opname.startswith(("BINARY", "FOR", "UNPACK"))])
# ['FOR_ITER_LIST', 'UNPACK_SEQUENCE_TWO_TUPLE', 'BINARY_OP_MULTIPLY_INT', 'BINARY_OP_ADD_INT']
```

До разогрева там стояли общие `FOR_ITER` и `BINARY_OP`. Общая команда каждый раз выясняет, что складывает, специализированная делает быструю проверку и сразу работает с целыми. Если придёт `float`, вернётся общая версия. Поэтому функция, которая всегда получает один тип, работает быстрее.

### JIT

Экспериментальный JIT появился в CPython 3.13. Он склеивает заранее подготовленные куски машинного кода (**copy-and-patch**), поэтому сам прост и быстр. По умолчанию выключен. К версии 3.15 разработчики сообщали о среднем приросте порядка 4–12% на своём наборе тестов: до V8 далеко, и сборку без GIL он пока не поддерживает.

Почему Python труднее ускорить, чем JavaScript? Расширения на C видят внутренности интерпретатора: счётчики ссылок, устройство объектов. Менять их нельзя, не сломав половину экосистемы.

---

## 4. Как JIT делает код быстрым

JIT знает то, чего не знает обычный компилятор: какие типы и ветви встречаются **на самом деле**.

```
код выполняется интерпретатором, счётчики растут
   ▼ горячо
компиляция с предположением: «a и b — целые»
   ▼
машинный код:  проверка типа (guard) → сложение
                     │ не совпало
                     ▼
               деоптимизация: возврат в интерпретатор
```

Главные приёмы:

- **Встраивание (inlining)** — тело функции подставляется в место вызова. Исчезает вызов, а главное, открываются остальные оптимизации.
- **Специализация** под типы вместо общей логики.
- **Escape-анализ** — объект, который не покидает функцию, не создаётся в куче.
- **Замена на стеке (OSR)** — долгий цикл переводится на быстрый код, не дожидаясь выхода из него.

Практические следствия:

- **Измеряйте после разогрева**, иначе сравните интерпретаторы.
- **Первые запросы после деплоя медленнее.** Сервис на JVM или Node прогревают до включения в балансировку.
- **Короткоживущие процессы** (serverless, утилиты) JIT не ускорит.

---

## 5. Компиляция в машинный код

Компиляторы C, C++, Rust и Swift построены вокруг **LLVM**. Он разделяет задачу:

```
C, Rust, Swift … ──► LLVM IR ──► оптимизации ──► x86-64, ARM64, WebAssembly …
   (frontend)        общий код                     (backend)
```

Без промежуточного представления для N языков и M процессоров понадобилось бы N×M компиляторов, а так — N+M. Тот же приём в форматах обмена данными и в `asgi`.

Что делает оптимизатор: сворачивает константы, удаляет недостижимый код, выносит неизменное за цикл, разворачивает и векторизует циклы (см. [[cpu#5. Одна команда — много данных|SIMD]]), распределяет переменные по регистрам.

Уровни: `-O0` — для отладки, `-O2` — обычный, `-O3` — агрессивнее и не всегда быстрее из-за роста кода. **PGO** собирает профиль и оптимизирует по нему — получается польза JIT без него. Официальные сборки CPython делаются именно так.

**Неопределённое поведение** — плата за оптимизации в C и C++. Стандарт говорит «так не бывает» (например, переполнение знакового целого), и компилятор **вправе удалить проверку**, которая это ловит. Поэтому программа работает с `-O0` и ломается с `-O2`.

### Компоновка

**Компоновщик (linker)** соединяет объектные файлы и библиотеки:

| | Статическая | Динамическая |
|---|---|---|
| Библиотеки | внутри файла | отдельные `.so`, ищутся при запуске |
| Плюс | один файл, работает где угодно | исправление библиотеки действует на всех |
| Минус | пересборка ради каждого исправления | «нет нужной версии» |

Go по умолчанию собирает почти статически, поэтому его программу можно положить в пустой образ `scratch`. Пакет Python с кодом на C ищет системные библиотеки, отсюда колёса `manylinux` и трудности в Alpine (см. [[linux/system#3. Семейства дистрибутивов|system]]).

---

## 6. Типы

**Проверка типов** — ещё один проход по дереву. Он находит ошибки, не запуская программу.

| | Проверка до запуска | Проверка при выполнении |
|---|---|---|
| Rust, Go | да, обязательная | почти не нужна |
| TypeScript | да | типы стёрты, их нет |
| Python + mypy | да, по желанию | аннотации не проверяются |
| Pydantic | нет | да, на границе программы |

Последние две строки дополняют друг друга: mypy проверяет ваш код, а Pydantic — чужие данные. **Вывод типов** избавляет от лишних аннотаций: компилятор составляет уравнения и решает их.

---

## 7. Память

Кто освобождает память — решение языка, и оно определяет характер задержек.

| Подход | Где | Цена |
|---|---|---|
| вручную | C | утечки и обращение к освобождённому |
| владение, проверка при компиляции | Rust | сложнее писать |
| подсчёт ссылок | CPython, Swift | работа при каждом присваивании, циклы |
| трассирующая сборка | JVM, Go, V8 | паузы и запас памяти |

Современные сборщики работают параллельно программе и делают паузы короткими, но требуют **запаса памяти**. Поэтому процесс JVM с лимитом впритык тратит время на сборку. Устройство сборщика Go — в [[08-runtime-internals]].

---

## 8. Компиляторы вокруг backend

| Инструмент | Что компилирует | Полезное следствие |
|---|---|---|
| PostgreSQL | SQL → дерево → план | `EXPLAIN` — это его промежуточный код (см. [[databases/database\|database]]) |
| `re` | шаблон → команды автомата | шаблон `(a+)+$` на строке без совпадения считает экспоненциально долго (**ReDoS**) |
| SQLAlchemy | выражения Python → SQL | скомпилированные запросы кэшируются |
| Pydantic v2 | модель → схема проверки на Rust | разбор модели дорог, создавайте её один раз |
| Jinja2 | шаблон → код Python | шаблон от пользователя — это чужой код, нужна песочница |
| Protobuf | `.proto` → классы | один контракт для всех языков |
| Ruff, Black | дерево → замечания или текст | работают с синтаксисом, а не со строками |

### Codemod: правка кода через дерево

Замена строками сломает код там, где слово встретилось в комментарии. Правка по дереву точна:

```python
import ast

source = '''
import logging
logging.warn("диск почти полон")   # warn устарел
text = "logging.warn"
'''

class Fix(ast.NodeTransformer):
    def visit_Attribute(self, node):
        self.generic_visit(node)
        if node.attr == "warn" and isinstance(node.value, ast.Name) and node.value.id == "logging":
            node.attr = "warning"
        return node

print(ast.unparse(Fix().visit(ast.parse(source))))
# import logging
# logging.warning('диск почти полон')
# text = 'logging.warn'
```

Строка осталась нетронутой. Но комментарий и вид кавычек пропали: в AST их нет. Для настоящих правок используют **LibCST** или **ast-grep**: они сохраняют оформление.

---

## 9. WebAssembly

**WebAssembly (Wasm)** — байт-код для безопасной стековой машины, в который компилируют C, Rust и Go. Его выполняют браузеры и отдельные среды вроде Wasmtime.

Модуль работает в песочнице: видит только свою память и функции, которые ему явно передали. Поэтому Wasm удобен для **чужих плагинов** внутри своей программы: Envoy и ряд баз данных выполняют так пользовательский код. Запускается за доли миллисекунды — быстрее контейнера. Вычислитель из раздела 2 решал ту же задачу, но для одного маленького языка.

---

## Практические задания

1. Добавить в язык сравнение и `if(условие, да, нет)`. Проверить, что вычисляется только нужная ветвь.
2. Добавить степень `^` с правильной ассоциативностью: `2^3^2` равно 512.
3. Перевести вычислитель на `Decimal` и написать property-based тест: результат совпадает с Python на случайных выражениях.
4. Сравнить время: повторный разбор строки, готовый байт-код, замыкания Python вместо байт-кода.
5. Найти в `dis` разницу между `x = x + 1` для локальной и глобальной переменной и измерить её.
6. Написать правило, которое находит в проекте `except:` без типа, — через `ast`, а не поиском по тексту.
7. Измерить время `re.match(r"(a+)+$", "a"*n + "b")` при `n` от 15 до 25 и переписать шаблон безопасно.

## Вопросы для самопроверки

1. Чем токен отличается от узла дерева?
2. Где в грамматике задан приоритет операторов?
3. Почему свой маленький язык безопаснее, чем `eval` с запретами?
4. Python компилируемый или интерпретируемый?
5. Почему функция с одним типом аргументов работает быстрее?
6. Что такое деоптимизация и почему она неизбежна?
7. Почему программа на C может сломаться только с оптимизацией?
8. Чем mypy и Pydantic дополняют друг друга?
9. Почему замена через `ast.unparse` портит комментарии?

## Что читать дальше

- «Crafting Interpreters» (Роберт Нистром, [свободно доступна](https://craftinginterpreters.com/)) — лучшее введение, два интерпретатора с нуля.
- [Документация `dis`](https://docs.python.org/3/library/dis.html) и [`ast`](https://docs.python.org/3/library/ast.html), [руководство по устройству CPython](https://devguide.python.org/internals/).
- [PEP 659](https://peps.python.org/pep-0659/) — адаптивный интерпретатор, [PEP 836](https://peps.python.org/pep-0836/) — планы на JIT.
- [Compiler Explorer](https://godbolt.org/) — машинный код по мере набора.
- **Дальше:** [[cpu]] — кто выполняет получившиеся команды.
