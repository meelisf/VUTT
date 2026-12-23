"""Meili konteineri käsk: indeksifailide ettelugemine ei tohi Meili starti takistada (ADR 0005)."""
import os
import re
import subprocess
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _kask(tmp_path):
    with open(os.path.join(ROOT, "docker-compose.yml"), encoding="utf-8") as f:
        sisu = f.read()
    # PyYAML ei ole projekti sõltuvus — käsuplokk loetakse taande järgi.
    m = re.search(r"\n    command:\n      - /bin/sh\n      - -c\n      - \|\n((?: {8}.*\n)+)", sisu)
    assert m, "meilisearch-teenuse käsuplokki ei leitud"
    kask = textwrap.dedent(m.group(1))
    meili = tmp_path / "meilisearch"
    meili.write_text("#!/bin/sh\necho MEILI-KAIVITUS\n")
    meili.chmod(0o755)
    # Compose asendab `$`-muutujad; käsus neid olla ei tohi.
    assert "$" not in kask
    skript = kask.replace("/bin/meilisearch", str(meili)).replace("/meili_data", str(tmp_path / "md"))
    return ["/bin/sh", "-c", skript]


@pytest.mark.parametrize("indeks_olemas", [True, False])
def test_meili_kaivitub_ka_tuhja_andmekaustaga(tmp_path, indeks_olemas):
    if indeks_olemas:
        kaust = tmp_path / "md" / "data.ms" / "indexes" / "abc"
        kaust.mkdir(parents=True)
        (kaust / "data.mdb").write_bytes(b"x" * 1000)
    r = subprocess.run(_kask(tmp_path), capture_output=True, text=True, timeout=10)
    assert r.returncode == 0
    assert "MEILI-KAIVITUS" in r.stdout
    assert "ettelugemine lõpetatud" in r.stdout


def test_meili_ei_oota_ettelugemist(tmp_path):
    """Lugeja jääb FIFO taha kinni, Meili peab ikka käivituma."""
    kaust = tmp_path / "md" / "data.ms" / "indexes" / "abc"
    kaust.mkdir(parents=True)
    fifo = kaust / "data.mdb"
    os.mkfifo(fifo)
    p = subprocess.Popen(_kask(tmp_path), stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "MEILI-KAIVITUS"
    finally:
        with open(fifo, "wb"):  # vabastab lugeja
            pass
        p.communicate(timeout=10)
