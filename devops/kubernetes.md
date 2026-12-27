# Kubernetes на практике

Kubernetes (K8s) решает задачи, которые появляются, когда контейнеров и серверов становится много: куда поставить контейнер, что делать при падении узла, как обновиться без простоя, как сервисам находить друг друга. Здесь — как развернуть приложение с нуля, управлять им и отлаживать. Самый короткий обзор — в [[devops/devops#Kubernetes — минимум для backend-разработчика|devops]], а архитектура кластера, QoS, размещение подов и безопасность — в [[devops/devops-sre#2. Kubernetes глубже|devops-sre]]. Нужен уверенный [[docker]]. Каждый термин поясняется в скобках при первом использовании.

---

## 1. Нужен ли он вообще

Kubernetes платит за себя, когда сервисов много, нужны автоматическое масштабирование и единый способ деплоя для нескольких команд. Цена — сложность: сеть, хранилище, права, регулярные обновления кластера. Для одного-двух сервисов часто хватает Compose на виртуальной машине или управляемых контейнеров в облаке (см. [[devops/cloud|cloud]]).

Главная идея — **декларативность**: вы описываете желаемое состояние, а контроллеры непрерывно приводят к нему кластер. Поэтому вместо "запусти контейнер" здесь "должно работать три копии".

Сравните термостат и печь. Печь топят: подложил дров — стало теплее. На термостате ставят 21 градус, а дальше он сам включает и выключает нагрев. Kubernetes — термостат. Вы не запускаете контейнеры, а записываете, сколько их должно быть. Умер один — появится новый, и никто не давал такой команды.

Непривычное следствие: «удалить» под нельзя, если он описан в Deployment. Контроллер увидит, что копий две вместо трёх, и создаст замену.

---

## 2. Локальный кластер и kubectl

**kind** запускает узлы Kubernetes как контейнеры Docker. Альтернативы — k3d и minikube.

```bash
kind create cluster --name lab
kind load docker-image orders-api:dev --name lab     # передать локальный образ без registry

kubectl config get-contexts                 # какие кластеры настроены
kubectl config use-context kind-lab
kubectl create namespace orders
kubectl config set-context --current --namespace=orders
```

Шаг `kind load` часто пропускают и получают `ImagePullBackOff`. Узлы кластера — отдельные контейнеры со своим хранилищем образов, и то, что собрано у вас на машине, им не видно. Команда переносит образ внутрь.

**Контекст** — кластер, пользователь и namespace. Самая дорогая ошибка с `kubectl` — выполнить команду не в том кластере, поэтому контекст полезно показывать в приглашении терминала, а доступ к production давать только на чтение.

```bash
kubectl get deploy,po,svc                   # несколько типов сразу
kubectl explain deployment.spec.strategy    # справка по полям прямо из кластера
kubectl diff -f k8s/                        # что изменится
kubectl apply -f k8s/                       # применить
```

Возьмите в привычку третью команду. `diff` показывает, что изменится **на самом деле**, с учётом того, что уже есть в кластере. Это то же, что `terraform plan`, и по той же причине.

---

## 3. Приложение целиком

```yaml
# k8s/app.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: orders-config
data:
  LOG_LEVEL: info
  DB_HOST: orders-db
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: orders-api
  labels: { app: orders-api }
spec:
  replicas: 3
  selector:
    matchLabels: { app: orders-api }
  strategy:
    rollingUpdate: { maxSurge: 1, maxUnavailable: 0 }
  template:
    metadata:
      labels: { app: orders-api }
    spec:
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        seccompProfile: { type: RuntimeDefault }
      terminationGracePeriodSeconds: 40
      containers:
        - name: api
          image: ghcr.io/example/orders-api:1.4.2
          ports:
            - { name: http, containerPort: 8000 }
          envFrom:
            - configMapRef: { name: orders-config }
            - secretRef: { name: orders-secrets }
          resources:
            requests: { cpu: 250m, memory: 256Mi }
            limits: { memory: 256Mi }
          startupProbe:
            httpGet: { path: /health/live, port: http }
            periodSeconds: 2
            failureThreshold: 30
          livenessProbe:
            httpGet: { path: /health/live, port: http }
          readinessProbe:
            httpGet: { path: /health/ready, port: http }
            periodSeconds: 5
          lifecycle:
            preStop:
              sleep: { seconds: 10 }
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities: { drop: [ALL] }
          volumeMounts:
            - { name: tmp, mountPath: /tmp }
      volumes:
        - name: tmp
          emptyDir: {}
---
apiVersion: v1
kind: Service
metadata:
  name: orders-api
spec:
  selector: { app: orders-api }
  ports:
    - { name: http, port: 80, targetPort: http }
```

Файл длинный, но состоит из трёх объектов, и каждый отвечает на свой вопрос.

**ConfigMap** — какие настройки. Они лежат отдельно от образа, поэтому один и тот же образ работает и на стенде, и в production.

**Deployment** — что и как запускать. Внутри `template` описан под, всё снаружи говорит, сколько их и как обновлять. `maxUnavailable: 0` вместе с `maxSurge: 1` означает: сначала поднять новый, дождаться готовности, и только потом убрать старый.

**Service** — по какому адресу всё это найти.

Отдельно стоит разобраться с ресурсами. `requests` — это **бронь**: по ней планировщик ищет узел, где есть место. `limits` — **потолок**. Для памяти они равны, потому что превысивший лимит процесс убивают, и лучше сразу знать, сколько ему дано. Для процессора потолка нет намеренно: превышение не убивает, а притормаживает, и свободные такты жалко терять.

Блок `securityContext` забирает у контейнера всё, что ему не нужно: права root, запись на диск, лишние возможности ядра. Поэтому и понадобился отдельный том для `/tmp`: писать больше некуда.

Как объекты связаны между собой:

- **Deployment → ReplicaSet → Pod.** При обновлении образа Deployment создаёт новый ReplicaSet и постепенно переносит на него реплики. Старый остаётся с нулём реплик, поэтому возможен откат.
- **Service находит поды по меткам.** Он ничего не знает о Deployment. Если `selector` не совпал с метками подов, список адресов пуст, и запросы не доходят.
- **`startupProbe`** даёт приложению до 60 секунд на запуск, пока остальные проверки не начались.
- **`preStop`** решает гонку при остановке пода, она разобрана в [[devops/devops-sre#Graceful shutdown в Kubernetes гонка с Endpoints|devops-sre]].

Секрет не хранят в Git открытым текстом. Для лаборатории его достаточно создать командой:

```bash
kubectl create secret generic orders-secrets --from-literal=DB_PASSWORD='dev-only'
```

Легко запутаться в проверках, хотя вопросы у них разные. `liveness`: «жив ли процесс? если нет — **перезапустить**». `readiness`: «готов ли принимать запросы? если нет — **не присылать**, но не трогать». Приложение, потерявшее базу, живо, но не готово. Перезапуск ему не поможет, а очередь запросов только навредит.

### ConfigMap изменился, а приложение — нет

Переменные окружения читаются один раз при старте контейнера, поэтому после изменения ConfigMap нужен `kubectl rollout restart deployment/orders-api`. Kustomize и Helm решают это иначе: добавляют хеш конфигурации в имя или аннотацию, и поды пересоздаются сами. Файлы, примонтированные из ConfigMap, обновляются без перезапуска, но с задержкой, и приложение должно само их перечитать.

То же самое с секретами. Сменили пароль базы, обновили Secret — а приложение ходит со старым, пока его не перезапустят. Об этом вспоминают, когда старый пароль уже отозван.

---

## 4. Как запрос попадает в под

```
клиент ─► балансировщик ─► Gateway или Ingress ─► Service (виртуальный IP) ─► Pod IP:8000
                                                       ▲
                                  EndpointSlice: адреса готовых (Ready) подов
```

Проследим по схеме. Виртуальный IP сервиса не принадлежит ни одной машине: это запись в правилах ядра на каждом узле, «пакеты на этот адрес отправлять одному из этих подов». Список подов постоянно обновляется, и попадают туда только готовые. Поэтому под, не прошедший `readiness`, тихо выпадает из обслуживания, а клиенты ничего не замечают.

| Тип Service | Доступ |
|---|---|
| `ClusterIP` | только внутри кластера (по умолчанию) |
| `NodePort` | порт на каждом узле |
| `LoadBalancer` | внешний балансировщик облака |
| headless (`clusterIP: None`) | DNS возвращает адреса самих подов, нужен для StatefulSet |

Внутри кластера сервис доступен по имени `orders-api` из своего namespace и `orders-api.orders.svc.cluster.local` из любого.

**HTTP-трафик снаружи** описывают двумя способами:

- **Ingress** — старый и самый распространённый API. Самого объекта мало, нужен контроллер, который его выполняет. Популярный `ingress-nginx` больше не развивается: проект объявил о завершении поддержки в марте 2026 года, поэтому для новых установок выбирают другую реализацию.
- **Gateway API** — его преемник: разделяет роли (инфраструктура владеет `Gateway`, команда — маршрутами) и умеет делить трафик по весам. Реализуют Envoy Gateway, Traefik, Cilium, Istio и облачные провайдеры.

```yaml
# k8s/route.yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: orders-api
spec:
  parentRefs:
    - { name: public, namespace: infra }
  hostnames: ["orders.example.com"]
  rules:
    - matches:
        - path: { type: PathPrefix, value: / }
      backendRefs:
        - { name: orders-api, port: 80 }
```

Читается так: «запросы к `orders.example.com` с любым путём отправлять сервису `orders-api`». Маршрут лежит рядом с приложением и принадлежит команде, а сам шлюз с сертификатами — в другом пространстве имён, у тех, кто отвечает за вход в кластер. С Ingress эти две заботы были смешаны в одном объекте.

### NetworkPolicy

По умолчанию любой под может обратиться к любому. Политика ниже пускает к API только поды из namespace `infra`, а самому API разрешает лишь базу и DNS. Нужен сетевой плагин с поддержкой политик, иначе объект создастся, но ничего не ограничит.

```yaml
# k8s/netpol.yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: orders-api
spec:
  podSelector:
    matchLabels: { app: orders-api }
  policyTypes: [Ingress, Egress]
  ingress:
    - from:
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: infra }
      ports: [{ port: 8000 }]
  egress:
    - to:
        - podSelector:
            matchLabels: { app: orders-db }
      ports: [{ port: 5432 }]
    - to:
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: kube-system }
      ports:
        - { port: 53, protocol: UDP }
        - { port: 53, protocol: TCP }
```

Важно понять, как политика вообще действует. Пока подов никто не упомянул, им можно всё. Но стоит одной политике **выбрать** под, как для него запрещено всё, что не разрешено явно. Политики только добавляют разрешения, запрещающих правил нет. Поэтому и нужно перечислять DNS: выбрав под с типом `Egress`, вы закрыли ему выход целиком.

Забытый DNS — самая частая ошибка: приложение получает не отказ, а таймаут при разрешении имени.

---

## 5. Обновление и откат

```bash
kubectl set image deployment/orders-api api=ghcr.io/example/orders-api:1.4.3    # для лаборатории
kubectl rollout status deployment/orders-api --timeout=120s     # ненулевой код, если не успело
kubectl rollout history deployment/orders-api
kubectl rollout undo deployment/orders-api
```

`kubectl apply` сообщает лишь о том, что описание принято. Успех деплоя показывает `rollout status`, поэтому в CI эта команда обязательна.

Эту разницу стоит прочувствовать. Вы отдали бумагу в канцелярию, её приняли и поставили печать. Сделали ли то, что в ней написано, печать не говорит. Опечатка в имени образа пройдёт `apply` без замечаний, и три новых пода будут бесконечно пытаться его скачать, а старые, к счастью, продолжат работать.

В production образ меняют в Git, а не командой `set image`: иначе следующий `apply` вернёт старую версию. Подробнее — [[devops/devops-sre#3. GitOps|GitOps]].

Миграции базы запускают отдельным Job **до** обновления Deployment:

```yaml
# k8s/migrate.yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: orders-migrate-1-4-3
spec:
  backoffLimit: 2
  activeDeadlineSeconds: 600
  ttlSecondsAfterFinished: 86400
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: migrate
          image: ghcr.io/example/orders-api:1.4.3
          command: ["alembic", "upgrade", "head"]
          envFrom:
            - configMapRef: { name: orders-config }
            - secretRef: { name: orders-secrets }
```

Почему не запускать миграции при старте приложения? Копий три, и все стартуют разом: три процесса начнут менять схему одновременно. Job выполняется один раз и завершается. `backoffLimit` ограничивает число попыток, `activeDeadlineSeconds` — время, чтобы миграция, застрявшая на блокировке, не висела вечно. А номер версии в имени нужен потому, что выполненный Job нельзя изменить, для следующего выпуска создают новый.

Раз старая версия приложения ещё работает, пока схема уже новая, миграция обязана быть совместима с обеими (см. [[databases/database|database]] про expand/contract).

---

## 6. Данные

```
Pod ─► PersistentVolumeClaim (заявка: "10 ГБ, fast") ─► StorageClass ─► PersistentVolume (реальный диск)
```

Почему столько посредников? Чтобы описание приложения не зависело от места. Разработчик пишет: «мне нужно 10 ГБ, быстрых». В облаке это превратится в сетевой диск, на вашем ноутбуке — в каталог. Заявление одно и то же.

- **PVC** описывает потребность, **StorageClass** знает, как создать диск у провайдера.
- `ReadWriteOnce` — том доступен на запись с одного **узла**. Поэтому Deployment с таким томом и стратегией RollingUpdate может зависнуть: новый под на другом узле ждёт диск, который занят старым.
- `reclaimPolicy: Delete` (частое значение по умолчанию) удаляет диск вместе с PVC. Для важных данных нужен `Retain`.

База в Kubernetes возможна через оператор (например, CloudNativePG), но первое время проще держать её вне кластера, в управляемом сервисе.

---

## 7. Kustomize и Helm

Окружения отличаются числом реплик, адресами и версией образа. Копировать ради этого все манифесты не нужно.

**Kustomize** накладывает изменения на общую основу:

```yaml
# k8s/overlays/production/kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
namespace: orders
resources:
  - ../../base
images:
  - name: ghcr.io/example/orders-api
    newTag: 1.4.3
patches:
  - target: { kind: Deployment, name: orders-api }
    patch: |-
      - op: replace
        path: /spec/replicas
        value: 6
```

Основа остаётся нетронутой, обычными манифестами. Поверх накладывают список отличий: другая версия образа, шесть реплик вместо трёх. Прочитав десять строк, вы знаете всё, чем production отличается от стенда. При копировании файлов это знание теряется уже через месяц.

```bash
kubectl kustomize k8s/overlays/production        # посмотреть результат
kubectl apply -k k8s/overlays/production
```

**Helm** использует шаблоны и ведёт историю релизов. Чаще всего им ставят чужие приложения:

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm show values prometheus-community/kube-prometheus-stack > values.yaml
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace --version <версия> -f values.yaml
helm template orders ./chart -f values-prod.yaml     # увидеть итоговый YAML до установки
helm rollback monitoring 1
```

Чем Helm отличается по сути? Kustomize **правит готовое**, Helm **подставляет в заготовку**. Второе мощнее: чарт умеет условия и циклы, и чужое приложение из сорока объектов ставится с десятком настроек. Но и читать шаблон YAML труднее. Поэтому часто поступают так: своё — Kustomize, чужое — Helm.

Версию чарта стоит фиксировать: без `--version` установится последняя.

---

## 8. Права: RBAC

**ServiceAccount** — учётная запись для подов и автоматики. **Role** перечисляет разрешения в namespace, **RoleBinding** выдаёт их.

```yaml
# k8s/rbac.yaml
apiVersion: v1
kind: ServiceAccount
metadata: { name: ci-deploy }
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata: { name: ci-deploy }
rules:
  - apiGroups: ["apps"]
    resources: ["deployments"]
    verbs: ["get", "list", "watch", "patch"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata: { name: ci-deploy }
subjects:
  - { kind: ServiceAccount, name: ci-deploy }
roleRef: { apiGroup: rbac.authorization.k8s.io, kind: Role, name: ci-deploy }
```

Три объекта складываются в одну фразу: «учётной записи `ci-deploy` разрешено смотреть и менять Deployment в этом пространстве имён». Обратите внимание, чего здесь нет: удаления, секретов, других пространств имён. Украденный токен CI позволит выкатить плохую версию, но не удалит базу. Правда, абзац ниже объясняет, почему и это немало.

```bash
kubectl auth can-i delete pods --as=system:serviceaccount:orders:ci-deploy
```

Право создавать поды или менять Deployment косвенно даёт доступ ко всем секретам namespace: их достаточно примонтировать в свой под.

---

## 9. Диагностика

Двигаться удобно снаружи внутрь или наоборот, но по порядку:

```
kubectl get pods
 ├─ Pending            → describe pod: события планировщика (ресурсы, taints, PVC)
 ├─ ImagePullBackOff   → имя и тег образа, доступ к registry (imagePullSecrets)
 ├─ CrashLoopBackOff   → logs --previous, код выхода, нет ли OOMKilled
 ├─ Running, 0/1 Ready → describe pod: какая проверка не проходит
 └─ 1/1 Ready, но сервис не отвечает
      ├─ kubectl get endpointslices -l kubernetes.io/service-name=orders-api
      │    пусто → selector не совпадает с метками подов
      ├─ kubectl port-forward pod/<под> 8000:8000 → отвечает ли само приложение
      ├─ kubectl port-forward svc/orders-api 8000:80 → верен ли targetPort
      └─ маршрут, Gateway или Ingress, NetworkPolicy, DNS
```

Схема опирается на одну мысль: каждое состояние говорит, **докуда дошло**. `Pending` — не нашли узел. `ImagePullBackOff` — узел есть, образа нет. `CrashLoopBackOff` — образ есть, процесс запускается и умирает. `Running`, но не готов — процесс жив, проверка не проходит. Определив этап, вы отбрасываете три четверти возможных причин.

Для ветви «готов, но не отвечает» две команды `port-forward` делят путь пополам. Напрямую к поду работает, а через сервис нет — ошибка в сервисе. Не работает и напрямую — в приложении.

```bash
kubectl events --for pod/<под>
kubectl debug -it <под> --image=nicolaka/netshoot --target=api     # утилиты рядом с приложением
kubectl run tmp --rm -it --image=busybox:1.37 --restart=Never -- nslookup orders-api
```

### Частые ошибки

- **Проверка базы в liveness**: сбой базы перезапускает все поды сразу.
- **Нет `requests`**: планировщик размещает поды вслепую, а HPA по CPU не работает.
- **Тег `latest`**: неизвестно, что запущено, и откатываться некуда.
- **Одна реплика** и ожидание обновлений узлов без простоя.
- **Несколько воркеров в поде** при лимите, рассчитанном на один: OOMKilled под нагрузкой.
- **`kubectl edit` в production**: изменение нигде не записано и исчезнет при следующем деплое.

---

## Практические задания

1. Поднять kind, развернуть `orders-api` с базой и открыть его через `port-forward`.
2. Сломать по очереди: тег образа, `selector` у Service, readiness-проверку, лимит памяти. Каждый раз найти причину по схеме из раздела 9.
3. Обновлять приложение под нагрузкой (`k6` или `hey`) и добиться нуля ошибок. Затем убрать `preStop` и сравнить.
4. Сделать overlay для staging и production, отличающиеся репликами и версией.
5. Поставить kube-prometheus-stack через Helm и найти на графиках свой под.
6. Запретить трафик по умолчанию и разрешить только нужный.

## Вопросы для самопроверки

1. Что произойдёт, если удалить под, которым управляет Deployment? А если удалить ReplicaSet?
2. Как Service узнаёт, куда отправлять запросы?
3. Чем отличаются `requests` и `limits`?
4. Почему `kubectl apply` завершился успешно, а новая версия не работает?
5. Почему после изменения ConfigMap приложение видит старое значение?
6. Под в статусе Running, но трафик не получает. Что проверить?

**Дальше:** [[devops/devops-sre#2. Kubernetes глубже|устройство кластера и эксплуатация]], [[monitoring]], [[logging]].
