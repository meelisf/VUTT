"""Lehepõhine lukk: lehe `.txt`/`.json` lugemine–muutmine–kirjutamine on üks toiming (#416).

`save_with_git`-i `_git_write_lock` järjestab ainult kirjutused, mitte nende
ees olevat lugemist: kaks kommentaarivastust lugesid sama algseisu ja teine
kirjutus pühkis esimese vastuse. Kõik lehe JSON-i tervikuna ümber kirjutavad
teed (`/save`, `/git-restore`, kommentaarivastus, kommentaari taaste,
annotatsiooni taaste märkmena) võtavad selle luku ENNE lugemist.

Luku võti on lehe tüvi: `pg1.txt` ja `pg1.json` on sama lukk.
Lukkude järjekord: `page_lock` → `_git_write_lock` (save_with_git sees).
Vastupidist järjekorda ei tohi tekkida.

Lukk on protsessi-lokaalne (uvicorn single-worker). Mitme workeri korral on
vaja protsessideülest lukku — sama piirang nagu `RENDER_SEMAPHORE`-il.
"""
import os
from contextlib import ExitStack, contextmanager

from .keyed_locks import KeyedLocks

# Nõrgad viited: lukk elab ainult nii kaua, kui keegi teda hoiab või ootab.
_locks = KeyedLocks(weak=True)


def _key(path: str) -> str:
    return os.path.realpath(os.path.splitext(path)[0])


@contextmanager
def page_lock(path: str):
    """Hoia lehe lukku (tee võib olla lehe `.txt` või `.json`).

    Asendusmärgi ajal (ADR 0089 p 2) lükkab võõra kirjutuse tagasi — enne luku võtmist
    ja uuesti pärast, sest märk võis tekkida ootamise ajal.
    """
    from . import replace_marker
    slug = replace_marker.slug_for_page_path(path)
    replace_marker.check_not_replacing(slug)
    with _locks.get(_key(path)):
        replace_marker.check_not_replacing(slug)
        yield


@contextmanager
def pages_locked(paths):
    """Hoia mitme lehe lukku korraga — ÜKS tee mitmelehelisele toimingule (D11-05).

    Võtmed dedubleeritakse ja võetakse sorteeritud järjekorras: kaks mitmelehelist
    toimingut ei saa teineteist ummikusse viia, ühelehelised teed võtavad ühe luku.
    Kutsuja võib hoida `work_lock`-i (järjekord `work_lock` → `page_lock` → git).
    """
    with ExitStack() as stack:
        for key_path in sorted({_key(p): p for p in paths}.items()):
            stack.enter_context(page_lock(key_path[1]))
        yield


def page_lock_acquire_nowait(path: str) -> bool:
    """Testide abi: kas lukk on praegu vaba (võtab ja vabastab kohe)."""
    lukk = _locks.get(_key(path))
    if lukk.acquire(blocking=False):
        lukk.release()
        return True
    return False
