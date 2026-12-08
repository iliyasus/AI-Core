"""Точка запуска проекта: без параметров запускает локальный Django-сервер."""

import os
import sys

# Указывает Django, где искать настройки проекта при запуске этого файла.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.core.management import execute_from_command_line

if len(sys.argv) == 1:
    # Без аргументов запускаем локальный сервер; остальные команды передаются Django.
    sys.argv.extend(["runserver", "127.0.0.1:8001"])

execute_from_command_line(sys.argv)
