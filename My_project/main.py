from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

PROJECT_DIR = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8001


class ProjectRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PROJECT_DIR), **kwargs)

    def do_GET(self):
        if urlsplit(self.path).path == "/":
            self.path = "/frontend/index.html"
        super().do_GET()


def main():
    server = ThreadingHTTPServer((HOST, PORT), ProjectRequestHandler)
    print(f"Приложение запущено: http://{HOST}:{PORT}/")
    print("Для остановки нажмите Ctrl+C.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
