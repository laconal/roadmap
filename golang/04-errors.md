# 4. Обработка ошибок в Go

В Go **нет исключений** (exceptions) в привычном смысле `try/catch`. Ошибки — это обычные **значения**, которые функции возвращают явно. Это самое обсуждаемое решение языка: оно делает поток управления видимым и предсказуемым, но требует дисциплины и многословно.

---

## 4.1 Интерфейс error

```go
type error interface {
	Error() string
}
```

`error` — встроенный интерфейс из одного метода. Любой тип, реализующий `Error() string`, — ошибка. `nil` означает «ошибки нет».

```go
f, err := os.Open("file.txt")
if err != nil {
	return fmt.Errorf("открытие файла: %w", err)
}
defer f.Close()
```

Идиома `if err != nil { return ..., err }` встречается повсеместно. Правила хорошего тона:

1. **Проверяйте каждую ошибку** (линтер `errcheck` ловит игнорирование).
2. Возвращайте ошибку **последним** результатом.
3. Если ошибка не `nil`, остальные результаты нельзя считать валидными (кроме специально документированных случаев вроде `io.Reader.Read`, где `n > 0` возможен вместе с `err`).
4. Ошибку либо **обрабатывают**, либо **возвращают** (с контекстом) — но **не делают и то и другое** (иначе в логах дубли одной ошибки на каждом уровне).

---

## 4.2 Создание ошибок

```go
import ("errors"; "fmt")

e1 := errors.New("что-то сломалось")          // простая, с фиксированным текстом
e2 := fmt.Errorf("пользователь %d не найден", id) // с форматированием
e3 := fmt.Errorf("загрузка конфига: %w", e1)  // %w — ОБОРАЧИВАЕТ e1 (wrap)
```

Каждый вызов `errors.New` возвращает **уникальное значение** (указатель на структуру), даже при одинаковом тексте: `errors.New("a") != errors.New("a")`.

### Sentinel-ошибки (именованные значения)

Ошибка как экспортируемая переменная пакета, с которой сравнивают:

```go
var ErrNotFound = errors.New("not found")

func Find(id int) (*Item, error) {
	// ...
	return nil, ErrNotFound
}

if errors.Is(err, ErrNotFound) { /* ... */ }
```

Примеры из stdlib: `io.EOF`, `sql.ErrNoRows`, `os.ErrNotExist`, `context.Canceled`, `context.DeadlineExceeded`. Минус: sentinel становится частью публичного API, и вы навсегда с ним связаны.

### Собственные типы ошибок

Когда вызывающему нужны **данные** об ошибке (код, поле, статус):

```go
type ValidationError struct {
	Field string
	Msg   string
}

func (e *ValidationError) Error() string { return e.Field + ": " + e.Msg }

func validate(u User) error {
	if u.Name == "" {
		return &ValidationError{Field: "name", Msg: "пусто"}
	}
	return nil
}
```

---

## 4.3 Оборачивание ошибок (wrapping) — errors.Is / As / Unwrap

С Go 1.13 ошибки образуют **цепочки**. `%w` в `fmt.Errorf` сохраняет исходную ошибку внутри новой:

```go
func loadUser(id int) error {
	if err := db.QueryRow(...).Scan(...); err != nil {
		return fmt.Errorf("loadUser(%d): %w", id, err)
	}
	return nil
}

err := loadUser(5)
fmt.Println(err)                         // loadUser(5): sql: no rows in result set
fmt.Println(errors.Is(err, sql.ErrNoRows)) // true — Is идёт по всей цепочке
fmt.Println(errors.Unwrap(err))          // исходная ошибка (один шаг вглубь)
```

### errors.Is — сравнение со значением

`errors.Is(err, target)` проходит по цепочке, вызывая `Unwrap`, и сравнивает через `==` (или через метод `Is(target error) bool`, если он определён у ошибки).

### errors.As — извлечение по типу

```go
var ve *ValidationError
if errors.As(err, &ve) {          // ищет в цепочке первую ошибку типа *ValidationError
	fmt.Println("поле:", ve.Field) // ve теперь указывает на найденное значение
}
```

Аргумент — **указатель на переменную** целевого типа (для типа ошибки `*ValidationError` это `**ValidationError`). `go vet` проверяет корректность.

### Свой Unwrap

```go
type QueryError struct {
	Query string
	Err   error
}
func (e *QueryError) Error() string { return e.Query + ": " + e.Err.Error() }
func (e *QueryError) Unwrap() error { return e.Err } // даёт участвовать в цепочке
```

### Несколько ошибок: errors.Join и множественный %w

```go
err := errors.Join(err1, err2, err3) // Go 1.20+; сообщение — ошибки через перевод строки
errors.Is(err, err2)                  // true
fmt.Errorf("a: %w, b: %w", e1, e2)    // Go 1.20+: несколько %w
```

Тип с методом `Unwrap() []error` участвует в обходе как «дерево».

### %w или %v?

- `%w` — делает исходную ошибку частью **контракта** (вызывающие смогут `errors.Is/As`).
- `%v` — «разрывает» цепочку: исходная ошибка превращается в текст. Используйте, когда не хотите раскрывать детали реализации (например, ошибку конкретной библиотеки БД).

---

## 4.4 Стиль и паттерны

### Добавляйте контекст

Каждый уровень добавляет, **что именно делал**, без слов вроде «failed to» (они накапливаются): `"open config: %w"` лучше, чем `"failed to open config: %w"`. Итог читается как путь: `server start: load config: open /etc/app.yml: permission denied`.

### Не пишите «ошибка + логирование» на каждом уровне

Логируйте **один раз** — на границе системы (обработчик HTTP, main, воркер). Внутренние слои возвращают обёрнутую ошибку.

### Уменьшение шаблонности

```go
// 1. Накопление ошибки в «объекте» — приём из bufio.Scanner / sql.Rows / bytes.Writer:
type errWriter struct {
	w   io.Writer
	err error
}
func (ew *errWriter) write(p []byte) {
	if ew.err != nil { return }       // после первой ошибки всё игнорируется
	_, ew.err = ew.w.Write(p)
}
// ... ew.write(a); ew.write(b); ew.write(c); if ew.err != nil {...}

// 2. Функция-обёртка для must-случаев инициализации:
re := regexp.MustCompile(`^\d+$`)    // паника при ошибке — допустимо на старте

// 3. Ранние возвраты (guard clauses) вместо вложенных if/else:
func process(x int) error {
	if x < 0 { return ErrNegative }
	if x == 0 { return ErrZero }
	// основная логика без вложенности
	return nil
}
```

### Ошибки и горутины

Из горутины ошибку нельзя «вернуть» вызывающему, её отправляют по каналу или собирают через `errgroup` (см. файл про конкурентность):

```go
g, ctx := errgroup.WithContext(ctx)
g.Go(func() error { return doA(ctx) })
g.Go(func() error { return doB(ctx) })
if err := g.Wait(); err != nil { ... } // первая ненулевая ошибка; ctx отменяется для остальных
```

### defer и ошибки закрытия

```go
func write(path string, data []byte) (err error) {
	f, err := os.Create(path)
	if err != nil { return err }
	defer func() {
		if cerr := f.Close(); err == nil { // не затираем более раннюю ошибку
			err = cerr
		}
	}()
	_, err = f.Write(data)
	return err
}
```

---

## 4.5 error vs panic

| | `error` | `panic` |
|---|---|---|
| Назначение | **ожидаемые** сбои (нет файла, таймаут, невалидный ввод) | **ошибки программиста**, невозможные состояния |
| Кто решает | вызывающий код | никто (аварийное завершение, если нет `recover`) |
| Часть API | да, в сигнатуре | нет, должно быть документировано, если есть |
| Стоимость | значение, дёшево | раскрутка стека, дорого |

Правило: **библиотека не должна паниковать из-за внешних данных**. Паника допустима для: нарушения предусловий (`index out of range` — ваш баг), некорректной инициализации (`MustXxx`), в `init()`. Границы пакета защищают через `recover` и конвертацию в `error`.

---

## 4.6 Ловушки

1. **Typed nil** (см. [03-structs-interfaces.md](03-structs-interfaces.md#37-ловушка-интерфейс-со-значением-nil--nil-интерфейс)): возвращая переменную конкретного типа-указателя как `error`, можно получить «не-nil» интерфейс. Всегда возвращайте литерал `nil`.
2. **Сравнение `err == ErrX`** ломается, как только кто-то обернёт ошибку. Всегда `errors.Is`.
3. **Приведение типа `err.(*MyErr)`** не проходит цепочку — используйте `errors.As`.
4. **Затенение `err`** в блоках с `:=`: внутренний `err` не виден снаружи.
5. **Строковое сравнение** `err.Error() == "..."` — хрупко, не делайте.
6. **Потеря ошибки в `defer`**: `defer f.Close()` игнорирует результат — для записи обрабатывайте явно.
7. **Ошибки в `for`-цикле горутин**: нужно собирать/передавать (канал, errgroup), иначе потеряются.
8. **Игнорирование `io.EOF`**: `io.EOF` — штатный конец потока, а не сбой; `Read` может вернуть `n > 0` вместе с `EOF`.

---

## 4.7 Полный пример: HTTP-слой маппит ошибки домена

```go
package main

import (
	"errors"
	"fmt"
	"net/http"
)

var (
	ErrNotFound   = errors.New("not found")
	ErrForbidden  = errors.New("forbidden")
)

type ValidationError struct{ Field string }

func (e *ValidationError) Error() string { return "invalid " + e.Field }

func getUser(id int) error {
	switch id {
	case 0:
		return &ValidationError{Field: "id"}
	case 1:
		return fmt.Errorf("getUser(%d): %w", id, ErrNotFound)
	case 2:
		return fmt.Errorf("getUser(%d): %w", id, ErrForbidden)
	}
	return nil
}

func statusOf(err error) int {
	var ve *ValidationError
	switch {
	case err == nil:
		return http.StatusOK
	case errors.Is(err, ErrNotFound):
		return http.StatusNotFound
	case errors.Is(err, ErrForbidden):
		return http.StatusForbidden
	case errors.As(err, &ve):
		return http.StatusBadRequest
	default:
		return http.StatusInternalServerError
	}
}

func main() {
	for id := 0; id < 4; id++ {
		err := getUser(id)
		fmt.Printf("id=%d status=%d err=%v\n", id, statusOf(err), err)
	}
}
```

---

## Контрольные вопросы

1. Почему в Go нет `try/catch` и какие у этого плюсы и минусы?
2. Чем `errors.Is` отличается от `==`, а `errors.As` — от приведения типа?
3. Когда использовать `%w`, а когда `%v`?
4. Как правильно обрабатывать ошибку `Close()` у файла, в который писали?
5. Когда допустим `panic`, а когда нужно возвращать `error`?
6. Почему не стоит и логировать, и возвращать ошибку на каждом уровне?

Дальше: [05-generics.md](05-generics.md).
