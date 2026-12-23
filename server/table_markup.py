"""Tabeli ja looksulgude lamendamine otsinguteksti jaoks (ADR 0096). Ainult stdlib.

`|`, `{` ja `}` eemaldatakse AINULT nende tägide sees: mujal on need lehe enda tekst.
"""
import re

# Ainult sisemine plokk: looksulud võivad olla looksulgude sees.
_BLOCK_RE = re.compile(r"<(tab|brace)>((?:(?!<(?:tab|brace)>).)*?)</\1>", re.S)
_SEP_RE = re.compile(r" ?\| ?")
# Poolitus lahtri lõpus, sulgevad tägid võivad järgneda (`<f>Pfar⸗</f>`).
_HYPHEN_RE = re.compile(r"(?<=\w)[-⸗¬]((?:</?[a-z]+\d*>)*)\s*$")


# Reavahetus lahtri sees; poolitatud sõna liidetakse (`Pfar¬<lb/>rer`).
_LB_HYPHEN_RE = re.compile(r"(?<=\w)[-⸗¬]((?:</?[a-z]+\d*>)*)\s*<lb/>\s*")


def _tab(body: str) -> str:
    rows = [_SEP_RE.split(line) for line in body.split("\n") if line.strip()]
    for i, row in enumerate(rows):
        for c, cell in enumerate(row):
            # Poolitatud sõna jätkub SAMA veeru järgmises reas, mitte kõrvallahtris.
            j = i + 1
            while _HYPHEN_RE.search(cell) and j < len(rows) and c < len(rows[j]) and rows[j][c].strip():
                cell = _HYPHEN_RE.sub(r"\1", cell) + rows[j][c].strip()
                rows[j][c] = ""
                j += 1
            row[c] = cell
    return "\n".join(" ".join(c for c in row if c.strip()) for row in rows)


def normalize_table_rows(text: str) -> str:
    """Salvestusel: lahtrite vahel täpselt ` | `, servades tühikuta (idempotentne).

    Tühja lahtrisse tippides jääb eraldaja kõrvalt tühik puudu (`ab| 12`); lahtrite arvu ja
    sisu ei muudeta, marginaaliaread jäävad puutumata.
    """
    if not text or "<tab>" not in text:
        return text

    def row(line: str) -> str:
        if "|" not in line or "<m>" in line:
            return line
        return " | ".join(c.strip() for c in line.split("|")).strip()

    def repl(m):
        if m.group(1) != "tab":
            return m.group(0)
        return "<tab>" + "\n".join(row(ln) for ln in m.group(2).split("\n")) + "</tab>"
    return _BLOCK_RE.sub(repl, text)


def linearize_tables(text: str) -> str:
    """`<tab>`/`<brace>` plokid lugemisjärjekorras tavatekstiks (tägid eemaldatakse)."""
    if not text or "<" not in text:
        return text
    text = _LB_HYPHEN_RE.sub(r"\1", text).replace("<lb/>", " ")

    def repl(m):
        if m.group(1) == "tab":
            return _tab(m.group(2))
        return "\n".join(ln for ln in m.group(2).split("\n") if ln.strip() not in ("{", "}"))
    n = 1
    while n:
        text, n = _BLOCK_RE.subn(repl, text)
    return text
