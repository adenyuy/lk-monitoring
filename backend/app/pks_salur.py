"""Tanggal PKS & salur per sekolah dari file export timeline ke tab WEEK LK (kolom disembunyikan).

Sumber terpisah dari cutoff (file timeline belum ditarik berkala), jadi diisi manual:
    python -m app.pks_salur "<file export timeline>" [week]
Kolom disisipkan tepat setelah Angkatan (Bimtek Pelaporan ikut bergeser) dan disembunyikan. Aplikasi mencari kolom lewat
judul, jadi sisipan tidak menggeser apa pun; kolom ini juga tidak dibaca/ditulis cutoff. Dijalankan ulang = timpa isinya.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

from . import cutoff_baru, lk_baru
from .lk_baru import BARIS_DATA
from .sheets import cache, col_letter

JUDUL = ("Tanggal PKS", "Tanggal Salur Tahap 1", "Tanggal Salur Tahap 2")
log = logging.getLogger(__name__)


def peta(data: bytes, nama: str) -> dict[str, list[str]]:
    """{npsn: [tgl PKS, salur 1, salur 2]} dari file export."""
    df = cutoff_baru.baca(data, nama)
    hilang = [j for j in JUDUL if j not in df.columns]
    if "NPSN" not in df.columns or hilang:
        raise ValueError(f"Kolom tidak ada di file: {', '.join(hilang or ['NPSN'])}")
    out = {}
    for r in df.to_dict("records"):
        if n := cutoff_baru.npsn(r.get("NPSN", "")):
            out[n] = [str(r.get(j, "") or "").strip() for j in JUDUL]
    return out


def susun(npsn_lk: list[Any], p: dict[str, list[str]]) -> list[list[str]]:
    """Satu baris per baris LK (urut seperti kolom NPSN); sekolah yang tidak ada di file dikosongkan."""
    return [p.get(cutoff_baru.npsn(n), ["", "", ""]) for n in npsn_lk]


def isi(data: bytes, nama: str, week: int | None = None) -> dict[str, Any]:
    p = peta(data, nama)
    week = week or lk_baru.week_aktif()
    tab = lk_baru.tab_week(week)
    ss = lk_baru._ss()
    w = ss.worksheet(tab)
    judul3 = [str(x).strip() for x in (w.row_values(3) or [])]
    sisip = JUDUL[0] not in judul3
    if sisip:
        j = lk_baru.tata(week, refresh=True).identitas["angkatan"] + 1
        ss.batch_update({"requests": [
            {"insertDimension": {"range": {"sheetId": w.id, "dimension": "COLUMNS", "startIndex": j,
                                           "endIndex": j + len(JUDUL)}, "inheritFromBefore": True}},
            {"updateDimensionProperties": {"range": {"sheetId": w.id, "dimension": "COLUMNS", "startIndex": j,
                                                     "endIndex": j + len(JUDUL)},
                                           "properties": {"hiddenByUser": True}, "fields": "hiddenByUser"}}]})
        ss.values_update(f"'{tab}'!{col_letter(j)}3", params={"valueInputOption": "RAW"}, body={"values": [list(JUDUL)]})
        cache.clear()
    else:
        j = judul3.index(JUDUL[0])
        if judul3[j:j + len(JUDUL)] != list(JUDUL):
            raise ValueError(f"Kolom {', '.join(JUDUL)} di {tab} tidak berurutan; rapikan dulu di sheet.")
    c_npsn = col_letter(lk_baru.tata(week, refresh=True).identitas["npsn"])
    npsn_lk = [r[0] if r else "" for r in ss.values_get(f"'{tab}'!{c_npsn}{BARIS_DATA}:{c_npsn}").get("values", [])]
    rows = susun(npsn_lk, p)
    a, b = col_letter(j), col_letter(j + len(JUDUL) - 1)
    for i in range(0, len(rows), 5000):
        ss.values_update(f"'{tab}'!{a}{BARIS_DATA + i}:{b}{BARIS_DATA + i + len(rows[i:i + 5000]) - 1}",
                         params={"valueInputOption": "RAW"}, body={"values": rows[i:i + 5000]})
    cocok = sum(1 for n in npsn_lk if cutoff_baru.npsn(n) in p)
    log.info("PKS/salur ditulis ke %s kolom %s:%s, %d/%d sekolah cocok", tab, a, b, cocok, len(rows))
    return {"tab": tab, "kolom": f"{a}:{b}", "sisip": sisip, "sekolah": len(rows), "cocok": cocok}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    f = Path(sys.argv[1])
    print(isi(f.read_bytes(), f.name, int(sys.argv[2]) if len(sys.argv) > 2 else None))
