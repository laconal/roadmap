# Инструменты и скрытые возможности Android

Большинство «секретных функций» Android — это инструменты разработчика, спрятанные от случайного нажатия. Они официальные и открыты любому владельцу. Главный из них — `adb`: через него доступно всё, что умеет система, но не показывает в настройках.

Команды приведены по документации. На машине, где писался материал, `adb` не установлен, поэтому локально они не проверялись. Набор возможностей зависит от версии Android и производителя.

---

## 1. Меню разработчика

**Настройки → О телефоне → семь раз нажать «Номер сборки».** Меню появится в разделе «Система».

| Параметр | Польза |
|---|---|
| Отладка по USB, по Wi-Fi | доступ через `adb` |
| Не выключать экран | удобно при разработке |
| Скорость анимации 0,5x | телефон ощущается быстрее |
| Показывать касания | запись инструкций |
| Не сохранять операции | каждый экран уничтожается сразу: проверка восстановления состояния |
| Лимит фоновых процессов | проверка завершения процесса |
| Работающие службы | кто занимает память |
| Профиль рендеринга | столбики времени кадра поверх экрана |
| Строгий режим | экран мигает, если главный поток занят |

Что **не** стоит оставлять включённым:

- **Отладка по USB** — через неё доступны данные отладочных приложений и установка программ. При подключении к незнакомому компьютеру не подтверждайте запрос ключа.
- **Заводская разблокировка (OEM unlocking)** — разрешает разблокировать загрузчик.

### Другие спрятанные места

| Как открыть | Что это |
|---|---|
| `*#06#` в наборе номера | IMEI, работает на любом телефоне |
| `*#*#4636#*#*` | сведения о сети и использовании, есть не везде |
| несколько нажатий на «Версия Android» | пасхалка, своя в каждой версии |
| долгое нажатие «Выключить» в меню питания | безопасный режим: без сторонних программ |
| журнал уведомлений в настройках | закрытые случайно уведомления |
| долгое нажатие на уведомление | кто его прислал и как отключить именно этот вид |

**Безопасный режим** — первый шаг, если телефон тормозит или перезагружается. Проблема исчезла — виновато установленное приложение.

Инженерные коды производителей ищите только в официальных источниках: некоторые запускают сброс без вопросов.

---

## 2. adb

**ADB (Android Debug Bridge)** состоит из трёх частей:

```
adb (команда) ──► adb-сервер на компьютере, порт 5037 ──USB/Wi-Fi──► adbd на телефоне
```

При первом подключении телефон показывает отпечаток ключа компьютера, как SSH.

```bash
sudo apt install adb                    # Debian и Ubuntu
adb devices -l                          # unauthorized — подтвердите запрос на экране
adb shell                               # оболочка на устройстве
adb -s SERIAL shell                     # выбрать устройство, если их несколько
```

По Wi-Fi, с Android 11: «Отладка по Wi-Fi» → «Подключить с кодом».

```bash
adb pair 192.168.0.20:37123             # спросит код с экрана
adb connect 192.168.0.20:41234          # порт другой, он показан на том же экране
```

Старый способ `adb tcpip 5555` открывает порт в сеть и остаётся включённым до перезагрузки. В чужой сети им лучше не пользоваться.

### Права

`adb shell` работает от пользователя **shell** (UID 2000). Прав у него больше, чем у приложения, но это не root: чужие данные недоступны. `adb root` действует только на отладочных сборках системы и в эмуляторах без Google Play.

### Файлы, экран, порты

```bash
adb push файл.txt /sdcard/Download/
adb pull /sdcard/Download/файл.txt
adb exec-out screencap -p > screen.png          # exec-out не портит двоичный вывод
adb shell screenrecord --time-limit 30 /sdcard/demo.mp4

adb reverse tcp:8000 tcp:8000           # localhost:8000 на телефоне → ваш компьютер
adb forward tcp:9222 localabstract:chrome_devtools_remote    # наоборот
```

`adb reverse` — самая полезная команда для backend-разработчика: приложение обращается к вашему локальному FastAPI, как к своему `localhost`.

Для управления телефоном с компьютера есть **scrcpy**: показывает экран в окне и работает поверх `adb` без установки программы.

---

## 3. Приложения: pm и am

**pm** управляет пакетами, **am** — запуском и процессами.

```bash
adb install -r app.apk                       # поставить поверх, сохранив данные
adb shell pm list packages -3                # только установленные пользователем
adb shell pm path com.example.orders         # где лежит APK
adb shell pm clear com.example.orders        # стереть данные, как после установки
adb shell pm grant com.example.orders android.permission.CAMERA
adb shell pm revoke com.example.orders android.permission.CAMERA

adb shell am start -W -n com.example.orders/.MainActivity      # запустить и измерить время
adb shell am start -a android.intent.action.VIEW -d 'https://example.com/orders/42'
adb shell am force-stop com.example.orders   # остановить полностью
adb shell am kill com.example.orders         # завершить фоновый процесс, как это делает система
```

`force-stop` и `kill` проверяют разное. После `force-stop` приложение не получает ни задач, ни push, пока его не откроют. Восстановление состояния проверяют через `kill`: сначала свернуть, потом выполнить.

### Отключить встроенное приложение

```bash
adb shell pm disable-user --user 0 com.vendor.app     # отключить
adb shell pm enable com.vendor.app                    # вернуть
```

Файлы остаются на системном разделе, поэтому действие обратимо. Сначала узнайте, что это за пакет: без системного интерфейса или службы телефонии устройство может перестать нормально загружаться.

### Проверка App Links

```bash
adb shell pm get-app-links com.example.orders
adb shell pm verify-app-links --re-verify com.example.orders
```

---

## 4. dumpsys: состояние системных служб

Каждая служба умеет рассказать о себе. Это `/proc` для уровня framework.

```bash
adb shell dumpsys -l                                  # список служб
adb shell dumpsys activity activities                 # открытые экраны
adb shell dumpsys package com.example.orders          # версия, разрешения, UID, подпись
adb shell dumpsys activity exit-info com.example.orders   # почему процесс завершался
adb shell dumpsys meminfo com.example.orders          # память
adb shell dumpsys gfxinfo com.example.orders          # время кадров и доля рывков
adb shell dumpsys jobscheduler                        # отложенные задачи и чего они ждут
adb shell dumpsys alarm                               # будильники
adb shell dumpsys batterystats                        # расход батареи
```

В `meminfo` смотрите на **PSS**: общие страницы в нём разделены между процессами (см. [[linux/sysadmin#4. Память|память]]). `exit-info` отвечает на вопрос «почему приложение закрылось»: нехватка памяти, ANR, падение или действие пользователя.

### Проверка ограничений фона

```bash
adb shell dumpsys battery unplug                      # притвориться, что зарядки нет
adb shell dumpsys deviceidle force-idle               # включить Doze
adb shell dumpsys deviceidle unforce                  # выключить
adb shell dumpsys battery reset                       # вернуть настоящее состояние

adb shell am get-standby-bucket com.example.orders
adb shell am set-standby-bucket com.example.orders rare
```

Не забудьте последнюю команду первого блока, иначе телефон будет неверно показывать заряд.

---

## 5. settings, wm, input, cmd

```bash
# настройки, включая те, которых нет в интерфейсе; разделы: system, secure, global
adb shell settings list global | head
adb shell settings get global animator_duration_scale
adb shell settings put global animator_duration_scale 0      # без анимации, для автотестов

# экран
adb shell wm size
adb shell wm density
adb shell wm size 1080x1920                 # проверить вёрстку; вернуть: wm size reset

# ввод
adb shell input text 'hello'
adb shell input tap 500 800
adb shell input keyevent KEYCODE_HOME

# прямое обращение к службе
adb shell cmd -l
adb shell cmd uimode night yes              # тёмная тема
adb shell cmd package compile -m speed-profile -f com.example.orders     # AOT по профилю
adb shell getprop ro.build.version.sdk      # свойства системы
```

Перед `settings put` запишите прежнее значение через `settings get`: общей команды «вернуть как было» нет.

---

## 6. logcat: журнал

Сообщения хранятся в кольцевых буферах памяти: старые вытесняются, после перезагрузки всё пропадает. Это ближе к `dmesg`, чем к постоянному журналу `journalctl` (см. [[linux-diagnostics#1. `journalctl` журнал systemd|journalctl]]).

```bash
adb logcat -c                                              # очистить
adb logcat --pid=$(adb shell pidof -s com.example.orders)  # одно приложение
adb logcat '*:E'                                           # только ошибки
adb logcat OkHttp:D '*:S'                                  # один тег, остальное скрыть
adb logcat -b crash -d                                     # падения, вывести и выйти
adb logcat -v color,threadtime
```

Уровни: `V`, `D`, `I`, `W`, `E`, `F`. `S` означает «скрыть всё».

Искать в первую очередь: `FATAL EXCEPTION` — падение в Kotlin, `tombstone` — в нативном коде, `ANR in` — зависание, `lowmemorykiller` — завершение из-за памяти.

Полный отчёт, если поймать момент не удалось: `adb bugreport отчёт.zip`. В нём журналы и состояние всех служб, а вместе с ними личные данные: перед отправкой посторонним это нужно учитывать.

---

## 7. Данные своего приложения

```bash
adb shell run-as com.example.orders ls -l databases
adb exec-out run-as com.example.orders cat databases/orders.db > orders.db
sqlite3 orders.db '.tables'
```

`run-as` работает только с **отладочными** сборками. Если база в режиме WAL, свежие записи лежат в `orders.db-wal`: копируйте и его. В Android Studio то же самое показывает App Inspection.

---

## 8. Производительность

| Вопрос | Инструмент |
|---|---|
| почему рывки, что делал каждый поток | **Perfetto** |
| где тратится процессор | профилировщик Android Studio, `simpleperf` |
| утечки памяти | LeakCanary, снимок кучи |
| время запуска, сравнение версий | Macrobenchmark |
| блокировка главного потока | `StrictMode` |

**Perfetto** записывает работу всей системы на одной временной шкале: планировщик, Binder, кадры, частоты процессора. Под капотом — ftrace ядра.

```bash
adb shell perfetto -o /data/misc/perfetto-traces/trace -t 10s sched freq gfx view am wm binder_driver
adb pull /data/misc/perfetto-traces/trace
```

Файл открывают на [ui.perfetto.dev](https://ui.perfetto.dev). Внутри — SQL-запросы к событиям. Perfetto пригодится и вне Android: он умеет записывать обычный Linux.

---

## 9. fastboot и recovery

**fastboot** — режим загрузчика, работает до запуска Android: записывает образы разделов. **Recovery** — маленькая система для обновления и сброса.

```bash
adb reboot bootloader
fastboot devices
fastboot getvar all                     # сведения об устройстве, только чтение
fastboot reboot
```

Запись разделов (`fastboot flash`) и разблокировка загрузчика — операции с последствиями: данные стираются, а неподходящий образ оставит устройство нерабочим. Почему так устроено, объяснено в [[android-security#5. Проверенная загрузка|проверенной загрузке]]. Для экспериментов с системой подходят эмулятор и **GSI** — универсальный образ Android, на многих устройствах его можно временно запустить через DSU Loader в меню разработчика.

---

## 10. Linux на телефоне

- **Termux** — терминал с пакетами: Python, git, ssh, vim. Работает без root, внутри песочницы обычного приложения.
- **Терминал Linux** в меню разработчика на части устройств с Android 15 и новее — настоящий Debian в виртуальной машине.

Интересно сравнить их: в Termux `uname -a` покажет ядро телефона, а в виртуальной машине — собственное. Это та же разница, что между контейнером и виртуальной машиной (см. [[linux/sysadmin#13. Виртуализация|виртуализация]]).

---

## Частые проблемы

| Симптом | Причина |
|---|---|
| `adb devices` пуст | кабель только для зарядки, отладка выключена, нет правил udev |
| `no permissions` на Linux | нет прав на USB-устройство: пакет `android-sdk-platform-tools-common`, группа `plugdev` |
| `unauthorized` | не подтверждён ключ на экране |
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | установлена версия с другой подписью |
| `INSTALL_FAILED_VERSION_DOWNGRADE` | `versionCode` меньше установленного |
| приложение не видит `localhost` | нужен `adb reverse` или `10.0.2.2` в эмуляторе |
| `CLEARTEXT communication not permitted` | HTTP без разрешения в `network_security_config.xml` |

---

## Практические задания

1. Подключить телефон или эмулятор и собрать краткий отчёт: версия, `targetSdk` своего приложения, размер памяти, список сторонних пакетов.
2. Через `adb reverse` открыть с телефона свой локальный FastAPI.
3. Включить Doze и увидеть в `dumpsys jobscheduler`, что задачи ждут.
4. Сравнить поведение приложения после `am kill` и `am force-stop`.
5. Вызвать падение, найти его в `logcat -b crash` и в `exit-info`.
6. Измерить время холодного запуска десять раз и посчитать медиану.
7. Записать трассу Perfetto при прокрутке списка и найти самый долгий кадр.
8. Включить «Не сохранять операции» и пройти все экраны своего приложения.

## Вопросы для самопроверки

1. От какого пользователя работает `adb shell` и чего он не может?
2. Чем `adb reverse` отличается от `adb forward`?
3. Почему `run-as` не работает с приложением из магазина?
4. Чем `am kill` отличается от `am force-stop`?
5. Где узнать, почему система завершила приложение вчера?
6. Почему отключённое через `pm disable-user` приложение можно вернуть?
7. Почему старые сообщения пропадают из `logcat`?

## Что читать дальше

- [Документация adb](https://developer.android.com/tools/adb), [dumpsys](https://developer.android.com/tools/dumpsys), [меню разработчика](https://developer.android.com/studio/debug/dev-options).
- [Документация Perfetto](https://perfetto.dev/docs/).
- [scrcpy](https://github.com/Genymobile/scrcpy).
