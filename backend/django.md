# Django, DRF, Channels — углублённый разбор

Дополнительный файл к роадмапу: Django — самый распространённый "тяжёлый" (batteries included — "со всем необходимым в комплекте") Python-фреймворк, альтернатива FastAPI (см. [[fastapi]]). Полезен даже на FastAPI-проектах — многие паттерны (ORM, сериализация, admin) заданы Django-экосистемой как отраслевой стандарт. Каждый термин поясняется в скобках при первом использовании.

Главное отличие от FastAPI — в отношении к решениям. FastAPI даёт маршруты и проверку данных, а базу, миграции, пользователей и админку вы выбираете сами. Django эти решения уже принял и подогнал друг к другу. Поэтому первый рабочий проект на нём появляется быстрее, а отступить от принятого пути труднее. Глава показывает, как эти готовые части устроены и где они удивляют.

## MVT (Model-View-Template) — архитектура Django

Django использует паттерн MVT, который по сути — вариация MVC (Model-View-Controller), но с другим распределением ролей:
- **Model** — описание данных и бизнес-правил (как в MVC).
- **View** — в Django это *контроллер* в терминах классического MVC: принимает запрос, вызывает бизнес-логику, возвращает ответ (путает многих, кто ожидает, что View — это именно представление/UI).
- **Template** — то, что в классическом MVC называлось View: шаблон, формирующий HTML для пользователя.

```python
# views.py
def order_detail(request, order_id):
    order = Order.objects.get(id=order_id)  # Model
    return render(request, "order_detail.html", {"order": order})  # Template
```

Проследим запрос `/orders/42`. Маршрутизатор находит функцию `order_detail` и передаёт ей номер. Функция просит у модели заказ, получает объект и отдаёт его шаблону. `render` подставляет данные в HTML и возвращает ответ. Если заказа нет, `get` бросит `DoesNotExist`, и пользователь увидит ошибку 500. Поэтому в рабочем коде пишут `get_object_or_404(Order, id=order_id)`: отсутствие заказа — не поломка сервера.

## Django ORM

### Models (модели)

```python
from django.db import models

class User(models.Model):
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)  # auto_now_add: устанавливается один раз при создании

class Order(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="orders")
    total = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, default="pending")
```

Класс здесь описывает сразу три вещи: таблицу, проверки и способ обращаться к данным. Из `ForeignKey` Django сделает столбец `user_id` с внешним ключом и индексом, а в коде даст атрибут `order.user` с готовым объектом. `related_name="orders"` создаёт обратную дорогу: `user.orders.all()`.

`on_delete` обязателен не случайно: вас заставляют решить, что будет с заказами удалённого пользователя. `CASCADE` удалит их вместе с ним, и для финансовых данных это почти всегда ошибка. Там нужен `PROTECT` (не дать удалить) или `SET_NULL`.

Django ORM реализует паттерн **Active Record** (см. [[fastapi]] — отличие от Data Mapper в SQLAlchemy): модель сама отвечает за своё сохранение (`order.save()`), а не отдельный объект `Session`.

На практике разница такая. В SQLAlchemy изменённые объекты копятся в `Session`, и та сама решает, что и в каком порядке записать. В Django ничего не копится: `order.save()` — это запрос прямо сейчас. Проще для понимания, но два изменения одного объекта дадут два `UPDATE`. И ещё одна тонкость: `save()` по умолчанию записывает **все** поля, в том числе те, что вы не трогали. Если их тем временем изменил другой процесс, его правка потеряется. Помогает `save(update_fields=["status"])`.

### QuerySet и его ленивость (laziness)

`QuerySet` — объект, представляющий запрос к БД, который **не выполняется** до момента, когда его результат реально понадобится (итерация, `len()`, преобразование в список; обычный срез тоже ленив и превращается в `LIMIT`):

```python
qs = Order.objects.filter(status="completed")  # SQL ЕЩЁ НЕ выполнен — qs просто описывает запрос
qs = qs.filter(total__gt=100)                   # цепочка фильтров продолжает строить запрос, без выполнения
orders = list(qs)                                 # ТОЛЬКО ТЕПЕРЬ выполняется один SQL-запрос
```

Удобно думать о `QuerySet` как о черновике запроса. Каждый `filter` возвращает **новый** черновик, исходный не меняется. В базу он уходит, только когда кто-то захотел увидеть строки. Проверить, что получилось, можно в любой момент: `print(qs.query)` покажет SQL, ничего не выполняя.

У ленивости есть оборотная сторона. Один и тот же черновик, превращённый в список дважды через новые `filter`, даст два запроса. А сам `QuerySet` после первого обхода запоминает результат, и второй проход по нему бесплатен.

Это позволяет комбинировать фильтры из разных мест кода (например, базовый QuerySet в одном методе, дополнительная фильтрация — в другом) без лишних промежуточных запросов к БД.

### N+1 problem и `select_related`/`prefetch_related`

Та же проблема, что в SQLAlchemy (см. [[databases/database|database]]), с другим API:

```python
# N+1: для каждого order отдельный запрос за user
orders = Order.objects.all()
for order in orders:
    print(order.user.email)  # LAZY: отдельный SELECT на каждой итерации

# select_related — аналог joinedload в SQLAlchemy: один запрос через SQL JOIN (для ForeignKey/OneToOne)
orders = Order.objects.select_related("user").all()
for order in orders:
    print(order.user.email)  # уже загружено, без доп. запросов

# prefetch_related — аналог selectinload: отдельный доп. запрос с WHERE IN (для ManyToMany/обратного ForeignKey)
users = User.objects.prefetch_related("orders").all()
for user in users:
    print(user.orders.all())  # один дополнительный запрос для ВСЕХ users сразу
```

Почему эту ошибку так легко сделать? Потому что `order.user` выглядит как чтение поля, а на деле это поход в базу. На стенде с десятью заказами страница открывается мгновенно. В рабочей базе с пятьюстами она делает пятьсот один запрос.

Выбор между двумя методами определяется направлением связи. У заказа **один** пользователь, поэтому его удобно приклеить к той же строке через `JOIN`: это `select_related`. У пользователя **много** заказов. Приклей их, и строка пользователя повторилась бы столько раз, сколько у него заказов. Поэтому `prefetch_related` делает второй запрос и соединяет результат уже в Python.

Есть ловушка: `user.orders.filter(status="paid")` внутри цикла снова пойдёт в базу, потому что загружены были **все** заказы, а не отфильтрованные. Для такого случая существует `Prefetch` со своим `queryset`.

### F() и Q() expressions

**`F()`** — ссылка на значение поля **на уровне SQL**, а не в Python, позволяет атомарно обновлять поле относительно его текущего значения в БД (избегая race condition — см. [[databases/database|database]] про lost update):

```python
from django.db.models import F

# ОПАСНО: читает значение в Python, потом пишет — race condition при конкурентных обновлениях
product = Product.objects.get(id=1)
product.views += 1
product.save()

# Безопасно: атомарное обновление прямо в SQL (UPDATE products SET views = views + 1 WHERE id = 1)
Product.objects.filter(id=1).update(views=F("views") + 1)
```

Разберём, что ломается в первом варианте. Два посетителя открыли товар одновременно. Оба процесса прочитали 100, оба прибавили единицу, оба записали 101. Одно посещение исчезло. Во втором варианте значение вообще не попадает в Python: база сама прибавит единицу к тому, что у неё есть **в этот момент**, и строка на это время заблокирована.

**`Q()`** — объект для построения сложных условий `WHERE` с логическим OR/AND, которые невозможно выразить через обычные keyword-аргументы `filter()`:

```python
from django.db.models import Q

Order.objects.filter(Q(status="completed") | Q(status="shipped"))  # WHERE status = 'completed' OR status = 'shipped'
```

Обычный `filter(a=1, b=2)` умеет только «и». `Q` превращает условие в объект, который можно складывать: `|` — «или», `&` — «и», `~` — «не». Особенно это удобно, когда условия собираются по ходу: начали с пустого `Q()` и добавляем по одному в зависимости от того, что указал пользователь.

### annotate() и aggregate()

Аналог `GROUP BY`/агрегатных функций и оконных функций (см. [[databases/database|database]]) на уровне ORM:

```python
from django.db.models import Count, Sum

# Аггрегат по всем строкам (аналог SELECT SUM(total) FROM orders)
Order.objects.aggregate(total_revenue=Sum("total"))

# annotate — аналог GROUP BY: добавляет вычисляемое поле к каждой группе/строке
User.objects.annotate(orders_count=Count("orders")).filter(orders_count__gt=5)
```

Два метода отвечают на разные вопросы. `aggregate` сворачивает **всю** выборку в один ответ и возвращает словарь: `{"total_revenue": …}`. `annotate` оставляет строки на месте и дописывает к каждой вычисленное поле, по которому можно фильтровать дальше. Фильтр после `annotate` превращается в `HAVING`, а до него — в `WHERE`, и от порядка вызовов меняется смысл.

Осторожнее с двумя агрегатами по разным связям в одном запросе: соединения перемножат строки, и числа окажутся завышены. Лечится `Count("orders", distinct=True)` или подзапросом.

### Managers (менеджеры) и кастомные QuerySet

**Manager** — интерфейс, через который выполняются запросы к модели (`Order.objects` — `objects` это Manager по умолчанию). Кастомные менеджеры инкапсулируют повторяющиеся фильтры:

```python
class ActiveOrderManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(status__in=["pending", "processing"])

class Order(models.Model):
    objects = models.Manager()          # дефолтный менеджер (все заказы)
    active = ActiveOrderManager()        # кастомный менеджер (только активные)

Order.active.all()  # эквивалент Order.objects.filter(status__in=["pending", "processing"])
```

Польза в том, что правило «что считается активным» записано один раз. Появится новый статус — поправите здесь, а не в двадцати местах. Но прятать строки в менеджере **по умолчанию** опасно: админка и связанные объекты тоже перестанут их видеть, и удалённые «мягко» записи придётся искать долго. Поэтому обычный `objects` оставляют полным.

### Migrations (миграции)

```bash
python manage.py makemigrations   # генерирует файл миграции на основе изменений в models.py
python manage.py migrate           # применяет накопленные миграции к БД
```

Две команды разделены намеренно. Первая пишет **файл** с описанием изменений, его читают на ревью и кладут в репозиторий. Вторая выполняет его. Django помнит в отдельной таблице, какие миграции уже применены, поэтому на каждом сервере выполнятся только недостающие.

В отличие от Alembic (см. [[databases/database|database]]), который требует явного описания миграции разработчиком (с возможностью автогенерации по diff'у моделей), Django генерирует миграции **полностью автоматически** на основе сравнения текущих `models.py` с историей предыдущих миграций — удобнее для рутинных случаев, но требует внимательной проверки сгенерированного файла перед применением в production (особенно для потенциально блокирующих операций, см. [[databases/database|database]] про `CREATE INDEX CONCURRENTLY`).

Например, переименование поля Django угадать не может и спросит вас. Ответите «нет, это другое поле» — он удалит старый столбец вместе с данными и создаст пустой. Файл выглядит безобидно, поэтому его и надо читать. Посмотреть готовый SQL заранее позволяет `sqlmigrate`.

### Signals (сигналы)

Механизм, позволяющий выполнить код в ответ на событие жизненного цикла модели (аналог Observer Pattern, см. [[architecture/architecture|architecture]]), без явного вызова в месте, где событие произошло:

```python
from django.db.models.signals import post_save
from django.dispatch import receiver

@receiver(post_save, sender=Order)
def send_order_confirmation(sender, instance, created, **kwargs):
    if created:  # True только при создании новой строки, False при обновлении существующей
        send_confirmation_email(instance)
```

Декоратор подписал функцию на событие «заказ сохранён». Место сохранения о ней не знает. Есть и вторая неприятность, менее заметная: сигнал срабатывает сразу, а транзакция, если она открыта, ещё **не завершена**. Письмо уйдёт, а она затем откатится, и клиент получит подтверждение несуществующего заказа. Об этом — `transaction.on_commit` в конце главы.

**Практическая осторожность**: сигналы делают поток выполнения неявным (implicit) — код, вызывающий `order.save()`, может не подозревать, что это запускает отправку email где-то в другом файле проекта. Это усложняет отладку и тестирование (скрытые побочные эффекты), поэтому многие команды сознательно избегают сигналов для важной бизнес-логики, предпочитая явный вызов нужного кода прямо в сервисном слое.

## Django REST Framework (DRF)

Надстройка над Django для построения REST API (аналог того, что FastAPI даёт "из коробки" — см. [[fastapi]] и [[api]]).

### Serializers (сериализаторы)

Аналог Pydantic-моделей в FastAPI — валидация входных данных и сериализация выходных:

```python
from rest_framework import serializers

class OrderSerializer(serializers.ModelSerializer):  # ModelSerializer: автогенерация полей из модели Django
    class Meta:
        model = Order
        fields = ["id", "total", "status", "created_at"]
        read_only_fields = ["id", "created_at"]  # эти поля не принимаются на вход, только возвращаются

    def validate_total(self, value):  # валидация конкретного поля (аналог field_validator в Pydantic)
        if value < 0:
            raise serializers.ValidationError("Total must be non-negative")
        return value
```

Сериализатор работает в обе стороны. На вход: принял JSON, проверил, отдал `validated_data`. На выход: получил объект, вернул словарь. Метод `validate_<поле>` вызывается сам, по имени, а общий `validate` проверяет сочетания полей.

Соблазн написать `fields = "__all__"` стоит побороть. Сегодня в модели нет ничего секретного, а завтра появится поле с внутренней пометкой, и оно само окажется в ответе API.

В отличие от Pydantic, DRF-сериализаторы изначально спроектированы с привязкой к Django ORM (`ModelSerializer` напрямую "знает" о полях модели) — что удобно для типового CRUD, но менее универсально для доменных объектов, не являющихся напрямую ORM-моделями.

### ViewSets и Routers

**ViewSet** — класс, объединяющий логику всех CRUD-операций для одного ресурса в одном месте (вместо отдельных функций-обработчиков на каждый HTTP-метод, как в FastAPI):

```python
from rest_framework import viewsets

class OrderViewSet(viewsets.ModelViewSet):  # ModelViewSet: list/retrieve/create/update/destroy "из коробки"
    queryset = Order.objects.all()
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]

# Router автоматически генерирует URL-маршруты для всех действий ViewSet
from rest_framework.routers import DefaultRouter
router = DefaultRouter()
router.register("orders", OrderViewSet)
# создаёт: GET/POST /orders/, GET/PUT/PATCH/DELETE /orders/{id}/
```

Шесть адресов получились из трёх строк. Это и сила, и опасность: вместе с нужным чтением вы открыли удаление и изменение **любого** заказа. `IsAuthenticated` проверяет лишь, что человек вошёл. Чтобы пользователь видел только свои заказы, переопределяют `get_queryset` и отбирают по `self.request.user`. Забытая проверка владельца — самая частая уязвимость API.

### Generic Views

Промежуточный уровень между полным ViewSet и ручным написанием каждого обработчика — готовые базовые классы для типовых операций:

```python
from rest_framework import generics

class OrderListCreateView(generics.ListCreateAPIView):
    queryset = Order.objects.all()
    serializer_class = OrderSerializer
```

Здесь доступны только список и создание, и это видно из названия. Когда нужны не все операции, такой вид честнее полного `ViewSet`: лишнего нет, и закрывать нечего.

### Permissions (права доступа)

Аналог зависимостей авторизации в FastAPI (см. [[fastapi]] про RBAC/ABAC), но встроен как декларативный атрибут класса:

```python
from rest_framework.permissions import BasePermission

class IsOwner(BasePermission):
    def has_object_permission(self, request, view, obj):
        return obj.user_id == request.user.id  # аналог ABAC-проверки владения ресурсом

class OrderViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, IsOwner]
```

Важная подробность: `has_object_permission` вызывается, когда DRF достаёт **один** объект, то есть для `/orders/42/`. На список он не действует. С одним этим классом `/orders/` покажет чужие заказы. Поэтому проверка объекта и отбор в `get_queryset` дополняют друг друга, а не заменяют.

### Pagination, Filtering, Throttling

```python
class OrderViewSet(viewsets.ModelViewSet):
    pagination_class = PageNumberPagination  # offset-based пагинация "из коробки" (см. [[api]])
    filter_backends = [DjangoFilterBackend]    # django-filter: декларативная фильтрация по query-параметрам
    filterset_fields = ["status", "user"]
    throttle_classes = [UserRateThrottle]       # rate limiting на уровне DRF (см. [[api]])
```

Каждая строка подключает готовое поведение, и в этом весь характер DRF: вы не пишете код, а перечисляете, что хотите. Обычно эти настройки задают один раз для всего проекта в `REST_FRAMEWORK`, чтобы новый адрес не остался без разбиения на страницы по забывчивости.

## Django Channels — ASGI, WebSockets, реальное время

Django изначально был чисто синхронным WSGI-фреймворком (Web Server Gateway Interface — синхронный предшественник ASGI, см. [[fastapi]]); **Channels** добавляет поддержку ASGI и, соответственно, WebSockets/SSE (см. [[api]]) и долгоживущих соединений.

### Consumers (потребители соединений)

Аналог обработчика WebSocket-эндпоинта в FastAPI, но с явным разделением sync/async вариантов:

```python
from channels.generic.websocket import AsyncWebsocketConsumer
import json

class ChatConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.room_name = self.scope["url_route"]["kwargs"]["room_name"]
        self.room_group_name = f"chat_{self.room_name}"
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)  # вступить в группу
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive(self, text_data):
        data = json.loads(text_data)
        await self.channel_layer.group_send(  # разослать сообщение всем в группе
            self.room_group_name, {"type": "chat_message", "message": data["message"]}
        )

    async def chat_message(self, event):  # вызывается при получении сообщения из группы
        await self.send(text_data=json.dumps({"message": event["message"]}))
```

Проследим одно сообщение. Клиент прислал текст, сработал `receive`. Он не отвечает клиенту сам, а отправляет событие **в группу**. Слой каналов доставляет его каждому соединению группы, на каком бы сервере оно ни жило. Там Django по полю `"type": "chat_message"` находит метод с таким именем и вызывает его, а тот уже пишет своему клиенту. Поэтому отправитель тоже увидит своё сообщение: он сам участник группы.

На проверку входа в примере намекает `scope`: в нём лежат адрес, заголовки и пользователь. Проверять, имеет ли он право на эту комнату, нужно до `accept`.

### Channel layers (слои каналов) и Groups (группы)

**Channel layer** — транспорт (обычно Redis, см. [[databases/database|database]] про Pub/Sub), через который сообщения передаются между разными consumer'ами, даже если они обслуживаются разными worker-процессами/серверами — решает ту же проблему, что обсуждалась в [[fastapi]] про отсутствие общей памяти между воркерами: без channel layer два клиента, подключённые к разным процессам, не смогли бы обмениваться сообщениями через один и тот же "чат".

**Group** — именованная коллекция каналов (channel — уникальный идентификатор одного конкретного соединения), позволяющая разослать сообщение сразу всем участникам (например, всем, кто находится в одной "комнате" чата) одним вызовом.

```python
# settings.py
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [("127.0.0.1", 6379)]},
    },
}
```

## Background tasks (фоновые задачи) в Django

### Celery с Django

Самый распространённый способ (см. [[architecture/distributed-systems|distributed-systems]] про Celery подробно) — Django-проекты обычно подключают Celery через отдельный файл конфигурации, интегрированный с Django settings:

```python
# celery.py
from celery import Celery
app = Celery("myproject")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()  # автоматически находит tasks.py во всех Django-приложениях проекта

# orders/tasks.py
from celery import shared_task

@shared_task
def send_order_confirmation(order_id):
    order = Order.objects.get(id=order_id)
    send_email(order.user.email, ...)

# views.py
send_order_confirmation.delay(order.id)  # .delay() — асинхронный вызов задачи через брокер
```

Обратите внимание, что задаче передают `order.id`, а не сам заказ. Аргументы превращаются в JSON и лежат в очереди, возможно, минуту. За это время заказ могли изменить, и задача работала бы с устаревшей копией. По номеру она прочитает то, что есть сейчас.

### Async views (асинхронные обработчики) в Django 4+

Функции-обработчики `async def` поддерживаются с Django 3.1, а с 4.1 — ещё и классы-обработчики, аналогично FastAPI (см. [[fastapi]] про async handlers), но с важной оговоркой: сам Django ORM до недавних версий был преимущественно синхронным (методы с префиксом `a` вроде `aget`, `acreate`, `acount` и обход через `async for` добавлены в 4.1 и пока не покрывают всё, например транзакции, так же полно, как SQLAlchemy 2.x async + `asyncpg`, см. [[fastapi]] про ASGI-поддержку в Django) — смешивание синхронного ORM-кода внутри `async def` view требует обёртки через `sync_to_async`, аналогично `anyio.to_thread` в FastAPI.

## Admin site (административная панель)

Одна из сильных сторон Django "из коробки" — автогенерируемый веб-интерфейс для управления данными моделей без написания отдельного frontend-кода:

```python
from django.contrib import admin

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "total", "status", "created_at"]
    list_filter = ["status"]
    search_fields = ["user__email"]
```

Несколько строк дают список с фильтром, поиском, сортировкой, формой и журналом изменений. Для поддержки и контент-менеджеров этого часто достаточно на годы. Два совета из практики: `list_select_related = ["user"]`, иначе столбец `user` устроит N+1, и `raw_id_fields` для связей с большими таблицами, иначе форма попытается построить выпадающий список из миллиона пользователей.

Полезно для внутренних инструментов и быстрого прототипирования, но не предназначено как production-facing интерфейс для конечных пользователей (нет встроенной гибкой кастомизации UI/UX на уровне, ожидаемом от настоящего frontend-приложения).

## Тестирование в Django

```python
from django.test import TestCase
from rest_framework.test import APIClient

class OrderAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(email="test@example.com")

    def test_create_order(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post("/api/orders/", {"total": "100.00"})
        self.assertEqual(response.status_code, 201)
```

Из `force_authenticate` видно, что проверяется: вход здесь не важен, важна логика за ним. Поэтому пользователь подставляется напрямую. Полный путь с токеном проверяют отдельным тестом, одним на проект.

`TestCase` автоматически оборачивает каждый тест в транзакцию БД с `ROLLBACK` после завершения (см. [[testing]] про test database) — тесты не оставляют следов в БД и могут выполняться в любом порядке без взаимного влияния.

## Django vs FastAPI — когда что выбрать

См. также краткое сравнение в [[fastapi]]. Дополнительные практические соображения:
- Django выигрывает, когда проекту реально нужна admin-панель, встроенная система пользователей/прав (`django.contrib.auth`) и типовые CRUD-паттерны — вся эта инфраструктура уже готова и проверена временем.
- FastAPI выигрывает для API-first проектов с высокими требованиями к async-производительности, автогенерации OpenAPI-схемы и там, где Django-специфичная "магия" (ORM как Active Record, сигналы, глобальный `settings.py`) создаёт больше сложности, чем пользы.
- Многие команды успешно используют Django+DRF именно благодаря зрелости экосистемы (огромное количество готовых пакетов — `django-allauth` для аутентификации, `django-guardian` для object-level permissions, и т.д.), а не благодаря технической "современности" самого фреймворка.

---

## Дополнительные темы

### Транзакции в Django

По умолчанию Django работает в режиме **autocommit**: каждый отдельный запрос к БД сразу коммитится. Несколько связанных операций нужно явно объединять:

```python
from django.db import transaction

@transaction.atomic                  # весь view — одна транзакция (как with session.begin() в SQLAlchemy)
def transfer(request):
    sender = Account.objects.select_for_update().get(id=1)    # SELECT ... FOR UPDATE, см. [[database]]
    receiver = Account.objects.select_for_update().get(id=2)
    sender.balance -= 100
    receiver.balance += 100
    sender.save()
    receiver.save()
    transaction.on_commit(lambda: notify_transfer.delay(sender.id))  # задача уйдёт ТОЛЬКО после успешного commit
```

Что было бы без `atomic`? Деньги списались, процесс упал, зачисления не случилось. Каждый `save` — самостоятельная транзакция, и половина перевода осталась бы в базе. `select_for_update` решает другую задачу: не даёт второму переводу прочитать баланс, пока первый его меняет.

Счета блокируются в одном и том же порядке, сначала 1, потом 2. Если встречный перевод возьмёт их наоборот, два процесса будут ждать друг друга вечно, и база прервёт одного из них. В рабочем коде номера перед блокировкой сортируют.

- `transaction.atomic()` может быть вложенным — внутренние блоки становятся savepoint'ами (см. [[databases/database|database]]).
- **`transaction.on_commit`** решает проблему "Celery-задача выполнилась раньше, чем закоммитилась транзакция, и не нашла данные" (см. [[architecture/distributed-systems|distributed-systems]] про Celery), а при откате транзакции задача вообще не будет поставлена.
- `ATOMIC_REQUESTS = True` в настройках БД оборачивает каждый запрос в транзакцию автоматически — просто, но транзакция живёт всё время обработки запроса, включая медленные внешние вызовы (см. [[databases/database|database]] про долгие транзакции).

### Оптимизация QuerySet

```python
User.objects.only("id", "email")                       # выбрать только нужные колонки
Order.objects.values_list("id", flat=True)              # список значений без создания объектов модели
Order.objects.filter(status="pending").exists()         # быстрее, чем count() > 0 или len(qs) > 0
Order.objects.bulk_create([Order(...), Order(...)])     # один INSERT вместо тысячи
for order in Order.objects.iterator(chunk_size=2000):  # обход огромной выборки без загрузки всего в память
    ...
```

У всех строк общая мысль: не тащить из базы то, что не понадобится. Создание объекта модели стоит заметно дороже, чем кортеж, поэтому для выгрузок `values_list` ускоряет код в разы. А у `only` есть острый край: обращение к пропущенному полю молча сделает ещё один запрос, и вы получите N+1, пытаясь его избежать.

- `QuerySet.update()` и `bulk_create()` **не вызывают** метод `save()` модели и сигналы `pre_save`/`post_save` — если на них завязана логика, она не выполнится.
- `len(queryset)` загружает все объекты в память, чтобы посчитать их; `queryset.count()` делает `SELECT COUNT(*)`.
- Выборка в цикле (`for order in Order.objects.all()`) без `iterator()` кэширует все объекты в QuerySet — на миллионах строк это гигабайты памяти.

### Поиск N+1 в Django

- **django-debug-toolbar** — показывает в браузере все SQL-запросы страницы/эндпоинта и дубликаты.
- В тестах — фиксировать количество запросов, чтобы N+1 не вернулся незаметно:

```python
def test_order_list_queries(self):
    OrderFactory.create_batch(20)
    with self.assertNumQueries(2):   # тест упадёт, если число запросов начнёт расти с количеством заказов
        self.client.get("/api/orders/")
```

Почему тест создаёт двадцать заказов, а не один? С одним заказом N+1 не виден: запросов и так два. Проверяется именно независимость числа запросов от числа строк.

### Кастомная модель пользователя — с первого дня

Django рекомендует в **новом** проекте сразу определить свою модель пользователя (`AUTH_USER_MODEL = "accounts.User"`, наследуясь от `AbstractUser`), даже если пока она ничем не отличается от стандартной. Замена модели пользователя в проекте, где уже есть данные и миграции, — одна из самых болезненных миграций в Django.

### Настройки и безопасность Django

- `DEBUG = False` в production **обязательно**: в режиме DEBUG при ошибке Django показывает страницу со stack trace, настройками и переменными — утечка внутренних данных (см. [[security/security|security]]).
- `SECRET_KEY` — из переменных окружения, не из репозитория (используется для подписи сессий, CSRF-токенов, ссылок сброса пароля: утечка ключа позволяет их подделывать).
- `ALLOWED_HOSTS` — список доменов, на которые отвечает приложение (защита от подмены заголовка `Host`).
- `python manage.py check --deploy` — встроенная проверка типовых ошибок конфигурации безопасности перед деплоем.
- Встроенная **CSRF-защита** Django (middleware + `{% csrf_token %}` в формах) включена по умолчанию — не отключать её "чтобы заработал POST" (см. [[security/security|security]] про CSRF).

### Где держать бизнес-логику

Классический спор в Django-сообществе: "fat models" (логика в методах моделей) против отдельного **сервисного слоя** (`services.py` с функциями вроде `place_order(user, items)`). Для небольших приложений методы моделей удобны; с ростом сложности сервисный слой даёт то же, что и в FastAPI-приложении (см. [[fastapi]] про слои, [[architecture/architecture|architecture]]): логику, которую можно вызвать из view, Celery-задачи, management-команды и тестов одинаково, без зависимости от HTTP-запроса и без скрытых сигналов.
</content>
