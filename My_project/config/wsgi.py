"""Создаёт WSGI-приложение для стандартных серверов Django."""

import os

from django.core.wsgi import get_wsgi_application

# Подключает настройки проекта перед созданием обработчика запросов.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# WSGI-сервер импортирует этот объект для обработки входящих запросов.
application = get_wsgi_application()
