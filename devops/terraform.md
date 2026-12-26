# Terraform на практике

Terraform описывает инфраструктуру кодом: сети, серверы, базы, DNS-записи, права. Код можно прочитать, проверить на ревью, откатить и повторить в другом окружении. Здесь — язык, рабочий цикл, state и типичные ошибки. Организация больших проектов, рефакторинг и проверки политик — в [[devops/devops-sre#5. Infrastructure as Code глубже|devops-sre]], сами облачные сервисы — в [[devops/cloud|cloud]]. Каждый термин поясняется в скобках при первом использовании.

**OpenTofu** — открытый форк, появившийся после смены лицензии Terraform в 2023 году. Язык и команды почти совпадают (`tofu plan`), всё ниже относится к обоим.

---

## 1. Как он думает

```
код (*.tf)  ─┐
             ├─► plan: чем отличаются ─► apply: вызовы API провайдера ─► новый state
state       ─┤
реальность  ─┘  (читается через API)
```

- **Provider (провайдер)** — плагин для конкретного API: AWS, Yandex Cloud, Kubernetes, GitHub, Docker.
- **Resource** — то, чем Terraform управляет: создаёт, меняет, удаляет.
- **Data source** — то, что он только читает.
- **State** — файл соответствия между адресами в коде и настоящими объектами.

Terraform **создаёт** ресурсы, а настройкой внутри сервера занимается [[ansible]]. Граница проста: "должна существовать машина" и "на машине должен работать Nginx".

---

## 2. Первая лаборатория без облака

Провайдер Docker позволяет освоить весь цикл локально и бесплатно.

```hcl
# lab/main.tf
terraform {
  required_version = ">= 1.10"
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 4.0"
    }
  }
}

provider "docker" {}

resource "docker_network" "app" {
  name = "${var.project}-net"
}

resource "docker_image" "nginx" {
  name = "nginx:1.29-alpine"
}

resource "docker_container" "web" {
  for_each = var.sites

  name  = "${var.project}-${each.key}"
  image = docker_image.nginx.image_id

  networks_advanced {
    name = docker_network.app.name
  }

  ports {
    internal = 80
    external = each.value.port
    ip       = "127.0.0.1"
  }
}
```

```hcl
# lab/variables.tf
variable "project" {
  type    = string
  default = "tflab"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]+$", var.project))
    error_message = "Только строчные латинские буквы, цифры и дефис."
  }
}

variable "sites" {
  type = map(object({ port = number }))
  default = {
    blog = { port = 18081 }
    shop = { port = 18082 }
  }
}
```

```hcl
# lab/outputs.tf
output "urls" {
  value = { for name, site in var.sites : name => "http://127.0.0.1:${site.port}" }
}
```

```bash
terraform init        # скачать провайдеры, создать .terraform.lock.hcl
terraform fmt && terraform validate
terraform plan -out=tfplan
terraform apply tfplan     # применить именно тот план, который прочитали
terraform output
terraform destroy
```

`.terraform.lock.hcl` хранится в Git: он фиксирует версии и контрольные суммы провайдеров. Каталог `.terraform/`, файлы state и планы в Git не попадают.

---

## 3. Как читать план

| Знак | Значение |
|---|---|
| `+` | создать |
| `~` | изменить на месте |
| `-` | удалить |
| `-/+` | **удалить и создать заново** |
| `<=` | прочитать data source |

Опаснее всего `-/+` у базы или диска: это потеря данных. Рядом план пишет `# forces replacement` у поля, из-за которого это происходит. Внизу всегда есть итог: `Plan: 1 to add, 2 to change, 0 to destroy`. Если число в `destroy` неожиданное, план не применяют.

`(known after apply)` — значение станет известно только после создания, например адрес сервера.

---

## 4. Язык в объёме, которого хватает надолго

```hcl
locals {
  tags = { Project = "orders", Env = var.env, ManagedBy = "terraform" }
}

data "aws_vpc" "main" {
  tags = { Name = "main" }
}

resource "aws_security_group" "db" {
  name   = "orders-${var.env}-db"
  vpc_id = data.aws_vpc.main.id
  tags   = local.tags
}

resource "aws_db_instance" "orders" {
  identifier                  = "orders-${var.env}"
  engine                      = "postgres"
  engine_version              = "18"
  instance_class              = var.env == "production" ? "db.m7g.large" : "db.t4g.micro"
  allocated_storage           = 50
  username                    = "orders"
  manage_master_user_password = true
  vpc_security_group_ids      = [aws_security_group.db.id]
  storage_encrypted           = true
  deletion_protection         = var.env == "production"
  skip_final_snapshot         = var.env != "production"
  final_snapshot_identifier   = "orders-${var.env}-final"
  tags                        = local.tags

  lifecycle {
    prevent_destroy = true
  }
}
```

**Порядок создания** Terraform выводит из ссылок: база использует `aws_security_group.db.id`, значит, группа создаётся раньше. Порядок строк в файле не важен. `depends_on` нужен редко, для зависимостей, которых не видно по ссылкам.

### `for_each` или `count`

```hcl
resource "aws_sqs_queue" "events" {
  for_each = toset(["orders", "payments", "emails"])
  name     = "${each.key}-${var.env}"
}
```

С `count` ресурсы нумеруются: `events[0]`, `events[1]`. Удалили первый элемент списка — все остальные сдвинулись, и Terraform собирается их пересоздать. `for_each` использует ключи (`events["orders"]`), поэтому удаление одного не затрагивает других. `count` оставляют для "создать или нет": `count = var.enabled ? 1 : 0`.

### Модули

**Модуль** — каталог с `.tf`-файлами, входными переменными и выходными значениями. По сути это функция.

```hcl
module "orders_queue" {
  source = "git::https://github.com/example/tf-modules.git//queue?ref=v1.3.0"

  name        = "orders"
  max_retries = 5
}
```

Версию фиксируют через `ref` или `version`. Выделять модуль стоит, когда набор ресурсов повторяется второй или третий раз, а обёртка вокруг одного ресурса обычно только мешает.

---

## 5. State — самое важное и опасное

State нельзя терять, править руками и хранить в Git: в нём лежат реальные идентификаторы и **секреты открытым текстом**, даже если переменная помечена `sensitive`. Эта пометка скрывает значение только в выводе.

```hcl
terraform {
  backend "s3" {
    bucket       = "example-tfstate"
    key          = "production/orders.tfstate"
    region       = "eu-central-1"
    encrypt      = true
    use_lockfile = true
  }
}
```

- **Удалённое хранение** — у команды один общий state.
- **Блокировка** (`use_lockfile`) не даёт двум `apply` идти одновременно. В старых проектах для этого используют таблицу DynamoDB.
- **Версионирование bucket'а** — единственный простой способ восстановить испорченный state. Включают его до первого использования.

```bash
terraform state list
terraform state show aws_db_instance.orders
terraform plan -refresh-only                 # что изменилось в реальности мимо кода
terraform apply -replace=aws_instance.app    # пересоздать намеренно
terraform state rm aws_sqs_queue.old         # перестать управлять, сам ресурс останется
terraform force-unlock <LOCK_ID>             # только убедившись, что другой apply не идёт
```

Переименовывать и импортировать лучше блоками `moved` и `import` в коде, а не командами: их видно на ревью (см. [[devops/devops-sre#Рефакторинг без пересоздания ресурсов|примеры]]).

---

## 6. Переменные, секреты, окружения

Значения переменных в порядке возрастания приоритета: `default` → переменные окружения `TF_VAR_env` → `terraform.tfvars` → `*.auto.tfvars` → `-var` и `-var-file`.

**Секреты** не пишут в `.tfvars` под Git. Варианты по убыванию предпочтения:

1. Секрет создаёт и хранит само облако (`manage_master_user_password`), Terraform его не видит.
2. Приложение читает секрет из менеджера секретов при запуске, а Terraform управляет только правом доступа.
3. Ephemeral-ресурсы и write-only аргументы (`*_wo`) — значение используется, но не попадает в state. Нужны поддержка провайдера и новые версии Terraform.
4. `TF_VAR_...` из CI — значение всё равно окажется в state.

**Окружения** надёжнее разделять каталогами с отдельным state и отдельным облачным аккаунтом, а не условиями внутри одного.

---

## 7. В CI

```
PR:    fmt -check → validate → plan → план в комментарий → ревью
merge: plan → подтверждение → apply сохранённого плана
```

План и `apply` требуют разных прав: для плана в PR достаточно чтения. Доступ к облаку — через OIDC, без постоянных ключей (см. [[github-actions]] и [[gitlab-ci]]). Файл плана может содержать секреты, поэтому публично его не выкладывают.

---

## 8. Частые проблемы

| Симптом | Причина и решение |
|---|---|
| план хочет изменить то, чего вы не трогали | кто-то менял руками либо API нормализует значение; привести код в соответствие или добавить `ignore_changes` |
| `Error acquiring the state lock` | идёт другой запуск или он аварийно прервался |
| `already exists` | ресурс создан вручную: нужен `import` |
| `for_each ... known only after apply` | ключи зависят от ещё не созданного ресурса; использовать имена, известные заранее |
| после ошибки часть ресурсов создана | это нормально: `apply` не транзакция. Исправить причину и запустить снова |
| удалили блок кода — удалился ресурс | так и задумано; чтобы оставить ресурс, нужен блок `removed` с `destroy = false` |

`ignore_changes` уместен для полей, которыми управляет кто-то другой, например число экземпляров под автомасштабированием. Если добавлять его, чтобы план замолчал, код перестаёт описывать реальность.

---

## Практические задания

1. Пройти лабораторию из раздела 2. Добавить сайт в `sites` и убедиться, что остальные контейнеры не изменились.
2. Переписать её на `count` со списком, удалить первый элемент и сравнить план.
3. Удалить контейнер командой `docker rm -f` и посмотреть, что покажет `plan`.
4. Переименовать ресурс без пересоздания через `moved`.
5. Найти в `terraform.tfstate` значение переменной с `sensitive = true`.
6. Описать в облаке сеть, виртуальную машину и bucket с удалённым state. Перед началом настроить уведомление о расходах, в конце выполнить `destroy`.

## Вопросы для самопроверки

1. Зачем нужен state, если есть код и реальная инфраструктура?
2. Чем опасно `-/+` в плане?
3. Почему `for_each` безопаснее `count` для списка?
4. Где окажется пароль, переданный через `sensitive`-переменную?
5. Почему применяют сохранённый план, а не запускают `apply` заново?
6. Что произойдёт, если `apply` упадёт посередине?

**Дальше:** [[ansible]], [[devops/devops-sre#5. Infrastructure as Code глубже|Terraform в больших проектах]].
