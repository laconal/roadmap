# GitLab CI/CD на практике

GitLab объединяет репозиторий, CI/CD, реестр образов и пакетов в одном продукте, который можно установить на собственный сервер. Поэтому он часто встречается в компаниях с закрытым контуром. Здесь — пайплайн, правила запуска, runner'ы и сравнение с другими системами. Общие принципы — в [[devops/devops-sre#4. CI/CD глубже|devops-sre]], похожие идеи в другом исполнении — в [[github-actions]]. Каждый термин поясняется в скобках при первом использовании.

---

## 1. Из чего состоит

```
push ─► pipeline (.gitlab-ci.yml в корне)
          ├─ stage: check    → lint, test         (jobs одной стадии идут параллельно)
          ├─ stage: build    → build-image        (после успеха всей предыдущей стадии)
          └─ stage: deploy   → staging, production

GitLab  ◄── опрашивает ── GitLab Runner ──► executor: docker, kubernetes, shell
```

- **Job** — набор команд `script` в своём окружении, обычно в контейнере, заданном через `image`.
- **Stage (стадия)** — группа jobs. Следующая стадия начинается после успеха предыдущей.
- **`needs`** позволяет не ждать всю стадию: job стартует, как только готовы названные. Так получается граф вместо ступеней.
- **Runner** — программа, которая забирает задания у GitLab и выполняет их. **Executor** определяет где: в контейнере, в поде Kubernetes или прямо в shell сервера.

---

## 2. Полный пайплайн

```yaml
# .gitlab-ci.yml
stages: [check, build, deploy]

workflow:
  auto_cancel:
    on_new_commit: interruptible
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH

variables:
  IMAGE: $CI_REGISTRY_IMAGE:$CI_COMMIT_SHA

.python:
  image: ghcr.io/astral-sh/uv:0.14.0-python3.14-trixie-slim
  interruptible: true
  variables:
    UV_CACHE_DIR: $CI_PROJECT_DIR/.uv-cache
  cache:
    key:
      files: [uv.lock]
    paths: [.uv-cache]
  before_script:
    - uv sync --frozen

lint:
  extends: .python
  stage: check
  script:
    - uv run ruff check .
    - uv run mypy app

test:
  extends: .python
  stage: check
  services:
    - name: postgres:18
      alias: db
  variables:
    POSTGRES_PASSWORD: test
    DATABASE_URL: postgresql://postgres:test@db:5432/postgres
  script:
    - uv run pytest --junitxml=report.xml --cov=app
  coverage: '/TOTAL.*\s(\d+)%/'
  artifacts:
    when: always
    expire_in: 1 week
    reports:
      junit: report.xml

build-image:
  stage: build
  image: docker:29
  services:
    - docker:29-dind
  variables:
    DOCKER_TLS_CERTDIR: "/certs"
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
  script:
    - echo "$CI_REGISTRY_PASSWORD" | docker login "$CI_REGISTRY" -u "$CI_REGISTRY_USER" --password-stdin
    - docker build --tag "$IMAGE" .
    - docker push "$IMAGE"

.deploy:
  stage: deploy
  image: alpine:3.23
  script:
    - ./scripts/deploy.sh "$CI_ENVIRONMENT_NAME" "$IMAGE"

deploy-staging:
  extends: .deploy
  environment:
    name: staging
    url: https://staging.orders.example.com
  resource_group: staging
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH

deploy-production:
  extends: .deploy
  needs: [deploy-staging]
  environment:
    name: production
    url: https://orders.example.com
  resource_group: production
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
      when: manual
```

На что обратить внимание:

- **`workflow: rules`** решает, создавать ли пайплайн вообще. Без него push в ветку с открытым merge request часто запускает два одинаковых пайплайна.
- **Имя с точки** (`.python`) — скрытый job, шаблон для `extends`.
- **Зарезервированные слова** (`image`, `services`, `cache`, `variables`) не могут быть именами jobs, поэтому сборка называется `build-image`.
- **Сервис доступен по имени** (`db`), а не по `localhost`, потому что job сам работает в контейнере.
- **`resource_group`** не даёт двум деплоям в одно окружение идти одновременно.
- **`when: manual`** — кнопка. Кто может её нажать, определяют protected environments, они есть в платных тарифах.
- **`CI_REGISTRY_*`** GitLab создаёт сам на время job, отдельный пароль для реестра не нужен.

---

## 3. Правила запуска

`rules` проверяются сверху вниз, срабатывает **первое** совпадение. Если ничего не совпало, job не добавляется в пайплайн.

```yaml
docs:
  script: ["./scripts/build-docs.sh"]
  rules:
    - if: $CI_PIPELINE_SOURCE == "schedule"
      when: never
    - changes: ["docs/**/*"]
    - if: $CI_COMMIT_TAG
```

Старые `only` и `except` ещё встречаются, но смешивать их с `rules` в одном job нельзя.

---

## 4. Переменные, кэш, артефакты

**Переменные** задают в настройках проекта или группы:

- **Masked** — скрывается в логах. Это защита от случайного вывода, а не от злого умысла: значение можно вывести в изменённом виде.
- **Protected** — доступна только в защищённых ветках и тегах. Секреты production всегда должны быть protected, иначе их прочитает любой, кто может создать ветку.
- **File** — содержимое записывается во временный файл, а переменная хранит путь. Удобно для kubeconfig и сертификатов.

| | Кэш | Артефакт |
|---|---|---|
| Для чего | ускорить | передать результат |
| Гарантирован | нет | да, до истечения срока |
| Где хранится | у runner'а или в общем S3 | в GitLab |
| Кому доступен | будущим пайплайнам | следующим стадиям и для скачивания |

GitLab кэширует только пути **внутри** каталога проекта. Поэтому в примере `UV_CACHE_DIR` перенесён в `$CI_PROJECT_DIR`.

**Доступ к облаку** — через OIDC, как и в GitHub:

```yaml
plan:
  image: hashicorp/terraform:1.17
  id_tokens:
    AWS_TOKEN:
      aud: https://gitlab.example.com
  script: ["./scripts/plan.sh"]
```

---

## 5. Сборка образов

| Способ | Плюсы и минусы |
|---|---|
| Docker-in-Docker (`dind`) | привычные команды, но runner работает в режиме `privileged`: сборка фактически может получить root на машине |
| примонтированный `docker.sock` | быстро, есть общий кэш, но любой job управляет Docker всего сервера |
| BuildKit rootless, Buildah | без `privileged`, но настройка сложнее |

Первые два варианта допустимы, только если всем, кто может запускать пайплайны, вы доверяете так же, как администраторам этой машины. **Kaniko**, популярный раньше, Google больше не развивает.

---

## 6. Повторное использование

```yaml
include:
  - local: ci/python.yml
  - project: platform/ci-templates
    ref: v2.3.0
    file: /docker.yml
  - component: $CI_SERVER_FQDN/platform/components/deploy@1.2.0
    inputs:
      environment: staging
```

**CI/CD components** — современный способ: у компонента есть версия и описанные входные параметры. `ref` и версию всегда фиксируют, иначе чужое изменение сломает ваш пайплайн.

---

## 7. Свой runner

```yaml
# compose.yaml
name: gitlab-runner
services:
  runner:
    image: gitlab/gitlab-runner:alpine
    restart: unless-stopped
    volumes:
      - ./config:/etc/gitlab-runner
      - /var/run/docker.sock:/var/run/docker.sock
```

```bash
docker compose run --rm runner register \
  --non-interactive --url https://gitlab.example.com \
  --token "$RUNNER_TOKEN" --executor docker --docker-image alpine:3.23
```

Токен получают в интерфейсе при создании runner'а. Здесь сокет нужен самому runner'у, чтобы запускать контейнеры; в контейнеры заданий он при этом не попадает. Поэтому машину с runner'ом стоит держать отдельно от production.

- **`concurrent`** в `config.toml` — сколько заданий выполнять одновременно. По умолчанию одно, и из-за этого пайплайны "стоят в очереди".
- **Теги** направляют job на нужный runner. Job с тегом, для которого runner'а нет, зависнет в `pending`.
- **Shell executor** не изолирует задания друг от друга. Используют его только для доверенных проектов.

---

## 8. GitLab, GitHub, Jenkins

| | GitLab CI | GitHub Actions | Jenkins |
|---|---|---|---|
| Описание | `.gitlab-ci.yml` | `.github/workflows/*.yml` | `Jenkinsfile` (Groovy) |
| Порядок | стадии и `needs` | `needs` | `stages`, `parallel` |
| Окружение job | контейнер | виртуальная машина или контейнер | агент |
| Готовые блоки | components, `include` | actions из Marketplace | плагины, shared libraries |
| Свой сервер | да, есть бесплатная версия | раннеры — да, сам GitHub — только Enterprise | да, всегда |
| Обслуживание | обновления GitLab | почти нет | сервер, плагины, агенты |
| Сильная сторона | всё в одном продукте | экосистема, open source | гибкость и нестандартные задачи |

Соответствие понятий: job и там и там, `stage` ≈ группа jobs с общим `needs`, `extends` ≈ composite action, `include` ≈ reusable workflow, `resource_group` ≈ `concurrency`, `environment` совпадает. Jenkins подробно разобран в [[02_JENKINS_GUIDE]].

Выбор почти всегда определяется тем, где уже лежит код. Важнее, чтобы логика жила в скриптах, а не в YAML.

---

## 9. Отладка

| Симптом | Причина |
|---|---|
| job в `pending` | нет подходящего runner'а: теги, protected-ветка, исчерпан `concurrent` |
| job не появился | не совпало ни одно правило |
| переменная пустая | она protected, а ветка — нет |
| два пайплайна на один push | нет `workflow: rules` |
| `Cannot connect to the Docker daemon` | нет сервиса `dind` или runner не `privileged` |
| `needs` ссылается на отсутствующий job | тот отфильтрован правилами: добавить `optional: true` или согласовать `rules` |

- **Pipeline editor** в GitLab показывает итоговый файл со всеми `include` и проверяет его.
- Переменная `CI_DEBUG_TRACE: "true"` печатает всё, **включая секреты**. Включают её ненадолго, а лог потом удаляют.

---

## Практические задания

1. Собрать пайплайн из раздела 2 на gitlab.com для небольшого проекта.
2. Убрать `workflow: rules`, увидеть двойной запуск, вернуть.
3. Подключить собственный runner и направить на него job по тегу.
4. Построить граф через `needs` и сравнить общее время.
5. Вынести общую часть в отдельный проект и подключить по версии.
6. Проверить, что секрет production недоступен из обычной ветки.

## Вопросы для самопроверки

1. Чем `needs` отличается от стадий?
2. Почему база в GitLab CI доступна по имени сервиса, а в GitHub Actions — часто по `localhost`?
3. Чем masked-переменная отличается от protected?
4. Чем рискует компания, монтируя `docker.sock` в задания?
5. Почему job завис в `pending`?
