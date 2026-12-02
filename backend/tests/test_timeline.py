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


def test_tambah_kegiatan_validasi():
    with pytest.raises(ValueError):
        timeline.tambah_kegiatan("Survey Cepat", "", "14/11/2026", "")  # bukan YYYY-MM-DD
    with pytest.raises(ValueError):
        timeline.tambah_kegiatan("Survey Cepat", "", "2026-11-16", "2026-11-14")  # selesai < mulai
