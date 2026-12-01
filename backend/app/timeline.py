"""Timeline: tren mingguan per komponen dari workbook "Data Tren Mingguan per Komponen" (Query 1-4).

Workbook ditarik dari database aplikasi pusat (halaman Pemantauan Kinerja Konstruksi, Tab Pusat) dan sudah berisi angka
agregat per minggu x kurva (Overall, Diundang / Tidak Diundang Bimtek, Bimtek Pelaporan 1-4), penanda bimtek (Query 2),
intervensi lain (Query 3), dan laju sebelum/sesudah intervensi (Query 4). App tidak menghitung ulang; hanya memeriksa
isinya, memotong ke Agustus-Desember, lalu menyimpan hasilnya (JSON, tanpa data sekolah) ke tab tersembunyi "Timeline"
di LK supaya dashboard online dan laptop lain ikut membacanya.

Kegiatan intervensi lain (Sosialisasi, RTL, dst.) diinput dari halaman Timeline ke tab "Intervensi Timeline" di LK
(Intervensi | Kegiatan | Mulai | Selesai | ID) dan ditampilkan bersama intervensi dari workbook.
"""

import io
import re
import secrets
from datetime import date, datetime
from typing import Any

import pandas as pd

from . import lk_baru, rekap_bimtek
from .sheets import cache

TAB = "Timeline"
TAB_KEG = "Intervensi Timeline"
JUDUL_KEG = ["Intervensi", "Kegiatan", "Mulai", "Selesai", "ID"]
TANDA = "timeline_v2"
MULAI, AKHIR = 30, 51  # minggu_ke di workbook: Agu W1 (Senin 3 Agu 2026) s.d. Des W4 (Senin 28 Des); 0 = Senin 5 Jan

# (kolom persen, pembilang, pembagi), urut no_komponen 1-13 di Query 4
KOMPONEN = (
    ("pct_lap_pendahuluan", "n_pend_kirim", "n_sudah_pks"),
    ("pct_reviu_lap_pendahuluan", "n_pend_reviu", "n_sudah_pks"),
    ("pct_lap_mingguan_komplit", "n_mingguan_komplit", "n_mingguan_dinilai"),
    ("pct_reviu_lap_mingguan_komplit", "n_reviu_mingguan_komplit", "n_mingguan_dinilai"),
    ("pct_lap_bulanan_komplit", "n_bulanan_komplit", "n_bulanan_dinilai"),
    ("pct_reviu_lap_bulanan_komplit", "n_reviu_bulanan_komplit", "n_bulanan_dinilai"),
    ("pct_bulanan_lengkap_bku_bpp", "n_bku_bpp_komplit", "n_bulanan_dinilai"),
    ("pct_lap_50", "n_lap50_kirim", "n_sudah_salur"),
    ("pct_reviu_lap_50", "n_lap50_reviu", "n_sudah_salur"),
    ("pct_lap_100", "n_lap100_kirim", "n_sudah_salur"),
    ("pct_reviu_lap_100", "n_lap100_reviu", "n_sudah_salur"),
    ("pct_progres_fisik_50", "n_progres_50", "n_sudah_salur"),
    ("pct_progres_fisik_90", "n_progres_90", "n_sudah_salur"),
)
PEMBAGI = {
    "n_sudah_pks": "sekolah sudah PKS",
    "n_mingguan_dinilai": "sekolah dinilai (punya lap. mingguan lewat batas)",
    "n_bulanan_dinilai": "sekolah dinilai (punya lap. bulanan lewat batas)",
    "n_sudah_salur": "sekolah sudah salur tahap 1",
}
DIUNDANG, TIDAK = "Diundang Bimtek (semua tahap)", "Tidak Diundang Bimtek"


def _angka(v: Any) -> int | float | str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() else float(v)
    return str(v)


def _tgl(v: Any) -> str:
    return pd.Timestamp(v).date().isoformat()


def dari_xlsx(isi: bytes, nama: str = "") -> dict[str, Any]:
    """Periksa workbook lalu ubah ke data halaman Timeline. ValueError bila format/angkanya tidak sesuai."""
    try:
        d = pd.read_excel(io.BytesIO(isi), sheet_name=None)
    except Exception as e:  # noqa: BLE001 - file rusak / bukan Excel
        raise ValueError(f"File tidak bisa dibaca sebagai Excel: {e}") from e
    kurang = [f"Query {i}" for i in range(1, 5) if f"Query {i}" not in d]
    if kurang:
        raise ValueError(f"Sheet tidak ada: {', '.join(kurang)}. Pakai workbook Data Tren Mingguan per Komponen.")
    q1, q2, q3, q4 = (d[f"Query {i}"] for i in range(1, 5))
    kolom = {"minggu_ke", "tgl_senin", "label_minggu", "kurva", "jml_sekolah_kurva"} | {c for k in KOMPONEN for c in k}
    if hilang := sorted(kolom - set(q1.columns)):
        raise ValueError(f"Kolom Query 1 tidak ada: {', '.join(hilang)}")
    if {"Overall", DIUNDANG, TIDAK} - set(q1["kurva"]):
        raise ValueError("Query 1 harus berisi kurva Overall, Diundang Bimtek, dan Tidak Diundang Bimtek.")

    # Angka harus saling cocok: Diundang + Tidak Diundang = Overall, persen = pembilang / pembagi
    ok = q1.dropna(subset=["n_sudah_pks"]).set_index(["minggu_ke", "kurva"])
    n = [c for c in q1.columns if c.startswith("n_")]
    sisa = ok.xs(DIUNDANG, level=1)[n] + ok.xs(TIDAK, level=1)[n] - ok.xs("Overall", level=1)[n]
    if (sisa.abs().to_numpy() > 0).any():
        raise ValueError("Query 1: jumlah Diundang + Tidak Diundang tidak sama dengan Overall.")
    for p, a, b in KOMPONEN:
        if ((100 * ok[a] / ok[b].where(ok[b] > 0) - ok[p]).abs() > 0.051).any():
            raise ValueError(f"Query 1: {p} tidak sama dengan {a} / {b}.")

    q1 = q1[q1.minggu_ke.between(MULAI, AKHIR)].sort_values("minggu_ke")
    panduan = d.get("Panduan")
    teks = panduan.to_csv() if panduan is not None else ""
    ditarik = re.search(r"ditarik (\d{1,2} \w+ \d{4})", teks)
    return {
        "minggu": [{"ke": int(r.minggu_ke), "label": r.label_minggu, "senin": _tgl(r.tgl_senin)}
                   for r in q1.drop_duplicates("minggu_ke").itertuples()],
        "komponen": [{"no": int(r.no_komponen), "label": r.komponen, "pembagi": PEMBAGI[KOMPONEN[int(r.no_komponen) - 1][2]]}
                     for r in q4.drop_duplicates("no_komponen").sort_values("no_komponen").itertuples()],
        # per kurva: jumlah sekolah anggota + per komponen per minggu [persen, pembilang, pembagi]
        "kurva": {nm: {"jml": int(g.jml_sekolah_kurva.iloc[0]),
                       "k": [[[_angka(r[p]), _angka(r[a]), _angka(r[b])] for _, r in g.iterrows()] for p, a, b in KOMPONEN]}
                  for nm, g in q1.groupby("kurva", sort=False)},
        "bimtek": [{"pin": r.pin, "ke": int(r.minggu_ke), "mulai": _tgl(r.tgl_mulai), "selesai": _tgl(r.tgl_selesai),
                    "peserta": int(r.jml_sekolah_peserta_semua_angkatan)} for r in q2.itertuples()],
        "intervensi": [{"ke": int(r.minggu_ke), "nama": r.jenis_intervensi, "catatan": _angka(r.catatan)}
                       for r in q3.itertuples()],
        "dampak": [{k: _angka(v) for k, v in r.items()} for r in q4.to_dict("records")],
        "ditarik": ditarik.group(1) if ditarik else None,
        "file": nama,
        "dibuat": datetime.now().isoformat(timespec="seconds"),
    }


def baca() -> dict[str, Any] | None:
    """Timeline terakhir dari tab Timeline di LK (None bila belum pernah diunggah), ditambah kegiatan intervensi."""
    data = rekap_bimtek.baca_json(TAB, TANDA, "lk2_timeline")
    return {**data, "kegiatan": kegiatan()} if data else None


def unggah(isi: bytes, nama: str) -> dict[str, Any]:
    data = dari_xlsx(isi, nama)
    rekap_bimtek.simpan_json(TAB, TANDA, data)
    return {**data, "kegiatan": kegiatan()}


# ---------- kegiatan intervensi (tab Intervensi Timeline) ----------

def _tanggal(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        return None


def kegiatan() -> list[dict[str, str]]:
    """Semua kegiatan intervensi di tab Intervensi Timeline; baris tanpa tanggal sah dilewati. Di-cache 5 menit."""
    def load() -> list[dict[str, str]]:
        try:
            v = lk_baru._ss().values_get(f"'{TAB_KEG}'!A2:E").get("values", [])
        except Exception:  # noqa: BLE001 - tab belum ada / gagal dibaca: timeline tetap tampil tanpa kegiatan
            return []
        out = []
        for r in v:
            r = [str(x).strip() for x in r] + [""] * (5 - len(r))
            a, b = _tanggal(r[2]), _tanggal(r[3]) or _tanggal(r[2])
            if r[0] and a and b:
                out.append({"intervensi": r[0], "kegiatan": r[1] or r[0], "mulai": a.isoformat(),
                            "selesai": max(a, b).isoformat(), "id": r[4]})
        return out

    return cache.get("lk2_kegiatan", 300, load)


def tambah_kegiatan(intervensi: str, nama: str, mulai: str, selesai: str) -> dict[str, str]:
    a, b = _tanggal(mulai), _tanggal(selesai or mulai)
    if not intervensi.strip() or not a or not b:
        raise ValueError("Intervensi dan tanggal mulai wajib diisi (format YYYY-MM-DD).")
    if b < a:
        raise ValueError("Tanggal selesai tidak boleh sebelum tanggal mulai.")
    ss = lk_baru._ss()
    if TAB_KEG not in [w.title for w in ss.worksheets()]:
        ss.add_worksheet(TAB_KEG, rows=200, cols=len(JUDUL_KEG))
        ss.values_update(f"'{TAB_KEG}'!A1", params={"valueInputOption": "RAW"}, body={"values": [JUDUL_KEG]})
    baris = [intervensi.strip(), nama.strip() or intervensi.strip(), a.isoformat(), b.isoformat(), secrets.token_hex(4)]
    ss.values_append(f"'{TAB_KEG}'!A1", params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
                     body={"values": [baris]})
    cache.drop("lk2_kegiatan")
    return dict(zip(("intervensi", "kegiatan", "mulai", "selesai", "id"), baris))


def hapus_kegiatan(id_: str) -> None:
    ss = lk_baru._ss()
    v = ss.values_get(f"'{TAB_KEG}'!E1:E").get("values", [])
    i = next((i for i, r in enumerate(v) if i > 0 and r and r[0] == id_), None)
    if i is None:
        raise ValueError("Kegiatan tidak ditemukan (mungkin sudah dihapus).")
    ss.batch_update({"requests": [{"deleteDimension": {"range": {
        "sheetId": ss.worksheet(TAB_KEG).id, "dimension": "ROWS", "startIndex": i, "endIndex": i + 1}}}]})
    cache.drop("lk2_kegiatan")
