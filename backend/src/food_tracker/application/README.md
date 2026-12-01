# Сборка и HTTP-инфраструктура

Файлы этой папки подключаются в [main.create_app](../main.py).

| Файл | Кто вызывает | Когда и зачем |
|---|---|---|
| [lifespan.py](lifespan.py) | FastAPI получает `lifespan=lifespan` в конструкторе | На старте открывает пул БД/запускает почтовый worker, на остановке закрывает ресурсы |
| [middleware.py](middleware.py) | create_app вызывает register_middleware, затем HTTP-обёртку вызывает FastAPI | requestId на запрос, no-store для auth/users, минимальная задержка auth POST |
| [error_handlers.py](error_handlers.py) | create_app вызывает register_error_handlers, нужную функцию выбирает FastAPI | Безопасный единый JSON при DomainError, ошибке входных данных или БД |
| [__init__.py](__init__.py) | Python при импорте обычного пакета | Обозначение и описание пакета без запуска ресурсов |

```text
Uvicorn → main:app → create_app → зарегистрированные middleware/ошибки/роутеры
                               → FastAPI вызывает lifespan при старте/остановке
Запрос → middleware → зависимости/контроллер → сервис → ответ
                          исключение → подходящий error_handler → ответ
```

`__init__.py` может быть пустым или содержать описание. Подключать БД при импорте пакета
не требуется: ресурсами управляет lifespan. Это также позволяет импортировать приложение
для экспорта OpenAPI без соединения с PostgreSQL.

Обычные пакеты и допустимый пустой `__init__.py` описаны в
[руководстве Python](https://docs.python.org/3.12/tutorial/modules.html#packages).
[На уровень выше](../README.md).
