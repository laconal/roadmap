# Rust для Python-разработчика: владение памятью и быстрые расширения

Когда профиль показывает, что время уходит в самом Python, обычно переписывают небольшой горячий кусок. Последние годы его пишут на Rust: так устроены Pydantic, Ruff, uv, Polars, `cryptography`, tiktoken. Rust даёт скорость C без его главной беды — ошибок с памятью. Плата одна: придётся понять **владение**. Остальное похоже на то, что вы уже знаете.

Как работает компилятор, описано в [[compilers]], почему расположение данных важнее числа операций — в [[cpu]], сравнение Python и Go — в [[09-language-features]]. Весь код собран `rustc` 1.100 и проверен с Python 3.13, сообщения компилятора настоящие.

---

## 1. Какую задачу решает Rust

Кто освобождает память? До Rust ответов было два:

- **Программист** (C, C++): быстро, но забыл освободить — утечка, освободил дважды — уязвимость. По данным Microsoft и Google, около 70% серьёзных уязвимостей в их коде на C и C++ — ошибки с памятью.
- **Сборщик мусора или счётчик ссылок** (Python, Go, Java): безопасно, но нужны время и память во время работы.

Rust выбрал третье: **компилятор доказывает**, что память используется правильно, и сам вставляет освобождение в нужное место. Во время работы проверять нечего. Тем же способом он исключает гонки данных между потоками.

---

## 2. Знакомый код на незнакомом языке

```rust
use std::collections::HashMap;

#[derive(Debug, Clone, PartialEq)]
enum Payment {
    Pending,
    Captured { amount: u64 },
    Failed(String),
}

fn parse(line: &str) -> Result<(u32, Payment), String> {
    let mut parts = line.splitn(3, ' ');
    let id = parts.next().ok_or("пустая строка")?;
    let id: u32 = id.parse().map_err(|error| format!("номер {id:?}: {error}"))?;
    match (parts.next(), parts.next()) {
        (Some("pending"), None) => Ok((id, Payment::Pending)),
        (Some("captured"), Some(amount)) => {
            let amount = amount.parse().map_err(|error| format!("сумма: {error}"))?;
            Ok((id, Payment::Captured { amount }))
        }
        (Some("failed"), Some(reason)) => Ok((id, Payment::Failed(reason.to_string()))),
        other => Err(format!("непонятный статус: {other:?}")),
    }
}

fn longest<'a>(a: &'a str, b: &'a str) -> &'a str {
    if a.chars().count() >= b.chars().count() { a } else { b }
}

fn main() {
    let input = ["1 captured 500", "2 failed нет средств", "x pending", "3 captured много", "4 captured 250"];
    let mut payments: HashMap<u32, Payment> = HashMap::new();
    for line in input {
        match parse(line) {
            Ok((id, payment)) => { payments.insert(id, payment); }
            Err(problem) => println!("пропущено {line:?}: {problem}"),
        }
    }
    let total: u64 = payments
        .values()
        .filter_map(|payment| match payment {
            Payment::Captured { amount } => Some(*amount),
            _ => None,
        })
        .sum();
    println!("платежей {}, сумма {total}", payments.len());
    println!("{}", longest("короткая", "строка подлиннее"));
}
```

```
пропущено "x pending": номер "x": invalid digit found in string
пропущено "3 captured много": сумма: invalid digit found in string
платежей 3, сумма 750
строка подлиннее
```

| Rust | Python |
|---|---|
| `let x = 5;` — неизменяемая | переменная всегда изменяема |
| `let mut x = 5;` | обычная переменная |
| `struct` | `@dataclass` |
| `enum` с данными | `Union` из нескольких dataclass |
| `match` | `match`, но **компилятор требует разобрать все варианты** |
| `Result<T, E>` | исключение |
| `Option<T>` | `T \| None` |
| `trait` | `Protocol` |
| `Vec<T>`, `HashMap<K, V>` | `list`, `dict` |
| `String` и `&str` | `str` |

Три отличия, которые быстро начинаешь ценить:

- **Ошибка — это значение.** `parse` возвращает `Result`, и не заметить этого нельзя. Знак `?` — «если ошибка, верни её наверх». Не бывает функции, которая неожиданно бросила исключение из глубины.
- **`null` нет.** Где значения может не быть, стоит `Option`, и достать его можно только проверив.
- **Невозможные состояния не выразить.** У `Pending` нет суммы, а у `Captured` она есть всегда. На Python это держится на внимательности.

Для непоправимого есть `panic!`: программа останавливает поток. `unwrap()` превращает ошибку в панику, поэтому в рабочем коде он означает «здесь точно не может быть ошибки».

---

## 3. Владение

Три правила:

1. У каждого значения один **владелец**.
2. Владелец вышел из области видимости — значение освобождено.
3. Владение можно **передать**, и тогда старая переменная недействительна.

```rust
fn main() {
    let order = String::from("заказ 42");
    let archive = order;              // владение перешло
    println!("{order} {archive}");
}
```

```
error[E0382]: borrow of moved value: `order`
 --> e1.rs:4:16
  |
2 |     let order = String::from("заказ 42");
  |         ----- move occurs because `order` has type `String`, which does not implement the `Copy` trait
3 |     let archive = order;              // владение перешло
  |                   ----- value moved here
4 |     println!("{order} {archive}");
  |                ^^^^^ value borrowed here after move
  |
help: consider cloning the value if the performance cost is acceptable
  |
3 |     let archive = order.clone();              // владение перешло
```

В Python вторая переменная просто указала бы на тот же объект. Здесь строка **переехала**. Будь у неё два владельца, память освободили бы дважды. Компилятор подсказывает и выход: `clone()`, явная копия.

Числа и другие простые типы копируются сами: они реализуют `Copy`.

Правило работает для любых ресурсов: файл, соединение, блокировка закрываются, когда уходит владелец. Это `with` из Python, который **нельзя забыть написать**.

---

## 4. Заимствование

Передавать владение каждой функции неудобно, поэтому значение можно **одолжить**:

- `&T` — читать. Таких ссылок сколько угодно.
- `&mut T` — менять. Такая ссылка **одна**, и других в это время нет.

**Либо много читателей, либо один писатель.** Это правило блокировки чтения-записи, но проверяется оно при компиляции.

```rust
fn main() {
    let mut items = vec![1, 2, 3];
    for item in &items {
        if *item == 2 {
            items.push(4);            // меняем то, по чему идём
        }
    }
}
```

```
error[E0502]: cannot borrow `items` as mutable because it is also borrowed as immutable
 --> e2.rs:5:13
  |
3 |       for item in &items {
  |       -           ------
  |       |           |
  |       |           immutable borrow occurs here
  |  _____|           immutable borrow later used here
  | |
4 | |         if *item == 2 {
5 | |             items.push(4);            // меняем то, по чему идём
  | |             ^^^^^^^^^^^^^ mutable borrow occurs here
6 | |         }
7 | |     }
  | |_____- this for loop borrows `items` immutably, preventing mutation within its body
```

Знакомая ошибка: менять список, по которому идёшь. Python промолчит и пропустит элементы, C++ прочитает освобождённую память (`push` мог перенести массив), Rust **не соберётся**.

Как обычно решают: сначала собрать изменения, потом применить.

### Время жизни

Ссылка не должна пережить то, на что указывает. Обычно компилятор справляется сам. Помощь нужна, когда функция возвращает ссылку и неясно, на какой из аргументов:

```rust
fn longest<'a>(a: &'a str, b: &'a str) -> &'a str
```

`'a` читается так: «результат живёт не дольше, чем оба аргумента». Это описание связи, а не команда: на время жизни оно не влияет.

**Совет новичку:** пока учитесь, храните в структурах владеющие типы (`String`, а не `&str`) и не бойтесь `clone()`. Лишнее копирование почти всегда незаметно, а борьба с временами жизни отнимает вечер.

---

## 5. Когда одного владельца мало

| Тип | Что даёт | Аналог |
|---|---|---|
| `Box<T>` | значение в куче, один владелец | |
| `Rc<T>` | несколько владельцев, счётчик ссылок, один поток | обычный объект Python |
| `Arc<T>` | то же для нескольких потоков | |
| `RefCell<T>` | проверка заимствования **при выполнении** | |
| `Mutex<T>` | доступ по одному | `Lock`, но с данными внутри |

`Mutex` устроен лучше привычного: **данные лежат внутри него**, и получить их, не взяв блокировку, невозможно. В Python связь «эта блокировка защищает этот список» живёт в комментарии.

```rust
use std::sync::{mpsc, Arc, Mutex};
use std::thread;

fn main() {
    let total = Arc::new(Mutex::new(0u64));
    let workers: Vec<_> = (0..4)
        .map(|_| {
            let total = Arc::clone(&total);
            thread::spawn(move || {
                for _ in 0..100_000 {
                    *total.lock().unwrap() += 1;
                }
            })
        })
        .collect();
    for worker in workers {
        worker.join().unwrap();
    }
    println!("счётчик: {}", *total.lock().unwrap());

    let (sender, receiver) = mpsc::channel();
    for id in 0..3 {
        let sender = sender.clone();
        thread::spawn(move || sender.send(id * 10).unwrap());
    }
    drop(sender);
    let mut results: Vec<i32> = receiver.iter().collect();
    results.sort();
    println!("из канала: {results:?}");
}
```

```
счётчик: 400000
из канала: [0, 10, 20]
```

А если ошибиться и взять `Rc` вместо `Arc`?

```rust
use std::rc::Rc;
use std::thread;

fn main() {
    let shared = Rc::new(5);
    thread::spawn(move || println!("{shared}"));
}
```

```
error[E0277]: `Rc<i32>` cannot be sent between threads safely
 --> e3.rs:6:19
  |
6 |     thread::spawn(move || println!("{shared}"));
  |     ------------- -------^^^^^^^^^^^^^^^^^^^^^
  |     |             |
  |     |             `Rc<i32>` cannot be sent between threads safely
  |     |             within this `{closure@e3.rs:6:19: 6:26}`
  |     required by a bound introduced by this call
  |
  = help: within `{closure@e3.rs:6:19: 6:26}`, the trait `Send` is not implemented for `Rc<i32>`
note: required because `shared` is used within this closure
```

Счётчик в `Rc` не атомарный, и два потока испортили бы его. Именно от этого CPython защищает GIL (см. [[python]]). Rust помечает типы свойствами **`Send`** и **`Sync`** и просто не пропускает небезопасную программу. Отсюда выражение «бесстрашная конкурентность».

Чего Rust **не** обещает: взаимные блокировки, логические гонки и утечки памяти по-прежнему возможны.

---

## 6. Расширение для Python

Задача: по слову найти самое похожее из двадцати тысяч (расстояние Левенштейна: сколько букв надо поправить). На Python это двойной цикл — худший случай для интерпретатора.

```toml
[package]
name = "fastwords"
version = "0.1.0"
edition = "2021"

[lib]
name = "fastwords"
crate-type = ["cdylib"]

[dependencies]
pyo3 = { version = "0.27", features = ["extension-module"] }

[profile.release]
lto = true
```

```rust
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// Расстояние Левенштейна: сколько правок отделяет одну строку от другой.
fn distance(a: &[char], b: &[char]) -> usize {
    let mut row: Vec<usize> = (0..=b.len()).collect();
    for (i, x) in a.iter().enumerate() {
        let mut diagonal = row[0];
        row[0] = i + 1;
        for (j, y) in b.iter().enumerate() {
            let previous = row[j + 1];
            row[j + 1] = (diagonal + usize::from(x != y)).min(previous + 1).min(row[j] + 1);
            diagonal = previous;
        }
    }
    row[b.len()]
}

#[pyfunction]
fn closest(py: Python<'_>, word: &str, candidates: Vec<String>) -> PyResult<(String, usize)> {
    let word: Vec<char> = word.chars().collect();
    py.detach(|| {                                   // GIL отпущен: другие потоки Python работают
        candidates
            .into_iter()
            .map(|candidate| {
                let letters: Vec<char> = candidate.chars().collect();
                let edits = distance(&word, &letters);
                (candidate, edits)
            })
            .min_by_key(|(_, edits)| *edits)
    })
    .ok_or_else(|| PyValueError::new_err("список кандидатов пуст"))
}

#[pymodule]
fn fastwords(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(closest, module)?)
}
```

Библиотека **PyO3** превращает функции Rust в функции Python: `Vec<String>` получается из списка строк, `PyResult` — из исключения.

```bash
pip install maturin
maturin develop --release        # собрать и поставить в текущее окружение
```

Сравнение с той же функцией на Python:

```
Python 453 мс, Rust 8.0 мс, быстрее в 57 раз
четыре вызова подряд 0.55 с, в четырёх потоках 0.26 с
ошибка: список кандидатов пуст
```

**В 57 раз быстрее** при том же алгоритме. Ключ `--release` обязателен: отладочная сборка медленнее в десятки раз, и это самая частая причина разочарования.

### Почему четыре потока дали только два раза

`py.detach` отпускает GIL на время расчёта (в старых версиях PyO3 метод назывался `allow_threads`), и вычисления идут параллельно. Но **превращение списка Python в `Vec<String>` требует GIL**: 400 тысяч строк копируются по очереди. Это закон Амдала из [[cpu#4. Много ядер, одна память|cpu]] в чистом виде.

Отсюда правила границы между языками:

- **Переходов мало, работы много.** Вызвать функцию миллион раз ради сложения — медленнее, чем на Python.
- **Передавать данные без копирования:** `&str`, `&[u8]`, массивы NumPy через `numpy`, таблицы через Arrow.
- **Хранить данные на стороне Rust.** Сделать класс `Index`, загрузить слова один раз и вызывать `index.closest(word)`.

### Выпуск

`maturin build --release` создаёт колесо. Для PyPI колёса собирают под Linux (manylinux и musllinux), macOS и Windows, обычно в GitHub Actions. С признаком `abi3` одно колесо подходит всем версиям Python, начиная с выбранной.

---

## 7. Rust на сервере

```rust
use axum::{extract::Path, routing::get, Json, Router};
use serde::Serialize;

#[derive(Serialize)]
struct Order { id: u32, status: &'static str }

async fn order(Path(id): Path<u32>) -> Json<Order> {
    Json(Order { id, status: "в пути" })
}

#[tokio::main]
async fn main() {
    let app = Router::new().route("/orders/{id}", get(order));
    let listener = tokio::net::TcpListener::bind("127.0.0.1:8000").await.unwrap();
    axum::serve(listener, app).await.unwrap();
}
```

(Пример для знакомства, локально не собирался.) **Axum** похож на FastAPI: типы параметров определяют разбор запроса. **Tokio** — цикл событий, но на всех ядрах. **serde** — сериализация, **sqlx** проверяет SQL-запросы по настоящей базе **при компиляции**.

`async` в Rust ленив, как в Python: без `.await` ничего не выполнится. Но цикла событий в стандартной библиотеке нет, его выбирают.

### Стоит ли

| Ситуация | Разумный выбор |
|---|---|
| сервис ждёт базу и сеть | Python: Rust ничего не ускорит |
| небольшой горячий участок | **расширение на Rust** |
| утилита командной строки | Rust или Go |
| нагруженный сетевой сервис | чаще Go: проще и достаточно быстр |
| предсказуемая задержка без пауз, встроенные системы, разбор чужих данных | Rust |

Честная цена: учиться месяцы, а не недели, сборка медленная, разработчиков меньше. Поэтому переписывают **по профилю**, а не по вере.

---

## 8. Инструменты

```bash
cargo new demo          # проект
cargo run               # собрать и запустить
cargo test              # тесты, в том числе примеры из документации
cargo clippy            # линтер, хороший учитель
cargo fmt               # форматирование
cargo add serde         # зависимость
rustc --explain E0382   # подробный разбор ошибки
```

**`unsafe`** — блок, в котором проверки ослаблены: вызов C, работа с устройством. Он не выключает всё, а говорит: «здесь за правильность отвечаю я». Библиотеки прячут его за безопасной границей. В обычном коде он не нужен.

---

## Практические задания

1. Переписать `parse` так, чтобы ошибкой был собственный `enum`, а не строка. Затем подключить `thiserror`.
2. Взять три ошибки из разделов 3–5 и исправить каждую двумя способами.
3. Переделать `fastwords` в класс `Index`, который хранит слова. Измерить ускорение четырёх потоков снова.
4. Сравнить `fastwords` с `rapidfuzz` и объяснить разницу.
5. Написать разбор access-лога Nginx на Python и на Rust, сравнить на файле в гигабайт.
6. Собрать колесо в GitHub Actions для трёх систем.
7. Переписать лексер из [[compilers]] на Rust с `enum Token`.

## Вопросы для самопроверки

1. Кто и когда освобождает память в Rust?
2. Почему после `let archive = order;` нельзя использовать `order`?
3. Какое правило запрещает менять список во время обхода?
4. Чем `Mutex` в Rust лучше отдельной блокировки?
5. Почему `Rc` нельзя передать в поток?
6. Почему четыре потока ускорили расчёт только вдвое?
7. Когда расширение на Rust окажется медленнее чистого Python?
8. От каких ошибок Rust не защищает?

## Что читать дальше

- [The Rust Programming Language](https://doc.rust-lang.org/book/) — официальная книга, есть [русский перевод](https://doc.rust-lang.ru/book/).
- [Rustlings](https://rustlings.rust-lang.org/) — маленькие упражнения, [Rust by Example](https://doc.rust-lang.org/rust-by-example/).
- [Руководство PyO3](https://pyo3.rs/), [maturin](https://www.maturin.rs/).
- «Programming Rust» (Блэнди, Орендорф, Тиндалл) — глубже и для опытных.
- **Дальше:** [[os-from-scratch]] — где без контроля над памятью не обойтись.
