"""Entry point: the tray application by default, CLI checks behind flags."""

import argparse
import asyncio
import logging
import re
import sys
from pathlib import Path

from rupost_core.config import ConfigError, Settings

from .logsetup import configure_logging

log = logging.getLogger(__name__)

EMAIL = re.compile(r"[^\s@]+@[^\s@]+")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rupost-desktop", description="Уведомления RuPost в трее Windows"
    )
    parser.add_argument("config", nargs="?", type=Path, help="путь к config.json")
    parser.add_argument("--check-config", action="store_true", help="проверить настройки без сети")
    parser.add_argument(
        "--probe", action="store_true", help="без окна: слушать ящик и показывать тосты"
    )
    parser.add_argument("--dry-run", action="store_true", help="печатать карточки вместо тостов")
    parser.add_argument(
        "--seconds", type=float, default=0, help="остановиться через N секунд (0 — до Ctrl+C)"
    )
    parser.add_argument(
        "--self-test", action="store_true", help="проверить сборку тостов, ничего не показывая"
    )
    parser.add_argument(
        "--register", action="store_true", help="включить клик по тосту (запись в HKCU)"
    )
    parser.add_argument("--unregister", action="store_true", help="убрать регистрацию клика")
    return parser


def toggle_registration(unregister: bool) -> int:
    """Touch HKCU only; this runs from the installer, before any config exists."""
    from .toast import register, unregister

    try:
        if unregister:
            unregister()
            print("Регистрация уведомлений удалена.")
        else:
            register()
            print("Уведомления зарегистрированы. Клик по тосту откроет веб-клиент.")
    except Exception as error:
        print(f"Не удалось изменить регистрацию: {type(error).__name__}", file=sys.stderr)
        return 1
    return 0


def run_checks(args, path: Path) -> int:
    if args.register or args.unregister:
        return toggle_registration(args.unregister)
    try:
        settings = Settings.load(path)
    except ConfigError as error:
        print(str(error), file=sys.stderr)
        return 2
    if not EMAIL.fullmatch(settings.email_user):
        print("Настройка email_user должна быть адресом почты.", file=sys.stderr)
        return 2

    if args.self_test:
        from .probe import self_test

        return self_test(settings)

    if args.check_config:
        print("Конфигурация корректна. Сетевые подключения не выполнялись.")
        print(f"Ящик: {settings.imap_folder} на {settings.imap_server}:{settings.imap_port}")
        visible = "скрыта" if settings.hide_subject else "видна"
        print(f"Звук: {settings.sound}; тема в тосте: {visible}")
        print(f"Веб-клиент: {settings.web_url or 'не задан'}")
        print(f"Проверка IDLE каждые {settings.idle_renew:.0f} с")
        print(f"Данные: {settings.data_path}")
        print(f"Журнал: {settings.log_path}")
        if settings.web_url:
            from .toast import registration_present

            clicks = "включён" if registration_present() else "выключен, нужен --register"
            print(f"Клик по тосту: {clicks}")
        return 0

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


def main(argv: list[str] | None = None) -> int:
    # Redirected output would otherwise use the ANSI code page and mangle Cyrillic.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    checks = bool(
        args.check_config or args.probe or args.register or args.unregister or args.self_test
    )
    if args.config is not None:
        path = args.config
    elif checks:
        path = Path("config.json")
    else:
        from .settings_file import default_config_path

        path = default_config_path()

    if checks:
        return run_checks(args, path)

    from .app import run

    try:
        return run(path)
    except KeyboardInterrupt:
        return 0
    except Exception as error:
        log.error("Application stopped after an error (%s)", type(error).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
