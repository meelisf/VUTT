#!/usr/bin/env python3
"""Välise MCP-kasutaja avalik tenant-token (serveri otsinguvõtme asemel).

Serveri `MEILI_SEARCH_KEY` on ka saidi tenant-tokenite allkirjastamisvõti ja näeb
piiratud kogusid — seda välisele kasutajale ei anta. Selle asemel:

1. Meilis luuakse kasutajale OMA võti `mcp-<nimi>` (ainult `search`, indeksid
   `teosed` + `kirjad`, aegub).
2. Selle võtmega allkirjastatakse tenant-token, mis kannab SAMA reeglit kui
   sisselogimata kasutaja (`meilisearch_ops.sign_tenant_token(…, None, …)`):
   ainult avalik korpus.
3. Kasutaja paneb tokeni `VUTT_MEILI_SEARCH_KEY` väärtuseks. MCP saadab selle
   `Bearer`-ina Meilile; `/mcp/work-sets` käsitleb teda anonüümsena (avalikud kogud).

Tühistus = võtme kustutamine (`revoke`): ainult selle kasutaja token lakkab
töötamast, saidi otsing ja serveri võti jäävad puutumata.

Kasutamine (serveris, backendi konteineris):
    docker exec vutt-backend python3 scripts/mcp_tenant_token.py create --name doktorant-x --until 2027-06-30
    docker exec vutt-backend python3 scripts/mcp_tenant_token.py list
    docker exec vutt-backend python3 scripts/mcp_tenant_token.py revoke --name doktorant-x

`create` kirjutab tokeni stdout-i (üks rida), muu info stderr-i. Token on saladus:
saada turvalise kanali kaudu, mitte e-kirja ega gitti.
"""
import argparse
import contextlib
import os
import re
import sys
import types
from datetime import datetime, timezone

import requests

# Fake-package muster väldib server/__init__.py kõrvalefekte (sama mis
# verify_meili_seed_live_parity.py-s).
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if 'server' not in sys.modules:
    _server_pkg = types.ModuleType('server')
    _server_pkg.__path__ = [os.path.join(_PROJECT_ROOT, 'server')]
    _server_pkg.__package__ = 'server'
    sys.modules.setdefault('server', _server_pkg)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

PREFIX = "mcp-"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
TIMEOUT = 15


def key_name(name: str) -> str:
    if not NAME_RE.match(name):
        raise ValueError("Nimi: väiketähed, numbrid ja sidekriips, 2–41 märki (nt doktorant-x).")
    return PREFIX + name


def parse_until(value: str, now: datetime | None = None) -> datetime:
    """`YYYY-MM-DD` → selle päeva lõpp UTC-s. Minevik on viga."""
    try:
        day = datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise ValueError("--until peab olema kujul YYYY-MM-DD") from None
    until = day.replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
    if until <= (now or datetime.now(timezone.utc)):
        raise ValueError("--until on minevikus")
    return until


def key_body(name: str, until: datetime, description: str) -> dict:
    """Meili võtme kirjeldus: ainult otsing, ainult avalikud indeksid, aegub ise.

    Võti aegub SAMAL ajal tokeniga — kui token peaks kuidagi aegumiseta lekkima,
    lõpetab emavõtme aegumine ta ikkagi.
    """
    from server.meili_settings import LETTERS_INDEX_NAME
    from server.config import INDEX_NAME
    return {
        "name": key_name(name),
        "description": description,
        "actions": ["search"],
        "indexes": [INDEX_NAME, LETTERS_INDEX_NAME],
        "expiresAt": until.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


class Meili:
    def __init__(self):
        from server.config import MEILI_URL, MEILI_KEY
        if not MEILI_KEY:
            raise SystemExit("MEILI_MASTER_KEY puudub — jooksuta backendi konteineris.")
        self.url = MEILI_URL.rstrip("/")
        self.headers = {"Authorization": f"Bearer {MEILI_KEY}"}

    def keys(self) -> list[dict]:
        r = requests.get(f"{self.url}/keys", params={"limit": 1000},
                         headers=self.headers, timeout=TIMEOUT)
        r.raise_for_status()
        return [k for k in r.json().get("results", []) if (k.get("name") or "").startswith(PREFIX)]

    def find(self, name: str) -> dict | None:
        full = key_name(name)
        return next((k for k in self.keys() if k.get("name") == full), None)

    def create(self, body: dict) -> dict:
        r = requests.post(f"{self.url}/keys", json=body, headers=self.headers, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()

    def delete(self, uid: str) -> None:
        r = requests.delete(f"{self.url}/keys/{uid}", headers=self.headers, timeout=TIMEOUT)
        r.raise_for_status()


def cmd_create(args) -> int:
    from server.meilisearch_ops import sign_tenant_token
    until = parse_until(args.until)
    meili = Meili()
    if meili.find(args.name):
        print(f"{key_name(args.name)} on juba olemas. Uue tokeni jaoks: revoke, siis create.",
              file=sys.stderr)
        return 1
    key = meili.create(key_body(args.name, until, args.description or ""))
    # user=None → sama reegel kui sisselogimata kasutajal: ainult avalik korpus.
    token = sign_tenant_token(key["key"], key["uid"], None, until)
    print(f"Loodud {key['name']} (uid {key['uid']}), kehtib kuni {until:%Y-%m-%d} UTC.",
          file=sys.stderr)
    print(token)
    return 0


def cmd_list(args) -> int:
    keys = Meili().keys()
    if not keys:
        print("MCP-võtmeid ei ole.")
    for k in keys:
        print(f"{k['name']}\taegub {k.get('expiresAt') or '—'}\t{k.get('description') or ''}")
    return 0


def cmd_revoke(args) -> int:
    meili = Meili()
    key = meili.find(args.name)
    if not key:
        print(f"{key_name(args.name)} ei leitud.", file=sys.stderr)
        return 1
    meili.delete(key["uid"])
    print(f"Kustutatud {key['name']} — selle token ei kehti enam.")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create", help="loo võti ja väljasta token")
    c.add_argument("--name", required=True, help="nt doktorant-x (võti: mcp-doktorant-x)")
    c.add_argument("--until", required=True, help="viimane kehtiv päev, YYYY-MM-DD")
    c.add_argument("--description", help="kellele / milleks (näha list'is)")
    sub.add_parser("list", help="olemasolevad MCP-võtmed")
    r = sub.add_parser("revoke", help="kustuta võti → token kehtetu")
    r.add_argument("--name", required=True)
    args = p.parse_args(argv)
    # `server.config` prindib importimisel stdout-i — `create` stdout peab olema
    # AINULT token (kopeeritakse/suunatakse otse edasi).
    with contextlib.redirect_stdout(sys.stderr):
        import server.config  # noqa: F401
        import server.meilisearch_ops  # noqa: F401
    try:
        return {"create": cmd_create, "list": cmd_list, "revoke": cmd_revoke}[args.cmd](args)
    except ValueError as exc:
        print(f"Viga: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
