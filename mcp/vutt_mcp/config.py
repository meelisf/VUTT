"""Env-muutujate lugemine ja valideerimine.

`VUTT_MEILI_SEARCH_KEY` on ADR 0021 teadlik erand „üks nimi ühe seade kohta"
reeglist: VUTT-is kannab sama väärtus nime `MEILI_SEARCH_KEY`, aga see server
paigaldatakse pipx-iga globaalselt ega loe repo `.env`-i — prefiks väldib
kollisiooni kasutaja shellis oleva võõra `MEILI_SEARCH_KEY`-ga.

Võti on VALIKULINE (ADR 0090 täiendus 2026-12-04): ilma selleta töötab server
anonüümses režiimis — klient küsib sama avaliku tenant-tokeni, mille saab iga
sisselogimata veebikülastaja (`GET /api/files/api/meili-token`). Võti on vaja
ainult adminil (piiratud kogud, kõik töökollektsioonid).
"""
import os
from dataclasses import dataclass

DEFAULT_BASE_URL = "https://vutt.utlib.ut.ee"


@dataclass(frozen=True)
class Settings:
    base_url: str
    meili_key: str | None  # None = anonüümne režiim (avalik korpus)


def load_settings() -> Settings:
    """Loeb seaded keskkonnast. Võrku EI puuduta.

    Käivitamisel ei tehta ühtki päringut: VUTT-i lühike katkestus kliendi
    käivitamise hetkel ei tohi tähendada, et agent kaotab kogu
    tööriistakomplekti. Kehtetu võti selgub esimesel tööriistakutsel.
    Võtme puudumine EI ole viga: siis on režiim anonüümne.
    """
    key = os.getenv("VUTT_MEILI_SEARCH_KEY", "").strip() or None
    base = os.getenv("VUTT_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    return Settings(base_url=base, meili_key=key)
