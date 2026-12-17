# 3. Структуры, методы и интерфейсы

В Go **нет классов и наследования**. Вместо них три простых механизма:

1. **struct** — составной тип данных (набор полей);
2. **методы** — функции, привязанные к любому именованному типу;
3. **интерфейсы** — набор методов, реализуемый **неявно** (структурная типизация).

Плюс **встраивание** (embedding) как способ композиции. Из этих кирпичей строится всё ООП-подобное поведение в Go.

---

## 3.1 Структуры (struct)

```go
type Person struct {
	Name string
	Age  int
	email string // приватное поле (строчная буква)
}

// Создание
p1 := Person{Name: "Анна", Age: 30}     // по именам полей (рекомендуется)
p2 := Person{"Борис", 25, "b@x.io"}     // позиционно (хрупко: ломается при добавлении поля)
var p3 Person                            // все поля — нулевые значения
p4 := &Person{Name: "Вера"}              // указатель на структуру
p5 := new(Person)                        // то же, что &Person{}

p1.Age++                                 // доступ к полю через точку
p4.Age = 40                              // для указателя — то же самое (авторазыменование)
```

### Свойства

- Структура — **значение**: присваивание, передача в функцию, возврат — **копируют** все поля (в том числе вложенные структуры и массивы).
- Структуры **сравнимы** `==`, если все поля сравнимы (нельзя, если есть слайс, map или func). Это даёт возможность использовать их как ключи `map`.
- Пустая структура `struct{}` занимает **0 байт**. Используется для `map[T]struct{}` (множество) и `chan struct{}` (сигнальный канал).
- Анонимные структуры удобны в тестах и однократном использовании:

```go
point := struct{ X, Y int }{1, 2}
tests := []struct {
	name string
	in   int
	want int
}{
	{"zero", 0, 0},
	{"one", 1, 1},
}
```

### Теги полей (struct tags)

Строковые метаданные, читаемые через рефлексию (reflect). Типичные потребители — `encoding/json`, `db`-мапперы, валидаторы:

```go
type User struct {
	ID        int       `json:"id"`
	Name      string    `json:"name"`
	Password  string    `json:"-"`                  // не сериализовать
	Nickname  string    `json:"nickname,omitempty"` // пропустить, если пустое
	CreatedAt time.Time `json:"created_at,omitzero"` // Go 1.24+: пропустить нулевое значение
}
```

Сериализуются только **экспортируемые** (заглавные) поля — рефлексия не видит приватные.

### Выравнивание и размер структуры

Компилятор выравнивает (align — размещает по адресу, кратному размеру типа) поля, вставляя **padding** (байты-заполнители). Порядок полей влияет на размер:

```go
type A struct { // 24 байта
	a bool   // 1 + 7 padding
	b int64  // 8
	c bool   // 1 + 7 padding
}
type B struct { // 16 байт
	b int64  // 8
	a bool   // 1
	c bool   // 1 + 6 padding
}
```

Для типов, которых миллионы в памяти, имеет смысл упорядочивать поля по убыванию размера (линтер `fieldalignment`). `unsafe.Sizeof(x)` показывает размер.

---

## 3.2 Методы

Метод — функция со специальным параметром — **получателем** (receiver), записывается перед именем. Методы можно определять для **любого именованного типа, объявленного в том же пакете** (не только структур): `type Celsius float64`, `type IntSlice []int`, `type HandlerFunc func(...)`.

```go
type Rect struct{ W, H float64 }

func (r Rect) Area() float64 { return r.W * r.H }        // value receiver: получает КОПИЮ
func (r *Rect) Scale(k float64) { r.W *= k; r.H *= k }   // pointer receiver: получает адрес

r := Rect{2, 3}
fmt.Println(r.Area())  // 6
r.Scale(2)             // компилятор сам берёт (&r).Scale(2), если r — адресуемая переменная
fmt.Println(r)         // {4 6}
```

### Value или pointer receiver?

Используйте **указатель**, если:
- метод должен изменять получателя;
- структура большая (избегаем копирования);
- структура содержит `sync.Mutex` или другие поля, которые **нельзя копировать** (`go vet` предупреждает: `copylocks`);
- для согласованности: если хотя бы один метод типа с указателем — делайте все с указателем.

Используйте **значение** для небольших неизменяемых типов (`time.Time`, точки, деньги), а также для встроенных числовых/строковых типов.

### Method sets (наборы методов) — важное правило

| Тип значения | Какие методы входят в его method set |
|---|---|
| `T` | только методы с получателем `T` |
| `*T` | методы с получателем `T` **и** `*T` |

Это влияет на реализацию интерфейсов:

```go
type Scaler interface{ Scale(float64) }

var s Scaler = &Rect{1, 1} // OK: *Rect имеет метод Scale
// var s2 Scaler = Rect{1, 1} // ОШИБКА: Rect не реализует Scaler (Scale имеет pointer receiver)
```

Причина: значение в интерфейсе может быть не адресуемо, и взять его адрес для вызова pointer-метода было бы нельзя.

### nil-получатель

Метод с pointer receiver можно вызывать на `nil`-указателе — если внутри нет разыменования. Это используют намеренно (например, `(*Tree)(nil).Len()` возвращает 0):

```go
type Node struct{ next *Node; val int }
func (n *Node) Len() int {
	if n == nil { return 0 }
	return 1 + n.next.Len()
}
```

---

## 3.3 Конструкторы

В Go нет конструкторов в языке. Принято писать функции `NewXxx`, возвращающие готовый объект:

```go
func NewServer(addr string) *Server {
	return &Server{addr: addr, clients: make(map[string]*Client)}
}
```

Идиома: **сделай нулевое значение полезным**, чтобы конструктор был не нужен (`sync.WaitGroup`, `bytes.Buffer`, `strings.Builder`). Если без инициализации (например, `map`) объект неработоспособен — конструктор нужен, и тип стоит документировать как «используйте NewXxx».

---

## 3.4 Встраивание (embedding) — композиция вместо наследования

Если в структуре указать тип **без имени поля**, он **встраивается**, а его поля и методы «повышаются» (promoted) до внешнего типа:

```go
type Animal struct{ Name string }
func (a Animal) Speak() string { return a.Name + " издаёт звук" }

type Dog struct {
	Animal         // встроенное поле
	Breed string
}

d := Dog{Animal: Animal{Name: "Рекс"}, Breed: "овчарка"}
fmt.Println(d.Name)    // повышенное поле: d.Animal.Name
fmt.Println(d.Speak()) // повышенный метод
```

**Это не наследование.** Нет полиморфизма по типу родителя:

```go
func feed(a Animal) {}
// feed(d)    // ОШИБКА: Dog — не Animal
feed(d.Animal) // нужно явно
```

Отличия от наследования:
- Внешний тип может «переопределить» (shadow) метод: `func (d Dog) Speak() string`, а старый доступен как `d.Animal.Speak()`.
- Вызов `d.Speak()` внутри `Animal.Speak` всегда вызывает метод `Animal` — **нет виртуальной диспетчеризации** по внешнему типу (у встроенного значения нет знания о том, во что оно встроено).
- Встраивание **интерфейса** в структуру — приём для частичной реализации и декорирования:

```go
type loggingReader struct {
	io.Reader // встраиваем интерфейс: все его методы доступны
	n int
}
func (l *loggingReader) Read(p []byte) (int, error) { // переопределяем только Read
	n, err := l.Reader.Read(p)
	l.n += n
	return n, err
}
```

- Встраивание указателя `*Animal` допустимо; тогда повышаются методы обоих наборов, но по `nil` будет паника при доступе к полям.
- Конфликт имён на одной глубине (два встроенных типа с методом `Speak`) — ошибка только при **использовании** неоднозначного имени.
- Частая ловушка: встраивание `sync.Mutex` делает `Lock/Unlock` частью публичного API вашего типа. Часто лучше именованное приватное поле `mu sync.Mutex`.

---

## 3.5 Интерфейсы

**Интерфейс** — это тип, описывающий набор методов. Тип реализует интерфейс **неявно** — автоматически, если у него есть все нужные методы. Ключевого слова `implements` нет (это *структурная типизация*, близка к «duck typing» Python, но проверяется на этапе компиляции).

```go
type Shape interface {
	Area() float64
	Perimeter() float64
}

type Circle struct{ R float64 }
func (c Circle) Area() float64      { return math.Pi * c.R * c.R }
func (c Circle) Perimeter() float64 { return 2 * math.Pi * c.R }

type Square struct{ A float64 }
func (s Square) Area() float64      { return s.A * s.A }
func (s Square) Perimeter() float64 { return 4 * s.A }

func printInfo(s Shape) { fmt.Printf("%.2f %.2f\n", s.Area(), s.Perimeter()) }

printInfo(Circle{1})
printInfo(Square{2})
```

Преимущества неявной реализации:
- Интерфейс можно объявить **на стороне потребителя**, уже после того, как тип был написан (в том числе для типов из чужих пакетов). Нет циклических зависимостей «реализация ↔ интерфейс».
- Интерфейсы получаются маленькими, из 1–3 методов.

### Золотые правила

- **«Accept interfaces, return structs»** — принимайте интерфейсы в параметрах, возвращайте конкретные типы.
- **Чем больше интерфейс, тем слабее абстракция** (Роб Пайк). Образец — `io.Reader` из одного метода: `Read(p []byte) (n int, err error)`.
- Объявляйте интерфейс там, где он **используется**, а не там, где реализуется; не создавайте интерфейс «на всякий случай» для каждой структуры.
- Проверка реализации на этапе компиляции:

```go
var _ Shape = (*Circle)(nil)  // не скомпилируется, если *Circle перестанет реализовывать Shape
```

### Композиция интерфейсов

```go
type ReadWriter interface {
	Reader
	Writer
}
```

### Пустой интерфейс и any

`interface{}` (с Go 1.18 синоним `any`) — интерфейс без методов, ему удовлетворяет любой тип. Так работает `fmt.Println(a ...any)`. Но тип информации теряется, поэтому использовать `any` нужно экономно (с 1.18 для обобщённого кода есть дженерики).

---

## 3.6 Утверждение типа и type switch

```go
var i any = "строка"

s := i.(string)       // утверждение типа; panic, если там не string
s, ok := i.(string)   // безопасно: ok == false, если тип другой
n, ok := i.(int)      // n == 0, ok == false

// Проверка на реализацию интерфейса:
if st, ok := i.(fmt.Stringer); ok {
	fmt.Println(st.String())
}

// Переключение по типам:
func describe(i any) string {
	switch v := i.(type) {
	case nil:
		return "nil"
	case int, int64:
		return fmt.Sprintf("целое %v", v)
	case string:
		return "строка длиной " + strconv.Itoa(len(v))
	case []int:
		return fmt.Sprintf("слайс из %d", len(v))
	case error:
		return "ошибка: " + v.Error()
	case func() string:
		return v()
	default:
		return fmt.Sprintf("неизвестный %T", v)
	}
}
```

Идиома расширения возможностей: приведение интерфейса к **более богатому**. Например, `http.ResponseWriter` может реализовывать ещё и `http.Flusher`:

```go
if f, ok := w.(http.Flusher); ok { f.Flush() }
```

---

## 3.7 Ловушка: интерфейс со значением nil ≠ nil-интерфейс

Значение интерфейса — это пара **(динамический тип, значение)**. Интерфейс равен `nil`, только если **оба** элемента пусты.

```go
type MyErr struct{}
func (*MyErr) Error() string { return "my error" }

func mayFail() error {
	var e *MyErr = nil // типизированный nil-указатель
	return e           // в интерфейс error упаковывается пара (*MyErr, nil) — это НЕ nil!
}

func main() {
	err := mayFail()
	fmt.Println(err == nil) // false !!!
}
```

Правильно — возвращать `nil` явно:

```go
func mayFail() error {
	var e *MyErr
	if cond { e = &MyErr{} }
	if e != nil { return e }
	return nil
}
```

Эта ошибка — одна из самых популярных на собеседованиях. Механику см. в файле про внутренности (`iface` и `eface`).

---

## 3.8 Важнейшие интерфейсы стандартной библиотеки

| Интерфейс | Метод(ы) | Где встречается |
|---|---|---|
| `error` | `Error() string` | везде, обработка ошибок |
| `fmt.Stringer` | `String() string` | `fmt` печатает через него `%v` и `%s` |
| `io.Reader` | `Read(p []byte) (int, error)` | файлы, сеть, буферы |
| `io.Writer` | `Write(p []byte) (int, error)` | файлы, сеть, логи |
| `io.Closer` | `Close() error` | ресурсы |
| `sort.Interface` | `Len, Less, Swap` | старая сортировка (теперь `slices.Sort`) |
| `http.Handler` | `ServeHTTP(w, r)` | веб-серверы |
| `context.Context` | `Deadline, Done, Err, Value` | отмена и дедлайны |
| `json.Marshaler` | `MarshalJSON() ([]byte, error)` | кастомная сериализация |
| `encoding.TextMarshaler` | `MarshalText()` | текстовые представления |
| `sql.Scanner / driver.Valuer` | `Scan`, `Value` | БД |

Сила интерфейсов — в композиции:

```go
// Копирование из любого источника в любой приёмник, без загрузки всего в память:
n, err := io.Copy(dst, src)

// Цепочка декораторов: файл → gzip → хэш
f, _ := os.Open("data.gz")
gz, _ := gzip.NewReader(f)
h := sha256.New()
io.Copy(h, gz) // h — это io.Writer
```

---

## 3.9 Пример: «enum» со Stringer

```go
package main

import "fmt"

type State int

const (
	Idle State = iota
	Running
	Stopped
)

var stateNames = [...]string{"Idle", "Running", "Stopped"}

func (s State) String() string {
	if s < 0 || int(s) >= len(stateNames) {
		return fmt.Sprintf("State(%d)", int(s))
	}
	return stateNames[s]
}

func main() {
	var s State = Running
	fmt.Println(s)           // Running — fmt нашёл метод String()
	fmt.Printf("%d %v\n", s, s) // 1 Running
	fmt.Println(State(7))    // State(7)
}
```

Для больших перечислений код `String()` генерируют: `go run golang.org/x/tools/cmd/stringer -type=State`.

---

## 3.10 Пример: DI через интерфейсы и тестирование

```go
package main

import "fmt"

// Потребитель определяет нужный ему интерфейс.
type UserStore interface {
	Get(id int) (string, error)
}

type Service struct{ store UserStore }

func (s Service) Greet(id int) string {
	name, err := s.store.Get(id)
	if err != nil {
		return "Привет, незнакомец"
	}
	return "Привет, " + name
}

// Боевая реализация
type MemStore map[int]string

func (m MemStore) Get(id int) (string, error) {
	if n, ok := m[id]; ok {
		return n, nil
	}
	return "", fmt.Errorf("user %d not found", id)
}

// Мок для теста — без библиотек, просто структура
type fakeStore struct{}

func (fakeStore) Get(int) (string, error) { return "Тест", nil }

func main() {
	fmt.Println(Service{MemStore{1: "Анна"}}.Greet(1))
	fmt.Println(Service{MemStore{}}.Greet(2))
	fmt.Println(Service{fakeStore{}}.Greet(99))
}
```

Благодаря неявным интерфейсам моки пишутся вручную в несколько строк, а `Service` ничего не знает о конкретной БД.

---

## 3.11 ООП в Go: сводная таблица

| Концепция ООП | Как делается в Go |
|---|---|
| Класс | `struct` + методы |
| Конструктор | функция `NewXxx` или нулевое значение |
| Инкапсуляция | регистр первой буквы, уровень пакета; `internal/` для скрытия пакетов |
| Наследование | **нет**; композиция + встраивание |
| Полиморфизм | интерфейсы (динамическая диспетчеризация), дженерики (статическая) |
| Абстрактные классы | интерфейс + структура с реализацией по умолчанию (встраивание) |
| Перегрузка методов/операторов | **нет** |
| Исключения | **нет**; `error` как значение, `panic` для фатальных случаев |
| Деструктор | **нет**; `defer`, `Close()`, финализаторы / `runtime.AddCleanup` (редко) |
| Статические методы | обычные функции пакета |
| Синглтон | переменная пакета, `sync.Once` |

---

## Контрольные вопросы

1. Когда выбирать pointer receiver, а когда value receiver?
2. Что такое method set и почему `Rect` не удовлетворяет интерфейсу, если у `Scale` pointer receiver?
3. Чем встраивание отличается от наследования? Что будет, если «внутренний» метод вызывает другой метод, который «переопределён» во внешнем типе?
4. Почему `err == nil` может быть `false`, хотя вернули `nil`-указатель?
5. Почему интерфейсы в Go принято объявлять на стороне потребителя?
6. Зачем нужна строка `var _ Shape = (*Circle)(nil)`?

Дальше: [04-errors.md](04-errors.md).
