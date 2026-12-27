# Nginx: установка, конфигурация, HTTPS, балансировка, кэш, подводные камни

Nginx — самый распространённый веб-сервер и reverse proxy, написан на C. Выбор по умолчанию: максимальная производительность, огромная экосистема и документация. Общие понятия reverse proxy (зачем он нужен, коды 502/504/499, цепочка таймаутов) — в [[networking/reverse-proxy|reverse-proxy]]; сравнение с Traefik и Caddy — там же. Этот файл — про сам Nginx: разделы 2–5 проводят от пустого сервера на Debian до сайта с HTTPS, раздел 6 сравнивает работу на хосте и в контейнере, остальные разбирают конфигурацию вглубь. Связанные темы: [[networking/networking|networking]] (TCP, TLS, keep-alive), [[backend/fastapi|fastapi]] (Uvicorn, ASGI). Каждый термин поясняется в скобках при первом использовании.

---

## 1. Архитектура: почему Nginx держит десятки тысяч соединений

```
master process (root: читает конфиг, открывает порты 80/443, управляет worker'ами)
 ├── worker process ──> event loop на epoll: тысячи соединений в одном потоке
 ├── worker process
 └── worker process     (обычно по одному на ядро CPU: worker_processes auto)
```

- **Master process** читает конфигурацию, открывает порты и управляет worker'ами; запросы сам не обрабатывает.
- **Worker processes** обрабатывают соединения. Каждый worker — однопоточный **event loop** на `epoll` (см. [[py-08-asyncio]] про event loop, [[backend/nodejs|nodejs]] про libuv — та же идея). Worker не создаёт поток на соединение, а обслуживает тысячи соединений, переключаясь между теми, у которых готовы данные. Поэтому Nginx тратит на соединение килобайты памяти, а не мегабайты, как модели «поток на соединение».
- `worker_connections` — сколько соединений держит один worker (проксирование занимает **два**: от клиента и к upstream).

Сравните два ресторана. В первом к каждому столику приставлен официант: пока гости думают над меню, он стоит рядом. Во втором один официант обходит весь зал и подходит туда, где его ждут. Гостей в зале большую часть времени ничего не нужно, как и соединениям: клиент медленно читает, приложение считает ответ. Nginx устроен по второму образцу.

Из этого следует и слабое место. Если официант застрял у одного столика, ждут все. Поэтому внутри worker'а не должно быть ничего долгого, и тяжёлую работу Nginx отдаёт приложению.

```nginx
worker_processes auto;          # по числу ядер CPU
worker_rlimit_nofile 65536;     # лимит файловых дескрипторов процесса (соединения — это дескрипторы, см. [[linux-basics]])

events {
    worker_connections 4096;
}
```

Прикинем вместимость: четыре ядра по 4096 соединений — это 16 тысяч. При проксировании каждое занимает два места, так что клиентов будет около восьми тысяч. Упереться можно и в лимит дескрипторов, поэтому его поднимают вместе с `worker_connections`.

---

## 2. Установка на Debian

```bash
sudo apt update
sudo apt install nginx
```

Двух команд достаточно. Пакет создаёт каталоги, кладёт стартовую конфигурацию, регистрирует службу в systemd и сразу её запускает. Проверим три вещи: служба работает, порт слушается, ответ приходит.

```bash
systemctl status nginx          # active (running), ниже — master и worker'ы
sudo ss -ltnp | grep nginx      # кто слушает порт 80
curl -I http://localhost        # заголовки ответа
```

```
LISTEN 0  511   0.0.0.0:80   0.0.0.0:*   users:(("nginx",pid=686,fd=7))
LISTEN 0  511      [::]:80      [::]:*   users:(("nginx",pid=686,fd=8))

HTTP/1.1 200 OK
Server: nginx
Content-Type: text/html
```

Две строки в `ss` — это IPv4 и IPv6. `0.0.0.0` и `[::]` означают «на всех адресах машины», то есть Nginx уже доступен снаружи, если не мешает межсетевой экран.

Вот как процессы выглядят в `ps`:

```
USER         PID    PPID COMMAND
root         686       1 nginx: master process /usr/sbin/nginx ...
www-data     716     686 nginx: worker process
www-data     717     686 nginx: worker process
```

Это схема из первого раздела, только вживую. Master работает от `root`: порты ниже 1024 обычному пользователю не открыть, а ключ сертификата не прочитать. Worker'ы работают от `www-data`, пользователя с минимумом прав. Они разбирают данные из интернета, и если в них найдут уязвимость, взломщик получит права `www-data`, а не `root`. Отсюда же следует частая ошибка: **файлы сайта читает `www-data`, а не вы**. К ней вернёмся в разделе 4.

### Межсетевой экран

Если на сервере включён `ufw` (простая обёртка над межсетевым экраном, см. [[network-internals#Глава 11. ufw|network-internals]]), порты нужно открыть. Пакет Nginx приносит готовые профили:

```bash
sudo ufw allow 'Nginx Full'     # порты 80 и 443
sudo ufw status
```

Профиль `Nginx HTTP` открывает только 80, `Nginx HTTPS` — только 443. Нужны оба порта: через 80-й проходит проверка при выпуске сертификата, а посетители, набравшие адрес без `https://`, попадают туда же. У облачных серверов есть ещё и второй экран, в панели провайдера, и он от `ufw` не зависит.

### Какую версию ставить

В Debian 13 лежит Nginx 1.26. Номер не меняется весь срок жизни дистрибутива, но исправления уязвимостей Debian переносит в него сам. Поэтому «старая» версия не означает дырявую, и для большинства серверов она подходит.

Свежая ветка нужна ради новых возможностей. Её берут из репозитория разработчиков, `nginx.org`. Сначала добавляют ключ, которым подписаны пакеты, потом сам репозиторий, потом правило приоритета:

```bash
sudo apt install curl gnupg2 ca-certificates lsb-release debian-archive-keyring

curl https://nginx.org/keys/nginx_signing.key | gpg --dearmor \
    | sudo tee /usr/share/keyrings/nginx-archive-keyring.gpg >/dev/null

echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] \
https://nginx.org/packages/debian $(lsb_release -cs) nginx" \
    | sudo tee /etc/apt/sources.list.d/nginx.list

echo -e "Package: *\nPin: origin nginx.org\nPin: release o=nginx\nPin-Priority: 900\n" \
    | sudo tee /etc/apt/preferences.d/99nginx

sudo apt update && sudo apt install nginx
```

Последний файл нужен, потому что пакет `nginx` теперь есть в двух местах. Приоритет 900 говорит `apt`: предпочитай этот источник. Зачем нужна подпись и чем рискуют, добавляя чужой репозиторий, разобрано в [[system#7. Доверие подписи и сторонние репозитории|system]]. Отпечаток ключа стоит сверить с [официальной инструкцией](https://nginx.org/en/linux_packages.html).

Выбирайте источник сразу. Пакеты называются одинаково, но **раскладывают конфигурацию по-разному**, и это путает читателей чужих инструкций:

| | Пакет Debian | Пакет nginx.org |
|---|---|---|
| версия (Debian 13, декабрь 2026) | 1.26.3 | 1.30.9 |
| сайты лежат в | `sites-available/` и `sites-enabled/` | `conf.d/*.conf` |
| worker'ы работают от | `www-data` | `nginx` |
| стартовая страница | `/var/www/html` | `/usr/share/nginx/html` |

Нет папки `sites-available` — значит, стоит пакет nginx.org (или официальный Docker-образ, он собран из него). Дальше речь о пакете Debian.

### Управление службой

```bash
sudo systemctl reload nginx     # перечитать конфигурацию, соединения не рвутся
sudo systemctl restart nginx    # остановить и запустить заново
sudo systemctl stop nginx
systemctl is-enabled nginx      # enabled — запустится после перезагрузки сервера
journalctl -u nginx -n 20       # что служба писала при запуске
```

После правки конфигурации нужен `reload`, а не `restart`. Разница видна, когда в файле ошибка. `reload` откажется её применять, и Nginx продолжит работать со старыми настройками. `restart` сначала остановит рабочий процесс, а новый не поднимется, и сайт ляжет.

---

## 3. Структура папок

Файлы Nginx разложены по назначению, как принято в Linux (см. [[linux-filesystem#1. Принцип файлы делятся по назначению, а не по программам|linux-filesystem]]):

```
/usr/sbin/nginx                 программа
/etc/nginx/                     конфигурация
/var/www/                       файлы сайтов
/var/log/nginx/                 журналы
/var/lib/nginx/                 временные файлы: тела запросов, большие ответы приложения
/run/nginx.pid                  номер master-процесса
/usr/lib/nginx/modules/         подключаемые модули (.so)
/etc/logrotate.d/nginx          правила ротации журналов
```

Чаще всего вы будете работать с тремя из них: править `/etc/nginx`, класть файлы в `/var/www`, читать `/var/log/nginx`.

Внутри `/etc/nginx` после установки лежит следующее:

```
/etc/nginx/
├── nginx.conf              главный файл, с него всё начинается
├── sites-available/        все описанные сайты
│   └── default
├── sites-enabled/          включённые сайты: ссылки на файлы из sites-available
│   └── default -> /etc/nginx/sites-available/default
├── conf.d/                 общие настройки, *.conf (сначала пусто)
├── snippets/               куски, которые подключают вручную через include
├── modules-available/      модули: доступные…
├── modules-enabled/        …и включённые
├── proxy_params            готовые proxy_set_header для проксирования
├── mime.types              расширение файла → Content-Type
└── fastcgi_params, uwsgi_params, scgi_params   параметры для других протоколов
```

### Как из файлов получается одна конфигурация

Nginx читает **только один файл** — `nginx.conf`. Остальные попадают в него через `include`: эта директива вставляет содержимое файла на своё место, как если бы вы скопировали текст руками. Вот файл из Debian без комментариев и второстепенных строк:

```nginx
user www-data;
worker_processes auto;
pid /run/nginx.pid;
error_log /var/log/nginx/error.log;
include /etc/nginx/modules-enabled/*.conf;

events {
    worker_connections 768;
}

http {
    sendfile on;
    server_tokens off;
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    ssl_protocols TLSv1.2 TLSv1.3;
    access_log /var/log/nginx/access.log;
    gzip on;

    include /etc/nginx/conf.d/*.conf;
    include /etc/nginx/sites-enabled/*;
}
```

Важны две последние строки. Они стоят **внутри** `http`, поэтому файл сайта начинается сразу с `server { ... }`. Напишете в нём `http { ... }` — получится `http` внутри `http`, и Nginx откажется это читать.

Обратите внимание и на разницу масок. Из `conf.d` берут только файлы с окончанием `.conf`, из `sites-enabled` — **любые**. Поэтому резервная копия `example.com.bak`, оставленная в `sites-enabled`, станет вторым таким же сайтом. Nginx предупредит, но запустится:

```
[warn] conflicting server name "example.com" on 0.0.0.0:80, ignored
```

Из двух одинаковых сайтов действует прочитанный первым, а файлы читаются по алфавиту. Вы правите один, работает другой. Копии держите в `sites-available` или, лучше, храните конфигурацию в Git.

Что прочитано на самом деле, показывает `nginx -T`:

```bash
sudo nginx -T 2>/dev/null | grep '^# configuration'
```

```
# configuration file /etc/nginx/nginx.conf:
# configuration file /etc/nginx/mime.types:
# configuration file /etc/nginx/sites-enabled/api.example.com:
# configuration file /etc/nginx/proxy_params:
# configuration file /etc/nginx/sites-enabled/default:
# configuration file /etc/nginx/sites-enabled/example.com:
```

Файла нет в списке — он не подключён, и править его бесполезно.

### Зачем две папки для сайтов

`sites-available` — полка со всеми сайтами, `sites-enabled` — те, что сейчас работают. Во второй лежат не копии, а **символические ссылки** (файлы-указатели на другой файл). Выключить сайт значит удалить ссылку, само описание останется на полке. Включить обратно — создать ссылку снова. Править при этом всегда нужно один файл, и расхождений не бывает.

Это соглашение Debian, а не свойство Nginx: ему всё равно, откуда взялся текст. В `conf.d` тот же результат получают переименованием в `site.conf.disabled`.

Что куда класть:

- **сайт** — отдельный файл в `sites-available`, имя файла совпадает с доменом;
- **настройка для всех сайтов** (формат журнала, зоны `limit_req_zone`, `map`) — в `conf.d/имя.conf`;
- **повторяющийся кусок** (заголовки безопасности) — в `snippets/`, а в нужных блоках `include snippets/имя.conf;`;
- **`nginx.conf`** лучше почти не трогать: чем меньше в нём правок, тем проще обновлять пакет (см. [[linux-filesystem#Что будет с моими правками при обновлении|linux-filesystem]]).

Путь в `include` может быть коротким: он отсчитывается от `/etc/nginx`.

### Журналы

`access.log` пишет каждый запрос, `error.log` — ошибки. Когда что-то не работает, начинайте со второго: в нём обычно прямо сказано, в чём дело. Раз в день `logrotate` откладывает журнал в сторону и начинает новый, хранит 14 штук, старые сжимает. Поэтому вчерашние записи ищут в `access.log.1`, а более ранние читают через `zcat access.log.2.gz`.

---

## 4. Создаём сайт: от пустого файла до ответа

Пройдём путь целиком. Сначала статический сайт, потом приложение за Nginx.

### Шаг 1. Файлы сайта

```bash
sudo mkdir -p /var/www/example.com
echo '<h1>example.com</h1>' | sudo tee /var/www/example.com/index.html
```

### Шаг 2. Конфигурация

Создаём файл `sudo nano /etc/nginx/sites-available/example.com`:

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name example.com www.example.com;

    root /var/www/example.com;
    index index.html;

    access_log /var/log/nginx/example.com.access.log;
    error_log  /var/log/nginx/example.com.error.log;

    location / {
        try_files $uri $uri/ =404;
    }
}
```

Разберём по строкам.

- `listen` — порт. Две строки, потому что IPv4 и IPv6 указывают отдельно. Без второй сайт не ответит тем, кто пришёл по IPv6.
- `server_name` — для каких имён этот блок. На одном адресе живут десятки сайтов, и Nginx различает их по заголовку `Host`. `example.com` и `www.example.com` — **разные** имена, перечислять нужно оба.
- `root` — папка, от которой отсчитываются пути. Запрос `/img/logo.png` превратится в `/var/www/example.com/img/logo.png`.
- `index` — какой файл отдать, если запросили папку.
- `access_log`, `error_log` — свои журналы для сайта, чтобы не искать его строки среди чужих.
- `try_files` — что пробовать по порядку: файл с таким именем, папку с таким именем, иначе ответ 404.

### Шаг 3. Включить, проверить, применить

```bash
sudo ln -s /etc/nginx/sites-available/example.com /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

```
nginx: the configuration file /etc/nginx/nginx.conf syntax is ok
nginx: configuration file /etc/nginx/nginx.conf test is successful
```

Каждый шаг нужен. Без ссылки Nginx не узнает о файле. Без `reload` он продолжит работать по старой конфигурации, даже если `nginx -t` доволен: проверка только читает файлы и ничего не применяет.

Путь в `ln -s` пишите полностью, от корня. Ссылка хранит ровно тот текст, что вы ввели. Относительный `sites-available/example.com` будет отсчитываться от папки `sites-enabled`, где такого нет:

```
[emerg] open() "/etc/nginx/sites-enabled/example.com" failed (2: No such file or directory)
```

Сообщение сбивает с толку, ведь файл виден в `ls`. Не найдено то, на что он указывает.

### Шаг 4. Проверить до настройки DNS

Домен может ещё не указывать на сервер. Проверить сайт всё равно можно, если назвать имя самому:

```bash
curl -H 'Host: example.com' http://127.0.0.1
```

```
<h1>example.com</h1>
```

Так вы отделяете ошибки Nginx от ошибок DNS. Чтобы открыть сайт в браузере, впишите на своём компьютере строку `203.0.113.10 example.com` в `/etc/hosts`.

### Приложение вместо файлов

Для FastAPI или Django папка не нужна, запросы передаются процессу. Файл `/etc/nginx/sites-available/api.example.com`:

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name api.example.com;

    location / {
        include proxy_params;
        proxy_pass http://127.0.0.1:8000;
    }
}
```

`proxy_params` — файл из пакета Debian. В нём те самые четыре `proxy_set_header`, которые передают приложению настоящее имя сайта, адрес клиента и схему. Проверим на программе, которая печатает полученные заголовки:

```
Host: api.example.com
X-Real-IP: 172.19.0.2
X-Forwarded-For: 172.19.0.2
X-Forwarded-Proto: http
```

Приложение слушает `127.0.0.1`, а не `0.0.0.0`. Так к нему нельзя обратиться снаружи в обход Nginx. Держать процесс запущенным — дело systemd, готовый unit-файл есть в [[sysadmin#Production-ready unit-файл|sysadmin]]. Полный вариант с таймаутами и лимитами — в разделе 11.

### Что делать с `default`

Стартовый сайт отвечает на всё, чему не нашлось своего блока. Удалить его можно (`sudo rm /etc/nginx/sites-enabled/default`), но подумайте, кто займёт его место. Я убрал его на сервере с двумя сайтами и обратился просто по IP:

```bash
curl http://127.0.0.1/        # ответило приложение api.example.com
```

Без явного сайта по умолчанию отвечает **первый по порядку**, здесь — первый по алфавиту. Поэтому вместо `default` стоит поставить блок, который отклоняет незнакомые имена, он показан в разделе 8.

### Когда не работает

`nginx -t` называет файл и строку:

```
[emerg] unknown directive "servername" in /etc/nginx/sites-enabled/example.com:4
[emerg] unexpected "}" in /etc/nginx/sites-enabled/example.com:14
```

Первое — опечатка в имени директивы. Второе — забытая точка с запятой. Искать её нужно **выше** указанной строки: Nginx продолжал читать, пока не упёрся в скобку.

Проверка ловит не всё. Уберите `;` после `index index.html`:

```nginx
    index index.html
    access_log /var/log/nginx/example.com.access.log;
```

`nginx -t` ответит `test is successful`. Перенос строки для Nginx ничего не значит, поэтому он увидел одну директиву `index` с тремя именами файлов. Отдельный журнал сайта при этом исчез, и никто об этом не сказал. Если настройка «не действует», посмотрите на конец предыдущей строки.

Остальные частые случаи:

| Что видно | Что в `error.log` или `journalctl` | Причина |
|---|---|---|
| `403` | `is forbidden (13: Permission denied)` | `www-data` не может прочитать файл. Права нужны на **каждую** папку пути; сайт в `/root` или закрытом `/home/user` не откроется. Проверить: `namei -l /путь/к/index.html` |
| `403` | `directory index of ... is forbidden` | в папке нет файла из `index` |
| `404` | запись может не появиться вовсе | неверный `root`, или запрос попал в другой `location` |
| `502` | `connect() failed (111: Connection refused) while connecting to upstream` | приложение не запущено или слушает другой порт |
| открылась стартовая страница | пусто | сайт не включён, забыт `reload` или имя не совпало с `server_name` |
| служба не стартует | `bind() ... failed (98: Address already in use)`, `still could not bind()` | порт занят, часто это Apache. Кто именно: `sudo ss -ltnp 'sport = :80'` |

Для первой строки таблицы есть соблазн выполнить `chmod -R 777`. Так вы разрешите всем не только читать, но и подменять файлы сайта. Достаточно чтения: `755` на папки и `644` на файлы.

---

## 5. HTTPS: сертификат через certbot

Чтобы сайт открывался по `https://`, нужен **сертификат** — документ, которым центр сертификации подтверждает, что домен ваш. **Let's Encrypt** выдаёт такие бесплатно и автоматически. **Certbot** — программа, которая общается с ним за вас: доказывает владение доменом, получает сертификат, вписывает его в Nginx и потом продлевает. Как устроены сертификаты и сам TLS, рассказано в [[network-internals#7.7. TLS изнутри|network-internals]].

### Что должно быть готово

Большинство неудач случается здесь, до запуска команды.

1. **Домен указывает на сервер.** `dig +short example.com` печатает адрес вашей машины. Проверьте и `dig +short AAAA example.com`: если там старый IPv6-адрес, проверка пойдёт по нему и может не дойти до вас.
2. **Порт 80 открыт снаружи**, в `ufw` и у провайдера.
3. **Сайт уже работает по HTTP**, и в `server_name` записаны ровно те имена, на которые нужен сертификат.

### Выпуск

```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d example.com -d www.example.com
```

Второй пакет — плагин, который умеет читать и править конфигурацию Nginx. Без него ключ `--nginx` не сработает.

Каждый `-d` — одно имя в сертификате. Сертификат на `example.com` не действует для `www.example.com`, поэтому перечисляют все. Первое имя заодно станет названием сертификата и его папки.

При первом запуске certbot спросит почту и согласие с условиями. Затем:

```
Requesting a certificate for example.com and www.example.com

Successfully received certificate.
Certificate is saved at: /etc/letsencrypt/live/example.com/fullchain.pem
Key is saved at:         /etc/letsencrypt/live/example.com/privkey.pem
This certificate expires on 2027-03-27.
Certbot has set up a scheduled task to automatically renew this certificate in the background.

Deploying certificate
Successfully deployed certificate for example.com to /etc/nginx/sites-enabled/example.com
Successfully deployed certificate for www.example.com to /etc/nginx/sites-enabled/example.com
```

> Вывод в этом разделе настоящий, но получен не от Let's Encrypt: ему нужен реальный домен. Certbot работал в Debian 13 с **Pebble**, тестовым центром сертификации от тех же разработчиков. Для certbot разница только в адресе сервера.

### Что произошло за эти секунды

Центр сертификации не верит на слово. Он выдаёт certbot случайную строку и просит показать её по адресу `http://example.com/.well-known/acme-challenge/<строка>`. Кто смог разместить ответ на сайте, тот им и управляет. Такая проверка называется **HTTP-01**.

Плагин отвечает без файлов на диске. Он временно дописывает в ваш сайт ещё один `location` и перечитывает конфигурацию:

```nginx
location = /.well-known/acme-challenge/LeediwwW0_8_... {
    default_type text/plain;
    return 200 LeediwwW0_8_....HGiWpKR9h3rw2JwC4kyC...;
} # managed by Certbot
```

Центр приходит на 80-й порт, получает строку и выпускает сертификат. Временный блок certbot убирает. Знак `=` здесь не случаен: точное совпадение важнее любых других правил (раздел 9), поэтому ваши `location` не помешают.

### Как изменился конфиг

Certbot переписал файл сайта. Свои строки он помечает:

```nginx
server {
    server_name example.com www.example.com;
    root /var/www/example.com;
    index index.html;
    location / { try_files $uri $uri/ =404; }

    listen [::]:443 ssl ipv6only=on; # managed by Certbot
    listen 443 ssl; # managed by Certbot
    ssl_certificate /etc/letsencrypt/live/example.com/fullchain.pem; # managed by Certbot
    ssl_certificate_key /etc/letsencrypt/live/example.com/privkey.pem; # managed by Certbot
    include /etc/letsencrypt/options-ssl-nginx.conf; # managed by Certbot
    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem; # managed by Certbot
}

server {
    if ($host = www.example.com) { return 301 https://$host$request_uri; } # managed by Certbot
    if ($host = example.com)     { return 301 https://$host$request_uri; } # managed by Certbot

    listen 80;
    listen [::]:80;
    server_name example.com www.example.com;
    return 404; # managed by Certbot
}
```

Был один блок, стало два. Ваш переехал на порт 443 вместе со всеми настройками. На 80-м остался новый, и он только перенаправляет на `https://`.

`options-ssl-nginx.conf` — список версий TLS и шифров, который certbot сам обновляет. Файл лучше не править: после ручных изменений обновления прекратятся.

Блок с `if` выглядит громоздко. Его можно заменить одной строкой `return 301 https://$host$request_uri;`, как в разделе 11. Продлению это не мешает.

Одной вещи certbot не включает — HTTP/2. Добавьте в блок с `listen 443` строку `http2 on;`. До неё `curl` сообщал версию `1.1`, после — `2`.

Проверяем результат:

```bash
curl -I http://example.com/page?x=1     # 301, Location: https://example.com/page?x=1
curl -I https://example.com             # 200
echo | openssl s_client -connect example.com:443 -servername example.com 2>/dev/null \
    | openssl x509 -noout -issuer -dates -ext subjectAltName
```

Последняя команда спрашивает сам сервер, какой сертификат он отдаёт: кем выдан, до какого числа действует и на какие имена. Это надёжнее, чем смотреть файлы: на диске может лежать новый, а Nginx — отдавать старый.

### Где лежат сертификаты

```
/etc/letsencrypt/
├── live/example.com/              сюда указывает Nginx
│   ├── fullchain.pem -> ../../archive/example.com/fullchain1.pem
│   ├── privkey.pem   -> ../../archive/example.com/privkey1.pem
│   ├── cert.pem, chain.pem
├── archive/example.com/           сами файлы: cert1, cert2, ...
├── renewal/example.com.conf       как продлевать
├── renewal-hooks/{pre,deploy,post}/   ваши скрипты вокруг продления
└── accounts/                      ключ вашей учётной записи
```

В `live` снова ссылки. При продлении в `archive` появляется `fullchain2.pem`, и ссылка переключается на него. Путь в конфигурации Nginx остаётся прежним навсегда.

- `privkey.pem` — закрытый ключ. Его читает только `root`. Не кладите его в Git и не пересылайте: с ним можно выдать себя за ваш сайт.
- `fullchain.pem` — сертификат вместе с промежуточным. Nginx нужен именно он. Если указать `cert.pem`, браузеры часто справятся, а `curl`, Python и мобильные приложения сообщат `unable to get local issuer certificate`.

### Продление

Сертификат живёт недолго, сейчас 90 дней. Срок сокращают: с 10 февраля 2027 года Let's Encrypt по умолчанию будет выдавать сертификаты на 64 дня, с 16 февраля 2028 года — на 45 ([план](https://letsencrypt.org/2025/12/02/from-90-to-45)). Короткий срок ограничивает ущерб от украденного ключа, но продлевать руками становится невозможно.

Делать это и не нужно. Пакет Debian поставил таймер systemd:

```bash
systemctl list-timers certbot.timer     # когда следующий запуск
sudo certbot certificates               # что выпущено и сколько осталось
sudo certbot renew --dry-run            # полная репетиция
```

Дважды в сутки таймер запускает `certbot -q renew`. Обычно тот отвечает `Certificate not yet due for renewal` и выходит. Certbot 4 продлевает, когда остаётся **треть** срока, для девяноста дней это последние тридцать. Поэтому переход на 64 и 45 дней он переживёт сам. А вот самодельный cron «раз в два месяца» сломается.

`--dry-run` проходит всю процедуру на тестовом сервере Let's Encrypt и ничего не меняет. Запустите его сразу после настройки: если продление не работает, лучше узнать об этом сейчас, а не через три месяца. При запуске из скрипта `certbot renew` сначала молча ждёт случайное время, до восьми минут, чтобы серверы со всего мира не приходили одновременно. Это не зависание, пауза отключается ключом `--no-random-sleep-on-renew`.

Писем об истечении Let's Encrypt больше не присылает, с июня 2025 года. Следите за сроком сами, например проверкой в мониторинге (см. [[devops/monitoring|monitoring]]).

### Сертификат обновился, а сайт отдаёт старый

Nginx читает сертификат при запуске и держит в памяти. Новый файл на диске он не заметит, пока не сделать `reload`. Плагин `--nginx` делает это сам:

```
Renewing an existing certificate for example.com and www.example.com
Reloading nginx server after certificate renewal
```

Если вы получали сертификат без плагина (`--webroot`, `--standalone`, DNS), о перезагрузке нужно позаботиться. Для этого есть **deploy-hook** — команда, которая выполняется только после успешного продления:

```bash
sudo certbot certonly --webroot -w /var/www/example.com -d example.com \
    --deploy-hook 'systemctl reload nginx'
```

Certbot запомнит её в `renewal/example.com.conf` и повторит при каждом продлении.

### Другие способы получить сертификат

| Команда | Что делает | Когда подходит |
|---|---|---|
| `certbot --nginx` | получает и вписывает в конфиг | один сервер, конфиг правят на нём |
| `certbot certonly --nginx` | только получает | конфигом управляет Ansible или Git, и чужие правки там не нужны |
| `certbot certonly --webroot -w ПАПКА` | кладёт файл проверки в папку сайта | веб-сервер трогать нельзя |
| `certbot certonly --standalone` | сам поднимает сервер на порту 80 | веб-сервера нет или он остановлен |
| `certbot certonly` с DNS-плагином | создаёт запись в DNS | нужен `*.example.com` или порт 80 закрыт |

**Wildcard** — сертификат на все поддомены одного уровня, `*.example.com`. Его выдают только после проверки через DNS: владеющий одним сайтом не доказал, что владеет всеми поддоменами. Для Cloudflare это выглядит так (эту команду я не запускал, ей нужна настоящая зона):

```bash
sudo apt install python3-certbot-dns-cloudflare
sudo certbot certonly --dns-cloudflare \
    --dns-cloudflare-credentials /root/.secrets/cloudflare.ini \
    -d example.com -d '*.example.com' \
    --deploy-hook 'systemctl reload nginx'
```

В файле лежит токен API с доступом к вашему DNS, поэтому права на него — `600`. Имя `example.com` указано отдельно, потому что звёздочка его не включает. В Debian есть такие же плагины для Route 53, Google и других. Способ `--manual`, где запись создают руками, сам продлеваться не умеет.

### Ошибки certbot

**`Type: connection ... Connection refused`** или **`Timeout`**. Центр не достучался до порта 80. Отказ означает, что порт никто не слушает, таймаут — что пакеты режет межсетевой экран.

**`Type: unauthorized ... returned 403`** (или `404`). До сервера дошли, но ответ не тот. Или домен указывает на другую машину, или мешает ваш же `location`. Типичный виновник — защита скрытых файлов `location ~ /\. { deny all; }`: папка `.well-known` тоже начинается с точки. С `--nginx` всё работает, с `--webroot` приходит 403. Исключение ставят так:

```nginx
location ^~ /.well-known/acme-challenge/ { }    # ^~ — регулярные выражения не проверять
location ~ /\. { deny all; }
```

**`Could not automatically find a matching server block for www.example.com`**. Сертификат **получен**, но вписать его некуда: нет такого `server_name`. Исправьте конфиг и выполните `sudo certbot install --cert-name www.example.com`. Заново запрашивать не нужно.

**Успех, но открывается стартовая страница Nginx.** Предыдущая ошибка, только в тихом варианте. Если включён сайт `default`, certbot не жалуется, а дописывает блок с вашим именем в него:

```
Successfully deployed certificate for www.example.com to /etc/nginx/sites-enabled/default
```

Читайте, в какой файл попал сертификат. Увидели `default` — значит, в `server_name` вашего сайта опечатка.

**`too many ...`, код 429 или 503**. Сработали [ограничения Let's Encrypt](https://letsencrypt.org/docs/rate-limits/). Два из них встречаются чаще всего: пять неудачных проверок одного имени в час и пять одинаковых сертификатов за неделю. Второе ловят те, кто раз за разом удаляет и выпускает заново. Поэтому пробуют на тестовом сервере, с ключом `--test-cert` или `--dry-run`: лимиты там гораздо выше, правда, браузеры таким сертификатам не доверяют.

### Добавить имя, удалить сертификат

Чтобы добавить поддомен, перечислите **все** имена, старые и новое:

```bash
sudo certbot --nginx --expand -d example.com -d www.example.com -d blog.example.com
```

С удалением осторожнее. `certbot delete` убирает файлы, но не строки из конфигурации Nginx:

```bash
sudo certbot delete --cert-name example.com
sudo nginx -t
```

```
[emerg] cannot load certificate "/etc/letsencrypt/live/example.com/fullchain.pem": ... No such file or directory
```

Самое неприятное, что сайт при этом **продолжает работать**: сертификат остался в памяти. Поломка проявится при следующем перезапуске, возможно, через месяц, когда сервер перезагрузят ради обновлений. И не поднимутся **все** сайты, а не только этот. Правильный порядок: убрать `ssl_certificate` из конфигурации или выключить сайт, выполнить `nginx -t` и `reload`, и только потом удалять сертификат.

---

## 6. Nginx на хосте и в контейнере

До сих пор Nginx стоял прямо на сервере (на **хосте** — машине, где работают контейнеры). Его так же часто запускают в Docker. Программа та же, директивы те же. Меняется окружение: у контейнера свои файлы, своя сеть и свой жизненный цикл. Основы Docker — в [[devops/docker|docker]], здесь только то, что касается Nginx.

| | На хосте (пакет Debian) | В контейнере (образ `nginx`) |
|---|---|---|
| кто запускает | systemd | Docker |
| применить настройки | `systemctl reload nginx` | `docker exec web nginx -s reload` |
| где конфигурация | `/etc/nginx` на диске сервера | внутри образа, свою подключают снаружи |
| файлы сайтов | `sites-available`, `sites-enabled` | только `conf.d/*.conf` |
| `proxy_params` | есть | нет, `include proxy_params` не сработает |
| журналы | файлы в `/var/log/nginx` | `docker logs web` |
| `127.0.0.1` | сервер | **сам контейнер** |
| обновление | `apt upgrade` | новый образ и новый контейнер |
| certbot | `certbot --nginx` | отдельный контейнер или хост |
| два экземпляра | мешают друг другу | живут рядом |

Почти все отличия следуют из одного: контейнер видит **своё**. Разберём те, на которых спотыкаются.

### Запуск и настройки

```bash
docker run -d --name web --restart unless-stopped \
    -p 80:80 \
    -v ./conf.d:/etc/nginx/conf.d:ro \
    -v ./html:/usr/share/nginx/html:ro \
    nginx:1.30
```

`-p 80:80` связывает порт сервера (слева) с портом контейнера (справа). `-v` показывает контейнеру папку с хоста, `:ro` запрещает в неё писать.

Редактировать файлы внутри контейнера бессмысленно: при следующей замене контейнера правки исчезнут. Правьте на хосте и просите Nginx перечитать:

```bash
docker exec web nginx -t && docker exec web nginx -s reload
```

**Подключайте папку, а не отдельный файл.** Если примонтировать один файл (`-v ./site.conf:/etc/nginx/conf.d/default.conf`), правка может не дойти до контейнера. Многие редакторы, а также `sed -i` и `git pull` не меняют файл, а создают новый и ставят на место старого. Контейнер же привязан к прежнему. Я проверил с `sed -i`: `reload` прошёл без ошибок, но новый адрес не появился, пока контейнер не перезапустили.

Команда запуска в образе — `nginx -g "daemon off;"`. Обычно Nginx уходит в фон, а здесь этого делать нельзя: Docker следит за главным процессом и, когда тот завершается, считает контейнер остановленным.

Журналы в образе — ссылки на стандартный вывод, поэтому их и видно в `docker logs`. Внутри `access.log` читать нечего.

Ещё одно отличие — число worker'ов. `worker_processes auto` считает ядра **сервера**, а не лимит контейнера. На машине с 24 ядрами контейнер с `--cpus 1` запустил 24 worker'а. С переменной `NGINX_ENTRYPOINT_WORKER_PROCESSES_AUTOTUNE=1` стал один.

### `127.0.0.1` внутри контейнера — это не сервер

Самая частая ошибка при переезде. На хосте работало `proxy_pass http://127.0.0.1:8000;`, в контейнере тот же конфиг даёт 502:

```
connect() failed (111: Connection refused) while connecting to upstream, upstream: "http://127.0.0.1:8000/"
```

У контейнера своя сеть и свой `127.0.0.1`. На порту 8000 **внутри контейнера с Nginx** никого нет. Что писать вместо этого, зависит от того, где приложение:

- **В соседнем контейнере.** Нужна общая сеть, тогда имя контейнера или сервиса Compose работает как адрес: `proxy_pass http://app:8000;`.
- **На хосте.** Контейнеру добавляют `--add-host=host.docker.internal:host-gateway` и пишут `proxy_pass http://host.docker.internal:8000;`. Приложение при этом должно слушать адрес моста Docker (обычно `172.17.0.1`). Если оно слушает только `127.0.0.1`, снова будет 502. А если перевести его на `0.0.0.0`, оно станет доступно и из интернета, если порт не закрыт.

Когда имя соседа не находится, Nginx не ждёт, а сразу завершается:

```
[emerg] host not found in upstream "app" in /etc/nginx/conf.d/default.conf:1
```

Обычно это значит, что приложение ещё не запущено или контейнеры в разных сетях. С `restart: unless-stopped` Nginx будет пробовать снова, пока приложение не появится.

Меняется и адрес клиента. При обращении с самого сервера Nginx в контейнере записал в журнал `172.19.0.1`, адрес моста Docker, а не настоящий источник. Для запросов извне обычная установка Docker на Linux адрес сохраняет (проверить это мне было не с чего: нужна вторая машина). Перед тем как включать `limit_req` или блокировку по IP, посмотрите в журнал: если у всех клиентов один адрес, лимит станет общим на всех.

### Два контейнера Nginx на одной машине

Сами по себе они друг другу не мешают. У каждого своё **сетевое пространство имён** (отдельный набор адресов и портов, см. [[devops-sre#1. Контейнеры изнутри|devops-sre]]). Оба слушают порт 80, но это два разных порта 80:

```
web1  172.17.0.2:80
web2  172.17.0.3:80
```

Спор начинается за порт **сервера**, он один. Что получится, зависит от того, как контейнеры запущены:

| Как запущены | Результат |
|---|---|
| без `-p` | работают оба, но доступны только с самого сервера и из других контейнеров |
| `-p 8080:80` и `-p 8081:80` | работают оба, каждый на своём порту |
| оба с `-p 80:80` | второй **не запустится**: `port is already allocated` |
| `-p 80:80`, а на хосте уже есть Nginx | контейнер не запустится: `address already in use` |
| оба с `--network host` | второй завершится: `bind() ... failed (98: Address already in use)` |
| `-p 203.0.113.10:80:80` и `-p 203.0.113.11:80:80` | работают оба, если у сервера два адреса |

Полный текст самой частой ошибки:

```
Error response from daemon: failed to set up container networking: ...
Bind for 0.0.0.0:80 failed: port is already allocated
```

Первый контейнер от этого не страдает. А второй остаётся в списке `docker ps -a` со статусом `Created`: создан, но не запущен. Поэтому повторная команда с тем же именем ответит уже другой ошибкой, что имя занято. Сначала уберите его: `docker rm web2`.

Режим `--network host` отменяет отдельную сеть: контейнер пользуется портами сервера напрямую, `-p` не нужен. Вместе с сетью исчезает и независимость, поэтому два таких контейнера ведут себя как два Nginx, установленных на хост.

### Как двум сайтам жить на одном порту 80

Второй Nginx для этого не нужен. Один Nginx обслуживает сколько угодно доменов, различая их по `server_name` (раздел 4).

Если у каждого проекта всё-таки свой контейнер с Nginx, порты 80 и 443 отдают **одному общему входу**, а он раздаёт запросы по именам:

```
                       ┌─ shop.example.com ─→ контейнер shop (свой Nginx, порт наружу не открыт)
интернет → :80, :443 ──┤
           общий вход  └─ blog.example.com ─→ контейнер blog
```

Входом может быть Nginx на хосте, Nginx в контейнере или [[networking/traefik|Traefik]], который сам находит новые контейнеры.

### Два одинаковых контейнера за общим входом

Другая цель второго контейнера — запас: один обновляется, второй отвечает. Дайте обоим общее имя в сети (`--network-alias web`, в Compose — `docker compose up -d --scale web=2`), и DNS Docker вернёт по нему два адреса. Общий вход распределит запросы:

```nginx
upstream web_pool {
    zone web_pool 64k;      # общая память для всех worker'ов
    server web:80;          # имя превратится в два адреса
}
server {
    listen 80;
    location / { proxy_pass http://web_pool; }
}
```

Строка `zone` кажется необязательной. Вот что вышло на 60 запросах:

| | первый контейнер | второй |
|---|---|---|
| `proxy_pass http://web;` без `zone` | 42 | 18 |
| с `zone` | 30 | 30 |

Без общей памяти каждый worker ведёт очередь сам и начинает её с первого сервера. Worker'ов было 24, запросов мало, поэтому первому досталось больше. При большом потоке перекос сгладится.

Список адресов Nginx узнаёт при загрузке. Я добавил третий контейнер, и он не получал ничего, пока не выполнил `reload`. Начиная с версии 1.27.3 список можно обновлять на ходу (в Debian 13 версия старше, там этого нет):

```nginx
resolver 127.0.0.11 valid=2s;        # DNS-сервер Docker
upstream web_pool {
    zone web_pool 64k;
    server web:80 resolve;           # перечитывать адреса
}
```

С `resolve` остановленный контейнер исчез из раздачи сам. Без него Nginx продолжает стучаться по старому адресу, и первый такой запрос ждёт весь `proxy_connect_timeout`, по умолчанию минуту. Со значением `1s` он занял секунду, а следующие — меньше миллисекунды: Nginx запомнил, что сервер не отвечает.

Чего второй контейнер **не** даёт:

- **Скорости.** Один Nginx и так занимает все ядра своими worker'ами.
- **Защиты от поломки сервера.** Оба контейнера на одной машине и упадут вместе с ней. Общий вход тоже один.
- **Общего состояния.** Счётчики `limit_req` и кэш у каждого свои. При лимите 10 запросов в секунду два контейнера вместе пропустят до 20.

### HTTPS, когда Nginx в контейнере

`certbot --nginx` с хоста не подойдёт: он ищет Nginx и его конфигурацию рядом с собой. Проверку проводят способом `webroot`, а certbot запускают отдельным контейнером с общими томами:

```yaml
# compose.yaml
services:
  nginx:
    image: nginx:1.30
    restart: unless-stopped
    ports: ["80:80", "443:443"]
    volumes:
      - ./conf.d:/etc/nginx/conf.d:ro
      - letsencrypt:/etc/letsencrypt:ro
      - webroot:/var/www/certbot:ro

  certbot:
    image: certbot/certbot
    profiles: ["tools"]              # не запускать вместе с остальными
    volumes:
      - letsencrypt:/etc/letsencrypt
      - webroot:/var/www/certbot

volumes:
  letsencrypt:
  webroot:
```

Certbot кладёт файл с ответом в `webroot`, Nginx отдаёт его центру сертификации. Готовый сертификат появляется в `letsencrypt`, и Nginx его оттуда читает. Подключать нужно всю папку `/etc/letsencrypt`: в `live` лежат ссылки на `archive`, и без второй папки они никуда не ведут.

Есть сложность с первым запуском. Nginx с блоком `listen 443 ssl` не стартует без сертификата, а сертификат не получить без работающего Nginx. Поэтому идут в два шага. Сначала в `conf.d/example.com.conf` только порт 80:

```nginx
server {
    listen 80;
    server_name example.com;
    location /.well-known/acme-challenge/ { root /var/www/certbot; }
    location / { return 301 https://$host$request_uri; }
}
```

```bash
docker compose up -d nginx
docker compose run --rm certbot certonly --webroot -w /var/www/certbot -d example.com
```

Затем дописывают второй блок и перечитывают конфигурацию:

```nginx
server {
    listen 443 ssl;
    http2 on;
    server_name example.com;
    ssl_certificate     /etc/letsencrypt/live/example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/example.com/privkey.pem;
    location / {
        proxy_pass http://app:8000;      # app — ваш сервис в том же compose.yaml
        proxy_set_header Host              $host;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Продление теперь на вас: таймера внутри этих контейнеров нет. На хосте по расписанию, раз в сутки, запускают две команды:

```bash
docker compose run --rm certbot renew
docker compose exec -T nginx nginx -s reload     # -T: без терминала, иначе из cron не сработает
```

Вторая обязательна. Certbot живёт в своём контейнере и перезагрузить Nginx в соседнем не может. На проверке так и вышло: после `renew` сайт продолжал отдавать старый сертификат, после `reload` — новый.

### Что выбрать

- **Nginx на хосте, приложения в контейнерах.** Хорошее начало для одного сервера с несколькими проектами. Работает `certbot --nginx`, общий вход один. Порты приложений публикуют только на `127.0.0.1` (`-p 127.0.0.1:8000:8000`), и конфиг из раздела 4 подходит без изменений.
- **Всё в Compose.** Удобно, когда проект должен целиком подниматься одной командой на любой машине. Порт приложения можно вообще не публиковать: Nginx обратится к нему по имени. Продление сертификатов настраиваете сами.
- **Traefik или [[networking/caddy|Caddy]] вместо Nginx.** Стоит рассмотреть, если контейнеры часто появляются и исчезают: сертификаты и маршруты они ведут сами.

Опубликованный порт контейнера **обходит `ufw`**. `-p 8000:8000` открывает приложение всему интернету, даже если `ufw` этот порт запрещает. Почему так, разобрано в [[network-internals#12.1. Почему ufw не защищает опубликованные порты|network-internals]].

---

## 7. Структура конфигурации и наследование

```nginx
# main-контекст: настройки процесса
user nginx;
worker_processes auto;

events { ... }                  # параметры обработки соединений

http {                          # всё про HTTP
    upstream app { ... }        # группа backend-серверов
    server {                    # виртуальный сервер: порт + домен
        listen 443 ssl;
        server_name api.example.com;
        location /api/ { ... }  # правила для путей URL
    }
}
```

Вложенность отвечает на вопрос «к чему это относится». Снаружи — весь процесс, глубже — всё HTTP, ещё глубже — один сайт, в середине — часть адресов. Настройка действует вниз, пока её не переопределят, и дальше начинается самое интересное.

**Наследование директив** — частый источник ошибок: директивы наследуются из внешнего блока во вложенный, **только если** во вложенном нет ни одной директивы с тем же именем. Особенно коварно для `add_header`:

```nginx
server {
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options nosniff always;
    location /api/ {
        add_header X-Api-Version 2;   # ВСЕ заголовки из server здесь ПРОПАЛИ — остался только этот
    }
}
```

Интуиция подсказывает, что заголовки складываются: три от сервера плюс один свой. На деле Nginx рассуждает иначе: «в этом блоке есть свой список `add_header`? Тогда беру его, а внешний не нужен». Это не дополнение, а **замена**. Опасность в том, что ничего не ломается: страница открывается, исчезла только защита, и увидеть это можно, лишь посмотрев заголовки ответа.

Блок, добавивший один свой `add_header`, теряет все унаследованные. Решение — повторять нужные заголовки или вынести их в файл и подключать `include` в каждом блоке. Без флага `always` `add_header` добавляет заголовок только к 2xx/3xx, но не к ошибкам 4xx/5xx — для заголовков безопасности нужен `always`.

---

## 8. Выбор server-блока

Nginx выбирает `server` по паре «адрес:порт из `listen`» + «заголовок `Host` из `server_name`». Если ни один `server_name` не подошёл — используется `default_server` для этого порта. Хорошая практика — явный default, отклоняющий запросы с неизвестным `Host` (сканеры и боты ходят по IP):

```nginx
server {
    listen 443 ssl default_server;
    ssl_reject_handshake on;   # для HTTPS: не отдавать сертификат на неизвестные имена
}
server {
    listen 80 default_server;
    return 444;                # код Nginx: закрыть соединение без ответа
}
```

Что было бы без этих двух блоков? Nginx не отказывает незнакомому имени, а отдаёт его **первому** описанному серверу. Кто-то направит на ваш IP свой домен, и сайт откроется под чужим именем. А сканер, пришедший просто по адресу, получит ваш сертификат и узнает из него, какие домены здесь живут.

---

## 9. Порядок выбора location

Правила сопоставления пути с `location` неочевидны и их спрашивают на собеседованиях:

| Синтаксис | Тип | Приоритет |
|---|---|---|
| `location = /health` | точное совпадение | 1 — совпало, поиск закончен |
| `location ^~ /static/` | префикс, отключающий регулярки | 2 — если это самый длинный префикс, регулярки не проверяются |
| `location ~ \.php$` / `~*` | регулярное выражение (`~*` — без учёта регистра) | 3 — проверяются **в порядке записи**, побеждает первое |
| `location /api/` | обычный префикс | 4 — самый длинный, если регулярки не сработали |

Алгоритм: Nginx находит самый длинный совпавший префикс и запоминает. Если это `=` — готово. Если `^~` — готово. Иначе проверяет регулярки по порядку; первая совпавшая побеждает, иначе берётся запомненный префикс.

Полезно проговорить это на примере. Запрос `/static/app.js`. Самый длинный префикс — `/static/`, и у него стоит `^~`, поэтому поиск закончен, регулярное выражение для `.js` даже не проверяют. Теперь запрос `/api/export.js`. Самый длинный префикс `/api/` обычный, и Nginx идёт смотреть регулярные выражения. Находит `\.(js|css)$` — и отдаёт запрос **туда**, а не в приложение. Порядок строк в файле при этом важен только для регулярных выражений.

```nginx
location = /health      { return 200 "ok"; }          # только ровно /health
location ^~ /static/    { root /var/www; }            # статика: регулярки ниже не перехватят .js отсюда
location ~* \.(js|css)$ { expires 30d; }              # любые .js/.css вне /static/
location /api/          { proxy_pass http://app; }    # всё, что начинается с /api/
location /              { proxy_pass http://frontend; }
```

---

## 10. proxy_pass и слэш в конце

Классическая ловушка: наличие пути (хотя бы `/`) в `proxy_pass` меняет путь, который получит приложение.

```nginx
location /api/ { proxy_pass http://app;  }   # без пути: приложение получит /api/users (как есть)
location /api/ { proxy_pass http://app/; }   # с "/": /api/ ЗАМЕНЯЕТСЯ на / — приложение получит /users
```

Правило формулируется коротко: **есть после имени сервера хоть что-то — путь заменяется, нет ничего — передаётся как есть**. Один символ, и никакого предупреждения. Симптом всегда одинаков: приложение отвечает `404`, а в его журнале адрес без `/api` или, наоборот, с лишним.

Если приложение живёт под префиксом (`/api`), а прокси его отрезает, FastAPI нужно сказать об этом: `FastAPI(root_path="/api")` или `uvicorn --root-path /api`, иначе `/docs` сошлётся на неверные адреса OpenAPI.

---

## 11. Полный production-пример

```nginx
upstream app {
    least_conn;                                  # туда, где меньше активных соединений
    server 10.0.11.10:8000 max_fails=3 fail_timeout=30s;
    server 10.0.11.11:8000 max_fails=3 fail_timeout=30s;
    keepalive 32;                                # держать до 32 простаивающих соединений к upstream
}

server { listen 80; server_name api.example.com; return 301 https://$host$request_uri; }

server {
    listen 443 ssl;
    http2 on;
    server_name api.example.com;

    ssl_certificate     /etc/letsencrypt/live/api.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/api.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:SSL:10m;

    server_tokens off;                           # не раскрывать версию Nginx
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options nosniff always;
    location ~ /\. { deny all; }                 # не отдавать .git, .env и прочие dot-файлы

    client_max_body_size 10m;                    # больше — ответ 413
    client_body_timeout 10s;                     # защита от медленной отправки тела (slowloris)

    gzip on;
    gzip_types application/json text/css application/javascript;
    gzip_min_length 1024;

    location /api/ {
        proxy_pass http://app;
        proxy_http_version 1.1;                  # keepalive к upstream — только с HTTP/1.1...
        proxy_set_header Connection "";          # ...и без "Connection: close"
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Request-ID      $request_id;   # уникальный ID — в логи приложения, см. [[backend/fastapi|fastapi]]
        proxy_connect_timeout 3s;
        proxy_read_timeout    30s;               # дольше — ответ 504
        proxy_send_timeout    30s;
    }

    location /static/ {
        alias /var/www/static/;                  # статику отдаёт сам Nginx, без Python
        expires 30d;
        access_log off;
    }
}
```

Про `keepalive` в upstream и `proxy_http_version 1.1` с `Connection ""`: без них Nginx открывает **новое TCP-соединение к приложению на каждый запрос** — лишние задержки и тысячи соединений в TIME_WAIT (см. [[networking/networking|networking]]). При этом keep-alive таймаут приложения должен быть **больше**, чем `keepalive_timeout` у Nginx, иначе случайные 502 из-за гонки при закрытии соединения.

Прочитаем пример сверху вниз. `upstream` — два приложения и пул готовых соединений к ним. Первый `server` существует только затем, чтобы отправить всех с HTTP на HTTPS. Второй принимает шифрованные запросы и делит их: `/static/` отдаёт сам с диска, `/api/` передаёт приложению.

Группа `proxy_set_header` восстанавливает то, что приложение иначе не узнало бы. Для него клиент — это Nginx: и адрес не тот, и схема `http`, и имя сайта внутреннее. Четыре строки возвращают правду.

Три таймаута отвечают на разные вопросы. Подключение — «жив ли сервер?», три секунды для соседней машины и так щедро. Чтение — «сколько мы готовы ждать ответ?», и это число должно быть согласовано с тем, что ждёт клиент.

---

## 12. Балансировка нагрузки

```nginx
upstream app {
    # по умолчанию round robin; альтернативы:
    # least_conn;                     # к серверу с наименьшим числом активных соединений
    # ip_hash;                        # клиент привязан к серверу по IP
    # hash $request_uri consistent;   # консистентное хэширование, см. [[architecture/distributed-systems|distributed-systems]]
    server 10.0.11.10:8000 weight=3;                       # в 3 раза больше запросов
    server 10.0.11.11:8000;
    server 10.0.11.12:8000 backup;                         # только если остальные недоступны
    server 10.0.11.13:8000 max_fails=3 fail_timeout=30s;   # 3 ошибки за 30 с — исключить на 30 с
}
```

Как выбирать? Если все запросы примерно одинаковы, хватает очереди по кругу. Если одни отвечают за миллисекунды, а другие за секунды, по кругу кому-то достанется несколько тяжёлых подряд, и лучше `least_conn`. `ip_hash` выбирают, когда состояние лежит в памяти приложения, но правильнее убрать его оттуда: при уходе одного сервера его клиенты всё равно потеряют сессии.

- **Пассивные health checks** (`max_fails`/`fail_timeout`) — сервер исключается только после того, как на нём **уже упали реальные запросы** клиентов. Активные проверки (периодический запрос к `/health`) в бесплатном Nginx отсутствуют — они есть в Nginx Plus, Traefik ([[networking/traefik|traefik]]), Caddy ([[networking/caddy|caddy]]), HAProxy, облачных балансировщиках.
- **Повтор на другом сервере** (`proxy_next_upstream`): по умолчанию при ошибке соединения или таймауте Nginx повторяет запрос на следующем сервере. **Неидемпотентные** `POST`/`PATCH` по умолчанию не повторяются (с 1.9.13): если первый сервер обработал запрос, но не ответил, повтор создал бы второй заказ (см. [[backend/api|api]]).

```nginx
proxy_next_upstream error timeout http_502 http_503;
proxy_next_upstream_tries 2;       # иначе повторы умножают нагрузку при общей аварии
```

Ограничение в две попытки кажется излишней осторожностью, пока не представишь общую аварию. База не отвечает, все три приложения висят. Каждый запрос пройдёт по кругу, и нагрузка на больных утроится ровно тогда, когда им хуже всего.

---

## 13. Буферизация: защита приложения от медленных клиентов

По умолчанию (`proxy_buffering on`) Nginx быстро забирает **весь** ответ приложения в свои буферы (большой — во временный файл) и освобождает соединение с upstream. Медленному клиенту ответ отдаёт уже сам Nginx. Так же буферизуется тело входящего запроса (`proxy_request_buffering on`): приложение получает запрос целиком.

Почему это критично для Python: у приложения мало воркеров, соединений к БД и потоков (см. [[backend/fastapi|fastapi]]). Без буферизации медленный клиент держал бы воркер всё время закачки. Сотня таких — и сервис занят раздачей, а не работой. Медленная отправка запроса — основа атаки **slowloris**.

Представьте прокси как почтовое отделение. Приложение за секунду отдаёт готовую посылку и берётся за следующую. Дальше отделение ждёт получателя сколько угодно, ему это ничего не стоит. Без него курьер сам стоял бы у двери каждого клиента с медленным интернетом.

Буферизацию **отключают** для потоковых ответов (SSE, стриминг, см. [[backend/api|api]]), иначе клиент получит всё одним куском в конце:

```nginx
location /api/events {
    proxy_pass http://app;
    proxy_buffering off;               # отдавать клиенту сразу по мере поступления
    proxy_read_timeout 1h;             # соединение долгоживущее
}
```

Ответ, который создаётся частями, для буфера выглядит как обычный, только медленный: Nginx честно накапливает его, чтобы отдать целиком. Человек вместо бегущих слов видит паузу, а потом весь текст сразу. Время чтения тоже поднимают: между событиями тишина может длиться минутами, а обычный таймаут счёл бы это поломкой.

Приложение может отключить буферизацию для одного ответа заголовком `X-Accel-Buffering: no`, без правки конфига.

---

## 14. WebSocket

WebSocket начинается как HTTP-запрос с заголовками `Upgrade: websocket` и `Connection: Upgrade` (см. [[backend/api|api]]). Это hop-by-hop заголовки: прокси по умолчанию не передаёт их дальше, поэтому передают явно:

```nginx
map $http_upgrade $connection_upgrade {    # вычислить переменную по значению другой
    default upgrade;
    ''      close;
}

location /ws/ {
    proxy_pass http://app;
    proxy_http_version 1.1;
    proxy_set_header Upgrade    $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
    proxy_read_timeout 1h;                 # иначе простой закроется через 60 с по умолчанию
}
```

Конструкция `map` — это таблица соответствий: слева значение одной переменной, справа то, что получит другая. Прислал клиент заголовок `Upgrade` — отвечаем `upgrade`. Не прислал — `close`. Благодаря ей один `location` обслуживает и обычные запросы, и WebSocket.

---

## 15. Кэширование ответов

```nginx
proxy_cache_path /var/cache/nginx levels=1:2 keys_zone=api_cache:10m max_size=1g inactive=10m;

location /api/catalog/ {
    proxy_pass http://app;
    proxy_cache api_cache;
    proxy_cache_key "$scheme$host$request_uri";
    proxy_cache_valid 200 5m;
    proxy_cache_use_stale error timeout updating http_500 http_502 http_503;  # приложение упало — отдать устаревшую копию
    proxy_cache_lock on;                              # при промахе в приложение идёт ОДИН запрос, остальные ждут
    add_header X-Cache-Status $upstream_cache_status always;  # HIT/MISS/STALE — при отладке
}
```

- `proxy_cache_lock` — защита от **cache stampede** (см. [[backend/performance#4. Кэширование быстро, но с ловушками|performance]]): популярная запись истекла — сотни запросов не идут в приложение разом.
- `proxy_cache_use_stale` — устаревшее лучше ошибки: каталог откроется во время сбоя приложения.
- **Никогда** не кэшировать персональные ответы в общем кэше: ключ выше не содержит пользователя, и чужой профиль отдастся всем. Nginx по умолчанию не кэширует ответы с `Set-Cookie` и учитывает `Cache-Control: private`/`no-store` — приложение должно их правильно ставить (см. [[backend/api|api]]).

Как это выглядит на цифрах, измерено в [[backend/http#Лавина|http]]: 50 одновременных запросов на устаревшую копию без замка целиком дошли до приложения, с замком и отдачей старой копии — один. Там же показано, как забытый `private` отдаёт чужой профиль.

---

## 16. Rate limiting

```nginx
limit_req_zone $binary_remote_addr zone=api_limit:10m rate=10r/s;   # 10 запросов/с на IP
limit_req_zone $binary_remote_addr zone=login_limit:10m rate=5r/m;  # логин — 5 в минуту (защита от перебора)

location /api/ {
    limit_req zone=api_limit burst=20 nodelay;   # всплеск до 20 сверх лимита без задержки
    limit_req_status 429;                        # по умолчанию 503 — 429 правильнее (см. [[backend/api|api]])
    proxy_pass http://app;
}
location = /api/auth/login {
    limit_req zone=login_limit burst=5;
    limit_req_status 429;
    proxy_pass http://app;
}
```

- Алгоритм — **leaky bucket**. `burst` — размер ведра (сколько накопить сверх лимита), `nodelay` — обрабатывать всплеск сразу.
- `limit_conn` — лимит **одновременных соединений** с адреса.
- Лимиты считаются **на каждом** сервере с Nginx отдельно. Для глобального лимита на кластер или по API-ключу нужен Redis на уровне приложения/шлюза (см. [[architecture/system-design|system-design]]).

Разберём `rate=10r/s burst=20`. Без `burst` Nginx понимает «десять в секунду» буквально: один запрос каждые сто миллисекунд, и второй, пришедший через десять, уже отклонён. Но браузер, открывая страницу, посылает их пачкой. `burst` разрешает накопить двадцать лишних. Дальше выбор: без `nodelay` они выстроятся в очередь и будут отпускаться по одному, с ним — пройдут сразу, а место в ведре освобождается постепенно.

Для входа разница намеренная: `nodelay` нет, поэтому подбор пароля ещё и замедляется.

---

## 17. Реальный IP клиента за балансировщиком

Если перед Nginx стоит облачный балансировщик, `$remote_addr` — адрес балансировщика. Модуль `realip` восстанавливает адрес клиента, но доверяет заголовку **только от известных прокси**:

```nginx
set_real_ip_from 10.0.0.0/16;          # адреса балансировщиков, которым доверяем
real_ip_header X-Forwarded-For;
real_ip_recursive on;                  # пропустить доверенные в цепочке, взять первый недоверенный
```

Читается конфигурация как правило доверия: «если соединение пришло из этой подсети, верь написанному в заголовке». Пришло из другой — заголовок игнорируется, что бы в нём ни стояло. `recursive` нужен, когда посредников несколько: Nginx идёт по списку справа налево, пропускает своих и останавливается на первом чужом. Подробнее о подделке — в [[backend/http#8. За прокси кто к нам пришёл|http]].

Доверять `X-Forwarded-For` от любого источника нельзя: клиент сам пришлёт `X-Forwarded-For: 1.2.3.4` и обойдёт лимиты по IP (см. [[devops/devops|devops]]). То же в приложении: `uvicorn --proxy-headers --forwarded-allow-ips=<адрес Nginx>`.

---

## 18. X-Accel-Redirect: приложение проверяет права, Nginx отдаёт файл

Отдавать большой приватный файл через Python медленно и занимает воркер. Решение — приложение проверяет права и отвечает **пустым** ответом со специальным заголовком, а файл отдаёт Nginx:

```nginx
location /protected/ {
    internal;                          # снаружи недоступно — только через X-Accel-Redirect
    alias /var/files/;
}
```

```python
@app.get("/invoices/{invoice_id}/download")
def download_invoice(invoice_id: int, user: CurrentUser, db: DbSession):
    invoice = db.get(Invoice, invoice_id)
    if invoice is None or invoice.user_id != user.id:      # проверка прав — в приложении (см. [[security/security|security]] про IDOR)
        raise HTTPException(404)
    return Response(headers={"X-Accel-Redirect": f"/protected/invoices/{invoice.file_name}"})
```

Проследим обмен. Клиент просит счёт. Nginx передаёт запрос приложению. Оно проверяет, что счёт принадлежит этому человеку, и отвечает двумя словами: «отдай вот этот файл». Nginx видит заголовок, выбрасывает пустой ответ и отправляет файл с диска сам, вместе с поддержкой докачки. Воркер Python занят миллисекунды, даже если файл весит гигабайт.

Слово `internal` — ключевое. Без него любой открыл бы `/protected/...` напрямую, минуя проверку. А имя файла берётся из базы, не из запроса, иначе через `../` попросили бы чужой.

Для файлов в S3 аналог — presigned URL (см. [[devops/cloud|cloud]]).

---

## 19. Логи: где тратится время

```nginx
log_format json_log escape=json '{'
    '"time":"$time_iso8601","request_id":"$request_id","remote_addr":"$remote_addr",'
    '"request":"$request","status":$status,"bytes":$body_bytes_sent,'
    '"request_time":$request_time,'                       # полное время: от первого байта клиента до последнего байта ответа
    '"upstream_addr":"$upstream_addr","upstream_status":"$upstream_status",'
    '"upstream_response_time":"$upstream_response_time"'  # сколько ответ формировало приложение
'}';
access_log /var/log/nginx/access.log json_log;
```

Обычный формат журнала отвечает «кто и что запросил». Здесь добавлены два поля времени, и они превращают журнал в инструмент диагностики. `escape=json` обязателен: кавычка в адресе или заголовке иначе сломала бы запись.

Сравнение двух времён сразу показывает, где проблема:
- большое `upstream_response_time` — медленное приложение (его метрики, БД — см. [[databases/database|database]]);
- большое `request_time` при маленьком `upstream_response_time` — медленный клиент или сеть, приложение ни при чём;
- несколько адресов в `upstream_addr` — запрос повторялся (`proxy_next_upstream`).

JSON-логи удобно отправлять в централизованное хранилище (см. [[devops/logging|logging]]).

---

## 20. Эксплуатация

```bash
nginx -t                  # проверить синтаксис — ВСЕГДА перед перезагрузкой
nginx -s reload           # применить новую конфигурацию без простоя (то же делает systemctl reload nginx)
nginx -T                  # вывести итоговый конфиг со всеми include — для отладки
```

Команду `nginx -T` с большой буквы вспоминают редко, а зря. Конфигурация обычно разбросана по десятку файлов, и спор «какая настройка действует» решается тем, что она печатает **всё вместе**, в том порядке, в каком это видит Nginx.

`reload` плавный: master проверяет новый конфиг и запускает новые worker'ы, старые доживают текущие запросы. Невалидный конфиг — Nginx продолжает со старым. В Docker-образе конфиг часто параметризуют: официальный образ обрабатывает `/etc/nginx/templates/*.template` через `envsubst` при старте.

---

## 21. Подводные камни Nginx

Собрано отдельно — на этом спотыкаются чаще всего:

- **`add_header` затирает унаследованные** (раздел 7). Один `add_header` в `location` убирает все из `server`.
- **Слэш в `proxy_pass`** (раздел 10) молча меняет путь к приложению.
- **Гонка keep-alive** → случайные 502: таймаут простоя у приложения должен быть больше, чем у Nginx (раздел 11).
- **Доверие `X-Forwarded-For` без `set_real_ip_from`** (раздел 17) — обход rate limit и подмена IP в логах.
- **Кэширование персональных ответов** в общем кэше (раздел 15) — утечка чужих данных.
- **DNS кэшируется при старте.** Если `proxy_pass http://app;` указывает на имя (Docker/Kubernetes), Nginx резолвит его **один раз** при загрузке конфига. Контейнер пересоздался с новым IP — Nginx шлёт на старый и даёт 502. Лечится `resolver` + передачей адреса через переменную, чтобы Nginx перечитывал DNS:
  ```nginx
  resolver 127.0.0.11 valid=10s;          # DNS Docker; в Kubernetes — kube-dns
  set $upstream http://app:8000;
  location /api/ { proxy_pass $upstream; }  # переменная заставляет резолвить в рантайме
  ```
- **`$host` против `$http_host` против `$server_name`.** `$host` безопаснее: это имя из строки запроса или из `Host`, в нижнем регистре; на нём строят редиректы.
- **Регулярный `location` перехватывает раньше префиксного.** Файл `.js` в `/static/` уедет в `location ~* \.js$`, если не защитить `/static/` через `^~` (раздел 9).
- **Забытый `try_files` для SPA.** Фронтенд с клиентской маршрутизацией требует `try_files $uri $uri/ /index.html;`, иначе прямой заход на `/orders/42` даёт 404.
- **`client_max_body_size` по умолчанию 1 МБ** → 413 на первой же загрузке файла.
- **`if` — зло.** Внутри `location` директива `if` ведёт себя неожиданно (официальная вики: «if is evil»); почти всегда её заменяют на `try_files`, `map` или отдельный `location`.
- **Копия файла в `sites-enabled`** (раздел 3) — второй такой же сайт: правите один, работает другой.
- **Certbot вписал сертификат в `default`** (раздел 5) — имя не нашлось в `server_name`, но команда завершилась успехом.
- **Удалённый сертификат, на который ссылается конфиг** (раздел 5), — сайт работает до первого перезапуска, потом не поднимается ни один.
- **`proxy_pass http://127.0.0.1` в контейнере** (раздел 6) — это сам контейнер, а не сервер, поэтому 502.
- **Примонтирован один файл конфигурации** (раздел 6) — после правки контейнер видит старую версию; монтируйте папку.
- **Перезагрузка без `nginx -t`** на проде — если конфиг битый, узнаете из упавшего `reload`. Всегда сначала `-t`, в идеале в CI.

---

## Что читать дальше

- Общие понятия и сравнение — [[networking/reverse-proxy|reverse-proxy]]; альтернативы — [[networking/traefik|traefik]], [[networking/caddy|caddy]].
- Сеть под Nginx — [[networking/networking|networking]], [[network-internals]].
- Приложение за ним — [[backend/fastapi|fastapi]], производительность и кэш — [[backend/performance|performance]].
- Порядок изучения — [[roadmap-networking]].

Документация Nginx — одна из подробных среди open source; книга «Nginx HTTP Server» и официальная вики.

---

## Практические задания

1. На чистом Debian (подойдёт виртуальная машина) поставить Nginx, завести два сайта, статический и с приложением за прокси, и открыть каждый через `curl -H 'Host: ...'`. Затем удалить `default` и выяснить, кто отвечает на запрос по IP.
2. Сломать конфигурацию четырьмя способами: убрать `;`, опечататься в директиве, сделать относительную ссылку, оставить `.bak` в `sites-enabled`. Сравнить, что из этого поймает `nginx -t`.
3. Выпустить сертификат на свой домен с `--test-cert`, прочитать изменения в конфиге и пройти `certbot renew --dry-run`. После этого выпустить настоящий.
4. Поставить Nginx перед своим сервисом, настроить TLS, получить по очереди 502, 504, 499 и 413 и объяснить каждый.
5. Воспроизвести пропажу заголовков из-за `add_header` в `location` и починить.
6. Показать разницу `proxy_pass http://app` и `http://app/` на одном эндпоинте.
7. В Docker пересоздать контейнер приложения и поймать 502 из-за закэшированного DNS; исправить через `resolver` + переменную.
8. Включить кэш с `proxy_cache_lock`, обстрелять популярный URL и увидеть по `X-Cache-Status`, что в приложение ушёл один запрос.
9. Настроить JSON-лог и по нему отличить медленное приложение от медленного клиента.
10. Запустить два контейнера Nginx: без `-p`, с разными портами, с одинаковым портом и с `--network host`. Объяснить каждый результат. Затем поставить перед двумя одинаковыми контейнерами третий и сравнить распределение запросов с `zone` и без неё.

## Вопросы для самопроверки

1. Почему один worker Nginx держит тысячи соединений?
2. Почему `add_header` в `location` может убрать заголовки безопасности?
3. Как слэш в `proxy_pass` меняет путь к приложению?
4. Почему без `keepalive` в upstream растёт число соединений в TIME_WAIT?
5. Почему нельзя доверять `X-Forwarded-For` без `set_real_ip_from`?
6. Почему `proxy_pass` на имя контейнера даёт 502 после его пересоздания и как это чинят?
7. Зачем worker'ы работают от `www-data`, а master — от `root`?
8. Чем `sites-available` отличается от `sites-enabled` и почему во второй папке лежат ссылки?
9. Что произойдёт с сайтом при `reload` и при `restart`, если в конфигурации ошибка?
10. Как центр сертификации проверяет, что домен ваш, и почему для этого нужен порт 80?
11. Почему после продления сертификата Nginx нужно перечитать конфигурацию?
12. Почему два контейнера могут одновременно слушать порт 80, но не могут оба получить `-p 80:80`?
13. Почему после переезда Nginx в контейнер `proxy_pass http://127.0.0.1:8000` даёт 502, и что писать вместо этого?
