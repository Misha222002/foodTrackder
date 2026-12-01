"""Сценарии аккаунта и авторизации с транзакциями, лимитами и блокировками БД.

Вызывается auth/router.py и зависимостью CurrentUser. Проверяет правила регистрации,
коды, пароли и состояние сеансов; криптографические операции делегирует core/security.py,
а письмо сохраняет в outbox вместе с изменением состояния, без SMTP внутри транзакции.
"""

import hmac
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, text, update

from food_tracker.core.errors import DomainError
from food_tracker.core.security import (
    code_digest,
    decode_token,
    digest,
    encode_token,
    hash_password,
    keyed_digest,
    secret,
    verify_password,
)
from food_tracker.modules.auth.mail import enqueue
from food_tracker.modules.auth.models import (
    AuthRateLimit,
    AuthSession,
    EmailChallenge,
    RefreshToken,
)
from food_tracker.modules.auth.schemas import ChallengeResponse, TokenResponse
from food_tracker.modules.users.models import User


def normalize_email(email):
    # MVP treats both parts case-insensitively; no provider-specific dot/plus rewriting.
    """Привести email к одному виду для поиска аккаунта и лимитов.

    Используется: AuthService при поиске аккаунта и вычислении account_key.
    Параметры: email — адрес из DTO или модели User.
    Возвращает строку без крайних пробелов в casefold; правила точек/plus провайдера не применяет.
    """
    return str(email).strip().casefold()


class AuthService:
    """Объединить правила аккаунта и авторизации в транзакционные сценарии.

    Используется: auth/router.py и auth/dependencies.CurrentUser.
    Параметры: session — AsyncSession запроса; settings — серверные Settings; clock — функция
    UTC-времени.
    Конструктор проверяет наличие ключей. Публичные методы выполняют регистрацию/коды/сеансы/сброс.
    """

    def __init__(self, session, settings, clock):
        """Подготовить зависимости auth-сценариев и отклонить ненастроенную авторизацию.

        Используется: auth.dependencies.get_service.
        Параметры: self — создаваемый сервис; session — AsyncSession; settings — Settings; clock —
        часы.
        Сохраняет зависимости и вызывает secret для обязательных ключей; при отсутствии ключа — 503.
        """
        self.db, self.settings, self.clock = session, settings, clock
        for name in (
            "access_jwt_secret",
            "refresh_jwt_secret",
            "code_hmac_secret",
            "csrf_secret",
            "mail_encryption_key",
        ):
            secret(settings, name)

    def account_key(self, email):
        """Получить устойчивый HMAC-идентификатор email для лимитов и блокировок.

        Используется: регистрация, вход, восстановление и session_claims.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; email — адрес
        аккаунта.
        Возвращает hex-строку, чтобы не хранить исходный email в счётчиках.
        """
        return keyed_digest(secret(self.settings, "code_hmac_secret"), normalize_email(email))

    @asynccontextmanager
    async def transaction(self, account_key, ip):
        """Сериализовать изменения аккаунта/IP и сохранить счётчики неуспешных попыток.

        Используется: изменяющие auth-сценарии через async with.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; account_key — HMAC
        аккаунта; ip — адрес соединения.
        Берёт advisory locks в постоянном порядке. DomainError сохраняется после commit; иная
        ошибка откатывает транзакцию.
        """
        failure = None
        async with self.db.begin():
            keys = [f"account:{account_key}", f"ip:{ip}"]
            lock_ids = sorted(
                {
                    int(keyed_digest(secret(self.settings, "code_hmac_secret"), key)[:16], 16)
                    % (2**63 - 1)
                    for key in keys
                }
            )
            for lock_id in lock_ids:
                await self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id})
            try:
                await self.limit("request:ip", ip, self.settings.auth_request_ip_limit, 3600)
                yield
            except DomainError as error:
                failure = error
        if failure:
            raise failure

    async def limit(self, scope, identity, maximum, seconds):
        """Учесть попытку в ограниченном временном окне и остановить перебор.

        Используется: transaction, send_limits, check_code и login под блокировками.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; scope — вид
        бюджета; identity — аккаунт/IP; maximum — предел; seconds — длина окна.
        Обновляет счётчик без собственного commit; при исчерпании поднимает 429 с retryAfterSeconds.
        """
        now = self.clock()
        bucket = keyed_digest(secret(self.settings, "code_hmac_secret"), f"{scope}:{identity}")
        row = await self.db.get(AuthRateLimit, bucket, with_for_update=True)
        if row is None:
            row = AuthRateLimit(
                bucket=bucket,
                window_started_at=now,
                expires_at=now + timedelta(seconds=seconds),
                count=0,
            )
            self.db.add(row)
        elif row.expires_at <= now:
            row.count, row.window_started_at = 0, now
            row.expires_at = now + timedelta(seconds=seconds)
        if row.count >= maximum:
            raise DomainError(
                429,
                "RATE_LIMITED",
                "Слишком много попыток. Попробуйте позже",
                {"retryAfterSeconds": max(1, int((row.expires_at - now).total_seconds()))},
            )
        row.count += 1
        await self.db.flush()

    async def send_limits(self, account, ip, *, check_interval=True):
        """Ограничить частоту писем и запросов отправки по аккаунту/IP.

        Используется: register, resend, login и forgot_password.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; account — HMAC
        аккаунта; ip — адрес; check_interval — проверять ли паузу после отправки.
        Расходует часовые бюджеты. check_interval=False сохраняет бюджеты при отказе повторной
        регистрации.
        """
        last_sent = await self.db.scalar(
            select(EmailChallenge.sent_at)
            .where(EmailChallenge.account_key == account)
            .order_by(EmailChallenge.sent_at.desc())
            .limit(1)
        )
        if check_interval and last_sent:
            remaining = (
                last_sent + timedelta(seconds=self.settings.resend_interval_seconds) - self.clock()
            ).total_seconds()
            if remaining > 0:
                raise DomainError(
                    429,
                    "RESEND_TOO_SOON",
                    "Повторите отправку позже",
                    {"retryAfterSeconds": max(1, int(remaining))},
                )
        await self.limit("send:account", account, self.settings.code_send_account_limit, 3600)
        await self.limit("send:ip", ip, self.settings.code_send_ip_limit, 3600)

    def challenge_response(self, challenge):
        """Сформировать публичный ответ о challenge без кода и email из БД.

        Используется: сценарии выдачи/повторной отправки кода.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; challenge — запись
        EmailChallenge.
        Возвращает ChallengeResponse с ID, expires_at и resend_available_at.
        """
        return ChallengeResponse(
            challenge_id=challenge.id,
            expires_at=challenge.expires_at,
            resend_available_at=challenge.sent_at
            + timedelta(seconds=self.settings.resend_interval_seconds),
        )

    def set_code(self, challenge, user):
        """Обновить одноразовый код и поставить зашифрованное письмо в outbox.

        Используется: new_challenge и resend внутри общей транзакции.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; challenge —
        изменяемая запись; user — User либо None для неприменимой операции.
        Генерирует шесть цифр, хранит HMAC, обновляет сроки/попытки. При user=None получатель
        отсутствует; SMTP здесь не вызывается.
        """
        now = self.clock()
        code = f"{secrets.randbelow(1000000):06d}"
        challenge.code_digest = code_digest(
            self.settings, challenge.id, challenge.user_id, challenge.purpose, code
        )
        challenge.sent_at = now
        challenge.expires_at = now + timedelta(seconds=self.settings.code_ttl_seconds)
        challenge.attempts = 0
        enqueue(
            self.db,
            self.settings,
            now,
            user_id=challenge.user_id,
            recipient=user.email if user else None,
            subject="Код Ем по плану",
            body=f"Ваш код: {code}\nДействует 10 минут. Никому его не сообщайте.",
            challenge=challenge,
        )

    async def new_challenge(self, user, account, purpose):
        """Создать операцию подтверждения/сброса и погасить прежние коды того же назначения.

        Используется: register, login и forgot_password.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; user — User либо
        None; account — HMAC аккаунта; purpose — verify_email/reset_password.
        Возвращает EmailChallenge после flush; commit остаётся у вызывающего сценария.
        """
        now = self.clock()
        # One active challenge per account/purpose; resend cannot restore old codes.
        await self.db.execute(
            update(EmailChallenge)
            .where(
                EmailChallenge.account_key == account,
                EmailChallenge.purpose == purpose,
                EmailChallenge.consumed_at.is_(None),
            )
            .values(consumed_at=now)
        )
        challenge = EmailChallenge(
            id=uuid4(),
            user_id=user.id if user else None,
            account_key=account,
            purpose=purpose,
            created_at=now,
        )
        self.db.add(challenge)
        self.set_code(challenge, user)
        await self.db.flush()
        return challenge

    async def register(self, email, password, ip):
        """Начать регистрацию без замены пароля уже существующего аккаунта.

        Используется: POST /auth/register.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; email — адрес из
        формы; password — исходный пароль; ip — адрес соединения.
        Возвращает ChallengeResponse. Подтверждённый email получает 409; неподтверждённый
        продолжается с исходным паролем, иначе код не отправляется.
        """
        account = self.account_key(email)
        async with self.transaction(account, ip):
            user = await self.db.scalar(
                select(User).where(User.email == normalize_email(email)).with_for_update()
            )
            if user is not None and user.email_verified_at is not None:
                # This is a refusal, not a code resend: apply budgets without the
                # 60-second send interval, including immediately after verification.
                await self.send_limits(account, ip, check_interval=False)
                raise DomainError(
                    409,
                    "EMAIL_ALREADY_REGISTERED",
                    "Аккаунт с таким email уже зарегистрирован",
                    {
                        "fields": [
                            {
                                "path": "email",
                                "type": "email_already_registered",
                                "message": "Войдите в аккаунт или восстановите пароль",
                            }
                        ]
                    },
                )
            await self.send_limits(account, ip)
            password_hash = await hash_password(password)
            if user is None:
                user = User(id=uuid4(), email=normalize_email(email), password_hash=password_hash)
                self.db.add(user)
                await self.db.flush()
                challenge = await self.new_challenge(user, account, "verify_email")
            elif user.email_verified_at is None and await verify_password(
                user.password_hash, password
            ):
                # Resume only after proving knowledge of the original password.
                # Never replace the account or its password during re-registration.
                challenge = await self.new_challenge(user, account, "verify_email")
            else:
                # A repeated public registration never modifies another account/password,
                # nor issues a code that could authenticate a different chosen password.
                challenge = EmailChallenge(
                    id=uuid4(),
                    user_id=None,
                    account_key=account,
                    purpose="verify_email",
                    created_at=self.clock(),
                )
                self.db.add(challenge)
                self.set_code(challenge, None)
                await self.db.flush()
            result = self.challenge_response(challenge)
        return result

    async def lookup_challenge(self, challenge_id, purpose):
        # Read key without holding a row lock; all writes take advisory account lock first.
        """Узнать ключ аккаунта до захвата блокировок в фиксированном порядке.

        Используется: resend, verify_email и reset_password.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; challenge_id —
        UUID операции; purpose — ожидаемое назначение для вызывающего сценария.
        Возвращает account_key либо строку UUID при отсутствии записи; завершает транзакцию
        чтения. purpose здесь не проверяется: проверка выполняется под блокировкой позже.
        """
        row = await self.db.get(EmailChallenge, challenge_id)
        account = row.account_key if row else str(challenge_id)
        await self.db.rollback()
        return account

    async def resend(self, challenge_id, ip):
        """Выпустить свежий код подтверждения с соблюдением паузы и бюджетов.

        Используется: POST /auth/verification/resend.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; challenge_id —
        UUID начатого подтверждения; ip — адрес соединения.
        Возвращает сроки того же challenge; прежний код теряет силу. Непригодная операция — 400,
        ранняя отправка — 429.
        """
        account = await self.lookup_challenge(challenge_id, "verify_email")
        async with self.transaction(account, ip):
            row = await self.db.get(EmailChallenge, challenge_id, with_for_update=True)
            if row is None or row.purpose != "verify_email" or row.consumed_at:
                raise DomainError(400, "CODE_INVALID", "Запросите новый код")
            now = self.clock()
            wait = (
                row.sent_at + timedelta(seconds=self.settings.resend_interval_seconds) - now
            ).total_seconds()
            if wait > 0:
                raise DomainError(
                    429,
                    "RESEND_TOO_SOON",
                    "Повторите отправку позже",
                    {"retryAfterSeconds": max(1, int(wait))},
                )
            await self.send_limits(account, ip)
            user = await self.db.get(User, row.user_id) if row.user_id else None
            self.set_code(row, user)
            result = self.challenge_response(row)
        return result

    async def check_code(self, challenge_id, code, purpose, account, ip):
        """Атомарно проверить назначение/срок/попытки кода и погасить успешный challenge.

        Используется: verify_email и reset_password внутри transaction.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; challenge_id —
        UUID; code — введённые цифры; purpose — назначение; account — HMAC; ip — адрес.
        Возвращает запись challenge либо DomainError 400/429; неверная попытка тоже учитывается.
        """
        await self.limit("guess:account", account, self.settings.code_attempt_account_limit, 3600)
        await self.limit("guess:ip", ip, self.settings.code_attempt_ip_limit, 3600)
        row = await self.db.get(EmailChallenge, challenge_id, with_for_update=True)
        if not row or row.purpose != purpose or row.consumed_at:
            raise DomainError(400, "CODE_INVALID", "Код недействителен. Запросите новый код")
        if row.expires_at <= self.clock():
            raise DomainError(400, "CODE_EXPIRED", "Срок кода истёк. Запросите новый код")
        if row.attempts >= self.settings.code_max_attempts:
            raise DomainError(
                429, "CODE_ATTEMPTS_EXCEEDED", "Попытки исчерпаны. Запросите новый код"
            )
        row.attempts += 1
        expected = code_digest(self.settings, row.id, row.user_id, row.purpose, code)
        if not hmac.compare_digest(row.code_digest, expected) or row.user_id is None:
            raise DomainError(400, "CODE_INVALID", "Неверный код")
        row.consumed_at = self.clock()
        return row

    async def issue_tokens(self, user, auth_session=None):
        """Создать access/refresh и сохранить историю refresh без исходного токена.

        Используется: verify_email, login и refresh внутри транзакции.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; user — проверенный
        User; auth_session — существующий сеанс при ротации или None.
        Возвращает (TokenResponse, строка refresh, абсолютный срок сеанса). Новый refresh не
        продлевает существующий сеанс.
        """
        now = self.clock()
        if auth_session is None:
            auth_session = AuthSession(
                id=uuid4(),
                user_id=user.id,
                created_at=now,
                expires_at=now + timedelta(seconds=self.settings.session_ttl_seconds),
            )
            self.db.add(auth_session)
            await self.db.flush()
        access_expiry = min(
            auth_session.expires_at, now + timedelta(seconds=self.settings.access_ttl_seconds)
        )
        access, _ = encode_token(
            self.settings, "access", user.id, auth_session.id, now, access_expiry, role=user.role
        )
        refresh, jti = encode_token(
            self.settings, "refresh", user.id, auth_session.id, now, auth_session.expires_at
        )
        self.db.add(
            RefreshToken(
                jti=jti,
                session_id=auth_session.id,
                token_digest=digest(refresh),
                expires_at=auth_session.expires_at,
            )
        )
        response = TokenResponse(
            access_token=access,
            expires_at=access_expiry,
            expires_in=int(access_expiry.timestamp()) - int(now.timestamp()),
            user_id=user.id,
        )
        return response, refresh, auth_session.expires_at

    async def verify_email(self, challenge_id, code, ip):
        """Подтвердить владение почтой по одноразовому коду и открыть сеанс.

        Используется: POST /auth/verify-email.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; challenge_id —
        UUID подтверждения; code — шесть цифр; ip — адрес соединения.
        Подтверждает User, гасит другие регистрационные коды и возвращает результат issue_tokens.
        """
        account = await self.lookup_challenge(challenge_id, "verify_email")
        async with self.transaction(account, ip):
            row = await self.check_code(challenge_id, code, "verify_email", account, ip)
            user = await self.db.get(User, row.user_id, with_for_update=True)
            if user.email_verified_at is not None:
                raise DomainError(400, "CODE_INVALID", "Код уже использован")
            user.email_verified_at = self.clock()
            user.updated_at = self.clock()
            # Invalidate every outstanding registration challenge for this user.
            await self.db.execute(
                update(EmailChallenge)
                .where(
                    EmailChallenge.user_id == user.id,
                    EmailChallenge.purpose == "verify_email",
                    EmailChallenge.consumed_at.is_(None),
                )
                .values(consumed_at=self.clock())
            )
            result = await self.issue_tokens(user)
        return result

    async def current_user(self, access):
        """Установить текущего пользователя по JWT и действующему сеансу в БД.

        Используется: auth.dependencies.get_current_user для защищённых ручек.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; access —
        JWT-строка из Bearer-заголовка.
        Возвращает User с актуальной ролью или 401. Проверяет подтверждение и отзыв/срок сеанса
        после decode_token.
        """
        claims = decode_token(self.settings, access, "access", self.clock())
        row = await self.db.scalar(
            select(User)
            .join(AuthSession, AuthSession.user_id == User.id)
            .where(
                User.id == UUID(claims["sub"]),
                AuthSession.id == UUID(claims["sid"]),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > self.clock(),
                User.email_verified_at.is_not(None),
            )
        )
        if row is None:
            raise DomainError(401, "SESSION_EXPIRED", "Войдите в аккаунт заново")
        return row

    async def login(self, email, password, ip):
        """Проверить пароль и продолжить подтверждение либо открыть новый сеанс.

        Используется: POST /auth/login.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; email — адрес;
        password — введённый пароль; ip — адрес соединения.
        Возвращает VerificationRequired для неподтверждённого User либо результат issue_tokens;
        неверный вход — 401, бюджеты — 429.
        """
        from food_tracker.core.security import DUMMY_PASSWORD_HASH, verify_password
        from food_tracker.modules.auth.schemas import VerificationRequired

        account = self.account_key(email)
        async with self.transaction(account, ip):
            await self.limit("login:account", account, self.settings.login_account_limit, 900)
            await self.limit("login:ip", ip, self.settings.login_ip_limit, 900)
            user = await self.db.scalar(
                select(User).where(User.email == normalize_email(email)).with_for_update()
            )
            correct = await verify_password(
                user.password_hash if user else DUMMY_PASSWORD_HASH, password
            )
            if not correct or user is None:
                raise DomainError(401, "INVALID_CREDENTIALS", "Неверный email или пароль")
            if user.email_verified_at is None:
                challenge = await self.db.scalar(
                    select(EmailChallenge)
                    .where(
                        EmailChallenge.user_id == user.id,
                        EmailChallenge.purpose == "verify_email",
                        EmailChallenge.consumed_at.is_(None),
                    )
                    .order_by(EmailChallenge.created_at.desc())
                    .limit(1)
                    .with_for_update()
                )
                if challenge is None:
                    await self.send_limits(account, ip)
                    challenge = await self.new_challenge(user, account, "verify_email")
                result = VerificationRequired(**self.challenge_response(challenge).model_dump())
            else:
                result = await self.issue_tokens(user)
        return result

    async def session_claims(self, raw_refresh):
        """Проверить refresh JWT и определить ключ аккаунта до блокировок.

        Используется: refresh и logout.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; raw_refresh —
        строка из HttpOnly-cookie либо None.
        Возвращает (claims, account_key), завершает чтение через rollback. Не заменяет дальнейшую
        проверку записи refresh/сеанса.
        """
        if not raw_refresh:
            raise DomainError(401, "SESSION_EXPIRED", "Войдите в аккаунт заново")
        claims = decode_token(self.settings, raw_refresh, "refresh", self.clock())
        user = await self.db.get(User, UUID(claims["sub"]))
        account = self.account_key(user.email) if user else claims["sub"]
        await self.db.rollback()
        return claims, account

    async def refresh(self, raw_refresh, ip):
        """Однократно заменить refresh и отозвать сеанс при повторе использованного токена.

        Используется: POST /auth/refresh.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; raw_refresh —
        cookie-токен; ip — адрес соединения.
        Возвращает результат issue_tokens; под блокировками проверяет User/сеанс/историю и
        сохраняет связь с новым токеном.
        """
        claims, account = await self.session_claims(raw_refresh)
        async with self.transaction(account, ip):
            user = await self.db.get(User, UUID(claims["sub"]), with_for_update=True)
            auth_session = await self.db.get(AuthSession, UUID(claims["sid"]), with_for_update=True)
            token = await self.db.get(RefreshToken, UUID(claims["jti"]), with_for_update=True)
            if (
                not user
                or not user.email_verified_at
                or not auth_session
                or auth_session.user_id != user.id
                or auth_session.revoked_at
                or auth_session.expires_at <= self.clock()
                or not token
                or token.session_id != auth_session.id
                or token.expires_at <= self.clock()
                or not hmac.compare_digest(token.token_digest, digest(raw_refresh))
            ):
                raise DomainError(401, "SESSION_EXPIRED", "Войдите в аккаунт заново")
            if token.used_at:
                auth_session.revoked_at = self.clock()
                raise DomainError(401, "REFRESH_REUSED", "Сессия отозвана. Войдите заново")
            token.used_at = self.clock()
            result = await self.issue_tokens(user, auth_session)
            token.replaced_by_jti = decode_token(self.settings, result[1], "refresh", self.clock())[
                "jti"
            ]
            token.replaced_by_jti = UUID(token.replaced_by_jti)
        return result

    async def logout(self, raw_refresh, ip):
        """Отозвать текущий сеанс с повторяемым безопасным выходом.

        Используется: POST /auth/logout.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; raw_refresh —
        cookie-токен либо None; ip — адрес соединения.
        Возвращает None; отсутствие/истечение токена допустимо. Удаление cookie выполняет
        HTTP-контроллер.
        """
        try:
            claims, account = await self.session_claims(raw_refresh)
        except DomainError as error:
            if error.status == 401:
                return
            raise
        async with self.transaction(account, ip):
            auth_session = await self.db.get(AuthSession, UUID(claims["sid"]), with_for_update=True)
            token = await self.db.get(RefreshToken, UUID(claims["jti"]))
            if (
                auth_session
                and auth_session.user_id == UUID(claims["sub"])
                and token
                and token.session_id == auth_session.id
                and hmac.compare_digest(token.token_digest, digest(raw_refresh))
            ):
                auth_session.revoked_at = self.clock()

    async def forgot_password(self, email, ip):
        """Создать код восстановления только для существующего подтверждённого аккаунта.

        Используется: POST /auth/password/forgot.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; email — адрес из
        формы; ip — адрес соединения.
        Возвращает ChallengeResponse; неизвестный email — 404, неподтверждённый — 409; при отказе
        письма/challenge не создаются.
        """
        account = self.account_key(email)
        async with self.transaction(account, ip):
            await self.send_limits(account, ip)
            user = await self.db.scalar(
                select(User).where(User.email == normalize_email(email)).with_for_update()
            )
            if user is None:
                raise DomainError(
                    404,
                    "EMAIL_NOT_FOUND",
                    "Аккаунт с таким email не найден",
                    {
                        "fields": [
                            {
                                "path": "email",
                                "type": "email_not_found",
                                "message": "Проверьте адрес или зарегистрируйтесь",
                            }
                        ]
                    },
                )
            if user.email_verified_at is None:
                raise DomainError(
                    409,
                    "EMAIL_NOT_VERIFIED",
                    "Сначала подтвердите почту аккаунта",
                    {
                        "fields": [
                            {
                                "path": "email",
                                "type": "email_not_verified",
                                "message": (
                                    "Войдите с паролем регистрации и запросите код подтверждения"
                                ),
                            }
                        ]
                    },
                )
            challenge = await self.new_challenge(user, account, "reset_password")
            result = self.challenge_response(challenge)
        return result

    async def reset_password(self, challenge_id, code, password, ip):
        """Сменить пароль по коду и отозвать все сеансы аккаунта.

        Используется: POST /auth/password/reset.
        Параметры: self — экземпляр сервиса с сессией БД, настройками и часами; challenge_id —
        UUID восстановления; code — шесть цифр; password — новый пароль; ip — адрес.
        Меняет хеш, погашает коды и ставит уведомление в outbox. Возвращает None, автоматического
        входа нет.
        """
        account = await self.lookup_challenge(challenge_id, "reset_password")
        async with self.transaction(account, ip):
            row = await self.check_code(challenge_id, code, "reset_password", account, ip)
            user = await self.db.get(User, row.user_id, with_for_update=True)
            if not user or not user.email_verified_at:
                raise DomainError(400, "CODE_INVALID", "Неверный код")
            user.password_hash = await hash_password(password)
            user.updated_at = self.clock()
            await self.db.execute(
                update(AuthSession)
                .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
                .values(revoked_at=self.clock())
            )
            await self.db.execute(
                update(EmailChallenge)
                .where(
                    EmailChallenge.user_id == user.id,
                    EmailChallenge.purpose == "reset_password",
                    EmailChallenge.consumed_at.is_(None),
                )
                .values(consumed_at=self.clock())
            )
            enqueue(
                self.db,
                self.settings,
                self.clock(),
                user_id=user.id,
                recipient=user.email,
                subject="Пароль Ем по плану изменён",
                body=(
                    "Ваш пароль изменён. Все сеансы завершены. "
                    "Если это были не вы, восстановите доступ."
                ),
            )
