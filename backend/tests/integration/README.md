# Сценарии с реальной PostgreSQL

- `test_database.py` — применение миграций, повторный upgrade, check, downgrade/upgrade и health с БД.
- `test_auth.py` — регистрация/коды, вход, refresh/replay, выход/сброс, лимиты, outbox и профиль.

Нужен TEST_DATABASE_URL на отдельный тестовый сервер с правом создания БД. Fixture
создаёт случайную БД и удаляет только её; пользовательская dev-БД не очищается.
Вызовы HTTP идут через ASGITransport, почта подменена MemoryMailer.
Конкурентные проверки подтверждают одноразовость кода/refresh и защиту revision профиля.
[На уровень выше](../README.md).
