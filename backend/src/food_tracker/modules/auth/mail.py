"""Сохранённая очередь писем и заменяемые адаптеры SMTP/MemoryMailer.

AuthService ставит задание через enqueue; lifespan запускает mail_worker. Worker берёт
задание из БД, завершает транзакцию и отправляет письмо, повторяя временные отказы.
SmtpMailer использует настройки сервера, тесты подставляют MemoryMailer.
"""

import asyncio
import json
import smtplib
import ssl
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from email.message import EmailMessage
from typing import Protocol
from uuid import UUID

import anyio
from cryptography.fernet import Fernet
from sqlalchemy import or_, select

from food_tracker.core.security import secret
from food_tracker.modules.auth.models import EmailOutbox


class Mailer(Protocol):
    """Задать интерфейс отправки, чтобы тесты не зависели от настоящего SMTP.

    Используется: worker доставки и SmtpMailer/MemoryMailer.
    Параметры: экземпляр реализации должен предоставлять async send(recipient, subject, body).
    Сам протокол не подключается к почте и не требует конструктора с параметрами.
    """

    async def send(self, recipient: str, subject: str, body: str) -> None:
        """Передать одно письмо выбранному адаптеру доставки.

        Используется: deliver_pending через интерфейс Mailer.
        Параметры: self — реализация адаптера; recipient — email; subject — тема; body — текст.
        Реализация возвращает None при принятии письма либо поднимает исключение.
        """
        ...


@dataclass
class MemoryMailer:
    """Сохранить письма в памяти для проверки кодов без внешней отправки.

    Используется: fixtures auth-тестов вместо SMTP-адаптера.
    Параметры: messages — список троек (получатель, тема, текст), передаваемый конструктору
    dataclass.
    send добавляет запись в этот список, сетевых обращений нет.
    """

    messages: list[tuple[str, str, str]]

    async def send(self, recipient, subject, body):
        """Добавить одно письмо в тестовый список.

        Используется: deliver_pending в тестах.
        Параметры: self — MemoryMailer; recipient — email; subject — тема; body — текст.
        Возвращает None; тест может извлечь код из messages.
        """
        self.messages.append((recipient, subject, body))


class SmtpMailer:
    """Отправлять письма через настроенный SMTP с проверенным TLS-соединением.

    Используется: main.create_app и scripts/check_smtp.py.
    Параметры: settings — серверные Settings: SMTP-host/port/режим/логин/пароль/отправитель.
    Блокирующие SMTP-операции выполняются в рабочем потоке, не внутри транзакции outbox.
    """

    def __init__(self, settings):
        """Сохранить настройки почтового транспорта без подключения к сети.

        Используется: создание адаптера приложением или SMTP-командой.
        Параметры: self — создаваемый адаптер; settings — серверные Settings.
        Возвращает None; соединение открывается только в _connection.
        """
        self.settings = settings

    @contextmanager
    def _connection(self):
        """Открыть, защитить и затем закрыть SMTP-соединение.

        Используется: send/check_connection через with.
        Параметры: self — адаптер с SMTP-настройками, иных аргументов нет.
        Выдаёт SMTP-клиент после TLS/входа; ошибки сертификата и авторизации передаются
        вызывающему коду.
        """
        settings = self.settings
        options = {"timeout": 10, "local_hostname": "food-tracker.local"}
        if settings.smtp_ssl:
            connection = smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                context=ssl.create_default_context(),
                **options,
            )
        else:
            connection = smtplib.SMTP(settings.smtp_host, settings.smtp_port, **options)
        with connection as smtp:
            if settings.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                smtp.login(settings.smtp_username, secret(settings, "smtp_password"))
            yield smtp

    async def check_connection(self):
        """Проверить SMTP-вход и NOOP без отправки письма.

        Используется: scripts/check_smtp.py.
        Параметры: self — адаптер с настройками, иных аргументов нет.
        Возвращает None или исключение соединения/входа; операция идёт в рабочем потоке.
        """

        def check():
            """Выполнить блокирующую проверку SMTP в рабочем потоке.

            Используется: check_connection через anyio.to_thread.run_sync.
            Параметры: аргументов нет; адаптер self берётся из замыкания.
            Открывает соединение и требует ответ 250 на NOOP; писем не отправляет.
            """
            with self._connection() as smtp:
                status, _ = smtp.noop()
                if status != 250:
                    raise smtplib.SMTPResponseException(status, b"SMTP check failed")

        await anyio.to_thread.run_sync(check)

    async def send(self, recipient, subject, body):
        """Сформировать MIME-письмо и передать его SMTP-серверу.

        Используется: deliver_pending или явно выбранная пробная отправка.
        Параметры: self — адаптер; recipient — email; subject — тема; body — текст письма.
        Возвращает None после SMTP-приёма; это не подтверждает попадание во входящие.
        """

        def deliver():
            """Выполнить блокирующую SMTP-отправку в рабочем потоке.

            Используется: send через anyio.to_thread.run_sync.
            Параметры: аргументов нет; recipient/subject/body и self берутся из замыкания send.
            Создаёт EmailMessage и вызывает send_message в защищённом соединении.
            """
            message = EmailMessage()
            message["From"] = self.settings.smtp_sender
            message["To"] = recipient
            message["Subject"] = subject
            message.set_content(body)
            with self._connection() as smtp:
                smtp.send_message(message)

        await anyio.to_thread.run_sync(deliver)


def enqueue(
    session,
    settings,
    now,
    *,
    user_id: UUID | None,
    recipient: str | None,
    subject: str,
    body: str,
    challenge=None,
):
    """Записать зашифрованное задание письма в транзакцию бизнес-сценария.

    Используется: AuthService.set_code и reset_password.
    Параметры: session — AsyncSession; settings — ключ outbox; now — время; user_id/challenge —
    связи;
    recipient — email либо None; subject/body — тема и текст.
    Добавляет EmailOutbox без commit и без SMTP; при challenge срок совпадает с кодом, иначе сутки.
    """
    encrypted = (
        Fernet(secret(settings, "mail_encryption_key").encode())
        .encrypt(json.dumps({"subject": subject, "body": body}).encode())
        .decode()
    )
    session.add(
        EmailOutbox(
            user_id=user_id,
            challenge_id=challenge.id if challenge else None,
            recipient=recipient,
            encrypted_payload=encrypted,
            available_at=now,
            expires_at=challenge.expires_at if challenge else now + timedelta(days=1),
        )
    )


async def deliver_pending(factory, settings, mailer: Mailer, clock, limit=20):
    """Доставить ограниченную пачку заданий с lease и повтором временных ошибок.

    Используется: mail_worker и auth-тесты.
    Параметры: factory — фабрика сессий; settings — ключ outbox; mailer — адаптер; clock — часы;
    limit — размер пачки.
    Возвращает None. Закрывает транзакцию до SMTP, при ошибке откладывает повтор, после успеха
    очищает тело.
    """
    for _ in range(limit):
        now = clock()
        async with factory() as session, session.begin():
            row = await session.scalar(
                select(EmailOutbox)
                .where(
                    EmailOutbox.sent_at.is_(None),
                    EmailOutbox.available_at <= now,
                    EmailOutbox.expires_at > now,
                    or_(EmailOutbox.leased_until.is_(None), EmailOutbox.leased_until <= now),
                )
                .order_by(EmailOutbox.available_at, EmailOutbox.id)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if row is None:
                return
            row.leased_until = now + timedelta(seconds=30)
            row.attempts += 1
            row_id, recipient, encrypted = row.id, row.recipient, row.encrypted_payload
        try:
            payload = json.loads(
                Fernet(secret(settings, "mail_encryption_key").encode()).decrypt(encrypted.encode())
            )
            if recipient:
                await mailer.send(recipient, payload["subject"], payload["body"])
        except Exception:
            # Do not log SMTP exception text: providers may include message/credentials.
            async with factory() as session, session.begin():
                row = await session.get(EmailOutbox, row_id, with_for_update=True)
                if row:
                    row.available_at = clock() + timedelta(
                        seconds=min(300, 5 * 2 ** min(row.attempts, 6))
                    )
                    row.leased_until = None
        else:
            async with factory() as session, session.begin():
                row = await session.get(EmailOutbox, row_id, with_for_update=True)
                if row:
                    row.sent_at = clock()
                    row.leased_until = None
                    # Codes are no longer needed in the outbox after delivery.
                    row.encrypted_payload = ""


async def mail_worker(factory, settings, mailer, clock):
    """Регулярно доставлять outbox и очищать истёкшие записи без остановки при временной ошибке.

    Используется: application.lifespan через asyncio.create_task.
    Параметры: factory — фабрика AsyncSession; settings — период опроса/ключ; mailer — адаптер;
    clock — часы.
    Работает до отмены задачи; cleanup выполняется примерно раз в час.
    """
    from food_tracker.modules.auth.cleanup import cleanup

    last_cleanup = None
    while True:
        try:
            await deliver_pending(factory, settings, mailer, clock)
            if last_cleanup is None or clock() - last_cleanup >= timedelta(hours=1):
                await cleanup(factory, clock())
                last_cleanup = clock()
        except Exception:
            # A temporarily unavailable database must not permanently stop delivery.
            pass
        await asyncio.sleep(settings.mail_poll_seconds)
