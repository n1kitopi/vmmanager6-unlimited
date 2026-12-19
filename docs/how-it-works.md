# Как это работает

Ниже — разбор механизма лицензирования VMmanager 6 и того, что именно меняет патч.
Всё проверяемо по бинарю: символы не вырезаны, имена функций сохранены.

## Архитектура лицензии

VMmanager 6 (сборки 2026.x) — контейнерная платформа из `docker-registry.ispsystem.com`.
Лицензия — отдельный сервис (`license`, API `/fingerprint`, `/update`, `/license`)
плюс общий каталог `/opt/ispsystem/license/` внутри контейнера `back`:

```
/opt/ispsystem/license/
├── .machine_id   — привязка к машине (создаётся платформой)
├── license       — {"content": "<base64(JSON)>"}
└── sign_hash     — RSA-подпись SHA-256 от содержимого
```

Разбор `license` делает конструктор `vm::license::License::License()` в
`/opt/ispsystem/vm/bin/vm`:

1. читает файл;
2. base64-декодирует поле `content`;
3. парсит JSON и раскладывает поля `license_id`, `expire_time`, `start_time`,
   `limits.{node,host,container_lxd,cpu_core}`, `type`, `region`,
   `update_period`, `max_version`, `packets[]` и т.д.;
4. проверяет RSA-подпись публичным ключом, вшитым в бинарь
   (`RsaPublicKey::Verify`, ключ рядом со строкой `sign_hash`).

Дальше работают проверки:

| функция | что делает |
|---|---|
| `License::IsLicenseExpired` | срок истёк → блокировка панели |
| `License::AssertExpirationDate` | кидает `LicenseExpired` |
| `License::AssertFileExpirationDate` | кидает `LicenseFileExpired` |
| `License::AssertCPUCoreLimit` | `nproc` > лимита → запрет создания ВМ |
| `License::AssertNodeLimit` / `AssertHostLimit` / `AssertUserLimit` / `AssertIpLimit` | аналогично |
| `License::CPULimitEnabled` + `GetCPUCoreLimit` | отдают лимит в UI и API |

## Что меняет патч

Патч — 18 точечных правок машинного кода (см. `lib/patch.py`), каждая по символу
ELF или уникальной байтовой сигнатуре:

* подпись лицензии больше не проверяется (`je` после `Verify` → NOP,
  сама `Verify` → успех);
* все `Assert*` превращены в `ret` — превышение лимитов не бросает исключение;
* `IsLicenseExpired` → `false`;
* геттеры лимитов → `1048576`, флаги «лимит задан» → `true`.

Лицензионный файл пишется локально с теми же значениями и сроком до 2100 года,
сервис `license` останавливается, чтобы не перезаписать его пустым ответом
сервера.

## Почему по символам, а не по адресам

Бинарь не стриплен: имена вида `_ZNK2vm7license7License18AssertCPUCoreLimitEv`
есть в `.symtab`. Патч ищет адрес через таблицу символов, проверяет ожидаемые
байты и только потом пишет. Неизвестный билд (переименовали функцию, поменяли
код) — скрипт скажет `MISMATCH` и ничего не испортит.

Бэкап оригинального бинаря (`*.vmm6-unlimited.orig`) создаётся один раз,
`restore.sh` возвращает всё назад.

## Границы применимости

* Проверено на сборке платформы **2026.12.x** (образ `back` 6.2.2026.05.2).
  На других сборках — запускайте `./patch.sh` и смотрите на результат.
* Патч живёт в бинаре, поэтому обновление панели его снимает; после обновления
  нужно снова выполнить `./patch.sh`.
* Лицензия локальная: обновления из репозитория ISPsystem и работа кластера
  не затрагиваются.
