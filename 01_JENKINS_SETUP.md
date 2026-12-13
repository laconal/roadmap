# Настройка Jenkins на Debian 13: что было сделано

Этот документ описывает по шагам, как на сервере Debian 13 был установлен и настроен Jenkins для
автоматической сборки приватного репозитория GitHub `laconal/jenkinsTesting`. Для каждого шага
сказано, **что** делаем, **зачем** и **от чьего имени** выполняются команды.

---

## Содержание

- [Итоговая схема](#итоговая-схема)
- [Исходные данные](#исходные-данные)
- [Обозначения: кто выполняет команды](#обозначения-кто-выполняет-команды)
- [Шаг 1. Пользователь-администратор](#шаг-1-пользователь-администратор)
- [Шаг 2. Java](#шаг-2-java)
- [Шаг 3. Установка Jenkins](#шаг-3-установка-jenkins)
- [Шаг 4. Первичная настройка и файрвол](#шаг-4-первичная-настройка-и-файрвол)
- [Шаг 5. Подключение приватного репозитория GitHub](#шаг-5-подключение-приватного-репозитория-github)
- [Шаг 6. Jenkinsfile и первый пайплайн](#шаг-6-jenkinsfile-и-первый-пайплайн)
- [Шаг 7. Автозапуск сборки по git push (webhook)](#шаг-7-автозапуск-сборки-по-git-push-webhook)
- [Пользователи в системе и их роли](#пользователи-в-системе-и-их-роли)
- [Проверка безопасности](#проверка-безопасности)
- [Ошибки, которые встретились по ходу](#ошибки-которые-встретились-по-ходу)
- [Частые проблемы](#частые-проблемы)
- [Обслуживание](#обслуживание)
- [Что можно сделать дальше](#что-можно-сделать-дальше)

---

## Итоговая схема

```
 Разработчик                GitHub                         Сервер Debian 13
 ───────────                ──────                         ─────────────────
 git push  ──────────►  laconal/jenkinsTesting
                              │
                              │ webhook (HTTP POST)
                              ▼
                     http://IP_СЕРВЕРА:8080/github-webhook/
                                                   │
                                                   ▼
                                        Jenkins (пользователь jenkins)
                                          │
                                          ├─ git clone по HTTPS + токен
                                          ├─ stage Check: python3 -m py_compile main.py
                                          └─ stage Run:   python3 main.py
```

После каждого `git push` в ветку, указанную в задаче, Jenkins сам скачивает код, проверяет
синтаксис `main.py` и запускает его. Результат видно в веб-интерфейсе Jenkins.

---

## Исходные данные

| Что | Значение |
|---|---|
| Сервер | Debian 13 (trixie), 13.7 |
| Репозиторий | GitHub, приватный: `https://github.com/laconal/jenkinsTesting` |
| Содержимое | один файл `main.py` |
| Jenkins | LTS, версия 2.580.2 на момент установки |
| Java | OpenJDK 21 из репозиториев Debian |

`main.py`:

```python
def main():
    return 0
if __name__ == "__main__":
    print(main())
```

Во всех командах ниже `IP_СЕРВЕРА` нужно заменить на реальный IP или домен сервера.

---

## Обозначения: кто выполняет команды

Важно понимать, **где** и **от чьего имени** выполняется каждая команда:

| Метка | Где | От чьего имени |
|---|---|---|
| 💻 **[локально]** | терминал на вашем компьютере | ваш локальный пользователь |
| 🔴 **[сервер, root]** | на сервере | `root`, использовалось только в самом начале |
| 🟢 **[сервер, debian]** | на сервере | пользователь `debian`, админские команды через `sudo` |
| 🌐 **[браузер, Jenkins]** | веб-интерфейс `http://IP_СЕРВЕРА:8080` | администратор Jenkins |
| 🌐 **[браузер, GitHub]** | github.com | ваш аккаунт GitHub |

**Про `sudo`.** Если команда начинается с `sudo`, она выполняется с правами root, но запускаете её
вы, обычный пользователь. Перед этим `sudo` спрашивает **пароль текущего пользователя** (`debian`),
а не пароль root.

---

## Шаг 1. Пользователь-администратор

### Зачем

Постоянно работать под `root` опасно: любая опечатка выполняется с полными правами, и если root
открыт для входа по SSH, его постоянно перебирают боты. Поэтому администрируем сервер под
обычным пользователем с правом на `sudo`.

На сервере уже был пользователь `debian` (UID 1000), и мы использовали его, а не создавали нового.

> Важно не путать трёх пользователей:
> - `debian` — **вы**, администратор сервера;
> - `jenkins` — системный пользователь, под которым работает Jenkins. Его создал пакет Jenkins на шаге 3;
> - `root` — суперпользователь, под ним мы больше не работаем.

### 1.1. Права sudo для `debian`

🔴 **[сервер, root]**

```bash
apt update && apt upgrade -y
apt install -y sudo           # в минимальном Debian sudo может не быть
usermod -aG sudo debian       # добавить debian в группу sudo
groups debian                 # в выводе должно быть слово "sudo"
```

- `usermod -aG` добавляет пользователя в группу. Флаг `-a` (append) обязателен: без него
  пользователь будет **удалён из всех остальных групп**.
- Группа `sudo` в Debian по умолчанию даёт право выполнять любые команды через `sudo`.

Если пароль `debian` неизвестен, задайте новый (он понадобится для `sudo`):

```bash
passwd debian
```

### 1.2. Вход по SSH-ключу

Ключ безопаснее пароля: его нельзя подобрать перебором.

**Если вход под root уже был по ключу** (типично для VPS), достаточно скопировать ключи root:

🔴 **[сервер, root]**
```bash
rsync --archive --chown=debian:debian ~/.ssh /home/debian
```

**Если вход под root был по паролю**, отправьте свой публичный ключ с компьютера:

💻 **[локально]**
```bash
ls ~/.ssh/id_ed25519.pub            # есть ли ключ
ssh-keygen -t ed25519               # создать, если нет (на вопросы можно отвечать Enter)
ssh-copy-id debian@IP_СЕРВЕРА       # Linux/macOS
```

В Windows (PowerShell) команды `ssh-copy-id` нет, поэтому:

```powershell
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh debian@IP_СЕРВЕРА "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

### 1.3. Проверка

⚠️ Сессию root при этом **не закрывайте**. Проверку делайте в новом окне терминала.

💻 **[локально]**
```bash
ssh debian@IP_СЕРВЕРА
```

🟢 **[сервер, debian]**
```bash
sudo whoami       # должно вывести: root
```

### 1.4. Запрет входа под root и по паролю (усиление SSH)

Делайте это **только после того, как проверка 1.3 прошла**, иначе можно потерять доступ к серверу.

🟢 **[сервер, debian]**
```bash
sudo nano /etc/ssh/sshd_config.d/00-hardening.conf
```

Содержимое файла:
```
PermitRootLogin no
PasswordAuthentication no
```

Почему файл называется `00-...`: SSH читает файлы из `sshd_config.d/` по алфавиту и применяет
**первое** встреченное значение каждой настройки. В облачных образах бывает файл
`50-cloud-init.conf` с `PasswordAuthentication yes`, и с префиксом `00-` наша настройка
применится раньше него.

```bash
sudo sshd -t && sudo systemctl restart ssh        # проверить конфиг и перезапустить
sudo sshd -T | grep -E 'permitrootlogin|passwordauthentication'
# ожидается:
# permitrootlogin no
# passwordauthentication no
```

Затем ещё раз проверьте вход `ssh debian@IP_СЕРВЕРА` в **новом** окне.

> Если по ходу вы создали лишнего пользователя (например, `devops`), удалите его:
> `sudo deluser --remove-home devops`

---

## Шаг 2. Java

### Зачем

Jenkins написан на Java и без неё не запускается. Важна версия: начиная с LTS 2.555.1
(апрель 2026) Jenkins поддерживает **только Java 21 или Java 25**. С неподдерживаемой версией
Jenkins просто не стартует.

### Команды

С этого шага все команды выполняются под `debian`.

🟢 **[сервер, debian]**

Узнать версию Debian:
```bash
cat /etc/os-release | grep VERSION
# VERSION="13 (trixie)"
```

В Debian 13 Java 21 есть в стандартных репозиториях. В Debian 12 её там нет, только Java 17,
которая уже не подходит.

```bash
apt-cache policy openjdk-21-jre-headless   # Candidate: должна быть версия, а не (none)
sudo apt update
sudo apt install -y fontconfig openjdk-21-jre-headless
java -version                              # openjdk version "21...."
```

- `headless` — сборка без графических библиотек; на сервере они не нужны.
- `fontconfig` нужен Jenkins для отрисовки шрифтов и графиков в веб-интерфейсе.

---

## Шаг 3. Установка Jenkins

### Зачем подключать отдельный репозиторий

В стандартных репозиториях Debian Jenkins нет. Ставим его из официального репозитория
`pkg.jenkins.io`. Тогда обновлять Jenkins можно обычным `apt upgrade`.

Есть две линии релизов:
- **LTS (Long-Term Support)** — стабильная версия, её выбирают раз в 12 недель. Репозиторий `debian-stable`. **Её мы и поставили.**
- **Weekly** — новая версия каждую неделю. Репозиторий `debian`, без `-stable`.

### 3.1. Ключ подписи репозитория

Ключ нужен, чтобы `apt` мог проверить, что пакеты действительно выпустил проект Jenkins, а не
подменил кто-то по пути.

🟢 **[сервер, debian]**
```bash
sudo apt install -y wget
sudo mkdir -p /etc/apt/keyrings
sudo wget -O /etc/apt/keyrings/jenkins-keyring.asc \
  https://pkg.jenkins.io/debian-stable/jenkins.io-2026.key
head -1 /etc/apt/keyrings/jenkins-keyring.asc
# -----BEGIN PGP PUBLIC KEY BLOCK-----
```

> ⚠️ Проект Jenkins периодически меняет ключ подписи (`jenkins.io-2023.key` → `jenkins.io-2026.key`).
> Если `apt update` выдаёт `NO_PUBKEY`, возьмите актуальную команду на
> <https://www.jenkins.io/doc/book/installing/linux/>.

### 3.2. Подключение репозитория

```bash
echo "deb [signed-by=/etc/apt/keyrings/jenkins-keyring.asc] https://pkg.jenkins.io/debian-stable binary/" \
  | sudo tee /etc/apt/sources.list.d/jenkins.list > /dev/null
```

Команда создаёт файл `/etc/apt/sources.list.d/jenkins.list` и говорит `apt`: «бери пакеты отсюда
и проверяй их этим ключом». `signed-by=` указывает путь к ключу, поэтому имя файла должно
**точно** совпадать с тем, что скачали в 3.1.

Почему `sudo tee`, а не `sudo echo ... > файл`: в варианте с `>` запись в файл делает ваша
оболочка без прав root, и `sudo` на неё не действует. `tee` же сам запущен через `sudo`.

### 3.3. Установка

```bash
sudo apt update          # не должно быть ошибок NO_PUBKEY / is not signed
sudo apt install -y jenkins
```

### 3.4. Запуск и проверка

```bash
sudo systemctl enable --now jenkins       # запустить сейчас и включить автозапуск
sudo systemctl status jenkins --no-pager  # Active: active (running)
id jenkins                                # uid=101(jenkins) gid=103(jenkins) ...
sudo ss -tlnp | grep 8080                 # LISTEN ... *:8080 ... ("java",...)
```

Что сделал пакет при установке:
- создал системного пользователя `jenkins` с домашней папкой `/var/lib/jenkins` (это `JENKINS_HOME`, где хранятся все данные Jenkins);
- создал systemd-сервис `jenkins.service`;
- настроил Jenkins слушать порт **8080** на всех сетевых интерфейсах (`*:8080`).

---

## Шаг 4. Первичная настройка и файрвол

### 4.1. Одноразовый пароль

Сразу после установки Jenkins доступен из сети и защищён только одноразовым паролем, поэтому
мастер настройки лучше пройти сразу.

🟢 **[сервер, debian]**
```bash
sudo cat /var/lib/jenkins/secrets/initialAdminPassword
```
`sudo` нужен, потому что файл принадлежит пользователю `jenkins`, и `debian` прочитать его не может.

### 4.2. Мастер настройки

🌐 **[браузер]** → `http://IP_СЕРВЕРА:8080`

1. **Unlock Jenkins**: вставить пароль из 4.1.
2. **Customize Jenkins** → **Install suggested plugins**: стандартный набор плагинов (Git, Pipeline, GitHub, Credentials и др.).
3. **Create First Admin User**: логин и надёжный пароль администратора Jenkins. Это учётная запись **веб-интерфейса Jenkins**, с пользователями Linux она не связана.
4. **Instance Configuration**: `http://IP_СЕРВЕРА:8080/`. Этот адрес Jenkins подставляет в ссылки.
5. **Start using Jenkins**.

### 4.3. Файрвол `ufw`

В Debian файрвол по умолчанию не включён, и из интернета доступны все порты, которые что-то
слушает. Мы оставили открытыми только SSH и Jenkins.

⚠️ **Порядок важен.** Если включить файрвол, не разрешив SSH, вы потеряете доступ к серверу.

🟢 **[сервер, debian]**
```bash
sudo ss -tlnp | grep sshd           # узнать порт SSH (обычно :22)
sudo apt install -y ufw
sudo ufw allow OpenSSH              # или: sudo ufw allow НОМЕР/tcp, если порт не 22
sudo ufw allow 8080/tcp             # Jenkins (нужен и для webhook от GitHub)
sudo ufw show added                 # проверить правила ДО включения
sudo ufw enable
sudo ufw status verbose
```

Затем проверьте вход по SSH в **новом** окне.

> Если веб-интерфейс не открывается, хотя `ufw` настроен, проверьте файрвол в панели
> хостинг-провайдера. Он работает отдельно от `ufw`.

> Соединение с Jenkins идёт по **HTTP**, без шифрования, поэтому пароль передаётся открытым
> текстом. Для постоянного использования стоит поставить перед Jenkins nginx с HTTPS или
> заходить через SSH-туннель. См. второй документ, `02_JENKINS_GUIDE.md`.

---

## Шаг 5. Подключение приватного репозитория GitHub

### Зачем

Репозиторий приватный, поэтому Jenkins нужны учётные данные, чтобы его клонировать. Мы
использовали **fine-grained personal access token**: токен с минимальными правами (только чтение
содержимого) и только для одного репозитория. Если он утечёт, через него нельзя ничего изменить
и нельзя прочитать другие ваши репозитории.

> Альтернатива — **deploy key** (SSH-ключ, привязанный к репозиторию). Сравнение способов есть
> во втором документе, в разделе про интеграцию с GitHub.

### 5.1. git на сервере

Jenkins скачивает код через обычный `git`, поэтому он должен быть установлен.

🟢 **[сервер, debian]**
```bash
sudo apt install -y git
git --version
```

### 5.2. Токен на GitHub

🌐 **[браузер, GitHub]**

1. Аватар справа вверху → **Settings** → внизу слева **Developer settings**.
2. **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
3. Заполнить:
   - **Token name**: например, `jenkins-read`;
   - **Expiration**: срок действия. Когда он истечёт, сборки начнут падать, и токен нужно будет перевыпустить;
   - **Repository access**: **Only select repositories** → `laconal/jenkinsTesting`;
   - **Permissions → Repository permissions → Contents: Read-only**. Право **Metadata: Read-only** добавляется автоматически. Больше ничего не включать.
4. **Generate token** и сразу скопировать (`github_pat_...`). GitHub показывает токен **только один раз**.

### 5.3. Токен в Jenkins (Credentials)

Jenkins хранит секреты в зашифрованном хранилище **Credentials**. В пайплайне на секрет
ссылаются по ID, а сам он не попадает ни в код, ни в логи.

🌐 **[браузер, Jenkins]**

**Manage Jenkins** (шестерёнка) → **Credentials** → **System** → **Global credentials (unrestricted)**
→ **Add Credentials** → тип **Username with password** → **Next**:

| Поле | Значение |
|---|---|
| Scope | Global (Jenkins, nodes, items, all child items, etc) |
| Username | ваш **личный** логин GitHub (виден в меню под аватаром) |
| Treat username as secret | не отмечать |
| Password | токен `github_pat_...` |
| ID | `github-token` |
| Description | `GitHub read-only` (поле внизу, до него нужно прокрутить) |

→ **Create**.

Подсказка *«Blank username; did you mean to use secret text credentials instead?»* — это не
поле, а предупреждение о том, что Username пока пустой. Оно пропадает, когда логин введён.

Почему именно **Username with password**: Git по HTTPS авторизуется парой логин + пароль, и
GitHub принимает токен вместо пароля.

### 5.4. Задача (Job)

🌐 **[браузер, Jenkins]**

**New Item** → имя `my-project` → тип **Pipeline** → **OK**. В разделе **Pipeline**:

| Поле | Значение |
|---|---|
| Definition | **Pipeline script from SCM** (вместо `Pipeline script`) |
| SCM | Git |
| Repository URL | `https://github.com/laconal/jenkinsTesting.git` |
| Credentials | `ЛОГИН/****** (GitHub read-only)` |
| Branch Specifier | `*/main` (или `*/master`, смотря как называется основная ветка) |
| Script Path | `Jenkinsfile` |
| Lightweight checkout | оставить отмеченным |

Когда выбраны Credentials, Jenkins сам пробует подключиться к репозиторию. Если под
Repository URL **нет красного текста**, доступ есть. → **Save**.

Разница между режимами Definition:
- **Pipeline script**: код пайплайна пишется прямо в окне Jenkins, в истории git его нет;
- **Pipeline script from SCM**: код берётся из файла `Jenkinsfile` в репозитории. Так пайплайн версионируется вместе с кодом. **Так правильно.**

---

## Шаг 6. Jenkinsfile и первый пайплайн

### Что такое Jenkinsfile

Это файл в корне репозитория, где на Groovy-подобном языке (Declarative Pipeline) описано, что
Jenkins делает при сборке.

### Как выполняется сборка

1. Jenkins клонирует репозиторий в рабочую папку (**workspace**): `/var/lib/jenkins/workspace/my-project`.
2. Читает `Jenkinsfile`.
3. Выполняет этапы (`stages`) по порядку, **от имени пользователя `jenkins`** на этом же сервере.
4. Если любая команда завершилась с кодом, отличным от `0`, сборка помечается как **FAILURE**, и следующие этапы не выполняются.

### 6.1. Python на сервере

🟢 **[сервер, debian]**
```bash
python3 --version || sudo apt install -y python3
```

### 6.2. Jenkinsfile

💻 **[локально, в папке репозитория]** Файл `Jenkinsfile`, без расширения, рядом с `main.py`:

```groovy
pipeline {
    agent any

    stages {
        stage('Check') {
            steps {
                sh 'python3 --version'
                sh 'python3 -m py_compile main.py'
            }
        }

        stage('Run') {
            steps {
                sh 'python3 main.py'
            }
        }
    }
}
```

Разбор по строкам:

| Конструкция | Что значит |
|---|---|
| `pipeline { ... }` | корневой блок декларативного пайплайна |
| `agent any` | выполнять на любой доступной машине (у нас она одна, сам сервер) |
| `stages { ... }` | список этапов, выполняются по порядку |
| `stage('Check')` | этап с именем; в интерфейсе виден отдельным блоком |
| `steps { ... }` | **обязательный** блок с действиями этапа (именно `steps`, не `step`) |
| `sh '...'` | выполнить shell-команду; ненулевой код возврата валит сборку |
| `python3 -m py_compile main.py` | проверить синтаксис без запуска |

### 6.3. Push и первая сборка

💻 **[локально]**
```bash
git add Jenkinsfile
git commit -m "Add Jenkinsfile"
git push
```

🌐 **[браузер, Jenkins]** → `my-project` → **Build Now** → сборка `#N` → **Console Output**.

Ожидаемый конец лога:
```
+ python3 -m py_compile main.py
+ python3 main.py
0
Finished: SUCCESS
```

> **Замечание про `main.py`.** `return 0` здесь только печатается, а код завершения процесса всегда `0`.
> Поэтому Jenkins считает запуск успешным при любом значении, которое вернула `main()`.
> Чтобы результат `main()` влиял на сборку, используют `sys.exit(main())`.

---

## Шаг 7. Автозапуск сборки по git push (webhook)

### Как это работает

1. Вы делаете `git push`.
2. GitHub отправляет HTTP POST на `http://IP_СЕРВЕРА:8080/github-webhook/`.
3. Плагин GitHub в Jenkins находит задачи, у которых указан этот репозиторий и включён триггер.
4. Jenkins **сам** проверяет репозиторий на новые коммиты и, если они есть, запускает сборку.

Поскольку Jenkins перепроверяет репозиторий сам, поддельный webhook максимум вызовет лишнюю
проверку. Поэтому поле Secret мы оставили пустым.

### 7.1. Плагин GitHub

🌐 **[браузер, Jenkins]** **Manage Jenkins → Plugins → Installed plugins** → поиск `GitHub`.
Плагин **GitHub plugin** должен быть в списке (ставится с suggested plugins). Если его нет:
**Available plugins** → `GitHub` → **Install**.

### 7.2. Триггер в задаче

`my-project` → **Configure** → **Triggers** → ☑ **GitHub hook trigger for GITScm polling** → **Save**.

Без этой галочки Jenkins получит webhook, но сборку не запустит.

### 7.3. Webhook на GitHub

🌐 **[браузер, GitHub]** Репозиторий → **Settings** (репозитория, не аккаунта) → **Webhooks** → **Add webhook**:

| Поле | Значение |
|---|---|
| Payload URL | `http://IP_СЕРВЕРА:8080/github-webhook/` (**слэш на конце обязателен**) |
| Content type | `application/json` |
| Secret | пусто |
| SSL verification | неприменимо (HTTP) |
| Events | **Just the push event** |
| Active | ☑ |

### 7.4. Проверка

- GitHub → webhook → **Recent Deliveries**: зелёная галочка, **Response 200**.
- Сделать тестовый коммит и `git push`. В Jenkins сборка начнётся сама, а первая строка Console Output будет `Started by GitHub push by ...`.

> Webhook работает, только если GitHub может достучаться до сервера: нужен публичный IP и
> открытый порт. Если Jenkins за NAT, используйте `pollSCM` (Jenkins сам опрашивает репозиторий)
> или туннель. См. второй документ.

---

## Пользователи в системе и их роли

| Пользователь | Тип | Кто использует | sudo | Как входит |
|---|---|---|---|---|
| `root` | суперпользователь | никто напрямую | — | вход по SSH запрещён |
| `debian` | обычный, UID 1000 | **вы**, администратор | **да**, с паролем | SSH по ключу |
| `jenkins` | системный, UID 101 | сервис Jenkins и все сборки | **нет** и не должно быть | не входит, работает как сервис |
| администратор Jenkins | учётная запись **веб-интерфейса** | вы, через браузер | — | логин и пароль в браузере |

**Почему `debian` с sudo — это нормально.** Без прав root нельзя ставить пакеты и менять настройки
системы, а `sudo` — самый безопасный способ их получать: права даются на одну команду, каждый раз
с паролем, всё записывается в журнал (`sudo journalctl _COMM=sudo`), а вход под root закрыт.

**Почему у `jenkins` НЕ должно быть sudo.** Jenkins выполняет код из репозитория. С sudo у
`jenkins` любой коммит в репозиторий мог бы захватить сервер.

---

## Проверка безопасности

🟢 **[сервер, debian]**

```bash
# 1. sudo у debian спрашивает пароль (вывод должен быть пустым)
sudo grep -r NOPASSWD /etc/sudoers /etc/sudoers.d/

# 2. SSH: root и вход по паролю закрыты
sudo sshd -T | grep -E 'permitrootlogin|passwordauthentication'

# 3. у jenkins нет sudo (в группах нет "sudo")
groups jenkins

# 4. файрвол включён, открыты только SSH и 8080
sudo ufw status verbose
```

Если в п. 1 найдено `NOPASSWD`, редактируйте файл только через `sudo visudo -f /etc/sudoers.d/ИМЯ_ФАЙЛА`.
`visudo` проверяет синтаксис, и сломанный файл sudoers не заблокирует вам `sudo`.

---

## Ошибки, которые встретились по ходу

| Что произошло | Причина | Как исправили |
|---|---|---|
| `GnuTLS: The TLS connection was non-properly terminated` при скачивании ключа | опечатка в домене: `pkg.jenkins.to` вместо `pkg.jenkins.io`, а также `jenkins-keyrings.asc` вместо `jenkins-keyring.asc` | удалили пустой файл (`sudo rm -f /etc/apt/keyrings/jenkins-keyrings.asc`) и повторили команду, скопировав её целиком |
| `Unknown stage section "step"` / `Expected one of "steps", "stages", or "parallel"` | в Jenkinsfile было `step {` вместо `steps {` | исправили на `steps`, запушили, снова Build Now |

**Выводы:**
- Команды лучше копировать, а не перепечатывать вручную. Опечатка в домене ключа — это ещё и угроза безопасности: ключ с чужого сайта заставил бы `apt` доверять чужим пакетам.
- Строка `Obtained Jenkinsfile from git ...` в начале лога значит, что доступ к репозиторию работает, и проблема в самом Jenkinsfile.

---

## Частые проблемы

| Симптом | Причина | Решение |
|---|---|---|
| Jenkins не стартует, в журнале ошибка про Java | неподдерживаемая версия Java | `java -version`, нужна 21 или 25 |
| `apt update`: `NO_PUBKEY` / `is not signed` | старый ключ репозитория | скачать актуальный ключ (шаг 3.1) |
| веб-интерфейс не открывается | порт закрыт `ufw` или файрволом провайдера | `sudo ufw status`, панель хостинга |
| `Failed to connect to repository` / `Authentication failed` | неверный URL, логин или токен, либо токен истёк | проверить Credentials, перевыпустить токен |
| `couldn't find remote ref refs/heads/master` | ветка называется `main` | Branch Specifier: `*/main` |
| `python3: not found` в сборке | Python не установлен | `sudo apt install -y python3` |
| `Unknown stage section` | опечатка в Jenkinsfile | сверить синтаксис, см. Pipeline Syntax |
| push не запускает сборку | нет галочки триггера, webhook не доходит или ошибка в URL | шаг 7, вкладка Recent Deliveries |
| webhook: `404` | нет `/` на конце URL | `.../github-webhook/` |
| webhook: `timed out` | сервер недоступен извне | файрвол, публичный IP |

---

## Обслуживание

```bash
# Логи самого Jenkins
sudo journalctl -u jenkins -f

# Перезапуск
sudo systemctl restart jenkins

# Обновление Jenkins (LTS)
sudo apt update && sudo apt install --only-upgrade jenkins

# Обновление системы
sudo apt update && sudo apt upgrade
```

- **Плагины** обновляются в **Manage Jenkins → Plugins → Updates**.
- **Токен GitHub** нужно перевыпустить до истечения срока: GitHub → новый токен → Jenkins → **Credentials** → `github-token` → **Update** → новый пароль.
- **Данные Jenkins** лежат в `/var/lib/jenkins`. Про бэкап см. второй документ.

---

## Что можно сделать дальше

- `sys.exit(main())`, чтобы результат `main()` влиял на успех сборки.
- Этап с тестами (`pytest`) и отчёт о тестах в Jenkins (`junit`).
- Линтер или проверку типов (`ruff`, `basedpyright`).
- Уведомления о падении сборки (Telegram, почта).
- Деплой с откатом на предыдущую версию: папки `releases/` + симлинк `current` + блок `post { failure { ... } }`.
- HTTPS через nginx или доступ к интерфейсу только через SSH-туннель.

Подробнее обо всём этом — в `02_JENKINS_GUIDE.md`.
