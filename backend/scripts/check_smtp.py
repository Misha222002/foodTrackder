"""Проверить, может ли backend подключиться к настроенному почтовому серверу.

Когда нужен: после настройки SMTP или если коды не приходят; отделяет ошибку соединения/
авторизации от проблем доставки в ящик. SMTP означает протокол отправки электронной почты.
Запуск из backend/: uv run python scripts/check_smtp.py.
Обычно только проверяет TLS/вход. --send-test-to address@example.org дополнительно отправляет
одно письмо: принятие сервером ещё не подтверждает попадание во входящие. .env не изменяет.
"""

import argparse
import asyncio
import smtplib
import ssl

from pydantic import EmailStr, TypeAdapter

from food_tracker.core.config import Settings
from food_tracker.modules.auth.mail import SmtpMailer


async def main():
    """Проверить SMTP и при явном выборе отправить пробное письмо.

    Используется: блоком __main__ при запуске команды из терминала.
    Параметров Python нет; --send-test-to из командной строки задаёт адрес пробного письма.
    Читает Settings; .env не меняет. Ошибки подключения завершают команду через SystemExit.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--send-test-to", type=lambda value: str(TypeAdapter(EmailStr).validate_python(value))
    )
    args = parser.parse_args()
    try:
        settings = Settings()
        mailer = SmtpMailer(settings)
        await mailer.check_connection()
        print("SMTP connection and configured authentication: OK.")
        if args.send_test_to:
            await mailer.send(
                args.send_test_to,
                "Проверка почты Ем по плану",
                "Это проверочное письмо Ем по плану. Ответ не требуется. "
                "Следующим шагом запросите новый код в приложении.",
            )
            print("Test message accepted by SMTP. Check the inbox and spam folder.")
    except smtplib.SMTPAuthenticationError:
        raise SystemExit(
            "SMTP authentication failed. Check the app password and account SMTP settings."
        ) from None
    except ssl.SSLCertVerificationError:
        raise SystemExit(
            "SMTP certificate verification failed. TLS verification remains enabled."
        ) from None
    except (OSError, smtplib.SMTPException):
        raise SystemExit(
            "SMTP connection or delivery failed. Check host, port, TLS and provider settings."
        ) from None


if __name__ == "__main__":
    asyncio.run(main())
