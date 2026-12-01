# Аккаунт и авторизация

Этот модуль открывать для регистрации, почтового кода, входа, обновления/отзыва сеанса
и восстановления пароля. HTTP-префикс — `/api/v1/auth`; router подключён в main.py.

| Файл | Что описывает |
|---|---|
| [router.py](router.py) | HTTP-ручки, их DTO/зависимости и оформление ответа |
| [schemas.py](schemas.py) | Входные формы и публичные ответы |
| [dependencies.py](dependencies.py) | AuthService на запрос, IP, Origin/CSRF и CurrentUser |
| [cookies.py](cookies.py) | Имена и защитные флаги cookie, выдача/удаление refresh |
| [service.py](service.py) | Правила сценариев, транзакции, лимиты и блокировки |
| [models.py](models.py) | Challenges, сеансы, refresh-история, лимиты и очередь писем |
| [mail.py](mail.py) | SMTP/MemoryMailer, шифрование outbox, lease, отправка и повторы |
| [cleanup.py](cleanup.py) | Удаление истёкших данных с сохранением нужной истории refresh |

Криптографические вспомогательные функции сейчас находятся в
[core/security.py](../../core/security.py); они вызываются явно, а не закрывают все ручки.

```text
/register → AuthService → User + challenge + outbox в одной транзакции
                                  worker → SMTP → письмо
/verify-email → AuthService → подтверждение + сеанс + токены
Защищённая ручка → CurrentUser → current_user → JWT + пользователь/сеанс в БД
```

Доступ к профилю требует CurrentUser; регистрироваться/входить можно без access.
Auth POST проверяют Origin/CSRF. Принадлежность будущих объектов пользователю проверяет
их предметный сервис. Полные правила аккаунта — раздел 17 [backend README](../../../../README.md).
[На уровень выше](../README.md).
