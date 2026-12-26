# Образы серверов: cloud-init и Packer

Новый сервер должен появляться за минуту и быть **таким же**, как остальные. Если для этого кто-то заходит по SSH и вводит команды по памяти, через год каждый сервер уникален, и заменить его страшно. Два инструмента решают задачу с разных сторон: **cloud-init** настраивает машину при первом запуске, **Packer** готовит образ, где всё уже установлено.

Настройка работающих серверов — в [[ansible]], создание машин — в [[terraform]], юниты systemd — в [[linux/sysadmin#2. systemd глубже|sysadmin]]. Всё ниже выполнено: облачный образ Debian 13 загружен в QEMU с KVM, а образ собран Packer 1.16.

---

## 1. Скот, а не питомцы

**Питомец** — сервер с именем, который лечат. **Скот** — сервер с номером, который заменяют. Второе возможно, только если замену можно получить автоматически.

| Подход | Когда ставится ПО | Запуск | Что может пойти не так |
|---|---|---|---|
| пустой образ + настройка при старте | при каждом запуске | минуты | репозиторий недоступен, вышла другая версия |
| **готовый образ** | один раз при сборке | десятки секунд | образ надо пересобирать ради обновлений |
| смешанный | основное в образе, различия при старте | быстро | обычный выбор |

Граница проста: **общее для всех — в образ, своё для каждой машины — в cloud-init**. Имя, ключи, адрес базы, среда — своё. Python, агенты мониторинга, код — общее.

Готовый образ ещё и надёжнее при **автомасштабировании**: когда нагрузка выросла, поздно выяснять, что зеркало пакетов не отвечает.

---

## 2. Как cloud-init узнаёт, что делать

**Облачный образ** — диск с установленной системой, но без паролей и ключей. Внутри есть cloud-init, который при первом запуске ищет **источник данных**:

```
загрузка ─► cloud-init ищет источник ─► получает данные ─► настраивает ─► готово
              ├─ облако: http://169.254.169.254/…
              └─ NoCloud: диск с меткой cidata или адрес в SMBIOS
```

- **meta-data** — о машине: идентификатор, имя.
- **user-data** — от вас: что настроить.
- **vendor-data** — от облака.
- **network-config** — сеть.

**`instance-id` определяет, что считать первым запуском.** cloud-init запоминает его и при обычной перезагрузке почти ничего не повторяет. Сделали снимок и запустили копию с другим идентификатором — настройка пройдёт заново.

Работа идёт в пять этапов: поиск данных до сети, сеть, основные модули, завершающие. `runcmd` выполняется **почти в самом конце**, `bootcmd` — в начале и при **каждой** загрузке.

### Адрес 169.254.169.254

Служба метаданных отвечает любому процессу на машине. Если приложение можно заставить открыть произвольный адрес (**SSRF**), через неё крадут ключи роли. Поэтому включают вторую версию (**IMDSv2**), где сначала нужно получить токен запросом `PUT`. И главное: **user-data — не место для секретов**, её читает любой процесс. Туда кладут имя секрета, а сам он берётся из хранилища по роли машины (см. [[platform]]).

---

## 3. Рабочий пример

```yaml
#cloud-config
hostname: app-01
users:
  - name: deploy
    groups: [sudo]
    shell: /bin/bash
    lock_passwd: true
    sudo: "ALL=(ALL) NOPASSWD:/usr/bin/systemctl restart hello"
    ssh_authorized_keys:
      - ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIE5vdEFSZWFsS2V5SnVzdEFuRXhhbXBsZTAwMDAwMDAw deploy@example
ssh_pwauth: false

write_files:
  - path: /opt/hello/app.py
    permissions: "0644"
    content: |
      from http.server import BaseHTTPRequestHandler, HTTPServer
      import socket

      class Handler(BaseHTTPRequestHandler):
          def do_GET(self):
              self.send_response(200)
              self.end_headers()
              self.wfile.write(f"hello from {socket.gethostname()}\n".encode())

      HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
  - path: /etc/systemd/system/hello.service
    content: |
      [Unit]
      Description=Hello
      After=network-online.target
      Wants=network-online.target
      [Service]
      ExecStart=/usr/bin/python3 /opt/hello/app.py
      DynamicUser=yes
      Restart=on-failure
      [Install]
      WantedBy=multi-user.target

runcmd:
  - [systemctl, daemon-reload]
  - [systemctl, enable, --now, hello]

final_message: "cloud-init finished in $UPTIME s"
```

Первая строка `#cloud-config` **обязательна**: без неё файл молча игнорируется. Это самая частая ошибка новичков, вторая — отступы.

Ключ SSH здесь ненастоящий, подставьте свой.

```bash
cloud-init schema -c user-data          # проверка до запуска
```

### Запуск без облака

```bash
curl -LO https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2
curl -L https://cloud.debian.org/images/cloud/trixie/latest/SHA512SUMS | grep 'genericcloud-amd64.qcow2$' | sha512sum -c

mkdir seed && cp user-data seed/ && touch seed/vendor-data
printf 'instance-id: app-01-a\nlocal-hostname: app-01\n' > seed/meta-data
python3 -m http.server 8000 --bind 127.0.0.1 -d seed &

qemu-img create -f qcow2 -b debian-13-genericcloud-amd64.qcow2 -F qcow2 disk.qcow2 10G
qemu-system-x86_64 -accel kvm -cpu host -m 1024 -smp 2 \
    -drive file=disk.qcow2,if=virtio -nic user,model=virtio-net-pci,hostfwd=tcp::8080-:8000 \
    -display none -serial stdio \
    -smbios 'type=1,serial=ds=nocloud;s=http://10.0.2.2:8000/'
```

`disk.qcow2` — **разница** с исходным образом (`-b`). Тот не меняется, и из одного образа поднимается сколько угодно машин. Это copy-on-write, как слои Docker.

Для проверки в `user-data` была добавлена команда, печатающая состояние в последовательный порт:

```
hello from app-01
active
uid=1000(deploy) gid=1000(deploy) groups=1000(deploy),27(sudo)
    (ALL) NOPASSWD: /usr/bin/systemctl restart hello
app-01
cloud-init finished in 30.85 s
```

Сервис отвечает, пользователь создан, право sudo ограничено одной командой. От включения до готовности прошло **31 секунда**, и около десяти из них cloud-init ждал несуществующий файл `vendor-data`: одиннадцать запросов с ответом 404. Пустой файл `vendor-data` (он создаётся в командах выше) убирает это ожидание: следующий запуск с ним занял 19 секунд.

### Отладка

```bash
cloud-init status --long                 # done, running, error
cloud-init analyze blame                 # что заняло время
sudo cat /var/log/cloud-init-output.log  # вывод runcmd
sudo cloud-init query userdata           # что машина получила на самом деле
sudo cloud-init clean --logs             # забыть, что уже запускалась; затем перезагрузка
```

- **`runcmd` не останавливает загрузку при ошибке.** Машина поднимется наполовину настроенной. Готовность определяет проверка здоровья сервиса, а не сам факт запуска.
- **Предел размера** user-data в AWS — 16 КБ. Большое содержимое загружают отдельно.
- **Не превращайте cloud-init в систему управления.** Он выполняется один раз. Изменения на живых машинах — дело Ansible, а ещё лучше — замена машины.

---

## 4. Packer: образ как результат сборки

Packer запускает временную машину, выполняет в ней шаги и сохраняет диск. Описание лежит в репозитории, как Dockerfile.

```
базовый образ ─► временная машина ─► shell, Ansible ─► очистка ─► образ + контрольная сумма
```

```hcl
# app.pkr.hcl
packer {
  required_plugins {
    qemu = {
      source  = "github.com/hashicorp/qemu"
      version = "~> 1.1"
    }
  }
}

variable "base_image" { type = string }
variable "base_checksum" { type = string }
variable "version" {
  type    = string
  default = "dev"
}

source "qemu" "debian" {
  iso_url          = var.base_image
  iso_checksum     = var.base_checksum
  disk_image       = true # берём готовый образ, а не установщик
  disk_size        = "10G"
  format           = "qcow2"
  accelerator      = "kvm"
  cpu_model        = "host"
  memory           = 1024
  headless         = true
  net_device       = "virtio-net"
  disk_interface   = "virtio"
  output_directory = "output"
  vm_name          = "app-${var.version}.qcow2"

  http_content = { # данные cloud-init на время сборки
    "/meta-data"   = "instance-id: packer\n"
    "/vendor-data" = ""
    "/user-data"   = "#cloud-config\nusers:\n  - name: packer\n    lock_passwd: false\n    plain_text_passwd: build-only\n    sudo: 'ALL=(ALL) NOPASSWD:ALL'\nssh_pwauth: true\n"
  }
  qemuargs     = [["-smbios", "type=1,serial=ds=nocloud;s=http://{{ .HTTPIP }}:{{ .HTTPPort }}/"]]
  ssh_username = "packer"
  ssh_password = "build-only"
  ssh_timeout  = "3m"
  # одной командой от root: после userdel вызвать sudo уже некому
  shutdown_command = "sudo sh -c 'userdel -rf packer; systemctl poweroff'"
}

build {
  sources = ["source.qemu.debian"]

  provisioner "shell" {
    inline = [
      "cloud-init status --wait",
      "sudo install -d /opt/hello",
      "echo '${var.version}' | sudo tee /opt/hello/VERSION",
    ]
  }

  provisioner "shell" { # сделать образ безличным
    inline = [
      "sudo cloud-init clean --logs --machine-id --seed",
      "sudo rm -f /etc/ssh/ssh_host_*",
      "sudo rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*",
      "sudo fstrim -av || true",
    ]
  }

  post-processor "checksum" {
    checksum_types = ["sha256"]
    output         = "output/app-${var.version}.sha256"
  }
}
```

```bash
packer init .
packer fmt -check .
packer validate -var base_image=… -var base_checksum=sha512:… .
packer build -var base_image=debian-13-genericcloud-amd64.qcow2 -var base_checksum=sha512:… -var version=1.0.0 .
```

```
Build 'qemu.debian' finished after 33 seconds 591 milliseconds.
--> qemu.debian: Created artifact from files: output/app-1.0.0.qcow2, output/app-1.0.0.sha256
1010106368 app-1.0.0.qcow2
```

Первая попытка этой сборки **зависла** при выключении. Команда была `sudo userdel -rf packer; sudo systemctl poweroff`: первая половина удаляла пользователя, и вторая уже не могла вызвать `sudo` — «you do not exist in the passwd database». Теперь обе части выполняет одна оболочка от root.

Для облака меняется только блок `source`: `amazon-ebs` создаст AMI, `googlecompute` — образ GCP, а `docker` — образ контейнера. Шаги остаются те же.

### Сделать образ безличным

Самый важный и самый забываемый шаг. Образ станет сотней машин, и всё уникальное в нём окажется общим:

| Осталось в образе | К чему приведёт |
|---|---|
| `/etc/machine-id` | одинаковый идентификатор: путаница в DHCP и журналах |
| ключи хоста SSH | любая из машин может выдать себя за другую |
| состояние cloud-init | новая машина решит, что уже настроена |
| `authorized_keys`, временный пользователь | вход, о котором забыли |
| история команд, кэш, токены | утечка секрета сборки |

За это отвечают `cloud-init clean --machine-id --seed`, удаление `ssh_host_*` и временного пользователя. `fstrim` освобождает неиспользуемые блоки, и образ занимает меньше места.

### Проверить образ, а не поверить

Собранный образ запущен как новая машина, с другими данными cloud-init:

```
hello from app-01
active
uid=1000(deploy) gid=1000(deploy) groups=1000(deploy),27(sudo)
    (ALL) NOPASSWD: /usr/bin/systemctl restart hello
app-01
1.0.0
id: ‘packer’: no such user
3
cloud-init finished in 18.83 s
```

Версия на месте, временного пользователя нет, ключи хоста созданы заново, сервис из `user-data` работает. Такая проверка — обязательный шаг конвейера: образ, который не загрузился ни разу, ничем не лучше бэкапа, который не восстанавливали. Удобный инструмент для описания ожиданий — **Goss** или **Testinfra** на Python.

---

## 5. Конвейер

```
изменение в Git ─► packer build ─► запуск и тесты ─► проверка уязвимостей ─► публикация
                                                                              │
                                     замена машин по одной ◄── Terraform ◄────┘
```

- **Версия и происхождение.** В метки образа записывают коммит, дату, базовый образ. По машине должно быть видно, откуда она.
- **Пересборка по расписанию**, даже без изменений: иначе исправления безопасности не попадут в образ. Обычно раз в неделю, при серьёзной уязвимости сразу.
- **Базовый образ закреплён** контрольной суммой. `latest` сегодня и завтра — разные вещи.
- **Замена, а не обновление.** Новая машина входит в балансировщик, старая выводится. Откат — предыдущий образ.
- **Старые образы удаляют** по сроку, но не последний рабочий.

### Образ машины или контейнер

| | Образ машины | Контейнер |
|---|---|---|
| Что внутри | система с ядром | программа и библиотеки |
| Размер | сотни мегабайт, гигабайты | десятки, сотни мегабайт |
| Сборка | минуты | секунды |
| Для чего | базы, узлы Kubernetes, особые требования | обычные сервисы |

Они не соперники. Узлы, на которых работают контейнеры, сами откуда-то берутся, и для них образ нужен в первую очередь. Существуют системы только для этого: **Talos**, **Bottlerocket**, **Flatcar**. В них нет SSH и менеджера пакетов, а система обновляется целиком, парой разделов A/B, как [[android-internals#Обновление A/B|Android]].

---

## Практические задания

1. Запустить пример из раздела 3, открыть `http://localhost:8080` на своём компьютере. Поменять `instance-id` и увидеть повторную настройку.
2. Нарочно допустить ошибку в `runcmd` и найти её по журналам.
3. Сравнить время до готовности: установка Nginx через `packages:` и готовый образ с ним.
4. Перенести установку в Ansible и подключить его к Packer через `provisioner "ansible"`.
5. Собрать образ **без** очистки, запустить две копии и найти одинаковые `machine-id` и ключи SSH.
6. Написать проверки на Testinfra: порт слушается, пользователя `packer` нет, вход по паролю запрещён.
7. Собрать конвейер в CI: сборка, запуск, проверка, публикация с номером коммита.

## Вопросы для самопроверки

1. Что класть в образ, а что в cloud-init?
2. Как cloud-init понимает, что это первый запуск?
3. Почему в user-data нельзя держать секреты?
4. Почему нельзя считать машину готовой, как только она загрузилась?
5. Чем опасны одинаковые ключи SSH на разных машинах?
6. Почему образ пересобирают, если в нём ничего не менялось?
7. Почему `disk.qcow2` в примере занимает мегабайты при диске 10 ГБ?
8. Зачем образы машин, если всё в контейнерах?

## Что читать дальше

- [Документация cloud-init](https://cloudinit.readthedocs.io/) с готовыми примерами.
- [Документация Packer](https://developer.hashicorp.com/packer/docs), [плагин QEMU](https://developer.hashicorp.com/packer/integrations/hashicorp/qemu).
- [Облачные образы Debian](https://cloud.debian.org/images/cloud/).
- [Immutable Server](https://martinfowler.com/bliki/ImmutableServer.html) — о подходе в целом.
- **Дальше:** [[terraform]] — создать машины из образа, [[ansible]] — настроить то, что нельзя заменить.
