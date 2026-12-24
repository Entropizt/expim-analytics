"""Веб-сервер аналитики на стандартной библиотеке Python.

Раздает статику из каталога static/ и предоставляет JSON API для дашборда,
поступлений и продаж. Запуск: python app.py (слушает 127.0.0.1:8000).
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import analytics
import db

HOST = "127.0.0.1"
PORT = 8000
BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
}


def _static_file(relative: str) -> Path:
    """Возвращает путь к файлу статики внутри каталога static/."""
    return (STATIC_DIR / relative).resolve()


class AnalyticsHandler(BaseHTTPRequestHandler):
    """Маршрутизация GET-страниц, GET-статики и POST-эндпоинтов API."""

    server_version = "ExpimAnalytics/1.0"

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        """Отправляет ответ с заданным статусом, телом и типом содержимого."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict) -> None:
        """Отправляет JSON-ответ (UTF-8, без экранирования кириллицы)."""
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _send_file(self, path: Path) -> None:
        """Отдает файл со страницы; при отсутствии отвечает 404."""
        if not path.is_file():
            self._send_json(404, {"error": "not found: %s" % urlparse(self.path).path})
            return
        content_type = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
        self._send(200, path.read_bytes(), content_type)

    def _read_json_body(self) -> dict:
        """Читает и разбирает JSON из тела запроса; при ошибке возвращает {}."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length <= 0:
            return {}
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def do_GET(self) -> None:  # noqa: N802 - имя метода задано BaseHTTPRequestHandler
        """Обрабатывает страницу, статику и GET /api/dashboard."""
        route = urlparse(self.path)
        path = route.path
        if path in ("/", "/index.html"):
            self._send_file(_static_file("index.html"))
        elif path == "/static/styles.css":
            self._send_file(_static_file("styles.css"))
        elif path == "/static/app.js":
            self._send_file(_static_file("app.js"))
        elif path == "/api/dashboard":
            params = parse_qs(route.query)
            date_from = (params.get("date_from") or [""])[0]
            date_to = (params.get("date_to") or [""])[0]
            self._send_json(200, analytics.calculate_dashboard(date_from=date_from, date_to=date_to))
        else:
            self._send_json(404, {"error": "not found: %s" % path})

    def do_POST(self) -> None:  # noqa: N802 - имя метода задано BaseHTTPRequestHandler
        """Обрабатывает POST /api/purchases и POST /api/sales."""
        path = urlparse(self.path).path
        payload = self._read_json_body()
        if path == "/api/purchases":
            db.add_purchase(purchase_date=str(payload.get("purchase_date") or ""),
                            product_name=str(payload.get("product_name") or ""),
                            qty=int(payload.get("qty") or 0),
                            unit_cost=float(payload.get("unit_cost") or 0.0))
            self._send_json(201, {"status": "ok"})
        elif path == "/api/sales":
            db.add_sale(sale_date=str(payload.get("sale_date") or ""),
                        marketplace=str(payload.get("marketplace") or ""),
                        product_name=str(payload.get("product_name") or ""),
                        qty=int(payload.get("qty") or 0),
                        unit_price=float(payload.get("unit_price") or 0.0),
                        commission=float(payload.get("commission") or 0.0),
                        logistics=float(payload.get("logistics") or 0.0),
                        ads=float(payload.get("ads") or 0.0))
            self._send_json(201, {"status": "ok"})
        else:
            self._send_json(404, {"error": "not found: %s" % path})

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - сигнатура базового класса
        """Печатает строку доступа в консоль."""
        print("%s - %s" % (self.address_string(), format % args))


def main() -> None:
    """Инициализирует базу, запускает HTTP-сервер на 127.0.0.1:8000."""
    db.init_db()
    db.seed_if_empty()
    server = ThreadingHTTPServer((HOST, PORT), AnalyticsHandler)
    print("EXPIM Analytics running at http://%s:%d" % (HOST, PORT))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
