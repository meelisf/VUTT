"""Tabelid ja looksulud otsingutekstis (ADR 0096)."""
from server.marginalia_normalize import normalize_marginalia_tags
from server.meili_doc import clean_text_for_search
from server.page_text import normalize_page_text


def test_tabel_rida_realt_ja_poolitus_veeru_kaupa():
    t = "enne | jääb\n<tab>\n| den 3 Bö¬ | 11 | öre\n| nedag | |\nvahetekst\nXVII | 9 | öre\n</tab>\npärast"
    assert clean_text_for_search(t) == "enne | jääb den 3 Bönedag 11 öre vahetekst XVII 9 öre pärast"


def test_poolitus_vormindustagis():
    assert clean_text_for_search("<tab>\n<f>Pfar⸗</f> | 5\n<f>rer</f> |\n</tab>") == "Pfarrer 5"


def test_looksulud_plokk_plokilt():
    t = "{a}\n<brace>\nφίλε\n{\nπαῖ\nμαθητά\n}\nχαῖρε\n</brace>"
    assert clean_text_for_search(t) == "{a} φίλε παῖ μαθητά χαῖρε"


def test_normaliseerija_ei_muuda_plokke():
    t = "<tab>\n| V | 16\n<m>Dnca</m>\n| VI |\n</tab>\n<brace>\na\n{\nb\n</brace>"
    assert normalize_marginalia_tags(t) == t


def test_salvestus_uhtlustab_eraldajad():
    t = "a|b\n<tab>\nab| 12 |cd\n|  |\n<m>x|y</m>\nvahe\n</tab>"
    ok = "a|b\n<tab>\nab | 12 | cd\n|  |\n<m>x|y</m>\nvahe\n</tab>"
    assert normalize_page_text(t) == ok
    assert normalize_page_text(ok) == ok


def test_reavahetus_lahtris():
    t = "<tab>\n<f>Pfar⸗</f><lb/><f>rer</f><lb/>zu Dorpat | 5\n</tab>"
    assert clean_text_for_search(t) == "Pfarrer zu Dorpat 5"
    assert normalize_page_text(t) == t


def test_sulg_sulu_sees():
    t = "<brace>\nAdfer\n{\nepulas\n<brace>\ncarnes\n{\naſſatas\nelixas\n</brace>\npiſces\n</brace>\nDa mihi"
    out = clean_text_for_search(t)
    assert "{" not in out and "brace" not in out
    assert [w[0] for w in out.split()] == list("Aecaep") + ["D", "m"]
    assert normalize_page_text(t) == t
