# Jenkins: как он устроен, интеграции, безопасность и доступ

Справочник к уже настроенному Jenkins (см. `01_JENKINS_SETUP.md`). Здесь объясняется, как Jenkins
работает внутри, как писать пайплайны, с чем его можно интегрировать, как управлять паролями и
пользователями, как закрыть доступ через SSH-туннель или HTTPS и как его обслуживать.

Обозначения те же, что в первом документе:
🟢 **[сервер, debian]** — терминал на сервере под `debian`; 💻 **[локально]** — ваш компьютер;
🌐 **[браузер, Jenkins]** — веб-интерфейс Jenkins.

---

## Содержание

1. [Что такое Jenkins и CI/CD](#1-что-такое-jenkins-и-cicd)
2. [Архитектура: controller, agents, executors](#2-архитектура-controller-agents-executors)
3. [Где Jenkins хранит данные (JENKINS_HOME)](#3-где-jenkins-хранит-данные-jenkins_home)
4. [Жизненный цикл сборки](#4-жизненный-цикл-сборки)
5. [Типы задач (Jobs)](#5-типы-задач-jobs)
6. [Pipeline подробно](#6-pipeline-подробно)
7. [Триггеры: когда запускается сборка](#7-триггеры-когда-запускается-сборка)
8. [Credentials: хранение секретов](#8-credentials-хранение-секретов)
9. [Плагины](#9-плагины)
10. [Интеграции](#10-интеграции)
11. [Пользователи, пароли и права доступа](#11-пользователи-пароли-и-права-доступа)
12. [Сетевой доступ: порт, SSH-туннель, HTTPS](#12-сетевой-доступ-порт-ssh-туннель-https)
13. [Агенты: подключение дополнительных машин по SSH](#13-агенты-подключение-дополнительных-машин-по-ssh)
14. [Обслуживание: бэкап, обновления, логи, диск](#14-обслуживание-бэкап-обновления-логи-диск)
15. [Чек-лист безопасности](#15-чек-лист-безопасности)
16. [Шпаргалка команд](#16-шпаргалка-команд)

---

## 1. Что такое Jenkins и CI/CD

**Jenkins** — это сервер автоматизации с открытым исходным кодом. Он запускает заданную
последовательность действий (сборку, тесты, деплой) в ответ на событие: push в репозиторий,
расписание, нажатие кнопки, вызов API.

- **CI (Continuous Integration)**: каждое изменение кода автоматически собирается и проверяется (линтер, тесты). Цель — узнать о поломке сразу, а не через неделю.
- **CD (Continuous Delivery / Deployment)**: проверенный код автоматически готовится к выкладке (Delivery) или сразу выкладывается на сервер (Deployment).

Сильные стороны Jenkins: бесплатный, работает на своём сервере (код и секреты не уходят третьим
лицам), огромное число плагинов, пайплайн описывается кодом (`Jenkinsfile`).

Слабые стороны: всё обслуживаете сами (обновления, бэкапы, безопасность), плагины бывают
несовместимы друг с другом, интерфейс сложнее, чем у GitHub Actions или GitLab CI.

---

## 2. Архитектура: controller, agents, executors

```
                       ┌───────────────────────────────┐
                       │      Jenkins controller       │
   браузер ──HTTP────► │  веб-интерфейс, планировщик,  │
   GitHub ──webhook──► │  хранение задач и credentials │
                       │                               │
                       │  Built-In Node (executors: 2) │ ← у нас сборки выполняются здесь
                       └──────────┬────────────────────┘
                                  │ SSH / WebSocket / TCP
                ┌─────────────────┼─────────────────┐
                ▼                 ▼                 ▼
          Agent "linux"     Agent "docker"    Agent "windows"
          executors: 4      executors: 2      executors: 1
```

| Термин | Что это |
|---|---|
| **Controller** (раньше «master») | главный процесс Jenkins: веб-интерфейс, хранение настроек, распределение сборок |
| **Node** | любая машина, на которой могут выполняться сборки |
| **Built-In Node** | сам controller как node. У вас сейчас все сборки идут на нём |
| **Agent** (раньше «slave») | дополнительная машина, подключённая к controller |
| **Executor** | «слот» для одновременной сборки на node. 2 executor = две сборки параллельно. На главной странице это видно как `Build Executor Status 0/2` |
| **Label** | метка node (`linux`, `docker`, `gpu`), по ней пайплайн выбирает, где выполняться |
| **Workspace** | папка на node, куда клонируется код для конкретной задачи |

### Сборки на controller: нормально ли это

Для личного сервера с одним доверенным репозиторием — да. Но рекомендация проекта Jenkins:
**на controller сборки не выполнять** (Built-In Node → executors: 0), а выполнять их на агентах.
Причина: сборка на controller запускается от пользователя `jenkins` и может прочитать
`/var/lib/jenkins`, включая зашифрованные credentials **и ключи для их расшифровки**. Если в
репозиторий может пушить кто-то посторонний, это риск.

Как переключить, когда появятся агенты: **Manage Jenkins → Nodes → Built-In Node → Configure → Number of executors: 0**.

---

## 3. Где Jenkins хранит данные (JENKINS_HOME)

В Debian `JENKINS_HOME` = `/var/lib/jenkins`, владелец — пользователь `jenkins`.

```
/var/lib/jenkins/
├── config.xml                 # главная конфигурация (безопасность, executors и т.д.)
├── credentials.xml            # credentials (зашифрованы)
├── secrets/                   # ⚠️ ключи шифрования; без них credentials не расшифровать
│   ├── master.key
│   ├── hudson.util.Secret
│   └── initialAdminPassword   # одноразовый пароль первого входа
├── jobs/
│   └── my-project/
│       ├── config.xml         # настройки задачи
│       ├── nextBuildNumber
│       └── builds/
│           └── 5/
│               ├── log        # Console Output сборки #5
│               └── build.xml  # результат, длительность, кто запустил
├── workspace/
│   └── my-project/            # клон репозитория, тут выполняются команды
├── plugins/                   # установленные плагины (*.jpi / *.hpi)
├── users/                     # пользователи веб-интерфейса и их пароли (хеши)
├── nodes/                     # настройки агентов
└── logs/                      # служебные логи
```

Все эти файлы можно читать, но **менять их вручную, пока Jenkins работает, не стоит**: при
следующем сохранении из интерфейса Jenkins перезапишет их своей версией из памяти.

---

## 4. Жизненный цикл сборки

На примере нашей задачи `my-project`:

1. **Триггер**: push → webhook → Jenkins решает запустить сборку.
2. **Очередь (Build Queue)**: сборка ждёт свободный executor.
3. **Получение Jenkinsfile**: Jenkins забирает из репозитория только `Jenkinsfile` (Lightweight checkout).
4. **Разбор Jenkinsfile**: здесь ловятся синтаксические ошибки вроде нашей `step` вместо `steps`.
5. **Checkout**: полный клон или `git fetch` в `workspace/my-project`.
6. **Этапы (stages)**: выполняются по очереди. Каждый `sh` — отдельный процесс shell.
7. **post-действия**: уведомления, очистка, откат (если описаны).
8. **Результат**: `SUCCESS`, `UNSTABLE` (например, упали тесты, но сборка прошла), `FAILURE`, `ABORTED` (остановлена вручную или по таймауту), `NOT_BUILT`.

Номер сборки (`#1`, `#2`, …) растёт всегда, даже если сборка упала. Он доступен в пайплайне
как `BUILD_NUMBER`.

---

## 5. Типы задач (Jobs)

| Тип | Когда использовать |
|---|---|
| **Freestyle project** | старый способ: шаги настраиваются мышкой в интерфейсе. Подходит для простых разовых задач, но конфигурация не хранится в git |
| **Pipeline** | **наш вариант**: одна задача, логика в `Jenkinsfile`. Ветка указывается явно |
| **Multibranch Pipeline** | Jenkins сам находит все ветки (и pull request) с `Jenkinsfile` и создаёт для каждой отдельную задачу. Стандарт для командной работы |
| **Organization Folder** | то же, но для всех репозиториев организации GitHub или GitLab сразу |
| **Folder** | просто папка для группировки задач (и credentials с ограниченной областью) |

**Когда переходить на Multibranch:** когда появятся ветки и pull request, и нужно проверять
каждую ветку до слияния в `main`.

---

## 6. Pipeline подробно

### 6.1. Declarative и Scripted

Есть два синтаксиса Jenkinsfile:

- **Declarative** (`pipeline { ... }`) — строгая структура, понятные ошибки, проще читать. **Используйте его.**
- **Scripted** (`node { ... }`) — по сути Groovy-скрипт, больше свободы и больше способов ошибиться.

Внутри декларативного пайплайна можно вставить кусок Groovy в блок `script { ... }`, если это
действительно нужно.

### 6.2. Полная структура декларативного пайплайна

```groovy
pipeline {
    agent any                       // где выполнять: any | none | { label 'linux' } | { docker { ... } }

    options {
        timeout(time: 15, unit: 'MINUTES')                  // убить сборку, если идёт дольше
        buildDiscarder(logRotator(numToKeepStr: '30'))      // хранить только 30 последних сборок
        disableConcurrentBuilds()                           // не запускать две сборки одновременно
        timestamps()                                        // время в каждой строке лога (плагин Timestamper)
    }

    parameters {                    // параметры, которые спрашиваются при ручном запуске
        booleanParam(name: 'RUN_TESTS', defaultValue: true, description: 'Запускать тесты?')
        choice(name: 'ENV', choices: ['staging', 'production'], description: 'Окружение')
    }

    environment {                   // переменные окружения для всех этапов
        APP_NAME = 'jenkinsTesting'
        PYTHONUNBUFFERED = '1'
    }

    triggers {                      // автозапуск (см. раздел 7)
        pollSCM('H/5 * * * *')
    }

    stages {
        stage('Check') {
            steps {
                sh 'python3 -m py_compile main.py'
            }
        }

        stage('Test') {
            when { expression { params.RUN_TESTS } }        // выполнять этап только при условии
            steps {
                sh 'python3 -m pytest --junitxml=report.xml'
            }
            post {
                always { junit 'report.xml' }               // отчёт о тестах в интерфейсе
            }
        }

        stage('Parallel checks') {
            parallel {                                      // этапы параллельно
                stage('Lint')  { steps { sh 'ruff check .' } }
                stage('Types') { steps { sh 'basedpyright' } }
            }
        }

        stage('Deploy') {
            when { branch 'main' }                          // только для ветки main (в Multibranch)
            steps {
                echo "Деплой ${APP_NAME} в ${params.ENV}, сборка #${BUILD_NUMBER}"
            }
        }
    }

    post {                          // выполняется после всех этапов
        always   { echo 'Сборка завершена' }
        success  { echo 'Всё хорошо' }
        failure  { echo 'Что-то упало' }                    // сюда ставят уведомления и откат
        unstable { echo 'Тесты упали' }
        cleanup  { cleanWs() }                              // очистить workspace (плагин Workspace Cleanup)
    }
}
```

> Не все шаги доступны «из коробки»: `timestamps()` требует плагина Timestamper, `cleanWs()` —
> Workspace Cleanup, `junit` — JUnit. Большинство из них входит в suggested plugins.
> Если шага нет, Jenkins выдаст `No such DSL method '...'`.

### 6.3. Встроенные переменные окружения

| Переменная | Пример | Что это |
|---|---|---|
| `BUILD_NUMBER` | `17` | номер сборки |
| `BUILD_URL` | `http://IP:8080/job/my-project/17/` | ссылка на сборку |
| `JOB_NAME` | `my-project` | имя задачи |
| `WORKSPACE` | `/var/lib/jenkins/workspace/my-project` | рабочая папка |
| `GIT_COMMIT` | `a1b2c3...` | хеш текущего коммита |
| `GIT_BRANCH` | `origin/main` | ветка |
| `BRANCH_NAME` | `main` | ветка (только в Multibranch) |
| `JENKINS_URL` | `http://IP:8080/` | адрес Jenkins |

Полный список доступен в самом Jenkins: `http://IP_СЕРВЕРА:8080/env-vars.html`.

### 6.4. Кавычки: одинарные и двойные

Это частый источник ошибок и утечек секретов.

```groovy
sh 'echo $BUILD_NUMBER'      // одинарные: строку подставляет shell (переменная окружения)
sh "echo ${BUILD_NUMBER}"    // двойные: строку подставляет Groovy ДО запуска shell
sh '''
    echo "многострочный"
    echo "скрипт"
'''                          // тройные одинарные: многострочный shell-скрипт
```

**Правило:** секреты (пароли, токены) всегда передавайте в **одинарных** кавычках, чтобы их
подставлял shell. С двойными кавычками Groovy вставит секрет прямо в текст команды, и Jenkins
выдаст предупреждение о небезопасной интерполяции.

### 6.5. Полезные инструменты в интерфейсе

- **Pipeline Syntax** (ссылка в настройках задачи или `.../job/my-project/pipeline-syntax`) — генератор фрагментов: выбираете шаг мышкой, получаете готовый код.
- **Replay** (в меню конкретной сборки) — перезапустить сборку с отредактированным Jenkinsfile, не делая коммит. Удобно для отладки.
- **Restart from Stage** — перезапустить сборку с определённого этапа (только для Declarative).
- **Declarative Directive Generator** — то же, что Pipeline Syntax, но для директив (`options`, `triggers`, `when`…).

### 6.6. Код возврата — главный сигнал

Jenkins не понимает вывод программы, он смотрит только на **код завершения** команды:
`0` — успех, всё остальное — ошибка. Поэтому:

```python
import sys

def main() -> int:
    # ... логика ...
    return 0        # 0 — успех, любое другое число — ошибка

if __name__ == "__main__":
    sys.exit(main())   # передать результат main() в код завершения
```

Если нужно проверить именно **вывод**:

```groovy
script {
    def out = sh(script: 'python3 main.py', returnStdout: true).trim()
    if (out != '0') {
        error("Ожидалось 0, получено: ${out}")
    }
}
```

---

## 7. Триггеры: когда запускается сборка

| Способ | Как настроить | Когда использовать |
|---|---|---|
| **Вручную** | кнопка **Build Now** / **Build with Parameters** | отладка, ручной деплой |
| **Webhook** | GitHub → Settings → Webhooks + в задаче ☑ *GitHub hook trigger for GITScm polling* (или `triggers { githubPush() }`) | **основной способ**, срабатывает сразу. У нас настроен так |
| **Опрос репозитория (pollSCM)** | `triggers { pollSCM('H/5 * * * *') }` | Jenkins недоступен из интернета (за NAT). Задержка до 5 минут |
| **По расписанию (cron)** | `triggers { cron('H 3 * * *') }` | ночные сборки, регулярные проверки |
| **После другой задачи** | `triggers { upstream(upstreamProjects: 'build-lib', threshold: hudson.model.Result.SUCCESS) }` | цепочки задач |
| **Из другого пайплайна** | `build job: 'deploy', parameters: [...]` | вызвать задачу деплоя после сборки |
| **Через REST API** | `curl -X POST .../job/my-project/build` (см. 10.8) | скрипты, внешние системы |

### Формат расписания

Пять полей, как в cron: `минута час день_месяца месяц день_недели`.

- `H` — «хеш»: Jenkins выбирает конкретное значение сам, но всегда одно и то же для одной задачи. Это размазывает нагрузку, чтобы сто задач не стартовали ровно в 00:00.
- `H/5 * * * *` — примерно каждые 5 минут.
- `H 3 * * 1-5` — один раз между 3:00 и 3:59 по будням.

> ⚠️ Если указать `triggers { ... }` в Jenkinsfile, Jenkins зарегистрирует их **только после
> первой сборки** и при каждой сборке будет перезаписывать ими галочки в настройках задачи.
> Выбирайте одно: триггеры в Jenkinsfile или галочки в интерфейсе.

---

## 8. Credentials: хранение секретов

### 8.1. Типы

| Тип | Пример использования |
|---|---|
| **Username with password** | токен GitHub для git по HTTPS (наш `github-token`), логин в Docker Registry |
| **Secret text** | одиночный токен: Telegram-бот, API-ключ |
| **Secret file** | файл целиком: `kubeconfig`, `.env`, JSON-ключ сервисного аккаунта |
| **SSH Username with private key** | вход на сервер по SSH, deploy key для GitHub |
| **Certificate** | клиентский сертификат PKCS#12 |
| **GitHub App** | авторизация от имени GitHub App (для организаций) |

### 8.2. Области (Scope) и хранилища

- **Global** — доступны всем задачам и агентам. Наш вариант.
- **System** — доступны только самому Jenkins (например, для подключения агентов), но **не** задачам.
- **Credentials в папке (Folder)** — доступны только задачам в этой папке. Хороший способ разделить секреты между проектами.

### 8.3. Как использовать в пайплайне

**Через `environment` и `credentials()`:**
```groovy
environment {
    GH = credentials('github-token')   // для Username with password создаст GH_USR и GH_PSW
    TG_TOKEN = credentials('telegram-token')   // для Secret text — просто значение
}
```

**Через `withCredentials`** (секрет доступен только внутри блока):
```groovy
withCredentials([string(credentialsId: 'telegram-token', variable: 'TOKEN')]) {
    sh 'curl -s "https://api.telegram.org/bot${TOKEN}/getMe"'   // одинарные кавычки!
}

withCredentials([usernamePassword(credentialsId: 'github-token',
                                  usernameVariable: 'U', passwordVariable: 'P')]) {
    sh 'git ls-remote https://${U}:${P}@github.com/laconal/jenkinsTesting.git'
}

withCredentials([file(credentialsId: 'prod-env', variable: 'ENV_FILE')]) {
    sh 'cp "$ENV_FILE" .env'
}
```

**SSH-ключ через `sshagent`** (плагин SSH Agent):
```groovy
sshagent(credentials: ['deploy-ssh']) {
    sh 'ssh user@server "uptime"'
}
```

### 8.4. Маскировка

Jenkins заменяет значения секретов в логе на `****`. Но это защита от случайности, а не от
злого умысла: секрет можно вывести закодированным (`base64`) или по одному символу. Поэтому
**не давайте права на запуск сборок и изменение Jenkinsfile людям, которым не доверяете секреты**.

---

## 9. Плагины

Почти вся функциональность Jenkins — плагины. Управление: **Manage Jenkins → Plugins**:
- **Updates** — доступные обновления;
- **Available plugins** — поиск и установка;
- **Installed plugins** — список, отключение, удаление;
- **Advanced settings** — ручная загрузка `.hpi`, адрес update site.

### Полезные плагины

| Плагин | Зачем |
|---|---|
| Pipeline, Git, GitHub, Credentials Binding | основа, уже установлены |
| **GitHub Branch Source** | Multibranch и Organization Folder для GitHub, статусы у коммитов и PR |
| **GitLab** / **Bitbucket Branch Source** / **Gitea** | интеграция с другими Git-хостингами |
| **SSH Agent** | шаг `sshagent` для деплоя по SSH |
| **SSH Build Agents** | подключение агентов по SSH |
| **Docker Pipeline** | `agent { docker { ... } }`, сборка образов |
| **Kubernetes** | агенты в виде подов Kubernetes |
| **JUnit** | отчёты о тестах, графики |
| **Timestamper** | время в каждой строке лога |
| **Workspace Cleanup** | `cleanWs()` |
| **Email Extension** | гибкие письма о сборках (`emailext`) |
| **Matrix Authorization Strategy** | права по пользователям |
| **Role-based Authorization Strategy** | права по ролям |
| **Configuration as Code (JCasC)** | конфигурация Jenkins в YAML |
| **Job DSL** | задачи, описанные кодом |
| **Blue Ocean** | альтернативный интерфейс (больше не развивается, но работает) |
| **ThinBackup** | бэкап конфигурации по расписанию |

### Правила работы с плагинами

- Ставьте только то, что нужно: каждый плагин — это код, работающий с правами `jenkins`, и потенциальная уязвимость.
- Перед обновлением делайте бэкап `/var/lib/jenkins` (раздел 14).
- Плагины обновляйте вместе с Jenkins или сразу после: новые версии плагинов часто требуют свежий Jenkins.
- Предупреждения о безопасности видны в **Manage Jenkins** вверху страницы. Их не стоит игнорировать.

---

## 10. Интеграции

### 10.1. Git-хостинги

#### GitHub: три способа авторизации

| | Fine-grained токен (наш) | Deploy key | GitHub App |
|---|---|---|---|
| Протокол | HTTPS | SSH | HTTPS + API |
| Привязка | к личному аккаунту | к репозиторию | к организации или аккаунту, не к человеку |
| Срок | истекает | бессрочный | токены выдаются автоматически |
| Репозиториев | несколько | один ключ — один репозиторий | сколько угодно |
| Статусы ✅/❌ у коммитов и PR | да, если выдать права | **нет** | да |
| Лимиты API | как у пользователя | — | выше |
| Сложность | низкая | средняя | выше |

**Как перейти на deploy key:**

🟢 **[сервер, debian]** — создать ключ и прописать отпечаток GitHub для пользователя `jenkins`:
```bash
ssh-keygen -t ed25519 -C "jenkins-github" -f ~/github_deploy -N ""
sudo -u jenkins mkdir -p /var/lib/jenkins/.ssh
sudo -u jenkins sh -c 'ssh-keyscan github.com >> /var/lib/jenkins/.ssh/known_hosts'
sudo -u jenkins ssh-keygen -lf /var/lib/jenkins/.ssh/known_hosts
```
Отпечатки из последней команды сверьте с опубликованными в документации GitHub
(страница «GitHub's SSH key fingerprints»). Так вы убедитесь, что подключаетесь к настоящему GitHub.

🌐 **[браузер, GitHub]** Репозиторий → **Settings → Deploy keys → Add deploy key** → вставить
содержимое `~/github_deploy.pub`, **Allow write access** не отмечать.

🌐 **[браузер, Jenkins]**
- **Credentials → Add** → **SSH Username with private key**: Username `git`, Private Key → Enter directly → содержимое `~/github_deploy`, ID `github-deploy-key`.
- **Manage Jenkins → Security → Git Host Key Verification Configuration**: стратегия **Known hosts file** (использует файл, который мы заполнили выше).
- В задаче: Repository URL `git@github.com:laconal/jenkinsTesting.git`, Credentials `github-deploy-key`.

🟢 После этого удалите копию приватного ключа: `rm ~/github_deploy ~/github_deploy.pub`.

#### GitHub: статусы у коммитов и проверка pull request

Чтобы на GitHub рядом с коммитом и в pull request появлялись ✅/❌ от Jenkins:
1. Плагин **GitHub Branch Source**.
2. Задача типа **Multibranch Pipeline** (или Organization Folder), источник — **GitHub**.
3. Авторизация через **GitHub App** (рекомендуется) или токен с правами на commit statuses.

Jenkins будет сам собирать каждую ветку и каждый PR, а результат отправлять в GitHub. В
настройках ветки `main` на GitHub (Branch protection / Rulesets) можно потребовать, чтобы проверка
Jenkins была зелёной перед слиянием.

#### GitLab, Bitbucket, Gitea

Принцип тот же: плагин для хостинга, credentials (токен или SSH-ключ), webhook из хостинга в
Jenkins. Адреса webhook разные: для GitLab это `http://IP:8080/project/ИМЯ_ЗАДАЧИ`, для Generic
Webhook Trigger — свой формат. Точный адрес показывает сам плагин в настройках задачи.

### 10.2. Уведомления

**Telegram** — без плагинов, через `curl` и Bot API:

1. Создать бота у `@BotFather`, получить токен.
2. Написать боту, затем узнать свой `chat_id` через `https://api.telegram.org/bot<TOKEN>/getUpdates`.
3. В Jenkins добавить два credential типа **Secret text**: `telegram-token` и `telegram-chat`.

```groovy
post {
    failure {
        withCredentials([string(credentialsId: 'telegram-token', variable: 'TG_TOKEN'),
                         string(credentialsId: 'telegram-chat',  variable: 'TG_CHAT')]) {
            sh '''
                curl -s -X POST "https://api.telegram.org/bot${TG_TOKEN}/sendMessage" \
                  -d chat_id="${TG_CHAT}" \
                  -d text="❌ ${JOB_NAME} #${BUILD_NUMBER} упала: ${BUILD_URL}"
            '''
        }
    }
}
```
На сервере должен быть `curl`: `sudo apt install -y curl`.

**Email** — плагины Mailer (базовый) и **Email Extension**. SMTP настраивается в
**Manage Jenkins → System → Extended E-mail Notification**:
```groovy
post {
    failure {
        emailext to: 'team@example.com',
                 subject: "FAILED: ${env.JOB_NAME} #${env.BUILD_NUMBER}",
                 body: "Подробности: ${env.BUILD_URL}"
    }
}
```

**Slack / Microsoft Teams / Discord** — отдельные плагины (Slack Notification) или тот же `curl`
на incoming webhook.

### 10.3. Docker

**Сборка внутри контейнера.** Каждая сборка идёт в чистом окружении с нужной версией Python, и
на сервер ничего ставить не нужно.

```groovy
pipeline {
    agent {
        docker { image 'python:3.13-slim' }
    }
    stages {
        stage('Run') { steps { sh 'python main.py' } }
    }
}
```

Требования: плагин **Docker Pipeline**, Docker на сервере, пользователь `jenkins` в группе `docker`:
```bash
sudo usermod -aG docker jenkins && sudo systemctl restart jenkins
```

> ⚠️ Группа `docker` фактически равна root: из контейнера можно смонтировать любую папку хоста.
> Добавляя `jenkins` в эту группу, вы даёте сборкам полный доступ к серверу. Для чужих
> репозиториев лучше выполнять сборки на отдельном агенте.

**Сборка и публикация образа:**
```groovy
stage('Image') {
    steps {
        script {
            def img = docker.build("myuser/jenkins-testing:${env.BUILD_NUMBER}")
            docker.withRegistry('https://index.docker.io/v1/', 'dockerhub-creds') {
                img.push()
                img.push('latest')
            }
        }
    }
}
```

### 10.4. Kubernetes

Плагин **Kubernetes** создаёт агента в виде пода на каждую сборку и удаляет его после
завершения. Это стандарт для больших установок: агенты не простаивают и всегда чистые.

### 10.5. Тесты и качество кода

```groovy
stage('Test') {
    steps {
        sh 'python3 -m pytest --junitxml=reports/junit.xml --cov --cov-report=xml'
    }
    post {
        always {
            junit 'reports/junit.xml'            // таблица тестов и график в интерфейсе
        }
    }
}
```
- Упавшие тесты помечают сборку как **UNSTABLE** (жёлтую), а не FAILURE.
- **Coverage** (плагин Coverage) — покрытие кода.
- **Warnings Next Generation** — отчёты линтеров (ruff, pylint, mypy) в интерфейсе.
- **SonarQube Scanner** — интеграция с SonarQube.

### 10.6. Артефакты

Артефакты — файлы, которые нужно сохранить после сборки (пакеты, отчёты, бинарники).

```groovy
post {
    success {
        archiveArtifacts artifacts: 'dist/*.whl', fingerprint: true
    }
}
```
Файлы появятся на странице сборки, и их можно скачать. Для отката удобно хранить артефакт каждой
сборки и при необходимости выкладывать артефакт предыдущей успешной (плагин **Copy Artifact**).

### 10.7. Деплой по SSH

```groovy
stage('Deploy') {
    steps {
        sshagent(credentials: ['deploy-ssh']) {
            sh '''
                scp main.py deploy@203.0.113.10:/opt/app/main.py
                ssh deploy@203.0.113.10 "python3 /opt/app/main.py"
            '''
        }
    }
}
```
Нужно: плагин SSH Agent, на целевом сервере отдельный пользователь без sudo, его публичный ключ
в `authorized_keys`, отпечаток сервера в `/var/lib/jenkins/.ssh/known_hosts`
(`sudo -u jenkins ssh-keyscan IP >> ...`, отпечаток сверить вручную).

### 10.8. REST API и CLI

**API-токен пользователя:** аватар справа вверху → ваше имя → **Security** → **API Token** →
**Add new Token**. Используйте токен вместо пароля во всех скриптах.

```bash
# Запустить сборку
curl -X POST -u ЛОГИН:API_TOKEN http://IP_СЕРВЕРА:8080/job/my-project/build

# Запустить с параметрами
curl -X POST -u ЛОГИН:API_TOKEN \
  "http://IP_СЕРВЕРА:8080/job/my-project/buildWithParameters?ENV=staging"

# Статус последней сборки (JSON)
curl -s -u ЛОГИН:API_TOKEN \
  http://IP_СЕРВЕРА:8080/job/my-project/lastBuild/api/json | python3 -m json.tool

# Лог последней сборки
curl -s -u ЛОГИН:API_TOKEN \
  http://IP_СЕРВЕРА:8080/job/my-project/lastBuild/consoleText
```
К любой странице Jenkins можно добавить `/api/json`, и получите её данные в JSON.

**CLI:**
```bash
wget http://IP_СЕРВЕРА:8080/jnlpJars/jenkins-cli.jar
java -jar jenkins-cli.jar -s http://IP_СЕРВЕРА:8080/ -auth ЛОГИН:API_TOKEN help
java -jar jenkins-cli.jar -s http://IP_СЕРВЕРА:8080/ -auth ЛОГИН:API_TOKEN list-jobs
java -jar jenkins-cli.jar -s http://IP_СЕРВЕРА:8080/ -auth ЛОГИН:API_TOKEN build my-project -f -v
java -jar jenkins-cli.jar -s http://IP_СЕРВЕРА:8080/ -auth ЛОГИН:API_TOKEN safe-restart
```

### 10.9. Конфигурация как код

- **Configuration as Code (JCasC)** — вся конфигурация Jenkins (безопасность, credentials, агенты, настройки плагинов) в файле `jenkins.yaml`. Новый Jenkins поднимается с нуля за минуты, и изменения видны в git. Путь к файлу задаётся переменной окружения `CASC_JENKINS_CONFIG`.
- **Job DSL** — задачи описываются Groovy-скриптом вместо кликов в интерфейсе.
- В связке с Docker-образом `jenkins/jenkins` это даёт полностью воспроизводимый Jenkins.

---

## 11. Пользователи, пароли и права доступа

### 11.1. Сменить свой пароль

🌐 **[браузер, Jenkins]** Аватар справа вверху → ваше имя → **Security** (в некоторых версиях
**Account** или **Configure**) → блок **Password** → новый пароль дважды → **Save**.

### 11.2. Создать пользователя

**Manage Jenkins → Users → Create User**: логин, пароль, полное имя, email.

По умолчанию после мастера настройки стоит стратегия *Logged-in users can do anything*: **любой**
вошедший пользователь — полный администратор. Прежде чем добавлять других людей, настройте права
(11.3).

### 11.3. Настройка безопасности

**Manage Jenkins → Security**:

**Security Realm (кто может войти):**
| Вариант | Что это |
|---|---|
| **Jenkins' own user database** | пользователи хранятся в самом Jenkins. Наш вариант |
| ☐ *Allow users to sign up* | **держите выключенным**, иначе кто угодно сможет зарегистрироваться |
| LDAP / Active Directory | корпоративные учётные записи |
| GitHub / GitLab OAuth, OpenID Connect, SAML | вход через внешний сервис (отдельные плагины) |

**Authorization (что может пользователь):**
| Вариант | Когда |
|---|---|
| **Logged-in users can do anything** | один администратор. Текущая настройка. ☐ *Allow anonymous read access* держите выключенным |
| **Matrix-based security** | таблица «пользователь × право». Подходит для нескольких человек |
| **Project-based Matrix Authorization** | то же, плюс права на уровне отдельной задачи |
| **Role-Based Strategy** (плагин) | роли (admin, developer, viewer) и назначение их пользователям |

Пример матрицы для небольшой команды:

| Пользователь | Overall/Administer | Overall/Read | Job/Build | Job/Read | Job/Configure |
|---|---|---|---|---|---|
| вы | ✅ | ✅ | ✅ | ✅ | ✅ |
| разработчик | | ✅ | ✅ | ✅ | |
| Anonymous | | | | | |

⚠️ При переключении на Matrix **сначала добавьте себя с Administer**, а потом сохраняйте. Иначе
вы заблокируете себя. Как восстановить доступ — см. 11.5.

### 11.4. Другие важные настройки безопасности

- **CSRF Protection** — включена по умолчанию, не отключайте.
- **Agent → Controller Security** — не отключайте.
- **Markup Formatter**: оставьте *Plain text*, чтобы в описаниях не выполнялся HTML и JavaScript.
- **Script Console** (`Manage Jenkins → Script Console`) выполняет любой Groovy-код с правами `jenkins`. Доступ к ней есть только у администраторов, поэтому пароль администратора — фактически пароль от сервера в пределах прав `jenkins`.
- **API-токены** вместо паролей для скриптов (10.8). Токен можно отозвать, не меняя пароль.

### 11.5. Если забыли пароль администратора

Способ через init-скрипт: безопасность при этом не отключается.

🟢 **[сервер, debian]**

1. Узнайте ID пользователя (имя папки до `_`):
   ```bash
   sudo ls /var/lib/jenkins/users/
   # например: maximillian_1234567890123456789
   ```
2. Создайте скрипт, который выполнится при старте Jenkins:
   ```bash
   sudo mkdir -p /var/lib/jenkins/init.groovy.d
   sudo nano /var/lib/jenkins/init.groovy.d/reset-password.groovy
   ```
   Содержимое (подставьте свои значения):
   ```groovy
   import hudson.model.User
   import hudson.security.HudsonPrivateSecurityRealm

   def user = User.getById('ID_ПОЛЬЗОВАТЕЛЯ', false)
   user.addProperty(HudsonPrivateSecurityRealm.Details.fromPlainPassword('НОВЫЙ_ПАРОЛЬ'))
   user.save()
   ```
3. Перезапустите Jenkins и **сразу удалите скрипт**: в нём пароль открытым текстом, и он сработает при каждом запуске.
   ```bash
   sudo chown -R jenkins:jenkins /var/lib/jenkins/init.groovy.d
   sudo systemctl restart jenkins
   sudo rm /var/lib/jenkins/init.groovy.d/reset-password.groovy
   ```
4. Войдите с новым паролем и смените его ещё раз через интерфейс (11.1).

**Если заблокировали себя настройками прав** (Matrix без Administer), можно временно отключить
безопасность. Пока она отключена, **Jenkins открыт всем**, поэтому сначала закройте порт:
```bash
sudo ufw delete allow 8080/tcp          # закрыть доступ извне (работайте через SSH-туннель, 12.2)
sudo systemctl stop jenkins
sudo cp /var/lib/jenkins/config.xml /var/lib/jenkins/config.xml.bak
sudo sed -i 's#<useSecurity>true</useSecurity>#<useSecurity>false</useSecurity>#' /var/lib/jenkins/config.xml
sudo systemctl start jenkins
```
Затем через туннель: **Manage Jenkins → Security** → заново выбрать *Jenkins' own user database*
и корректную авторизацию → **Save**. Проверьте вход и снова откройте порт:
`sudo ufw allow 8080/tcp`.

---

## 12. Сетевой доступ: порт, SSH-туннель, HTTPS

Сейчас Jenkins слушает `*:8080` по HTTP и доступен из интернета. Ниже три способа сделать
доступ безопаснее, от простого к полноценному.

### 12.1. Сменить порт или адрес прослушивания

Настройки сервиса меняются через **override** systemd, а не правкой файла пакета, иначе
обновление Jenkins их затрёт.

🟢 **[сервер, debian]**
```bash
sudo systemctl edit jenkins
```
Откроется редактор. Между комментариями впишите:
```ini
[Service]
Environment="JENKINS_PORT=8080"
Environment="JENKINS_LISTEN_ADDRESS=127.0.0.1"
```
- `JENKINS_LISTEN_ADDRESS=127.0.0.1` — Jenkins будет доступен **только с самого сервера** (через туннель или nginx).
- `JENKINS_PORT` — порт. Если меняете, не забудьте про `ufw`.

```bash
sudo systemctl restart jenkins
sudo ss -tlnp | grep java      # должно быть 127.0.0.1:8080, а не *:8080
```
Override хранится в `/etc/systemd/system/jenkins.service.d/override.conf`.

### 12.2. SSH-туннель: доступ к интерфейсу без открытого порта

#### Идея

```
Ваш компьютер                       Сервер
───────────────                     ──────
браузер → localhost:8080 ══SSH══►  127.0.0.1:8080 (Jenkins)
                         (порт 22, зашифровано)
```
SSH умеет пробрасывать порты: всё, что вы отправляете на `localhost:8080` у себя, по
зашифрованному SSH-соединению попадает на `127.0.0.1:8080` на сервере. Снаружи порт 8080 можно
полностью закрыть, а доступ к интерфейсу будет только у тех, у кого есть SSH-доступ к серверу.

#### Настройка

1. 🟢 **[сервер, debian]** Привязать Jenkins к `127.0.0.1` (12.1) и закрыть порт:
   ```bash
   sudo ufw delete allow 8080/tcp
   sudo ufw status
   ```

2. 💻 **[локально]** Открыть туннель:
   ```bash
   ssh -N -L 8080:127.0.0.1:8080 debian@IP_СЕРВЕРА
   ```
   | Часть | Значение |
   |---|---|
   | `-L 8080:127.0.0.1:8080` | **L**ocal forward: локальный порт `8080` → адрес `127.0.0.1:8080` **с точки зрения сервера** |
   | `-N` | не открывать командную строку, только держать туннель |
   | `debian@IP_СЕРВЕРА` | обычный SSH-вход по ключу |

   Терминал «зависнет»: так и должно быть, туннель работает, пока команда запущена. Закрыть — `Ctrl+C`.

3. 💻 Открыть в браузере `http://localhost:8080`.

Если локальный порт 8080 занят, используйте другой: `-L 9090:127.0.0.1:8080` → `http://localhost:9090`.

#### Постоянная настройка в `~/.ssh/config`

💻 **[локально]** Файл `~/.ssh/config` (в Windows: `C:\Users\ИМЯ\.ssh\config`):
```
Host jenkins
    HostName IP_СЕРВЕРА
    User debian
    IdentityFile ~/.ssh/id_ed25519
    LocalForward 8080 127.0.0.1:8080
    ServerAliveInterval 30
    ExitOnForwardFailure yes
```
Теперь туннель открывается одной командой: `ssh -N jenkins`.
- `ServerAliveInterval 30` — не даёт соединению оборваться при простое.
- `ExitOnForwardFailure yes` — если порт занят, SSH сразу сообщит об ошибке, а не тихо подключится без туннеля.

Чтобы туннель сам переподключался при обрыве, используйте `autossh` (Linux/macOS):
`autossh -M 0 -N jenkins`.

#### Как быть с webhook от GitHub

После закрытия 8080 GitHub не сможет достучаться до Jenkins. Варианты:

**А. Опрос вместо webhook (самое простое).** В задаче снять галочку *GitHub hook trigger* и
добавить в Jenkinsfile:
```groovy
triggers { pollSCM('H/2 * * * *') }
```
Webhook на GitHub удалить. Минус — задержка до 2 минут.

**Б. Открыть наружу только адрес webhook через nginx.** Интерфейс доступен только через туннель,
а снаружи открыт единственный путь `/github-webhook/`:

🟢 **[сервер, debian]**
```bash
sudo apt install -y nginx
sudo nano /etc/nginx/sites-available/jenkins-webhook
```
```nginx
server {
    listen 80;
    server_name _;

    # наружу открыт только адрес webhook
    location = /github-webhook/ {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host              $host;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # всё остальное — 404
    location / {
        return 404;
    }
}
```
```bash
sudo ln -s /etc/nginx/sites-available/jenkins-webhook /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
sudo ufw allow 80/tcp
```
На GitHub поменять Payload URL на `http://IP_СЕРВЕРА/github-webhook/` (без `:8080`).

Дополнительно можно включить **Secret** у webhook: GitHub будет подписывать запросы, а Jenkins
проверять подпись. Секрет задаётся в **Manage Jenkins → System → GitHub → Advanced → Shared secrets**
(credential типа Secret text) и в том же поле **Secret** на GitHub.

#### Обратный туннель (для справки)

Если Jenkins стоит **дома или за NAT**, а есть внешний сервер с публичным IP, можно пробросить
порт в обратную сторону:
```bash
ssh -N -R 8080:127.0.0.1:8080 user@ПУБЛИЧНЫЙ_СЕРВЕР
```
Тогда порт 8080 на публичном сервере ведёт к вашему Jenkins. Чтобы порт был доступен извне, а не
только на `127.0.0.1` публичного сервера, там нужен `GatewayPorts yes` в настройках sshd или nginx
перед ним.

#### Jenkins URL при работе через туннель

**Manage Jenkins → System → Jenkins URL** используется в ссылках (письма, уведомления, `BUILD_URL`).
При работе только через туннель можно поставить `http://localhost:8080/`. Если Jenkins покажет
предупреждение *«reverse proxy set up is broken»*, проверьте, что адрес в браузере совпадает с
Jenkins URL.

### 12.3. HTTPS через nginx и Let's Encrypt

Полноценный вариант, если нужен доступ к интерфейсу из интернета. Нужен **домен**, указывающий на
IP сервера (A-запись), например `jenkins.example.com`.

🟢 **[сервер, debian]**

1. Привязать Jenkins к `127.0.0.1` (12.1).
2. Установить nginx и certbot:
   ```bash
   sudo apt install -y nginx certbot python3-certbot-nginx
   sudo nano /etc/nginx/sites-available/jenkins
   ```
   ```nginx
   server {
       listen 80;
       server_name jenkins.example.com;

       location / {
           proxy_pass         http://127.0.0.1:8080;
           proxy_http_version 1.1;
           proxy_set_header   Host              $host;
           proxy_set_header   X-Real-IP         $remote_addr;
           proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
           proxy_set_header   X-Forwarded-Proto $scheme;
           proxy_set_header   X-Forwarded-Port  $server_port;
           proxy_read_timeout 90s;
           proxy_buffering    off;              # лог сборки обновляется без задержки
           client_max_body_size 100m;           # загрузка файлов и плагинов
       }
   }
   ```
3. Включить сайт и открыть порты:
   ```bash
   sudo ln -s /etc/nginx/sites-available/jenkins /etc/nginx/sites-enabled/
   sudo rm -f /etc/nginx/sites-enabled/default
   sudo nginx -t && sudo systemctl reload nginx
   sudo ufw allow 'Nginx Full'          # 80 и 443
   sudo ufw delete allow 8080/tcp       # прямой доступ к Jenkins больше не нужен
   ```
4. Получить сертификат. Certbot сам допишет HTTPS в конфиг nginx и настроит редирект с HTTP:
   ```bash
   sudo certbot --nginx -d jenkins.example.com
   sudo certbot renew --dry-run         # проверить автопродление
   ```
5. 🌐 **Manage Jenkins → System → Jenkins URL** → `https://jenkins.example.com/`.
6. 🌐 GitHub → webhook → Payload URL `https://jenkins.example.com/github-webhook/`, **SSL verification: Enable**.

### 12.4. Ограничение доступа по IP

Можно разрешить порт только с определённых адресов:
```bash
sudo ufw allow from ВАШ_IP to any port 8080 proto tcp
```
Адреса, с которых GitHub отправляет webhook, публикуются в `https://api.github.com/meta` (поле
`hooks`). Они меняются, поэтому список нужно периодически обновлять. Вариант с туннелем и nginx
(12.2-Б) проще в поддержке.

### Сравнение вариантов

| Вариант | Интерфейс | Webhook | Шифрование | Сложность |
|---|---|---|---|---|
| Как сейчас (`*:8080`) | из интернета | работает | ❌ | — |
| Туннель + pollSCM | только через SSH | не нужен | ✅ SSH | низкая |
| Туннель + nginx только для webhook | только через SSH | работает | ✅ SSH для интерфейса | средняя |
| nginx + HTTPS | из интернета | работает | ✅ TLS | средняя, нужен домен |

---

## 13. Агенты: подключение дополнительных машин по SSH

Зачем: разгрузить controller, собирать под разные ОС, изолировать недоверенные сборки.

### На машине-агенте

🟢 **[агент, admin-пользователь]**
```bash
sudo apt install -y openjdk-21-jre-headless git
sudo adduser --disabled-password --comment "" jenkins-agent
```
Java на агенте нужна той же основной версии, что и на controller.

### Ключ для подключения

Создайте пару ключей. Публичный ключ положите в `/home/jenkins-agent/.ssh/authorized_keys`
(права `700` на `.ssh`, `600` на файл, владелец `jenkins-agent`). Приватный ключ добавьте в Jenkins
как credential **SSH Username with private key** (Username `jenkins-agent`).

### В Jenkins

🌐 **Manage Jenkins → Nodes → New Node** → имя `agent-1` → **Permanent Agent**:

| Поле | Значение |
|---|---|
| Number of executors | 2 (по числу ядер / параллельных сборок) |
| Remote root directory | `/home/jenkins-agent/jenkins` |
| Labels | `linux python` |
| Usage | *Only build jobs with label expressions matching this node* |
| Launch method | **Launch agents via SSH** (плагин SSH Build Agents) |
| Host | IP агента |
| Credentials | ключ из предыдущего шага |
| Host Key Verification Strategy | **Known hosts file** (отпечаток агента добавить в `/var/lib/jenkins/.ssh/known_hosts`) или *Manually trusted key* |

После сохранения в логе агента должно быть `Agent successfully connected and online`.

### В Jenkinsfile

```groovy
pipeline {
    agent { label 'linux && python' }
    ...
}
```

---

## 14. Обслуживание: бэкап, обновления, логи, диск

### 14.1. Бэкап

Всё важное лежит в `/var/lib/jenkins`. Самое ценное:
- `config.xml`, `jobs/*/config.xml` — настройки;
- `credentials.xml` **и** `secrets/` — credentials и ключи их расшифровки. **Без `secrets/` бэкап credentials бесполезен**;
- `users/`, `nodes/`, `plugins/*.jpi`.

`workspace/` бэкапить не нужно, он восстанавливается при сборке.

🟢 **[сервер, debian]**
```bash
sudo tar --exclude='workspace' --exclude='caches' --exclude='*.log' \
  -czf /root/jenkins-backup-$(date +%F).tar.gz -C /var/lib jenkins
```
⚠️ В архиве ключи расшифровки credentials. Храните его в безопасном месте и не кладите в git.

Восстановление: поставить ту же версию Jenkins, остановить сервис, распаковать в `/var/lib`,
выполнить `sudo chown -R jenkins:jenkins /var/lib/jenkins` и запустить сервис.

Для бэкапа по расписанию из интерфейса есть плагин **ThinBackup**.

### 14.2. Обновления

```bash
sudo apt update
apt list --upgradable 2>/dev/null | grep jenkins
sudo apt install --only-upgrade jenkins
```
Порядок: бэкап → обновить Jenkins → обновить плагины (**Manage Jenkins → Plugins → Updates**) →
перезапуск. Перед переходом на новую LTS-линию прочитайте **LTS Upgrade Guide** на jenkins.io:
там описаны несовместимые изменения (например, смена требуемой версии Java).

Мягкий перезапуск, при котором Jenkins дождётся окончания текущих сборок:
`http://IP_СЕРВЕРА:8080/safeRestart`.

### 14.3. Логи

| Что | Где |
|---|---|
| Лог сервиса Jenkins | `sudo journalctl -u jenkins -f` |
| Лог конкретной сборки | интерфейс → сборка → **Console Output**, или `/var/lib/jenkins/jobs/ИМЯ/builds/N/log` |
| Системный лог в интерфейсе | **Manage Jenkins → System Log** |
| Лог подключения агента | **Manage Jenkins → Nodes → агент → Log** |

### 14.4. Диск

Сборки, логи и workspace со временем занимают место.
```bash
sudo du -sh /var/lib/jenkins/*  | sort -h
```
- В Jenkinsfile: `options { buildDiscarder(logRotator(numToKeepStr: '30', artifactNumToKeepStr: '5')) }`.
- В конце пайплайна: `post { cleanup { cleanWs() } }`.
- Мониторинг места: **Manage Jenkins → Nodes**, колонки *Free Disk Space* и *Free Temp Space*. Когда места мало, Jenkins сам переводит node в offline.

### 14.5. Память

Jenkins — Java-приложение, у вас он занимает около 650 МБ. Если памяти мало, можно ограничить кучу Java:
```bash
sudo systemctl edit jenkins
```
```ini
[Service]
Environment="JAVA_OPTS=-Djava.awt.headless=true -Xmx1g"
```
```bash
sudo systemctl restart jenkins
```

---

## 15. Чек-лист безопасности

- [ ] Вход под root по SSH запрещён, вход по паролю отключён
- [ ] `sudo` у администратора спрашивает пароль (нет `NOPASSWD`)
- [ ] У пользователя `jenkins` нет sudo и он не в группе `docker` (или вы сознательно это разрешили)
- [ ] Включён `ufw`, открыты только нужные порты
- [ ] Доступ к интерфейсу по HTTPS или через SSH-туннель, а не по открытому HTTP
- [ ] *Allow users to sign up* выключено, анонимного доступа нет
- [ ] Права настроены (Matrix или Role-based), если пользователей больше одного
- [ ] Надёжный пароль администратора, в скриптах — API-токены
- [ ] Credentials с минимальными правами (read-only токен, deploy key без write)
- [ ] Секреты в `sh` только в одинарных кавычках
- [ ] Jenkins и плагины регулярно обновляются, предупреждения безопасности не игнорируются
- [ ] Есть свежий бэкап `/var/lib/jenkins`, включая `secrets/`
- [ ] Недоверенный код (чужие PR) не собирается на controller

---

## 16. Шпаргалка команд

```bash
# --- Сервис ---
sudo systemctl status jenkins --no-pager
sudo systemctl restart jenkins
sudo journalctl -u jenkins -f
sudo systemctl edit jenkins                 # порт, адрес, JAVA_OPTS
sudo ss -tlnp | grep java                   # где слушает Jenkins

# --- Данные ---
sudo ls /var/lib/jenkins/jobs/
sudo cat /var/lib/jenkins/jobs/my-project/builds/lastSuccessfulBuild/log
sudo du -sh /var/lib/jenkins/*

# --- Обновление ---
sudo apt update && sudo apt install --only-upgrade jenkins

# --- Бэкап ---
sudo tar --exclude='workspace' -czf /root/jenkins-$(date +%F).tar.gz -C /var/lib jenkins

# --- Выполнить команду от имени jenkins (отладка окружения сборки) ---
sudo -u jenkins bash -c 'cd /var/lib/jenkins/workspace/my-project && python3 main.py'

# --- Файрвол ---
sudo ufw status verbose
sudo ufw allow 8080/tcp
sudo ufw delete allow 8080/tcp

# --- SSH-туннель (локально) ---
ssh -N -L 8080:127.0.0.1:8080 debian@IP_СЕРВЕРА

# --- REST API (локально) ---
curl -X POST -u ЛОГИН:API_TOKEN http://IP_СЕРВЕРА:8080/job/my-project/build
curl -s -u ЛОГИН:API_TOKEN http://IP_СЕРВЕРА:8080/job/my-project/lastBuild/api/json
```

| Адрес в браузере | Что открывает |
|---|---|
| `/manage` | Manage Jenkins |
| `/manage/configureSecurity` | настройки безопасности |
| `/manage/credentials` | credentials |
| `/manage/pluginManager` | плагины |
| `/script` | Script Console |
| `/safeRestart` | мягкий перезапуск |
| `/env-vars.html` | список переменных окружения для сборок |
| `/job/ИМЯ/pipeline-syntax` | генератор фрагментов Jenkinsfile |
| `/github-webhook/` | адрес для webhook GitHub |
