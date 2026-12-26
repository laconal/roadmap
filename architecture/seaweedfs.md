# SeaweedFS: как устроен и где подводные камни

Конспект по SeaweedFS для понимания того, что происходит под капотом. Версия, на которой всё
проверялось: `chrislusf/seaweedfs:latest` = **4.48** (`weed version` → `30GB 4.48 530be3e37`).

Каждое утверждение помечено источником:

- **[док]** — официальная wiki или README проекта, ссылка рядом;
- **[-h]** — справка самого бинарника 4.48 (`weed server -h`, `weed scaffold -config=…`, `-h` у
  команд `weed shell`). Где она расходится с wiki, верить бинарнику: wiki местами отстаёт;
- **[код]** — исходники на GitHub (`weed/server`, `weed/topology`, `weed/storage`), ссылка рядом;
- **[статья]** — научные статьи, на которых основан дизайн (Haystack, f4), с указанием раздела;
- **[проверено]** — воспроизведено руками на 4.48 (команды и вывод приведены);
- **[вывод]** — мой расчёт или логическое следствие из источников выше. Это не цитата, проверять
  его стоит по исходным фактам, на которые он опирается.

Если чего-то нет ни в документации, ни в коде, ни в эксперименте, так и написано.

Содержание:

1. [Общая картина](#1-общая-картина)
2. [Теория: почему SeaweedFS устроен так](#2-теория-почему-seaweedfs-устроен-так)
3. [Volume](#3-volume--основа-всего)
4. [Collection и раскладка (layout)](#4-collection-и-раскладка-layout)
5. [Master](#5-master--кто-куда-пишет)
6. [Рост volume: когда создаётся новый volume](#6-рост-volume-когда-создаётся-новый-volume)
7. [Filer](#7-filer--файлы-каталоги-чанки)
8. [S3 gateway](#8-s3-gateway)
9. [Удаление и vacuum](#9-удаление-и-vacuum)
10. [TTL](#10-ttl)
11. [Репликация и erasure coding](#11-репликация-и-erasure-coding)
12. [Настройки](#12-настройки)
13. [Запуск локально](#13-запуск-локально)
14. [Шпаргалка команд](#14-шпаргалка-команд)
15. [Сводка подводных камней](#15-сводка-подводных-камней)
16. [Как это применено в synapse](#16-как-это-применено-в-synapse)
17. [Ссылки](#17-ссылки)

---

## 1. Общая картина

```
            S3-клиент (aws cli, @aws-sdk/client-s3)
                         │  :8333
                         ▼
                 ┌───────────────┐
                 │  S3 gateway   │  bucket → collection, ключ → путь /buckets/<bucket>/<key>
                 └───────┬───────┘
                         │
                 ┌───────▼───────┐   метаданные (каталоги, имена, список чанков)
                 │     Filer     │──► filer store (по умолчанию leveldb2 в <dir>/filerldb2)
                 └───┬───────┬───┘
     "дай fid"       │       │  записать/прочитать чанк
                ┌────▼──┐  ┌─▼──────────────┐
                │Master │  │ Volume server  │  .dat/.idx файлы volume на диске
                │ :9333 │◄─┤ :8080          │  heartbeat: какие volume, сколько занято
                └───────┘  └────────────────┘
```

Слои снизу вверх:

1. **Volume server + master** — «голое» хранилище блобов. Нет имён файлов и каталогов, есть
   только идентификатор файла `fid` вида `3,01637037d6`.
2. **Filer** — добавляет поверх блобов файловую систему: пути, каталоги, метаданные, разбиение
   больших файлов на чанки.
3. **S3 gateway** — переводит S3 API в операции filer.

**[док]** README: master «not in the read path», клиенты кешируют, на каком сервере какой
volume, и читают напрямую с volume server; filer и S3 gateway — stateless, их можно масштабировать
горизонтально. Источник: [README](https://github.com/seaweedfs/seaweedfs#readme),
[Components](https://github.com/seaweedfs/seaweedfs/wiki/Components).

Порты по умолчанию **[-h]**: master `9333`, volume `8080`, filer `8888`, S3 `8333`. gRPC-порт
каждого компонента = HTTP-порт + 10000 (`19333`, `18080`, `18888`) **[док]**
[FAQ](https://github.com/seaweedfs/seaweedfs/wiki/FAQ).

---

## 2. Теория: почему SeaweedFS устроен так

### 2.1 Проблема маленьких файлов

**[док]** README: хранилище блобов в SeaweedFS «started from Facebook's Haystack», а erasure
coding «takes ideas from f4». Поэтому почти всё в устройстве SeaweedFS объясняется статьёй
[Finding a needle in Haystack: Facebook's photo storage](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Beaver.pdf)
(OSDI 2010).

**[статья]** Haystack, §1–2. У Facebook было 260 млрд картинок (20+ ПБ), нагрузка «written once,
read often, never modified, and rarely deleted». Сначала каждая фотография лежала отдельным файлом
на NAS, смонтированном по NFS. Узким местом оказались не данные, а **метаданные файловой
системы**:

- при тысячах файлов в каталоге чтение одной фотографии стоило больше 10 дисковых операций;
- после уменьшения каталогов до сотен файлов — всё равно 3 операции: прочитать метаданные
  каталога, прочитать inode, прочитать сам файл (§2.2);
- кешировать всё нельзя: популярные фотографии отдаёт CDN, а до хранилища доходит «long tail»
  редких запросов, которые как раз в кеш не попадают (§2.2).

Вывод статьи: держать метаданные **в оперативной памяти**, а для этого сократить их на файл до
нескольких байт. Для сравнения в §3.6.2: `xfs_inode_t` в Linux — 536 байт, а Haystack тратит
около 10 байт памяти на фотографию.

### 2.2 Идея: много файлов в одном большом файле

**[статья]** Haystack, §3: «it stores multiple photos in a single file and therefore maintains very
large files». Один физический volume — это один большой файл (в статье 100 ГБ) из superblock и
последовательности *needle*. Сервер держит в памяти отображение «id фотографии → смещение и
размер», поэтому чтение — это один lookup в памяти и одна дисковая операция.

Соответствие понятий **[вывод]** по статье и документации SeaweedFS:

| Haystack | SeaweedFS | Что делает |
|---|---|---|
| Directory | master | знает, где какой volume, выбирает volume для записи, помечает полные |
| Store | volume server | хранит volume, держит индекс в памяти |
| Cache | — | прямого аналога в базовой схеме нет: клиенты кешируют расположение volume, а горячие файлы отдаёт CDN или reverse proxy; кеш для облачных хранилищ — отдельный режим Cloud Drive [док README] |
| logical / physical volume | volume / его реплики | реплики одного volume на разных серверах |
| needle | needle | один файл внутри volume |
| cookie | cookie в fid | защита от перебора URL |
| index file | `.idx` | индекс для быстрого старта |
| compaction | vacuum | переписать volume без удалённого |
| read-only volume у заполненной машины | volume убирается из `writables` | в заполненный volume больше не пишут |
| — | filer | имена, каталоги, чанки — в Haystack их хранило приложение |

### 2.3 Append-only журнал и его следствия

Volume работает как журнал: данные только **дописываются в конец**. Это та же идея, что у
log-structured файловых систем ([Rosenblum, Ousterhout, 1992](https://people.eecs.berkeley.edu/~brewer/cs262/LFS.pdf)):
запись последовательная и дешёвая, а за удаление и перезапись платят позже, сборкой мусора.

- **Обновление** **[статья]** §3.4.2: Haystack запрещает перезаписывать needle; изменение — это
  новый needle с тем же ключом, а актуальна версия с наибольшим смещением.
- **Удаление**:
  - **[статья]** §3.4.3: в Haystack ставится флаг удаления в памяти и в самом needle,
    «the space occupied by deleted needles is for the moment lost»;
  - **[док]** в SeaweedFS удаление дописывает в `.dat` запись нулевого размера (tombstone) и
    отражается в индексе — то есть даже удаление не правит старые байты
    ([issue #11864](https://github.com/seaweedfs/seaweedfs/issues/11864)).
- **Сборка мусора** **[статья]** §3.6.1: compaction копирует needle в новый файл, пропуская
  удалённые и дубликаты; удаления во время копирования пишутся в оба файла; в конце файлы и
  структуры в памяти атомарно подменяются. **[док]** В SeaweedFS это vacuum: volume на время
  становится read-only, создаётся новый volume только с живыми файлами, затем подменяется.
  В Haystack за год удалялось около 25% фотографий (§3.6.1) — то есть мусор неизбежен.
- **Индекс** **[статья]** §3.4.4: `.idx` — это контрольная точка индекса в памяти, чтобы не читать
  терабайты при старте. В Haystack он обновлялся асинхронно, и при старте сервер дочитывал
  needle без записей в индексе («orphans»). **[док]** В SeaweedFS порядок другой: сначала `.dat`,
  потом `.idx`, и только потом ответ клиенту
  ([issue #11864](https://github.com/seaweedfs/seaweedfs/issues/11864)).

### 2.4 Формат на диске

**Superblock** — первые 8 байт `.dat` **[код]**
([`super_block.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/storage/super_block/super_block.go)):

```
байт 0      версия формата
байт 1      схема репликации (000, 001, 010 …)
байты 2–3   TTL
байты 4–5   сколько раз volume сжимался (CompactionRevision)
байты 6–7   размер дополнительного блока (в комментарии кода ещё «Reserved»)
```

Отсюда **[вывод]**: репликация и TTL записаны в самом volume — поэтому они свойство volume, а не
отдельного файла, и volume с разным TTL или репликацией не смешиваются.

**Needle** **[код]** ([`needle.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/storage/needle/needle.go)):

| Поле | Комментарий в коде |
|---|---|
| `Cookie` | «random number to mitigate brute force lookups» |
| `Id` | «needle id» — ключ файла из fid |
| `Size` | «sum of DataSize,Data,NameSize,Name,MimeSize,Mime» |
| `Data` | «The actual file data» |
| `Flags` | «boolean flags» |
| `Name`, `Mime` | «maximum 255 characters» |
| `Pairs` | «additional name value pairs, json format, maximum 64kB» |
| `LastModified` | хранится 5 байт |
| `Ttl` | |
| `Checksum` | «CRC32 to check integrity» |
| `AppendAtNs` | «append timestamp in nano seconds» (версия 3) |
| `Padding` | «Aligned to 8 bytes» |

Комментарий к структуре: «Needle file size is limited to 4GB for now».

**Запись индекса** — 16 байт: id needle (8), смещение (4), размер (4) **[док]** README («16-byte
index entry per blob»), issue #11864.

### 2.5 Предел размера volume: 32 ГиБ в формате, 30 ГиБ в настройке

Это два разных числа:

| Число | Что это | Источник |
|---|---|---|
| **32 ГиБ** | физический предел формата: больше volume адресовать нельзя | [код] |
| **30 ГиБ** (30720 МБ) | значение `-master.volumeSizeLimitMB` по умолчанию **и максимум**, который разрешает master | [-h], [проверено] |

**Откуда 32 ГиБ.** **[код]** [`offset_4bytes.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/storage/types/offset_4bytes.go):

```go
OffsetSize                   = 4
MaxPossibleVolumeSize uint64 = 4 * 1024 * 1024 * 1024 * 8 // 32GB
```

**[вывод]** Смещение в индексе — 4 байта, но хранится не в байтах, а в единицах по 8 байт
(needle выровнены по 8 байт, при чтении смещение умножается на `NeedlePaddingSize`). 2³² × 8 байт =
32 ГиБ — больше адресовать нельзя. Сборка `large_disk` собирается с тегом `5BytesOffset`:
2⁴⁰ × 8 = 8 ТиБ, что совпадает с README «Volumes up to 8TB with the large-disk build». Формат
индекса у сборок разный — поэтому FAQ запрещает их смешивать. Префикс `30GB` в `weed version`
(`30GB 4.48 530be3e37`) обозначает именно обычную сборку.

**Откуда 30 ГиБ.** **[проверено]** master обычной сборки не стартует с лимитом выше 30720 МБ:

```
$ weed master -volumeSizeLimitMB=32768
F… master.go:170 volumeSizeLimitMB should not exceed 30720
```

(то же при 40000). Wiki местами пишет «30000» и «30GB» — это старое значение.

**Зачем зазор в 2 ГиБ.** **[вывод]** Лимит в настройке мягкий: master перестаёт направлять запись
в volume, когда тот **уже** достиг лимита, а начатые записи дописываются (в тесте volume на 25 МБ
дорастал до 30 МБ). Зазор между 30 и 32 ГиБ, по всей видимости, нужен, чтобы такое перерастание не
вышло за физический предел формата. В документации причина не названа.

### 2.6 Цена хранения: память, место, перезапись

**[вывод]** на основе фактов выше.

**Память.** Индекс в памяти ~20 байт на файл [док Optimization]: 100 млн файлов ≈ 2 ГБ памяти на
volume servers, 1 млрд ≈ 20 ГБ. Если памяти мало — `-volume.index=leveldb`, ценой чуть более
медленного чтения [док], или EC для холодных volume, где индекс не держится в памяти [док].

**Место и перезапись при vacuum.** Пусть порог vacuum = `t` (доля удалённого в volume):

- **перерасход места**: до vacuum volume может содержать до `t` мусора, то есть занимать до
  `1 / (1 − t)` от объёма живых данных;
- **перезапись**: чтобы вернуть `t·V` байт, vacuum копирует `(1 − t)·V` живых байт, то есть пишет
  `(1 − t) / t` байт на каждый возвращённый байт.

| Порог `t` | Перерасход места (худший случай) | Байт перезаписи на 1 освобождённый |
|---|---|---|
| 0.3 (по умолчанию) | до 1.43× | 2.3 |
| 0.1 | до 1.11× | 9 |
| 0.05 | до 1.05× | 19 |
| 0.01 | до 1.01× | 99 |

Это классический компромисс log-structured хранилищ: меньше мусора на диске — больше лишних
записей. Низкий порог дёшев, когда volume маленькие и удалений немного; FAQ поэтому и советует
маленькие volume при частых удалениях.

**Фрагментация слотов.** Место внутри volume принадлежит одной раскладке. Если `B` бакетов держат
по одному недозаполненному volume размером `V`, то другой бакет в худшем случае не может
использовать до `(B − 1) × V`. **[проверено]** 15 бакетов × 25 МБ = 375 МБ из 1 ГиБ оказались
недоступны шестнадцатому бакету. Чем мельче volume, тем меньше теряется, но тем больше volume и
файлов на диске.

### 2.7 Размещение данных: центральный master вместо хеширования

**[док]** README сравнивает с Ceph: SeaweedFS «has a centralized master group to look up free
volumes» и пишет в любой writable volume (при ошибке записи выбирает другой), а Ceph «uses CRUSH
hashing to automatically manage data placement», и изменение топологии ведёт к переносу данных.

Следствия **[вывод]**:

- добавить сервер = просто получить новые слоты: новые записи пойдут туда, старые данные никуда
  не переезжают; выравнивать распределение — вручную (`volume.balance`) или maintenance-скриптом;
- для записи нужен master (`/dir/assign`), для чтения — нет: master «not in the read path» [док],
  клиенты кешируют, где какой volume;
- master не хранит ничего про отдельные файлы — только про volume. README: кластер с миллиардами
  файлов — это «a few thousand volumes».

**Raft.** **[док]** Masters — «one or a Raft group of three», лидер выбирается голосованием и
только он выдаёт fid. **[вывод]** из модели Raft ([raft.github.io](https://raft.github.io/)):
решения принимаются большинством, поэтому 3 master переживают отказ одного, 5 — двух, а чётное
число узлов отказоустойчивости не добавляет. Счётчик ключей fid хранится в `[master.sequencer]`
(`raft` или `snowflake`) [-h] — это и даёт уникальные ключи на весь кластер.

### 2.8 Согласованность

**Реплики** **[док]** Replication: «all the writes are strongly consistent» — запись успешна, только
если записались все N реплик; читать можно с любой (R = 1). **[вывод]** Это кворум W = N, R = 1:
W + R > N, поэтому чтение всегда видит последнюю успешную запись; цена — запись недоступна, если
недоступна хоть одна реплика (такой volume становится read-only, и запись идёт в другой).

**Два уровня метаданных.** Данные описаны дважды: в filer store (путь → список fid) и в индексе
volume (needle id → смещение). **[док]** Filer сначала заливает данные на volume servers, затем
пишет метаданные. **[вывод]** Поэтому при сбое между шагами остаются данные без метаданных
(«сироты»), но не метаданные без данных. Сирот ищет `volume.fsck` («Finds volume entries that the
filer doesn't reference») [док]; незавершённые multipart-загрузки чистит `s3.clean.uploads`
(есть в шаблоне maintenance-скриптов) [-h]. Обратная сторона: потеря filer store делает данные
недоступными по именам, хотя сами байты остаются в volume.

### 2.9 Модель безопасности

- **Cookie** защищает от **угадывания** fid **[статья]** §3.4.1 («effectively eliminates attacks
  aimed at guessing valid URLs»), а не от доступа: кто знает fid, тот читает файл.
- **JWT** — опционально, через `security.toml` **[-h]**: master выдаёт токен на запись конкретного
  файла, volume server его проверяет, токен живёт 10 секунд; отдельные ключи для чтения и для
  filer.
- **Без `security.toml`** volume server и filer принимают запросы без авторизации.
  **[проверено]** `DELETE` на volume server по fid выполнился без какого-либо токена; filer отдаёт
  файлы бакетов в обход S3-учётных данных. Авторизация есть только на S3 gateway (`-s3.config`).
  **[вывод]** Порты master, volume и filer должны быть только во внутренней сети.

### 2.10 Горячие, тёплые и холодные данные

**[статья]** [f4: Facebook's Warm BLOB Storage System](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/muralidhar)
(OSDI 2014) делит блобы на «hot BLOBs that are accessed frequently and warm BLOBs that are
accessed far less often» и для тёплых снижает «effective-replication-factor from 3.6 to either 2.8
or 2.1».

**[док]** В SeaweedFS это три уровня:

| Данные | Как хранятся | Цена по месту |
|---|---|---|
| горячие | реплики (`001`, `010` …) | N копий |
| тёплые | erasure coding 10+4 в фоне | ~1.4× |
| холодные | cloud tier: весь volume уезжает в облако «while keeping one-read access» | место в облаке |

EC-volume только читаются и удаляются, а для vacuum их надо сначала вернуть в обычный вид
[док] — то есть EC подходит для данных, которые уже «остыли» и не меняются.

---

## 3. Volume — основа всего

### Что это

**[док]** Volume — это один большой файл, в который подряд упакованы много маленьких файлов
(в терминах SeaweedFS — *needle*). Он только дописывается в конец (append-only). Для каждого
файла в памяти volume server хранится запись индекса: README называет 16 байт на блоб,
Optimization — «roughly about 20 bytes» на файл с учётом накладных расходов.
Отсюда главная идея SeaweedFS: найти файл = один lookup в памяти + одно чтение с диска, без inode
на каждый файл, как в обычной ФС. Источники: [README](https://github.com/seaweedfs/seaweedfs#readme),
[Optimization](https://github.com/seaweedfs/seaweedfs/wiki/Optimization).

На диске у каждого volume три файла **[проверено]**:

```
/data/demo_9.dat    данные (needle подряд)
/data/demo_9.idx    индекс: needle id → смещение, размер (по 16 байт на запись)
/data/demo_9.vif    служебная информация о volume
/data/9.dat         volume без collection — имя без префикса
/data/filerldb2/    метаданные filer (leveldb2)
/data/m9333/        метаданные master
```

Порядок записи: сначала needle дописывается в `.dat`, затем запись в `.idx`, и только потом
клиент получает ответ. Удаление — это запись нулевого размера (tombstone), а не стирание данных.
Источник: обсуждение формата в [issue #11864](https://github.com/seaweedfs/seaweedfs/issues/11864)
(отдельной wiki-страницы про формат `.dat`/`.idx` нет, точная разметка — в коде `weed/storage`).

### Идентификатор файла (fid)

`3,01637037d6` = volume id `3` + ключ файла `01` + cookie `637037d6` (оба в hex). Cookie нужен,
чтобы нельзя было перебором угадать URL чужого файла. Источник: описание из ранней версии README
проекта ([зеркало](https://github.com/G-VAR/weed-fs)); в текущей wiki этого описания нет.

**[проверено]** Filer сам раскладывает fid чанка на эти части:

```json
{"file_id":"1,015778be85","size":1048576,
 "fid":{"volume_id":1,"file_key":1,"cookie":1467530885}}
```

**[проверено]** Ключи выдаются по возрастанию одним счётчиком master на весь кластер, а не своим
для каждого volume: подряд выданные fid были `1,010a551d1d`, `2,02447eabe9`, `3,032e939967` —
volume разные, ключи `01`, `02`, `03`. Счётчик хранит `[master.sequencer]` (по умолчанию
`type = "raft"`) **[-h]**. Номера volume тоже сквозные на весь кластер.

### Размер volume и их количество

| Параметр | Что значит | По умолчанию |
|---|---|---|
| `-master.volumeSizeLimitMB` | после этого размера master перестаёт направлять запись в volume | **30720** [-h], он же максимум: больше master не принимает [проверено] (wiki пишет 30000/30GB — устарело); физический предел формата — 32 ГиБ, см. [2.5](#25-предел-размера-volume-32-гиб-в-формате-30-гиб-в-настройке) |
| `-volume.max` | сколько volume (слотов) может держать volume server | **8** [-h] |
| `-volume.max=0` | «free disk space divided by volume size» | [-h] |
| `-volume.fileSizeLimitMB` | максимальный размер одного needle | **256** [-h] |
| `-volume.minFreeSpace` / `-volume.minFreeSpacePercent` | если на диске меньше — **все volume становятся read-only** | 1% [-h] |
| `-master.volumePreallocate` | заранее зарезервировать место под volume на диске | выключено [-h] |

Важные следствия:

- **Лимит размера volume мягкий.** [-h] формулировка: «Master stops directing writes to oversized
  volumes». Volume может перерасти лимит на размер последней записи. **[проверено]** при
  лимите 25 МБ volume дорастали до 28–30 МБ: S3 пишет чанками по 4 МБ (см. раздел 7).
- **`-volume.max=0`** считает количество слотов от свободного места. **[проверено]**:
  `Max 3984` при volume 200 МБ и 778 ГиБ свободного места на диске (3984 × 200 МБ ≈ 778 ГиБ).
- **Preallocate** занимает место на диске сразу, и «other volumes can't use it even if `df`
  shows it as free» [док] [FAQ](https://github.com/seaweedfs/seaweedfs/wiki/FAQ).
- **Сборки `large_disk` несовместимы с обычными** (у них volume до 8 ТБ). Смешивать в одном
  кластере нельзя [док] [FAQ](https://github.com/seaweedfs/seaweedfs/wiki/FAQ). Версия
  `30GB 4.48` — обычная сборка.

### Автоматическое сжатие

**[док]** Текстовые файлы автоматически сжимаются gzip «based on the file extension or mime
type» ([Volume-Server-API](https://github.com/seaweedfs/seaweedfs/wiki/Volume-Server-API),
[Getting-Started](https://github.com/seaweedfs/seaweedfs/wiki/Getting-Started)).

**[проверено]** Текстовый файл в 32 001 байт занял в volume **280 байт**. Через S3 размер объекта
при этом показывается исходный (32 001). Следствие: `Size` volume ≠ сумма размеров объектов в S3.

---

## 4. Collection и раскладка (layout)

**[док]** Collection — именованная группа volume. Удаление collection удаляет все её volume
целиком, поэтому удаление S3-бакета мгновенное. **Каждый S3-бакет — отдельная collection**
(с 3.51 имя `filerGroup_bucketname`, без filer group — просто `bucketname`).
Источники: [Components](https://github.com/seaweedfs/seaweedfs/wiki/Components),
[Amazon-S3-API](https://github.com/seaweedfs/seaweedfs/wiki/Amazon-S3-API).

### Раскладка (layout)

Внутри master volume группируются не просто по collection, а по **раскладке** — комбинации
collection + replication + TTL + disk type. **[док]** FAQ: «Each different replication,
collection, TTL, or disk type also needs its own set of volumes». **[код]** В
[`volume_layout.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/topology/volume_layout.go)
у каждой раскладки свои списки `writables` и `crowded`. В `/dir/status` раскладки видны как
`Topology.Layouts[]`.

**[проверено]** У одного бакета может быть несколько раскладок: после включения TTL для бакета
`life` в `/dir/status` стало две записи — обычная и с `ttl: "1d"`, у каждой свой volume:

```json
{"collection":"life","ttl":"","writables":[10]}
{"collection":"life","ttl":"1d","writables":[11]}
```

### Главный подводный камень: место привязано к раскладке

- место внутри volume доступно **только своей раскладке** (бакету + TTL + репликации);
- слоты (`-volume.max`) общие на весь volume server;
- поэтому 10 бакетов с небольшим количеством данных держат минимум 10 полупустых volume, и это
  место недоступно остальным бакетам.

**[проверено]** Лимит 40 volume × 25 МБ (1 ГиБ). В 15 бакетов положили по 100 КБ — каждый занял
свой volume. Шестнадцатый бакет смог записать только **625 МБ** (25 оставшихся слотов × 25 МБ),
после чего запись в него стала падать, хотя суммарно данных было ~630 МБ из 1 ГиБ.

Квот «на collection» в смысле количества volume нет. Один бакет может забрать все слоты
**[проверено]**: при 5 слотах одна collection заняла все 5, после чего запись в другую
collection вернула `No writable volumes and no free volumes left`.

### Служебный volume без collection

**[проверено]** В `weed server -s3` сам по себе появляется volume с `Collection: ""` (в тесте
3 файла, 18 КБ), хотя мы туда ничего не писали. Он занимает слот (при росте по умолчанию — сразу
7 слотов). Что именно туда пишется, документация не описывает.

---

## 5. Master — кто куда пишет

**[док]** Master хранит топологию: какие volume на каких серверах. Работает Raft-кластером
(обычно 1 или 3 узла), лидер выдаёт fid и выбирает volume для записи; volume servers шлют
лидеру heartbeat. Источник: [Components](https://github.com/seaweedfs/seaweedfs/wiki/Components).

### Выдача fid: `/dir/assign`

**[док]** `/dir/assign` «only increase a number in master server's memory» — дёшево. Параметры:
`collection`, `replication`, `ttl`, `count`, `dataCenter`, `rack`, `disk` и др.
Источник: [Master-Server-API](https://github.com/seaweedfs/seaweedfs/wiki/Master-Server-API).

### Полезные эндпоинты master

| Эндпоинт | Что даёт |
|---|---|
| `/cluster/status` | лидер, пиры |
| `/dir/status` | `Topology.Max`, `Topology.Free` (сколько ещё volume можно создать), `Layouts[]` с `collection`, `replication`, `ttl` и `writables` (id volume, куда ещё можно писать) |
| `/vol/status` | все volume: `Size`, `FileCount`, `DeleteCount`, `DeletedByteCount`, `ReadOnly`, `Collection`, `Ttl` |
| `/dir/lookup?volumeId=9` | где лежит volume |
| `/vol/grow?count=N&collection=…` | создать volume заранее |
| `/vol/vacuum` | запустить vacuum (см. раздел 9) |
| `/col/delete?collection=…` | удалить collection целиком |

Источник: [Master-Server-API](https://github.com/seaweedfs/seaweedfs/wiki/Master-Server-API).

---

## 6. Рост volume: когда создаётся новый volume

### Сколько volume создаётся за раз

`master.toml`, секция `[master.volume_growth]` **[-h]** (`weed scaffold -config=master`):

```toml
[master.volume_growth]
copy_1 = 7                # create 1 x 7 = 7 actual volumes      (replication 000)
copy_2 = 6                # create 2 x 6 = 12 actual volumes     (010, 001)
copy_3 = 3                # create 3 x 3 = 9 actual volumes      (011)
copy_other = 1            # create n x 1 = n actual volumes
threshold = 0.9           # create threshold
reservation_timeout = "5m"
disable = false           # disables volume growth if true
```

**[док]** Optimization: для volume без репликации «there will be concurrently 7 writable volumes
allocated» — несколько volume нужны для параллельной записи. Для репликации `001` одна логическая
единица роста — это 2 физических volume, поэтому `/vol/grow?count=12&replication=001` «actually
consumes 24 physical volumes».

### Когда master решает создать volume

**[код]** [`volume_layout.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/topology/volume_layout.go):

1. **Volume заполнен** — `isOversized: Size >= volumeSizeLimit`. Такой volume убирается из
   `writables` раскладки (`removeFromWritable`). Он остаётся читаемым и удаляемым.
2. **Volume «переполнен» (crowded)** — `effectiveSize > volumeSizeLimit × threshold` (0.9).
3. **Нужен рост раскладки**:
   - `PickForWrite` при пустом `writables` возвращает ошибку `No writable volumes` и флаг
     `shouldGrow`;
   - `ShouldGrowVolumes`: `writable <= crowded`, то есть все writable volume уже crowded;
   - при запросе с `dataCenter`/`rack`/`dataNode` — если там нет writable volume ниже порога.
4. Одновременно выполняется только один рост раскладки (`AddGrowRequestIfAbsent`).
5. Если свободных слотов нет (`Topology.Free = 0`), рост невозможен, и запись получает
   `No writable volumes and no free volumes left for {"collection":…}` **[проверено]**.

### Что получилось на практике **[проверено]**

`copy_1 = 1`, `-master.volumeSizeLimitMB=10`, запись в бакет файлов по 1 МБ без сжатия:

```
после s3 mb:  volumes []                writables []        ← бакет создан, volume ещё нет
после 1 МБ:   v1=1MB                    writables [1]       ← volume создан при первой записи
...
после 9 МБ:   v1=9MB                    writables [1]
после 10 МБ:  v1=10MB                   writables []        ← Size >= limit: убран из writables
после 11 МБ:  v1=10MB v3=1MB            writables [3]       ← новый volume при следующей записи
...
после 20 МБ:  v1=10MB v3=10MB           writables []
после 21 МБ:  v1=10MB v3=10MB v4=1MB    writables [4]
```

Повтор с файлами по 512 КБ: на 9.5 МБ (уже больше 90%) новый volume **не** появился заранее —
он создался только при записи после заполнения до 10 МБ. То есть механизм crowded в коде есть,
но в конфигурации «один сервер, одна collection» 4.48 растёт по факту заполнения. В многосерверной
конфигурации поведение может отличаться (`PlanRackAwareGrowth` в коде) — не проверялось.

Номер `v2` в примере пропущен: его в это время получил служебный volume без collection —
номера volume общие на кластер.

### Полный список причин появления нового volume

| Ситуация | Что происходит | Источник |
|---|---|---|
| Первая запись в новый бакет / collection | создаётся `copy_N` volume (по умолчанию 7) | [-h], [проверено] |
| `s3 mb` (создание бакета) | volume **не** создаются | [проверено] |
| Все writable volume раскладки заполнены | следующая запись создаёт `copy_N` новых | [код], [проверено] |
| Все writable volume crowded (> 90%) | рост по коду (`ShouldGrowVolumes`) | [код]; на одном сервере не наблюдалось |
| Запись с новым TTL в бакет | новая раскладка → свои `copy_N` volume | [док], [проверено] |
| Запись с другой репликацией / disk type | новая раскладка | [док] FAQ |
| Ручной `/vol/grow`, `volume.grow` | создаётся указанное количество | [док], [-h] |
| `[master.volume_growth] disable = true` | автоматический рост выключен | [-h] |

### Как ограничить рост

- **`copy_1 = 1`** (и при репликации `copy_2`, `copy_3`) в `master.toml` — каждая раскладка растёт
  по одному volume. **[проверено]** 3 бакета → 3 volume вместо 21.
- **`fs.configure -locationPrefix=/buckets/<bucket>/ -volumeGrowthCount=N -apply`** — число роста
  для конкретного бакета **[док]**
  [Amazon-S3-API](https://github.com/seaweedfs/seaweedfs/wiki/Amazon-S3-API),
  [Path-Specific-Configuration](https://github.com/seaweedfs/seaweedfs/wiki/Path-Specific-Configuration).
- **Меньше `volumeSizeLimitMB`** — [док] Components советует 1 ГБ или 512 МБ на маленьких дисках,
  потому что каждой collection нужно несколько volume.

**[проверено]** Сколько стоит рост по умолчанию:

- новая collection сразу получает **7 volume** (`demo_8` … `demo_14`);
- с дефолтным `-volume.max=8` первый бакет забирает 7 из 8 слотов. FAQ: «default to 8 volumes.
  Very likely you would need to customize a bit»;
- при `-volume.max=40` слоты закончились на **шестом** бакете (7 × 5 + 5).

---

## 7. Filer — файлы, каталоги, чанки

**[док]** Filer хранит метаданные (путь → запись с информацией о чанках) в подключаемом filer
store: LevelDB, RocksDB, SQLite, MySQL, Postgres, Redis, Cassandra, etcd и т. д. Запись: клиент
отдаёт файл filer, filer заливает данные на volume servers и затем пишет метаданные и список
чанков в store. Чтение: filer находит метаданные и стримит чанки с volume servers.
Источники: [Directories-and-Files](https://github.com/seaweedfs/seaweedfs/wiki/Directories-and-Files),
[README](https://github.com/seaweedfs/seaweedfs#readme).

- **Хранилище метаданных по умолчанию:** `[leveldb2] enabled = true, dir = "./filerldb2"` **[-h]**
  (`weed scaffold -config=filer`); в `weed server` это `<-dir>/filerldb2` **[проверено]**. Потеря
  этого каталога = потеря имён всех файлов, хотя данные в volume останутся.
- **Чанки:** `-filer.maxMB` «split files larger than the limit», **по умолчанию 4** **[-h]**
  (у отдельного `weed filer` wiki упоминает `-maxMB=32` — см.
  [Optimization](https://github.com/seaweedfs/seaweedfs/wiki/Optimization)). Каждый чанк — отдельный
  fid и может лежать в другом volume; поэтому файл может быть больше одного volume
  [док] [Large-File-Handling](https://github.com/seaweedfs/seaweedfs/wiki/Large-File-Handling).
  **[проверено]** объект 10 МБ через S3 → 3 чанка 4 + 4 + 2 МБ:

  ```json
  {"size":10485760,"chunks":[
    {"file_id":"6,31aaa2755c","offset":null,"size":4194304},
    {"file_id":"6,32ff067f8d","offset":4194304,"size":4194304},
    {"file_id":"6,300685ce83","offset":8388608,"size":2097152}]}
  ```

- **Запись метаданных** **[проверено]** (`GET /path?metadata=true` на filer) содержит поля
  `FullPath`, `FileSize`, `Mime`, `Md5`, `TtlSec`, `Content`, `chunks`, `Extended` и др.
- **Маленькие файлы прямо в filer store:** `-filer.saveToFilerLimit` — «Small files smaller than
  this limit can be cached in filer store» **[-h]**. Значения по умолчанию справка не показывает,
  то есть 0 (в Go `flag` значение по умолчанию печатается только если оно ненулевое) — выключено.
- **Настройки по пути:** `fs.configure -locationPrefix=… -collection/-replication/-ttl/
  -volumeGrowthCount/-readOnly … -apply`. Хранятся в `/etc/seaweedfs/filer.conf` внутри самой
  SeaweedFS. Применяются при записи: перемещённый файл сохраняет старые настройки
  [док] [Path-Specific-Configuration](https://github.com/seaweedfs/seaweedfs/wiki/Path-Specific-Configuration).

---

## 8. S3 gateway

**[док]** `weed server -s3` поднимает master, volume, filer и S3 в одном процессе; `weed s3` —
отдельный stateless шлюз к filer. Бакет = collection + каталог `/buckets/<bucket>` в filer.
Источник: [Amazon-S3-API](https://github.com/seaweedfs/seaweedfs/wiki/Amazon-S3-API).

### Путь записи `PutObject`

```
PutObject s3://photos/docs/a.pdf (10 МБ)
  └─ S3 gateway → filer: /buckets/photos/docs/a.pdf
       ├─ режет на чанки по filer.maxMB (4 МБ) → 3 чанка
       ├─ для каждого чанка: master /dir/assign?collection=photos → fid
       │                     volume server: дописать needle в photos_N.dat
       └─ пишет запись в filer store: путь → [fid1, fid2, fid3] + размер, mime, ETag
```

Если на шаге assign master не может дать volume, S3 отвечает **`500 InternalError`** («We
encountered an internal error, please try again») **[проверено]**. Отдельного кода «нет места»
нет; настоящая причина видна только в логе SeaweedFS:
`assign volume: … No writable volumes and no free volumes left for {"collection":"photos",…}`.

### Учётные данные (`-s3.config`)

**[док]** [S3-Credentials](https://github.com/seaweedfs/seaweedfs/wiki/S3-Credentials):

```json
{
  "identities": [
    {
      "name": "app",
      "credentials": [{ "accessKey": "demo-key", "secretKey": "demo-secret" }],
      "actions": ["Admin", "Read", "Write"]
    }
  ]
}
```

- Действия можно ограничить бакетом: `"Read:mybucket"`, `"Write:mybucket/uploads/*"`.
- Статический файл перечитывается только по `SIGHUP`.
- **Без учётных данных шлюз работает в режиме Allow-All.** **[проверено]** без `-s3.config`
  анонимный `PUT /open-bucket` → `200`, анонимная запись и чтение объекта работают. С конфигом
  тот же анонимный запрос → `403`.
- **[док]** Добавив хотя бы одну identity, сервер «automatically and permanently» переходит в режим
  обязательной аутентификации.

### Квоты на бакет

**[док]** [S3-Bucket-Quota](https://github.com/seaweedfs/seaweedfs/wiki/S3-Bucket-Quota):
`s3.bucket.quota -name <bucket> -sizeMB <n>` задаёт квоту, а проверяет её
`s3.bucket.quota.enforce -apply` — **только в момент запуска команды**, её нужно гонять регулярно.
Бакет сверх квоты становится read-only: запись → `403 AccessDenied`, чтение и удаление работают.

---

## 9. Удаление и vacuum

### Что происходит при удалении

**[док]** «The disk spaces are released when volume is vacuumed. By default, the vacuum only
happens when garbage is more than 30%» ([FAQ](https://github.com/seaweedfs/seaweedfs/wiki/FAQ)).

1. Удаление пишет tombstone. Файл сразу перестаёт отдаваться (`404`), но байты остаются в `.dat`.
2. Растут `DeleteCount` и `DeletedByteCount` volume.
3. Место на диске и в volume возвращается только после vacuum.

**[проверено]** на «голом» API:

```
до удаления:     {'Id': 9, 'Size': 280, 'FileCount': 1, 'DeleteCount': 0, 'DeletedByteCount': 0}
DELETE /9,0295d86075 → {"size":280};  GET → 404
после удаления:  {'Id': 9, 'Size': 280, 'FileCount': 1, 'DeleteCount': 1, 'DeletedByteCount': 280}
```

**[проверено]** Как разные инструменты видят бакет после удаления 10 из 22 МБ:

| Инструмент | Что показывает |
|---|---|
| `aws s3 ls --summarize` | `Total Size: 12582912` — только живые объекты |
| `s3.bucket.list` | `size:23070072 logical:12584192` — `size` = volume, `logical` = живые |
| `collection.list` | `size:23070072 … deletedBytes:10485880 deletion:10` |
| `/vol/status` | `v1: size=10MB deleted=10MB` |

### Как работает vacuum

**[док]** Vacuum «will make the volume readonly, create a new volume with only existing files,
and switch on the new volume»; копирует `.dat` и `.idx`, поэтому «not trivial»
([Master-Server-API](https://github.com/seaweedfs/seaweedfs/wiki/Master-Server-API)).

**[код]** [`topology_event_handling.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/topology/topology_event_handling.go):
автоматический цикл работает только на лидере master, засыпает на
`vacuumInterval + random(0..120 c)`; при нулевом интервале — 14 минут.

### Кто и когда запускает vacuum

| Способ | Порог по умолчанию | Нужен `lock` | Источник |
|---|---|---|---|
| Автоматически, раз в `-master.vacuumIntervalSeconds` (840 с) + до 120 с | `-master.garbageThreshold` (0.3) | нет | [-h], [код] |
| `GET /vol/vacuum` на master | **берётся из `-master.garbageThreshold`** | нет | [док], [проверено] |
| `GET /vol/vacuum?garbageThreshold=0.01` | указанный | нет | [док] |
| `volume.vacuum` в `weed shell` | **свой: 0.3**, не зависит от master | да | [-h], [проверено] |

Флаги `volume.vacuum` **[-h]**: `-collection`, `-volumeId` (через запятую), `-garbageThreshold`.

**[проверено]**:

- `GET /vol/vacuum` без параметра при 20% мусора: хранилище с порогом 0.05 сжало volume
  (10 → 8 МБ), с порогом 0.3 — нет;
- автоматический проход сработал примерно через 840 с после старта;
- `volume.vacuum -collection grow -garbageThreshold 0.01`: v1 `size=10MB deleted=10MB` →
  `size=0MB deleted=0MB`.

Связанные настройки **[-h]**:

- `-master.maxParallelVacuumPerServer` (1) — сколько volume сжимать одновременно на сервере;
- `-volume.compactionMBps` — ограничение скорости сжатия;
- `volume.vacuum.disable` / `volume.vacuum.enable` в `weed shell` — выключить/включить
  автоматический vacuum (требуют `lock`).

### После vacuum слот не освобождается

**[проверено]** v1 после vacuum: `size=0`, файлов 0, но `Free` в `/dir/status` не изменился (24).
Пустой volume остаётся за своей раскладкой. Вернуть слот:

```
lock
volume.deleteEmpty -collectionPattern grow -quietFor 1s -apply
unlock
```

Вывод: `deleting empty volume 1 from 127.0.0.1:8080`, `Free` 24 → **25**.

Флаги `volume.deleteEmpty` **[-h]**: `-apply` (без него только показывает), `-collectionPattern`,
`-quietFor` (по умолчанию **24h** — не трогать volume, в которые недавно писали).

### Как освобождать пустые volume автоматически

Два способа, оба **[проверено]** на одной и той же ситуации: рост по умолчанию (7 volume), одна
запись → 6 пустых volume.

**1. Maintenance-скрипт master** (см. [раздел 12](#maintenance-скрипты-master)):

```toml
[master.maintenance]
scripts = """
  lock
  volume.deleteEmpty -quietFor=30s -apply
  unlock
"""
sleep_minutes = 0.5
```

В логе master: `executing: lock`, `executing: volume.deleteEmpty [-quietFor=30s -apply]`,
`executing: unlock`. Шесть пустых volume удалены к первой проверке (~25 с после записи), остался
один — с данными. В проде разумнее `-quietFor=24h` и `sleep_minutes` порядка десятков минут,
чтобы не удалять volume, только что созданные под запись.

**2. Флаг master `-master.vacuumDeleteEmptyAfterSeconds=N`** — «automatic sweep deletes volume
copies that stay empty this many seconds» [-h]. Работает внутри цикла vacuum, поэтому
срабатывает не раньше следующего прохода (`vacuumIntervalSeconds` + до 120 с).
С `-master.vacuumDeleteEmptyAfterSeconds=30 -master.vacuumIntervalSeconds=30` пустые volume
удалились примерно через 2 минуты; в логе:
`topology_vacuum.go: deleting empty volume 7 on 127.0.0.1:8080`,
`volume delete volume_id:7 only_empty:true`.

### Подводные камни vacuum

- **Volume с мусором меньше порога не сжимаются никогда.** При дефолтных 30% до трети места
  может навсегда занимать удалённое.
- **У shell-команды свой порог.** `volume.vacuum` без `-garbageThreshold` использует 0.3, даже
  если master настроен на 0.05.
- **Сжатию нужно место.** На время vacuum нужен запас размером с живые данные volume; FAQ советует
  оставлять место «so compaction can run».
- **Много удалений → volume меньше.** FAQ: «If the system has lots of updates or deletions, it is
  better to keep the volume size small to reduce compaction load».
- **Удалённые данные физически на диске до vacuum.** Для персональных данных это окно
  «удалено через API, но читаемо с диска».

---

## 10. TTL

### Модель

**[док]** [Store-file-with-a-Time-To-Live](https://github.com/seaweedfs/seaweedfs/wiki/Store-file-with-a-Time-To-Live):

- TTL привязан **к volume** (и к файлу). Master выдаёт fid в volume с тем же TTL, а если такого
  нет — создаёт новые;
- после истечения TTL файл не отдаётся, даже если volume ещё физически лежит;
- volume удаляется **целиком**, когда истёк его последний файл: «After about 10% of the TTL time,
  or at most 10 minutes»; проверка — каждые 5–10 секунд;
- единицы: `m`, `h`, `d`, `w`, `M`, `y` (`3m`, `4h`, `5d`, `6w`, `7M`, `8y`).

Это принципиально другой способ освобождать место: **без vacuum**, целым volume.

### Три способа задать TTL

**1. «Голый» API** — `ttl` при assign и при загрузке **[проверено]**:

```bash
curl "http://127.0.0.1:9333/dir/assign?collection=ttlraw&ttl=1m"
# {"fid":"8,3487c8c40c","url":"127.0.0.1:8080",...}
curl -F file=@t.txt "http://127.0.0.1:8080/8,3487c8c40c?ttl=1m"
```

**2. На путь в filer (в том числе на бакет)** — `fs.configure -ttl` **[проверено]**:

```
fs.configure -locationPrefix=/buckets/tmp/ -ttl=1m -apply
```

После этого любой `PutObject` в бакет `tmp` получает `TtlSec: 60` в метаданных и пишется в
volume с TTL `1m`.

**3. S3 lifecycle** — `PutBucketLifecycleConfiguration`:

```bash
aws --endpoint-url http://127.0.0.1:8333 s3api put-bucket-lifecycle-configuration --bucket life \
  --lifecycle-configuration '{"Rules":[{"ID":"expire-1d","Status":"Enabled",
    "Filter":{"Prefix":""},"Expiration":{"Days":1}}]}'
```

По умолчанию lifecycle **не превращается в TTL** **[проверено]**: у нового объекта
`TtlSec: 0`, volume без TTL. **[док]**
[S3-Lifecycle](https://github.com/seaweedfs/seaweedfs/wiki/S3-Lifecycle),
[S3-Lifecycle-vs-Volume-TTL](https://github.com/seaweedfs/seaweedfs/wiki/S3-Lifecycle-vs-Volume-TTL):

- правила исполняет **lifecycle worker** из планировщика admin, по умолчанию **раз в сутки**;
  объекты удаляются по одному, место потом возвращает vacuum;
- поддерживаются Expiration по дням/дате, noncurrent versions, abort incomplete multipart;
  `Transition` не поддерживается;
- **TTL fast path** (по умолчанию выключен) превращает `Expiration.Days` в TTL volume при записи:

  ```
  s3.bucket.lifecycle.fastpath -name life            # показать
  s3.bucket.lifecycle.fastpath -name life -enable    # включить
  ```

  **[проверено]** после `-enable` новый объект получил `TtlSec: 86400` и лёг в отдельный volume с
  `ttl: "1d"` — у бакета стало две раскладки;
- ограничения fast path [док]: только бакеты без версионирования и Object Lock; изменение или
  удаление правила **не влияет на уже записанные объекты**; удалённые внутри TTL volume байты
  висят до истечения всего volume.

Работает ли lifecycle worker в `weed server` без отдельных `weed admin` / `weed worker`,
документация не говорит; не проверялось (Expiration минимум 1 день).

### Что происходит при истечении **[проверено]**

TTL `1m`, файлы записаны в 18:02:45 (raw API и `PutObject` в бакет с `fs.configure -ttl=1m`):

```
18:03:37 +50s   raw=200  s3=200  ttl-volumes=[8,9]
18:03:52 +65s   raw=404  s3=404  ttl-volumes=[8,9]   ← истёк: не отдаётся, volume ещё есть
18:04:38 +110s  raw=404  s3=404  ttl-volumes=[8,9]
18:04:53 +125s  raw=404  s3=404  ttl-volumes=[]      ← volume удалены целиком
```

После этого объект исчез и из `aws s3 ls` (`head-object` → 404), раскладки с TTL пропали из
`/dir/status`, слоты вернулись в `Free`.

### Подводные камни TTL

- **Каждое значение TTL — своя раскладка и свои volume** (`copy_N` штук). TTL на бакете = ещё
  слоты сверх обычных. [док], [проверено]
- **Не смешивать TTL и не-TTL данные** в одном кластере: размер volume общий на кластер [док].
- **При частой записи TTL volume дорастает до максимального размера** [док] — освободится только
  когда истечёт последний файл в нём.
- **TTL volume ≥ TTL файла** — «As long as the volume TTL is larger than file TTL, it should be OK» [док].
- **TTL нельзя «забрать назад»**: он фиксируется при записи [док] S3-Lifecycle-vs-Volume-TTL.

---

## 11. Репликация и erasure coding

**Репликация** [док] [Replication](https://github.com/seaweedfs/seaweedfs/wiki/Replication):

- строка `xyz`: `x` — копий в других дата-центрах, `y` — в других стойках, `z` — на других серверах
  той же стойки. `000` — одна копия, `001` — +1 на другом сервере, `010` — +1 в другой стойке;
- задаётся на уровне volume (`-defaultReplication`, `?replication=` при assign, `fs.configure`);
- запись строго согласованная: «If one of the replica fails to write, the whole write request will
  fail»; чтение — с любой реплики;
- при потере реплики volume становится read-only, автоматически не чинится — нужен
  `volume.fix.replication` в `weed shell`.

**Erasure coding** [док] [Erasure-coding-for-warm-storage](https://github.com/seaweedfs/seaweedfs/wiki/Erasure-coding-for-warm-storage):
Reed-Solomon 10+4 для «остывших» volume: ~1.4× места вместо 5× у репликации, индекс не держится
в памяти. Запись в EC-volume не поддерживается, только удаление; чтение примерно вдвое медленнее.

---

## 12. Настройки

### Откуда берутся

| Что | Где | Источник |
|---|---|---|
| Флаги командной строки | `weed server -h`, `weed master -h`, `weed volume -h`, … | [-h] |
| `master.toml` | рост volume, maintenance-скрипты, sequencer, репликация | [-h] `weed scaffold -config=master` |
| `filer.toml` | хранилище метаданных filer | [-h] `weed scaffold -config=filer` |
| `security.toml` | JWT между компонентами, CORS для filer и S3 | [-h] `weed scaffold -config=security` |
| `s3.json` (`-s3.config`) | учётные данные S3 | [док] S3-Credentials |
| `shell.toml` | кластеры для `weed shell -cluster` | [-h] `weed shell -h` |
| `filer.conf` (`fs.configure`) | настройки по пути: collection, TTL, репликация, рост, read-only | [док] Path-Specific-Configuration |

**[-h]** Все `*.toml` ищутся по убыванию приоритета в `./`, `$HOME/.seaweedfs/`,
`/etc/seaweedfs/`. Любой ключ можно задать переменной окружения: префикс `WEED_`, верхний регистр,
`.` → `_` (`weed scaffold -h`, шапка `security.toml`: «A set env var wins over the file»).
Например `WEED_JWT_SIGNING_KEY`, `WEED_MASTER_VOLUME_GROWTH_COPY_1` (второй вариант не проверялся).

### Главные флаги (`weed server`, значения по умолчанию 4.48) **[-h]**

| Флаг | По умолчанию | Зачем |
|---|---|---|
| `-dir` | **`/tmp`** | где хранить volume, метаданные master и filer |
| `-ip` / `-ip.bind` | IP хоста/контейнера / = `-ip` | адрес для клиентов / адрес привязки |
| `-master.port` | 9333 | |
| `-master.volumeSizeLimitMB` | 30720 | лимит размера volume (мягкий) |
| `-master.defaultReplication` | (пусто = `000`) | репликация по умолчанию |
| `-master.garbageThreshold` | 0.3 | порог vacuum |
| `-master.vacuumIntervalSeconds` | 840 | интервал автоматического vacuum |
| `-master.vacuumDeleteEmptyAfterSeconds` | 0 (выключено) | удалять долго пустые volume |
| `-master.maxParallelVacuumPerServer` | 1 | параллельность vacuum |
| `-master.volumePreallocate` | выключено | резервировать место под volume |
| `-volume.port` | 8080 | |
| `-volume.max` | 8 | слоты под volume; `0` = по свободному месту |
| `-volume.minFreeSpace` (`…Percent`) | 1% | ниже — все volume read-only |
| `-volume.index` | `memory` | индекс в памяти или `leveldb`, `leveldbMedium`, `leveldbLarge` |
| `-volume.fileSizeLimitMB` | 256 | максимальный размер needle |
| `-volume.compactionMBps` | без ограничения | скорость vacuum |
| `-filer.port` | 8888 | |
| `-filer.maxMB` | 4 | размер чанка |
| `-filer.saveToFilerLimit` | 0 | маленькие файлы прямо в filer store |
| `-filer.collection` | (пусто) | писать все данные в одну collection |
| `-s3` | выключено | поднять S3 gateway |
| `-s3.port` | 8333 | |
| `-s3.config` | (пусто = Allow-All) | файл учётных данных |

Про индекс: **[док]** Optimization — по умолчанию в памяти, около 20 байт на файл (30 ГБ volume
с 1 млн файлов ≈ 20 МБ памяти); `leveldb*` — меньше памяти и быстрее старт, чуть медленнее чтение.

### Maintenance-скрипты master

`master.toml` может периодически запускать команды `weed shell` **[-h]**:

```toml
[master.maintenance]
scripts = """
  lock
  ec.encode -fullPercent=95 -quietFor=1h
  ec.rebuild -apply
  ec.balance -apply
  fs.log.purge -daysAgo=7
  volume.deleteEmpty -quietFor=24h -apply
  volume.balance -apply
  volume.fix.replication -apply
  s3.clean.uploads -timeAgo=24h
  unlock
"""
sleep_minutes = 17
```

Важно **[код]** ([`master_server.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/server/master_server.go)):

- это только шаблон: если `master.maintenance.scripts` пустой (нет в `master.toml`), master
  **ничего не запускает** — значения по умолчанию для скриптов нет;
- скрипты выполняет только лидер;
- пока подключён admin server, скрипты пропускаются («Skipping master maintenance scripts because
  admin server is connected»).

---

## 13. Запуск локально

### 12.1 Бинарник

Скачать `weed` из [releases](https://github.com/seaweedfs/seaweedfs/releases) или скриптом из
[README](https://github.com/seaweedfs/seaweedfs#readme). Затем:

```bash
# всё в одном процессе: master + volume + filer + S3
weed server -dir=./data -ip=localhost \
  -s3 -s3.config=./s3.json \
  -master.volumeSizeLimitMB=1024 -volume.max=20

# по частям (как в проде)
weed master -mdir=./master -ip=localhost
weed volume -dir=./data -max=20 -master=localhost:9333 -ip=localhost
weed filer  -master=localhost:9333 -ip=localhost
weed s3     -filer=localhost:8888 -config=./s3.json
```

В новых версиях есть `weed mini -dir=./data` — «starts all components», включая Admin UI
[док] [Getting-Started](https://github.com/seaweedfs/seaweedfs/wiki/Getting-Started).

Не забыть `-dir`: значение по умолчанию **`/tmp`** [-h] — данные пропадут при перезагрузке.

### 12.2 Docker, один контейнер **[проверено]**

```bash
docker run -d --name seaweedfs \
  -p 9333:9333 -p 8333:8333 -p 8888:8888 \
  -v $PWD/s3.json:/etc/seaweedfs/s3.json:ro \
  -v $PWD/master.toml:/etc/seaweedfs/master.toml:ro \
  -v seaweedfs-data:/data \
  chrislusf/seaweedfs:latest server -dir=/data \
    -ip=127.0.0.1 -ip.bind=0.0.0.0 \
    -s3 -s3.config=/etc/seaweedfs/s3.json \
    -master.volumeSizeLimitMB=64 -volume.max=20
```

`master.toml` здесь — например `[master.volume_growth]\ncopy_1 = 1`.

Подводный камень **[проверено]**: `-ip` — это и адрес, который master раздаёт клиентам, и адрес
привязки, если не задан `-ip.bind`. С `-ip=127.0.0.1` без `-ip.bind=0.0.0.0` сервисы слушают
loopback **внутри контейнера**, и проброшенные порты снаружи не отвечают. Без `-ip` по умолчанию
берётся IP контейнера (`172.17.0.x`) [-h], и тогда внутри контейнера не работает `127.0.0.1:8080`
для volume server.

### 12.3 Docker Compose, компоненты раздельно

Официальный пример — [docker/seaweedfs-compose.yml](https://github.com/seaweedfs/seaweedfs/blob/master/docker/seaweedfs-compose.yml)
(сокращено):

```yaml
services:
  master:
    image: chrislusf/seaweedfs
    ports: ['9333:9333', '19333:19333']
    command: 'master -ip=master -ip.bind=0.0.0.0'
  volume:
    image: chrislusf/seaweedfs
    ports: ['8080:8080', '18080:18080']
    command: 'volume -ip=volume -master="master:9333" -ip.bind=0.0.0.0 -port=8080'
    depends_on: [master]
  filer:
    image: chrislusf/seaweedfs
    ports: ['8888:8888', '18888:18888']
    command: 'filer -ip=filer -master="master:9333" -ip.bind=0.0.0.0'
    depends_on: [master, volume]
  s3:
    image: chrislusf/seaweedfs
    ports: ['8333:8333']
    command: 's3 -filer="filer:8888" -ip.bind=0.0.0.0'
    depends_on: [master, volume, filer]
```

---

## 14. Шпаргалка команд

Все команды и вывод **[проверено]** на 4.48. Переменные для примеров:

```bash
export AWS_ACCESS_KEY_ID=demo-key AWS_SECRET_ACCESS_KEY=demo-secret AWS_DEFAULT_REGION=us-east-1
E="--endpoint-url http://127.0.0.1:8333"   # S3
M=http://127.0.0.1:9333                    # master
F=http://127.0.0.1:8888                    # filer
# weed shell внутри контейнера
alias wsh='docker exec -i seaweedfs weed shell -master=localhost:9333'
```

### 13.1 S3 (aws cli)

```bash
# создать бакет, загрузить, скачать, удалить
aws $E s3 mb s3://photos
aws $E s3 cp hello.txt s3://photos/docs/hello.txt
aws $E s3 cp s3://photos/docs/hello.txt ./copy.txt
aws $E s3 rm s3://photos/docs/hello.txt

# количество бакетов (= количество collection под S3)
aws $E s3api list-buckets --query 'length(Buckets)'
# 2

# имена бакетов
aws $E s3api list-buckets --query 'Buckets[].Name' --output text
# crowd   grow

# сколько объектов и сколько они весят в бакете
aws $E s3 ls s3://grow --recursive --summarize --human-readable | tail -2
# Total Objects: 22
#    Total Size: 22.0 MiB

# то же числами
aws $E s3api list-objects-v2 --bucket grow --query '[length(Contents), sum(Contents[].Size)]' --output text
# 22      23068672

# размер и тип одного объекта
aws $E s3api head-object --bucket grow --key f-1.bin \
  --query '{size:ContentLength,type:ContentType,etag:ETag,modified:LastModified}'
# { "size": 1048576, "type": "application/octet-stream", "etag": "\"052d…\"", ... }

# временная ссылка на скачивание
aws $E s3 presign s3://grow/f-1.bin --expires-in 300

# lifecycle бакета
aws $E s3api get-bucket-lifecycle-configuration --bucket life
```

`aws` показывает **логический** размер: без удалённых, но ещё не сжатых данных и без учёта
gzip. Сколько реально занято на диске — смотреть master.

### 13.2 Master (curl + jq)

```bash
# лидер
curl -s $M/cluster/status
# {"IsLeader":true,"Leader":"127.0.0.1:9333.19333"}

# слоты: всего, свободно, занято
curl -s $M/dir/status | jq -c '{Max:.Topology.Max, Free:.Topology.Free, used:(.Topology.Max-.Topology.Free)}'
# {"Max":30,"Free":24,"used":6}

# список collection
curl -s $M/vol/status | jq -r '[.Volumes.DataCenters[][][][]? | .Collection] | unique
  | map(if .=="" then "(none)" else . end) | join(", ")'
# (none), crowd, grow

# количество volume, размер, файлы и удалённые байты по collection
curl -s $M/vol/status | jq -r '[.Volumes.DataCenters[][][][]?] | group_by(.Collection)[]
  | "\(.[0].Collection | if .=="" then "(none)" else . end): volumes=\(length)
     size=\(map(.Size)|add) files=\(map(.FileCount)|add) deleted=\(map(.DeletedByteCount)|add)"'
# (none): volumes=1 size=18456 files=3 deleted=0
# crowd: volumes=2 size=11011072 files=21 deleted=0
# grow: volumes=3 size=23069752 files=22 deleted=0

# все volume одного бакета
curl -s $M/vol/status | jq -c '[.Volumes.DataCenters[][][][]? | select(.Collection=="grow")
  | {Id, Size, FileCount, DeletedByteCount, ReadOnly, Ttl}] | sort_by(.Id)'

# раскладки: куда ещё можно писать
curl -s $M/dir/status | jq -c '.Topology.Layouts[] | {collection, replication, ttl, writables}'
# {"collection":"crowd","replication":"000","ttl":"","writables":[6]}
# {"collection":"grow","replication":"000","ttl":"","writables":[4]}

# может ли бакет принять запись: есть writable или свободный слот
curl -s $M/dir/status | jq --arg b grow '(.Topology.Free > 0) or
  ([.Topology.Layouts[] | select(.collection==$b) | .writables // [] | length] | add // 0 > 0)'

# volume, в которых удалено больше 5%
curl -s $M/vol/status | jq -c '[.Volumes.DataCenters[][][][]? | select(.Size > 0 and .DeletedByteCount/.Size > 0.05)
  | {Id, Collection, Size, DeletedByteCount}]'

# vacuum с порогом master / с явным порогом
curl -s $M/vol/vacuum
curl -s "$M/vol/vacuum?garbageThreshold=0.01"

# где лежит volume
curl -s "$M/dir/lookup?volumeId=9"
```

### 13.3 Filer (HTTP)

```bash
# метаданные объекта: размер, TTL, чанки и их fid
curl -s "$F/buckets/grow/f-1.bin?metadata=true" | jq -c '{FullPath, FileSize, TtlSec,
  chunks:[.chunks[] | {file_id, offset, size}]}'
# {"FullPath":"/buckets/grow/f-1.bin","FileSize":1048576,"TtlSec":0,
#  "chunks":[{"file_id":"1,015778be85","offset":null,"size":1048576}]}

# содержимое «каталога» бакета
curl -s -H 'Accept: application/json' "$F/buckets/grow/?limit=3" | jq -c '[.Entries[] | {FullPath, FileSize}]'

# скачать файл через filer (в обход S3, без авторизации S3)
curl -s "$F/buckets/grow/f-1.bin" -o f-1.bin
```

Filer не проверяет учётные данные S3 — порт `8888` нельзя публиковать наружу без защиты
(`security.toml`).

### 13.4 «Голый» API master + volume

```bash
curl "$M/dir/assign?collection=demo"                      # получить fid
# {"fid":"9,0295d86075","url":"127.0.0.1:8080","publicUrl":"127.0.0.1:8080","count":1}
curl -F file=@hello.txt http://127.0.0.1:8080/9,0295d86075   # загрузить
# {"name":"hello.txt","size":32001,"eTag":"84a0f013","mime":"text/plain"}
curl http://127.0.0.1:8080/9,0295d86075                    # прочитать
curl -X DELETE http://127.0.0.1:8080/9,0295d86075          # удалить → {"size":280}
curl -s http://127.0.0.1:8080/status | jq '.Volumes[] | {Id, Size, FileCount, DeletedByteCount}'
```

### 13.5 `weed shell`

```bash
echo "collection.list" | wsh
# collection:"crowd"  volumeCount:2  size:21496976  fileCount:24  deletedBytes:0  deletion:0
# collection:"grow"   volumeCount:3  size:23069752  fileCount:22  deletedBytes:0  deletion:0
# Total 3 collections.

echo "s3.bucket.list" | wsh
#   grow  size:23070072  logical:12584192  chunk:12  owner:"app"

echo "fs.du /buckets/grow" | wsh
# block:  22  logical size:  23068672  /buckets/grow

echo "fs.ls -l /buckets/crowd" | wsh
# -rwxrwx---   3 seaweed seaweed 10485760 /buckets/crowd/big.bin     ← 3 = число чанков

echo "fs.meta.cat /buckets/crowd/big.bin" | wsh      # полная запись метаданных с чанками

echo "volume.list" | wsh                              # топология и все volume
echo "volume.list -collectionPattern grow" | wsh      # только один бакет
echo "volume.list -readonly" | wsh                    # только read-only

# изменяющие команды — только под lock
printf 'lock\nvolume.vacuum -collection grow -garbageThreshold 0.01\nunlock\n' | wsh
printf 'lock\nvolume.deleteEmpty -quietFor 1h -apply\nunlock\n' | wsh
printf 'lock\nvolume.grow -collection grow -count 1\nunlock\n' | wsh

# настройки пути / бакета
echo "fs.configure" | wsh                                                    # показать
echo "fs.configure -locationPrefix=/buckets/tmp/ -ttl=1m -apply" | wsh        # TTL на бакет
echo "fs.configure -locationPrefix=/buckets/grow/ -volumeGrowthCount=1 -apply" | wsh

# квоты и lifecycle
echo "s3.bucket.quota -name grow -sizeMB 100" | wsh
echo "s3.bucket.lifecycle.fastpath -name life" | wsh
```

Список команд — `help` в `weed shell`; справка по команде — `<команда> -h`.

---

## 15. Сводка подводных камней

| # | Что | Чем грозит | Источник |
|---|---|---|---|
| 1 | Каждый бакет (и каждый TTL в нём) = своя раскладка = свои volume | место внутри volume одного бакета недоступно другим; много бакетов → много полупустых volume | [док] FAQ, [проверено] 625 МБ из 1 ГиБ |
| 2 | Рост по 7 volume на раскладку по умолчанию | с `-volume.max=8` второй бакет почти не получит места; с 40 слотами — шестой | [-h], [проверено] |
| 3 | Лимит размера volume мягкий | volume перерастает лимит на размер записи (у S3 — чанк 4 МБ) | [-h], [проверено] 25 → 30 МБ |
| 4 | Удаление не освобождает место до vacuum | диск «заполнен» удалёнными данными | [док] FAQ |
| 5 | Vacuum только при ≥ 30% мусора, раз в 840 с | до 30% места навсегда под удалёнными данными | [-h], [проверено] |
| 6 | `volume.vacuum` в shell имеет свой порог 0.3 | ручной запуск «ничего не делает» при меньшем мусоре | [-h], [проверено] |
| 7 | Пустой volume держит слот, в том числе после vacuum | слоты кончаются, хотя данных нет | [проверено]; `volume.deleteEmpty` |
| 8 | Maintenance-скрипты из шаблона не работают сами | `deleteEmpty`, `balance`, `fix.replication` не выполняются, пока их нет в `master.toml` | [код] |
| 9 | Нет места → S3 `500 InternalError` | клиент не отличит от сбоя; причина только в логе | [проверено] |
| 10 | Без `-s3.config` S3 открыт всем | анонимная запись и чтение | [док] S3-Credentials, [проверено] |
| 11 | Filer `:8888` отдаёт файлы без S3-авторизации | нельзя публиковать наружу | [проверено] |
| 12 | `-dir` по умолчанию `/tmp` | данные теряются | [-h] |
| 13 | `-ip` без `-ip.bind` в Docker | порты не отвечают снаружи или изнутри | [проверено] |
| 14 | Свободного места < 1% | все volume становятся read-only | [-h] `minFreeSpace` |
| 15 | Текст сжимается gzip | `Size` volume ≠ сумма размеров S3-объектов | [док], [проверено] 32 001 → 280 |
| 16 | S3 lifecycle по умолчанию — раз в сутки через worker, не TTL | объекты живут до суток дольше; fast path надо включать отдельно | [док], [проверено] |
| 17 | TTL нельзя изменить для записанных данных | правило поменяли — старые объекты истекут по-старому | [док] |
| 18 | Квота бакета проверяется только командой | без регулярного `s3.bucket.quota.enforce` квота не работает | [док] S3-Bucket-Quota |
| 19 | `large_disk` и обычные сборки несовместимы | нельзя смешивать в кластере | [док] FAQ |
| 20 | Потеря `filerldb2` | имена и пути файлов пропадут, хотя данные останутся | [проверено] расположение |

---

## 16. Как это применено в synapse

`docker/seaweedfs/entrypoint.sh` в `synapse/backend`:

- `LIMIT_FILE_STORAGE_BYTES` (байты, пусто = 1 ГиБ, минимум 40 МиБ) → `-volume.max=40` и
  `-master.volumeSizeLimitMB = лимит / 40` (камни 1–2); для лимита больше ~1.17 ТиБ volume
  ограничены 30000 МБ, и их становится больше;
- `master.toml` с `copy_1 = 1` — бакеты растут по одному volume (камень 2);
- `-master.garbageThreshold=0.05` — удалённое место возвращается почти полностью (камень 5);
- `-s3.config` с одной identity — S3 не открыт анонимно (камень 10).

Backend поверх этого:

- `StorageQuotaService` перед загрузкой сравнивает «живые» байты (`Size − DeletedByteCount` по
  `/vol/status`) с тем же лимитом → `409 LIMIT_REACHED`;
- на `500` от S3 спрашивает `/dir/status` (`writables` бакета пуст и `Free = 0`) →
  `507 STORAGE_FULL` (камень 9).

Открытые вопросы:

- потолок SeaweedFS ставить с запасом над квотой backend, иначе из-за камней 1, 3 и 5 SeaweedFS
  может отказать раньше квоты;
- пустые volume не освобождают слоты (камень 7) — можно добавить `volume.deleteEmpty` в
  maintenance-скрипты или `-master.vacuumDeleteEmptyAfterSeconds` (см. раздел 9).

---

## 17. Ссылки

Документация:

- [README](https://github.com/seaweedfs/seaweedfs#readme)
- [Components](https://github.com/seaweedfs/seaweedfs/wiki/Components)
- [Getting Started](https://github.com/seaweedfs/seaweedfs/wiki/Getting-Started)
- [Master Server API](https://github.com/seaweedfs/seaweedfs/wiki/Master-Server-API)
- [Volume Server API](https://github.com/seaweedfs/seaweedfs/wiki/Volume-Server-API)
- [Optimization](https://github.com/seaweedfs/seaweedfs/wiki/Optimization)
- [FAQ](https://github.com/seaweedfs/seaweedfs/wiki/FAQ)
- [Replication](https://github.com/seaweedfs/seaweedfs/wiki/Replication)
- [Directories and Files](https://github.com/seaweedfs/seaweedfs/wiki/Directories-and-Files)
- [Large File Handling](https://github.com/seaweedfs/seaweedfs/wiki/Large-File-Handling)
- [Path Specific Configuration](https://github.com/seaweedfs/seaweedfs/wiki/Path-Specific-Configuration)
- [Amazon S3 API](https://github.com/seaweedfs/seaweedfs/wiki/Amazon-S3-API)
- [S3 Credentials](https://github.com/seaweedfs/seaweedfs/wiki/S3-Credentials)
- [S3 Bucket Quota](https://github.com/seaweedfs/seaweedfs/wiki/S3-Bucket-Quota)
- [S3 Lifecycle](https://github.com/seaweedfs/seaweedfs/wiki/S3-Lifecycle)
- [S3 Lifecycle vs Volume TTL](https://github.com/seaweedfs/seaweedfs/wiki/S3-Lifecycle-vs-Volume-TTL)
- [weed shell](https://github.com/seaweedfs/seaweedfs/wiki/weed-shell)
- [Store file with a Time To Live](https://github.com/seaweedfs/seaweedfs/wiki/Store-file-with-a-Time-To-Live)
- [Erasure coding for warm storage](https://github.com/seaweedfs/seaweedfs/wiki/Erasure-coding-for-warm-storage)
- [Официальный docker-compose](https://github.com/seaweedfs/seaweedfs/blob/master/docker/seaweedfs-compose.yml)

Статьи:

- [Finding a needle in Haystack: Facebook's photo storage](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Beaver.pdf) — OSDI 2010, основа blob store
- [f4: Facebook's Warm BLOB Storage System](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/muralidhar) — OSDI 2014, основа EC для тёплых данных
- [The Design and Implementation of a Log-Structured File System](https://people.eecs.berkeley.edu/~brewer/cs262/LFS.pdf) — Rosenblum, Ousterhout, 1992: журнал и сборка мусора
- [Raft](https://raft.github.io/) — консенсус, на котором работает группа master

Код:

- [`weed/storage/needle/needle.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/storage/needle/needle.go) — структура needle
- [`weed/storage/super_block/super_block.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/storage/super_block/super_block.go) — superblock volume
- [`weed/storage/types/offset_4bytes.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/storage/types/offset_4bytes.go) — предел 32 ГБ
- [`weed/server/master_server.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/server/master_server.go) — maintenance-скрипты
- [`weed/topology/volume_layout.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/topology/volume_layout.go) — writable/crowded, рост
- [`weed/topology/topology_event_handling.go`](https://github.com/seaweedfs/seaweedfs/blob/master/weed/topology/topology_event_handling.go) — цикл vacuum
- [Issue #11864: порядок записи `.dat`/`.idx`, tombstone](https://github.com/seaweedfs/seaweedfs/issues/11864)
- [Ранний README (зеркало): формат fid](https://github.com/G-VAR/weed-fs)
