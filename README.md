# VMmanager 6 — стенд без лицензии

Рабочий стенд VMmanager 6 (продукт `vm`) на Debian + Docker. Вход: `https://5.231.203.110/vm/`, админ `admin@local` / `Qwerty12345!` (пароль временный — сменить).

## Состояние

| Проверка | Ответ |
|---|---|
| `/vm/` | 200 |
| `/vm/main.js` | 200 |
| `/api/vm/v4/folder` | 200 |
| `/license/v4/license` | 200 `{"type":"unknown"}` |
| `POST /auth/v4/public/token` | 201 |
| `nginx -t` | successful |

## Документация

- [Белый экран](docs/belyy-ekran.md) — статика `/vm/`, вход, права.
- [Лицензия](docs/licenziya.md) — glue-конфиг, регистрация в consul, грабли proxy.

## Ограничения

- Исходников нет, только реверс бинарей и конфигов.
- Баг бэкенда: `GET /api/vm/v4/folder/{id}` → 500 `bad_optional_access`.
- Регистрация сервиса в consul восстанавливается сторожем `/opt/vmm6/lic_guard.sh`, а не самим продуктом.
