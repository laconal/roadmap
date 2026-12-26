# Биты, байты и путь данных до диска

Конспект: что такое бит и байт, почему Linux считает в байтах, куда «пропадают» гигабайты на
дисках и что происходит между вызовом `write()` в программе и ячейкой на пластине HDD или в NAND
SSD — и обратно при чтении.

Каждое утверждение помечено источником:

- **[док]** — документация ядра Linux, man-страницы, стандарты (POSIX, NIST/IEC), документация
  производителей; ссылка рядом;
- **[код]** — исходники ядра Linux;
- **[статья]** — научная статья, с указанием раздела;
- **[вики]** — Википедия, только для истории терминов;
- **[проверено]** — снято на этой машине: Debian 13, ядро `6.12.111`, NVMe SSD
  `KINGSTON OM8PGP41024Q-A0` (1024 ГБ), ext4. Команды и вывод приведены;
- **[вывод]** — мой расчёт или логическое следствие из источников выше.

Содержание:

1. [Бит и байт](#1-бит-и-байт)
2. [Почему Linux считает в байтах — и где на самом деле не в байтах](#2-почему-linux-считает-в-байтах--и-где-на-самом-деле-не-в-байтах)
3. [Десятичные и двоичные приставки: куда «пропадают» гигабайты](#3-десятичные-и-двоичные-приставки-куда-пропадают-гигабайты)
4. [Как устроен жёсткий диск (HDD)](#4-как-устроен-жёсткий-диск-hdd)
5. [Как устроен твердотельный диск (SSD)](#5-как-устроен-твердотельный-диск-ssd)
6. [Путь записи: от write() до ячейки](#6-путь-записи-от-write-до-ячейки)
7. [Путь чтения: от read() до буфера программы](#7-путь-чтения-от-read-до-буфера-программы)
8. [Что теряется при отключении питания](#8-что-теряется-при-отключении-питания)
9. [Шпаргалка команд](#9-шпаргалка-команд)
10. [Ссылки](#10-ссылки)

---

## 1. Бит и байт

**Бит** — минимальная единица информации: 0 или 1.

**Байт** — группа бит. Сейчас байт везде равен 8 битам: **[док]** NIST: «1 B = 2³ bit = 8 bit»
([NIST, Prefixes for binary multiples](https://physics.nist.gov/cuu/Units/binary.html)).

Так было не всегда **[вики]** ([Byte](https://en.wikipedia.org/wiki/Byte)):

- термин придумал Вернер Бухгольц в июне 1956 года при работе над компьютером IBM Stretch;
- размер байта зависел от машины — использовались байты от 1 до 48 бит;
- восьмибитный байт стал стандартом благодаря IBM System/360 (1964): «the prominence of the
  System/360 led to the ubiquitous adoption of the eight-bit storage size»;
- там, где нужна однозначность (сетевые протоколы, стандарты), пишут **октет** — это всегда
  ровно 8 бит.

### Обозначения: `B` и `b`

| Пишут | Значит | Пример |
|---|---|---|
| `B` (заглавная) | байт | `MB`, `GB`, `MiB` — объём файла, диска, памяти |
| `b` (строчная) | бит | `Mb/s`, `Gb/s`, `Gbit/s` — скорость передачи |

**[вики]** IEC и IEEE закрепили за байтом заглавную `B`.

Объём хранения считают в **байтах**, а скорость передачи по проводу — в **битах в секунду**.
Чтобы перевести, делят на 8, и ещё учитывают служебные биты кодирования **[вывод]**:

| Интерфейс | Скорость «на коробке» | Полезная скорость |
|---|---|---|
| Ethernet 1 Гбит/с | 1 Gb/s | не больше 1 000 000 000 / 8 = **125 МБ/с**, минус заголовки пакетов |
| SATA 3 | 6 Gb/s | кодирование 8b/10b: 10 бит на линии на каждые 8 бит данных → 6 × 8/10 / 8 = **600 МБ/с** |

SATA 6 Gb/s — [SATA-IO, «SATA 6Gb/s: Fast Just Got Faster»](https://www.sata-io.org/sites/default/files/documents/SATA-6Gbs-Fast-Just-Got-Faster_1.pdf) **[док]**;
расчёт 8b/10b → ~600 МБ/с — [Thomas-Krenn, Serial ATA Standards](https://www.thomas-krenn.com/en/wiki/Serial_ATA_Standards).

---

## 2. Почему Linux считает в байтах — и где на самом деле не в байтах

### Байт — минимальная адресуемая единица

**[док]** Стандарт C ([cppreference, Memory model](https://en.cppreference.com/w/c/language/memory_model)):

- «The data storage (memory) available to a C program is one or more contiguous sequences of
  bytes. Each byte in memory has a unique address.»
- «A byte is the smallest addressable unit of memory»; `sizeof(char)` всегда 1, число бит в
  байте — `CHAR_BIT`.

**[док]** POSIX требует, чтобы `CHAR_BIT` был ровно 8: «The values for the limits {CHAR_BIT},
{SCHAR_MAX}, and {UCHAR_MAX} are now required to be 8, +127, and 255»
([POSIX `<limits.h>`](https://pubs.opengroup.org/onlinepubs/9799919799/basedefs/limits.h.html)).

Linux — POSIX-система на языке C, поэтому всё, что видит программа, измеряется в байтах **[док]**:

- `write(fd, buf, count)` и `read(…)` — `count` в байтах; за один вызов Linux передаёт не больше
  `0x7ffff000` байт ([write(2)](https://man7.org/linux/man-pages/man2/write.2.html));
- размер файла `st_size` — «the size of the file … in bytes»
  ([stat(3type)](https://man7.org/linux/man-pages/man3/stat.3type.html)).

Бит отдельно адресовать нельзя: чтобы изменить один бит, процессор читает и пишет целый байт
(или больше). Поэтому байт — естественная единица для API.

### Где на самом деле не байты

Под API данные двигаются **блоками** разного размера. На этой машине **[проверено]**:

| Единица | Размер | Где задаётся | Как посмотреть |
|---|---|---|---|
| Сектор ядра | 512 байт | `SECTOR_SIZE` в ядре **[код]** | константа |
| Логический блок устройства | 512 байт | «the smallest unit the storage device can address» **[док]** | `/sys/block/nvme0n1/queue/logical_block_size` |
| Физический блок устройства | 512 байт | «the smallest unit a physical storage device can write atomically» **[док]** | `…/physical_block_size` |
| Блок файловой системы ext4 | 4096 байт | `blocksize = 4096` в `/etc/mke2fs.conf` | `stat -f -c %S /home` |
| Страница памяти (page cache) | 4096 байт | архитектура | `getconf PAGESIZE` |
| Единица `st_blocks` | 512 байт | «in 512-byte units» **[док]** stat(3type) | `stat -c %B файл` |

**[код]** [`include/linux/blk_types.h`](https://github.com/torvalds/linux/blob/master/include/linux/blk_types.h):
«The basic unit of block I/O is a sector … The size of one sector is 512 = 2**9 bytes. Variables
of type sector_t represent an offset or size that is a multiple of 512 bytes.»
Поэтому счётчики в `/sys/block/*/stat` тоже в секторах по 512 байт **[проверено]**: после
`sync` счётчик «sectors written» вырос на 988 848 → 988 848 × 512 = 483 МиБ, ровно столько,
сколько было «грязных» данных (раздел 6).

**[док]** sysfs-block: физический блок может быть больше логического — «One example is SATA drives
with 4KB sectors that expose a 512-byte logical block size to the operating system»
([ABI sysfs-block](https://www.kernel.org/doc/Documentation/ABI/stable/sysfs-block)).

### Следствия **[проверено]**

```bash
$ printf 'a' > tiny.txt; stat -c 'size=%s bytes, blocks=%b (x512)' tiny.txt; du -h tiny.txt
size=1 bytes, blocks=8 (x512)
4.0K    tiny.txt
```

Файл в 1 байт занимает целый блок ext4 — 4 КиБ.

```bash
$ truncate -s 1G sparse.bin; ls -l sparse.bin; du -k sparse.bin
1073741824 … sparse.bin
0           sparse.bin
```

Разреженный файл: размер 1 ГиБ, на диске 0 — блоки под «дыры» не выделены. **[док]** stat(3type):
`st_blocks` «may be smaller than st_size/512 when the file has holes».

---

## 3. Десятичные и двоичные приставки: куда «пропадают» гигабайты

### Две системы приставок

**[док]** NIST: в декабре 1998 года IEC утвердила отдельные приставки для степеней двойки
(IEC 60027-2), чтобы «кило» не означало то 1000, то 1024
([NIST](https://physics.nist.gov/cuu/Units/binary.html)).

| Десятичные (SI) | | Двоичные (IEC) | | Насколько двоичная больше |
|---|---|---|---|---|
| kB (кило) | 10³ = 1 000 | KiB (киби) | 2¹⁰ = 1 024 | 2.4% |
| MB (мега) | 10⁶ | MiB (меби) | 2²⁰ = 1 048 576 | 4.9% |
| GB (гига) | 10⁹ | GiB (гиби) | 2³⁰ = 1 073 741 824 | 7.4% |
| TB (тера) | 10¹² | TiB (теби) | 2⁴⁰ | 10.0% |
| PB (пета) | 10¹⁵ | PiB (пеби) | 2⁵⁰ | 12.6% |

**[вывод]** Разница растёт с каждой ступенью: в терабайтах это уже 10%.

### Производители считают в десятичных, системы — часто в двоичных

**[док]** Seagate: «Hard drive manufacturers market drives in terms of decimal (base 10)
capacity»; «one gigabyte (GB) is equal to 1,000,000,000 bytes» против «1,073,741,824 bytes» в
двоичной системе. Диск на 1 TB Windows показывает как 931 GB
([Seagate KB 172191](https://www.seagate.com/support/kb/why-does-my-hard-drive-report-less-capacity-than-indicated-on-the-drives-label-172191en/)).

**[вывод]** 1 TB = 10¹² байт = 10¹² / 2³⁰ = **931.3 GiB**. Байты никуда не делись — меняется только
единица, в которой их показывают.

В Linux **[проверено]** (`df --help`):

```
-h, --human-readable  print sizes in powers of 1024 (e.g., 1023M)
-H, --si              print sizes in powers of 1000 (e.g., 1.1G)
```

То есть `df -h` и `lsblk` пишут `G`, а имеют в виду **GiB**:

```bash
$ df -h /home        # степени 1024
/dev/nvme0n1p6  840G   20G  777G   3% /home
$ df -H /home        # степени 1000
/dev/nvme0n1p6  902G   22G  835G   3% /home
$ df -B1 /home       # байты
/dev/nvme0n1p6  901510701056  21457719296  834183286784   3% /home
```

### Полная цепочка на этой машине **[проверено]**

От «1024 ГБ» на этикетке до 777 ГиБ свободного места в `/home`:

| Шаг | Байт | В GiB | Куда ушло |
|---|---|---|---|
| Этикетка: «1024 GB» | 1 024 000 000 000 | 953.7 | — |
| Реальный размер устройства (`lsblk -b`) | 1 024 209 543 168 | **953.9** | `lsblk` покажет `953.9G` — это и есть «≈ 950» |
| Раздел `/home` (`nvme0n1p6`) | 917 058 355 200 | 854.1 | остальное — разделы `/boot/efi`, `/`, `/var`, swap, `/tmp` |
| Размер ФС (`df` Size) | 901 510 701 056 | 839.6 | ~14.5 GiB (1.7%) — метаданные ext4 |
| Свободно для пользователя (`df` Avail) | 834 183 286 784 | 776.9 | 20 GiB занято + **42.7 GiB зарезервировано** |

Откуда метаданные ext4 **[проверено]** + **[док]**:

- `/etc/mke2fs.conf`: `inode_ratio = 16384`, `inode_size = 256`. **[док]** mke2fs(8): «mke2fs
  creates an inode for every bytes-per-inode bytes of space on the disk» — один inode на каждые
  16 КиБ раздела;
- `stat -f /home` → 55 975 936 inode × 256 байт = **13.3 GiB** таблиц inode, они выделяются
  при создании ФС и в «Size» не входят;
- остальное (~1.1 GiB) — журнал, битовые карты, дескрипторы групп. **[док]** mke2fs(8): журнал
  создаётся «appropriately sized … (given the size of the file system)»; точный размер покажет
  `sudo dumpe2fs -h /dev/nvme0n1p6` (без root недоступно).

Откуда резерв **[док]** mke2fs(8) `-m`: «The default percentage is 5%» — блоки резервируются для
root, чтобы при заполнении диска пользователями системные службы продолжали работать, и чтобы
уменьшить фрагментацию. **[проверено]** `free − avail` = 11 198 656 блоков × 4 КиБ = 42.7 GiB =
5% от блоков ФС. Изменить: `sudo tune2fs -m 1 /dev/…`.

Чего не видно совсем **[статья]**: у SSD часть флеш-памяти — запас, который не входит в
объявленную ёмкость («spare blocks (not counted in the overall capacity)», Agrawal et al., §3.2,
см. раздел 5). Этот запас не отображается нигде, даже в `lsblk -b`.

### Разметка разделов

**[проверено]** Все разделы начинаются с сектора, кратного 2048, то есть выровнены по 1 МиБ:

```
nvme0n1p1: start=2048       → 1 048 576 байт
nvme0n1p6: start=209278976  → 107 150 835 712 байт (кратно 1 MiB)
```

**[вывод]** Выравнивание по 1 МиБ гарантирует выравнивание и по 4 КиБ, и по любым меньшим
внутренним блокам устройства, поэтому одна запись ФС не попадает на границу двух физических
блоков (см. read-modify-write в разделе 4).

---

## 4. Как устроен жёсткий диск (HDD)

### Механика

Жёсткий диск — это вращающиеся магнитные пластины и головки на коромысле. Каждая пластина
разбита на концентрические **дорожки**, дорожка — на **секторы**. Чтобы прочитать сектор, нужно:

1. **поиск (seek)** — переместить головку на нужную дорожку;
2. **ожидание вращения** — дождаться, пока нужный сектор подойдёт под головку;
3. **передача** — считать сектор.

**[вывод]** Ожидание вращения считается из оборотов: один оборот = 60 / RPM секунд, в среднем
ждать половину оборота.

| Обороты | Один оборот | Среднее ожидание |
|---|---|---|
| 5400 RPM | 11.1 мс | 5.6 мс |
| 7200 RPM | 8.3 мс | 4.2 мс |
| 15000 RPM | 4.0 мс | 2.0 мс |

Плюс несколько миллисекунд на поиск дорожки (точное значение — в спецификации конкретной
модели). **[вывод]** Отсюда главное свойство HDD: **случайный** доступ стоит ~10 мс, то есть
порядка сотни операций в секунду, а **последовательное** чтение, когда головка уже на месте и
сектора идут подряд, — сотни мегабайт в секунду. Разница — на порядки. Поэтому для HDD важны
планировщик ввода-вывода (сортирует запросы по положению на диске) и опережающее чтение.

Linux отличает HDD от SSD по `/sys/block/<dev>/queue/rotational`: 1 — вращающийся диск **[док]**
([sysfs-block](https://www.kernel.org/doc/Documentation/ABI/stable/sysfs-block)). На этой машине
`rotational=0` — NVMe SSD **[проверено]**.

### Сектора 512 и 4096 байт (Advanced Format)

**[док]** Western Digital
([WD Advanced Format](https://support-en.wd.com/app/answers/detail/a_id/20968)):

- Advanced Format «Increases the physical sector size from 512 bytes to 4096 bytes» — ради
  плотности записи и более сильной коррекции ошибок;
- **512e** — «512e drives map all 512 logical blocks into the 4K physical sectors»: снаружи диск
  выглядит как 512-байтовый, внутри сектора по 4 КиБ;
- **4Kn** — и логический, и физический сектор 4 КиБ.

**[вывод]** Если на 512e-диск записать кусок, не выровненный по 4 КиБ (например, один сектор
в 512 байт), диску придётся прочитать весь физический сектор 4 КиБ, заменить в нём 512 байт и
записать обратно — это **read-modify-write**, лишний оборот пластины. Поэтому разделы выравнивают
по 1 МиБ, а ext4 пишет блоками по 4 КиБ.

---

## 5. Как устроен твердотельный диск (SSD)

Основной источник — [Agrawal et al., «Design Tradeoffs for SSD Performance», USENIX ATC 2008](https://www.usenix.org/legacy/event/usenix08/tech/full_papers/agrawal/agrawal.pdf).
Числа в нём — для чипа Samsung SLC 2008 года; у современной TLC/QLC NAND они другие, но принципы
те же.

### Организация NAND-флеш

**[статья]** §2, Table 1: корпус (package) → кристаллы (die) → плоскости (plane) → **блоки** →
**страницы**. В примере статьи:

| Параметр | Значение |
|---|---|
| Страница | 4 КБ (+128 байт под служебные данные и коды коррекции) |
| Блок | 64 страницы = 256 КБ |
| Чтение страницы в регистр | 25 мкс |
| Запись (program) страницы | 200 мкс |
| **Стирание блока** | **1.5 мс** |
| Циклов стирания на блок | 100 000 |

Три главных правила NAND **[статья]** §2.1:

1. читать и писать можно **страницами**;
2. записанную страницу нельзя перезаписать: «Flash media blocks must be erased before they can
   be reused»;
3. стирать можно только **целым блоком**, и каждый блок выдерживает ограниченное число стираний.

Внутри блока страницы пишутся строго последовательно, «from low to high addresses».

### FTL: почему SSD притворяется обычным диском

**[статья]** §3.1: «the nature of NAND flash dictates that writes cannot be performed in place as on
a rotating disk». Поэтому в контроллере SSD есть **FTL (flash translation layer)** — таблица
соответствия «логический адрес блока (LBA) → физическая страница». Перезапись LBA на деле —
запись в **новую** свободную страницу и пометка старой как устаревшей. Та же идея, что у
append-only журналов (как volume в SeaweedFS).

### Сборка мусора, write amplification, запас ёмкости

**[статья]** §3.2:

- устаревшие («superseded») страницы копятся в блоках; чтобы освободить блок, контроллер копирует
  ещё живые страницы в другое место и стирает блок — это **cleaning / сборка мусора**;
- в худшем случае на каждую новую запись приходится до N − 1 служебных записей (N — страниц в
  блоке). Это и называют **write amplification**: диск внутри пишет больше, чем прислал хост;
- SSD «is always full with respect to its advertised capacity»: свободного места с точки зрения
  диска нет, если ему не сказать. Для работы сборки мусора нужны **запасные блоки, не входящие в
  объявленную ёмкость** (overprovisioning);
- блоки выбирают так, чтобы все изнашивались равномерно — **wear leveling**.

### TRIM / discard

**[вывод]** Когда файл удалён, файловая система знает, что блоки свободны, а SSD — нет: для него
эти страницы всё ещё «живые», и сборка мусора будет их копировать. Команда **TRIM** (в Linux —
discard) сообщает диску, какие блоки больше не нужны.

**[док]** fstrim(8): «fstrim is used on a mounted filesystem to discard (or "trim") blocks which are
not in use by the filesystem. This is useful for solid-state drives (SSDs) and
thinly-provisioned storage»; «For most desktop and server systems a sufficient trimming frequency
is once a week»; частый trim или `mount -o discard` может сокращать жизнь некачественных SSD
([fstrim(8)](https://man7.org/linux/man-pages/man8/fstrim.8.html)).
**[док]** ext4: опция `discard` по умолчанию выключена
([ext4 admin guide](https://docs.kernel.org/admin-guide/ext4.html)).

**[проверено]** Диск поддерживает discard (`discard_granularity=512`, не 0), и в системе включён
еженедельный `fstrim.timer`:

```
$ systemctl list-timers fstrim.timer
NEXT                         LEFT   LAST                        UNIT
Mon 2026-11-02 00:17:30 +05  3 days Mon 2026-10-26 00:22:21 +05 fstrim.timer
```

### Параллелизм и NVMe

**[статья]** §2.2, §3.3: один чип медленный, скорость SSD берётся из **параллельной** работы многих
кристаллов и плоскостей. **[док]** Поэтому в ядре появился blk-mq: старый блочный уровень имел
«a single queue to store block IO requests with a single lock», что не масштабировалось на
многоядерных системах и устройствах, которые умеют много параллельных запросов
([blk-mq](https://docs.kernel.org/block/blk-mq.html)).

### Кеш записи в самом диске

У большинства дисков есть свой энергозависимый кеш. **[док]** sysfs-block: `write_cache` показывает
«write back» или «write through»; `fua` — поддержка Force Unit Access: «write requests must bypass
the volatile cache of the storage device». **[проверено]** На этом SSD: `write_cache = write back`,
`fua = 1`. То есть подтверждение записи от диска ещё не значит, что данные в NAND, — пока ядро не
пошлёт сброс кеша или запись с FUA (раздел 6).

---

## 6. Путь записи: от write() до ячейки

```
программа: write(fd, buf, 4096)
   │  системный вызов
   ▼
VFS ─► ext4: найти inode, (блоки пока НЕ выделяются — delayed allocation)
   │
   ▼
page cache: скопировать данные в страницу памяти, пометить её «грязной» (dirty)
   │
   ◄── write() возвращает управление программе  ← данные пока только в RAM
   ⋮
   ⋮  позже: фоновые flusher-потоки ядра (writeback)
   ▼
ext4: выделить физические блоки (extents), журнал метаданных (data=ordered)
   │
   ▼
блочный уровень: bio → request; слияние соседних, планировщик (none / mq-deadline / bfq)
   │
   ▼
драйвер (NVMe / SATA AHCI) → команда устройству, DMA из RAM
   │
   ▼
контроллер диска: кеш записи → HDD: пластина / SSD: FTL → свободная страница NAND
```

### 1. `write()` возвращается раньше, чем данные на диске

**[док]** write(2): «A successful return from write() does not make any guarantee that data has been
committed to disk.» **[док]** Memory management concepts: при записи данные идут через page
cache, изменённые страницы помечаются как dirty
([mm concepts](https://docs.kernel.org/admin-guide/mm/concepts.html)).

**[проверено]**:

```bash
$ grep -E '^(Dirty|Writeback):' /proc/meminfo
Dirty:      92 kB
$ dd if=/dev/zero of=buf2.bin bs=1M count=512      # 512 МиБ
# вернулось за 0.14 с — это ~3.7 ГиБ/с, быстрее самого диска
$ grep -E '^(Dirty|Writeback):' /proc/meminfo
Dirty:  497728 kB      ← ~486 МиБ лежат только в памяти
Writeback: 5956 kB     ← часть уже отправляется на диск
$ sync                 # 0.14 с
Dirty:     136 kB
```

Счётчик устройства `/sys/block/nvme0n1/stat`, поле «sectors written», за время `sync` вырос на
988 848 секторов × 512 = 483 МиБ.

### 2. Когда ядро само сбрасывает грязные страницы

**[док]** [sysctl vm](https://docs.kernel.org/admin-guide/sysctl/vm.html), значения **[проверено]**
на этой машине:

| Параметр | Значение | Смысл |
|---|---|---|
| `dirty_writeback_centisecs` | 500 (5 с) | flusher-потоки просыпаются раз в 5 секунд |
| `dirty_expire_centisecs` | 3000 (30 с) | данные, грязные дольше 30 с, пишутся при следующем пробуждении |
| `dirty_background_ratio` | 10% | при стольких грязных страницах (от доступной памяти) начинается фоновая запись |
| `dirty_ratio` | 20% | при стольких — сам пишущий процесс начинает писать на диск (и тормозит) |

**[вывод]** Обычный `write()` без `fsync` при небольшой записи попадает на диск примерно через
30–35 секунд: данные должны «состариться» до 30 с, а потоки просыпаются раз в 5 с. При большом
потоке записи — раньше, когда срабатывают пороги `dirty_background_ratio` / `dirty_ratio`.

### 3. Файловая система: delayed allocation, extents, журнал

**[док]** [ext4](https://docs.kernel.org/admin-guide/ext4.html):

- **delalloc** (по умолчанию): «Defer block allocation until just before ext4 writes out the
  block(s) in question» — места выбираются в момент записи на диск, когда известен весь объём, и
  файл ложится непрерывнее;
- **extents**: файл описывается диапазонами «логический блок → физический блок + длина», а не
  списком отдельных блоков;
- **data=ordered** (по умолчанию): данные пишутся в основное место **до** того, как метаданные
  фиксируются в журнале; журналируются только метаданные;
- **commit=5** (по умолчанию): транзакция журнала живёт не дольше 5 секунд.

**[проверено]** extents файла в 512 МиБ (`filefrag` из e2fsprogs):

```
$ /usr/sbin/filefrag -v buf.bin
File size of buf.bin is 536870912 (131072 blocks of 4096 bytes)
 ext:     logical_offset:        physical_offset: length:
   0:        0..   14335:  149110784.. 149125119:  14336:
   1:    14336..   16383:  149127168.. 149129215:   2048:
   …
```

Первый extent — 14 336 блоков по 4 КиБ (56 МиБ) подряд.

### 4. Блочный уровень

**[док]** [blk-mq](https://docs.kernel.org/block/blk-mq.html):

- запрос от ФС приходит как `struct bio`; из одного или нескольких bio собирается
  `struct request`, который уходит драйверу;
- программные очереди (по одной на CPU) могут сливать запросы к соседним секторам;
- планировщик ввода-вывода может переупорядочивать запросы ради скорости или справедливости;
  `none` — без переупорядочивания.

**[проверено]** На NVMe: `scheduler = [none] mq-deadline`, `nr_requests = 1023`,
`max_sectors_kb = 128` (самый большой запрос к устройству — 128 КиБ). **[вывод]** Для NVMe
переупорядочивание почти ничего не даёт: у SSD нет головки, которую надо гонять, а внутренний
параллелизм контроллер использует сам; для HDD планировщик полезнее.

### 5. Устройство и его кеш; fsync

**[док]** fsync(2) ([man](https://man7.org/linux/man-pages/man2/fsync.2.html)):

- fsync «transfers ("flushes") all modified in-core data of … the file to the disk device»,
  включая метаданные; «This includes writing through or flushing a disk cache if present»;
- `fdatasync` не сбрасывает метаданные, которые не нужны для чтения данных (например, время
  изменения);
- **«Calling fsync() does not necessarily ensure that the entry in the directory containing the
  file has also reached disk»** — для нового файла нужен ещё `fsync` на дескриптор каталога.

**[док]** open(2) ([man](https://man7.org/linux/man-pages/man2/open.2.html)):

- `O_SYNC` — каждая запись завершается только после сброса данных и метаданных («file integrity
  completion»); `O_DSYNC` — данных и только нужных для их чтения метаданных;
- `O_DIRECT` — «Try to minimize cache effects of the I/O to and from this file»: в обход page
  cache, с ограничениями на выравнивание буфера (обычно по логическому блоку, 512 байт).

**[проверено]** Сколько это стоит на этом SSD:

| Как писали | Объём | Время | Комментарий |
|---|---|---|---|
| буферизованно (`dd`) | 512 МиБ | 0.14 с | только в RAM |
| `conv=fsync` (один fsync в конце) | 512 МиБ | 0.36 с | всё реально на диске |
| `oflag=direct` (O_DIRECT) | 512 МиБ | 0.14 с | в обход page cache, но кеш диска не сбрасывается |
| `oflag=dsync` по 4 КиБ | 2000 × 4 КиБ = 8 МиБ | **8.8 с** | **~4.4 мс на каждую запись** |

**[вывод]** Медленно не «писать», а **ждать подтверждения надёжности** на каждой маленькой записи:
каждый `O_DSYNC`-write заставляет ядро и диск сбросить кеш. Поэтому базы данных группируют
записи и делают один fsync на пачку (group commit).

---

## 7. Путь чтения: от read() до буфера программы

```
программа: read(fd, buf, 4096)
   │
   ▼
page cache: страница уже в памяти?
   ├── да  ─► скопировать в buf, готово (без диска)
   └── нет ─► ext4: смещение в файле → физический блок (extents)
               ├─ readahead: прочитать заранее следующие страницы (до read_ahead_kb)
               ▼
              bio → request → драйвер → устройство
               ▼
              DMA в страницу page cache → скопировать в buf
```

**[док]** mm concepts: «Whenever a file is read, the data is put into the page cache to avoid
expensive disk access on the subsequent reads.» **[док]** sysfs-block: `read_ahead_kb` —
«Maximum number of kilobytes to read-ahead for filesystems on this block device»; здесь 128 КиБ
**[проверено]**.

**[проверено]**:

```bash
$ fincore buf.bin direct.bin
  RES  PAGES  SIZE FILE
 512M 131072  512M buf.bin       ← записан через page cache — весь в памяти
   0B      0  512M direct.bin    ← записан с O_DIRECT — в кеш не попал
```

| Чтение 512 МиБ | Время | Скорость |
|---|---|---|
| из page cache (повторное) | 0.043 с | ~11.7 ГиБ/с |
| `iflag=direct` (с диска, в обход кеша) | 0.174 с | ~2.9 ГиБ/с |

Свободная память в Linux почти всегда занята page cache, и это нормально: **[док]** page cache
относится к «reclaimable» памяти и освобождается, когда память нужна программам. Сбросить его
принудительно можно через `/proc/sys/vm/drop_caches` (root), но документация предупреждает: «use
outside of a testing or debugging environment is not recommended»
([sysctl vm](https://docs.kernel.org/admin-guide/sysctl/vm.html)).

---

## 8. Что теряется при отключении питания

**[вывод]** из источников выше, по уровням:

| Где данные | Что будет при отключении питания | Источник фактов |
|---|---|---|
| Буфер программы, не вызван `write()` | потеряны | — |
| Page cache (dirty), `write()` вернулся | потеряны; обычно это последние ~30–35 с записи | vm sysctl |
| Журнал ext4 | метаданные откатятся к последней транзакции; до ~5 с изменений | ext4 `commit=5` |
| Кеш записи диска (`write back`) | могут потеряться, если не было flush/FUA | sysfs `write_cache`, `fua` |
| После `fsync()` | на постоянном носителе | fsync(2) |

Надёжная замена файла — классический приём **[вывод]**, опирающийся на fsync(2):

1. записать новые данные во временный файл в том же каталоге;
2. `fsync(временный файл)`;
3. `rename(временный, целевой)` — заменяет файл целиком;
4. `fsync(каталог)` — потому что fsync файла «does not necessarily ensure that the entry in the
   directory … has also reached disk».

---

## 9. Шпаргалка команд

Всё **[проверено]** без root, кроме отмеченного.

```bash
# устройства, размеры в байтах и «человеческих» GiB
lsblk -o NAME,SIZE,TYPE,ROTA,TRAN,MODEL,FSTYPE,MOUNTPOINT
lsblk -b -d -o NAME,SIZE,MODEL

# свойства очереди устройства
q=/sys/block/nvme0n1/queue
cat $q/logical_block_size $q/physical_block_size $q/rotational $q/scheduler \
    $q/read_ahead_kb $q/max_sectors_kb $q/write_cache $q/fua $q/discard_granularity

# начало раздела (в секторах по 512) и выравнивание
cat /sys/class/block/nvme0n1p6/start

# место: степени 1024 / степени 1000 / байты / блоки и inode
df -h /home; df -H /home; df -B1 /home
stat -f -c 'block=%S total=%b free=%f avail=%a inodes=%c' /home

# файл: размер, выделенные блоки, extents, сколько в page cache
stat -c 'size=%s blocks=%b x %B io_block=%o' файл
/usr/sbin/filefrag -v файл
fincore файл

# грязные страницы и параметры writeback
grep -E '^(Dirty|Writeback|Cached):' /proc/meminfo
cat /proc/sys/vm/dirty_{background_ratio,ratio,expire_centisecs,writeback_centisecs}

# счётчики устройства: поля 3 и 7 — секторы прочитано/записано (по 512 байт)
cat /sys/block/nvme0n1/stat
iostat -dx nvme0n1 1          # r/s, w/s, задержки, %util (пакет sysstat)

# эксперименты (в каталоге на нужном разделе)
dd if=/dev/zero of=t.bin bs=1M count=512                 # через page cache
dd if=/dev/zero of=t.bin bs=1M count=512 conv=fsync      # с fsync в конце
dd if=/dev/zero of=t.bin bs=1M count=512 oflag=direct    # O_DIRECT
dd if=/dev/zero of=t.bin bs=4k count=2000 oflag=dsync    # fsync на каждую запись
dd if=t.bin of=/dev/null bs=1M iflag=direct              # чтение мимо кеша
sync                                                     # сбросить всё грязное

# TRIM
systemctl list-timers fstrim.timer
sudo fstrim -v /home                                     # root

# только root
sudo dumpe2fs -h /dev/nvme0n1p6     # параметры ext4: журнал, резерв, inode
sudo tune2fs -m 1 /dev/nvme0n1p6    # уменьшить резерв root до 1%
```

---

## 10. Ссылки

Стандарты и определения:

- [NIST — Prefixes for binary multiples](https://physics.nist.gov/cuu/Units/binary.html)
- [POSIX `<limits.h>` (CHAR_BIT)](https://pubs.opengroup.org/onlinepubs/9799919799/basedefs/limits.h.html)
- [cppreference — C memory model](https://en.cppreference.com/w/c/language/memory_model)
- [Wikipedia — Byte](https://en.wikipedia.org/wiki/Byte) (история)

Документация ядра Linux:

- [sysctl/vm — dirty_*, drop_caches](https://docs.kernel.org/admin-guide/sysctl/vm.html)
- [Memory management concepts — page cache](https://docs.kernel.org/admin-guide/mm/concepts.html)
- [ABI sysfs-block — /sys/block/*/queue/*](https://www.kernel.org/doc/Documentation/ABI/stable/sysfs-block)
- [I/O statistics — /sys/block/*/stat](https://docs.kernel.org/admin-guide/iostats.html)
- [blk-mq](https://docs.kernel.org/block/blk-mq.html)
- [ext4 admin guide](https://docs.kernel.org/admin-guide/ext4.html)
- [`include/linux/blk_types.h` — SECTOR_SIZE](https://github.com/torvalds/linux/blob/master/include/linux/blk_types.h)

Man-страницы:

- [write(2)](https://man7.org/linux/man-pages/man2/write.2.html),
  [fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html),
  [open(2)](https://man7.org/linux/man-pages/man2/open.2.html),
  [stat(3type)](https://man7.org/linux/man-pages/man3/stat.3type.html),
  [mke2fs(8)](https://man7.org/linux/man-pages/man8/mke2fs.8.html),
  [fstrim(8)](https://man7.org/linux/man-pages/man8/fstrim.8.html)

Производители и интерфейсы:

- [Seagate — почему диск показывает меньше, чем на этикетке](https://www.seagate.com/support/kb/why-does-my-hard-drive-report-less-capacity-than-indicated-on-the-drives-label-172191en/)
- [Western Digital — Advanced Format, 512e/4Kn](https://support-en.wd.com/app/answers/detail/a_id/20968)
- [SATA-IO — SATA 6Gb/s](https://www.sata-io.org/sites/default/files/documents/SATA-6Gbs-Fast-Just-Got-Faster_1.pdf)
- [Thomas-Krenn — Serial ATA Standards (8b/10b)](https://www.thomas-krenn.com/en/wiki/Serial_ATA_Standards)

Статьи:

- [Agrawal et al. — Design Tradeoffs for SSD Performance (USENIX ATC 2008)](https://www.usenix.org/legacy/event/usenix08/tech/full_papers/agrawal/agrawal.pdf)
