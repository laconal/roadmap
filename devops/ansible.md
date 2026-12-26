# Ansible на практике

Ansible настраивает серверы: пакеты, пользователей, конфигурацию, сервисы. Вместо инструкции "зайди по SSH и выполни двадцать команд" появляется код, который можно повторить на любом числе машин и который всегда приводит к одному результату. Базовый пример роли и главные принципы — в [[linux/sysadmin#11. Управление конфигурацией Ansible|sysadmin]], здесь — как писать playbook с нуля, управлять переменными и не сломать парк серверов. Каждый термин поясняется в скобках при первом использовании.

---

## 1. Как он работает

```
ваш компьютер или CI  ── SSH ──►  сервер
  inventory: где                    временный Python-модуль → проверка → изменение → JSON-ответ
  playbook: что
```

На сервере не нужен агент, достаточно SSH и Python. Каждая задача вызывает **модуль**, который сначала сравнивает текущее состояние с желаемым и меняет что-то, только если они отличаются. Это **идемпотентность**: повторный запуск безопасен.

| | Terraform | Ansible | Dockerfile |
|---|---|---|---|
| Что описывает | какие ресурсы существуют | что настроено внутри сервера | что лежит в образе |
| Помнит прошлое состояние | да, в state | нет, смотрит на сервер | да, слоями |
| Удаляет лишнее | да, если убрать из кода | нет, нужно явно `state: absent` | образ собирается заново |

Последняя строка таблицы важна: если убрать задачу из playbook, то, что она создала, останется на серверах.

---

## 2. Минимальный проект

```
ansible/
├── ansible.cfg
├── requirements.yml          # коллекции
├── site.yml                  # главный playbook
├── inventory/
│   ├── production/
│   │   ├── hosts.yml
│   │   └── group_vars/
│   │       ├── all.yml
│   │       └── app/
│   │           ├── vars.yml
│   │           └── vault.yml     # зашифрован
│   └── staging/ ...
└── roles/
    ├── base/
    └── orders_api/
        ├── defaults/main.yml     # значения по умолчанию
        ├── tasks/main.yml
        ├── handlers/main.yml
        └── templates/
```

```ini
# ansible.cfg
[defaults]
inventory = inventory/staging
roles_path = roles
interpreter_python = auto_silent

[ssh_connection]
pipelining = true
```

Окружение по умолчанию — staging. Production приходится указывать явно, и случайный запуск не заденет его. `pipelining` заметно ускоряет работу, потому что уменьшает число SSH-операций.

```yaml
# inventory/production/hosts.yml
all:
  children:
    app:
      hosts:
        app-01: { ansible_host: 10.0.1.11 }
        app-02: { ansible_host: 10.0.1.12 }
    db:
      hosts:
        db-01: { ansible_host: 10.0.2.11 }
  vars:
    ansible_user: deploy
```

В облаке список серверов меняется, поэтому используют **динамический inventory**: плагин спрашивает его у API провайдера.

```bash
ansible-inventory --graph
ansible all -m ansible.builtin.ping           # проверка SSH и Python, а не ICMP
ansible app -m ansible.builtin.command -a "uptime"
```

---

## 3. Playbook

```yaml
# site.yml
- name: Базовая настройка всех серверов
  hosts: all
  become: true
  roles:
    - base

- name: Приложение
  hosts: app
  become: true
  serial: 1
  max_fail_percentage: 0
  roles:
    - orders_api
```

- **`become: true`** — выполнять задачи через sudo.
- **`serial: 1`** — по одному серверу за раз. Если первый сломался, `max_fail_percentage: 0` остановит остальные.

```yaml
# roles/orders_api/defaults/main.yml
orders_api_version: "1.4.2"
orders_api_port: 8000
orders_api_user: orders
```

```yaml
# roles/orders_api/tasks/main.yml
- name: Создать системного пользователя
  ansible.builtin.user:
    name: "{{ orders_api_user }}"
    system: true
    shell: /usr/sbin/nologin

- name: Создать каталог конфигурации
  ansible.builtin.file:
    path: /etc/orders
    state: directory
    owner: root
    group: "{{ orders_api_user }}"
    mode: "0750"

- name: Записать переменные окружения
  ansible.builtin.template:
    src: env.j2
    dest: /etc/orders/env
    owner: root
    group: "{{ orders_api_user }}"
    mode: "0640"
  no_log: true
  notify: Restart orders-api

- name: Записать конфигурацию Nginx
  ansible.builtin.template:
    src: nginx.conf.j2
    dest: /etc/nginx/conf.d/orders.conf
    mode: "0644"
  notify: Reload nginx

- name: Проверить конфигурацию Nginx целиком
  ansible.builtin.command: nginx -t
  changed_when: false

- name: Применить накопленные изменения сейчас
  ansible.builtin.meta: flush_handlers

- name: Дождаться готовности приложения
  ansible.builtin.uri:
    url: "http://127.0.0.1:{{ orders_api_port }}/health/ready"
  register: orders_api_health
  until: orders_api_health.status == 200
  retries: 15
  delay: 2
```

```yaml
# roles/orders_api/handlers/main.yml
- name: Restart orders-api
  ansible.builtin.systemd_service:
    name: orders-api
    state: restarted
    daemon_reload: true

- name: Reload nginx
  ansible.builtin.systemd_service:
    name: nginx
    state: reloaded
```

- **Handler** выполняется один раз в конце, и только если хотя бы одна задача что-то изменила. `flush_handlers` запускает их раньше, чтобы проверить уже новую версию.
- **Ожидание готовности** вместе с `serial: 1` даёт простую постепенную выкатку: неработающая версия не уйдёт дальше первого сервера.
- **Если задача упала до handler'а**, перезапуск не произойдёт, а при следующем запуске файл уже "не изменился". Флаг `--force-handlers` выполняет накопленные handlers даже при ошибке.

---

## 4. Шаблоны и переменные

Шаблоны пишут на **Jinja2**:

```jinja
# {{ ansible_managed }}
upstream orders {
{% for host in groups['app'] %}
    server {{ hostvars[host].ansible_host }}:{{ orders_api_port }};
{% endfor %}
}
```

Приоритет переменных в упрощённом виде, от слабого к сильному:

```
defaults роли → group_vars/all → group_vars/группа → host_vars → vars в playbook → vars роли → --extra-vars
```

Поэтому настраиваемые значения кладут в `defaults/`, а не в `vars/` роли: второе почти невозможно переопределить. Имена начинают с имени роли, потому что пространство имён общее.

**Факты** — сведения о сервере, которые Ansible собирает в начале: `ansible_facts['distribution']`, `ansible_facts['memtotal_mb']`.

```yaml
- name: Установить пакеты
  ansible.builtin.apt:
    name: [nginx, chrony]
    state: present
    update_cache: true
    cache_valid_time: 3600
  when: ansible_facts['os_family'] == 'Debian'

- name: Создать пользователей
  ansible.builtin.user:
    name: "{{ item.name }}"
    groups: "{{ item.groups }}"
    append: true
  loop: "{{ base_users }}"
  loop_control:
    label: "{{ item.name }}"
```

### Секреты

```bash
ansible-vault create inventory/production/group_vars/app/vault.yml
ansible-vault edit inventory/production/group_vars/app/vault.yml
ansible-playbook site.yml --ask-vault-pass
```

Удобное соглашение: в зашифрованном файле `vault_db_password`, а в открытом `vars.yml` — `orders_api_db_password: "{{ vault_db_password }}"`. Тогда поиском видно, где переменная определена, без расшифровки.

---

## 5. Безопасный запуск

```bash
ansible-playbook site.yml --syntax-check
ansible-lint
ansible-playbook -i inventory/production site.yml --list-hosts                # кого затронет
ansible-playbook -i inventory/production site.yml --check --diff --limit app-01
ansible-playbook -i inventory/production site.yml --limit app-01
ansible-playbook -i inventory/production site.yml
```

`--check` — предсказание, а не гарантия. Задачи `command` и `shell` в этом режиме пропускаются, а задачи, зависящие от предыдущих изменений, могут упасть. `--diff` показывает содержимое файлов, в том числе секреты, если не задан `no_log`.

Второй запуск подряд должен дать `changed=0`. Это самая простая проверка идемпотентности.

---

## 6. Частые ошибки

- **`shell` вместо модуля.** `shell: useradd ...` упадёт при втором запуске. Если модуля нет, указывают `creates:` или честные `changed_when` и `failed_when`.
- **`mode: 644` без кавычек.** YAML прочитает десятичное число, и права получатся неожиданными. Нужно `"0644"`.
- **Значение, начинающееся с `{{`,** требует кавычек: `name: "{{ user }}"`, иначе это словарь YAML.
- **`yes`, `no`, `on`** в YAML 1.1 — логические значения. Лучше писать `true` и `false`.
- **`ignore_errors: true`** прячет настоящую поломку. Точнее — `failed_when` с условием.
- **`state: latest`** обновляет пакет в непредсказуемый момент.
- **Потеря доступа.** Изменения SSH и межсетевого экрана сначала проверяют на одном сервере, не закрывая рабочую сессию (см. [[linux/sysadmin#SSH hardening|SSH]]).

---

## 7. Нужен ли Ansible, если есть контейнеры

В Kubernetes и управляемых сервисах его роль меньше. Он остаётся полезен там, где есть обычные серверы: базы данных, CI-агенты, сам Docker на виртуальной машине, подготовка узлов и образов через Packer. Если сервер проще пересоздать, чем настроить заново, это тоже хороший вариант (см. [[devops/devops-sre#Управление конфигурацией Ansible|неизменяемая инфраструктура]]).

---

## Практические задания

1. Поднять две виртуальные машины и описать ролью `base` пользователей, SSH, время и обновления.
2. Добиться `changed=0` при втором запуске.
3. Повторить ролями настройку Jenkins из [[01_JENKINS_SETUP]] на чистом сервере.
4. Выкатить заведомо сломанную версию и убедиться, что `serial` остановил её на первом сервере.
5. Зашифровать пароль через Vault и проверить, что он не появляется в выводе с `--diff`.
6. Протестировать роль через Molecule в контейнере.

## Вопросы для самопроверки

1. Чем Ansible отличается от набора bash-скриптов?
2. Что останется на сервере, если удалить задачу из playbook?
3. Когда выполняется handler и когда он может не выполниться?
4. Почему `--check` не гарантирует успех настоящего запуска?
5. Почему значения по умолчанию кладут в `defaults`, а не в `vars`?

**Дальше:** [[github-actions]] или [[gitlab-ci]], чтобы запускать это автоматически.
