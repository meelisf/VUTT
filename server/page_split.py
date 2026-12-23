"""Topeltlehe poolitamise puhtad abifunktsioonid: tekst ja poolte metaandmed."""


def with_split_origin(orig_meta: dict, orig_base: str) -> dict:
    """Algse lehe JSON koos `split_from`-iga: algsete lehtede tüved, vanim ees.

    Läheb gitti poolitusega samas commit'is, nii et lehele viitav ülesanne leiab
    pooled ka siis, kui poolituse järelsünk ebaõnnestus.
    """
    earlier = orig_meta.get("split_from")
    return {**orig_meta, "split_from": [*(earlier if isinstance(earlier, list) else []), orig_base]}


def split_text_at_pb(text: str) -> tuple:
    """Lõikab teksti esimese <pb/> tägi juures.
    Kui <pb/> puudub, tagastab mõlemale sama teksti.
    """
    if '<pb/>' in text:
        idx = text.index('<pb/>')
        return text[:idx].strip(), text[idx + 5:].strip()
    return text, text
