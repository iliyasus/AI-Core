class TournamentClockMiddleware:
    """Обрабатывает наступившие турниры и пропущенные ходы перед игровыми запросами."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/" or request.path.startswith(("/api/", "/accounts/")):
            from .contests import process_competitions
            process_competitions()
        return self.get_response(request)
