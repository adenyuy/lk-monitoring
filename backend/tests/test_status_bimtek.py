"""Status peserta bimtek: cluster = masalah pertama, ambang 50%, kelompok yang belum dimulai tidak ikut."""

from datetime import datetime

from app import lk_baru, rekap_bimtek, status_bimtek
from tests.test_ranking import sekolah


def test_cluster(monkeypatch):
    semua = [
        sekolah("1", "Sari", "Budi", "1", bimtek="Bimtek Lap 1", mg="1/4"),                        # mg rendah, 50% sudah
        sekolah("2", "Sari", "Budi", "1", bimtek="Bimtek Lap 1", lp="Belum", l50="Belum"),          # LP dulu
        sekolah("3", "Sari", "Budi", "1", bimtek="Bimtek Lap 2", progres=0.4),                      # progres 40%
        sekolah("4", "Rudi", "Ani", "2", bimtek="Bimtek Lap 2", l50_rev="Belum", mg="1/4"),         # reviu 50% dulu
        sekolah("5", "Rudi", "Ani", "2", bimtek="Bimtek Lap 2", l50="Belum Due", mg="2/4", bl="0/2"),  # 50% belum due: bl dihitung
        sekolah("6", "Rudi", "Ani", "2", bimtek="Bimtek Lap 2", l50="Belum Due", progres="-"),      # belum due: aman
        sekolah("7", "Rudi", "Ani", "2", bimtek="Bimtek Lap 5", lp="Belum"),                        # belum dimulai
        sekolah("8", "Rudi", "Ani", "2", lp="Belum"),                                               # bukan peserta
    ]
    monkeypatch.setattr(lk_baru, "baca_semua", lambda: semua)
    monkeypatch.setattr(lk_baru, "tanpa_mundur", lambda s: s)
    monkeypatch.setattr(rekap_bimtek, "tag_dimulai", lambda hari=None: {"bimtek lap 1", "bimtek lap 2"})
    monkeypatch.setattr(status_bimtek.schedule, "now", lambda: datetime(2026, 12, 4, 10))
    r = status_bimtek.hitung()
    assert {x["npsn"]: x["cluster"] for x in r["sekolah"]} == {
        "1": "sesuai", "2": "lp", "3": "progres", "4": "l50_rev", "5": "bl", "6": "sesuai"}
    assert r["pilihan_bimtek"] == ["Bimtek Lap 1", "Bimtek Lap 2"]
    s4 = next(x for x in r["sekolah"] if x["npsn"] == "4")
    assert s4["k"]["mg"] == ["1/4", False] and s4["k"]["lp"][1] is False
