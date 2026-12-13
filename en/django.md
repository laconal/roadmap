# Django, DRF, Channels — an In-Depth Look

An additional file to the roadmap: Django is the most widespread "heavy" (batteries included) Python framework, an alternative to FastAPI (see [[fastapi]]). It's useful to a Middle even on FastAPI projects — many patterns (ORM, serialization, admin) were set by the Django ecosystem as an industry standard. Each term is explained in parentheses at first use.

## MVT (Model-View-Template) — Django's architecture

Django uses the MVT pattern, which is essentially a variation of MVC (Model-View-Controller), but with a different distribution of roles:
- **Model** — the description of data and business rules (as in MVC).
- **View** — in Django this is the *controller* in classic MVC terms: it accepts a request, calls business logic, and returns a response (this confuses many who expect View to be the presentation/UI).
- **Template** — what classic MVC called the View: a template that produces HTML for the user.

```python
# views.py
def order_detail(request, order_id):
    order = Order.objects.get(id=order_id)  # Model
    return render(request, "order_detail.html", {"order": order})  # Template
```

## Django ORM

### Models

```python
from django.db import models

class User(models.Model):
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)  # auto_now_add: set once on creation

class Order(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="orders")
    total = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, default="pending")
```

The Django ORM implements the **Active Record** pattern (see [[fastapi]] — the difference from Data Mapper in SQLAlchemy): the model itself is responsible for saving itself (`order.save()`), rather than a separate `Session` object.

### QuerySet and its laziness

A `QuerySet` is an object representing a DB query that is **not executed** until its result is actually needed (iteration, `len()`, conversion to a list, slicing):

```python
qs = Order.objects.filter(status="completed")  # SQL is NOT executed YET — qs just describes the query
qs = qs.filter(total__gt=100)                   # the filter chain keeps building the query, without executing
orders = list(qs)                                 # ONLY NOW is a single SQL query executed
```

This lets you combine filters from different places in the code (for example, a base QuerySet in one method, additional filtering in another) without unnecessary intermediate DB queries.

### The N+1 problem and `select_related`/`prefetch_related`

The same problem as in SQLAlchemy (see [[database]]), with a different API:

```python
# N+1: a separate query for the user of every order
orders = Order.objects.all()
for order in orders:
    print(order.user.email)  # LAZY: a separate SELECT on every iteration

# select_related — analogous to joinedload in SQLAlchemy: one query via SQL JOIN (for ForeignKey/OneToOne)
orders = Order.objects.select_related("user").all()
for order in orders:
    print(order.user.email)  # already loaded, no extra queries

# prefetch_related — analogous to selectinload: a separate extra query with WHERE IN (for ManyToMany/reverse ForeignKey)
users = User.objects.prefetch_related("orders").all()
for user in users:
    print(user.orders.all())  # one additional query for ALL users at once
```

### F() and Q() expressions

**`F()`** — a reference to a field's value **at the SQL level** rather than in Python; it lets you atomically update a field relative to its current value in the DB (avoiding a race condition — see [[database]] on lost update):

```python
from django.db.models import F

# DANGEROUS: reads the value into Python, then writes — a race condition under concurrent updates
product = Product.objects.get(id=1)
product.views += 1
product.save()

# Safe: an atomic update right in SQL (UPDATE products SET views = views + 1 WHERE id = 1)
Product.objects.filter(id=1).update(views=F("views") + 1)
```

**`Q()`** — an object for building complex `WHERE` conditions with logical OR/AND that can't be expressed through ordinary `filter()` keyword arguments:

```python
from django.db.models import Q

Order.objects.filter(Q(status="completed") | Q(status="shipped"))  # WHERE status = 'completed' OR status = 'shipped'
```

### annotate() and aggregate()

The ORM-level analog of `GROUP BY`/aggregate functions and window functions (see [[database]]):

```python
from django.db.models import Count, Sum

# An aggregate over all rows (analogous to SELECT SUM(total) FROM orders)
Order.objects.aggregate(total_revenue=Sum("total"))

# annotate — analogous to GROUP BY: adds a computed field to each group/row
User.objects.annotate(orders_count=Count("orders")).filter(orders_count__gt=5)
```

### Managers and custom QuerySets

A **Manager** is the interface through which queries to a model are executed (`Order.objects` — `objects` is the default Manager). Custom managers encapsulate recurring filters:

```python
class ActiveOrderManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(status__in=["pending", "processing"])

class Order(models.Model):
    objects = models.Manager()          # the default manager (all orders)
    active = ActiveOrderManager()        # a custom manager (only active ones)

Order.active.all()  # equivalent to Order.objects.filter(status__in=["pending", "processing"])
```

### Migrations

```bash
python manage.py makemigrations   # generates a migration file based on changes in models.py
python manage.py migrate           # applies accumulated migrations to the DB
```

Unlike Alembic (see [[database]]), which requires the developer to describe the migration explicitly (with the option of autogenerating from a model diff), Django generates migrations **fully automatically** by comparing the current `models.py` with the history of previous migrations — more convenient for routine cases, but it requires careful review of the generated file before applying it in production (especially for potentially blocking operations, see [[database]] on `CREATE INDEX CONCURRENTLY`).

### Signals

A mechanism for running code in response to a model lifecycle event (an analog of the Observer Pattern, see [[architecture]]), without an explicit call at the place where the event occurred:

```python
from django.db.models.signals import post_save
from django.dispatch import receiver

@receiver(post_save, sender=Order)
def send_order_confirmation(sender, instance, created, **kwargs):
    if created:  # True only when a new row is created, False when an existing one is updated
        send_confirmation_email(instance)
```

**A practical caution**: signals make the flow of execution implicit — code calling `order.save()` may not suspect that this triggers sending an email somewhere in another file of the project. This complicates debugging and testing (hidden side effects), so many teams deliberately avoid signals for important business logic, preferring an explicit call to the necessary code right in the service layer.

## Django REST Framework (DRF)

An add-on to Django for building REST APIs (an analog of what FastAPI gives out of the box — see [[fastapi]] and [[api]]).

### Serializers

An analog of Pydantic models in FastAPI — validating input data and serializing output data:

```python
from rest_framework import serializers

class OrderSerializer(serializers.ModelSerializer):  # ModelSerializer: auto-generates fields from the Django model
    class Meta:
        model = Order
        fields = ["id", "total", "status", "created_at"]
        read_only_fields = ["id", "created_at"]  # these fields are not accepted as input, only returned

    def validate_total(self, value):  # validation of a specific field (analogous to field_validator in Pydantic)
        if value < 0:
            raise serializers.ValidationError("Total must be non-negative")
        return value
```

Unlike Pydantic, DRF serializers were designed from the start to be tied to the Django ORM (`ModelSerializer` directly "knows" about the model's fields) — convenient for typical CRUD, but less universal for domain objects that aren't directly ORM models.

### ViewSets and Routers

A **ViewSet** is a class that brings together the logic of all CRUD operations for one resource in one place (instead of separate handler functions for each HTTP method, as in FastAPI):

```python
from rest_framework import viewsets

class OrderViewSet(viewsets.ModelViewSet):  # ModelViewSet: list/retrieve/create/update/destroy out of the box
    queryset = Order.objects.all()
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]

# A Router automatically generates URL routes for all ViewSet actions
from rest_framework.routers import DefaultRouter
router = DefaultRouter()
router.register("orders", OrderViewSet)
# creates: GET/POST /orders/, GET/PUT/PATCH/DELETE /orders/{id}/
```

### Generic Views

An intermediate level between a full ViewSet and writing every handler by hand — ready-made base classes for typical operations:

```python
from rest_framework import generics

class OrderListCreateView(generics.ListCreateAPIView):
    queryset = Order.objects.all()
    serializer_class = OrderSerializer
```

### Permissions

An analog of authorization dependencies in FastAPI (see [[fastapi]] on RBAC/ABAC), but built in as a declarative class attribute:

```python
from rest_framework.permissions import BasePermission

class IsOwner(BasePermission):
    def has_object_permission(self, request, view, obj):
        return obj.user_id == request.user.id  # analogous to an ABAC check of resource ownership

class OrderViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, IsOwner]
```

### Pagination, Filtering, Throttling

```python
class OrderViewSet(viewsets.ModelViewSet):
    pagination_class = PageNumberPagination  # offset-based pagination out of the box (see [[api]])
    filter_backends = [DjangoFilterBackend]    # django-filter: declarative filtering by query parameters
    filterset_fields = ["status", "user"]
    throttle_classes = [UserRateThrottle]       # rate limiting at the DRF level (see [[api]])
```

## Django Channels — ASGI, WebSockets, real time

Django was originally a purely synchronous WSGI framework (Web Server Gateway Interface — the synchronous predecessor of ASGI, see [[fastapi]]); **Channels** adds ASGI support and, accordingly, WebSockets/SSE (see [[api]]) and long-lived connections.

### Consumers

An analog of a WebSocket endpoint handler in FastAPI, but with an explicit separation of sync/async variants:

```python
from channels.generic.websocket import AsyncWebsocketConsumer
import json

class ChatConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.room_name = self.scope["url_route"]["kwargs"]["room_name"]
        self.room_group_name = f"chat_{self.room_name}"
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)  # join the group
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive(self, text_data):
        data = json.loads(text_data)
        await self.channel_layer.group_send(  # broadcast the message to everyone in the group
            self.room_group_name, {"type": "chat_message", "message": data["message"]}
        )

    async def chat_message(self, event):  # called when a message is received from the group
        await self.send(text_data=json.dumps({"message": event["message"]}))
```

### Channel layers and Groups

A **channel layer** is a transport (usually Redis, see [[database]] on Pub/Sub) through which messages are passed between different consumers, even if they are served by different worker processes/servers — it solves the same problem discussed in [[fastapi]] about the lack of shared memory between workers: without a channel layer, two clients connected to different processes couldn't exchange messages through the same "chat".

A **group** is a named collection of channels (a channel is the unique identifier of one specific connection), which lets you broadcast a message to all participants at once (for example, everyone in the same chat "room") with one call.

```python
# settings.py
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [("127.0.0.1", 6379)]},
    },
}
```

## Background tasks in Django

### Celery with Django

The most common way (see [[distributed-systems]] on Celery in detail) — Django projects usually wire up Celery via a separate configuration file integrated with Django settings:

```python
# celery.py
from celery import Celery
app = Celery("myproject")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()  # automatically finds tasks.py in all Django apps of the project

# orders/tasks.py
from celery import shared_task

@shared_task
def send_order_confirmation(order_id):
    order = Order.objects.get(id=order_id)
    send_email(order.user.email, ...)

# views.py
send_order_confirmation.delay(order.id)  # .delay() — an asynchronous task call via the broker
```

### Async views in Django 4+

Since Django 4.1, `async def` view functions are supported, similar to FastAPI (see [[fastapi]] on async handlers), but with an important caveat: the Django ORM itself was mostly synchronous until recent versions (the `a`-prefixed methods `aget`, `acreate`, `afilter` were added later and don't yet cover the full functionality of the synchronous API as completely as SQLAlchemy 2.x async + `asyncpg`, see [[fastapi]] on ASGI support in Django) — mixing synchronous ORM code inside an `async def` view requires wrapping it with `sync_to_async`, similar to `anyio.to_thread` in FastAPI.

## Admin site

One of Django's out-of-the-box strengths is an auto-generated web interface for managing model data without writing separate frontend code:

```python
from django.contrib import admin

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "total", "status", "created_at"]
    list_filter = ["status"]
    search_fields = ["user__email"]
```

Useful for internal tools and rapid prototyping, but not intended as a production-facing interface for end users (there's no built-in flexible UI/UX customization at the level expected of a real frontend application).

## Testing in Django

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

`TestCase` automatically wraps each test in a DB transaction with a `ROLLBACK` after it finishes (see [[testing]] on the test database) — tests leave no traces in the DB and can run in any order without affecting each other.

## Django vs FastAPI — when to choose which

See also the brief comparison in [[fastapi]]. Additional practical considerations:
- Django wins when the project really needs an admin panel, a built-in user/permission system (`django.contrib.auth`) and typical CRUD patterns — all this infrastructure is already in place and time-tested.
- FastAPI wins for API-first projects with high async performance requirements, auto-generated OpenAPI schemas, and where Django-specific "magic" (the ORM as Active Record, signals, a global `settings.py`) creates more complexity than benefit.
- Many teams successfully use Django+DRF precisely because of the ecosystem's maturity (a huge number of ready-made packages — `django-allauth` for authentication, `django-guardian` for object-level permissions, etc.), not because of the technical "modernity" of the framework itself.

---

## Additionally: what else a Middle should know

### Transactions in Django

By default Django works in **autocommit** mode: each individual DB query is committed immediately. Several related operations must be explicitly combined:

```python
from django.db import transaction

@transaction.atomic                  # the whole view is one transaction (like with session.begin() in SQLAlchemy)
def transfer(request):
    sender = Account.objects.select_for_update().get(id=1)    # SELECT ... FOR UPDATE, see [[database]]
    receiver = Account.objects.select_for_update().get(id=2)
    sender.balance -= 100
    receiver.balance += 100
    sender.save()
    receiver.save()
    transaction.on_commit(lambda: notify_transfer.delay(sender.id))  # the task is sent ONLY after a successful commit
```

- `transaction.atomic()` can be nested — inner blocks become savepoints (see [[database]]).
- **`transaction.on_commit`** solves the problem "the Celery task ran before the transaction committed and didn't find the data" (see [[distributed-systems]] on Celery), and if the transaction is rolled back, the task won't be enqueued at all.
- `ATOMIC_REQUESTS = True` in the DB settings wraps every request in a transaction automatically — simple, but the transaction lives for the whole duration of request processing, including slow external calls (see [[database]] on long transactions).

### QuerySet optimization

```python
User.objects.only("id", "email")                       # select only the needed columns
Order.objects.values_list("id", flat=True)              # a list of values without creating model objects
Order.objects.filter(status="pending").exists()         # faster than count() > 0 or len(qs) > 0
Order.objects.bulk_create([Order(...), Order(...)])     # one INSERT instead of a thousand
for order in Order.objects.iterator(chunk_size=2000):  # iterating a huge result set without loading it all into memory
    ...
```

- `QuerySet.update()` and `bulk_create()` **don't call** the model's `save()` method or the `pre_save`/`post_save` signals — if logic depends on them, it won't run.
- `len(queryset)` loads all objects into memory to count them; `queryset.count()` does `SELECT COUNT(*)`.
- Iterating in a loop (`for order in Order.objects.all()`) without `iterator()` caches all objects in the QuerySet — on millions of rows that's gigabytes of memory.

### Finding N+1 in Django

- **django-debug-toolbar** — shows all SQL queries of a page/endpoint and duplicates in the browser.
- In tests — pin the number of queries so N+1 doesn't quietly come back:

```python
def test_order_list_queries(self):
    OrderFactory.create_batch(20)
    with self.assertNumQueries(2):   # the test fails if the number of queries starts growing with the number of orders
        self.client.get("/api/orders/")
```

### A custom user model — from day one

Django recommends defining your own user model right away in a **new** project (`AUTH_USER_MODEL = "accounts.User"`, inheriting from `AbstractUser`), even if for now it's no different from the standard one. Replacing the user model in a project that already has data and migrations is one of the most painful migrations in Django.

### Django settings and security

- `DEBUG = False` in production is **mandatory**: in DEBUG mode, on an error Django shows a page with a stack trace, settings and variables — a leak of internal data (see [[security]]).
- `SECRET_KEY` — from environment variables, not from the repository (it's used to sign sessions, CSRF tokens, password reset links: a leaked key lets them be forged).
- `ALLOWED_HOSTS` — the list of domains the application responds to (protection against `Host` header spoofing).
- `python manage.py check --deploy` — a built-in check for typical security configuration mistakes before deployment.
- Django's built-in **CSRF protection** (middleware + `{% csrf_token %}` in forms) is enabled by default — don't disable it "to make POST work" (see [[security]] on CSRF).

### Where to keep business logic

A classic debate in the Django community: "fat models" (logic in model methods) versus a separate **service layer** (`services.py` with functions like `place_order(user, items)`). For small applications, model methods are convenient; as complexity grows, a service layer gives the same thing as in a FastAPI application (see [[fastapi]] on layers, [[architecture]]): logic that can be called equally from a view, a Celery task, a management command and tests, without depending on the HTTP request and without hidden signals.
