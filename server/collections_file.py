"""`collections.json` range lugeja (#916, D11-01).

Kogude konfiguratsioon on ligipääsu sisend: `collection_tree` loeb tundmatu kogu
avalikuks, seega oleks lugemisviga, mis annab `{}`, vaikne luba — piiratud teos
muutuks loetavaks ja sünk kirjutaks Meilisse `is_public: true`. Siin on
lugemisviga ERAND, mitte tühi konfiguratsioon. Ainult edukalt loetud fail
(ka päriselt tühi `{}`) on konfiguratsioon.

Puhas I/O, ei impordi teisi serveri mooduleid peale `config`-i (kasutavad nii
`cache` kui `meilisearch_ops`, mis on omavahel tsüklis).
"""

import json
from typing import Optional

from .config import COLLECTIONS_FILE


class CollectionsUnavailable(RuntimeError):
    """Kogude konfiguratsiooni ei saa lugeda — ligipääsu ei saa kindlaks teha."""


def read_collections(path: Optional[str] = None) -> dict:
    """Loeb `collections.json`-i. Puuduv, loetamatu või mitte-objekt → `CollectionsUnavailable`."""
    path = path or COLLECTIONS_FILE
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError as e:
        raise CollectionsUnavailable(f"collections.json puudub: {path}") from e
    except (OSError, ValueError) as e:
        raise CollectionsUnavailable(f"collections.json loetamatu: {e}") from e
    if not isinstance(data, dict):
        raise CollectionsUnavailable("collections.json ei ole objekt")
    return data
