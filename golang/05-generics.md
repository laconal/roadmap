# 5. Дженерики (generics) и итераторы

Дженерики (обобщённое программирование — функции и типы, параметризованные другими типами) появились в **Go 1.18** (март 2022) после более чем десяти лет обсуждений. Они решают проблему дублирования кода для разных типов без потери типобезопасности и без `any` + приведений.

---

## 5.1 Зачем это нужно

До 1.18 приходилось выбирать:

```go
func MaxInt(a, b int) int         { if a > b { return a }; return b }
func MaxFloat(a, b float64) float64 { if a > b { return a }; return b }
// ...или принимать any и терять типобезопасность
func Max(a, b any) any { /* приведения, паники */ }
```

С дженериками:

```go
func Max[T cmp.Ordered](a, b T) T {
	if a > b { return a }
	return b
}

Max(3, 7)          // T = int (выводится компилятором)
Max(2.5, 1.5)      // T = float64
Max("a", "b")      // T = string
Max[int64](1, 2)   // явное указание параметра типа
```

---

## 5.2 Синтаксис

### Параметры типов и ограничения (constraints)

```go
func Map[T, U any](xs []T, f func(T) U) []U {
	out := make([]U, 0, len(xs))
	for _, x := range xs {
		out = append(out, f(x))
	}
	return out
}

func Filter[T any](xs []T, pred func(T) bool) []T {
	var out []T
	for _, x := range xs { if pred(x) { out = append(out, x) } }
	return out
}

func Reduce[T, A any](xs []T, init A, f func(A, T) A) A {
	acc := init
	for _, x := range xs { acc = f(acc, x) }
	return acc
}

strs := Map([]int{1, 2, 3}, strconv.Itoa)          // []string{"1","2","3"}
evens := Filter([]int{1, 2, 3, 4}, func(x int) bool { return x%2 == 0 })
sum := Reduce([]int{1, 2, 3}, 0, func(a, x int) int { return a + x })
```

`[T any]` — **список параметров типов**: `T` — имя параметра, `any` — **ограничение** (constraint), то есть множество допустимых типов. Ограничение — это интерфейс.

### Встроенные ограничения

| Ограничение | Смысл |
|---|---|
| `any` | любой тип (алиас `interface{}`) |
| `comparable` | типы, поддерживающие `==` и `!=` (годятся как ключи map) |
| `cmp.Ordered` | типы с `<`, `<=`, `>`, `>=`: все числа и строки |

### Свои ограничения: наборы типов (type sets)

Интерфейсы в Go 1.18+ могут перечислять **типы**:

```go
type Number interface {
	~int | ~int8 | ~int16 | ~int32 | ~int64 |
		~float32 | ~float64
}

func Sum[T Number](xs []T) T {
	var s T
	for _, x := range xs { s += x }
	return s
}

type Celsius float64
Sum([]Celsius{1.5, 2.5}) // OK благодаря ~float64
```

- `A | B` — объединение (union) допустимых типов.
- `~T` — «любой тип, **базовый** (underlying) тип которого `T`». Без тильды подошёл бы только в точности `float64`, но не `Celsius`.
- Интерфейс с перечислением типов можно использовать **только как ограничение**, не как тип переменной.
- Ограничение может сочетать типы и методы:

```go
type StringableInt interface {
	~int | ~int64
	String() string
}
```

### Дженерик-типы

```go
type Stack[T any] struct {
	items []T
}

func (s *Stack[T]) Push(x T) { s.items = append(s.items, x) }

func (s *Stack[T]) Pop() (T, bool) {
	var zero T                  // нулевое значение типа T
	if len(s.items) == 0 {
		return zero, false
	}
	last := len(s.items) - 1
	x := s.items[last]
	s.items = s.items[:last]
	return x, true
}

var s Stack[string]
s.Push("a")
v, ok := s.Pop()
```

Нюансы:
- В **методах** нельзя вводить новые параметры типа: `func (s *Stack[T]) Map[U any](...)` — запрещено. Нужна функция верхнего уровня: `func Map[T, U any](s *Stack[T], ...)`.
- Параметры типа в объявлении метода — просто «переименование» параметров типа: `func (s *Stack[E]) ...` допустимо.
- `Pair[K comparable, V any]`, `List[T]`, `Cache[K, V]`, `Set[T comparable]`, `Optional[T]`, `Result[T]` — типичные примеры.

### Вывод типов (type inference)

Компилятор выводит аргументы типов по аргументам функции; явная подстановка нужна, когда выводить нечего:

```go
func Zero[T any]() T { var z T; return z }
x := Zero[int]() // нужно указать
```

### Пример: Set и ограничение comparable

```go
package main

import "fmt"

type Set[T comparable] map[T]struct{}

func (s Set[T]) Add(v T)           { s[v] = struct{}{} }
func (s Set[T]) Has(v T) bool      { _, ok := s[v]; return ok }
func (s Set[T]) Len() int          { return len(s) }

func Union[T comparable](a, b Set[T]) Set[T] {
	out := make(Set[T], len(a)+len(b))
	for k := range a { out.Add(k) }
	for k := range b { out.Add(k) }
	return out
}

func main() {
	a, b := Set[int]{}, Set[int]{}
	a.Add(1); a.Add(2)
	b.Add(2); b.Add(3)
	u := Union(a, b)
	fmt.Println(u.Len(), u.Has(3), u.Has(10)) // 3 true false
}
```

---

## 5.3 Как это реализовано (GC shape stenciling)

Есть три классические стратегии:

1. **Мономорфизация** (C++ templates, Rust): для каждого набора типов генерируется отдельная копия кода. Максимальная скорость, но раздувается бинарник и растёт время компиляции.
2. **Стирание типов** (Java): один код для всех, значения «боксируются» в `Object`. Мало кода, но есть накладные расходы.
3. **Гибрид Go — GC shape stenciling with dictionaries**: компилятор группирует типы по **GC shape** (схеме для сборщика мусора — размер, выравнивание, расположение указателей) и генерирует **одну** копию кода для каждой формы. Различия между типами внутри формы (вызов методов, размер для `make`, приведения к интерфейсу) передаются через скрытый **словарь** (dictionary) — дополнительный аргумент функции.

Следствия:
- Все **типы-указатели** (`*A`, `*B`, `map`, `chan`) имеют одну форму → один код, вызов методов через словарь (немного медленнее прямого вызова, примерно как вызов через интерфейс).
- Для `int`, `float64`, `string`, `[3]int` — разные формы → свои копии, быстрый код.
- Поэтому микро-производительность дженерика зависит от типа аргумента; для горячих мест измеряйте (`go test -bench`).
- Это деталь реализации, она менялась между версиями и может меняться.

---

## 5.4 Когда использовать дженерики, а когда нет

**Хорошо подходят:**
- Универсальные контейнеры и структуры данных (стек, очередь, LRU-кэш, дерево, `Set`).
- Функции над слайсами/мапами/каналами независимо от типа элемента (`Map`, `Filter`, `Keys`).
- Алгоритмы, где реализация одинакова для разных типов (сортировка, поиск).
- Когда раньше пришлось бы дублировать код или применять рефлексию.

**Не нужны:**
- Если достаточно **интерфейса**: когда поведение зависит от *методов* типа, а не от его структуры. `func Process(r io.Reader)` лучше, чем `func Process[R io.Reader](r R)`.
- «На всякий случай» — преждевременная абстракция. Правило: сначала напишите конкретный код, дженерик — когда увидите дублирование.
- Для разной реализации под разные типы: тогда это интерфейс или type switch.

Правило из руководства авторов Go: «Пишите код — не типы».

### Ограничения дженериков

- Нельзя использовать **операции, не гарантированные ограничением** (например, `+` для `any`).
- Нет специализации (как в C++) и нет перегрузки.
- Нет параметров типа у методов (см. выше).
- Нельзя получить `T` как значение времени выполнения без рефлексии (`reflect.TypeFor[T]()` с 1.22).
- Тип-параметр нельзя использовать в `type switch` напрямую; нужно `any(x).(type)`.
- Нет вариантности: `[]Dog` нельзя передать как `[]Animal`, `Stack[int]` и `Stack[int64]` — несвязанные типы.
- Инстанцирование через `[T]` для **generic type aliases** с Go 1.24 разрешено: `type Set[T comparable] = map[T]struct{}`.

---

## 5.5 Стандартная библиотека: slices, maps, cmp

Появились благодаря дженерикам (Go 1.21+) и **заменили** самописные утилиты и старый `sort`:

```go
import ("slices"; "maps"; "cmp")

xs := []int{3, 1, 2}
slices.Sort(xs)                           // [1 2 3]
slices.SortFunc(users, func(a, b User) int {
	return cmp.Or(                         // cmp.Or: первое ненулевое
		cmp.Compare(a.Age, b.Age),
		strings.Compare(a.Name, b.Name),
	)
})
i, ok := slices.BinarySearch(xs, 2)
slices.Contains(xs, 3)
slices.IndexFunc(xs, func(x int) bool { return x > 1 })
slices.Reverse(xs)
slices.Equal(xs, ys)
slices.Compact(xs)                        // удалить подряд идущие дубликаты
ys := slices.Clone(xs)
xs = slices.Insert(xs, 1, 10, 11)
xs = slices.Delete(xs, 0, 2)
mx := slices.Max(xs)

m := map[string]int{"a": 1}
m2 := maps.Clone(m)
maps.Copy(m2, m)
maps.DeleteFunc(m, func(k string, v int) bool { return v < 0 })
maps.Equal(m, m2)
```

`min(a, b, ...)`, `max(...)`, `clear(...)` — встроенные функции (1.21+), работают с любыми упорядоченными типами.

---

## 5.6 Итераторы (range-over-func)

С **Go 1.23** `for ... range` умеет работать с функциями. Итератор — функция, которая **принимает callback `yield`** и вызывает его для каждого элемента; `yield` возвращает `false`, если потребитель хочет остановиться (`break`):

```go
import "iter"

type Seq[V any] func(yield func(V) bool)         // iter.Seq[V]
type Seq2[K, V any] func(yield func(K, V) bool)  // iter.Seq2[K, V]
```

```go
package main

import (
	"fmt"
	"iter"
	"maps"
	"slices"
)

// Генератор последовательности Фибоначчи (бесконечный)
func Fib() iter.Seq[int] {
	return func(yield func(int) bool) {
		a, b := 0, 1
		for {
			if !yield(a) { // потребитель вышел — прекращаем (иначе утечка/бесконечный цикл)
				return
			}
			a, b = b, a+b
		}
	}
}

func Take[T any](seq iter.Seq[T], n int) iter.Seq[T] {
	return func(yield func(T) bool) {
		if n <= 0 { return }
		i := 0
		for v := range seq {
			if !yield(v) { return }
			i++
			if i == n { return }
		}
	}
}

func main() {
	for v := range Take(Fib(), 8) {
		fmt.Print(v, " ") // 0 1 1 2 3 5 8 13
	}
	fmt.Println()

	m := map[string]int{"b": 2, "a": 1, "c": 3}
	keys := slices.Sorted(maps.Keys(m)) // maps.Keys возвращает iter.Seq, а не слайс
	fmt.Println(keys)                   // [a b c]

	for i, v := range slices.All([]string{"x", "y"}) { fmt.Println(i, v) }
	fmt.Println(slices.Collect(maps.Values(m)))
}
```

Функции пакетов:
- `slices.All`, `slices.Values`, `slices.Backward`, `slices.Collect`, `slices.Sorted`, `slices.Chunk`;
- `maps.Keys`, `maps.Values`, `maps.All`, `maps.Collect`, `maps.Insert`.

### Pull-итераторы

`iter.Pull(seq)` превращает «push»-итератор в «pull» (с вызовом `next()` по запросу); под капотом использует корутины рантайма (лёгкая передача управления между двумя «горутинами»):

```go
next, stop := iter.Pull(Fib())
defer stop()
a, _ := next()
b, _ := next()
```

### Что происходит в `for ... range seq`

Компилятор превращает тело цикла в функцию `yield`: `break`, `continue`, `return`, `defer`, `goto` внутри тела корректно транслируются. Итератор-функция — обычный код, она может держать ресурсы (файл, соединение) и закрывать их после цикла через `defer` — это главное удобство по сравнению с каналами (нет горутины и утечек).

---

## 5.7 Практические паттерны

### Generic-хелпер для указателей и опций

```go
func Ptr[T any](v T) *T { return &v }  // с Go 1.26 заменяется на new(v)
```

### Generic-обёртка над sync.Pool / sync.Map

```go
type Pool[T any] struct{ p sync.Pool }

func NewPool[T any](newFn func() T) *Pool[T] {
	return &Pool[T]{p: sync.Pool{New: func() any { return newFn() }}}
}
func (p *Pool[T]) Get() T  { return p.p.Get().(T) }
func (p *Pool[T]) Put(x T) { p.p.Put(x) }
```

### Generic-тип Result / Optional

```go
type Option[T any] struct {
	v  T
	ok bool
}
func Some[T any](v T) Option[T] { return Option[T]{v, true} }
func None[T any]() Option[T]    { return Option[T]{} }
func (o Option[T]) Get() (T, bool) { return o.v, o.ok }
```

(В идиоматичном Go для этого чаще используют `(T, bool)`/`(T, error)`; `Option` нужен лишь в специфичных случаях.)

### Параллельная обработка

```go
func ParallelMap[T, U any](xs []T, workers int, f func(T) U) []U {
	out := make([]U, len(xs))
	var wg sync.WaitGroup
	sem := make(chan struct{}, workers)
	for i, x := range xs {
		sem <- struct{}{}
		wg.Add(1)
		go func() {
			defer wg.Done()
			defer func() { <-sem }()
			out[i] = f(x) // каждая горутина пишет в свой индекс — гонки нет
		}()
	}
	wg.Wait()
	return out
}
```

---

## Контрольные вопросы

1. Зачем нужна тильда `~` в ограничении `~int`?
2. Чем `comparable` отличается от `any`? Что нельзя сравнивать?
3. Как Go реализует дженерики и чем это отличается от C++ и Java?
4. Почему методы не могут иметь собственные параметры типа?
5. Когда интерфейс лучше дженерика?
6. Как работает `yield` в итераторах и что будет, если игнорировать его результат?

Дальше: [06-concurrency.md](06-concurrency.md).
