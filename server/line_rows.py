"""Ridade reegel: lehe tekst → mudeli read (põhitekst + marginaalia).

ÜKS reegel, mille TS-i vaste on `src/components/lineFollow/lineRows.ts`;
mõlemat kontrollib sama fixture (`tests/fixtures/line_rows_cases.json`).
"""
import re

_M_RE = re.compile(r"<m>(.*?)</m>", re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _clean(s: str) -> str:
    """Märgendid maha, tühikud ühte, trim."""
    return _WS_RE.sub(" ", _TAG_RE.sub("", s)).strip()


def rows_of(text: str) -> list[dict]:
    """Lehe tekst → read `{text, doc_line (1-põhine), kind: main|marg}`.

    Iga doc-rea kohta kõigepealt põhitekst (`<m>` plokid välja lõigatud, siis
    märgendid maha), seejärel iga `<m>` ploki sisu eraldi reana. Tühjad jäävad ära.
    """
    rows: list[dict] = []
    for n, raw in enumerate(text.replace("\r", "").split("\n"), 1):
        main = _clean(_M_RE.sub("", raw))
        if main:
            rows.append({"text": main, "doc_line": n, "kind": "main"})
        for m in _M_RE.finditer(raw):
            t = _clean(m.group(1))
            if t:
                rows.append({"text": t, "doc_line": n, "kind": "marg"})
    return rows
