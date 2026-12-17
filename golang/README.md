# Go (Golang): подробный туториал

Серия файлов по языку Go: от синтаксиса до устройства рантайма. Материал рассчитан на разработчика, который уже пишет на другом языке (например, на Python — в сравнениях это учтено) и хочет не просто писать код на Go, а понимать, **как и почему** он работает. Специальные термины при первом использовании поясняются в скобках.

Все примеры, начинающиеся с `package main`, — полноценные программы (проверены компиляцией на Go 1.27). Фрагменты без `package` — иллюстрации.

## Содержание

| № | Файл | О чём |
|---|---|---|
| 1 | [01-syntax.md](01-syntax.md) | Пакеты, переменные, типы, константы и `iota`, строки/руны, `if`/`for`/`switch`, массивы, слайсы, map, указатели |
| 2 | [02-functions.md](02-functions.md) | Функции, несколько результатов, variadic, замыкания, `defer`, `panic`/`recover`, `init`, паттерны (functional options, middleware) |
| 3 | [03-structs-interfaces.md](03-structs-interfaces.md) | Структуры, методы, method sets, встраивание, интерфейсы, type assertion/switch, ловушка nil-интерфейса, «ООП» в Go |
| 4 | [04-errors.md](04-errors.md) | `error`, `%w`, `errors.Is/As/Join`, sentinel- и собственные ошибки, `error` vs `panic` |
| 5 | [05-generics.md](05-generics.md) | Дженерики, ограничения, `~`, реализация (GC shape stenciling), `slices`/`maps`/`cmp`, итераторы `range-over-func` |
| 6 | [06-concurrency.md](06-concurrency.md) | Горутины, каналы, `select`, `sync`, `atomic`, `context`, `errgroup`, паттерны, гонки/дедлоки/утечки, модель памяти |
| 7 | [07-concurrency-vs-async.md](07-concurrency-vs-async.md) | Горутины против `async/await` (Python, Node.js, Rust, Java), раскраска функций, stackful/stackless, netpoller, CPU-bound, отмена |
| 8 | [08-runtime-internals.md](08-runtime-internals.md) | Компиляция, планировщик G-M-P, стеки, escape analysis, аллокатор, GC, внутренности slice/map/interface/chan/defer |
| 9 | [09-language-features.md](09-language-features.md) | Философия, чего в Go нет, модули и MVS, структура проекта, сравнение с другими языками, идиомы, история версий |
| 10 | [10-tooling-stdlib.md](10-tooling-stdlib.md) | Команда `go`, тесты/бенчмарки/fuzzing, `io`, `time`, `json`, `slog`, `database/sql`, HTTP, pprof, Docker |
| 11 | [11-pitfalls-interview.md](11-pitfalls-interview.md) | 20 ловушек, вопросы и ответы для собеседований, задачи, план обучения |

## Как читать

- **Быстрый старт**: 01 → 02 → 03 → 04 → 06 → 10.
- **Для Python-разработчика**: обратите внимание на таблицы сравнения в [09](09-language-features.md#98-сравнение-go-с-другими-языками) и [07](07-concurrency-vs-async.md).
- **Для подготовки к собеседованию**: 03 (интерфейсы), 06 (конкурентность), 08 (рантайм), 11 (ловушки и вопросы).
- **«Как это работает»**: 07 и 08.

## Как запускать примеры

```bash
mkdir demo && cd demo
go mod init demo
# сохраните пример как main.go
go run .
go run -race .      # с детектором гонок
```

Установка Go: https://go.dev/dl/ (проверка: `go version`). Интерактивный тур: https://go.dev/tour/.
