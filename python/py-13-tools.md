# 13. Инструменты: тесты, линтеры, отладка, профилирование

Хороший инструмент снимает с головы то, что машина делает лучше: формат, забытые импорты, поиск медленной строки. Глава показывает набор, которого хватает обычному backend-проекту, и как читать то, что он говорит.

Инструменты делят на три вида по моменту, когда они находят ошибку. **Линтер и типы** — пока вы печатаете. **Тесты** — перед слиянием. **Отладчик и профилировщик** — когда ошибка уже случилась. Чем раньше, тем дешевле: опечатка, подчёркнутая в редакторе, стоит секунду, а она же в production — вечер и извинения.

Стратегия тестирования, моки и Testcontainers — в [[testing]], нагрузка и кэширование — в [[backend/performance|performance]], pre-commit — в [[devops/git#Git hooks и pre-commit|git]]. Вывод ниже настоящий: pytest 9.2, Ruff 0.17, mypy 2.5.

---

## 13.1. pytest

Тест — функция с именем `test_…` и обычным `assert`. pytest переписывает `assert` и показывает, что внутри.

В стандартном `unittest` для каждого вида сравнения свой метод: `assertEqual`, `assertIn`, `assertRaises`. pytest пошёл другим путём: пишите обычный `assert`, а он сам разберёт выражение и покажет значения с обеих сторон. Поэтому тесты читаются как обычный код.

```python
import pathlib, subprocess, sys

pathlib.Path("test_cart.py").write_text('''
import pytest

def total(items, discount=0):
    if not 0 <= discount < 1:
        raise ValueError("скидка от 0 до 1")
    return round(sum(items) * (1 - discount), 2)

@pytest.fixture
def items():
    return [100, 50]

def test_total(items):
    assert total(items) == 150

@pytest.mark.parametrize("discount, expected", [(0.1, 135), (0.5, 75), (0.333, 100.05)])
def test_discount(items, discount, expected):
    assert total(items, discount) == expected

def test_bad_discount(items):
    with pytest.raises(ValueError, match="от 0 до 1"):
        total(items, 2)

def test_wrong():
    assert {"id": 1, "tags": ["a", "b"]} == {"id": 1, "tags": ["a", "c"]}
''')
result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_cart.py"],
                        capture_output=True, text=True)
print("\n".join(line for line in result.stdout.splitlines() if " in 0." not in line))
```

```
.....F                                                                   [100%]
=================================== FAILURES ===================================
__________________________________ test_wrong __________________________________

    def test_wrong():
>       assert {"id": 1, "tags": ["a", "b"]} == {"id": 1, "tags": ["a", "c"]}
E       AssertionError: assert {'id': 1, 'tags': ['a', 'b']} == {'id': 1, 'tags': ['a', 'c']}
E         
E         Omitting 1 identical items, use -vv to show
E         Differing items:
E         {'tags': ['a', 'b']} != {'tags': ['a', 'c']}
E         Use -v to get more diff

test_cart.py:25: AssertionError
=========================== short test summary info ============================
FAILED test_cart.py::test_wrong - AssertionError: assert {'id': 1, 'tags': ['...
```

Прочитаем отчёт. `.....F` — пять тестов прошли, один нет. Ниже — сам упавший тест со строкой `>`, на которой он остановился, а под ней объяснение: pytest сравнил словари по ключам, пропустил одинаковый `id` и показал только различие в `tags`. С обычным `assert` без pytest вы увидели бы лишь `AssertionError`.

Обратите внимание, что один тест со списком из трёх скидок превратился в **три** результата. Если сломается только третий случай, это будет видно сразу.

- **`parametrize`** превращает таблицу примеров в отдельные тесты: видно, какой именно упал.
- **Фикстура** готовит окружение и убирает за собой (`yield`). Запрашивается именем параметра — тем же приёмом через `inspect.signature`, что в [[py-03-functions#3.2. Функция — объект|главе 3]].

Почему не написать цикл внутри одного теста? Потому что первый неудачный пример остановит его, и об остальных вы не узнаете. Кроме того, отчёт «упал test_discount» ничего не говорит, а «упал test_discount[0.333-100.05]» сразу показывает, при каких данных.

Хороший тест читается в три шага: подготовили, сделали, проверили. Если между ними не видно границ, тест, скорее всего, проверяет слишком много.

Полезные ключи: `-x` (до первой ошибки), `--lf` (только упавшие), `-k имя`, `--durations=10` (самые медленные), `-n auto` (параллельно, `pytest-xdist`).

### Проверка свойств

Вместо отдельных примеров описывают правило, а **Hypothesis** ищет, где оно нарушено.

Обычные тесты проверяют примеры, которые автор придумал. А ошибка обычно сидит там, где он **не подумал**. Поэтому полезно описать не пример, а закон: «если разделить имя и склеить обратно, получится исходное». Примеры пусть ищет машина.

```python
from hypothesis import given, settings, strategies as st

def split_name(full):
    first, last = full.split(" ")
    return first, last

@settings(database=None, max_examples=200)
@given(st.text(alphabet="абв ", min_size=1))
def check(full):
    first, last = split_name(full)
    assert f"{first} {last}" == full

try:
    check()
except Exception as error:
    print(type(error).__name__, "|", error)
    print(error.__notes__[0])
```

```
ValueError | not enough values to unpack (expected 2, got 1)
Failing test case: check(
    full='а',
)
```

Hypothesis перебрал случайные строки, нашёл ту, на которой функция падает, а затем начал её **упрощать**: убирать буквы, пока ошибка сохраняется. В итоге остался самый короткий пример — имя из одной буквы. Читать его куда легче, чем случайную строку из сорока символов.

Подходящие законы: преобразование туда и обратно, сортировка не меняет набор элементов, новая быстрая версия даёт то же, что старая медленная, баланс проводок равен нулю.

Инструмент не только нашёл ошибку, но и **сжал** пример до самого короткого: одна буква без пробела.

С чего начать в своём проекте? С функций, где есть пара «туда и обратно»: сериализация и разбор, шифрование и расшифровка, кодирование курсора страницы. Закон для них очевиден, а ошибки на краях (пустая строка, эмодзи, ноль) встречаются почти всегда.

---

## 13.2. Ruff: линтер и форматирование

Одна быстрая программа вместо Flake8, isort, Black, pyupgrade и десятка плагинов.

```python
import pathlib, subprocess

pathlib.Path("bad.py").write_text('''import os, json
from typing import List, Optional

def load(ids: List[int], cache={}, limit: Optional[int] = None):
    for i in ids:
        try:
            cache[i] = json.loads(open(f"{i}.json").read())
        except:
            pass
    if limit == None:
        return cache
    query = f"SELECT * FROM t LIMIT {limit}"
    return query
''')
result = subprocess.run(["/opt/t/bin/ruff", "check", "--no-cache", "--output-format=concise",
                         "--select", "E,F,B,UP,SIM,S608,I", "bad.py"], capture_output=True, text=True)
print(result.stdout)
```

```
bad.py:1:1: E401 [*] Multiple imports on one line
bad.py:1:1: I001 [*] Import block is un-sorted or un-formatted
bad.py:1:8: F401 [*] `os` imported but unused
bad.py:2:1: UP035 `typing.List` is deprecated, use `list` instead
bad.py:4:15: UP006 [*] Use `list` instead of `List` for type annotation
bad.py:4:32: B006 Do not use mutable data structures for parameter defaults
bad.py:4:43: UP045 [*] Use `X | None` for type annotations
bad.py:6:9: SIM105 Use `contextlib.suppress(BaseException)` instead of `try`-`except`-`pass`
bad.py:7:35: SIM115 Use a context manager for opening files
bad.py:8:9: E722 Do not use bare `except`
bad.py:10:17: E711 Comparison to `None` should be `cond is None`
bad.py:12:13: S608 Possible SQL injection vector through string-based query construction
Found 12 errors.
[*] 5 fixable with `--fix` (3 unsafe fixes available with `--fix --unsafe-fixes`).
```

Двенадцать замечаний на тринадцати строках, и разной важности. `F401` и `I001` — порядок. `UP006` — устаревшая запись. А три замечания — настоящие ошибки: `B006` предупреждает об общем списке в параметре, `E722` — о голом `except`, который проглотит всё, включая Ctrl+C, `S608` — о запросе, собранном склейкой строк. Человек на ревью легко пропустит любое из них, а линтер не устаёт.

Звёздочка в скобках означает, что исправить это можно автоматически.

```toml
[tool.ruff]
line-length = 110
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM", "ASYNC", "S", "RUF"]
ignore = ["S101"]                    # assert в тестах нужен

[tool.ruff.lint.per-file-ignores]
"tests/*" = ["S"]
```

| Набор | Что находит |
|---|---|
| `F`, `E` | ошибки и стиль: неиспользуемое, неопределённое |
| `B` | вероятные ошибки: изменяемое по умолчанию, замыкание в цикле |
| `UP` | устаревшие конструкции |
| `ASYNC` | блокирующие вызовы в `async def` |
| `S` | безопасность |
| `I` | порядок импортов |

`ruff check --fix` исправляет сам, `ruff format` форматирует. Споры о стиле на ревью заканчиваются в день, когда форматирование включено в CI.

Зачем вообще спорить с машиной о формате? Незачем, и в этом вся польза. Автоматическое форматирование ценно не тем, что его стиль лучший, а тем, что обсуждать больше нечего. Ревью занимается смыслом, а в истории изменений нет строк, где поменялись только пробелы.

Вводить в старый проект удобно по одному набору, а массовое форматирование — отдельным коммитом, записав его в `.git-blame-ignore-revs`.

---

## 13.3. Отладка

**`breakpoint()`** останавливает программу и открывает pdb.

| Команда | Действие |
|---|---|
| `n`, `s`, `r`, `c` | дальше, внутрь, до возврата, продолжить |
| `l`, `ll` | код вокруг, вся функция |
| `w`, `u`, `d` | стек, вверх, вниз |
| `p x`, `pp x` | напечатать |
| `b 42, x > 5` | точка остановки с условием |
| `interact` | обычная консоль здесь |

Отладчик выигрывает у `print` там, где вы **не знаете, что искать**. Остановившись, можно посмотреть любую переменную, подняться к вызвавшей функции, выполнить выражение. С `print` каждая новая догадка требует правки и перезапуска.

```bash
python -m pdb app.py                 # остановится на ошибке
pytest --pdb                         # открыть отладчик в упавшем тесте
PYTHONBREAKPOINT=0 python app.py     # не замечать забытые breakpoint()
python3.14 -m pdb -p PID             # подключиться к работающему процессу (3.14+)
```

Последнее доступно тому, кто может управлять процессом. В production возможность отключают переменной `PYTHON_DISABLE_REMOTE_DEBUG=1`, если она не нужна.

Подключаться отладчиком к рабочему сервису нужно с пониманием последствий: пока вы думаете на точке остановки, процесс **стоит**, и вместе с ним все его запросы. Для production безопаснее инструменты, которые только наблюдают: снимок стека или выборочный профилировщик.

### Процесс завис

`faulthandler` печатает стек всех потоков, даже если интерпретатор стоит на блокировке:

```python
import faulthandler, sys, threading, time

def stuck_in_database():
    time.sleep(0.3)

thread = threading.Thread(target=stuck_in_database)
faulthandler.dump_traceback_later(0.1, file=sys.stdout)      # если не успеем за 0,1 с
thread.start(); thread.join()
faulthandler.cancel_dump_traceback_later()
```

```
Timeout (0:00:00.100000)!
Thread 0x7f… (most recent call first):
  File "app.py", line 4 in stuck_in_database
  File "…/lib/python3.13/threading.py", line 995 in run
  File "…/lib/python3.13/threading.py", line 1044 in _bootstrap_inner
  File "…/lib/python3.13/threading.py", line 1015 in _bootstrap

Thread 0x7f… (most recent call first):
  File "…/lib/python3.13/threading.py", line 1095 in join
  File "app.py", line 8 in <module>
```

Программа не упала и не завершилась — она просто стояла. Через 0,1 секунды сработал таймер, и мы увидели оба потока: один в `stuck_in_database`, второй ждёт его в `join`. Именно этого не хватает, когда сервис «висит»: ошибки нет, журнал молчит, а график запросов плоский.

В сервисе полезно зарегистрировать сигнал: `faulthandler.register(signal.SIGUSR1)`, и `kill -USR1 PID` покажет, где он стоит. Без подготовки то же сделает `py-spy dump --pid PID`.

Снимок стоит сделать не один, а три с интервалом в пару секунд. Если все три показывают одну и ту же строку, процесс действительно стоит на ней. Если разные — он работает, просто медленно, и это уже другая задача.

### Способ, который работает всегда

1. **Воспроизвести** самым коротким способом.
2. **Прочитать сообщение целиком**, включая первую ошибку в цепочке.
3. **Предположить** и проверить одно предположение за раз.
4. Непонятно, когда сломалось, — `git bisect`.
5. **Написать тест**, который падает, и только потом исправлять.

Последний пункт пропускают чаще всего, а зря. Тест, который падает до исправления и проходит после, доказывает, что вы нашли настоящую причину, а не спрятали проявление. И он же не даст ошибке вернуться через полгода, когда о ней все забудут.

---

## 13.4. Измерение маленького

Иногда надо сравнить два способа сделать одно и то же. Один замер ничего не скажет: в этот момент мог сработать антивирус, сборщик мусора или другой процесс. Поэтому операцию повторяют тысячи раз:

```python
import timeit

n = 1000
cases = {
    "s += x":      "s = ''\nfor x in parts: s += x",
    "''.join":     "''.join(parts)",
    "[… for …]":   "[x for x in parts]",
    "list(map())": "list(map(str, parts))",
    "try":         "try: parts[0]\nexcept IndexError: pass",
}
for name, code in cases.items():
    seconds = min(timeit.repeat(code, "parts = ['ab'] * 1000", number=500, repeat=5)) / 500
    print(f"{name:12} {seconds * 1e6:8.2f} мкс")
```

```
s += x          37.31 мкс
''.join          5.12 мкс
[… for …]       11.91 мкс
list(map())     16.49 мкс
try              0.01 мкс
```

`timeit` повторяет много раз, **минимум** показывает время без помех. Сложение строк в цикле медленнее `join` в несколько раз, но не в сотни, как было бы при полном копировании на каждом шаге: CPython дописывает строку на месте, если ссылка на неё одна. Оптимизация хрупкая, поэтому `join` остаётся правильным выбором.

Микрозамеры легко обманывают: данные не похожи на настоящие, а сэкономленная микросекунда ничего не решает, если рядом запрос на 20 мс.

Прежде чем оптимизировать, прикиньте, сколько это даст. Функция занимает 2% времени запроса. Ускорили её вдвое — выиграли один процент, которого никто не заметит. Запрос к базе занимает 80%. Ускорили вдвое — и пользователь ждёт почти в два раза меньше.

---

## 13.5. Профилирование

**Детерминированный** профилировщик считает каждый вызов: точные числа, но программа замедляется, и мелкие функции выглядят дороже.

Микрозамер отвечает на вопрос «что быстрее». Но обычно вопрос другой: **куда уходит время?** Угадывать здесь бесполезно, интуиция ошибается даже у опытных. Профилировщик показывает.

```python
import cProfile, io, pstats

def parse(line): return line.split(",")
def clean(parts): return [p.strip().lower() for p in parts]
def load(lines): return [clean(parse(line)) for line in lines]

profiler = cProfile.Profile()
profiler.enable()
load(["A, B, C"] * 20_000)
profiler.disable()

out = io.StringIO()
pstats.Stats(profiler, stream=out).strip_dirs().sort_stats("tottime").print_stats(5)
rows = [line for line in out.getvalue().splitlines() if "(" in line and "function calls" not in line]
print("   ncalls  — где")
for row in rows[1:6]:
    parts = row.split()
    print(f"{parts[0]:>9}  {' '.join(parts[5:])}")
```

```
   ncalls  — где
    20000  app.py:4(clean)
        1  app.py:5(load)
    20000  app.py:3(parse)
```

По двадцать тысяч вызовов у `clean` и `parse` и один у `load`. Дороже всех `clean`: внутри него ещё три действия на каждый кусочек строки. Если бы мы решили ускорять, начинать стоило бы с него, а не с `parse`.

- **`tottime`** — время в самой функции, **`cumtime`** — вместе с вызванными. Сначала ищут по `cumtime`, где уходит время, затем по `tottime`, кто его тратит.

Разница на примере начальника и подчинённого. У начальника большое `cumtime`: через него проходит вся работа отдела. Но если его `tottime` мало, сам он почти ничего не делает, и ускорять надо не его. Ищите функцию, где велико именно `tottime`, либо ту, которую вызывают неожиданно много раз.

**Выборочный (sampling)** много раз в секунду смотрит, где программа сейчас. Почти не мешает и подходит для production: **py-spy**, а с 3.15 — встроенный:

```python
import pathlib, subprocess, sys

pathlib.Path("slow.py").write_text('''
def fast(n): return sum(range(n))
def slow(n):
    total = 0
    for i in range(n): total += i * i
    return total
def main():
    for _ in range(60): fast(20_000); slow(100_000)
main()
''')
result = subprocess.run([sys.executable, "-m", "profiling.sampling", "run", "--collapsed", "-o", "out.txt", "slow.py"],
                        capture_output=True, text=True)
from collections import Counter
samples = Counter()
for line in pathlib.Path("out.txt").read_text().splitlines():
    stack, count = line.rsplit(" ", 1)                 # «main;slow 390»: стек и число попаданий
    samples[stack.split(";")[-1]] += int(count)
for place, count in samples.most_common(2):
    print(f"{place:16} {count * 100 // samples.total()}%")
```

```
slow.py:slow:5   96%
<GC>             2%
```

Функция `slow` занимала почти всё время, хотя вызывалась столько же раз, сколько `fast`. Профилировщик не считал вызовы: он много раз в секунду смотрел, какая функция выполняется, и в 96 случаях из ста видел `slow`. Программа при этом работала с обычной скоростью. Поэтому такой способ и применяют к работающему сервису: он наблюдает, а не вмешивается.

```bash
python3.15 -m profiling.sampling attach PID --flamegraph -o flame.html
python3.15 -m profiling.sampling dump PID          # стек зависшего процесса
py-spy record -o flame.svg --pid PID               # для любой версии
```

**Flame graph** читается так: по вертикали — кто кого вызвал, **ширина — доля времени**. Порядок слева направо ничего не значит. Искать надо широкие плоские вершины.

Почему ширина, а не высота? Высота показывает лишь глубину вызовов: рекурсивная функция построит высокую башню, не потратив времени. А ширина — это доля снимков, в которых функция была на стеке, то есть доля времени. Узкий высокий шпиль неинтересен, широкое плато наверху — ваша цель.

Для памяти — `tracemalloc` ([[py-10-internals#10.6. Куда уходит память|глава 10]]) и **memray**.

### Порядок действий

1. **Измерить целое**: медленно ли это вообще и для кого.
2. **Найти, где.** В backend это почти всегда база или сеть, а не Python.
3. **Исправить одно** и измерить снова.
4. Алгоритм → меньше обращений наружу → готовая библиотека → расширение на Rust.

---

## 13.6. Всё вместе в CI

```yaml
# .github/workflows/ci.yml, фрагмент
steps:
  - uses: actions/checkout@v5
  - uses: astral-sh/setup-uv@v7
  - run: uv sync --locked
  - run: uv run ruff format --check .
  - run: uv run ruff check .
  - run: uv run mypy src
  - run: uv run pytest --cov=src --cov-report=term-missing
```

Быстрое ставят первым: формат проверяется за секунду, тесты — за минуты. То же запускают локально через pre-commit, чтобы не ждать CI ради пробела.

Проверок в CI должно быть ровно столько, чтобы люди им верили. Одна нестабильная проверка, падающая без причины, приучает нажимать «перезапустить», и однажды так пропустят настоящую ошибку. Лучше убрать её в отдельный необязательный запуск и починить, чем терпеть.

**Покрытие** показывает, что **не** проверено. Высокое число не означает хороших тестов: строка могла выполниться, а результат никто не сравнил.

---

## Практические задания

1. Взять функцию из своего проекта и придумать для неё три свойства под Hypothesis.
2. Включить в Ruff набор `B` и `ASYNC`, разобрать находки.
3. Устроить взаимную блокировку потоков и найти её через `faulthandler`.
4. Построить flame graph своего сервиса под нагрузкой и назвать самую широкую вершину.
5. Подключиться к работающему процессу через `pdb -p` на 3.14.
6. Ускорить медленный тестовый набор: `--durations`, область фикстур, параллельный запуск.

## Вопросы для самопроверки

1. Чем `parametrize` лучше цикла внутри теста?
2. Что делает Hypothesis, найдя ошибку?
3. Чем `tottime` отличается от `cumtime`?
4. Почему выборочный профилировщик годится для production?
5. Как узнать, где завис процесс, не перезапуская его?
6. Почему в `timeit` берут минимум?
7. О чём говорит ширина на flame graph?
8. Что не показывает покрытие?

**Дальше:** [[py-14-pitfalls-versions]] — ловушки, вопросы и история версий.
