"""Точка запуска проекта: без параметров запускает локальный Django-сервер."""

import os
import sys


def main():
    """Запускает сервер по умолчанию или передаёт аргументы команде Django."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

    from django.core.management import execute_from_command_line

    if len(sys.argv) == 1:
        sys.argv.extend(["runserver", "127.0.0.1:8001"])

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
