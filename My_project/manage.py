#!/usr/bin/env python
"""Запускает команды управления Django из терминала."""
import os
import sys


def main():
    """Передаёт аргументы командной строки менеджеру Django."""
    # Указывает Django, где искать настройки проекта, если переменная не задана.
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        # Показывает понятную подсказку, если Django недоступен в окружении.
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
