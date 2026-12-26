# Поиск в тексте: регулярные выражения и полнотекстовый индекс изнутри

Найти строку в тексте можно двумя способами: пройти по нему целиком или подготовить указатель заранее. Первый — это `grep` и регулярные выражения, второй — поисковик. Оба кажутся магией, пока не соберёшь свой, а затем становится понятно, почему один шаблон кладёт сервер, а запрос «восстановить» не находит «восстановление».

Синтаксис `grep`, `sed` и `awk` есть в [[linux-basics#6. Работа с текстом|linux-basics]], компиляция выражений — в [[compilers]], индексы GIN — в [[databases/database|database]], поиск по смыслу — в [[databases/data-stores#4. Векторные базы поиск по смыслу|data-stores]]. Программы выполнены на Python 3.13, запросы — на PostgreSQL 18.

---

# Часть I. Регулярные выражения

## 1. Что это на самом деле

Регулярное выражение описывает **множество строк**. Проверить строку — значит выяснить, входит ли она в него. Для этого выражение превращают в **конечный автомат**: набор состояний и переходов по символам. (Теория — в [[discrete-math]].)

Автомат для `a(b|c)*d`:

```
        ┌── b ──┐
        ▼       │
►(0)─a─►(1)─────┘ ─d─►((2))      двойной круг — «совпало»
        ▲       │
        └── c ──┘
```

У автомата нет памяти, кроме номера состояния. Поэтому обычным регулярным выражением **нельзя** проверить парность скобок любой вложенности или разобрать HTML: считать ему нечем. Для вложенного нужен парсер.

## 2. Два способа выполнить

**Перебор с возвратом (backtracking).** Идти по одному пути, зашли в тупик — вернуться и попробовать другой. Так устроены Python `re`, Java, JavaScript, PCRE. Гибко, поддерживает обратные ссылки, но число путей может быть **экспоненциальным**.

**Моделирование автомата.** Идти **сразу по всем путям**, храня множество текущих состояний. Состояний ограниченное число, поэтому время линейно: длина текста × размер выражения. Так работают Go, Rust `regex`, RE2, `grep`.

### Свой движок

Построим второй вариант. Парсер — рекурсивный спуск, как в [[compilers#2. Свой язык за сто строк|compilers]]; затем дерево превращается в автомат (построение Томпсона), и автомат выполняется.

```python
class Parser:                                                  # строка → дерево
    def __init__(self, pattern):
        self.pattern, self.position = pattern, 0

    def peek(self):
        return self.pattern[self.position] if self.position < len(self.pattern) else None

    def take(self):
        character = self.peek()
        self.position += 1
        return character

    def alternatives(self):                                    # a|b
        node = self.sequence()
        while self.peek() == "|":
            self.take()
            node = ("alt", node, self.sequence())
        return node

    def sequence(self):                                        # ab
        node = ("empty",)
        while self.peek() not in (None, "|", ")"):
            item = self.repeat()
            node = item if node == ("empty",) else ("cat", node, item)
        return node

    def repeat(self):                                          # a* a+ a?
        node = self.atom()
        while self.peek() in ("*", "+", "?"):
            node = (self.take(), node)
        return node

    def atom(self):
        character = self.take()
        if character == "(":
            node = self.alternatives()
            if self.take() != ")":
                raise SyntaxError("нет закрывающей скобки")
            return node
        if character == "\\":
            character = self.take()
            return ("digit",) if character == "d" else ("char", character)
        return ("any",) if character == "." else ("char", character)

def compile_nfa(node, out, states):                            # дерево → автомат, строится с конца
    def state(*item):
        states.append(item)
        return len(states) - 1
    match node:
        case ("empty",):
            return out
        case ("cat", left, right):
            return compile_nfa(left, compile_nfa(right, out, states), states)
        case ("alt", left, right):
            return state("split", compile_nfa(left, out, states), compile_nfa(right, out, states))
        case ("?", inner):
            return state("split", compile_nfa(inner, out, states), out)
        case ("*" | "+" as sign, inner):
            loop = state("split", None, out)
            body = compile_nfa(inner, loop, states)
            states[loop] = ("split", body, out)
            return loop if sign == "*" else body
        case _:
            return state(*node, out)

class Regex:
    def __init__(self, pattern):
        parser = Parser(pattern)
        tree = parser.alternatives()
        if parser.peek() is not None:
            raise SyntaxError("лишняя скобка")
        self.states = [("match",)]
        self.start = compile_nfa(tree, 0, self.states)

    def expand(self, states):                                  # пройти все переходы без чтения символа
        seen, stack = set(), list(states)
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            if self.states[current][0] == "split":
                stack.extend(self.states[current][1:])
        return seen

    def fullmatch(self, text):
        current, self.steps = self.expand([self.start]), 0
        for character in text:
            following = set()
            for index in current:
                self.steps += 1
                kind, *rest = self.states[index]
                if (kind == "any" or kind == "char" and rest[0] == character
                        or kind == "digit" and character.isdigit()):
                    following.add(rest[-1])
            current = self.expand(following)
        return 0 in current

import itertools, random, re, time

dice = random.Random(1)
def random_pattern(depth=3):
    if depth == 0:
        return dice.choice(["a", "b", ".", "ab"])
    left, right = random_pattern(depth - 1), random_pattern(depth - 1)
    return dice.choice([left + right, f"({left}|{right})", f"({left})*", f"({left})+", f"({left})?"])

checked = 0
for _ in range(300):
    pattern = random_pattern()
    for size in range(5):
        for letters in itertools.product("ab", repeat=size):
            text = "".join(letters)
            assert Regex(pattern).fullmatch(text) == bool(re.fullmatch(pattern, text)), (pattern, text)
            checked += 1
print("совпало с модулем re:", checked, "проверок")

for size in (16, 20, 24):
    text = "a" * size + "b"
    started = time.perf_counter(); re.fullmatch(r"(a+)+", text); python = time.perf_counter() - started
    ours = Regex("(a+)+"); ours.fullmatch(text)
    print(f"{size} букв: re {python * 1000:8.1f} мс,  автомат {ours.steps} шагов")
```

```
совпало с модулем re: 9300 проверок
16 букв: re      2.5 мс,  автомат 65 шагов
20 букв: re     38.5 мс,  автомат 81 шагов
24 букв: re    615.1 мс,  автомат 97 шагов
```

Сначала движок сверяется с `re` на трёхстах случайных выражениях и всех коротких строках. Затем — главное. **Четыре лишние буквы увеличивают время `re` в 16 раз**, а автомату прибавляют 16 шагов.

Почему так? `(a+)+` может разбить `aaaa` на группы многими способами: `aaaa`, `aaa|a`, `aa|aa`, `aa|a|a`… Для n букв их 2ⁿ⁻¹. Пока в конце стоит `b`, ни один не подходит, и перебор честно проверяет каждый.

## 3. ReDoS: отказ в обслуживании одной строкой

Если такое выражение проверяет ввод пользователя, **одна короткая строка** остановит его надолго. Продолжим таблицу: 40 букв — это около 11 часов работы процессора, 50 — больше года. В asyncio-сервисе остановится весь процесс, потому что `re` держит GIL. Так в 2019 году на полчаса отключился Cloudflare: одно правило с `.*.*=.*`.

Опасные признаки:

| Вид | Пример | Почему |
|---|---|---|
| повтор внутри повтора | `(a+)+`, `(\w*)*` | экспонента |
| варианты, совпадающие в начале | `(a\|a)*`, `(\d\|\w)+` | экспонента |
| соседние повторы одного и того же | `\s*\s*$`, `.*.*=` | квадрат или куб: заметно на длинных строках |

Что делать:

1. **Ограничить длину ввода** до проверки. Самая простая и действенная мера.
2. **Убрать неоднозначность.** Вместо `(\w+\s?)*` — `\w+(\s\w+)*`: каждый пробел теперь разделяет.
3. **Атомарные группы и сверхжадные повторы** `(?>…)`, `a++` (Python 3.11+): нашёл — назад не отдаёт.
4. **Движок без возвратов:** `google-re2` для выражений, пришедших извне. Обратных ссылок и просмотра вперёд в нём нет: это цена гарантии.
5. **Не писать выражение вовсе.** Почту проверяют письмом с кодом, адрес — `urllib.parse`, JSON — парсером.

**Выражение от пользователя** — это программа от пользователя. Только RE2 и ограничение размера.

## 4. Что стоит знать при использовании

- **`match`, `search`, `fullmatch`.** Первый проверяет начало, второй ищет где угодно, третий — строку целиком. Для проверки ввода нужен `fullmatch`: `re.match(r"\d+", "12; DROP TABLE")` совпадает.
- **`$` допускает перевод строки в конце.** `re.match(r"^\w+$", "admin\n")` тоже совпадает. Строгий конец — `\Z` или `fullmatch`.
- **Жадность.** `<.*>` захватит от первой скобки до последней. `<.*?>` — до ближайшей, `<[^>]*>` — то же, но быстрее и точнее выражает мысль.
- **`\d` и `\w` в Python понимают весь Unicode.** `\d` совпадёт с арабскими цифрами. Для ASCII — `[0-9]` или `re.ASCII`.
- **Именованные группы** `(?P<year>\d{4})` и `re.VERBOSE` делают длинное выражение читаемым.
- **Группа без захвата** `(?:…)`, если значение не нужно.

```python
import re

LOG = re.compile(r"""
    (?P<ip>\S+)\s+\S+\s+\S+\s+          # адрес
    \[(?P<time>[^\]]+)\]\s+             # время в скобках
    "(?P<method>[A-Z]+)\s(?P<path>\S+)[^"]*"\s+
    (?P<status>[0-9]{3})\s(?P<size>[0-9]+|-)
""", re.VERBOSE)

line = '10.0.0.1 - - [27/Dec/2026:10:00:01 +0500] "GET /api/orders HTTP/1.1" 200 512 "-" "curl/8"'
print(LOG.match(line).groupdict())
print(bool(re.match(r"^\w+$", "admin\n")), bool(re.fullmatch(r"\w+", "admin\n")))    # True False
```

**Почему `grep` такой быстрый?** Он почти не запускает автомат. Сначала ищется самая редкая постоянная часть (`error` в `.*error: \d+`), причём с перескоками: алгоритм Бойера — Мура смотрит на **последнюю** букву образца и, если её там быть не может, сдвигается сразу на всю длину. `ripgrep` добавляет SIMD (см. [[cpu#5. Одна команда — много данных|cpu]]) и работу в несколько потоков.

---

# Часть II. Полнотекстовый поиск

## 5. Перевёрнутый индекс

Чтение миллиона документов на каждый запрос не годится. Поэтому индекс строят как в конце книги: **слово → где встречается**.

```
документ 1: «Репликация базы данных…»          баз      → 1:[1]  2:[2,3,8]  3:[7]
документ 2: «Резервные копии базы. База…»  ─►  копи     → 2:[…]
документ 3: «Как сервер отвечает…»             реплик   → 1:[…]
```

Запрос из двух слов — пересечение двух коротких списков. Списки хранят упорядоченными и сжатыми: вместо номеров — разности между соседними.

### Анализ текста

До индекса текст проходит обработку, и **запрос проходит ту же самую**:

1. Разбить на слова.
2. Привести регистр, `ё` к `е`, нормализовать Unicode (см. [[text-and-time#3. Одинаковое на вид, разное внутри|text-and-time]]).
3. Убрать стоп-слова: «и», «в», «на».
4. Свести формы слова к одной.

Последнее делают двумя способами. **Стемминг** отрезает окончания по правилам: быстро и грубо. **Лемматизация** ищет словарную форму: точнее, но нужен словарь, и для русского она заметно лучше.

### Ранжирование: BM25

Найти мало, нужно упорядочить. Формула BM25 держится на трёх мыслях:

- **Редкое слово важнее частого.** «Репликация» говорит о документе больше, чем «сервер».
- **Повторы дают всё меньше.** Десятое упоминание почти ничего не добавляет.
- **Длинный документ не должен побеждать только длиной.**

```python
import math, re
from collections import Counter, defaultdict

ENDINGS = sorted("ами ями ого его ому ему ыми ими ов ев ей ой ый ий ая яя ое ее ые ие ах ях ам ям ом ем ы и а я о е у ю ь".split(),
                 key=len, reverse=True)
STOP = {"и", "в", "на", "не", "с", "по", "для", "как", "что", "из"}

def analyze(text):
    words = re.findall(r"\w+", text.casefold().replace("ё", "е"))
    for position, word in enumerate(words):
        if word in STOP:
            continue
        for ending in ENDINGS:                                 # грубый стеммер: отрезать окончание
            if word.endswith(ending) and len(word) - len(ending) >= 3:
                word = word[:-len(ending)]
                break
        yield position, word

class Index:
    def __init__(self):
        self.postings = defaultdict(dict)                      # слово → {документ: [позиции]}
        self.length, self.texts = {}, {}

    def add(self, document, text):
        self.texts[document], terms = text, list(analyze(text))
        self.length[document] = len(terms)
        for position, term in terms:
            self.postings[term].setdefault(document, []).append(position)

    def search(self, query, k1=1.2, b=0.75):                   # BM25
        average = sum(self.length.values()) / len(self.length)
        scores = Counter()
        for _, term in analyze(query):
            found = self.postings.get(term, {})
            rarity = math.log(1 + (len(self.length) - len(found) + 0.5) / (len(found) + 0.5))
            for document, positions in found.items():
                count = len(positions)
                norm = k1 * (1 - b + b * self.length[document] / average)
                scores[document] += rarity * count * (k1 + 1) / (count + norm)
        return scores.most_common()

    def phrase(self, query):                                   # слова стоят рядом и по порядку
        terms = list(analyze(query))
        first, *rest = [(offset, self.postings.get(term, {})) for offset, term in terms]
        return [document for document, positions in first[1].items()
                if any(all(start - first[0] + offset in where.get(document, []) for offset, where in rest)
                       for start in positions)]

index = Index()
index.add(1, "Репликация базы данных: ведущий сервер и реплики")
index.add(2, "Резервные копии базы. База без проверенной копии — не база")
index.add(3, "Как сервер отвечает на запросы: очередь, потоки, базы")
index.add(4, "Данные о погоде на неделю")

print("словарь:", sorted(index.postings)[:6], "…")
print("«базы»: ", dict(index.postings["баз"]))
for query in ("копия базы", "сервера"):
    print(f"{query!r}:", [(document, round(score, 2)) for document, score in index.search(query)])
print("фраза «базы данных»:", index.phrase("базы данных"))
```

```
словарь: ['баз', 'без', 'ведущ', 'данн', 'данных', 'запрос'] …
«базы»:  {1: [1], 2: [2, 3, 8], 3: [7]}
'копия базы': [(2, 2.04), (1, 0.36), (3, 0.36)]
'сервера': [(1, 0.69), (3, 0.69)]
фраза «базы данных»: [1]
```

Документ 2 первый по запросу «копия базы»: оба слова, «база» трижды, текст короткий.

Посмотрите на словарь: там есть и `данн`, и `данных`. Наш стеммер не знает окончания «-ных», и формы одного слова разошлись. В настоящем поиске то же самое происходит в более тонких случаях.

Индекс хранит **позиции**, поэтому умеет искать фразу: слова должны стоять рядом и по порядку.

## 6. То же в PostgreSQL

```sql
ALTER TABLE docs ADD COLUMN search tsvector
    GENERATED ALWAYS AS (to_tsvector('russian', body)) STORED;
CREATE INDEX docs_search ON docs USING gin (search);

SELECT to_tsvector('russian', 'Базы данных и базами базе');      -- 'баз':1,4,5 'дан':2
SELECT websearch_to_tsquery('russian', 'восстановление "резервных копий" -облако');
-- 'восстановлен' & 'резервн' <-> 'коп' & !'облак'
```

`websearch_to_tsquery` понимает привычный синтаксис (кавычки, минус) и не падает от неверного ввода, поэтому именно его используют для строки поиска.

Таблица из 200 000 документов:

| Запрос | Без индекса | С индексом |
|---|---|---|
| полнотекстовый по двум словам | 40 мс (после готового `tsvector`) | 3 мс |
| `body ILIKE '%резервн%'` | 385 мс | 2 мс, индекс триграмм |
| `body ~ 'резервн\w+ копи'` | — | 4 мс, индекс триграмм |

### Ловушка со словоформами

```sql
SELECT to_tsquery('russian', 'восстановить'), to_tsquery('russian', 'восстановление');
-- 'восстанов'     'восстановлен'
```

Для человека это одно и то же, а для стеммера — разные слова: глагол и существительное сводятся к разным основам. Запрос «восстановить копию» **не нашёл ни одного** из сорока документов со словом «восстановление». Это не ошибка настройки, а предел метода. Помогают словарь синонимов (`восстановить, восстановление, восстанавливать`), лемматизация (Hunspell) или дополнительный поиск по смыслу.

### Триграммы: опечатки и части слов

**Триграмма** — три буквы подряд. `сеть` → `"  с"`, `" се"`, `"сет"`, `"еть"`, `"ть "`. Чем больше общих троек, тем больше похожи строки:

```sql
CREATE EXTENSION pg_trgm;
CREATE INDEX docs_trgm ON docs USING gin (body gin_trgm_ops);
SELECT similarity('репликация', 'репликацыя');                   -- 0.57
SELECT name FROM products WHERE name % 'репликацыя' ORDER BY similarity(name, 'репликацыя') DESC;
```

Индекс триграмм ускоряет и `LIKE '%…%'`, и регулярные выражения: из шаблона извлекаются обязательные тройки, по ним отбираются кандидаты, а точная проверка идёт только по ним. Так же устроен поиск по коду GitHub. Для шаблона короче трёх букв индекс бесполезен.

Триграммы ищут **по виду**, полнотекстовый поиск — **по словам**, векторы — **по смыслу**. Хороший поиск объединяет их, например через RRF (см. [[llm#8. RAG ответы по своим документам|llm]]).

## 7. Когда нужен отдельный поисковик

PostgreSQL хватает надолго: данные в одной транзакции, нечего синхронизировать. Elasticsearch или OpenSearch берут, когда нужны:

- BM25 (встроенная `ts_rank` редкость слов **не учитывает**);
- фасеты: «цвет: красный (12), синий (7)» на миллионах документов;
- сложный анализ для многих языков, синонимы, подсветка;
- нагрузка, которую не хочется давать основной базе.

Плата — **второе хранилище, которое отстаёт**. Обновлять его из приложения «заодно» ненадёжно: нужен outbox или CDC через [[kafka]]. И обязательно умение **построить индекс заново** из основной базы: схему анализа вы будете менять не раз.

Переиндексация без остановки: создать новый индекс, наполнить, переключить псевдоним. Это blue-green для данных.

### Внутри Lucene

Elasticsearch стоит на библиотеке **Lucene**. Она пишет индекс **неизменяемыми сегментами**: новые документы образуют новый маленький сегмент, а фоновая задача сливает мелкие в крупные. Тот же приём, что в ClickHouse и Cassandra.

- **Документ виден не сразу**, а после открытия нового сегмента (по умолчанию раз в секунду).
- **Обновление — это удаление и вставка.** Удалённое помечается и исчезает при слиянии.
- Массовую загрузку ведут пачками, на время отключая частое обновление.

## 8. Качество поиска

«Ищет плохо» — не задача, пока это не измерено. Берут 50–100 настоящих запросов из журнала и отмечают хорошие ответы.

| Метрика | Вопрос |
|---|---|
| **точность в первых k** | сколько из показанных полезны |
| **полнота** | сколько полезных нашлось |
| **MRR** | на каком месте первый полезный |
| **доля пустых ответов** | сколько запросов не дали ничего |

Последнюю считают сразу: список запросов без результата — готовый план работ. Там видны опечатки, синонимы и товары, которых у вас нет.

**Подсказки при вводе** — отдельная задача: префиксный индекс (`edge n-gram`, `text_pattern_ops`) и сортировка по популярности, ответ за десятки миллисекунд.

---

## Практические задания

1. Добавить в движок классы `[a-z]`, `[^0-9]` и повтор `{2,5}`. Сверить с `re` на случайных примерах.
2. Преобразовать автомат в детерминированный (набор состояний → одно состояние), измерить ускорение и найти выражение, на котором состояний становится слишком много.
3. Найти в своём проекте выражения, применяемые к вводу пользователя, и проверить их инструментом вроде `regexploit` и длинными строками.
4. Добавить в индекс удаление документов, сжатие списков разностями и сохранение на диск.
5. Построить поиск по этой базе знаний на PostgreSQL: заголовок с весом A, текст с весом D (`setweight`), подсветка через `ts_headline`.
6. Собрать 30 запросов с правильными ответами и сравнить полнотекстовый, триграммный и векторный поиск.

## Вопросы для самопроверки

1. Почему регулярным выражением нельзя проверить вложенные скобки?
2. Откуда экспонента в `(a+)+` и почему её нет у автомата?
3. Почему `re.match` не подходит для проверки ввода?
4. Что проходит обработку: документ, запрос или оба? Почему?
5. Какие три идеи лежат в BM25?
6. Почему «восстановить» не находит «восстановление»?
7. Как индекс триграмм ускоряет `LIKE '%текст%'`?
8. Почему в Elasticsearch новый документ виден не сразу?

## Что читать дальше

- [Regular Expression Matching Can Be Simple And Fast](https://swtch.com/~rsc/regexp/regexp1.html) (Расс Кокс) — серия статей, откуда вырос RE2.
- [Разбор сбоя Cloudflare](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/).
- [Introduction to Information Retrieval](https://nlp.stanford.edu/IR-book/) (Маннинг и др.) — свободный учебник.
- [Полнотекстовый поиск в PostgreSQL](https://www.postgresql.org/docs/current/textsearch.html), [pg_trgm](https://www.postgresql.org/docs/current/pgtrgm.html).
- **Дальше:** [[databases/data-stores|data-stores]] — поисковые и векторные базы.
