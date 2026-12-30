"""Välised Docker-pildid on kinnitatud täpse versiooniga (#764 N10-10).

Ujuv tag (`latest`, `v1`, `postgresql-latest`) laseks käsitsi `pull`-il versiooni
andmekausta alt ära nihutada — Meili andmekaust on versioonitundlik.
Oma pilt (`vutt-backend:latest`) ehitatakse kohapeal ja on erand.
"""
import re
from pathlib import Path

COMPOSE = Path(__file__).resolve().parents[1] / "docker-compose.yml"
OMA_PILDID = {"vutt-backend"}
# Lubatud: täpne versioon (v1.60.2, 3.0.3) või major.minor-alpine stiilis Postgres (15-alpine).
UJUV = re.compile(r"(^|[-.])latest$|^v?\d+$")


def _images():
    for line in COMPOSE.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*image:\s*(\S+)", line)   # kommenteeritud read (# image:) jäävad välja
        if m:
            yield m.group(1)


def test_valised_pildid_on_kinnitatud():
    images = list(_images())
    assert images, "docker-compose.yml-ist ei leitud ühtki pilti"
    for image in images:
        name, _, tag = image.rpartition(":")
        if name.rsplit("/", 1)[-1] in OMA_PILDID:
            continue
        assert tag and not UJUV.search(tag), f"ujuv tag: {image}"


def test_meili_turvaparandustega_versioonil():
    """CVE-2026-132750: avaliku otsingutokeniga sai pika filtriga mälu täis ajada (parandatud 1.56.1)."""
    versioonid = [i.rpartition(":v")[2] for i in _images() if i.startswith("getmeili/meilisearch:")]
    assert len(versioonid) == 1
    assert tuple(int(x) for x in versioonid[0].split(".")) >= (1, 56, 1)


def test_meili_malu_on_piiratud():
    """`/meili/` on avalik: Meili ei tohi kogu hosti mälu ära võtta."""
    teenus = COMPOSE.read_text(encoding="utf-8").split("\n  meilisearch:\n")[1].split("\nvolumes:")[0]
    assert re.search(r"^    mem_limit: \d+g$", teenus, re.M)
    assert re.search(r"^      - MEILI_MAX_INDEXING_MEMORY=\d+GiB$", teenus, re.M)
