"""Timeline: tren mingguan per komponen dari workbook "Data Tren Mingguan per Angkatan" (sheet Data).

Workbook ditarik dari database aplikasi pusat (halaman Pemantauan Kinerja Konstruksi, Tab Pusat). Sheet Data: satu baris =
minggu x kurva (Overall, Diundang / Tidak Diundang Bimtek, Bimtek Pelaporan 1-4) x angkatan; semua kolom n_* = JUMLAH
sekolah (tanpa persen), plus penanda bimtek/intervensi per minggu. App hanya memeriksa isinya, memotong ke Agustus-Desember,
lalu menyimpan angka per angkatan (JSON, tanpa data sekolah) ke tab tersembunyi "Timeline" di LK supaya dashboard online dan
laptop lain ikut membacanya. Persen dan laju sebelum/sesudah intervensi dihitung di halaman dari angkatan yang dipilih
(pembilang dan pembagi dijumlah dulu, baru dibagi).

Kegiatan intervensi lain (Sosialisasi, RTL, dst.) diinput dari halaman Timeline ke tab "Intervensi Timeline" di LK
(Intervensi | Kegiatan | Mulai | Selesai | ID) dan ditampilkan bersama intervensi dari workbook.
"""

import io
import re
import secrets
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from . import lk_baru, rekap_bimtek
from .sheets import cache

TAB = "Timeline"
TAB_KEG = "Intervensi Timeline"
JUDUL_KEG = ["Intervensi", "Kegiatan", "Mulai", "Selesai", "ID"]
TANDA = "timeline_v3"  # v3 = angka per angkatan dari sheet Data
MULAI, AKHIR = 30, 51  # minggu_ke di workbook: Agu W1 (Senin 3 Agu 2026) s.d. Des W4 (Senin 28 Des); 0 = Senin 5 Jan

# (label seperti di dashboard, pembilang, pembagi)
KOMPONEN = (
    ("Lap. Pendahuluan", "n_pend_kirim", "n_sudah_pks"),
    ("Reviu Lap. Pendahuluan", "n_pend_reviu", "n_sudah_pks"),
    ("Lap. Mingguan (komplit)", "n_mingguan_komplit", "n_mingguan_dinilai"),
    ("Reviu Lap. Mingguan (komplit)", "n_reviu_mingguan_komplit", "n_mingguan_dinilai"),
    ("Lap. Bulanan (komplit)", "n_bulanan_komplit", "n_bulanan_dinilai"),
    ("Reviu Lap. Bulanan (komplit)", "n_reviu_bulanan_komplit", "n_bulanan_dinilai"),
    ("Bulanan Lengkap BKU & BPP (komplit)", "n_bku_bpp_komplit", "n_bulanan_dinilai"),
    ("Lap. 50%", "n_lap50_kirim", "n_sudah_salur"),
    ("Reviu Lap. 50%", "n_lap50_reviu", "n_sudah_salur"),
    ("Lap. 100%", "n_lap100_kirim", "n_sudah_salur"),
    ("Reviu Lap. 100%", "n_lap100_reviu", "n_sudah_salur"),
    ("Progres Fisik >= 50%", "n_progres_50", "n_sudah_salur"),
    ("Progres Fisik >= 90%", "n_progres_90", "n_sudah_salur"),
)
PEMBAGI = {
    "n_sudah_pks": "sekolah sudah PKS",
    "n_mingguan_dinilai": "sekolah dinilai (punya lap. mingguan lewat batas)",
    "n_bulanan_dinilai": "sekolah dinilai (punya lap. bulanan lewat batas)",
    "n_sudah_salur": "sekolah sudah salur tahap 1",
}
DIUNDANG, TIDAK = "Diundang Bimtek (semua tahap)", "Tidak Diundang Bimtek"
WAJIB = {"minggu_ke", "tgl_senin", "label_minggu", "bimtek_mulai_minggu_ini", "intervensi_minggu_ini", "angkatan",
         "kurva"} | {c for _, a, b in KOMPONEN for c in (a, b)}


def _angka(v: Any) -> int | None:
    return None if v is None or pd.isna(v) else int(v)


def _tgl(v: Any) -> str:
    return pd.Timestamp(v).date().isoformat()


def _penanda(v: Any) -> list[str]:
    """Isi kolom penanda per minggu ("B1", "WA Blast; Survey Cepat") jadi daftar nama."""
    return [] if v is None or pd.isna(v) else [x.strip() for x in re.split(r"[;,]", str(v)) if x.strip()]


def dari_xlsx(isi: bytes, nama: str = "") -> dict[str, Any]:
    """Periksa workbook lalu ubah ke data halaman Timeline. ValueError bila format/angkanya tidak sesuai."""
    try:
        d = pd.read_excel(io.BytesIO(isi), sheet_name=None)
    except Exception as e:  # noqa: BLE001 - file rusak / bukan Excel
        raise ValueError(f"File tidak bisa dibaca sebagai Excel: {e}") from e
    if "Data" not in d:
        raise ValueError("Sheet Data tidak ada. Pakai workbook Data Tren Mingguan per Angkatan.")
    df = d["Data"]
    if hilang := sorted(WAJIB - set(df.columns)):
        raise ValueError(f"Kolom sheet Data tidak ada: {', '.join(hilang)}")
    if {"Overall", TIDAK} - set(df["kurva"]):
        raise ValueError("Sheet Data harus berisi kurva Overall dan Tidak Diundang Bimtek.")
    df = df.assign(angkatan=df["angkatan"].astype(str).str.strip())

    # Diundang + Tidak Diundang = Overall per minggu x angkatan (angkatan tanpa sekolah diundang tidak punya baris Diundang)
    n = [c for c in df.columns if c.startswith("n_")]
    terisi = df.dropna(subset=["n_sudah_pks"])
    jml = terisi.groupby(["kurva", "minggu_ke", "angkatan"])[n].sum()
    semua = jml.loc["Overall"]
    def kurva_(k: str) -> pd.DataFrame:
        return jml.loc[k].reindex(semua.index, fill_value=0) if k in jml.index.get_level_values(0) else semua * 0
    if ((kurva_(DIUNDANG) + kurva_(TIDAK) - semua).abs().to_numpy() > 0).any():
        raise ValueError("Sheet Data: jumlah Diundang + Tidak Diundang tidak sama dengan Overall.")
    for _, a, b in KOMPONEN:
        if (terisi[a] > terisi[b]).any():
            raise ValueError(f"Sheet Data: {a} lebih besar dari pembaginya {b}.")

    df = df[df.minggu_ke.between(MULAI, AKHIR)].sort_values("minggu_ke")
    minggu = df.drop_duplicates("minggu_ke")
    ke = [int(x) for x in minggu.minggu_ke]
    kosong = {int(x) for x in df[df.n_sudah_pks.isna()].minggu_ke}  # minggu belum berjalan
    # per kurva per angkatan: per komponen per minggu [pembilang, pembagi]; minggu belum berjalan = [null, null]
    kurva: dict[str, dict[str, list[list[list[int | None]]]]] = {}
    for (nm, ang), g in df.groupby(["kurva", "angkatan"], sort=False):
        per = g.set_index("minggu_ke")
        kurva.setdefault(nm, {})[ang] = [
            [[None, None] if w in kosong else [_angka(per[a].get(w, 0)), _angka(per[b].get(w, 0))] for w in ke]
            for _, a, b in KOMPONEN]

    panduan = d.get("Panduan")
    teks = panduan.to_csv() if panduan is not None else ""
    ditarik = re.search(r"ditarik (\d{1,2} \w+ \d{4})", teks)
    return {
        "minggu": [{"ke": int(r.minggu_ke), "label": r.label_minggu, "senin": _tgl(r.tgl_senin)} for r in minggu.itertuples()],
        "komponen": [{"no": i + 1, "label": lbl, "pembagi": PEMBAGI[b]} for i, (lbl, _, b) in enumerate(KOMPONEN)],
        "angkatan": sorted(df["angkatan"].unique()),
        "kurva": kurva,
        "bimtek": [{"pin": p, "ke": int(r.minggu_ke)} for r in minggu.itertuples() for p in _penanda(r.bimtek_mulai_minggu_ini)],
        "intervensi": [{"ke": int(r.minggu_ke), "nama": v, "catatan": None}
                       for r in minggu.itertuples() for v in _penanda(r.intervensi_minggu_ini)],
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


def _tab_keg():
    ss = lk_baru._ss()
    if TAB_KEG not in [w.title for w in ss.worksheets()]:
        ss.add_worksheet(TAB_KEG, rows=200, cols=len(JUDUL_KEG))
        ss.values_update(f"'{TAB_KEG}'!A1", params={"valueInputOption": "RAW"}, body={"values": [JUDUL_KEG]})
    return ss


def _tambah_baris(ss, baris: list[list[str]]) -> None:
    ss.values_append(f"'{TAB_KEG}'!A1", params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
                     body={"values": baris})


def ceklis(intervensi: str, senin: str, centang: bool, nama: str = "") -> None:
    """Centang / hapus centang satu minggu (Senin-Minggu) pada baris intervensi di tab Intervensi Timeline.

    Centang = tambah satu baris kegiatan selebar minggu itu (dilewati bila minggu itu sudah tercakup). Hapus centang =
    keluarkan minggu itu dari setiap kegiatan baris itu: kegiatan yang seluruhnya di minggu itu dihapus, yang lebih
    panjang dipotong atau dipecah dua (sisa sebelum dan sesudah minggu itu tetap)."""
    intervensi = intervensi.strip()
    a = _tanggal(senin)
    if not intervensi or not a or a.weekday() != 0:
        raise ValueError("Baris intervensi dan tanggal Senin (YYYY-MM-DD) wajib diisi.")
    b = a + timedelta(days=6)
    ss = _tab_keg()
    v = ss.values_get(f"'{TAB_KEG}'!A2:E").get("values", [])
    kena = []  # (nomor baris sheet, isi, mulai, selesai) untuk baris intervensi ini yang menyentuh minggu ini
    for i, r in enumerate(v):
        r = [str(x).strip() for x in r] + [""] * (5 - len(r))
        m, z = _tanggal(r[2]), _tanggal(r[3]) or _tanggal(r[2])
        if r[0].lower() == intervensi.lower() and m and z and m <= b and z >= a:
            kena.append((i + 2, r, m, max(m, z)))
    if centang:
        if not kena:
            _tambah_baris(ss, [[intervensi, nama.strip() or intervensi, a.isoformat(), b.isoformat(), secrets.token_hex(4)]])
    else:
        hapus, baru = [], []
        for no, r, m, z in kena:
            sisa = [(m, a - timedelta(days=1))] if m < a else []
            sisa += [(b + timedelta(days=1), z)] if z > b else []
            if not sisa:
                hapus.append(no)
                continue
            ss.values_update(f"'{TAB_KEG}'!C{no}:D{no}", params={"valueInputOption": "RAW"},
                             body={"values": [[sisa[0][0].isoformat(), sisa[0][1].isoformat()]]})
            baru += [[r[0], r[1] or r[0], x.isoformat(), y.isoformat(), secrets.token_hex(4)] for x, y in sisa[1:]]
        if baru:
            _tambah_baris(ss, baru)
        if hapus:  # dari bawah ke atas supaya nomor baris belum bergeser
            sid = ss.worksheet(TAB_KEG).id
            ss.batch_update({"requests": [{"deleteDimension": {"range": {
                "sheetId": sid, "dimension": "ROWS", "startIndex": no - 1, "endIndex": no}}} for no in sorted(hapus, reverse=True)]})
    cache.drop("lk2_kegiatan")


def ubah_nama(id_: str, nama: str) -> None:
    """Ganti nama/catatan kegiatan (kolom Kegiatan) berdasarkan ID."""
    if not nama.strip():
        raise ValueError("Nama kegiatan tidak boleh kosong.")
    ss = _tab_keg()
    v = ss.values_get(f"'{TAB_KEG}'!E1:E").get("values", [])
    i = next((i for i, r in enumerate(v) if i > 0 and r and r[0] == id_), None)
    if i is None:
        raise ValueError("Kegiatan tidak ditemukan (mungkin sudah dihapus).")
    ss.values_update(f"'{TAB_KEG}'!B{i + 1}", params={"valueInputOption": "RAW"}, body={"values": [[nama.strip()]]})
    cache.drop("lk2_kegiatan")


def _baris_intervensi(ss, intervensi: str) -> list[int]:
    """Nomor baris sheet (mulai 2) milik baris intervensi ini (nama tanpa beda huruf besar/kecil)."""
    v = ss.values_get(f"'{TAB_KEG}'!A2:A").get("values", [])
    return [i + 2 for i, r in enumerate(v) if r and str(r[0]).strip().lower() == intervensi.strip().lower()]


def rentang(intervensi: str, mulai: str, selesai: str, nama: str = "") -> None:
    """Centang semua minggu dalam rentang tanggal: satu kegiatan mulai-selesai (diperlebar ke Senin-Minggu)."""
    a, b = _tanggal(mulai), _tanggal(selesai or mulai)
    if not intervensi.strip() or not a or not b:
        raise ValueError("Baris intervensi dan tanggal mulai wajib diisi (format YYYY-MM-DD).")
    if b < a:
        raise ValueError("Tanggal selesai tidak boleh sebelum tanggal mulai.")
    a, b = a - timedelta(days=a.weekday()), b + timedelta(days=6 - b.weekday())
    _tambah_baris(_tab_keg(), [[intervensi.strip(), nama.strip() or intervensi.strip(), a.isoformat(), b.isoformat(),
                                secrets.token_hex(4)]])
    cache.drop("lk2_kegiatan")


def ganti_baris(intervensi: str, baru: str) -> None:
    """Ganti nama baris intervensi di semua kegiatannya (kolom Intervensi)."""
    if not baru.strip():
        raise ValueError("Nama baris baru tidak boleh kosong.")
    ss = _tab_keg()
    for no in _baris_intervensi(ss, intervensi):
        ss.values_update(f"'{TAB_KEG}'!A{no}", params={"valueInputOption": "RAW"}, body={"values": [[baru.strip()]]})
    cache.drop("lk2_kegiatan")


def hapus_baris(intervensi: str) -> None:
    """Hapus semua kegiatan baris intervensi ini dari tab Intervensi Timeline."""
    ss = _tab_keg()
    nomor = _baris_intervensi(ss, intervensi)
    if nomor:  # dari bawah ke atas supaya nomor baris belum bergeser
        sid = ss.worksheet(TAB_KEG).id
        ss.batch_update({"requests": [{"deleteDimension": {"range": {
            "sheetId": sid, "dimension": "ROWS", "startIndex": no - 1, "endIndex": no}}} for no in sorted(nomor, reverse=True)]})
    cache.drop("lk2_kegiatan")
