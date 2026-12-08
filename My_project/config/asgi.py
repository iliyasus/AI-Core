"""Создаёт ASGI-приложение для серверов, поддерживающих асинхронный протокол."""

import os

from django.core.asgi import get_asgi_application

# Подключает настройки проекта перед созданием обработчика запросов.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# Сервер ASGI импортирует этот объект для обработки входящих запросов.
application = get_asgi_application()
