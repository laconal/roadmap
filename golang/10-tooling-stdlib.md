# 10. Инструменты, тестирование и стандартная библиотека

Практический файл: как пользоваться тулчейном Go, писать тесты и бенчмарки, использовать главные пакеты стандартной библиотеки и собирать небольшой сервис.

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

### Линтеры

- `go vet` — встроенный, обязателен (copylocks, printf, shadow-подобные проверки, неверные теги).
- `staticcheck` — сильный анализатор.
- `golangci-lint` — агрегатор десятков линтеров (`errcheck`, `gosec`, `revive`, `gocritic`, `ineffassign`, `unused`...). Запускайте в CI.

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

### Examples (проверяемая документация)

```go
func ExampleAdd() {
	fmt.Println(Add(1, 2))
	// Output: 3
}
```

Тест запустится и сравнит вывод; пример попадёт в godoc.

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

Для повторного использования TCP/TLS-соединений (keep-alive) нужно **дочитывать и закрывать** тело ответа. `http.Transport` настраивает пул (`MaxIdleConnsPerHost`, `IdleConnTimeout`, таймауты dial/TLS) и должен быть **один на приложение**.

---

## 10.5 Профилирование на практике

Рабочий цикл оптимизации: **измерь → найди узкое место → исправь → измерь снова**.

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
