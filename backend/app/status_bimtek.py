"""Status peserta Bimtek Pelaporan hari ini, per sekolah, dari LK (tanpa data sebelum/sesudah bimtek).

Satu sekolah = satu cluster: masalah PERTAMA menurut URUTAN di bawah (keputusan user 2026-12-04, fokus bimtek = Lap. 50%).
Peserta = kolom Bimtek Pelaporan di LK (undangan); kelompok yang belum dimulai (mis. B5 belum dijadwalkan) tidak ikut.
"""

from typing import Any

from . import bimtek_lap, lk_baru, rekap_bimtek, schedule, todo

# (kode komponen, label cluster); urutan = prioritas cluster
URUTAN = [
    ("lp", "Belum submit Lap. Pendahuluan"),
    ("lp_rev", "Lap. Pendahuluan belum direviu fasil"),
    ("progres", "Progres fisik < 50%"),
    ("l50", "Belum submit Lap. 50%"),
    ("l50_rev", "Lap. 50% belum direviu fasil"),
    ("mg", "Lap. Mingguan < 50%"),
    ("bl", "Lap. Bulanan < 50%"),
]
SESUAI = "sesuai"


def masalah(kode: str, st: todo.Status, l50_sudah: bool = False) -> bool | None:
    """True = bermasalah, False = aman, None = belum due / belum ada laporan / tanpa data."""
    if st.status not in ("selesai", "belum"):
        return None
    if kode == "progres":
        return st.persen is not None and st.persen < 50
    if kode in ("mg", "bl"):
        # mingguan/bulanan rendah tidak dipersoalkan bila Lap. 50% sudah disubmit (fokus bimtek = Lap. 50%)
        a, b = st.rasio or (0, 0)
        return not l50_sudah and bool(b) and a / b < 0.5
    return st.status == "belum"


def hitung() -> dict[str, Any]:
    semua = lk_baru.tanpa_mundur(lk_baru.baca_semua())
    mulai = rekap_bimtek.tag_dimulai(schedule.now().date())  # None = jadwal tak terbaca: tampilkan semua kelompok
    peserta = [s for s in semua if s.bimtek and (mulai is None or s.bimtek.casefold() in mulai)]
    baris = []
    for s in peserta:
        st = todo.semua_status(s)
        m = {k: masalah(k, st[k], st["l50"].status == "selesai") for k, _ in URUTAN}
        baris.append({
            "npsn": s.npsn, "nama": s.nama, "bimtek": s.bimtek, "angkatan": s.angkatan, "fasil": s.fasil,
            "cluster": next((k for k, _ in URUTAN if m[k]), SESUAI),
            "k": {k: [st[k].tampil, m[k]] for k, _ in URUTAN},
            "tunggu": {k: s.tunggu[k] for k in ("lp_rev", "l50_rev") if k in s.tunggu and m[k]},
        })
    return {
        "cluster": [{"kode": k, "label": lb} for k, lb in URUTAN] + [{"kode": SESUAI, "label": "Sesuai timeline"}],
        "komponen": [{"kode": k, "label": lk_baru.KOMP[k].label} for k, _ in URUTAN],
        "pilihan_bimtek": bimtek_lap.pilihan(peserta),
        "sekolah": baris,
        "dibuat": schedule.now().strftime("%d/%m %H.%M"),
    }
