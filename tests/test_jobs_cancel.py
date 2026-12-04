"""JobRegistry katkestamine (#897): lipp registris, töö lõpeb olekus `cancelled`."""
import threading
import time

from server.jobs import JobRegistry


def _oota(reg, key, timeout=5.0):
    t0 = time.time()
    while reg.get_status(key).get("state") == "running":
        if time.time() - t0 > timeout:
            raise AssertionError("töö ei lõppenud")
        time.sleep(0.01)
    return reg.get_status(key)


def _blokeeriv_too(reg, key, kind="a"):
    lase = threading.Event()

    def fn(progress):
        lase.wait(5)
        return {"x": 1}

    assert reg.start(key, kind, fn)
    return lase


def test_cancel_sama_liik():
    reg = JobRegistry("t")
    lase = _blokeeriv_too(reg, "w1", "line_boxes")
    assert reg.cancel("w1", "line_boxes") is True
    assert reg.is_cancelled("w1") is True
    lase.set()
    _oota(reg, "w1")


def test_cancel_teine_liik_false():
    reg = JobRegistry("t")
    lase = _blokeeriv_too(reg, "w1", "page_ops")
    assert reg.cancel("w1", "line_boxes") is False
    assert reg.is_cancelled("w1") is False
    lase.set()
    assert _oota(reg, "w1")["state"] == "done"


def test_cancel_idle_false():
    reg = JobRegistry("t")
    assert reg.cancel("w1", "line_boxes") is False
    assert reg.is_cancelled("w1") is False


def test_katkestatud_too_olek_cancelled():
    reg = JobRegistry("t")
    lase = _blokeeriv_too(reg, "w1", "line_boxes")
    reg.cancel("w1", "line_boxes")
    lase.set()
    st = _oota(reg, "w1")
    assert st["state"] == "cancelled"
    assert st["result"] == {"x": 1}
    # lõpetatud töö katkestamine ei tee midagi
    assert reg.cancel("w1", "line_boxes") is False
    assert reg.is_cancelled("w1") is False
