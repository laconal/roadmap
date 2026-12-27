# Личный roadmap: backend и смежные направления

База знаний backend-разработчика (основной стек — Python), который хочет понимать систему целиком: сети, Linux, DevOps, базы данных, безопасность и архитектуру. Материалы объясняют, как всё работает "под капотом" и на что обращать внимание на практике. Термины поясняются в скобках при первом упоминании, файлы ссылаются друг на друга через `[[имя-файла]]`.

## С чего начать

**[Карта направлений](roadmaps/README.md)** — маршруты по сетям, Linux, DevOps, базам данных, безопасности, архитектуре и backend: что читать, в каком порядке и что сделать руками, на фундаментальном и продвинутом уровне. Таблицы ниже — каталог самих материалов.

## Backend

| Файл | О чём |
| --- | --- |
| [backend/python.md](backend/python.md) | Указатель: материал о языке теперь в [python/](python/README.md) |
| [backend/fastapi.md](backend/fastapi.md) | DI, middleware, ASGI, request lifecycle, Pydantic v2, auth, async-обработчики, OpenAPI, слои приложения |
| [backend/django.md](backend/django.md) | Django ORM, DRF, Channels, фоновые задачи, транзакции, оптимизация QuerySet |
| [backend/nodejs.md](backend/nodejs.md) | Устройство Node.js: V8, libuv, фазы event loop, микрозадачи, потоки, streams, модули, сравнение с asyncio |
| [backend/api.md](backend/api.md) | Проектирование API: REST, схемы, единый формат ошибок, пагинация с замерами, совместимость и версии, идемпотентность, rate limiting, вебхуки, OAuth2/OIDC, gRPC, GraphQL |
| [backend/http.md](backend/http.md) | HTTP на практике: cookie и SameSite, сессии и CSRF, кэш, ETag и лавина запросов, условная запись, сжатие и Range, пул и таймауты, работа за прокси, CORS, перенаправления |
| [backend/performance.md](backend/performance.md) | Производительность и устойчивость: профилирование (cProfile, py-spy), кэширование (cache-aside, stampede), асинхронные ловушки, таймауты/повторы/предохранитель, нагрузочное тестирование |
| [backend/testing.md](backend/testing.md) | Unit/Integration/E2E, моки и fake'и, pytest, Testcontainers, property-based, contract, нагрузочные тесты |
| [backend/algorithms.md](backend/algorithms.md) | Big-O, структуры данных Python, паттерны задач (хэши, два указателя, окно, бинпоиск, графы, DP), LRU, rate limiter, как решать на интервью |
| [backend/payments.md](backend/payments.md) | Платежи: участники, авторизация и списание, неизвестный исход, вебхуки и outbox, 3-D Secure, PCI DSS, двойная запись, сверка, подписки, чарджбэки |
| [backend/browser.md](backend/browser.md) | Браузер: процессы и песочница, от HTML до пикселей, блокировка отрисовки, event loop, кэш, хранилища и cookie, CSP, Core Web Vitals |
| [backend/frontend.md](backend/frontend.md) | TypeScript и React для backend-разработчика: свой мини-React, ключи и хуки, гонка ответов, типы из OpenAPI, из чего состоит проект, о чём попросит фронтендер |
| [backend/compilers.md](backend/compilers.md) | Компиляторы и интерпретаторы: свой язык с нуля, AST и байт-код, адаптивный CPython, JIT, LLVM и компоновка, типы, память, WebAssembly |
| [backend/llm.md](backend/llm.md) | Языковые модели: токены, внимание, обучение, вызов API, потоки, структурированный вывод, инструменты, RAG, инъекции, стоимость, проверка качества |
| [backend/text-and-time.md](backend/text-and-time.md) | Текст и время: UTF-8 изнутри, графемы, нормализация, подделки имён, сортировка и повреждённые индексы; часы, пояса, переводы стрелок, что хранить, границы суток |
| [backend/regex-search.md](backend/regex-search.md) | Регулярные выражения и поиск: свой движок на автомате, ReDoS, перевёрнутый индекс и BM25 с нуля, полнотекстовый поиск и триграммы в PostgreSQL |
| [backend/files-documents.md](backend/files-documents.md) | Файлы и документы: приём загрузок и чем они опасны, картинки, Excel и CSV, PDF, штрихкоды и QR |
| [backend/localization.md](backend/localization.md) | Локализация: множественное число и gettext, форматы чисел и дат, валюты, выбор языка, письмо справа налево, псевдоперевод |
| [backend/experiments.md](backend/experiments.md) | Флаги функций и A/B-тесты: постепенная выкатка, расчёт размера выборки, значимость и ловушки, как не обмануть себя |
| [backend/rust.md](backend/rust.md) | Rust для Python-разработчика: владение, заимствование, потоки, расширение через PyO3 с замерами, когда переписывать |
| [backend/practice.md](backend/practice.md) | Практические задачи, сквозной пример "система подписок", уровень компонента и уровень системы |

### Порядок изучения

Подробнее — в [маршруте по backend](roadmaps/roadmap-backend.md), остальные направления — в [карте](roadmaps/README.md).

1. **Фундамент**: python → database → networking → fastapi. Без уверенного Python, SQL, понимания сети и asyncio всё остальное строится на песке.
2. **Проектирование**: api → architecture → security.
3. **Системный уровень**: distributed-systems → testing → devops → cloud.
4. **Командная работа**: git → soft-skills.
5. **Проверка себя**: practice. Пройти пример "система подписок" и попробовать спроектировать похожую систему самостоятельно (например, бронирование с оплатой и отменами), отвечая на те же вопросы на каждом шаге.
6. **Подготовка к собеседованию**: system-design — после architecture и distributed-systems; algorithms — **параллельно со всем остальным**, по 1–2 задачи в день: этот навык тренируется регулярностью, а не чтением.

Django и Node.js — по необходимости: если они встречаются на проекте или для сравнения подходов.

## Linux

| Файл | О чём |
| --- | --- |
| [linux/system.md](linux/system.md) | Как устроены GNU, Linux, дистрибутивы и пакеты; загрузка системы; dpkg и apt; доверие и подписи; философия Unix |
| [linux/linux-basics.md](linux/linux-basics.md) | Ядро и системные вызовы, shell, иноды и ссылки, дескрипторы и каналы, права, fork/exec и сигналы, grep/awk/sed, скрипты на Bash, пакеты |
| [linux/linux-filesystem.md](linux/linux-filesystem.md) | Структура каталогов: FHS, `/etc` и drop-in-файлы, `/usr`, `/var`, `/run` и `/tmp`, `/proc`, `/sys`, `/dev`, XDG, куда положить свой сервис, что бэкапить, откуда взялся файл |
| [linux/linux-commands.md](linux/linux-commands.md) | Команды на каждый день: `echo` и `printf`, файлы и поиск, `jq`, `xargs`, `python3 -m ...`, `tar` и `rsync`, SSH-конфигурация, `tmux`, горячие клавиши, опасные команды |
| [linux/linux-diagnostics.md](linux/linux-diagnostics.md) | Наблюдение за системой: `journalctl`, `systemctl`, `htop`, `ps`, `ss`, `lsof`, `strace` — ключи, чтение вывода, типичные ошибки, разбор «сервис не отвечает» |
| [linux/sysadmin.md](linux/sysadmin.md) | Загрузка, systemd, процессы, память, CPU, диски (LVM, RAID, ФС), сеть и netfilter, hardening, SELinux, бэкапы, Ansible, методология диагностики (USE, 60 секунд) |
| [linux/bytes-and-disks.md](linux/bytes-and-disks.md) | Биты и байты, куда "пропадают" гигабайты, устройство HDD и SSD, путь записи и чтения через ядро, что теряется при отключении питания |
| [linux/linux-advanced.md](linux/linux-advanced.md) | Механизмы ядра: цена системного вызова, виртуальная память, epoll и io_uring, планировщик, контейнер руками, eBPF и bpftrace, PAM и LDAP, D-Bus и udev, IPC и PTY, LUKS |
| [linux/os-from-scratch.md](linux/os-from-scratch.md) | Своя ОС с нуля: загрузочный сектор, защищённый режим, прерывания, вытесняющий планировщик, блокировки, отладка в QEMU |
| [linux/ebpf-kernel.md](linux/ebpf-kernel.md) | Сборка и правка ядра Linux, свой модуль и разбор oops, программы eBPF на C: верификатор, libbpf и CO-RE, кто мучает диск, щит от потока пакетов на XDP |
| [linux/x11-wayland.md](linux/x11-wayland.md) | Графика в Linux: DRM/KMS, X11 и Wayland, XWayland, порталы и PipeWire, замены инструментов, графика на сервере и в CI, диагностика |

## Android

| Файл | О чём |
| --- | --- |
| [android/android-internals.md](android/android-internals.md) | Устройство системы: отличия от обычного Linux, загрузка и разделы, Binder, Zygote и lmkd, ART, отрисовка, файлы и APK, версии API |
| [android/android-api.md](android/android-api.md) | Компоненты и Intent, жизненный цикл, корутины, фоновая работа, разрешения, push, связь с backend (идемпотентность, offline-first, токены, старые версии), непубличные API |
| [android/android-security.md](android/android-security.md) | Песочница и SELinux, подпись APK, Keystore, Verified Boot, шифрование, сеть, Play Integrity, проверка своего приложения |
| [android/android-tools.md](android/android-tools.md) | Меню разработчика и скрытые возможности, `adb`, `pm`, `am`, `dumpsys`, `settings`, `logcat`, Perfetto, fastboot, Linux на телефоне |

## Сети

| Файл | О чём |
| --- | --- |
| [networking/networking.md](networking/networking.md) | OSI/TCP-IP, TCP/UDP, DNS, TLS, балансировка, "что происходит, когда вводишь URL", сетевая диагностика, типичные проблемы |
| [networking/network-internals.md](networking/network-internals.md) | Книга: сеть изнутри — физический уровень (медь, оптика, радио), Ethernet и ARP, IP, ICMP и NAT, TCP и UDP изнутри, DHCP, NTP, SSH, FTP, SMTP, TLS и DNS изнутри, путь пакета через ядро, netfilter, iptables, nftables, ufw, Docker и межсетевой экран, разбор инцидента |
| [networking/infrastructure.md](networking/infrastructure.md) | Сети за пределами одного хоста: VLAN, маршрутизация (OSPF, BGP), VPN (WireGuard, IPsec), overlay (VXLAN), anycast, IPv6 подробнее |
| [networking/routing-lab.md](networking/routing-lab.md) | OSPF и BGP на стенде с FRR: обрыв и BFD, политика выбора пути, угон адресов, RPKI, утечка маршрутов, разбор аварий Facebook, Rogers, YouTube |
| [networking/nfc.md](networking/nfc.md) | NFC: питание метки от поля, ISO 14443 и UID, NDEF, режимы телефона (SE и HCE), вызов — ответ, бесконтактная оплата, уроки MIFARE Classic и переход на AES, проверка меток на backend |
| [networking/bluetooth.md](networking/bluetooth.md) | Bluetooth Classic и LE, объявления и GATT, сопряжение и приватность, почему портится звук, путь данных от датчика до backend |
| [networking/wifi-cellular.md](networking/wifi-cellular.md) | Wi-Fi и мобильная связь: диапазоны и поколения, WPA2/WPA3, соты и сон радио, CGNAT, смена сети и QUIC, выводы для backend, диагностика |
| [networking/email.md](networking/email.md) | Электронная почта: MIME, свой SMTP-сервер, очередь и возвраты, SPF, DKIM и DMARC своими руками, почему письма в спаме, отправка из приложения, IMAP, поиск пропавшего письма |
| [networking/video-audio.md](networking/video-audio.md) | Видео и звук: что выбрасывает кодек, типы кадров, сравнение кодеков, HLS и адаптивный поток, прямой эфир, WebRTC, обработка загрузок |
| [networking/video-file.md](networking/video-file.md) | Видеофайл изнутри: разбор MP4 своей программой, как работает перемотка, DTS и PTS, NAL, MKV, MPEG-TS и fMP4, обрыв записи, нарезка без перекодирования |
| [networking/video-codecs.md](networking/video-codecs.md) | Кодирование и декодирование: свой маленький кодек, движение и потери, CRF, preset, битрейт и буфер, как работает декодер, выбор кодека |
| [networking/video-streaming.md](networking/video-streaming.md) | Трансляция: приём, лестница качеств, четыре способа раздать одно видео многим, HLS через CDN с замерами, LL-HLS, ABR, SFU и simulcast, расчёт нагрузки, защита доступа |
| [networking/client-server-communication.md](networking/client-server-communication.md) | Книга: как программы обмениваются данными — HTTP/1.1, 2 и 3, CORS, cURL от и до, форматы данных, REST, RPC (JSON-RPC, gRPC), SOAP, GraphQL, polling, SSE, WebSocket, WebRTC, push, брокеры и MQTT, выбор подхода |
| [networking/reverse-proxy.md](networking/reverse-proxy.md) | Reverse proxy: что это и зачем, задачи любого прокси (буферизация, реальный IP, коды 502/504/499, цепочка таймаутов), сравнение и выбор |
| [networking/nginx.md](networking/nginx.md) | Nginx: установка на Debian, структура папок, создание сайта, HTTPS через certbot, Nginx на хосте и в контейнере; вглубь — архитектура, location и proxy_pass, балансировка, буферизация, кэш, rate limit, X-Accel-Redirect, логи, подводные камни |
| [networking/traefik.md](networking/traefik.md) | Traefik: маршруты из меток, рабочая установка с HTTPS для нескольких проектов, таблица ошибок в метках, middleware и forwardAuth, остановка экземпляров с замерами, файловый провайдер, безопасность, отличия от Nginx |
| [networking/caddy.md](networking/caddy.md) | Caddy: установка, сайт с HTTPS из трёх строк, порядок директив в Caddyfile, хранение сертификатов, остановка экземпляров с замерами, статика, плагины, домены клиентов (on-demand TLS), API, рабочий пример |

## DevOps

| Файл | О чём |
| --- | --- |
| [devops/devops.md](devops/devops.md) | Linux, Docker, CI/CD, Kubernetes, стратегии деплоя, Nginx, мониторинг, трассировка, диагностика |
| [devops/docker.md](devops/docker.md) | Контейнеризация: Dockerfile, сети и тома, Compose, безопасность, диагностика, обслуживание |
| [devops/github-actions.md](devops/github-actions.md) | Полный пайплайн, события, секреты и кэш, переиспользование, безопасность, отладка |
| [devops/gitlab-ci.md](devops/gitlab-ci.md) | Полный пайплайн, правила, переменные, сборка образов, свой runner, сравнение с GitHub Actions и Jenkins |
| [devops/terraform.md](devops/terraform.md) | Лаборатория без облака, чтение плана, язык, state, секреты, частые проблемы |
| [devops/ansible.md](devops/ansible.md) | Проект с нуля, inventory, роли, приоритет переменных, Vault, безопасный запуск |
| [devops/kubernetes.md](devops/kubernetes.md) | Развёртывание приложения с нуля, сеть, обновления, данные, Kustomize и Helm, RBAC, схема диагностики |
| [devops/monitoring.md](devops/monitoring.md) | Prometheus, Grafana, Alertmanager: стек, метрики приложения, PromQL, алерты с тестами, дашборды |
| [devops/logging.md](devops/logging.md) | Структурированные логи, сбор через Alloy, Loki и LogQL, выбор хранилища, объём и стоимость |
| [devops/tracing.md](devops/tracing.md) | Распределённая трассировка: спаны и контекст, OpenTelemetry, инструментирование FastAPI, Jaeger и Tempo, OTel Collector, сэмплирование, связка с метриками и логами |
| [devops/platform.md](devops/platform.md) | Платформенный слой: управление секретами (Vault, динамические креды), service mesh (Istio/Linkerd, mTLS), eBPF (Cilium, наблюдаемость, безопасность) |
| [devops/service-mesh.md](devops/service-mesh.md) | Сервис-меш в опытах: Linkerd и Istio ambient, цена посредника, mTLS и доступ, доли и повторы, отказ управляющей части, когда меш не нужен |
| [devops/git.md](devops/git.md) | Ветвление, merge/rebase, code review, Conventional Commits, SemVer, bisect, reflog, pre-commit |
| [devops/git-internals.md](devops/git-internals.md) | Git изнутри: свой мини-Git на Python, объекты, ссылки, индекс, слияние, упаковка, восстановление потерянного |
| [devops/chaos-dr.md](devops/chaos-dr.md) | Отказы и восстановление: проверка гипотез, портящий прокси, восстановление PostgreSQL на момент времени, уровни резерва, сценарий учения |
| [devops/server-images.md](devops/server-images.md) | Образы серверов: cloud-init и Packer на рабочем примере, очистка и проверка образа, конвейер сборки |
| [devops/cloud.md](devops/cloud.md) | Регионы/AZ, IAM, вычисления, VPC, S3, managed-БД, SQS/SNS, секреты, Terraform, стоимость, соответствие AWS / GCP / Yandex Cloud |
| [devops/devops-sre.md](devops/devops-sre.md) | Контейнеры изнутри (namespaces, cgroups), Kubernetes глубже, GitOps, CI/CD и supply chain, Terraform в масштабе, Prometheus/PromQL, SLO и burn rate, инциденты, DR, platform engineering, FinOps |
| [devops/01_JENKINS_SETUP.md](devops/01_JENKINS_SETUP.md) | Пошаговая настройка Jenkins на Debian 13: установка, файрвол, приватный репозиторий GitHub, первый пайплайн, запуск по webhook, ошибки по ходу |
| [devops/02_JENKINS_GUIDE.md](devops/02_JENKINS_GUIDE.md) | Справочник по Jenkins: архитектура, пайплайны, триггеры, секреты, плагины, права доступа, HTTPS и SSH-туннель, агенты, бэкап и обслуживание |

## Базы данных

| Файл | О чём |
| --- | --- |
| [databases/database.md](databases/database.md) | PostgreSQL (SQL, индексы, EXPLAIN, транзакции, MVCC, блокировки, миграции), SQLAlchemy, Redis, NoSQL, репликация, пулы соединений |
| [databases/postgres-ha.md](databases/postgres-ha.md) | Отказоустойчивый PostgreSQL: репликация и переключение руками, split brain, etcd, Patroni, HAProxy, keepalived, повторы в приложении; замеры простоя и потерь при десяти авариях |
| [databases/db-internals.md](databases/db-internals.md) | База данных изнутри: своё хранилище по частям — журнал и тысячи сбоев, страницы, B-дерево, версии строк, LSM, исполнитель запросов; то же самое внутри настоящей PostgreSQL |
| [databases/data-stores.md](databases/data-stores.md) | Хранилище под задачу: OLAP (ClickHouse), поиск (Elasticsearch), векторы (pgvector), time-series, wide-column (Cassandra), шардирование (Citus), polyglot persistence |
| [databases/geodata.md](databases/geodata.md) | Геоданные: координаты и проекции, PostGIS с замерами, R-дерево, geohash и H3, движущиеся объекты, Дейкстра и A*, карты в браузере |
| [databases/dba.md](databases/dba.md) | PostgreSQL изнутри: конфигурация, WAL, VACUUM и wraparound, блокировки, pg_stat_statements, мониторинг, репликация и Patroni, пулинг, безопасные миграции, бэкапы/PITR, обновления; MySQL и OLAP |

## Безопасность

| Файл | О чём |
| --- | --- |
| [security/security.md](security/security.md) | OWASP, инъекции, XSS, CSRF, SSRF, контроль доступа, RBAC в БД, секреты, заголовки, зависимости |
| [security/pentest.md](security/pentest.md) | Методология пентеста: бесплатная домашняя лаборатория, фазы (разведка → перечисление → эксплуатация → повышение прав → пост-эксплуатация), разбор на DVWA, повышение прав в Linux, отчёт |
| [security/pentest-practice.md](security/pentest-practice.md) | Практика пентеста на полигонах: nmap/NSE, hashcat и John, Hydra, sqlmap, Metasploit, aircrack-ng, Burp/ZAP, перебор путей, авторизованная phishing-симуляция — с защитными выводами |
| [security/tools.md](security/tools.md) | Карта инструментов: разведка, сканирование, анализ трафика, тест веб-приложений, подбор и эксплуатация в пентесте, IDS/IPS, сканеры, EDR, threat intelligence, форензика |
| [security/cybersecurity.md](security/cybersecurity.md) | Криптография для инженера, моделирование угроз (STRIDE), программа AppSec, атаки на API/JWT/OAuth, race conditions, smuggling, облако и Kubernetes, IAM и MFA, SIEM и реагирование, supply chain, GRC |

## Архитектура

| Файл | О чём |
| --- | --- |
| [architecture/architecture.md](architecture/architecture.md) | SOLID, Clean/Hexagonal, DDD, паттерны, монолит vs микросервисы, CQRS, multi-tenancy, кэширование |
| [architecture/distributed-systems.md](architecture/distributed-systems.md) | Брокеры, гарантии доставки, retry, DLQ, Saga, Outbox, Circuit Breaker, Celery/Kafka/RabbitMQ |
| [architecture/kafka.md](architecture/kafka.md) | Kafka со стендом из трёх брокеров: журнал, разделы и ключи, отказы, группы, транзакции, хранение, окна и водяные знаки, эксплуатация |
| [architecture/consensus.md](architecture/consensus.md) | Консенсус и репликация: логические часы, кворум, Raft на Python с проверкой сбоями, ограждающие номера, CRDT |
| [architecture/personal-data.md](architecture/personal-data.md) | Персональные данные: что ими считается, минимизация, обезличивание, удаление по запросу, сроки, журналы доступа |
| [architecture/realtime.md](architecture/realtime.md) | Системы реального времени: SSE и WebSocket с замерами, обрывы и догон, медленные клиенты, чат на двух серверах, эфир на толпу, биржа (стакан, журнал, котировки), охота за миллисекундами |
| [architecture/system-design.md](architecture/system-design.md) | План ответа на system design интервью, оценка масштаба, масштабирование и шардирование, разборы: сокращатель ссылок, rate limiter, лента, чат |
| [architecture/system-architecture.md](architecture/system-architecture.md) | Атрибуты качества и компромиссы, C4/arc42/ADR, стили и границы систем, context mapping, Team Topologies, интеграция данных, надёжность, теория очередей (закон Литтла), эволюционная архитектура, build vs buy |
| [architecture/blockchain.md](architecture/blockchain.md) | Блокчейн: криптографические кирпичи, цепочка и неизменяемость, консенсус (PoW/PoS), смарт-контракты, когда он уместен, а когда лишний |
| [architecture/data-architecture.md](architecture/data-architecture.md) | Архитектура данных: DWH, data lake, lakehouse, ETL/ELT и CDC, потоковая обработка (Kafka Streams, Flink), Lambda/Kappa, data mesh |
| [architecture/enterprise-architecture.md](architecture/enterprise-architecture.md) | Корпоративная архитектура: уровни архитектора, TOGAF (ADM), ArchiMate, baseline/target и gap analysis, польза против бюрократии |
| [architecture/seaweedfs.md](architecture/seaweedfs.md) | Разбор реального распределённого хранилища: volume, master, filer, S3, репликация и erasure coding, подводные камни |

## Электроника

| Файл | О чём |
| --- | --- |
| [hardware/CPU.md](hardware/CPU.md) | Процессор: сложение из вентилей, учебный процессор, конвейер, кэши и локальность, предсказание переходов, ложное разделение, SIMD, SMT и vCPU, частота и тепло, как читать характеристики |
| [hardware/ram.md](hardware/ram.md) | Оперативная память: ячейка и регенерация с замером, строки и банки, DDR5 и CL в наносекундах, каналы, большие страницы, ECC и код Хэмминга, HBM, разгон, выбор |
| [hardware/motherboard.md](hardware/motherboard.md) | Материнская плата: питание, чипсет, PCI Express и его узкие места, DMA и прерывания, M.2 и NVMe, от кнопки до загрузчика, UEFI, серверная плата и BMC, поиск неисправностей |
| [hardware/GPU.md](hardware/GPU.md) | Видеокарта: графический конвейер своими руками, варпы и расхождение, видеопамять, когда окупается передача, почему на ней работает ИИ, контейнеры и MIG, что на самом деле значит загрузка 100% |
| [hardware/screen-keyboard-sound.md](hardware/screen-keyboard-sound.md) | От нажатия клавиши до точки на экране: сетка клавиш, дребезг, evdev, кадровый буфер, EDID, цвет, из чего складывается задержка; звук: частота, биты, буфер |
| [hardware/power.md](hardware/power.md) | Аккумуляторы и питание: что внутри, почему стареют, кривая зарядки, проценты, USB Power Delivery и кабели, питание сервера |
| [hardware/gps-sensors.md](hardware/gps-sensors.md) | GPS и датчики телефона: сигнал слабее шума, вычисление места, отражения, акселерометр с гироскопом, шаги, что делать с координатами в приложении |
| [hardware/microcontrollers.md](hardware/microcontrollers.md) | Микроконтроллеры: ESP32 и MicroPython, минимум электричества, дребезг и прерывания, I²C, MQTT и связь с backend, батарея, обновление по воздуху |

## Командная работа

| Файл | О чём |
| --- | --- |
| [teamwork/process.md](teamwork/process.md) | Agile и Lean, Scrum (роли, события, артефакты, Definition of Done), Kanban и WIP-лимиты, XP, оценка задач (story points, planning poker, прогнозирование), user stories и разбиение задач, метрики, масштабирование, антипаттерны |
| [teamwork/soft-skills.md](teamwork/soft-skills.md) | Декомпозиция, оценка, решения, техдолг, root cause, design docs/ADR, инциденты, legacy |

## Математика

Серия книг "с нуля и с углублением": каждая начинается с основ, выводит формулы, а не даёт их на веру, и заканчивается упражнениями с ответами. Книги опираются друг на друга, удобный порядок чтения — сверху вниз.

| Файл                                                        | О чём                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| ----------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [math-foundations.md](math/math-foundations.md)             | Дроби, степени, системы счисления, функции, суммы, тригонометрия; логарифмы (свойства, число e, алгоритмы, децибелы, энтропия); векторы и матрицы (преобразования, умножение, определитель, метод Гаусса, обусловленность); базис и ранг, собственные векторы (Фибоначчи, цепи Маркова, PageRank), наименьшие квадраты, SVD и PCA, графика, нейросети, коды Хэмминга                                                                                                                                                                                                                                                                                                                                                                                                         |
| [algebra-complex.md](math/algebra-complex.md)               | Уравнения и опасные преобразования, квадратные уравнения (вывод формулы, дискриминант, Виета, устойчивое вычисление, пересечение луча со сферой), неравенства (метод интервалов, неравенство о средних), многочлены (Горнер и строковые хеши, Безу, интерполяция, разделение секрета Шамира), история кубических уравнений; комплексные числа (арифметика, плоскость, формула Эйлера, корни из единицы, основная теорема алгебры), переменный ток, фракталы, кватернионы                                                                                                                                                                                                                                                                                                     |
| [calculus.md](math/calculus.md)                             | Математический анализ: пределы (ε-δ, непрерывность, бисекция), производные (правила, цепное правило, дуальные числа и автодифференцирование), экстремумы, метод Ньютона; интегралы и основная теорема анализа; ряды и ряды Тейлора (как компьютер вычисляет sin); дифференциальные уравнения (рост, колебания, метод Эйлера, физика в играх, модель эпидемии SIR, хаос); градиент, матрица Якоби, градиентный спуск, обратное распространение ошибки с нуля, интеграл Гаусса                                                                                                                                                                                                                                                                                                 |
| [probability-statistics.md](math/probability-statistics.md) | Вероятность (аксиомы, комбинаторика, парадокс дней рождения и хеш-коллизии, условная вероятность, Монти Холл, формула Байеса и медицинские тесты, спам-фильтр), распределения (биномиальное, Пуассона, экспоненциальное, нормальное, тяжёлые хвосты, перцентили и tail latency), закон больших чисел, Монте-Карло, ЦПТ; статистика (медиана и выбросы, доверительные интервалы, бутстрэп, p-значения и их ловушки, A/B-тесты и размер выборки, регрессия); ГПСЧ и криптостойкие генераторы, Фишер — Йетс, фильтр Блума, HyperLogLog, очереди и закон Литтла, доступность в "девятках"                                                                                                                                                                                        |
| [discrete-math.md](math/discrete-math.md)                   | Логика (импликация, де Морган, булевы схемы и сумматор), кванторы, доказательства (индукция, инварианты циклов, принцип Дирихле и невозможность универсального сжатия), множества и битовые маски, отношения (эквивалентность, частичный порядок), бесконечности Кантора; комбинаторика (шары и перегородки, бином, беспорядки, числа Каталана), рекурренты и основная теорема, динамическое программирование, асимптотика; графы (Эйлер, BFS, DFS, топологическая сортировка, Дейкстра, A\*, Краскал и union-find, потоки, раскраски); машина Тьюринга, проблема остановки, теорема Райса, Гёдель, P vs NP, NP-полнота и SAT-решатели                                                                                                                                       |
| [number-theory-algebra.md](math/number-theory-algebra.md)   | Теория чисел: деление с остатком (и отличия языков), простые числа и их плотность, решето Эратосфена, алгоритм Евклида и Безу, модульная арифметика (переполнение, контрольные цифры Луна, ISBN, IBAN), теоремы Ферма и Эйлера, числа Кармайкла, тест Миллера — Рабина, китайская теорема об остатках, трудные задачи (разложение, дискретный логарифм, алгоритм Шора); абстрактная алгебра: группы (симметрии, кубик Рубика, теорема Лагранжа), кольца и поля, GF(2⁸) и AES, CRC, коды Рида — Соломона (QR, RAID, erasure coding), эллиптические кривые, решётки и постквантовая криптография                                                                                                                                                                               |
| [signals-numerics.md](math/signals-numerics.md)             | Сигналы: синусоиды, ряды Фурье (тембр, явление Гиббса), преобразование Фурье и принцип неопределённости, теорема Котельникова — Шеннона и наложение частот, БПФ с нуля и умножение чисел через БПФ, фильтры и свёртка, сжатие JPEG, MP3 и видео, OFDM, МРТ, Shazam; численные методы: IEEE 754 и ловушки плавающей точки (Patriot, Ariane 5), суммирование Кахана, бисекция, Ньютон, Брент, трапеции и Симпсон, Монте-Карло, ошибки численной производной, RK4, жёсткие уравнения, Верле, итерационные методы, QR-алгоритм, феномен Рунге, сплайны, кривые Безье                                                                                                                                                                                                             |
| [optimization-ml.md](math/optimization-ml.md)               | Оптимизация: ландшафт и выпуклость, градиентный спуск и обусловленность, моменты, Adam, SGD и расписания, метод Ньютона и BFGS, множители Лагранжа, линейное программирование и симплекс-метод, имитация отжига; машинное обучение: линейная и логистическая регрессия (вывод кросс-энтропии из правдоподобия), softmax, метрики (precision, recall, ROC-AUC), переобучение, смещение и разброс, регуляризация L1/L2, нейросети и затухающие градиенты, сеть для XOR с нуля, CNN, эмбеддинги, трансформеры и внимание, температура, k-средних и k-means++, утечки данных                                                                                                                                                                                                     |
| [geometry-topology.md](math/geometry-topology.md)           | Евклид и закон квадрата-куба, конические сечения (антенны, шепчущие галереи, навигация), вычислительная геометрия (ориентация, формула шнурования, точка в многоугольнике, выпуклая оболочка), геометрия на сфере (дуги больших кругов, гаверсинусы, проекция Меркатора), геометрии Лобачевского и Римана, гауссова кривизна и пицца, теория относительности и поправки GPS; топология: эйлерова характеристика, пять правильных многогранников, лента Мёбиуса, бутылка Клейна, теоремы о причёсывании ежа, Брауэра, Борсука — Улама, гипотеза Пуанкаре, узлы, пространства конфигураций роботов, топологический анализ данных                                                                                                                                               |
| [cryptography.md](math/cryptography.md)                     | Криптография: принцип Керкгоффса, стойкость в битах, история (Цезарь, Энигма, одноразовый блокнот), случайность и её провалы; хеш-функции и SHA-256 с нуля (константы из корней простых, раунды, удлинение сообщения), HMAC; хранение паролей: соль, PBKDF2, bcrypt (EksBlowfish), scrypt (ROMix), Argon2id (матрица памяти, BLAKE2b); AES и режимы, AEAD (GCM, ChaCha20-Poly1305), Диффи — Хеллман, RSA, ECDSA, Ed25519, сборка TLS, постквантовые ML-KEM/ML-DSA; продвинутые темы: AES с нуля, RSA-CRT и ослепление, восстановление ключа при повторе k в ECDSA, доказательства с нулевым разглашением (Шнорр, Фиат — Шамир, SNARK/STARK), PAKE (SRP, OPAQUE, WPA3), протокол Signal, гомоморфное шифрование и MPC, побочные каналы, passkeys и TOTP, OpenSSL и Heartbleed |

## Python

| Файл | О чём |
| --- | --- |
| [python/README.md](python/README.md) | Серия из 14 глав для тех, кто уже пишет на Python: язык, коллекции, функции, классы, итераторы, ошибки, типы, asyncio, потоки и GIL, внутренности CPython, пакеты, стандартная библиотека, инструменты, ловушки и версии 3.10–3.15 |

## Go

| Файл | О чём |
| --- | --- |
| [golang/README.md](golang/README.md) | Туториал из 11 глав для тех, кто уже пишет на Python: синтаксис, интерфейсы, ошибки, конкурентность, устройство рантайма, инструменты, ловушки |
