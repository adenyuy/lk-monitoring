"""Timeline dari workbook Data Tren Mingguan per Komponen: pemeriksaan isi dan potongan Agustus-Desember."""

import io
from pathlib import Path

import pandas as pd
import pytest

from app import timeline

KURVA = ("Overall", timeline.DIUNDANG, timeline.TIDAK)


def _workbook(ubah=None) -> bytes:
    baris = []
    for ke in (29, 30, 31):  # 29 = sebelum Agustus, dipotong
        for k, f in zip(KURVA, (2, 1, 1)):  # Diundang + Tidak Diundang = Overall
            r = {"minggu_ke": ke, "tgl_senin": pd.Timestamp("2026-01-05") + pd.Timedelta(weeks=ke),
                 "label_minggu": f"W{ke}", "kurva": k, "jml_sekolah_kurva": 10 * f}
            for p, a, b in timeline.KOMPONEN:
                r[a], r[b] = 1 * f, 4 * f
                r[p] = 25.0
            baris.append(r)
    q1 = pd.DataFrame(baris)
    if ubah:
        ubah(q1)
    q2 = pd.DataFrame([{"pin": "B1", "kurva": "Bimtek Pelaporan 1", "tgl_mulai": pd.Timestamp("2026-08-04"),
                        "tgl_selesai": pd.Timestamp("2026-08-07"), "minggu_ke": 30, "jml_sekolah_peserta_semua_angkatan": 5}])
    q3 = pd.DataFrame([{"minggu_ke": 31, "tgl_senin": pd.Timestamp("2026-08-10"), "jenis_intervensi": "WA Blast",
                        "catatan": None, "diinput_oleh": "x", "updated_at": pd.Timestamp("2026-12-01")}])
    q4 = pd.DataFrame([{"pin": "B1", "no_komponen": i + 1, "komponen": f"K{i + 1}", "dampak_poin_per_minggu": 1.5}
                       for i in range(len(timeline.KOMPONEN))])
    out = io.BytesIO()
    with pd.ExcelWriter(out) as w:
        pd.DataFrame({"Panduan": ["Data ditarik 1 Desember 2026 langsung dari database"]}).to_excel(w, sheet_name="Panduan", index=False)
        for i, q in enumerate((q1, q2, q3, q4), 1):
            q.to_excel(w, sheet_name=f"Query {i}", index=False)
    return out.getvalue()


def test_baca_workbook():
    data = timeline.dari_xlsx(_workbook(), "uji.xlsx")
    assert [m["ke"] for m in data["minggu"]] == [30, 31]
    assert data["minggu"][0]["senin"] == "2026-08-03"
    assert data["kurva"]["Overall"]["k"][0][0] == [25, 2, 8]
    assert data["kurva"][timeline.TIDAK]["jml"] == 10
    assert len(data["komponen"]) == 13 and data["komponen"][0]["pembagi"] == "sekolah sudah PKS"
    assert data["bimtek"][0] == {"pin": "B1", "ke": 30, "mulai": "2026-08-04", "selesai": "2026-08-07", "peserta": 5}
    assert data["intervensi"] == [{"ke": 31, "nama": "WA Blast", "catatan": None}]
    assert data["ditarik"] == "1 Desember 2026"


def test_tolak_angka_tidak_cocok():
    def rusak(q1):
        q1.loc[q1.kurva == timeline.TIDAK, "n_sudah_pks"] += 1

    with pytest.raises(ValueError, match="Overall"):
        timeline.dari_xlsx(_workbook(rusak))

    def persen_salah(q1):
        q1.loc[0, "pct_lap_50"] = 30.0

    with pytest.raises(ValueError, match="pct_lap_50"):
        timeline.dari_xlsx(_workbook(persen_salah))


def test_tolak_bukan_workbook_timeline():
    out = io.BytesIO()
    pd.DataFrame({"a": [1]}).to_excel(out, index=False)
    with pytest.raises(ValueError, match="Sheet tidak ada"):
        timeline.dari_xlsx(out.getvalue())
    with pytest.raises(ValueError, match="Excel"):
        timeline.dari_xlsx(b"bukan excel")


ASLI = Path(__file__).resolve().parents[2] / "docs" / "data timeline" / "DATA TIMELINE NEW.xlsx"


@pytest.mark.skipif(not ASLI.exists(), reason="workbook asli tidak ikut repo")
def test_workbook_asli():
    data = timeline.dari_xlsx(ASLI.read_bytes())
    assert data["minggu"][0]["label"] == "Agu W1" and data["minggu"][-1]["label"] == "Des W4"
    assert len(data["kurva"]) == 7 and len(data["dampak"]) == 91


def test_tambah_kegiatan_validasi():
    with pytest.raises(ValueError):
        timeline.tambah_kegiatan("Survey Cepat", "", "14/11/2026", "")  # bukan YYYY-MM-DD
    with pytest.raises(ValueError):
        timeline.tambah_kegiatan("Survey Cepat", "", "2026-11-16", "2026-11-14")  # selesai < mulai
