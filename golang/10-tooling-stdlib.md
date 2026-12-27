# 10. Инструменты, тестирование и стандартная библиотека

Практический файл: как пользоваться тулчейном Go, писать тесты и бенчмарки, использовать главные пакеты стандартной библиотеки и собирать небольшой сервис.

Одно из неочевидных удобств Go — всё нужное приходит вместе с языком. В Python проект начинается с выбора: чем ставить пакеты, чем форматировать, чем проверять, чем запускать тесты. Здесь на все вопросы один ответ, команда `go`. Поэтому чужой проект собирается и проверяется теми же двумя командами, что и свой.

---

## 10.1 Команда `go`

| Команда | Назначение |
|---|---|
| `go run .` / `go run main.go` | собрать и запустить |
| `go build` | собрать бинарник (`-o имя`, `-race`, `-ldflags`, `-tags`, `-trimpath`) |
| `go install pkg@version` | собрать и положить в `$GOBIN` (`$GOPATH/bin`) |
| `go test ./...` | тесты (`-v`, `-run`, `-race`, `-cover`, `-count`, `-bench`, `-fuzz`, `-short`, `-timeout`) |
| `go vet ./...` | статический анализ типичных ошибок |
| `go fmt ./...` / `gofmt -w .` | форматирование |
| `go mod tidy` | синхронизация зависимостей |
| `go get` | добавить/обновить зависимость |
| `go doc fmt.Printf` | документация в терминале |
| `go generate ./...` | запуск `//go:generate` |
| `go list -m -u all` | какие зависимости можно обновить |
| `go env` | переменные окружения Go |
| `go tool pprof/trace/cover/objdump/nm` | инструменты |
| `go fix` | автоматическая миграция устаревших API |
| `go work` | workspace |
| `govulncheck ./...` | проверка уязвимостей зависимостей |

Полезные переменные: `GOOS`, `GOARCH`, `CGO_ENABLED`, `GOFLAGS`, `GOPROXY`, `GOPRIVATE`, `GOMAXPROCS`, `GOGC`, `GOMEMLIMIT`.

Первые две стоит попробовать сразу. `GOOS=windows GOARCH=amd64 go build` на вашем ноутбуке с Linux соберёт программу для Windows. Ни второй машины, ни эмулятора не нужно: компилятор умеет все платформы.

### Линтеры

- `go vet` — встроенный, обязателен (copylocks, printf, shadow-подобные проверки, неверные теги).
- `staticcheck` — сильный анализатор.
- `golangci-lint` — агрегатор десятков линтеров (`errcheck`, `gosec`, `revive`, `gocritic`, `ineffassign`, `unused`...). Запускайте в CI.

Зачем столько анализаторов, если компилятор и так строгий? Компилятор проверяет, что код **имеет смысл**, а они — что он похож на то, что вы **хотели**. `fmt.Printf("%d", "строка")` скомпилируется, `go vet` возразит. Начинать разумно с `go vet` и `staticcheck`: остальные линтеры включают по одному, иначе сотня замечаний в первый день отобьёт желание читать хоть одно.

---

## 10.2 Тесты

```go
// calc.go
package calc

func Div(a, b int) (int, error) { /* ... */ return 0, nil }

// calc_test.go
package calc

import (
	"errors"
	"testing"
)

func TestDiv(t *testing.T) {
	t.Parallel()                          // параллельно с другими тестами
	got, err := Div(6, 3)
	if err != nil {
		t.Fatalf("неожиданная ошибка: %v", err)  // Fatal — прекратить тест; Error — продолжить
	}
	if got != 2 {
		t.Errorf("got %d, want 2", got)
	}
}
```

После pytest бросается в глаза отсутствие `assert`. Проверка — обычный `if`, а сообщение вы пишете сами. Это многословнее, но в сообщении оказывается то, что действительно поможет: что получили и чего ждали. Различие `Fatal` и `Error` тоже осмысленное. Если функция вернула ошибку, дальше проверять нечего — `Fatal`. Если не совпало одно поле из пяти, полезно увидеть все пять — `Error`.

Фикстур нет, их место занимают обычные функции с `t.Helper()` и `t.Cleanup()`: первая уточняет, какую строку показать при падении, вторая убирает за собой.

- Тестовые файлы — `*_test.go`, функции — `TestXxx(t *testing.T)`.
- Пакет `calc_test` (внешний) тестирует публичный API как потребитель; `calc` (внутренний) имеет доступ к приватному.
- Хелперы: `t.Helper()`, `t.Cleanup(func)`, `t.TempDir()`, `t.Setenv()`, `t.Skip()`, `t.Context()` (1.24+).
- `TestMain(m *testing.M)` — глобальная подготовка/очистка.
- **Table-driven tests** + `t.Run` (подтесты) — основной стиль (пример в [09](09-language-features.md#97-тестирование-как-часть-языка)).
- Сравнение: стандартная библиотека не имеет `assert`; используют `if got != want` либо `github.com/google/go-cmp/cmp` (`cmp.Diff`), `testify` (`require`, `assert`).
- **Golden files** в `testdata/`; **HTTP-тесты** через `net/http/httptest`; **файловые системы** через `testing/fstest`.
- Покрытие: `go test -cover -coverprofile=c.out ./... && go tool cover -html=c.out`.

### Бенчмарки

```go
func BenchmarkConcat(b *testing.B) {
	for b.Loop() {                  // Go 1.24+; раньше: for i := 0; i < b.N; i++
		_ = strings.Repeat("a", 100)
	}
}
```

```bash
go test -bench=. -benchmem -count=10 | tee old.txt     # -benchmem показывает аллокации
benchstat old.txt new.txt                                # статистическое сравнение
```

Сколько раз повторить цикл, решает сам инструмент: он увеличивает число проходов, пока измерение не станет устойчивым. От вас требуется только тело.

Зачем `-count=10` и `benchstat`? Одно измерение — это случайность: в этот миг проснулся браузер. Десять измерений дают разброс, а `benchstat` говорит, больше ли разница, чем этот разброс. «Стало быстрее на 3%» без такой проверки обычно означает «ничего не изменилось».

Столбец `allocs/op` часто полезнее времени. Каждое выделение памяти — будущая работа сборщика мусора, и уменьшить их число обычно проще, чем ускорить арифметику.

### Fuzzing (с 1.18)

```go
func FuzzParse(f *testing.F) {
	f.Add("1+2")                                  // seed corpus
	f.Fuzz(func(t *testing.T, s string) {
		_, _ = Parse(s)                            // не должно паниковать ни на каком входе
	})
}
// go test -fuzz=FuzzParse -fuzztime=30s
```

Обычный тест проверяет случаи, о которых вы подумали. Фаззинг ищет те, о которых не подумали: берёт начальные примеры, портит их и следит, какие ветви кода открылись. Поэтому он уместен там, где вход приходит снаружи: разбор формата, протокола, выражения. Найденный вход сохраняется в `testdata` и дальше проверяется как обычный тест. Близкая идея в Python — библиотека Hypothesis.

### Examples (проверяемая документация)

```go
func ExampleAdd() {
	fmt.Println(Add(1, 2))
	// Output: 3
}
```

Тест запустится и сравнит вывод; пример попадёт в godoc.

Так решается вечная беда документации: пример в ней устаревает незаметно. Здесь устаревший пример — это упавший тест.

### Моки

Чаще всего — ручные реализации интерфейсов (см. [03](03-structs-interfaces.md#310-пример-di-через-интерфейсы-и-тестирование)); для больших интерфейсов — генераторы (`mockgen`, `moq`). Интеграционные тесты с настоящими БД — `testcontainers-go`.

---

## 10.3 Основные пакеты стандартной библиотеки

| Область | Пакеты |
|---|---|
| Ввод-вывод | `io`, `bufio`, `os`, `io/fs`, `path/filepath`, `embed` |
| Строки и текст | `strings`, `bytes`, `strconv`, `unicode`, `regexp`, `text/template`, `html/template` |
| Форматирование/логирование | `fmt`, `log`, `log/slog` |
| Сериализация | `encoding/json`, `encoding/xml`, `encoding/csv`, `encoding/binary`, `encoding/base64`, `encoding/gob` |
| Сеть | `net`, `net/http`, `net/url`, `net/smtp`, `net/rpc` |
| Конкурентность | `sync`, `sync/atomic`, `context`, `time` |
| БД | `database/sql` (+ драйверы) |
| Криптография | `crypto/sha256`, `crypto/rand`, `crypto/tls`, `crypto/aes`, `crypto/hmac` |
| Время | `time` |
| Математика | `math`, `math/big`, `math/rand/v2`, `math/bits` |
| Системное | `os/exec`, `os/signal`, `runtime`, `syscall`, `unsafe`, `reflect` |
| Коллекции/утилиты | `slices`, `maps`, `cmp`, `iter`, `sort`, `container/heap`, `container/list`, `container/ring`, `unique` |
| Тесты | `testing`, `testing/quick`, `testing/fstest`, `testing/iotest`, `testing/synctest`, `net/http/httptest` |
| Отладка | `runtime/pprof`, `runtime/trace`, `net/http/pprof`, `expvar` |
| CLI | `flag` |

### io: Reader / Writer

```go
r := strings.NewReader("hello")
io.Copy(os.Stdout, r)                         // источник → приёмник, буфер 32 КБ
data, _ := io.ReadAll(r)                      // читает до EOF (осторожно с большими потоками!)
lr := io.LimitReader(r, 1024)                 // не больше 1 КБ
tr := io.TeeReader(r, os.Stderr)              // читаем и одновременно пишем копию
mw := io.MultiWriter(f, os.Stdout)            // писать в несколько мест
pr, pw := io.Pipe()                           // синхронная труба между горутинами
sc := bufio.NewScanner(f)                     // построчное чтение (лимит строки 64 КБ по умолчанию!)
w := bufio.NewWriter(f); defer w.Flush()      // буферизованная запись
```

Все эти строки держатся на двух интерфейсах из одного метода. `LimitReader` — это обёртка: она сама `Reader`, читает из вложенного и останавливается на пределе. `TeeReader` по пути делает копию. Их можно надевать друг на друга, как насадки, и ни одна не загружает данные целиком.

Поэтому `io.ReadAll` — скорее исключение. Он уместен для небольшого ответа, размер которого ограничен. Для загруженного пользователем файла это способ отдать всю память одному запросу.

И заметьте, что фрагмент — перечень приёмов, а не программа: после `io.Copy` источник `r` уже прочитан до конца, и следующие чтения из него ничего бы не дали.

### time

```go
now := time.Now()
d := 1500 * time.Millisecond                    // time.Duration — int64 наносекунд
t := time.Date(2025, time.March, 1, 12, 0, 0, 0, time.UTC)
s := t.Format("2006-01-02 15:04:05")            // «магическая дата»: Mon Jan 2 15:04:05 MST 2006
t2, err := time.Parse(time.RFC3339, "2025-03-01T12:00:00Z")
t.Add(24 * time.Hour); t.Sub(t2); t.Before(t2); t.Unix()
time.Since(start); time.Until(deadline)
time.Sleep(time.Second); <-time.After(time.Second)
```

Нюансы: формат задаётся **образцом** — конкретной датой `2006-01-02 15:04:05` (1-2-3-4-5-6-7: месяц 01, день 02, час 15 (03 для 12-часового), минута 04, секунда 05, год 2006, зона -0700); `time.Time` содержит **монотонные часы** — разница `Sub` не ломается при коррекции системного времени; сравнивать `Time` через `==` нельзя (зона, монотонная часть) — используйте `t.Equal(u)`.

Вместо `%Y-%m-%d` вы показываете образец: как выглядела бы вот эта одна конкретная дата. Непривычно, зато без таблицы букв. Самая частая ошибка — написать свою дату, `2025-03-01`: программа не упадёт, а напечатает бессмыслицу.

`1500 * time.Millisecond` тоже важнее, чем кажется. Длительность — отдельный тип, и вопроса «это секунды или миллисекунды?» не возникает.

### encoding/json

```go
type Item struct {
	ID    int      `json:"id"`
	Name  string   `json:"name"`
	Tags  []string `json:"tags,omitempty"`
	Price *float64 `json:"price"`       // nil → null
}

b, err := json.Marshal(item)              // структура → []byte
err = json.Unmarshal(b, &item)            // []byte → структура (передавать указатель!)

dec := json.NewDecoder(r.Body)            // потоковое чтение
dec.DisallowUnknownFields()               // строгий режим
err = dec.Decode(&item)
json.NewEncoder(w).Encode(item)           // потоковая запись; добавляет перевод строки

var anything map[string]any               // без схемы: числа станут float64!
json.Unmarshal(b, &anything)
```

Разберём, что здесь отличается от `json.loads`. В Python результат — словарь, и о том, что поля нет, вы узнаете при обращении. Здесь форма описана заранее, лишние поля пропускаются, а отсутствующие становятся **нулями**. И вот ловушка: `{"id": 1}` и `{"id": 1, "name": ""}` дадут одинаковую структуру. Если разница важна, поле делают указателем, как `Price`: `nil` означает «не прислали».

Проверки значений `encoding/json` не делает. Он убедится, что `id` — число, но не что оно положительное. Аналога Pydantic в стандартной библиотеке нет: проверяют вручную или библиотекой `validator`.

В последнем фрагменте схемы нет, и все числа стали `float64`. Длинный идентификатор при этом потеряет последние цифры.

Кастомное поведение — методы `MarshalJSON`/`UnmarshalJSON`. `json.RawMessage` — отложенный разбор поля. `time.Time` кодируется RFC 3339. `omitzero` (1.24+) корректнее `omitempty` для структур и `time.Time`.

### log/slog — структурное логирование (1.21+)

```go
logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))
slog.SetDefault(logger)
slog.Info("request", "method", "GET", "path", "/users", "status", 200, "dur", 15*time.Millisecond)
l := logger.With("service", "api")
l.Error("failed", "err", err)
slog.InfoContext(ctx, "msg")     // хэндлер может достать trace-id из ctx
```

Ключи и значения идут парами: `"method", "GET"`. Удобство в том, что в журнал попадает не фраза, а запись с полями, по которым можно искать (см. [[logging]]). Слабое место — та же свобода: забыв значение, вы собьёте все пары. Это заметит `go vet`.

`logger.With` возвращает новый логгер, который добавит указанные поля ко всем записям. Его создают на каждый запрос с номером внутри, и потом этот номер не приходится передавать в каждый вызов.

### database/sql

```go
import (
	"database/sql"
	_ "github.com/jackc/pgx/v5/stdlib"      // драйвер регистрируется побочным эффектом импорта
)

db, err := sql.Open("pgx", dsn)            // не подключается сразу; создаёт ПУЛ соединений
db.SetMaxOpenConns(20); db.SetMaxIdleConns(10); db.SetConnMaxLifetime(30 * time.Minute)

var name string
err = db.QueryRowContext(ctx, "SELECT name FROM users WHERE id=$1", id).Scan(&name)
if errors.Is(err, sql.ErrNoRows) { /* не найдено */ }

rows, err := db.QueryContext(ctx, "SELECT id, name FROM users WHERE age > $1", 18)
if err != nil { return err }
defer rows.Close()                          // ОБЯЗАТЕЛЬНО, иначе утечка соединения
for rows.Next() {
	var u User
	if err := rows.Scan(&u.ID, &u.Name); err != nil { return err }
}
if err := rows.Err(); err != nil { return err }  // ошибка итерации — проверять после цикла

tx, err := db.BeginTx(ctx, nil)
defer tx.Rollback()                          // безопасно после Commit (вернёт ErrTxDone)
// ...
err = tx.Commit()
```

Первая неожиданность — `sql.Open` ничего не открывает. Он готовит пул, а соединение появится при первом запросе. Неверный пароль вы увидите не здесь, поэтому при старте вызывают `db.PingContext(ctx)`.

Вторая — `rows`. Пока вы по ним идёте, соединение занято вами. Забытый `Close` оставляет его занятым, и через двадцать таких ошибок пул пуст: сервис висит, хотя база свободна. `defer rows.Close()` сразу после проверки ошибки закрывает вопрос.

Третья — `rows.Err()`. Цикл `for rows.Next()` заканчивается и когда строки кончились, и когда **оборвалась связь**. Без проверки вторая ситуация выглядит как первая, и отчёт молча оказывается неполным.

`defer tx.Rollback()` рядом с `Commit` смущает, но это верный приём. После удачного `Commit` откат ничего не сделает, а при любом раннем выходе транзакция не останется висеть.

Всегда используйте плейсхолдеры (`$1`, `?`) — защита от SQL-инъекций. Для удобства: `sqlx`, `sqlc` (кодогенерация типобезопасных запросов), `pgx` (нативный драйвер PostgreSQL), `gorm`/`ent` (ORM).

### flag и os

```go
port := flag.Int("port", 8080, "порт сервера")
verbose := flag.Bool("v", false, "подробный вывод")
flag.Parse()
args := flag.Args()
host := os.Getenv("HOST")
val, ok := os.LookupEnv("TOKEN")
os.Exit(1)                                   // немедленно, defer НЕ выполнятся
```

Обратите внимание, что `flag.Int` возвращает **указатель**. Значение появится только после `flag.Parse()`, поэтому ниже пишут `*port`. И запомните последнюю строку: `os.Exit` не выполняет `defer`. В `main` часто пишут одну строку, `os.Exit(run())`, а всю работу вместе с `defer` держат в `run`.

Для сложных CLI — `cobra`, `urfave/cli`, `kong`.

---

## 10.4 HTTP: клиент и сервер

### Сервер (Go 1.22+ мультиплексор с методами и wildcards)

```go
package main

import (
	"encoding/json"
	"log"
	"net/http"
	"time"
)

type User struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

func main() {
	mux := http.NewServeMux()

	mux.HandleFunc("GET /users/{id}", func(w http.ResponseWriter, r *http.Request) {
		id := r.PathValue("id")                        // wildcard из пути
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(User{ID: id, Name: "Анна"})
	})

	mux.HandleFunc("POST /users", func(w http.ResponseWriter, r *http.Request) {
		var u User
		if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(&u); err != nil {
			http.Error(w, err.Error(), http.StatusBadRequest)
			return
		}
		w.WriteHeader(http.StatusCreated)
	})

	srv := &http.Server{
		Addr:              ":8080",
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,           // защита от Slowloris
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      10 * time.Second,
		IdleTimeout:       60 * time.Second,
	}
	log.Fatal(srv.ListenAndServe())
}
```

Фреймворка здесь нет, и для небольшого сервиса он не нужен. Маршрут вместе с методом записан строкой, `{id}` достаётся через `PathValue`. Сравните с FastAPI: там фреймворк сам разбирает тело, проверяет его и собирает ответ. Здесь каждый шаг написан руками. Кода больше, но и волшебства нет: видно, где читается тело, где ставится заголовок и где код ответа.

Две строки в примере защитные. `MaxBytesReader` не даст прислать гигабайт вместо объекта. `ReadHeaderTimeout` закроет соединение того, кто присылает заголовки по байту в минуту, чтобы занять сервер.

Порядок вызовов тоже важен: сначала заголовки, затем `WriteHeader`, затем тело. После первого байта тела изменить код ответа уже нельзя, он отправлен.

Что важно:
- Каждый запрос обслуживается **в своей горутине** (поэтому общий код обработчиков должен быть потокобезопасным).
- **Таймауты сервера** задавать обязательно (по умолчанию их нет!).
- `r.Context()` отменяется, когда клиент отключился или запрос завершился — передавайте его в БД и другие вызовы.
- Middleware — функции `func(http.Handler) http.Handler` (см. [02](02-functions.md#210-паттерны-с-функциями)).
- Популярные роутеры: `chi`, `gorilla/mux`, `echo`, `gin`, `fiber` (но стандартный mux часто достаточен).

### Клиент

```go
client := &http.Client{Timeout: 10 * time.Second}  // НЕ используйте http.DefaultClient в проде: у него нет таймаута
req, _ := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
req.Header.Set("Authorization", "Bearer "+token)
resp, err := client.Do(req)
if err != nil { return err }
defer resp.Body.Close()                            // иначе утечка соединения
if resp.StatusCode != http.StatusOK { /* ошибка статуса — это НЕ err! */ }
body, _ := io.ReadAll(io.LimitReader(resp.Body, 10<<20))
```

Две ошибки здесь делают почти все. Первая: решить, что `err == nil` означает успех. Ошибка — это «не удалось обменяться», а ответ `500` — вполне удавшийся обмен. Код проверяют отдельно, как `raise_for_status()` в `httpx`.

Вторая: создавать клиента внутри функции. Вместе с ним теряется пул соединений, и каждый запрос начинается с рукопожатия (измерение этой разницы — в [[backend/http#7. Соединения и таймауты|http]]).

Для повторного использования TCP/TLS-соединений (keep-alive) нужно **дочитывать и закрывать** тело ответа. `http.Transport` настраивает пул (`MaxIdleConnsPerHost`, `IdleConnTimeout`, таймауты dial/TLS) и должен быть **один на приложение**.

---

## 10.5 Профилирование на практике

Рабочий цикл оптимизации: **измерь → найди узкое место → исправь → измерь снова**.

Первый шаг пропускают чаще всего, потому что место «и так ясно». Интуиция здесь ошибается регулярно: подозревают сортировку, а время уходит на преобразование строк в журнале.

```bash
# 1. CPU-профиль бенчмарка
go test -bench=BenchmarkX -cpuprofile cpu.out -memprofile mem.out
go tool pprof -http=:8080 cpu.out        # flame graph, top, list
# 2. Интерактивно
go tool pprof cpu.out
(pprof) top 20
(pprof) list FuncName
(pprof) web
# 3. Сравнение профилей до/после
go tool pprof -base old.out new.out
# 4. Трассировка планировщика
go test -trace trace.out && go tool trace trace.out
```

Как это читать? `top` показывает, где программа проводила время. В столбце `flat` — внутри самой функции, в `cum` — вместе со всем, что она вызвала. Большой `cum` при малом `flat` значит, что искать надо глубже. `list FuncName` покажет то же построчно. А на огненном графике ищут не самую высокую башню, а самую **широкую** полку.

Типичные находки: аллокации в горячем цикле (`-benchmem`, `allocs`), `fmt.Sprintf` вместо `strconv`, `string ↔ []byte`, блокировки мьютекса (`mutex` профиль), слишком много мелких горутин, рефлексия в `json`, `defer` в очень горячих функциях, GC-давление от `[]*T`.

---

## 10.6 Сборка и деплой

```dockerfile
# Многоэтапная сборка: итоговый образ — пара МБ
FROM golang:1.24 AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download                      # кэшируется слоем Docker
COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /app ./cmd/api

FROM gcr.io/distroless/static-debian12   # или scratch
COPY --from=build /app /app
USER nonroot
ENTRYPOINT ["/app"]
```

Почему итоговый образ такой маленький? В первом этапе стоит весь компилятор, почти гигабайт. Во второй переносится один готовый файл. `CGO_ENABLED=0` убирает зависимость от системной библиотеки C, поэтому файлу не нужна операционная система вокруг. В образе нет ни оболочки, ни менеджера пакетов: злоумышленнику, попавшему внутрь, нечем пользоваться.

Два `COPY` вместо одного — ради кэша. Зависимости меняются редко, код — постоянно. Пока `go.mod` прежний, слой с загруженными модулями берётся готовым (см. [[docker]]).

- В Kubernetes: Go 1.25+ сам учитывает CPU limit для `GOMAXPROCS`; для памяти — `GOMEMLIMIT` ≈ 90 % лимита.
- Версия в бинарник: `-ldflags "-X main.version=1.2.3"`; `debug.ReadBuildInfo()` отдаёт версии зависимостей и VCS-информацию.
- Для cgo-зависимостей (sqlite через `mattn/go-sqlite3`) нужен `CGO_ENABLED=1` и libc; альтернатива — `modernc.org/sqlite` (чистый Go).

---

## 10.7 Мини-проект: конкурентная проверка доступности URL

```go
package main

import (
	"context"
	"fmt"
	"net/http"
	"sync"
	"time"
)

type Result struct {
	URL    string
	Status int
	Err    error
}

func check(ctx context.Context, c *http.Client, url string) Result {
	req, err := http.NewRequestWithContext(ctx, http.MethodHead, url, nil)
	if err != nil {
		return Result{URL: url, Err: err}
	}
	resp, err := c.Do(req)
	if err != nil {
		return Result{URL: url, Err: err}
	}
	resp.Body.Close()
	return Result{URL: url, Status: resp.StatusCode}
}

func checkAll(ctx context.Context, urls []string, workers int) []Result {
	client := &http.Client{Timeout: 5 * time.Second}
	jobs := make(chan string)
	results := make(chan Result)

	var wg sync.WaitGroup
	for range workers {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for u := range jobs {
				results <- check(ctx, client, u)
			}
		}()
	}
	go func() {
		defer close(jobs)
		for _, u := range urls {
			select {
			case jobs <- u:
			case <-ctx.Done():
				return
			}
		}
	}()
	go func() { wg.Wait(); close(results) }()

	var out []Result
	for r := range results {
		out = append(out, r)
	}
	return out
}

func main() {
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	for _, r := range checkAll(ctx, []string{"https://go.dev", "https://pkg.go.dev"}, 4) {
		fmt.Println(r.URL, r.Status, r.Err)
	}
}
```

Разберём, кто за что отвечает. `main` ставит общий предел в двадцать секунд. Одна горутина раздаёт адреса и закрывает `jobs`. Четыре воркера проверяют и складывают результаты. Ещё одна ждёт воркеров и закрывает `results`. Главная собирает всё в слайс, и ей **не нужен замок**: пишет в `out` только она.

Ошибка каждого адреса — часть результата, а не повод остановиться. В этом отличие от `errgroup`: там первая неудача отменяет остальных. Для проверки доступности правильнее так, ведь цель — узнать о каждом.

Порядок строк в выводе не совпадает с порядком адресов: первым напечатан тот, кто раньше ответил.

Здесь собраны: пул воркеров, каналы, `context`, `WaitGroup`, закрытие каналов владельцем, `http.Client` с таймаутом.

---

## Контрольные вопросы

1. Как запустить тесты с детектором гонок и повторить их 100 раз?
2. Как сравнить производительность двух реализаций корректно (`benchstat`)?
3. Почему `http.DefaultClient` и `http.Server{}` без таймаутов опасны?
4. Как правильно работать с `sql.Rows` и почему нельзя забывать `rows.Close()` и `rows.Err()`?
5. Что даёт `-ldflags="-s -w"` и `CGO_ENABLED=0`?
6. Как найти, кто аллоцирует больше всего памяти в работающем сервисе?

Дальше: [11-pitfalls-interview.md](11-pitfalls-interview.md).
