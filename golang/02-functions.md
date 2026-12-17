# 2. Функции в Go

Функции в Go — **значения первого класса** (first-class: их можно хранить в переменных, передавать как аргументы, возвращать из других функций). В языке нет перегрузки функций, значений аргументов по умолчанию и именованных аргументов — это сознательная простота.

---

## 2.1 Объявление и вызов

```go
func add(a int, b int) int {
	return a + b
}

func add2(a, b int) int { return a + b } // подряд идущие параметры одного типа можно сгруппировать

func logMsg(msg string) { // без результата
	fmt.Println(msg)
}
```

- Тип пишется **после** имени: `a int`. Это сделано ради читаемости сложных типов (`func(f func(int) int) []string`).
- Нет перегрузки: две функции с одним именем в пакете запрещены. Для вариаций используют разные имена (`ParseInt`, `ParseUint`) или дженерики.
- Порядок объявления функций в файле/пакете не важен: компилятор видит весь пакет целиком.
- Всё передаётся **по значению**. Передача слайса/map/указателя копирует «ручку», поэтому изменения содержимого видны вызывающему (см. [01-syntax.md](01-syntax.md#17-указатели)).

---

## 2.2 Несколько возвращаемых значений

Классическая особенность Go. Основное применение — возврат результата и ошибки:

```go
func divide(a, b float64) (float64, error) {
	if b == 0 {
		return 0, errors.New("деление на ноль")
	}
	return a / b, nil
}

func main() {
	res, err := divide(10, 0)
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println(res)

	q, _ := divide(1, 2) // _ — пустой идентификатор: игнорируем значение
	_ = q
}
```

Результаты можно сразу передать в другую функцию, если типы совпадают: `fmt.Println(divide(1, 2))`.

### Именованные результаты (named results)

```go
func minMax(xs []int) (min, max int) {
	min, max = xs[0], xs[0]
	for _, x := range xs[1:] {
		if x < min { min = x }
		if x > max { max = x }
	}
	return // «голый» return возвращает текущие значения min и max
}
```

- Именованные результаты — это обычные локальные переменные, инициализированные нулём.
- Они полезны для **документации** (`(n int, err error)` говорит больше, чем `(int, error)`) и для модификации результата в `defer` (см. ниже).
- Голый `return` в длинных функциях ухудшает читаемость — применяйте в коротких.

---

## 2.3 Variadic-функции (переменное число аргументов)

```go
func sum(nums ...int) int { // внутри nums имеет тип []int
	total := 0
	for _, n := range nums { total += n }
	return total
}

sum()            // 0
sum(1, 2, 3)     // 6
xs := []int{4, 5}
sum(xs...)       // распаковка слайса; НЕ копирует — внутри nums разделяет память с xs
```

Variadic-параметр должен быть последним. Если передали `xs...`, функция может изменить элементы вашего слайса.

---

## 2.4 Функции как значения и замыкания

```go
var op func(int, int) int = add
fmt.Println(op(1, 2))

// Анонимная функция (function literal) и немедленный вызов:
result := func(x int) int { return x * x }(5)

// Функция высшего порядка:
func apply(xs []int, f func(int) int) []int {
	out := make([]int, len(xs))
	for i, x := range xs { out[i] = f(x) }
	return out
}
apply([]int{1, 2, 3}, func(x int) int { return x * 2 })
```

### Замыкания (closures)

**Замыкание** — функция вместе с переменными внешней области видимости, которые она использует. Ключевой нюанс Go: замыкание захватывает **саму переменную** (по ссылке), а не её значение на момент создания.

```go
func counter() func() int {
	c := 0                  // переживает возврат из counter(): компилятор переместит её в кучу
	return func() int {
		c++
		return c
	}
}

next := counter()
fmt.Println(next(), next(), next()) // 1 2 3
other := counter()                  // свой собственный c
fmt.Println(other())                // 1
```

```go
x := 1
f := func() { fmt.Println(x) }
x = 2
f() // 2 — видит актуальное значение, а не 1
```

Именно поэтому до Go 1.22 замыкания в циклах `for` ловили одну общую переменную цикла. В Go 1.22+ у каждой итерации своя переменная.

---

## 2.5 defer

`defer` откладывает вызов функции до **выхода из окружающей функции** (при `return`, панике или достижении конца). Основное применение — гарантированное освобождение ресурсов рядом с их получением:

```go
func readFile(path string) ([]byte, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close() // выполнится при любом выходе из функции

	return io.ReadAll(f)
}

mu.Lock()
defer mu.Unlock()
```

Правила (их важно знать наизусть):

1. **LIFO**: несколько `defer` выполняются в обратном порядке (стек).
2. **Аргументы вычисляются в момент `defer`**, а не в момент выполнения:

```go
x := 1
defer fmt.Println("defer:", x) // напечатает 1
x = 2
```

   Если нужно «позднее» значение — используйте замыкание: `defer func() { fmt.Println(x) }()`.

3. `defer` может **читать и изменять именованные результаты** — после того как `return` присвоил значения, но до реального выхода:

```go
func safeDiv(a, b int) (res int, err error) {
	defer func() {
		if r := recover(); r != nil {
			err = fmt.Errorf("recovered: %v", r)
		}
	}()
	return a / b, nil // при b == 0 паника → recover → err заполнен
}
```

4. `defer` в **цикле** копит вызовы до конца *функции*, а не итерации — это утечка дескрипторов:

```go
for _, p := range paths {
	f, _ := os.Open(p)
	defer f.Close() // ПЛОХО: все файлы закроются только при выходе из функции
}
// Решение: вынести тело в отдельную функцию или закрывать явно
for _, p := range paths {
	func() {
		f, _ := os.Open(p)
		defer f.Close()
		// ...
	}()
}
```

5. Не игнорируйте ошибку `Close()` при **записи** (данные могут быть сброшены на диск именно в `Close`). Для чтения — нормально.
6. Накладные расходы `defer` в современных версиях Go (open-coded defers, 1.14+) — единицы наносекунд; бояться его в горячем коде не нужно. Как это устроено — в файле про внутренности.

---

## 2.6 panic и recover

`panic` — аварийная остановка текущей горутины. Это **не** обычный способ обработки ошибок (для них — возврат `error`), а сигнал о том, что состояние программы некорректно или произошла ошибка программиста.

```go
panic("что-то пошло совсем не так")
panic(fmt.Errorf("..."))
```

Что происходит при панике:
1. Выполнение текущей функции прекращается.
2. Выполняются все её отложенные (`defer`) вызовы.
3. Паника «всплывает» вверх по стеку вызовов, на каждом уровне запускаются `defer`.
4. Если никто не вызвал `recover()`, программа **целиком** завершается с выводом стека горутины и кодом 2.

Панику вызывают и сами операции рантайма: выход за границы индекса, разыменование `nil`, деление целого на 0, запись в nil-map, закрытие закрытого канала, неудачное утверждение типа `x.(T)` без `ok`.

```go
func protect(f func()) (err error) {
	defer func() {
		if r := recover(); r != nil { // recover работает ТОЛЬКО внутри defer
			err = fmt.Errorf("panic: %v", r)
		}
	}()
	f()
	return nil
}
```

Ограничения и правила:
- `recover()` возвращает значение, переданное в `panic`, и останавливает «всплытие». Вне `defer` (или при вызове не напрямую из отложенной функции) возвращает `nil`.
- **Паника в одной горутине не перехватывается `recover` в другой**: если горутина паникует без собственного `recover`, падает весь процесс. Поэтому HTTP-серверы и воркеры оборачивают обработчики в `recover`-middleware.
- Некоторые ошибки **нельзя** перехватить: `fatal error: all goroutines are asleep - deadlock!`, `concurrent map writes`, нехватка памяти (`out of memory`), переполнение стека горутины (`stack overflow`, лимит 1 ГБ на 64-битных системах).
- Допустимое использование `panic`: невозможные состояния (`unreachable`), ошибки инициализации при старте (`regexp.MustCompile`, `template.Must`), нарушение контракта API. Внутри пакета иногда паникуют для выхода из глубокой рекурсии (парсеры) и преобразуют в `error` на границе пакета.
- `runtime.Goexit()` завершает текущую горутину, выполнив все `defer`, но не паникуя.

---

## 2.7 init() и порядок инициализации пакета

```go
var a = initA()          // 1. сначала инициализируются переменные пакета (с учётом зависимостей)

func init() {            // 2. затем выполняются init-функции (их может быть несколько в пакете/файле)
	fmt.Println("init")
}

func main() {}           // 3. main.main
```

Порядок:
1. Импортируемые пакеты инициализируются **раньше** (рекурсивно, каждый пакет — один раз).
2. Переменные пакета инициализируются в порядке зависимостей (не обязательно в порядке написания).
3. Вызываются `init()` в порядке следования файлов (файлы сортируются компилятором по имени) и внутри файла — сверху вниз.

`init()` нельзя вызвать вручную. Злоупотребление `init` (скрытые побочные эффекты, регистрация глобального состояния) считается плохой практикой: тесты и чтение кода усложняются. Исключение — регистрация драйверов: `import _ "github.com/lib/pq"`.

---

## 2.8 Методы как значения и выражения

```go
type Counter struct{ n int }
func (c *Counter) Inc() { c.n++ }

c := &Counter{}
f := c.Inc         // method value: привязан к конкретному c
f(); f()
fmt.Println(c.n)   // 2

g := (*Counter).Inc // method expression: ресивер — первый аргумент
g(c)
```

Method value фиксирует ресивер в момент создания (для value-ресивера — копирует значение!).

---

## 2.9 Рекурсия, TCO и стек

Go **не** выполняет оптимизацию хвостовой рекурсии (tail call optimization, TCO — превращение хвостового вызова в цикл). Но рекурсия дёшева благодаря **растущим стекам** горутин: стек начинается с малого размера (2 КБ) и автоматически увеличивается до 1 ГБ (64-bit). Глубокая рекурсия (миллионы кадров) обычно работает, а бесконечная заканчивается `fatal error: stack overflow`.

```go
func fib(n int) int {
	if n < 2 { return n }
	return fib(n-1) + fib(n-2)
}
```

Для массовых обходов (деревья, графы) итеративный вариант с явным стеком обычно быстрее и экономнее.

### Инлайнинг

Компилятор встраивает (inlines) маленькие функции в место вызова, убирая стоимость вызова и открывая другие оптимизации. Посмотреть решения: `go build -gcflags='-m=2'`. Подавить: `//go:noinline`. Функции с `defer`/`recover`, циклами со сложным потоком и большим «бюджетом» (≈80 узлов AST) раньше не инлайнились; современные версии умеют больше, но это деталь реализации.

---

## 2.10 Паттерны с функциями

### Функциональные опции (functional options)

Способ имитировать необязательные именованные параметры:

```go
type Server struct {
	host    string
	port    int
	timeout time.Duration
}

type Option func(*Server)

func WithPort(p int) Option              { return func(s *Server) { s.port = p } }
func WithTimeout(d time.Duration) Option { return func(s *Server) { s.timeout = d } }

func NewServer(host string, opts ...Option) *Server {
	s := &Server{host: host, port: 80, timeout: 30 * time.Second} // значения по умолчанию
	for _, opt := range opts {
		opt(s)
	}
	return s
}

srv := NewServer("localhost", WithPort(8080), WithTimeout(5*time.Second))
```

### Функция как реализация интерфейса

Типичный приём из стандартной библиотеки — `http.HandlerFunc`:

```go
type Handler interface { ServeHTTP(w http.ResponseWriter, r *http.Request) }
type HandlerFunc func(http.ResponseWriter, *http.Request)
func (f HandlerFunc) ServeHTTP(w http.ResponseWriter, r *http.Request) { f(w, r) }
```

Обычная функция превращается в `Handler` простым приведением типа — у именованных функциональных типов могут быть методы.

### Middleware (декоратор)

```go
func logging(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		start := time.Now()
		next.ServeHTTP(w, r)
		log.Printf("%s %s %v", r.Method, r.URL.Path, time.Since(start))
	})
}
```

### Мемоизация через замыкание

```go
func memo(f func(int) int) func(int) int {
	cache := map[int]int{}
	return func(n int) int {
		if v, ok := cache[n]; ok { return v }
		v := f(n)
		cache[n] = v
		return v
	}
}
// Внимание: map не потокобезопасна — для конкурентного использования добавьте sync.Mutex.
```

### Итераторы-функции (Go 1.23+)

```go
func Count(n int) func(yield func(int) bool) {
	return func(yield func(int) bool) {
		for i := 0; i < n; i++ {
			if !yield(i) { return } // потребитель прервал цикл (break)
		}
	}
}

for v := range Count(3) { fmt.Println(v) } // 0 1 2
```

Подробнее — в файле [05-generics.md](05-generics.md#56-итераторы-range-over-func).

---

## 2.11 Полный пример: пул вычислений с defer/recover

```go
package main

import (
	"errors"
	"fmt"
)

func safely(name string, f func() int) (res int, err error) {
	defer func() {
		if r := recover(); r != nil {
			err = fmt.Errorf("%s: panic: %v", name, r)
		}
	}()
	return f(), nil
}

func main() {
	tasks := map[string]func() int{
		"ok":       func() int { return 42 },
		"zero-div": func() int { z := 0; return 1 / z },
		"index":    func() int { s := []int{}; return s[3] },
	}
	for _, name := range []string{"ok", "zero-div", "index"} {
		v, err := safely(name, tasks[name])
		if err != nil {
			fmt.Println("ERR:", err, errors.Unwrap(err) == nil)
			continue
		}
		fmt.Println(name, "=", v)
	}
}
```

---

## Контрольные вопросы

1. В каком порядке выполнятся три `defer` и когда вычисляются их аргументы?
2. Как `defer` может изменить возвращаемое значение функции?
3. Почему `recover()` в обычной (не отложенной) функции бесполезен?
4. Почему паника в горутине не ловится `recover` в `main`?
5. Что захватывает замыкание — значение или переменную? Чем это опасно в цикле (до 1.22)?
6. Зачем нужны functional options и чем они лучше структуры конфигурации?

Дальше: [03-structs-interfaces.md](03-structs-interfaces.md).
