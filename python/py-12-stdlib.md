# 12. Стандартная библиотека: что пригодится в backend

В поставку Python входит около двухсот модулей. Постоянно нужны десятка полтора, и часто они избавляют от лишней зависимости. Глава собирает их с примерами и с тем, где они подводят.

Стандартную библиотеку не учат подряд. Достаточно один раз просмотреть, **что в ней есть**, чтобы в нужный момент вспомнить: «кажется, такое уже написано». Каждый раздел ниже построен одинаково: какую задачу решает модуль, как выглядит обычное применение и на чём обжигаются.

Уже разобраны в других местах: `collections` и `heapq` — [[py-02-collections]], `functools` — [[py-03-functions]], `itertools` — [[py-05-iterators]], `contextlib` — [[py-06-errors-resources]], `asyncio` — [[py-08-asyncio]], `datetime`, `zoneinfo`, `unicodedata` — [[text-and-time]], `re` — [[regex-search]].

---

## 12.1. Файлы: `pathlib`, `tempfile`, `shutil`

Путь к файлу долго был обычной строкой, и его склеивали через `+ "/"`. Отсюда двойные черты, неверный разделитель в Windows и длинные вызовы `os.path.join`. `Path` — объект, который знает, что он путь: `/` соединяет части, а имя, расширение и каталог доступны как свойства.

```python
import os, shutil, tempfile
from pathlib import Path

root = Path(tempfile.mkdtemp())
report = root / "2026" / "report.final.csv"
report.parent.mkdir(parents=True, exist_ok=True)
report.write_text("id;sum\n1;10\n", encoding="utf-8")

print(report.name, report.stem, report.suffix, report.parent.name)
print(report.with_suffix(".json").name, report.relative_to(root))
print([p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()], report.stat().st_size)

def save(path: Path, text: str) -> None:                    # атомарная замена
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    os.replace(file.name, path)

save(report, "id;sum\n")
print(report.read_text(encoding="utf-8").strip())
shutil.rmtree(root)
```

```
report.final.csv report.final .csv 2026
report.final.json 2026/report.final.csv
['2026/report.final.csv'] 12
id;sum
```

Функция `save` решает проблему, о которой редко думают. Если писать прямо в `settings.json`, а процесс упадёт посередине, останется половина файла, и при следующем запуске программа не прочитает собственные настройки. Поэтому содержимое пишут **рядом**, убеждаются через `fsync`, что оно на диске, и одной операцией переставляют имя.

- **`os.replace` атомарен** в пределах одной файловой системы: читатель увидит либо старый файл, либо новый (почему — в [[linux-basics#Инода, имя и ссылки|linux-basics]]).
- **Имя файла от пользователя** опасно. `root / "../../etc/passwd"` выйдет наружу, а `root / "/etc/passwd"` вообще отбросит `root`. Как защититься, показано в следующем примере.

Слово «атомарен» означает «или целиком, или никак». Переименование меняет одну запись в каталоге, и промежуточного состояния у него нет. Поэтому способ «записать рядом и переименовать» годится для любого файла, который кто-то читает, пока вы его обновляете: настроек, кэша, выгрузки для партнёра.

```python
from pathlib import Path

root = Path("/srv/files")
print(root / "/etc/passwd")

def safe(name: str) -> Path:
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError("путь вне каталога")
    return path

print(safe("a/b.txt"))
for name in ("../secret", "/etc/passwd"):
    try:
        safe(name)
    except ValueError as error:
        print(name, "→", error)
```

```
/etc/passwd
/srv/files/a/b.txt
../secret → путь вне каталога
/etc/passwd → путь вне каталога
```

Первая строка вывода стоит того, чтобы её запомнить: соединение с абсолютным путём **отбрасывает** начало. Проверка «в имени нет двух точек» этого не заметит. Надёжный способ один: собрать путь, привести к настоящему виду через `resolve` и убедиться, что результат внутри разрешённого каталога.

---

## 12.2. Данные: `json`, `csv`, `tomllib`, `pickle`

JSON знает шесть типов: объект, массив, строку, число, логическое и `null`. Даты, деньги, множества в него не входят, и договориться, как их записывать, — забота программы.

```python
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal

@dataclass
class Order:
    id: int
    total: Decimal
    at: datetime

def default(value):
    match value:
        case Decimal(): return str(value)
        case datetime(): return value.isoformat()
    raise TypeError(type(value).__name__)

order = Order(1, Decimal("10.50"), datetime(2026, 12, 27, tzinfo=timezone.utc))
text = json.dumps(asdict(order), default=default, ensure_ascii=False)
print(text)
print(json.loads('{"price": 0.1}', parse_float=Decimal))
print(json.loads(json.dumps({1: "a", (True): "b"})), json.dumps(float("nan")))
```

```
{"id": 1, "total": "10.50", "at": "2026-12-27T00:00:00+00:00"}
{'price': Decimal('0.1')}
{'1': 'b'} NaN
```

Функция `default` вызывается только для того, чего модуль не умеет сам. Деньги превращены в **строку**, а не в число: иначе получатель прочитает их как дробь с плавающей точкой, и точность пропадёт. Обратное чтение через `parse_float=Decimal` решает ту же задачу с другой стороны.

- **Ключи станут строками**, и `1` с `True` сольются.
- **`NaN` — не JSON.** Стандартный модуль его пишет, а чужой разбор упадёт. Помогает `allow_nan=False`.
- **Числа больше 2⁵³** JavaScript прочитает неточно: большие идентификаторы передают строкой.
- Для скорости есть `orjson` и `msgspec`.

Полезно помнить, что JSON — формат **обмена**, а не хранения объектов Python. Проверка «сохранили, прочитали, сравнили» часто покажет различия: кортеж стал списком, числовой ключ — строкой, `datetime` — текстом. Если нужно восстановить именно объекты, рядом с `dumps` пишут обратное преобразование, и проще всего поручить это Pydantic.

CSV выглядит простым: разделить строку по запятой. Но в значении может быть и разделитель, и кавычка, и перевод строки. Модуль `csv` знает правила экранирования, а `line.split(";")` — нет.

```python
import csv, io, tomllib

buffer = io.StringIO()
writer = csv.DictWriter(buffer, fieldnames=["name", "note"], delimiter=";")
writer.writeheader()
writer.writerow({"name": "чай; зелёный", "note": 'он сказал "да"'})
print(buffer.getvalue().replace("\r\n", "\n"), end="")
print(list(csv.DictReader(io.StringIO(buffer.getvalue()), delimiter=";")))
print(tomllib.loads('[db]\nport = 5432\nhosts = ["a", "b"]'))
```

```
name;note
"чай; зелёный";"он сказал ""да"""
[{'name': 'чай; зелёный', 'note': 'он сказал "да"'}]
{'db': {'port': 5432, 'hosts': ['a', 'b']}}
```

Значение «чай; зелёный» содержит разделитель, поэтому взято в кавычки, а кавычки внутри текста удвоены. При чтении всё восстановилось точно. Последняя строка — `tomllib`, чтение TOML: формат `pyproject.toml` и всё большего числа настроек. Писать его стандартная библиотека не умеет, для этого есть `tomlkit`.

Файл для `csv` открывают с `newline=""`. А при выгрузке в Excel значения, которые начинаются с `=`, `+`, `-`, `@`, он выполнит как формулу: данные от пользователей нужно экранировать.

Ещё две вещи, которые портят жизнь на стыке с Excel. Кодировка: чтобы кириллица открылась правильно, пишите с `encoding="utf-8-sig"`. Разделитель: в русской версии Excel ждёт точку с запятой, а не запятую. И для действительно больших файлов `csv` держит в памяти одну строку, поэтому гигабайтная выгрузка ему не страшна.

**`pickle` нельзя читать из чужих рук.** Он не «загружает данные», а выполняет инструкции:

```python
import pickle

class Evil:
    def __reduce__(self):
        return print, ("этот код выполнился при чтении",)

pickle.loads(pickle.dumps(Evil()))
```

```
этот код выполнился при чтении
```

Мы не вызывали ничего опасного — только прочитали данные. Но в `pickle` записана не структура, а **инструкция по сборке**: «вызови вот эту функцию с такими аргументами». На месте `print` может стоять `os.system`. Поэтому файл, сессия или сообщение из очереди в этом формате от постороннего — это выполнение его кода на вашем сервере.

Между своими процессами — можно, но и там обновление класса сломает старые данные. Для хранения и обмена берут JSON.

Зачем же он тогда нужен? `pickle` умеет сохранить почти любой объект Python без единой строки кода, и на нём построена передача данных между процессами в `multiprocessing`. Там обе стороны — ваша программа, и доверие есть. Опасность начинается, когда данные могли побывать в чужих руках.

---

## 12.3. `logging`

Модуль `logging` устроен как почтовая служба. **Логгер** принимает сообщение, проверяет уровень и передаёт дальше. **Обработчик (handler)** решает, куда доставить: в поток, в файл, по сети. **Форматтер** определяет, как письмо выглядит. Разделение позволяет менять доставку, не трогая код, который пишет.

```python
import json, logging, sys
from contextvars import ContextVar

request_id = ContextVar("request_id", default="-")

class JsonFormatter(logging.Formatter):
    def format(self, record):
        data = {"level": record.levelname, "logger": record.name, "message": record.getMessage(),
                "request_id": request_id.get(), **getattr(record, "data", {})}
        if record.exc_info:
            data["error"] = repr(record.exc_info[1])
        return json.dumps(data, ensure_ascii=False)

handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[handler])
logging.getLogger("httpx").setLevel(logging.WARNING)       # чужой шум — тише

log = logging.getLogger("shop.orders")
request_id.set("req-7")
log.info("заказ %s создан", 42, extra={"data": {"total": 500}})
log.debug("не видно")
try:
    1 / 0
except ZeroDivisionError:
    log.exception("расчёт не удался")
```

```
{"level": "INFO", "logger": "shop.orders", "message": "заказ 42 создан", "request_id": "req-7", "total": 500}
{"level": "ERROR", "logger": "shop.orders", "message": "расчёт не удался", "request_id": "req-7", "error": "ZeroDivisionError('division by zero')"}
```

Каждая запись стала объектом с полями, и искать по ним можно точно: все ошибки запроса `req-7`, все заказы дороже 500. Номер запроса подставился сам из контекста, хотя в вызове `log.info` его нет. Сообщение уровня `DEBUG` не появилось: порог установлен на `INFO`.

- Логгеры образуют **дерево** по точкам в имени: `shop.orders` передаёт запись в `shop`, тот — в корень. Настраивают один раз, в точке входа.
- **Библиотека не настраивает журнал**, а только получает `getLogger(__name__)`.
- Аргументы передают отдельно, а не f-строкой: строка строится, только если нужна.
- Запись в файл и ротацию оставляют системе: сервис пишет в stdout (см. [[logging]]).

Что и на каком уровне писать, лучше решить для проекта один раз. `INFO` — события, по которым видно, что система живёт: заказ создан, задача выполнена. `WARNING` — справились, но заметить стоит: ответили со второй попытки. `ERROR` — не справились, кому-то нужно посмотреть. Если на `ERROR` никто не смотрит, потому что их тысячи, уровень выбран неверно.

---

## 12.4. Внешние программы: `subprocess`

```python
import subprocess, sys

result = subprocess.run([sys.executable, "-c", "import sys; print(sys.argv[1]); sys.exit(3)", "a b; rm -rf /"],
                        capture_output=True, text=True, timeout=10)
print(repr(result.stdout), result.returncode)

try:
    subprocess.run(["false"], check=True)
except subprocess.CalledProcessError as error:
    print("код", error.returncode)

try:
    subprocess.run(["sleep", "5"], timeout=0.05)
except subprocess.TimeoutExpired:
    print("прервано по времени")
```

```
'a b; rm -rf /\n' 3
код 1
прервано по времени
```

Посмотрите на первый вызов. Аргумент `"a b; rm -rf /"` содержит пробел, точку с запятой и опасную команду, но дошёл как одна строка текста. Между вами и программой нет оболочки, которая стала бы его толковать. С `shell=True` та же строка означала бы две команды.

- **Список, а не строка.** Аргумент со скобками и точкой с запятой дошёл целиком. `shell=True` с данными от пользователя — выполнение чужих команд.
- **`check=True`** — иначе ошибка пройдёт незамеченной.
- **`timeout`** — всегда.
- Имя файла, начинающееся с `-`, программа примет за ключ: ставьте `--` перед ним.

Если между двумя программами нужен канал, как в `a | b`, соблазнительно включить `shell=True`. Почти всегда лучше обойтись: прочитать вывод первой в Python и передать второй через `input=`, либо сделать обработку самим Python. Оболочка нужна, только когда вы запускаете **постоянную** команду, в которой нет ни одного внешнего значения.

---

## 12.5. Безопасность: `secrets`, `hashlib`, `hmac`

```python
import hashlib, hmac, os, random, secrets

print(len(secrets.token_urlsafe(32)), secrets.randbelow(10) < 10)
random.seed(1); first = random.random(); random.seed(1)
print("random предсказуем:", first == random.random())

salt = os.urandom(16)
stored = hashlib.scrypt(b"password", salt=salt, n=2**14, r=8, p=1)
print(hmac.compare_digest(stored, hashlib.scrypt(b"password", salt=salt, n=2**14, r=8, p=1)))
```

```
43 True
random предсказуем: True
True
```

Генератор `random` при одном и том же начальном числе даёт одну и ту же последовательность: это свойство, а не недостаток, на нём держатся повторяемые тесты. Но по нескольким выданным значениям его состояние можно восстановить и предсказать следующие. Токен сброса пароля, сделанный через `random`, угадывается. `secrets` берёт случайность у операционной системы.

`random` — для выборки и моделирования, **`secrets`** — для токенов и паролей. Сравнивают секреты через `compare_digest`: обычное `==` выдаёт длину совпавшего начала временем работы. Для паролей в новом проекте берут `argon2-cffi` (см. [[cryptography#Глава 11. Что выбрать для паролей|cryptography]]).

Про сравнение секретов. Обычное `==` для строк останавливается на первом несовпадении. Угадали первый символ — ответ придёт на долю микросекунды позже. Тысячами запросов эту разницу можно измерить и подобрать секрет по символу. `compare_digest` всегда проходит строку целиком, и время ничего не выдаёт.

---

## 12.6. `sqlite3`

Полноценная база без сервера. Годится для тестов, утилит, небольших сервисов и локальных кэшей.

```python
import sqlite3

db = sqlite3.connect(":memory:")
db.row_factory = sqlite3.Row
db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT UNIQUE)")

with db:                                              # транзакция: фиксация или откат
    db.executemany("INSERT INTO users (name) VALUES (?)", [("Анна",), ("Борис",)])

name = "x' OR '1'='1"
print(db.execute("SELECT * FROM users WHERE name = ?", (name,)).fetchall())     # параметр, а не склейка
print(dict(db.execute("SELECT * FROM users WHERE name = ?", ("Анна",)).fetchone()))

try:
    with db:
        db.execute("INSERT INTO users (name) VALUES ('Вера')")
        db.execute("INSERT INTO users (name) VALUES ('Анна')")
except sqlite3.IntegrityError as error:
    print(error, "→ всего", db.execute("SELECT count(*) FROM users").fetchone()[0])
```

```
[]
{'id': 1, 'name': 'Анна'}
UNIQUE constraint failed: users.name → всего 2
```

Попытка инъекции не удалась: строка `x' OR '1'='1` передана **отдельно** от запроса и осталась просто странным именем, которого в таблице нет. Во второй части обе вставки отменены вместе, хотя первая была правильной. Записей по-прежнему две: транзакция выполняется целиком или не выполняется вовсе.

`with db` управляет транзакцией, но **не закрывает** соединение. Для нескольких процессов включают `PRAGMA journal_mode=WAL` и `busy_timeout`.

SQLite недооценивают. Она обслуживает чтение с огромной скоростью, потому что нет обмена по сети, а весь «сервер» — это файл, который можно скопировать. Предел у неё один: **писать** в каждый момент может кто-то один. Для сервиса с редкими записями или для кэша на одной машине этого достаточно, а для десятка воркеров, постоянно пишущих в базу, нужна PostgreSQL.

---

## 12.7. Командная строка: `argparse`

```python
import argparse

parser = argparse.ArgumentParser(prog="shop", description="Управление заказами")
parser.add_argument("-v", "--verbose", action="count", default=0)
commands = parser.add_subparsers(dest="command", required=True)
export = commands.add_parser("export", help="выгрузить заказы")
export.add_argument("path")
export.add_argument("--limit", type=int, default=100)
export.add_argument("--format", choices=["csv", "json"], default="csv")

print(parser.parse_args(["-vv", "export", "out.csv", "--limit", "5"]))
print(parser.format_usage().strip())
```

```
Namespace(verbose=2, command='export', path='out.csv', limit=5, format='csv')
usage: shop [-h] [-v] {export} ...
```

Описав аргументы один раз, вы получаете разбор, преобразование типов (`--limit` стал числом), проверку допустимых значений, понятные сообщения об ошибках и справку по `--help`. Подкоманды делают утилиту похожей на `git`: у каждой свой набор параметров.

Для больших утилит удобнее Typer: он строит то же по аннотациям. Хорошая команда возвращает код 0 при успехе, пишет ошибки в stderr и умеет `--dry-run`.

Хорошую утилиту отличает уважение к тому, кто запускает её в три часа ночи. Она говорит, что собирается сделать, до того как сделает. Понимает `--dry-run`. На неверный параметр отвечает подсказкой, а не трассировкой. И возвращает ненулевой код при ошибке, чтобы скрипт, который её вызвал, остановился.

---

## 12.8. Время, случайность, статистика

```python
import random, statistics, time

started = time.perf_counter()                          # для измерений
deadline = time.monotonic() + 5                        # для таймаутов
print(time.perf_counter() - started < 1, deadline > time.monotonic())

dice = random.Random(42)                               # свой генератор: тест повторим
print(dice.choices(["чай", "кофе"], weights=[9, 1], k=5), dice.sample(range(100), 3))

times = [12, 14, 13, 15, 12, 300]
print(statistics.mean(times), statistics.median(times), statistics.quantiles(times, n=20)[-1])
```

```
True True
['чай', 'чай', 'чай', 'чай', 'чай'] [86, 94, 69]
61 13.5 485.25
```

Свой экземпляр `random.Random(42)` лучше общего `random.seed(42)`: он не влияет на остальной код и не зависит от него. Тест, использующий его, даёт одни и те же данные каждый раз.

Среднее 61 мс не описывает ни одного запроса: один выброс всё исказил. Поэтому смотрят медиану и перцентили.

Перцентиль читается так: «95% запросов быстрее этого числа». Он отвечает на вопрос, который действительно важен: насколько плохо бывает. Среднее же легко улучшить, ничего не исправив: достаточно добавить много быстрых запросов.

---

## 12.9. Ещё полезное

| Модуль | Для чего |
|---|---|
| `uuid` | идентификаторы; `uuid7()` с 3.14 упорядочен по времени и удобен как ключ |
| `ipaddress` | проверить, что адрес внутренний: защита от SSRF |
| `urllib.parse` | собрать и разобрать адрес; не склеивать параметры руками |
| `base64`, `struct` | двоичные форматы |
| `gzip`, `zipfile`, `tarfile`, `compression.zstd` (3.14) | сжатие |
| `email`, `smtplib` | письма |
| `graphlib` | порядок задач с зависимостями |
| `string.templatelib` (3.14) | безопасные шаблоны |
| `inspect`, `ast` | код о коде |
| `faulthandler` | стек при падении или зависании |

Из этой таблицы в backend чаще всего нужны две строки. `uuid7` хорош тем, что идентификаторы растут со временем: новые записи ложатся в конец индекса, и вставка в большую таблицу не замедляется, как со случайными `uuid4`. А `ipaddress` нужен везде, где пользователь даёт адрес, по которому сервер потом сам сходит.

```python
import ipaddress
from graphlib import CycleError, TopologicalSorter
from urllib.parse import parse_qs, urlencode, urlsplit

print(ipaddress.ip_address("10.0.0.5").is_private, ipaddress.ip_address("169.254.169.254").is_link_local)
print(ipaddress.ip_address("10.0.0.5") in ipaddress.ip_network("10.0.0.0/24"))

url = "https://shop.example/search?" + urlencode({"q": "чай & кофе", "page": 2})
print(url)
print(urlsplit(url).hostname, parse_qs(urlsplit(url).query))

print(list(TopologicalSorter({"api": {"db", "cache"}, "db": {"network"}, "cache": {"network"}}).static_order()))
try:
    list(TopologicalSorter({"a": {"b"}, "b": {"a"}}).static_order())
except CycleError as error:
    print("цикл:", error.args[1])
```

```
True True
True
https://shop.example/search?q=%D1%87%D0%B0%D0%B9+%26+%D0%BA%D0%BE%D1%84%D0%B5&page=2
shop.example {'q': ['чай & кофе'], 'page': ['2']}
['network', 'db', 'cache', 'api']
цикл: ['a', 'b', 'a']
```

Три маленьких модуля, которые заменяют рискованные самодельные решения. `ipaddress` понимает, что адрес внутренний, а `startswith("10.")` пропустит `172.16.0.1` и `127.0.0.1`. `urlencode` закодировал пробел, кириллицу и `&`, который иначе разделил бы параметры. `TopologicalSorter` расставил задачи так, чтобы каждая шла после своих зависимостей, и нашёл цикл, при котором порядка не существует.

**Распаковка чужих архивов.** Файл внутри может называться `../../etc/cron.d/x`. `tarfile.extractall(filter="data")` такое отвергает; с 3.14 этот режим включён по умолчанию. Размер после распаковки всё равно ограничивайте сами: сто килобайт могут превратиться в гигабайты.

### Что удалено

В 3.13 исчезли два десятка старых модулей: `cgi`, `crypt`, `telnetlib`, `imghdr`, `pipes` и другие. `distutils` убран в 3.12, вместо него `setuptools`. Старый код из интернета часто падает именно на этом.

---

## 12.10. Когда взять внешнюю библиотеку

| Вместо | Берут | Почему |
|---|---|---|
| `urllib.request` | `httpx` | таймауты, пул, async |
| `unittest` | `pytest` | см. [[py-13-tools]] |
| `json` | `orjson`, `msgspec` | скорость |
| ручной разбор | `pydantic` | проверка данных |
| `argparse` | `typer`, `rich` | удобство |
| `logging` + свой форматтер | `structlog` | структурированные записи |
| `datetime` | остаться, реже `whenever` | |

Зависимость — это чужой код в вашем процессе и обновления на годы. Двадцать строк из стандартной библиотеки часто дешевле.

Полезный вопрос перед `uv add`: «что я буду делать, если этот проект забросят?» Для `httpx` или `pydantic` ответ простой: за ними стоят тысячи пользователей. Для библиотеки с одним автором, которая экономит десять строк, ответ обычно — «написать эти десять строк».

---

## Практические задания

1. Написать утилиту `dedupe`: найти одинаковые файлы в каталоге по размеру и хешу, с `--dry-run`.
2. Сделать запись настроек атомарной и доказать это, убивая процесс посреди записи.
3. Настроить JSON-журнал с номером запроса в своём FastAPI-сервисе.
4. Написать `is_safe_url`: запретить внутренние адреса с учётом DNS, который возвращает `127.0.0.1`.
5. Собрать кэш на SQLite со сроком жизни и сравнить с Redis на одном процессе.
6. Безопасно распаковать присланный ZIP: пути, общий размер, число файлов.

## Вопросы для самопроверки

1. Что даст `Path("/srv") / "/etc/passwd"`?
2. Почему файл заменяют через `os.replace`?
3. Чем опасен `pickle.loads`?
4. Почему `logging` принимает аргументы отдельно от шаблона?
5. Чем `secrets` отличается от `random`?
6. Что делает `with sqlite3.connect(...)`, а чего не делает?
7. Почему среднее время ответа обманчиво?
8. Что опасного в распаковке архива?

**Дальше:** [[py-13-tools]] — тесты, линтеры, отладка и профилирование.
