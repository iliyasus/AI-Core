from django.apps import AppConfig


class GameConfig(AppConfig):
    """Настройки приложения и подключение обработчиков сигналов Django."""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'game'

    def ready(self):
        # Импорт регистрирует обработчик создания игрового состояния пользователя.
        import game.signals
