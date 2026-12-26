# Консенсус и репликация: как несколько машин принимают одно решение

Кто сейчас лидер базы? Записался ли заказ, если половина серверов не ответила? Эти вопросы сводятся к одному: как машинам договориться, если сообщения теряются, часы врут, а соседа не отличить от медленного. На ответах держатся etcd и весь Kubernetes, Kafka, Patroni, CockroachDB. Здесь собраны рабочая реализация Raft, логические часы и структуры данных, которым договариваться вообще не нужно.

Теорема CAP и eventual consistency введены в [[architecture/distributed-systems|distributed-systems]], переключение PostgreSQL через Patroni — в [[databases/dba#Автоматический failover Patroni|dba]]. Все программы выполнены на Python 3.13 без библиотек.

---

## 1. Почему это трудно

**Молчание ничего не значит.** Узел не ответил: он упал, завис на сборке мусора, перегружен или потерялся пакет? Отличить снаружи невозможно. Можно лишь выбрать таймаут и иногда ошибаться.

**Два генерала.** Две стороны, связанные ненадёжным каналом, не могут получить **взаимную уверенность** в договорённости: последнее подтверждение всегда может потеряться, и отправитель об этом не узнает. С тем же вы сталкиваетесь, когда ответ на платёж не пришёл (см. [[payments#3. Самое важное исход может быть неизвестен|payments]]).

**Результат FLP** (Фишер, Линч, Патерсон, 1985): в полностью асинхронной системе, где может упасть хотя бы один узел, нет алгоритма, который **всегда** завершится. Практические алгоритмы обходят это так: они **никогда не дают неверного ответа**, но при плохой сети могут **долго не давать никакого**.

Поэтому свойства делят на два вида:

- **Безопасность (safety)** — плохого не случится никогда: двух разных решений не будет.
- **Живость (liveness)** — хорошее когда-нибудь случится: решение будет принято, если сеть наладится.

---

## 2. Порядок без часов

Часы двух серверов расходятся на миллисекунды, а события происходят чаще. Сравнивать время записи на разных машинах нельзя. Но часто нужно не время, а **причинность**: могло ли одно событие повлиять на другое.

**Часы Лампорта** — счётчик: увеличивать при каждом событии, при получении сообщения брать максимум из своего и чужого. Если A повлияло на B, номер A меньше. Обратное **неверно**: меньший номер ещё не означает влияния.

**Векторные часы** хранят счётчик **каждого** участника и различают «раньше» и «одновременно»:

```python
class Process:
    def __init__(self, name):
        self.name, self.lamport, self.vector = name, 0, {}

    def event(self):
        self.lamport += 1
        self.vector[self.name] = self.vector.get(self.name, 0) + 1
        return self.lamport, dict(self.vector)

    def receive(self, message):
        lamport, vector = message
        self.lamport = max(self.lamport, lamport)
        for name, count in vector.items():
            self.vector[name] = max(self.vector.get(name, 0), count)
        return self.event()

def compare(a, b):
    names = a.keys() | b.keys()
    less = all(a.get(n, 0) <= b.get(n, 0) for n in names)
    more = all(a.get(n, 0) >= b.get(n, 0) for n in names)
    return "одно и то же" if less and more else "раньше" if less else "позже" if more else "одновременно"

alice, bob, carol = Process("A"), Process("B"), Process("C")
write = alice.event()                     # Алиса изменила документ
seen = bob.receive(write)                 # Боб получил изменение и ответил
apart = carol.event()                     # Кэрол правила, не зная о них

print("Алиса ", write)
print("Боб   ", seen)
print("Кэрол ", apart)
print("Алиса и Боб:  ", compare(write[1], seen[1]))
print("Кэрол и Боб:  ", compare(apart[1], seen[1]))
```

```
Алиса  (1, {'A': 1})
Боб    (2, {'A': 1, 'B': 1})
Кэрол  (1, {'C': 1})
Алиса и Боб:   раньше
Кэрол и Боб:   одновременно
```

У Кэрол и Боба номера Лампорта 1 и 2, но она о его правке не знала. Вектор это показывает: ни один не больше другого во всём. Это **конфликт**, и система может его обнаружить, а не молча затереть одну из правок.

Векторы растут с числом участников, поэтому используются варианты: вектор по репликам, а не по клиентам, или **гибридные часы (HLC)** — физическое время плюс счётчик. Их применяют CockroachDB и MongoDB. Google Spanner идёт другим путём: атомные часы дают **границы ошибки**, и транзакция ждёт, пока неопределённость пройдёт.

---

## 3. Кворум

Если запись подтвердили W узлов из N, а чтение опросило R, то при **W + R > N** эти множества пересекаются хотя бы одним узлом, и чтение увидит последнюю запись.

| N | W | R | Свойство |
|---|---|---|---|
| 3 | 2 | 2 | обычный выбор, выдерживает один отказ |
| 3 | 3 | 1 | быстрое чтение, запись останавливается при любом отказе |
| 3 | 1 | 1 | быстро, но чтение может быть старым |

**Большинство** — частный случай: любые два большинства пересекаются. На этом построен весь консенсус: старое решение обязательно известно кому-то из нового большинства.

- Кластер из **2f + 1** узлов переживает f отказов: 3 → 1, 5 → 2.
- **Чётное число не помогает.** Четыре узла тоже переживают только один отказ, а большинство у них — три.
- **Два дата-центра не дают автоматического переключения**: при разрыве ни один не знает, жив ли другой. Нужен третий голос, хотя бы маленький.

Пересечение кворумов само по себе ещё не даёт строгой согласованности: одновременные записи и незаконченные операции требуют дополнительных правил. Их и задаёт Raft.

---

## 4. Raft

**Задача:** несколько машин ведут **одинаковый журнал команд**. Если каждая применяет одни команды в одном порядке, все приходят к одному состоянию. Это называется **репликация конечного автомата**.

Raft делит задачу на понятные части.

### Сроки и выборы

Время разбито на **сроки (term)**. В каждом не больше одного лидера. Узел находится в одной из ролей:

```
последователь ──(тишина)──► кандидат ──(большинство голосов)──► лидер
      ▲                        │                                  │
      └────────── увидел больший срок ────────────────────────────┘
```

1. Лидер регулярно шлёт сообщения. Последователь, который ничего не слышит, увеличивает срок и просит голоса.
2. Узел голосует **один раз за срок**. Большинство может быть только одно, значит, и лидер один.
3. Таймаут **случайный**: иначе все стали бы кандидатами одновременно и голоса разделились бы.
4. **Любое сообщение с большим сроком** заставляет подчиниться. Так узнаёт о смещении старый лидер.

### Журнал

Команда попадает лидеру, он дописывает её себе и рассылает. Когда запись есть **у большинства**, она **зафиксирована** и применяется.

Два правила делают это безопасным:

- **Совпадение журналов.** Рассылая записи, лидер указывает номер и срок предыдущей. Не совпало — последователь отказывает, лидер отступает на шаг назад. Расходящийся хвост последователя стирается.
- **Ограничение выборов.** Узел не голосует за кандидата, чей журнал старее. Зафиксированная запись есть у большинства, большинство нужно и для победы, поэтому **новый лидер обязательно её знает**.

И одна тонкость, в которой ошибаются почти все реализации: лидер считает зафиксированными по числу копий **только записи своего срока**. Старые фиксируются заодно с ними.

### Реализация

Сеть здесь смоделирована: сообщения задерживаются, а разделённые группы не слышат друг друга.

```python
import random
from dataclasses import dataclass, field

@dataclass
class Node:
    id: int
    peers: list[int]
    # эти три поля настоящий узел пишет на диск ДО ответа на сообщение
    term: int = 0
    voted_for: int | None = None
    log: list[tuple[int, str]] = field(default_factory=list)      # (срок, команда)
    # остальное живёт в памяти
    role: str = "follower"
    commit: int = 0                                               # сколько записей зафиксировано
    votes: set[int] = field(default_factory=set)
    next: dict[int, int] = field(default_factory=dict)
    match: dict[int, int] = field(default_factory=dict)
    deadline: int = 0

    def majority(self) -> int:
        return (len(self.peers) + 1) // 2 + 1

    def last(self) -> tuple[int, int]:
        return (self.log[-1][0] if self.log else 0, len(self.log))

class Cluster:
    def __init__(self, size: int, seed: int):
        self.random = random.Random(seed)
        self.nodes = {i: Node(i, [j for j in range(size) if j != i]) for i in range(size)}
        self.now, self.wire, self.groups = 0, [], [set(range(size))]
        self.leaders: dict[int, int] = {}                         # срок → лидер, для проверки
        for node in self.nodes.values():
            self.reset(node)

    def reset(self, node):                                        # случайность разводит кандидатов
        node.deadline = self.now + self.random.randint(15, 30)

    def send(self, source, target, kind, **data):
        delay = self.random.randint(1, 3)
        self.wire.append((self.now + delay, source, target, kind, self.nodes[source].term, data))

    def connected(self, a, b) -> bool:
        return any(a in group and b in group for group in self.groups)

    def step(self):
        self.now += 1
        ready = [m for m in self.wire if m[0] <= self.now]
        self.wire = [m for m in self.wire if m[0] > self.now]
        for _, source, target, kind, term, data in ready:
            if self.connected(source, target):                    # разделённая сеть теряет сообщения
                self.receive(self.nodes[target], source, kind, term, data)
        for node in self.nodes.values():
            if node.role == "leader":
                if self.now % 5 == 0:
                    self.replicate(node)
            elif self.now >= node.deadline:
                self.campaign(node)

    def campaign(self, node):
        node.role, node.term, node.voted_for, node.votes = "candidate", node.term + 1, node.id, {node.id}
        self.reset(node)
        for peer in node.peers:
            self.send(node.id, peer, "vote?", last=node.last())

    def replicate(self, node):
        for peer in node.peers:
            start = node.next[peer]
            previous = node.log[start - 1][0] if start else 0
            self.send(node.id, peer, "append", start=start, previous=previous,
                      entries=node.log[start:], commit=node.commit)

    def receive(self, node, source, kind, term, data):
        if term > node.term:                                      # чужой срок новее — подчиняемся
            node.term, node.voted_for, node.role = term, None, "follower"
        if kind == "vote?":
            grant = (term == node.term and node.voted_for in (None, source)
                     and data["last"] >= node.last())             # журнал кандидата не старее моего
            if grant:
                node.voted_for = source
                self.reset(node)
            self.send(node.id, source, "vote!", grant=grant)
        elif kind == "vote!" and node.role == "candidate" and term == node.term and data["grant"]:
            node.votes.add(source)
            if len(node.votes) >= node.majority():
                node.role = "leader"
                node.next = {peer: len(node.log) for peer in node.peers}
                node.match = {peer: 0 for peer in node.peers}
                assert self.leaders.setdefault(node.term, node.id) == node.id, "два лидера в одном сроке"
                self.replicate(node)
        elif kind == "append":
            if term < node.term:
                self.send(node.id, source, "append!", ok=False, match=0)
                return
            node.role = "follower"
            self.reset(node)
            start, entries = data["start"], data["entries"]
            fits = start <= len(node.log) and (start == 0 or node.log[start - 1][0] == data["previous"])
            if fits:
                for offset, entry in enumerate(entries):
                    index = start + offset
                    if index < len(node.log) and node.log[index][0] != entry[0]:
                        assert index >= node.commit, "нельзя стереть зафиксированное"
                        del node.log[index:]                      # расходящийся хвост отбрасывается
                    if index == len(node.log):
                        node.log.append(entry)
                node.commit = max(node.commit, min(data["commit"], start + len(entries)))
            self.send(node.id, source, "append!", ok=fits, match=start + len(entries) if fits else 0)
        elif kind == "append!" and node.role == "leader" and term == node.term:
            if not data["ok"]:
                node.next[source] = max(0, node.next[source] - 1)
                return
            node.match[source] = max(node.match[source], data["match"])
            node.next[source] = node.match[source]
            for size in range(len(node.log), node.commit, -1):
                copies = 1 + sum(matched >= size for matched in node.match.values())
                if copies >= node.majority() and node.log[size - 1][0] == node.term:
                    node.commit = size                            # только записи своего срока
                    break

    def run(self, ticks):
        for _ in range(ticks):
            self.step()

    def leader(self, among=None):
        found = [n for n in self.nodes.values() if n.role == "leader" and (among is None or n.id in among)]
        return max(found, key=lambda n: n.term, default=None)

    def propose(self, node, command):
        node.log.append((node.term, command))

    def show(self, title):
        print(title)
        for n in self.nodes.values():
            commands = [c for _, c in n.log]
            print(f"  узел {n.id} {n.role:9} срок {n.term}  зафиксировано {commands[:n.commit]}  ждёт {commands[n.commit:]}")
```

### Что происходит при разрыве сети

```python
from raft import Cluster
cluster = Cluster(size=5, seed=7)
cluster.run(100)
old = cluster.leader()
cluster.propose(old, "x=1")
cluster.run(30)
cluster.show("1. Обычная работа")

minority = {old.id, (old.id + 1) % 5}
cluster.groups = [minority, set(range(5)) - minority]             # сеть разделилась: 2 и 3 узла
cluster.propose(old, "x=2 (меньшинство)")
cluster.run(100)
new = cluster.leader(among=cluster.groups[1])
cluster.propose(new, "x=3 (большинство)")
cluster.run(30)
cluster.show("2. Сеть разделена")

cluster.groups = [set(range(5))]
cluster.run(100)
cluster.show("3. Связь восстановлена")
```

```
1. Обычная работа
  узел 0 follower  срок 1  зафиксировано ['x=1']  ждёт []
  узел 1 follower  срок 1  зафиксировано ['x=1']  ждёт []
  узел 2 follower  срок 1  зафиксировано ['x=1']  ждёт []
  узел 3 leader    срок 1  зафиксировано ['x=1']  ждёт []
  узел 4 follower  срок 1  зафиксировано ['x=1']  ждёт []
2. Сеть разделена
  узел 0 follower  срок 2  зафиксировано ['x=1', 'x=3 (большинство)']  ждёт []
  узел 1 leader    срок 2  зафиксировано ['x=1', 'x=3 (большинство)']  ждёт []
  узел 2 follower  срок 2  зафиксировано ['x=1', 'x=3 (большинство)']  ждёт []
  узел 3 leader    срок 1  зафиксировано ['x=1']  ждёт ['x=2 (меньшинство)']
  узел 4 follower  срок 1  зафиксировано ['x=1']  ждёт ['x=2 (меньшинство)']
3. Связь восстановлена
  узел 0 follower  срок 2  зафиксировано ['x=1', 'x=3 (большинство)']  ждёт []
  узел 1 leader    срок 2  зафиксировано ['x=1', 'x=3 (большинство)']  ждёт []
  узел 2 follower  срок 2  зафиксировано ['x=1', 'x=3 (большинство)']  ждёт []
  узел 3 follower  срок 2  зафиксировано ['x=1', 'x=3 (большинство)']  ждёт []
  узел 4 follower  срок 2  зафиксировано ['x=1', 'x=3 (большинство)']  ждёт []
```

Это самая важная картинка файла.

- **В разделённой сети лидеров два**: узел 3 в сроке 1 и узел 1 в сроке 2. Raft не обещает единственного лидера вообще, он обещает единственного **в каждом сроке**.
- Старый лидер принял `x=2`, но **зафиксировать не может**: у него два голоса из пяти. Клиент не получит подтверждения.
- Большинство выбрало нового лидера и работает.
- Связь вернулась, старый лидер увидел больший срок и подчинился. **`x=2` стёрта.** Это не потеря данных: успех никому не обещали.

Отсюда правило для клиента: **нет подтверждения — исход неизвестен**, а не «не записалось». Запись из меньшинства могла бы и сохраниться, если бы связь восстановилась раньше.

### Проверка на случайных сбоях

Один удачный сценарий ничего не доказывает. Поэтому сеть режется случайно, а программа следит за главным свойством: зафиксированное не меняется.

```python
import random
from raft import Cluster
def check(seed):
    cluster, dice = Cluster(5, seed), random.Random(seed)
    committed, number = [], 0
    for _ in range(60):
        nodes = list(range(5))
        dice.shuffle(nodes)
        cut = dice.choice([0, 0, 1, 2])
        cluster.groups = [set(nodes[:cut]), set(nodes[cut:])] if cut else [set(nodes)]
        for node in cluster.nodes.values():
            if node.role == "leader":
                cluster.propose(node, f"c{number}")
                number += 1
        cluster.run(dice.randint(5, 40))
        for node in cluster.nodes.values():                       # зафиксированное никогда не меняется
            prefix = node.log[:node.commit]
            shared = min(len(prefix), len(committed))
            assert prefix[:shared] == committed[:shared], seed
            if len(prefix) > len(committed):
                committed = prefix
    return len(committed), number

results = [check(seed) for seed in range(300)]
print("прогонов:", len(results), " предложено:", sum(n for _, n in results), " зафиксировано:", sum(c for c, _ in results))
```

```
прогонов: 300  предложено: 18186  зафиксировано: 15705
```

Внутри Raft стоят ещё две проверки (`assert`): два лидера в одном сроке и стирание зафиксированного. Ни одна не сработала. Чтобы убедиться, что проверка вообще что-то ловит, алгоритм был испорчен двумя способами: голосовать за кандидата, не сравнивая журналы, и считать запись зафиксированной при двух копиях из пяти. Оба раза программа остановилась с ошибкой «нельзя стереть зафиксированное». Для настоящих систем тот же подход использует **Jepsen**, а сам алгоритм проверяют на модели в **TLA+**.

### Чего нет в этой реализации

- **Запись на диск.** Срок, голос и журнал сохраняются с `fsync` **до** ответа. Узел, забывший свой голос после перезапуска, проголосует дважды.
- **Снимки (snapshot).** Журнал не может расти вечно: состояние сохраняют целиком, а старые записи удаляют.
- **Смена состава.** Нельзя просто добавить два узла: на миг возникнут два разных большинства. Добавляют по одному.
- **Предварительное голосование**, чтобы узел с плохой сетью не свергал лидера, раз за разом увеличивая срок.

---

## 5. Чтение тоже требует согласия

Лидер отвечает на чтение из своей памяти. Но он мог быть смещён секунду назад и ещё не знать об этом. Клиент получит устаревшее значение.

| Способ | Цена |
|---|---|
| провести чтение через журнал | как запись |
| перед ответом подтвердить лидерство у большинства | один обмен |
| **аренда (lease)**: большинство обещало не выбирать другого N секунд | почти бесплатно, но верим в ход часов |
| читать с последователя | быстро, но данные могут отставать |

**Линеаризуемость** — самая строгая гарантия для одного объекта: система ведёт себя так, будто копия одна, а каждая операция происходит мгновенно. Её не нужно путать с **сериализуемостью** транзакций: первая про реальное время и один объект, вторая — про то, что результат нескольких транзакций равен какому-то последовательному порядку. Обе вместе называются строгой сериализуемостью.

Часто достаточно более слабых гарантий: **читать свои записи** (после сохранения я вижу своё) и **монотонное чтение** (данные не откатываются назад при обновлении страницы). Их даёт привязка пользователя к одной реплике или передача номера последней увиденной версии.

---

## 6. Распределённая блокировка и её обман

Сервис взял блокировку на 10 секунд и начал писать файл. Процесс замер на 15 секунд: сборка мусора, перегрузка, пауза виртуальной машины. Блокировка истекла, её взял другой. Первый проснулся и продолжил писать, **не зная, что уже не владеет ею**.

```
A: взял ──────── замер ─────────────────────► пишет  ✗
B:                       взял ──► пишет ✓
```

Никакой таймаут этого не исправит: пауза возможна между проверкой и записью. Помогает **ограждающий номер (fencing token)**. С каждой выдачей блокировки он растёт, а хранилище отвергает запись с меньшим:

```sql
UPDATE files SET body = :body, fence = :token WHERE id = :id AND fence <= :token;
```

Так последнее слово остаётся за тем, кто хранит данные. В Kafka ту же роль играет эпоха производителя, в Raft — срок.

Практический вывод: блокировка в Redis годится, чтобы **не делать работу дважды зря**. Если от неё зависит **правильность**, нужны номер и проверка в хранилище.

---

## 7. CRDT: согласие без переговоров

Консенсус требует большинства и связи. А если правки делают на телефоне в самолёте? **CRDT (Conflict-free Replicated Data Type)** — структура, копии которой можно менять независимо, а при встрече **слить** с одинаковым результатом.

Условие: слияние не зависит от порядка, от группировки и **от повторов**. Тогда неважно, как и сколько раз дошли сообщения.

```python
import itertools, random, uuid

class Counter:                                             # PN-счётчик
    def __init__(self, node):
        self.node, self.plus, self.minus = node, {}, {}

    def add(self, amount):
        side = self.plus if amount > 0 else self.minus
        side[self.node] = side.get(self.node, 0) + abs(amount)

    def merge(self, other):
        for mine, theirs in ((self.plus, other.plus), (self.minus, other.minus)):
            for node, count in theirs.items():
                mine[node] = max(mine.get(node, 0), count)     # максимум, а не сумма: повтор безопасен

    def value(self):
        return sum(self.plus.values()) - sum(self.minus.values())

class Cart:                                                # OR-Set: множество с наблюдаемым удалением
    def __init__(self):
        self.added, self.removed = set(), set()

    def add(self, item):
        self.added.add((item, uuid.uuid4().hex))               # каждое добавление уникально

    def remove(self, item):
        self.removed |= {pair for pair in self.added if pair[0] == item}   # только то, что видели

    def merge(self, other):
        self.added |= other.added
        self.removed |= other.removed

    def items(self):
        return sorted({item for item, _ in self.added - self.removed})

phone, laptop = Counter("phone"), Counter("laptop")
phone.add(5); laptop.add(3); laptop.add(-1)
phone.merge(laptop); laptop.merge(phone); laptop.merge(phone)
print("счётчик:", phone.value(), laptop.value())

phone, laptop = Cart(), Cart()
phone.add("чай"); laptop.merge(phone)
laptop.remove("чай")                                       # ноутбук без сети удалил
phone.add("чай")                                           # телефон без сети добавил ещё раз
phone.merge(laptop); laptop.merge(phone)
print("корзина:", phone.items(), laptop.items())

class Text:                                                # последовательность с уникальными местами (RGA)
    def __init__(self, node):
        self.node, self.clock, self.nodes, self.deleted = node, 0, {}, set()

    def order(self):
        children = {}
        for identity, (parent, _) in self.nodes.items():
            children.setdefault(parent, []).append(identity)
        result, stack = [], [None]
        while stack:
            current = stack.pop()
            if current is not None:
                result.append(current)
            stack.extend(sorted(children.get(current, [])))    # новые вставки оказываются левее
        return result

    def visible(self):
        return [identity for identity in self.order() if identity not in self.deleted]

    def insert(self, position, text):
        parent = self.visible()[position - 1] if position else None
        for character in text:
            self.clock += 1
            identity = (self.clock, self.node)                 # часы Лампорта + имя узла
            self.nodes[identity] = (parent, character)
            parent = identity

    def delete(self, position, count):
        self.deleted |= set(self.visible()[position:position + count])

    def merge(self, other):
        self.nodes |= other.nodes
        self.deleted |= other.deleted
        self.clock = max(self.clock, other.clock)

    def __str__(self):
        return "".join(self.nodes[identity][1] for identity in self.visible())

a, b = Text("a"), Text("b")
a.insert(0, "код работает"); b.merge(a)
a.insert(4, "не ")                                         # одновременно, без связи
b.delete(0, 3); b.insert(0, "тест")
a.merge(b); b.merge(a)
print("текст:  ", str(a), "|", str(b), "|", str(a) == str(b))

def convergent(seed):                                      # любой порядок и повторы дают один результат
    dice, replicas = random.Random(seed), [Text(name) for name in "abc"]
    for _ in range(30):
        replica = dice.choice(replicas)
        size = len(str(replica))
        if size and dice.random() < 0.3:
            replica.delete(dice.randrange(size), 1)
        else:
            replica.insert(dice.randint(0, size), dice.choice("абвг"))
        if dice.random() < 0.4:
            replica.merge(dice.choice(replicas))
    pairs = list(itertools.permutations(replicas, 2)) * 2
    dice.shuffle(pairs)
    for left, right in pairs:
        left.merge(right)
    for left, right in itertools.permutations(replicas, 2):
        left.merge(right)
    return len({str(replica) for replica in replicas}) == 1

print("сошлись:", all(convergent(seed) for seed in range(300)))
```

```
счётчик: 7 7
корзина: ['чай'] ['чай']
текст:   тест не работает | тест не работает | True
сошлись: True
```

**Счётчик.** Каждый узел ведёт только свою строку, поэтому при слиянии берётся максимум, а не сумма: повторная доставка ничего не портит. Вычитание — отдельный счётчик.

**Корзина.** Ноутбук удалил чай, а телефон одновременно добавил ещё раз. Удаление касается только **тех добавлений, которые ноутбук видел**, поэтому новое сохранилось. Это не «правильный» ответ, а **выбранный**: добавление побеждает. Бывает и наоборот.

**Текст.** Позиция «пятый символ» бессмысленна, если соседи вставляют своё. Поэтому у каждой буквы постоянный идентификатор и ссылка на ту, после которой её поставили. Так работают Yjs и Automerge, на которых строят совместные редакторы.

Проверка: 300 случайных историй с правками, частичными слияниями и повторами. Копии сошлись всегда.

### Чем платим

- **Удалённое не исчезает.** Нужны отметки, а очистить их можно, только убедившись, что все копии их видели.
- **Сходимость — не правильность.** Правило «на складе не меньше нуля» CRDT не удержит: две копии независимо продадут последний товар. Для таких ограничений нужен консенсус.
- **Смысл может потеряться.** Текст сойдётся, но предложение, которое правили двое, окажется нелепым.

Более простой соперник — **LWW** (last write wins): победила запись с большим временем. Он тоже сходится, но **молча выбрасывает** проигравшую правку, а при неверных часах — ещё и более новую.

---

## 8. Что где используется

| Задача | Подход | Примеры |
|---|---|---|
| выборы лидера, настройки, блокировки | консенсус | etcd, ZooKeeper, Consul |
| журнал событий | лидер на раздел + ISR | [[kafka]] |
| одна главная база | репликация журнала + внешний арбитр | PostgreSQL + Patroni |
| строгая база на многих узлах | Raft на каждый диапазон ключей | CockroachDB, YugabyteDB, TiDB |
| доступность важнее | кворумы без лидера | Cassandra, ScyllaDB |
| работа без сети, совместные правки | CRDT | Automerge, Yjs, Redis Active-Active |

**Консенсус дорог**, поэтому им управляют немногим. Через etcd проходят не запросы пользователей, а ответ на вопрос «кто главный». Обычные данные идут мимо.

**Каждая запись стоит обмена с большинством.** В одном дата-центре это доли миллисекунды, между континентами — сотня. Поэтому глобально распределённая база медленно пишет, и это не исправить оптимизацией.

**Свой Raft в рабочую систему не пишут.** Берут etcd или базу. Понимание нужно, чтобы читать их поведение: почему кластер из двух узлов хуже одного, почему после потери большинства он отказывается работать и почему это правильно.

---

## Практические задания

1. Сломать в `raft.py` проверку `data["last"] >= node.last()` и запустить `raft_check.py`. Найти в выводе, какое свойство нарушено, и объяснить последовательность событий.
2. Убрать условие «только записи своего срока». Прочитать раздел 5.4.2 статьи о Raft и построить сценарий, где это приводит к потере.
3. Добавить падение узла с потерей всего, кроме `term`, `voted_for` и `log`. Затем «забыть» и `voted_for`.
4. Поднять etcd из трёх узлов в Docker, остановить два, попробовать записать и прочитать с `--consistency=s`.
5. Реализовать блокировку в Redis, усыпить владельца через `SIGSTOP` дольше срока и показать порчу данных. Исправить ограждающим номером.
6. Написать LWW-регистр и CRDT-множество для списка покупок. Найти сценарий, где LWW теряет товар.
7. Сделать страницу с Yjs: два браузера, правки без сети, слияние.

## Вопросы для самопроверки

1. Почему нельзя отличить упавший узел от медленного?
2. Чем часы Лампорта слабее векторных?
3. Почему четыре узла не надёжнее трёх?
4. Могут ли в Raft одновременно существовать два лидера? Чем это грозит?
5. Почему запись, принятая лидером, может исчезнуть и почему это не ошибка?
6. Почему чтение с лидера может быть устаревшим?
7. От чего не спасает блокировка с таймаутом?
8. Почему счётчик CRDT сливают через максимум, а не через сумму?
9. Какое ограничение CRDT удержать не может?

## Что читать дальше

- [In Search of an Understandable Consensus Algorithm](https://raft.github.io/raft.pdf) — статья о Raft, читается легко; [визуализация](https://thesecretlivesofdata.com/raft/).
- «Designing Data-Intensive Applications» (Клеппман), главы о репликации и консенсусе.
- [How to do distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html) — подробно об ограждающих номерах.
- [Отчёты Jepsen](https://jepsen.io/analyses) — как настоящие базы нарушают обещания.
- [crdt.tech](https://crdt.tech/) — статьи и реализации.
- **Дальше:** [[chaos-dr]] — как проверять отказоустойчивость на своей системе.
