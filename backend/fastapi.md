# Backend Frameworks (FastAPI)

Писать `@app.get(...)` эндпоинты (endpoint — конечная точка API, обрабатывающая конкретный URL и HTTP-метод) можно и без понимания фреймворка, но для отладки, производительности и чистой структуры важно знать, что происходит внутри: как строится request lifecycle (жизненный цикл запроса) на уровне ASGI (см. ниже), как работает DI изнутри, где правильно валидировать данные и обрабатывать ошибки. Это углублённая версия с внутренностями и нюансами. Каждый специальный термин поясняется в скобках при первом использовании.

## Dependency Injection (DI — внедрение зависимостей) — углублённо

### Как FastAPI строит дерево зависимостей

При регистрации эндпоинта FastAPI через `inspect.signature()` (встроенный механизм Python для анализа сигнатуры функции — её параметров и аннотаций типов во время выполнения, "интроспекция") анализирует сигнатуру функции и рекурсивно строит **дерево зависимостей**: если `get_current_user` зависит от `get_db`, а эндпоинт зависит от `get_current_user`, FastAPI разворачивает это в граф (структуру из узлов и связей между ними) и определяет порядок разрешения (от "листьев" графа — зависимостей без своих зависимостей — к "корню", то есть самому эндпоинту).

```python
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    ...

def require_admin(user: User = Depends(get_current_user)) -> User:
    ...

@app.get("/admin/stats")
def admin_stats(admin: User = Depends(require_admin)):
    # граф разрешения: get_db -> get_current_user -> require_admin -> admin_stats
    ...
```

### Кэширование зависимостей в рамках запроса

Если одна и та же callable-зависимость (вызываемая функция/класс, переданная в `Depends(...)`) встречается несколько раз в дереве зависимостей одного запроса, FastAPI вызывает её **только один раз** и кэширует результат на время обработки этого конкретного запроса (кэш-ключ — сама callable-функция). Это предотвращает, например, повторное открытие сессии БД (соединения с базой данных для выполнения запросов), если и `get_current_user`, и другая часть эндпоинта независимо друг от друга запрашивают `get_db`.

```python
@app.get("/report")
def report(
    user: User = Depends(get_current_user),   # внутри использует get_db
    db: Session = Depends(get_db),             # тот же вызов get_db, что и выше — вернёт закэшированный результат
):
    # user и db используют одну и ту же сессию, а не две разные
    ...
```

Чтобы отключить кэш для конкретного случая (например, нужна гарантированно новая, отдельная транзакция):

```python
Depends(get_db, use_cache=False)
```

### Sync (синхронные) vs async (асинхронные) зависимости

Если зависимость объявлена как обычная `def` (синхронная функция — выполняется от начала до конца без возможности "уступить" управление другому коду посередине), FastAPI выполняет её в thread pool (пуле потоков ОС, через `anyio.to_thread.run_sync`), чтобы не блокировать event loop (цикл событий — центральный диспетчер асинхронного выполнения, подробнее см. [[py-08-asyncio]]) — точно так же, как с handler'ами (обработчиками запросов). Если зависимость `async def` — выполняется напрямую в event loop. Смешивание в одном дереве допустимо: часть зависимостей может быть sync, часть — async.

### `Annotated` — современный способ объявления зависимостей

```python
from typing import Annotated

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]

@app.get("/users/{user_id}")
def get_user(user_id: int, db: DbSession, user: CurrentUser):
    ...
```

`Annotated` — стандартная конструкция Python для "прикрепления" дополнительных метаданных к типу, не меняя сам тип. Это избавляет от повторения `Depends(...)` в каждой сигнатуре функции и делает такие типы переиспользуемыми, как обычные псевдонимы типов (type aliases) — текущая рекомендуемая практика (вместо `db: Session = Depends(get_db)`, повторяемого в каждом эндпоинте отдельно).

### Классы как зависимости

```python
class Pagination:  # pagination — постраничная разбивка результата
    def __init__(self, page: int = 1, size: int = 20):
        self.offset = (page - 1) * size
        self.limit = size

@app.get("/items")
def list_items(pagination: Pagination = Depends()):
    # FastAPI вызывает Pagination(page=..., size=...), доставая page/size из query-параметров запроса
    ...
```

Класс как зависимость позволяет сгруппировать несколько связанных query/path-параметров (параметров из строки запроса/URL-пути) в один объект с собственной валидацией, не создавая отдельную функцию-обёртку для этого.

### `Security()` и OAuth2-скоупы (scopes)

`Security()` — специализация `Depends()` для аутентификации (проверки личности пользователя), которая дополнительно умеет работать со **scopes** (областями прав доступа протокола OAuth2 — стандарта авторизации) и корректно отражает это в автогенерируемой OpenAPI-схеме (описании API, см. ниже):

```python
from fastapi.security import OAuth2PasswordBearer, SecurityScopes

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", scopes={"items:read": "Read items", "items:write": "Write items"})

def get_current_user(security_scopes: SecurityScopes, token: str = Depends(oauth2_scheme)) -> User:
    payload = decode_token(token)
    token_scopes = payload.get("scopes", [])
    for scope in security_scopes.scopes:
        if scope not in token_scopes:
            raise HTTPException(status_code=403, detail="Not enough permissions")
    return fetch_user(payload["sub"])

@app.get("/items")
def list_items(user: User = Security(get_current_user, scopes=["items:read"])):
    ...
```

### Dependency Injection контейнеры vs встроенный `Depends`

Встроенный DI FastAPI привязан к HTTP-запросу (request-scoped — живёт ровно в рамках обработки одного запроса). Для сложных приложений с application-wide (на уровне всего приложения) синглтонами (объектами, существующими в единственном экземпляре на весь процесс — конфигурация, пул соединений, клиенты внешних сервисов) иногда используют отдельные DI-контейнеры (например, библиотеку `dependency-injector`), которые дают явные **scopes** (области видимости — singleton/factory/request-scoped) и управление lifecycle (жизненным циклом объекта: когда создаётся, когда уничтожается) вне контекста одного запроса — это более явная альтернатива хранению глобальных зависимостей в `app.state` (объекте, прикреплённом к приложению и живущем всё время его работы).

---

## Middleware (промежуточный слой обработки запроса) — углублённо

### ASGI-протокол: что middleware реально оборачивает

**ASGI (Asynchronous Server Gateway Interface — асинхронный интерфейс взаимодействия сервера с приложением)** — стандарт, по которому веб-сервер (например, Uvicorn) передаёт запросы Python-приложению. ASGI-приложение — это асинхронная вызываемая функция с сигнатурой `async def app(scope, receive, send)`:
- `scope` — словарь с метаданными запроса (метод, путь, заголовки, тип соединения — `http`/`websocket`/`lifespan`).
- `receive` — асинхронная функция для получения событий (тело запроса, порции данных при потоковой передаче).
- `send` — асинхронная функция для отправки событий ответа (заголовки, тело, сигнал завершения).

Middleware в "чистом" ASGI-виде — это обёртка над этой тройкой функций:

```python
class RawASGIMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            # можно модифицировать scope до вызова следующего слоя обработки
            ...
        await self.app(scope, receive, send)
```

### `BaseHTTPMiddleware` и его ограничения

FastAPI/Starlette (легковесный ASGI-фреймворк, на котором построен FastAPI) предоставляет более высокоуровневый `BaseHTTPMiddleware` (`@app.middleware("http")`), который удобнее писать (`async def middleware(request, call_next)`), но имеет известное архитектурное ограничение: он **буферизует** (накапливает в памяти целиком, прежде чем передать дальше) весь ответ, что может сломать потоковые ответы (`StreamingResponse` — ответ, отправляемый клиенту порциями по мере готовности, а не весь сразу) и влияет на поведение `BackgroundTasks` (фоновых задач, см. ниже), запущенных глубже в стеке обработки (они могут не успеть корректно выполниться в edge-кейсах — редких граничных ситуациях — при возникновении исключений). Для высоконагруженных или потоковых сценариев рекомендуется писать middleware на чистом ASGI-уровне напрямую.

### Встроенные middleware

```python
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

app.add_middleware(CORSMiddleware, allow_origins=["https://example.com"], allow_credentials=True)
app.add_middleware(GZipMiddleware, minimum_size=1000)  # сжимает ответы больше 1000 байт алгоритмом gzip
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["example.com", "*.example.com"])
```

**CORS (Cross-Origin Resource Sharing — совместное использование ресурсов между разными источниками)** и preflight-запросы: при "непростом" межсайтовом запросе (например, с заголовком `Content-Type: application/json` или кастомными заголовками) браузер сначала отправляет **preflight**-запрос методом `OPTIONS` ("предварительная проверка") с вопросом "разрешён ли мне такой запрос", и только после положительного ответа с нужными заголовками `Access-Control-Allow-*` отправляет настоящий запрос. `CORSMiddleware` обрабатывает эту логику автоматически — без него preflight-запрос получит `404` (так как метод `OPTIONS` не зарегистрирован явно ни на одном маршруте), и браузер заблокирует отправку реального запроса.

### Порядок регистрации — "луковица" (onion)

```python
app.add_middleware(MiddlewareA)
app.add_middleware(MiddlewareB)
# порядок выполнения на входе запроса: B -> A -> handler
# порядок на выходе (для ответа):      handler -> A -> B
```

Middleware, добавленный **последним**, оказывается **снаружи** всех остальных ("луковица" — слои оборачивают друг друга, как слои луковицы) — это важно, когда порядок выполнения имеет значение (например, middleware, измеряющий время обработки запроса, должен быть самым внешним слоем, чтобы учитывать полное время, включая работу всех остальных middleware).

---

## Request lifecycle (жизненный цикл запроса) — углублённо

### Полный путь запроса с учётом инфраструктуры

1. **Nginx/Load Balancer** (балансировщик нагрузки — распределяет запросы между несколькими серверами) — терминирует (расшифровывает) TLS (Transport Layer Security — протокол шифрования соединения), проксирует запрос на backend.
2. **Gunicorn** (опционально, как process manager — менеджер процессов) запускает несколько **Uvicorn worker-процессов** (рабочих процессов).
3. Каждый **Uvicorn worker** — это отдельный процесс операционной системы с собственным event loop (на базе `uvloop` — реализации event loop, написанной на Cython — расширении Python, компилируемом в C, для максимальной скорости, на основе библиотеки `libuv`, значительно быстрее стандартного `asyncio` event loop).
4. ASGI-сервер (Uvicorn) разбирает (парсит) HTTP/1.1 или HTTP/2, формирует `scope`/`receive`/`send` (см. выше про ASGI) и передаёт запрос в приложение.
5. Проход через стек middleware → роутинг (определение, какому handler'у передать запрос, по Starlette) → разрешение зависимостей → валидация данных через Pydantic → выполнение handler'а → сериализация (преобразование Python-объекта в JSON) согласно `response_model` → обратный проход middleware → отправка ответа клиенту.

### Почему несколько worker-процессов, а не потоков

Каждый Uvicorn worker — **отдельный процесс** (не поток в рамках одного процесса), так как один процесс с одним event loop может обработать очень много конкурентных (одновременно находящихся "в работе", хотя и не параллельно в точном смысле) I/O-bound (ограниченных скоростью ввода-вывода, а не вычислений) запросов, но использует только одно ядро процессора для самого выполнения Python-кода (из-за GIL — см. [[py-09-parallelism]]). Поэтому типичный production-запуск использует несколько процессов:

```bash
gunicorn app.main:app -k uvicorn.workers.UvicornWorker -w 4  # 4 процесса под 4 ядра CPU
```

Каждый worker **не делит память** с другими процессами — отсюда важное следствие: **состояние в оперативной памяти одного процесса (кэш в глобальной переменной, rate-limiter — ограничитель частоты запросов — на обычном `dict` в памяти) не будет общим между воркерами**. Запрос A может попасть в worker 1, а запрос B от того же клиента — в worker 2, у которого будет свой, независимый кэш/счётчик. Для состояния, которое должно быть общим для всех воркеров, нужно внешнее хранилище (например, Redis).

### Graceful shutdown (плавная остановка)

При получении сигнала `SIGTERM` (стандартный сигнал ОС, запрашивающий корректное завершение процесса; например, при деплое/перезапуске) Uvicorn/Gunicorn должен корректно завершить обработку уже начатых запросов, прежде чем остановиться, и для этого полезен блок кода `lifespan` после `yield` (см. ниже — освобождение пула соединений) и настройка `--timeout-graceful-shutdown` (сколько секунд ждать завершения активных запросов перед принудительной остановкой). Без этого резкая остановка во время активных запросов приводит к обрывам соединений у клиентов.

---

## Pydantic и валидация — углублённо

### `model_validator` и порядок валидации

```python
from pydantic import BaseModel, model_validator

class DateRange(BaseModel):
    start_date: date
    end_date: date

    @model_validator(mode="after")  # выполняется ПОСЛЕ валидации отдельных полей модели
    def check_dates(self) -> "DateRange":
        if self.start_date > self.end_date:
            raise ValueError("start_date must be before end_date")
        return self
```

`mode="before"` даёт доступ к "сырым" входным данным (до приведения типов — например, строка ещё не превращена в `date`) — полезно для предобработки (например, нормализация строки до парсинга). `mode="after"` работает уже с полностью валидированной моделью — подходит для проверок, зависящих сразу от нескольких полей (как в примере выше — межполевая валидация, которую невозможно выразить через `field_validator` одного отдельного поля).

### `computed_field` — вычисляемые поля в сериализации

```python
from pydantic import BaseModel, computed_field

class Order(BaseModel):
    price: float
    quantity: int

    @computed_field
    @property
    def total(self) -> float:
        return self.price * self.quantity
```

`total` не принимается на вход при создании объекта модели, но попадает в сериализованный (преобразованный в JSON) ответ — удобно для производных (вычисляемых из других полей) значений, которые API должен вернуть клиенту, но не принимать от него на входе.

### Discriminated Unions (дискриминируемые объединения типов) — полиморфные схемы

```python
from typing import Literal, Union
from pydantic import BaseModel, Field

class CardPayment(BaseModel):
    type: Literal["card"]
    card_number: str

class PaypalPayment(BaseModel):
    type: Literal["paypal"]
    email: str

class PaymentRequest(BaseModel):
    payment: Union[CardPayment, PaypalPayment] = Field(discriminator="type")
```

Поле `type` служит "дискриминатором" (различителем): Pydantic использует его значение, чтобы сразу выбрать правильную модель для валидации входных данных, вместо того чтобы перебирать весь `Union` (объединение возможных типов) по очереди (что медленнее и может давать неоднозначные или неверные ошибки при похожих по структуре схемах). Это ключевой паттерн для API, принимающих разные "формы" одного ресурса (разные типы платежей, разные типы событий в webhook — HTTP-уведомлении о событии, отправляемом одним сервисом другому).

### Strict (строгий) vs lax (нестрогий) режим

По умолчанию Pydantic v2 в "lax"-режиме делает разумные приведения типов (например, строка `"123"` автоматически превращается в `int(123)` для поля типа `int`). В `strict`-режиме такие приведения запрещены:

```python
class StrictModel(BaseModel):
    model_config = {"strict": True}
    age: int

StrictModel(age="25")  # ValidationError в strict-режиме, хотя в lax-режиме это сработало бы без ошибки
```

Strict-режим полезен для внутренних API между доверенными сервисами, где неявные приведения типов могут маскировать ошибки сериализации на стороне отправителя данных.

### `pydantic-settings` — конфигурация приложения

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    database_url: str
    redis_url: str
    debug: bool = False

    model_config = {"env_file": ".env"}

settings = Settings()  # автоматически читает переменные окружения / файл .env с валидацией типов
```

Даёт валидацию конфигурации уже на старте приложения (если обязательная переменная окружения отсутствует — приложение не запустится с понятной ошибкой сразу, а не упадёт посреди обработки какого-то запроса в произвольный момент позже).

### Почему Pydantic v2 быстрее

Pydantic v2 переписал основной движок валидации на языке Rust (`pydantic-core`), а Python-слой остался только "тонкой" обёрткой API (интерфейса для использования из кода). Это даёт прирост производительности в 5-50 раз по сравнению с v1 на типичных операциях валидации/сериализации — что существенно, учитывая, что в FastAPI Pydantic работает на **каждом** запросе (валидация входящих данных + сериализация исходящего ответа).

---

## Exception handlers (обработчики исключений) — углублённо

### Порядок резолюции обработчиков

FastAPI ищет обработчик для возникшего исключения сначала по точному классу, а если не находит — поднимается по иерархии наследования (от конкретного класса к его родителям) до первого зарегистрированного предка:

```python
@app.exception_handler(AppError)        # общий обработчик для ВСЕХ подклассов AppError
async def app_error_handler(request, exc): ...

@app.exception_handler(NotFoundError)   # более специфичный — перекрывает общий именно для NotFoundError
async def not_found_handler(request, exc): ...
```

Если брошено исключение `NotFoundError(AppError)` — сработает именно `not_found_handler`, как более специфичный зарегистрированный обработчик; остальные подклассы `AppError`, для которых нет своего отдельного обработчика, попадут в общий `app_error_handler`.

### Переопределение стандартных обработчиков

```python
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler

@app.exception_handler(RequestValidationError)
async def custom_validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"error": "validation_failed", "fields": exc.errors()},
    )
```

Полезно для приведения формата ошибок к единому контракту API — например, к стандарту [RFC 9457 Problem Details](https://www.rfc-editor.org/rfc/rfc9457) (в 2023 году заменил более старый RFC 7807) (формализованная структура описания ошибок с полями `type`, `title`, `status`, `detail`), чтобы все эндпоинты возвращали ошибки в одном и том же формате, независимо от того, это ошибка валидации Pydantic, доменная (бизнес-уровня) ошибка или непойманное исключение где-либо в коде.

---

## Background Tasks (фоновые задачи) — углублённо

### Риски совместного использования ресурсов запроса

```python
@app.post("/orders")
def create_order(order: OrderCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    create_order_in_db(db, order)
    background_tasks.add_task(send_confirmation_email, db, order.id)  # опасно: передаётся db-сессия запроса
    return {"status": "created"}
```

**Проблема**: сессия БД из `Depends(get_db)` закрывается сразу после формирования ответа (в блоке `finally` самой зависимости), а `BackgroundTasks` выполняется **после** отправки ответа клиенту — значит, к моменту реального выполнения фоновой задачи сессия уже может быть закрыта, и попытка использовать её внутри `send_confirmation_email` приведёт к ошибке. Правильный подход — открывать для фоновой задачи отдельную, новую сессию БД внутри самой функции задачи, а не передавать туда сессию исходного запроса.

### Когда BackgroundTasks недостаточно

`BackgroundTasks` не переживает:
- Перезапуск/падение worker-процесса до завершения задачи — задача просто теряется без какого-либо лога об этом или повторной попытки (retry).
- Горизонтальное масштабирование — задача всегда выполняется в том же процессе, что принял исходный HTTP-запрос, её нельзя "раздать" на отдельный пул специализированных обработчиков.

Для критичных операций (обработка платежа, отправка важных уведомлений, где потеря недопустима) нужна полноценная очередь задач (task queue) с персистентностью — сохранением задачи на диск/во внешнее хранилище (Celery/RQ/Temporal, см. раздел про message brokers — брокеры сообщений) — там задача физически сохраняется в брокере (Redis/RabbitMQ) и переживает перезапуск worker'а, плюс поддерживает retry с backoff (постепенно увеличивающейся паузой между повторными попытками).

---

## Lifespan events (события жизненного цикла приложения) — углублённо

### Композиция нескольких lifespan-блоков

Для больших приложений с несколькими независимыми ресурсами удобно разделить `lifespan` на отдельные контекстные менеджеры (см. [[py-06-errors-resources]]) и объединить их:

```python
from contextlib import asynccontextmanager, AsyncExitStack

@asynccontextmanager
async def db_lifespan(app: FastAPI):
    app.state.db_pool = await create_db_pool()
    yield
    await app.state.db_pool.close()

@asynccontextmanager
async def redis_lifespan(app: FastAPI):
    app.state.redis = await create_redis_client()
    yield
    await app.state.redis.close()

@asynccontextmanager
async def combined_lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:  # AsyncExitStack — асинхронная версия ExitStack (см. [[py-06-errors-resources]])
        await stack.enter_async_context(db_lifespan(app))
        await stack.enter_async_context(redis_lifespan(app))
        yield

app = FastAPI(lifespan=combined_lifespan)
```

Это даёт модульность: ресурсы инициализируются и освобождаются независимо друг от друга, и порядок освобождения — строго обратный порядку инициализации (как при вложенных `with`), что важно, если один ресурс логически зависит от другого.

### Доступ к ресурсам lifespan из запросов

```python
@app.get("/health")
async def health(request: Request):
    pool = request.app.state.db_pool  # доступ к ресурсу, созданному ранее в lifespan
    ...
```

Ресурсы, созданные в `lifespan`, живут в `app.state` (хранилище состояния, прикреплённое к объекту приложения на всё время его работы) и доступны из любого обработчика через `request.app.state`, не требуя повторного `Depends` на их создание (в отличие от ресурсов на один запрос, как сессия БД).

---

## Authentication (аутентификация) и Authorization (авторизация) — углублённо

Напоминание разницы: **аутентификация** отвечает на вопрос "кто ты?" (проверка личности), **авторизация** — "что тебе разрешено?" (проверка прав уже опознанного пользователя).

### Access + Refresh токены

Короткоживущий access-токен (токен доступа, обычно 15-30 минут жизни) снижает риск при его утечке, а долгоживущий refresh-токен (токен обновления, дни/недели жизни) используется только для получения нового access-токена и не передаётся с каждым обычным запросом к API:

```python
def create_access_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=30)  # не utcnow() — устарел с Python 3.12, см. [[text-and-time]]
    return jwt.encode({"sub": str(user_id), "exp": expire, "type": "access"}, SECRET_KEY, algorithm="HS256")

def create_refresh_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=30)
    return jwt.encode({"sub": str(user_id), "exp": expire, "type": "refresh"}, SECRET_KEY, algorithm="HS256")

@app.post("/token/refresh")
def refresh_token(refresh_token: str):
    payload = jwt.decode(refresh_token, SECRET_KEY, algorithms=["HS256"])
    if payload.get("type") != "refresh":
        raise HTTPException(401, "Invalid token type")
    return {"access_token": create_access_token(payload["sub"])}
```

`jwt` здесь — **JWT (JSON Web Token)**, компактный, самодостаточный формат токена: внутри самого токена уже закодированы данные (`payload` — полезная нагрузка) и цифровая подпись, по которой сервер может проверить, что токен не был подделан, без обращения к БД на каждый запрос.

### Revocation (отзыв токенов)

JWT по своей природе **stateless** (не хранит состояние на сервере) — сервер не ведёт список выданных токенов, поэтому "отозвать" конкретный токен до истечения его срока действия напрямую нельзя. Распространённые паттерны:
- **Blacklist (чёрный список) в Redis**: при логауте/компрометации идентификатор токена (`jti`-claim — "JWT ID", уникальный идентификатор, закодированный в самом токене) добавляется в Redis с TTL (временем жизни записи), равным оставшемуся сроку жизни токена; каждый запрос дополнительно проверяет, не в чёрном списке ли токен (это возвращает к stateful-проверке — с обращением к внешнему хранилищу, — но только для относительно редких случаев отзыва).
- **Короткий access + ротация refresh**: при каждом обновлении access-токена старый refresh-токен инвалидируется (помечается недействительным), и выдаётся новый (refresh token rotation — "ротация" токенов обновления) — если украденный refresh-токен был использован злоумышленником, это обнаруживается при попытке повторного использования уже инвалидированного легитимным пользователем токена.

### Password hashing (хэширование паролей)

```python
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")

hashed = pwd_context.hash("user_password")
pwd_context.verify("user_password", hashed)  # True
```

**Хэширование** — одностороннее (необратимое) преобразование пароля в строку фиксированной длины, по которой невозможно восстановить исходный пароль. **Argon2** (победитель открытого конкурса Password Hashing Competition) или **bcrypt** — обязательны вместо быстрых хэш-функций (`md5`, `sha256`) для паролей: они специально спроектированы медленными и требовательными к памяти, что делает brute-force атаки (перебор всех возможных вариантов пароля) экономически нецелесообразными. Никогда не хранить пароли в открытом виде или с обратимым шифрованием — только однонаправленный хэш с "солью" (salt — случайная добавка к паролю перед хэшированием, встроена в сам алгоритм Argon2/bcrypt, защищает от атак по заранее посчитанным таблицам хэшей).

### RBAC vs ABAC — паттерны реализации

**RBAC (Role-Based Access Control — управление доступом на основе ролей)** — права определяются ролью пользователя:

```python
class Role(str, Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"

ROLE_PERMISSIONS = {
    Role.ADMIN: {"users:read", "users:write", "users:delete"},
    Role.EDITOR: {"users:read", "users:write"},
    Role.VIEWER: {"users:read"},
}

def require_permission(permission: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if permission not in ROLE_PERMISSIONS.get(user.role, set()):
            raise HTTPException(403, "Forbidden")
        return user
    return checker

@app.delete("/users/{user_id}")
def delete_user(user_id: int, user: User = Depends(require_permission("users:delete"))):
    ...
```

**ABAC (Attribute-Based Access Control — управление доступом на основе атрибутов)** — права зависят от атрибутов пользователя, ресурса и контекста запроса (не только от роли), например: "редактор может редактировать документ, только если он — автор этого документа, и только в рабочее время":

```python
def can_edit_document(user: User, document: Document) -> bool:
    return document.owner_id == user.id or user.role == Role.ADMIN

@app.put("/documents/{doc_id}")
def update_document(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    document = db.get(Document, doc_id)
    if not can_edit_document(user, document):
        raise HTTPException(403, "Forbidden")
    ...
```

RBAC проще поддерживать для типовых, фиксированных уровней доступа; ABAC — гибче, но сложнее тестировать и объяснять (правила растут комбинаторно при добавлении новых атрибутов). На практике часто применяют гибрид: роли для базовой структуры прав + точечные ABAC-проверки владения конкретным ресурсом сверху.

---

## Работа с асинхронными обработчиками — углублённо

### Thread pool (пул потоков) для синхронных handler'ов

```python
@app.get("/sync-endpoint")
def sync_endpoint():
    result = blocking_call()  # выполняется в пуле потоков через anyio.to_thread.run_sync
    return result
```

Размер thread pool по умолчанию ограничен (через `anyio` — `CapacityLimiter`, "ограничитель пропускной способности", обычно до 40 потоков одновременно). Если синхронных эндпоинтов с медленными блокирующими вызовами много и они выполняются одновременно чаще, чем размер пула позволяет — запросы будут **выстраиваться в очередь** на получение свободного потока, увеличивая время ответа (latency), даже если сам event loop не перегружен. Это важный момент при диагностике "необъяснимых" задержек в production.

### Явный перенос блокирующего кода в поток

```python
import asyncio

@app.get("/mixed")
async def mixed_endpoint():
    result = await asyncio.to_thread(cpu_or_blocking_function, arg)
    return result
```

Используется, когда основная часть эндпоинта асинхронная (например, асинхронные запросы к БД), но один конкретный вызов — синхронный и блокирующий (например, старая библиотека без async-версии) — выносим именно его в отдельный поток, не превращая весь обработчик в синхронный целиком.

### Антипаттерн: синхронный блокирующий код внутри `async def`

```python
@app.get("/bad-endpoint")
async def bad_endpoint():
    time.sleep(2)  # блокирует ВЕСЬ event loop — ВСЕ остальные запросы этого воркера зависают на 2 секунды
    return {"status": "ok"}
```

Это одна из самых частых ошибок у разработчиков, переходящих с синхронных фреймворков на FastAPI — `async def` не делает код автоматически неблокирующим сам по себе, обеспечение неблокирующего поведения — ответственность разработчика, использующего async-совместимые библиотеки внутри обработчика.

---

## OpenAPI (стандарт описания REST API) и документация — углублённо

### Настройка схемы безопасности

```python
from fastapi.security import HTTPBearer

bearer_scheme = HTTPBearer()

@app.get("/protected", dependencies=[Depends(bearer_scheme)])
def protected_route():
    ...
```

Это не только добавляет проверку заголовка `Authorization` на уровне кода — но и регистрирует соответствующую схему безопасности в автогенерируемой OpenAPI-схеме, из-за чего в Swagger UI (встроенный интерактивный интерфейс документации API, доступный по `/docs`) появляется кнопка "Authorize", позволяющая тестировать защищённые эндпоинты прямо из браузера.

### Кастомизация `operationId` и исключение из схемы

```python
@app.get("/internal/debug", include_in_schema=False)  # не попадёт в OpenAPI-схему вообще
def debug_endpoint():
    ...

@app.get("/users/{user_id}", operation_id="getUserById")  # контроль имени для генерации клиентского SDK
def get_user(user_id: int):
    ...
```

`operation_id` важен при автогенерации клиентских SDK (software development kit — готовый код-клиент для работы с API, например, через `openapi-generator` или `orval` для TypeScript) — по умолчанию FastAPI генерирует его из имени функции и пути, что может приводить к неочевидным именам методов в сгенерированном клиенте.

### Версионирование API через теги и префиксы

```python
v1_router = APIRouter(prefix="/api/v1", tags=["v1"])
v2_router = APIRouter(prefix="/api/v2", tags=["v2"])

app.include_router(v1_router)
app.include_router(v2_router)
```

Явное версионирование в пути URL — наиболее распространённый и простой для клиентов подход (в отличие от версионирования через заголовок `Accept`, который менее заметен и сложнее дебажить), хотя требует поддержки нескольких версий схем/обработчиков одновременно на переходный период.

---

## Организация приложения по слоям — углублённо

### Unit of Work (единица работы) — явная реализация транзакционной границы

```python
class UnitOfWork:
    def __init__(self, session_factory):
        self.session_factory = session_factory

    def __enter__(self):
        self.session = self.session_factory()
        self.users = UserRepository(self.session)
        self.orders = OrderRepository(self.session)
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is not None:
            self.session.rollback()
        else:
            self.session.commit()
        self.session.close()

# В сервисе:
class OrderService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]):
        self.uow_factory = uow_factory

    def place_order(self, user_id: int, items: list[OrderItem]) -> Order:
        with self.uow_factory() as uow:
            user = uow.users.get_by_id(user_id)
            order = Order.create(user, items)
            uow.orders.add(order)
            # commit произойдёт автоматически при выходе из with, если не было исключений
            return order
```

**Unit of Work** (подробнее см. [[databases/database|database]]) гарантирует, что несколько операций с разными репозиториями (repository — слой, отвечающий за доступ к данным конкретной сущности; например, списание средств + создание заказа) происходят в рамках одной транзакции и либо все вместе закоммитятся, либо все вместе откатятся при ошибке — паттерн особенно важен, когда одна бизнес-операция затрагивает несколько сущностей/таблиц одновременно.

### Тестирование по слоям

```python
# Unit test сервиса — репозиторий замокан (заменён на тестовую "заглушку"), без реальной БД
def test_place_order_raises_when_user_not_found():
    mock_uow = Mock(spec=UnitOfWork)
    mock_uow.users.get_by_id.return_value = None
    service = OrderService(uow_factory=lambda: mock_uow)
    with pytest.raises(UserNotFoundError):
        service.place_order(user_id=999, items=[])

# Integration test репозитория — реальная тестовая БД (например, через testcontainers — библиотеку, поднимающую реальную БД в Docker-контейнере для теста)
def test_user_repository_get_by_id(test_db_session):
    repo = UserRepository(test_db_session)
    user = repo.get_by_id(1)
    assert user is not None
```

Такое разделение даёт быстрые unit-тесты бизнес-логики (без поднятия реальной БД — миллисекунды на тест) и отдельные, более медленные integration-тесты, проверяющие именно корректность SQL-запросов и маппинга ORM — не нужно гонять весь стек ради проверки одного изолированного бизнес-правила.

### DI-контейнеры поверх FastAPI `Depends`

Для сложных приложений со множеством сервисов/репозиториев некоторые команды используют выделенные DI-библиотеки (`dependency-injector`) вместо того, чтобы вручную писать длинные цепочки `Depends(get_x)` — это даёт явное разделение на `Singleton`/`Factory`/`Resource`-провайдеры (разные стратегии создания и управления жизненным циклом объектов) и более предсказуемое управление lifecycle вне контекста одного запроса, хотя для большинства проектов среднего размера встроенного `Depends` вполне достаточно, и не стоит добавлять лишнюю абстракцию без явной необходимости.

---

## Дополнительные темы

### Загрузка файлов

```python
from fastapi import UploadFile

@app.post("/avatars")
async def upload_avatar(file: UploadFile):
    content = await file.read(1024)  # читаем по частям, а не весь файл сразу
    ...
```

`UploadFile` построен на `SpooledTemporaryFile` (временный файл, который держит данные в памяти до порога размера, а затем "сбрасывает" их на диск) — большие файлы не занимают всю оперативную память. Но ограничение максимального размера загрузки FastAPI сам не ставит — это делают на уровне Nginx (`client_max_body_size`, см. [[devops/devops|devops]]) или явной проверкой. Тип файла проверять по содержимому (magic bytes — сигнатура в начале файла), а не по расширению или `Content-Type` от клиента — их легко подделать (см. [[security/security|security]]).

### Потоковые ответы

```python
from fastapi.responses import StreamingResponse

@app.get("/reports/export")
async def export_report():
    async def generate_csv():
        yield "id,total\n"
        async for row in fetch_orders_stream():  # асинхронный генератор, см. [[py-05-iterators]]
            yield f"{row.id},{row.total}\n"
    return StreamingResponse(generate_csv(), media_type="text/csv")
```

Для больших экспортов — отдавать данные порциями по мере чтения из БД, а не собирать весь результат в памяти. Для готовых файлов на диске — `FileResponse`.

### Асинхронное тестирование

```python
import httpx
import pytest

@pytest.mark.asyncio
async def test_get_user():
    transport = httpx.ASGITransport(app=app)  # запросы идут напрямую в ASGI-приложение, без реальной сети
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/users/1")
    assert response.status_code == 200
```

`TestClient` синхронный и удобен для большинства тестов (lifespan запускается при использовании `with TestClient(app) as client:`). `httpx.AsyncClient` нужен, когда сам тест должен быть асинхронным (например, параллельно работает с async-сессией БД). Важно: `ASGITransport` **не запускает lifespan** — для этого используют `asgi-lifespan` (`LifespanManager`).

### Зависимости на уровне роутера

```python
admin_router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])
```

Проверка применяется ко **всем** эндпоинтам роутера — нельзя случайно забыть её на новом эндпоинте (частая причина Broken Access Control, см. [[security/security|security]]).

### Актуальность библиотек

Многие туториалы по FastAPI устарели в части безопасности:
- `python-jose` редко обновляется — для JWT документация FastAPI сейчас использует **PyJWT**.
- `passlib` не обновлялся с 2020 года и выдаёт предупреждения на новых версиях Python — вместо него используют **pwdlib** или напрямую **argon2-cffi** / **bcrypt**.

Привычка проверять, жива ли библиотека (дата последнего релиза, открытые issues), прежде чем добавлять её в проект, избавляет от вынужденной миграции позже (см. [[security/security|security]] про supply chain).

### PATCH: частичное обновление

```python
class UserPatch(BaseModel):
    name: str | None = None
    bio: str | None = None

@app.patch("/users/{user_id}")
def patch_user(user_id: int, data: UserPatch, db: DbSession):
    user = db.get(User, user_id)
    updates = data.model_dump(exclude_unset=True)  # только поля, которые клиент РЕАЛЬНО прислал
    for field, value in updates.items():
        setattr(user, field, value)
```

Ключевая тонкость — различать "поле не прислали" (не трогать) и "прислали `null`" (очистить значение). `model_dump()` без `exclude_unset=True` вернёт `None` для всех непереданных полей — и PATCH превратится в "затереть всё, что не прислали".

### Request ID через middleware и contextvars

```python
import uuid
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request_id_var.set(request_id)   # доступно в любом месте обработки этого запроса (см. [[py-08-asyncio#8.9. Контекст запроса|contextvars]] про contextvars)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response
```

Дальше logging-фильтр добавляет `request_id_var.get()` в каждую запись лога — и все логи одного запроса находятся одним поиском (см. [[devops/devops|devops]] про correlation ID).

### Настройки как зависимость

```python
from functools import lru_cache

@lru_cache  # Settings создаётся один раз, а не на каждый запрос
def get_settings() -> Settings:
    return Settings()

@app.get("/info")
def info(settings: Annotated[Settings, Depends(get_settings)]):
    return {"debug": settings.debug}
```

В отличие от глобальной переменной `settings = Settings()` на уровне модуля, такая зависимость подменяется в тестах через `dependency_overrides` (см. выше), а не требует переменных окружения на этапе импорта.

### Аутентификация WebSocket

Браузерный WebSocket API **не позволяет** добавить заголовок `Authorization` при подключении. Варианты: cookie (отправляется автоматически — тогда нужна проверка заголовка `Origin`, иначе возможен аналог CSRF для WebSocket), короткоживущий одноразовый токен в query-параметре (не долгоживущий access-токен — URL попадает в логи прокси), или токен первым сообщением после подключения. Проверять — **до** `websocket.accept()`, при неудаче закрывать с кодом `1008` (policy violation — нарушение политики).

Подробный разбор Django-экосистемы — в [[django]].

---

## Альтернативные фреймворки: Django/DRF, Flask — углублённо

### Django ORM vs SQLAlchemy — архитектурное отличие

Django ORM реализует паттерн **Active Record** ("активная запись" — модель сама знает, как себя сохранять: `user.save()`), тогда как SQLAlchemy по умолчанию ближе к паттерну **Data Mapper** ("отображатель данных" — модель представляет собой просто данные, а отдельный объект `Session` отвечает за персистентность, то есть сохранение: `session.add(user); session.commit()`). Data Mapper даёт более чистое разделение домена (бизнес-логики) от персистентности (модель не завязана напрямую на способ хранения в БД), что лучше сочетается с Clean/Hexagonal Architecture (архитектурными подходами, см. следующий раздел «Архитектура»), но требует больше boilerplate-кода (повторяющегося "обвязочного" кода) для простых CRUD-операций, где лаконичность Active Record в Django более удобна.

### ASGI-поддержка в Django

Начиная с Django 3.1+, Django поддерживает ASGI (см. выше) и async views (асинхронные обработчики), но экосистема (многие сторонние пакеты, часть методов самой Django ORM) до сих пор местами синхронна — полноценный асинхронный Django ORM (методы `aget`, `acreate` и т.д., с префиксом "a" от "async") появился позже и ещё не достиг той же зрелости, что асинхронный стек FastAPI + SQLAlchemy 2.x async + `asyncpg` (асинхронный драйвер PostgreSQL).

### Когда Flask всё ещё оправдан

Flask остаётся хорошим выбором для очень простых сервисов (обработчик одного вебхука, небольшой внутренний инструмент), где накладные расходы на структуру Pydantic-схем/DI FastAPI не оправданы, либо когда команда уже имеет большую экосистему расширений Flask и устоявшиеся паттерны работы с ним. Для нового backend-сервиса с нетривиальной бизнес-логикой и требованиями к производительности/автодокументации FastAPI почти всегда предпочтительнее на 2026 год.
</content>
