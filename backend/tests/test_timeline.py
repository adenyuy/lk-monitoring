"""Timeline mingguan: batas pekan Senin–Minggu, pembagi dinamis, dan fallback ke tab Timeline di LK."""

import pytest

from app import cutoff_baru, rekap_bimtek, timeline

# Kolom wajib export diletakkan sesudah 4 kolom yang dipakai, diisi "x" (pemisah ";" harus tertebak).
LAIN = [k for k in cutoff_baru.WAJIB if k not in ("NPSN", "Angkatan")]
JUDUL = ";".join(["NPSN", "Tanggal PKS", "Tanggal Salur Tahap 1", "Pendahuluan - Tgl Kirim", "Angkatan", *LAIN]) + "\n"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("LKM_BIMTEK_DIR", str(tmp_path))
    monkeypatch.setattr(timeline, "_cache", {})
    tersimpan = []
    monkeypatch.setattr(rekap_bimtek, "simpan_json", lambda tab, tanda, data: tersimpan.append(tab))
    (tmp_path / "2-terbaru").mkdir()
    return tmp_path, tersimpan


def test_kiriman_hari_minggu_masuk_pekan_itu(folder):
    d, _ = folder
    baris = (
        "1;01/09/2026;;13/09/2026 20:00;Angkatan 1",  # Minggu 13 Sep -> Sep W1 (7–13 Sep)
        "2;01/09/2026;;14/09/2026 08:00;Angkatan 3",  # Senin 14 Sep -> Sep W2
        "3;21/09/2026;;;Angkatan 2",                  # PKS Senin 21 Sep (Sep W3): pembagi naik
        "4;01/09/2026;;01/09/2026;Angkatan 4",        # angkatan 4 tidak dihitung
    )
    (d / "2-terbaru" / "Export_Uji_20261124_090000.csv").write_text(
        JUDUL + "".join(r + ";x" * len(LAIN) + "\n" for r in baris), encoding="utf-8")
    data = timeline.hitung()
    assert data["minggu"][0]["selesai"] == "2026-09-13"
    lp = next(k for k in data["komponen"] if k["kode"] == "lp")
    assert lp["pks"][:3] == [1, 2, 2]
    assert data["basis"]["pks"][:3] == [2, 2, 3]


def test_tanpa_export_baca_dari_lk(folder, monkeypatch):
    monkeypatch.setattr(timeline, "baca", lambda: {"minggu": [], "dari": "lk"})
    assert timeline.hitung()["dari"] == "lk"


def test_tambah_kegiatan_validasi():
    import pytest

    from app import timeline
    with pytest.raises(ValueError):
        timeline.tambah_kegiatan("Survey Cepat", "", "14/11/2026", "")  # bukan YYYY-MM-DD
    with pytest.raises(ValueError):
        timeline.tambah_kegiatan("Survey Cepat", "", "2026-11-16", "2026-11-14")  # selesai < mulai


def test_seri_per_angkatan_dan_bimtek():
    from datetime import datetime as dt
    basis = {"pks": {"1": dt(2026, 9, 1), "2": dt(2026, 9, 8)}, "salur1": {"1": dt(2026, 9, 20)}}
    tgl = {k: {} for k, _, _ in timeline.KOMPONEN}
    tgl["lp"] = {"1": dt(2026, 9, 13, 20), "2": dt(2026, 9, 14, 8)}
    basis["pks"]["9"] = dt(2026, 9, 1)  # angkatan 4: dilewati
    s = timeline._seri(basis, tgl, {"1": "1", "2": "3", "9": "4"}, {"2": "B1"}, 4)
    assert s["3|B1"]["komponen"]["lp"]["pks"] == [0, 1, 1, 1]  # angkatan x kelompok
    assert "|B1" in s and "1|B1" not in s
    assert s["|"]["basis"]["pks"] == [2, 2, 2, 2]
    assert s["|"]["komponen"]["lp"]["pks"] == [1, 2, 2, 2]
    assert s["1|"]["komponen"]["lp"]["pks"] == [1, 1, 1, 1]
    assert s["|undang"]["komponen"]["lp"]["pks"] == [0, 1, 1, 1]
    assert s["|tidak"]["basis"]["salur1"] == [0, 1, 1, 1]  # salur 20 Sep -> Sep W2
    assert s["1|tidak"]["komponen"]["lp"]["salur1"] == [0, 1, 1, 1]  # lp sebelum salur: ikut minggu salur
    assert "4|" not in s
