"""Timeline dari workbook Data Tren Mingguan per Angkatan (sheet Data): pemeriksaan isi, angka per angkatan, Agu-Des."""

import io
from pathlib import Path

import pandas as pd
import pytest

from app import timeline

N = sorted({c for _, a, b in timeline.KOMPONEN for c in (a, b)})


def _baris(ke, angkatan, kurva, f, penanda=(None, None)):
    r = {"minggu_ke": ke, "tgl_senin": pd.Timestamp("2026-01-05") + pd.Timedelta(weeks=int(ke)), "label_minggu": f"W{ke}",
         "bimtek_mulai_minggu_ini": penanda[0], "intervensi_minggu_ini": penanda[1], "angkatan": angkatan, "kurva": kurva,
         "jml_sekolah_kurva": 10 * f}
    for _, a, b in timeline.KOMPONEN:
        r[a], r[b] = 1 * f, 4 * f
    return r


def _workbook(ubah=None) -> bytes:
    baris = []
    for ke in (29, 30, 31, 32):  # 29 = sebelum Agustus (dipotong), 32 = belum berjalan (n_* kosong)
        pn = {30: ("B1", None), 31: (None, "WA Blast; Survey Cepat")}.get(ke, (None, None))
        baris += [_baris(ke, "Angkatan 1", "Overall", 2, pn), _baris(ke, "Angkatan 1", timeline.DIUNDANG, 1, pn),
                  _baris(ke, "Angkatan 1", timeline.TIDAK, 1, pn),
                  # Angkatan 4 tidak ada yang diundang: hanya Overall & Tidak Diundang
                  _baris(ke, "Angkatan 4", "Overall", 3, pn), _baris(ke, "Angkatan 4", timeline.TIDAK, 3, pn)]
    df = pd.DataFrame(baris)
    df.loc[df.minggu_ke == 32, N] = None
    if ubah:
        ubah(df)
    out = io.BytesIO()
    with pd.ExcelWriter(out) as w:
        pd.DataFrame({"Panduan": ["Data ditarik 2 Desember 2026 langsung dari database"]}).to_excel(
            w, sheet_name="Panduan", index=False)
        df.to_excel(w, sheet_name="Data", index=False)
    return out.getvalue()


def test_baca_workbook():
    data = timeline.dari_xlsx(_workbook(), "uji.xlsx")
    assert [m["ke"] for m in data["minggu"]] == [30, 31, 32]
    assert data["minggu"][0]["senin"] == "2026-08-03"
    assert data["angkatan"] == ["Angkatan 1", "Angkatan 4"]
    # [pembilang, pembagi] per angkatan; minggu belum berjalan = [None, None]
    assert data["kurva"]["Overall"]["Angkatan 4"][0] == [[3, 12], [3, 12], [None, None]]
    assert set(data["kurva"][timeline.DIUNDANG]) == {"Angkatan 1"}
    assert len(data["komponen"]) == 13 and data["komponen"][0] == {"no": 1, "label": "Lap. Pendahuluan",
                                                                    "pembagi": "sekolah sudah PKS"}
    assert data["bimtek"] == [{"pin": "B1", "ke": 30}]
    assert [v["nama"] for v in data["intervensi"]] == ["WA Blast", "Survey Cepat"]
    assert data["ditarik"] == "2 Desember 2026"


def test_tolak_angka_tidak_cocok():
    def rusak(df):
        df.loc[(df.kurva == timeline.TIDAK) & (df.angkatan == "Angkatan 1"), "n_sudah_pks"] += 1

    with pytest.raises(ValueError, match="Overall"):
        timeline.dari_xlsx(_workbook(rusak))

    def lebih(df):  # pembilang > pembagi, tetapi Diundang + Tidak Diundang tetap = Overall
        a1 = (df.minggu_ke == 30) & (df.angkatan == "Angkatan 1")
        df.loc[a1 & (df.kurva == "Overall"), "n_lap50_kirim"] = 100
        df.loc[a1 & (df.kurva != "Overall"), "n_lap50_kirim"] = 50

    with pytest.raises(ValueError, match="n_lap50_kirim"):
        timeline.dari_xlsx(_workbook(lebih))


def test_tolak_bukan_workbook_timeline():
    out = io.BytesIO()
    pd.DataFrame({"a": [1]}).to_excel(out, index=False)
    with pytest.raises(ValueError, match="Sheet Data tidak ada"):
        timeline.dari_xlsx(out.getvalue())
    with pytest.raises(ValueError, match="Excel"):
        timeline.dari_xlsx(b"bukan excel")


ASLI = Path(__file__).resolve().parents[2] / "docs" / "data timeline" / "data timeline new dengan angkatan.xlsx"


@pytest.mark.skipif(not ASLI.exists(), reason="workbook asli tidak ikut repo")
def test_workbook_asli():
    data = timeline.dari_xlsx(ASLI.read_bytes())
    assert data["minggu"][0]["label"] == "Agu W1" and data["minggu"][-1]["label"] == "Des W4"
    assert len(data["kurva"]) == 7 and "Angkatan 4" in data["angkatan"]


class _SheetPalsu:
    """Tab Intervensi Timeline di memori: cukup untuk ceklis() (values_get/update/append, hapus baris)."""

    def __init__(self, baris):
        self.baris = [list(timeline.JUDUL_KEG)] + [list(r) for r in baris]

    def worksheets(self):
        return [type("W", (), {"title": timeline.TAB_KEG})()]

    def worksheet(self, _):
        return type("W", (), {"id": 1})()

    def values_get(self, rng):
        if rng.endswith("!E1:E"):  # kolom ID termasuk judul
            return {"values": [[r[4]] for r in self.baris]}
        if rng.endswith("!A2:A"):
            return {"values": [[r[0]] for r in self.baris[1:]]}
        return {"values": [list(r) for r in self.baris[1:]]}

    def values_update(self, rng, params, body):
        sel = rng.split("!")[1].split(":")[0]  # mis. C5
        no = int(sel[1:]) - 1
        for j, x in enumerate(body["values"][0]):
            self.baris[no][ord(sel[0]) - 65 + j] = x

    def values_append(self, rng, params, body):
        self.baris += [list(r) for r in body["values"]]

    def batch_update(self, body):
        for q in body["requests"]:
            del self.baris[q["deleteDimension"]["range"]["startIndex"]]


@pytest.fixture
def lembar(monkeypatch):
    def pasang(baris):
        ss = _SheetPalsu(baris)
        monkeypatch.setattr(timeline.lk_baru, "_ss", lambda: ss)
        return ss
    return pasang


def test_ceklis_tambah_dan_hapus_minggu(lembar):
    ss = lembar([["Sosialisasi", "Sosialisasi materi", "2026-11-02", "2026-11-22", "a"]])  # 3 minggu
    timeline.ceklis("Sosialisasi", "2026-11-09", False)  # minggu tengah -> pecah dua
    assert [r[2:4] for r in ss.baris[1:]] == [["2026-11-02", "2026-11-08"], ["2026-11-16", "2026-11-22"]]
    assert ss.baris[2][1] == "Sosialisasi materi"
    timeline.ceklis("Sosialisasi", "2026-11-16", False)  # seluruh baris di minggu itu -> dihapus
    assert [r[2:4] for r in ss.baris[1:]] == [["2026-11-02", "2026-11-08"]]
    timeline.ceklis("one on one", "2026-11-23", True)
    timeline.ceklis("One on One", "2026-11-23", True)  # minggu sudah tercakup -> tidak dobel
    assert [r[0] for r in ss.baris[1:]] == ["Sosialisasi", "one on one"]
    assert ss.baris[2][2:4] == ["2026-11-23", "2026-11-29"]
    with pytest.raises(ValueError):
        timeline.ceklis("X", "2026-11-24", True)  # bukan Senin


def test_ubah_nama_kegiatan(lembar):
    ss = lembar([["RTL", "RTL", "2026-11-16", "2026-11-22", "abc"]])
    timeline.ubah_nama("abc", "RTL sekolah prioritas")
    assert ss.baris[1][1] == "RTL sekolah prioritas"
    with pytest.raises(ValueError):
        timeline.ubah_nama("tidak-ada", "x")


def test_rentang_ganti_dan_hapus_baris(lembar):
    ss = lembar([["RTL", "RTL", "2026-11-16", "2026-11-22", "a"], ["WA Blast", "WA", "2026-11-02", "2026-11-08", "b"]])
    timeline.rentang("RTL", "2026-11-25", "2026-12-02")  # Rabu s.d. Rabu -> Senin 23 Nov s.d. Minggu 6 Des
    assert ss.baris[3][2:4] == ["2026-11-23", "2026-12-06"]
    timeline.ganti_baris("rtl", "Rencana Tindak Lanjut")
    assert [r[0] for r in ss.baris[1:]] == ["Rencana Tindak Lanjut", "WA Blast", "Rencana Tindak Lanjut"]
    timeline.hapus_baris("Rencana Tindak Lanjut")
    assert [r[0] for r in ss.baris[1:]] == ["WA Blast"]
    with pytest.raises(ValueError):
        timeline.rentang("RTL", "2026-12-02", "2026-11-25")  # selesai < mulai
