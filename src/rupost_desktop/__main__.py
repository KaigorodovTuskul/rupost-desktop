"""CLI entry point. No dotenv discovery and no network access on import."""

import argparse
import asyncio
import logging
import re
import sys
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from rupost_core.config import ConfigError, Settings

log = logging.getLogger(__name__)


class SafeFormatter(logging.Formatter):
    """Redact configured secrets if one ever reaches a log record."""

    def __init__(self, secrets: tuple[str, ...]):
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self.secrets = sorted((value for value in secrets if value), key=len, reverse=True)

    def formatTime(self, record, datefmt=None):
        return datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")

    def format(self, record):
        result = super().format(record)
        for secret in self.secrets:
            result = result.replace(secret, "<redacted>")
        return result


def configure_logging(settings: Settings) -> None:
    formatter = SafeFormatter((settings.email_pass, settings.email_user, settings.imap_server))
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    settings.log_path.parent.mkdir(parents=True, exist_ok=True)
    logfile = RotatingFileHandler(
        settings.log_path, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8"
    )
    logfile.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=[console, logfile], force=True)
    library = logging.getLogger("imapclient")
    library.handlers = [logging.NullHandler()]
    library.propagate = False


def main(argv: list[str] | None = None) -> int:
    # Redirected output would otherwise use the ANSI code page and mangle Cyrillic.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        prog="rupost-desktop", description="Уведомления RuPost в трее Windows"
    )
    parser.add_argument(
        "config", nargs="?", type=Path, default=Path("config.json"), help="путь к config.json"
    )
    parser.add_argument("--check-config", action="store_true", help="проверить настройки без сети")
    parser.add_argument(
        "--probe", action="store_true", help="прототип: слушать ящик и показывать тосты"
    )
    parser.add_argument("--dry-run", action="store_true", help="печатать карточки вместо тостов")
    parser.add_argument(
        "--self-test", action="store_true", help="проверить сборку тостов, ничего не показывая"
    )
    parser.add_argument(
        "--register", action="store_true", help="включить клик по тосту (запись в HKCU)"
    )
    parser.add_argument("--unregister", action="store_true", help="убрать регистрацию клика")
    parser.add_argument(
        "--seconds", type=float, default=0, help="остановиться через N секунд (0 — до Ctrl+C)"
    )
    args = parser.parse_args(argv)
    try:
        settings = Settings.load(args.config)
    except ConfigError as error:
        print(str(error), file=sys.stderr)
        return 2

    if not re.fullmatch(r"[^\s@]+@[^\s@]+", settings.email_user):
        print("Настройка email_user должна быть адресом почты.", file=sys.stderr)
        return 2

    if args.register or args.unregister:
        from .toast import register, unregister

        try:
            if args.unregister:
                unregister()
                print("Регистрация уведомлений удалена.")
            else:
                register()
                print("Уведомления зарегистрированы. Клик по тосту откроет веб-клиент.")
        except Exception as error:
            print(f"Не удалось изменить регистрацию: {type(error).__name__}", file=sys.stderr)
            return 1
        return 0

    if args.check_config:
        print("Конфигурация корректна. Сетевые подключения не выполнялись.")
        print(f"Ящик: {settings.imap_folder} на {settings.imap_server}:{settings.imap_port}")
        visible = "видна" if settings.hide_subject is False else "скрыта"
        print(f"Звук: {settings.sound}; тема в тосте: {visible}")
        print(f"Веб-клиент: {settings.web_url or 'не задан'}")
        if settings.web_url:
            from .toast import registration_present

            clicks = "включён" if registration_present() else "выключен, нужен --register"
            print(f"Клик по тосту: {clicks}")
        print(f"Данные: {settings.data_path}")
        print(f"Журнал: {settings.log_path}")
        return 0

    if args.self_test:
        from .probe import self_test

        return self_test(settings)

    if not args.probe:
        print(
            "Окно и трей ещё не реализованы. Доступны --check-config и --probe.",
            file=sys.stderr,
        )
        return 2

    try:
        configure_logging(settings)
    except OSError:
        print("Не удалось открыть файл журнала. Проверьте путь и права.", file=sys.stderr)
        return 2

    from .probe import probe, with_password

    try:
        return asyncio.run(probe(with_password(settings), args.seconds, args.dry_run))
    except KeyboardInterrupt:
        return 0
    except Exception as error:
        log.error("Probe stopped after an error (%s)", type(error).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
