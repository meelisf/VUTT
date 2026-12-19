"""Konfi commiti tõrke teade kliendile (D19-01).

`mutate_config` ei kaota commiti veal muudatust: fail on kettal, git-ajalugu
jääb vahele (`save_config_with_git`). Kutsujaid on palju ja nad tagastavad
eri kujuga vastuseid (kirje, loend, `{"status": …}`), seepärast ei kanta
tulemust läbi iga kihi, vaid päringu kaupa: `mutate_config` märgib tõrke ja
vahevara lisab vastusele päise `X-Vutt-Git-Committed: false`. Klient
(`apiClient`) näitab selle peale ühe hoiatuse.

Kontekstimuutuja hoiab MUUDETAVAT loendit: sync-route jookseb lõimekogumis
kopeeritud kontekstis, kus `set()` ei jõuaks tagasi, aga sama loendi
täiendamine jõuab. Väljaspool päringut (taustalõim, skript, BackgroundTasks
pärast vastust) on väärtus `None` ja märge jääb ainult logisse.
"""
from contextvars import ContextVar
from typing import Optional

HEADER = b"x-vutt-git-committed"

_failures: ContextVar[Optional[list]] = ContextVar("config_commit_failures", default=None)


def note_config_commit_failed(path: str) -> None:
    failures = _failures.get()
    if failures is not None:
        failures.append(path)


class ConfigCommitReportMiddleware:
    """Puhas ASGI vahevara: päis lisatakse `http.response.start` sõnumile."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        failures: list = []
        token = _failures.set(failures)

        async def send_wrapper(message):
            if message.get("type") == "http.response.start" and failures:
                message = {**message, "headers": [*message.get("headers", []), (HEADER, b"false")]}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            _failures.reset(token)
