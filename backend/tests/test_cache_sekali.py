import threading
import time

from app.sheets import _Cache


def test_muat_serentak_hanya_sekali():
    c, hitung = _Cache(), []

    def muat():
        hitung.append(1)
        time.sleep(0.2)
        return "isi"

    hasil = []
    ts = [threading.Thread(target=lambda: hasil.append(c.get("k", 60, muat))) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert hasil == ["isi"] * 5
    assert len(hitung) == 1


def test_refresh_tetap_memuat_ulang():
    c, hitung = _Cache(), []
    c.get("k", 60, lambda: hitung.append(1))
    c.get("k", 60, lambda: hitung.append(1), refresh=True)
    assert len(hitung) == 2
