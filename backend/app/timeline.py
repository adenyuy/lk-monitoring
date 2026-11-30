"""Timeline mingguan Sep–Nov 2026: berapa sekolah yang sudah kirim/direviu tiap komponen LK sampai akhir tiap minggu.

Sumber: file export per sekolah di folder data bimtek (2-terbaru dan 3-harian; tiap cutoff otomatis menambah arsip).
Export hanya menyimpan tanggal kiriman/reviu TERAKHIR, jadi per sekolah dipakai tanggal paling awal dari semua export
(kirim ulang setelah revisi tidak menggeser sekolah ke minggu yang lebih baru). Mingguan, Bulanan, BKU, BPP, dan
progres tidak punya riwayat tanggal di export, jadi tidak ikut.

Minggu = Senin–Minggu, W1 tiap bulan = Senin pertama bulan itu: 7 Sep, 5 Okt, 2 Nov (tepat 12 minggu berurutan).
Hanya angkatan 1-3. Pembagi dinamis sampai akhir minggu itu: Lap. Pendahuluan dibagi sekolah yang sudah PKS (boleh
disusun sebelum salur), komponen lain dibagi sekolah yang sudah salur tahap 1 (PEMBAGI).
Tiap komponen punya 3 seri: semua sekolah, peserta Bimtek Pelaporan yang sudah dijadwalkan (semua atau satu kelompok),
dan yang tidak diundang bimtek terjadwal.

Hasilnya (hanya angka, tanpa data sekolah) juga ditulis ke tab tersembunyi "Timeline" di LK supaya dashboard online
dan laptop tanpa folder data bimtek ikut membacanya.

Kegiatan intervensi selain Bimtek (Survei Cepat, Weekly Meeting, dst.) diinput dari halaman Timeline dan disimpan di tab
"Intervensi Timeline" di LK (satu baris = satu kegiatan: Intervensi | Kegiatan | Mulai | Selesai | ID), jadi bisa juga
diubah langsung di sheet.
"""

import logging
import secrets
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from . import cutoff_baru, lk_baru, rekap_bimtek
from .sheets import cache

MULAI = datetime(2026, 9, 7)  # Senin pertama September 2026
BULAN = ("Sep", "Okt", "Nov")
BASIS = {"pks": "Tanggal PKS", "salur1": "Tanggal Salur Tahap 1"}
# (kode komponen LK, label, kolom tanggal di export)
KOMPONEN = (
    ("lp", "Lap. Pendahuluan", "Pendahuluan - Tgl Kirim"),
    ("lp_rev", "Reviu Lap. Pendahuluan", "Pendahuluan - Tgl Reviu"),
    ("l50", "Lap. 50%", "Tgl Kirim 50%"),
    ("l50_rev", "Reviu Lap. 50%", "Tgl Reviu Fasil 50%"),
    ("l100", "Lap. 100%", "Tgl Kirim 100%"),
    ("l100_rev", "Reviu Lap. 100%", "Tgl Reviu Fasil 100%"),
)

TAB = "Timeline"
TAB_KEG = "Intervensi Timeline"
JUDUL_KEG = ["Intervensi", "Kegiatan", "Mulai", "Selesai", "ID"]
TANDA = "timeline_v1"
log = logging.getLogger(__name__)
_cache: dict[str, Any] = {}


def _file() -> list[Path]:
    d = rekap_bimtek.folder()
    out = [f for sub in ("2-terbaru", rekap_bimtek.HARIAN) if (d / sub).is_dir() for f in (d / sub).iterdir()
           if "export" in f.name.lower() and f.suffix.lower() in (".csv", ".xlsx", ".xls")]
    return sorted(out, key=lambda f: rekap_bimtek.waktu_nama(f.name) or datetime.fromtimestamp(f.stat().st_mtime))


def baca() -> dict[str, Any] | None:
    """Hasil terakhir dari tab Timeline di LK (dipakai dashboard online), ditambah kegiatan intervensi."""
    data = rekap_bimtek.baca_json(TAB, TANDA, "lk2_timeline")
    return {**data, "kegiatan": kegiatan()} if data else None


def hitung() -> dict[str, Any]:
    """Hitung dari file export di laptop ini; tanpa file export, pakai hasil terakhir di LK."""
    if not _file():
        data = baca()
        if data:
            return data
        raise ValueError(f"Belum ada file export di {rekap_bimtek.folder()} (2-terbaru / 3-harian), "
                         "dan belum ada hasil Timeline di LK.")
    data = _hitung_export()
    data = {**data, "intervensi": {"bimtek": _bimtek(data["minggu"])}}
    isi = repr({k: v for k, v in data.items() if k != "dibuat"})
    if _cache.get("tersimpan") != isi:
        _cache["tersimpan"] = isi
        threading.Thread(target=_simpan, args=(data,), daemon=True).start()
    return {**data, "kegiatan": kegiatan()}


def _simpan(data: dict[str, Any]) -> None:
    try:
        rekap_bimtek.simpan_json(TAB, TANDA, data)
    except Exception:  # noqa: BLE001 - halaman lokal tetap jalan walau LK gagal ditulis
        _cache.pop("tersimpan", None)
        log.warning("Timeline gagal ditulis ke LK", exc_info=True)


def _bimtek(minggu: list[dict[str, str]]) -> list[list[dict[str, str]]]:
    """Per minggu: kelompok Bimtek Pelaporan yang berlangsung (jadwal di 0-referensi/jadwal_bimtek.csv)."""
    try:
        jadwal = rekap_bimtek.baca_jadwal(rekap_bimtek.folder())
    except rekap_bimtek.RekapError:
        return [[] for _ in minggu]
    return [[{"kode": j.kode, "nama": j.tag, "mulai": j.mulai.isoformat(), "selesai": j.selesai.isoformat()}
             for j in jadwal if j.mulai.isoformat() <= m["selesai"] and j.selesai.isoformat() >= m["mulai"]]
            for m in minggu]


# Kunci seri: "<angkatan>|<kelompok>", kosong = semua. Kelompok: "undang" = peserta Bimtek Pelaporan yang sudah
# dijadwalkan (B1, B2, ...; yang belum dijadwalkan seperti Lap 5 belum dihitung), kode kelompok (mis. "B2") = peserta
# kelompok itu, "tidak" = tidak diundang bimtek yang sudah dijadwalkan.
KUNCI_SEMUA = "|"
ANGKATAN = ("1", "2", "3")  # timeline khusus angkatan 1-3; angkatan lain tidak dihitung sama sekali
PEMBAGI = {kode: "pks" if kode == "lp" else "salur1" for kode, _, _ in KOMPONEN}  # Lap. Pendahuluan boleh sebelum salur


def _peserta() -> dict[str, str]:
    """{npsn: kode kelompok bimtek} hanya kelompok yang sudah dijadwalkan (jadwal_bimtek.csv bertanggal)."""
    try:
        d = rekap_bimtek.folder()
        return rekap_bimtek.baca_peserta(d, rekap_bimtek.baca_jadwal(d))[0]
    except rekap_bimtek.RekapError:
        return {}


def _jadwal() -> list[dict[str, str]]:
    """Kelompok bimtek yang sudah dijadwalkan (pilihan filter)."""
    try:
        return [{"kode": j.kode, "tag": j.tag} for j in rekap_bimtek.baca_jadwal(rekap_bimtek.folder())]
    except rekap_bimtek.RekapError:
        return []


def _minggu_ke(t: datetime) -> int:
    """Indeks minggu (0 = minggu pertama) tempat tanggal t mulai terhitung kumulatif."""
    return max(0, (t - MULAI).days // 7)


def _seri(basis: dict[str, dict[str, datetime]], tgl: dict[str, dict[str, datetime]], angkatan: dict[str, str],
          peserta: dict[str, str], n_minggu: int) -> dict[str, dict[str, Any]]:
    """Seri kumulatif per kombinasi (semua / angkatannya) x (semua / kelompok-kelompoknya). Peserta masuk "undang" dan
    kode kelompoknya, bukan peserta masuk "tidak". Dihitung lewat histogram minggu. Sekolah di luar ANGKATAN dilewati."""
    def kosong() -> dict[str, Any]:
        return {"basis": {k: [0] * n_minggu for k in BASIS},
                "komponen": {kode: {k: [0] * n_minggu for k in BASIS} for kode, _, _ in KOMPONEN}}

    hist: dict[str, dict[str, Any]] = {}
    for n in set().union(*basis.values()):
        a = angkatan.get(n, "")
        if a not in ANGKATAN:
            continue
        kel = ("", "undang", peserta[n]) if n in peserta else ("", "tidak")
        kunci = {f"{x}|{g}" for x in ("", a) for g in kel}
        tujuan = [hist.setdefault(k, kosong()) for k in kunci]
        for k in BASIS:
            if n not in basis[k]:
                continue
            wb = _minggu_ke(basis[k][n])
            for h in tujuan:
                if wb < n_minggu:
                    h["basis"][k][wb] += 1
            for kode, _, _ in KOMPONEN:
                if n in tgl[kode] and (w := max(wb, _minggu_ke(tgl[kode][n]))) < n_minggu:
                    for h in tujuan:
                        h["komponen"][kode][k][w] += 1
    hist.setdefault(KUNCI_SEMUA, kosong())

    def kumulatif(s: list[int]) -> None:
        for i in range(1, len(s)):
            s[i] += s[i - 1]

    for h in hist.values():
        for s in (*h["basis"].values(), *(v for k in h["komponen"].values() for v in k.values())):
            kumulatif(s)
    return hist


def _hitung_export() -> dict[str, Any]:
    files = _file()
    if not files:
        raise ValueError(f"Belum ada file export di {rekap_bimtek.folder()} (2-terbaru / 3-harian).")
    kunci = repr([(f.name, f.stat().st_mtime) for f in files])
    if _cache.get("kunci") == kunci:
        return _cache["data"]

    basis: dict[str, dict[str, datetime]] = {k: {} for k in BASIS}  # dari export terbaru
    tgl: dict[str, dict[str, datetime]] = {k: {} for k, _, _ in KOMPONEN}  # paling awal dari semua export
    angkatan: dict[str, str] = {}  # dari export terbaru
    for f in files:
        df = cutoff_baru.baca(f.read_bytes(), f.name)
        npsn = [cutoff_baru.npsn(v) for v in df["NPSN"]]
        if "Angkatan" in df.columns:
            angkatan.update({n: str(v).replace("Angkatan", "").strip() for n, v in zip(npsn, df["Angkatan"]) if n})
        for k, kol in BASIS.items():
            if kol in df.columns:
                basis[k] = {n: t for n, v in zip(npsn, df[kol]) if n and (t := rekap_bimtek._tgl(v))}
        for k, _, kol in KOMPONEN:
            if kol not in df.columns:
                continue
            for n, v in zip(npsn, df[kol]):
                t = rekap_bimtek._tgl(v)
                if n and t and (n not in tgl[k] or t < tgl[k][n]):
                    tgl[k][n] = t

    data_per = rekap_bimtek.waktu_nama(files[-1].name) or datetime.fromtimestamp(files[-1].stat().st_mtime)
    minggu, batas = [], []
    for i in range(12):
        a = MULAI + timedelta(weeks=i)
        minggu.append({"bulan": BULAN[i // 4], "w": f"W{i % 4 + 1}", "mulai": a.date().isoformat(),
                       "selesai": (a + timedelta(days=6)).date().isoformat()})
        # Kumulatif s.d. Minggu (batas = Senin berikutnya 00:00). Minggu yang belum mulai menurut data terbaru: kosong.
        batas.append(a + timedelta(days=7) if a <= data_per else None)

    seri = _seri(basis, tgl, angkatan, _peserta(), len(batas))
    jalan = sum(b is not None for b in batas)  # minggu yang belum mulai: kosong
    for x in seri.values():
        for s in (*x["basis"].values(), *(v for k in x["komponen"].values() for v in k.values())):
            s[jalan:] = [None] * (len(s) - jalan)
    semua = seri[KUNCI_SEMUA]
    komponen = [{"kode": kode, "label": label, **semua["komponen"][kode]} for kode, label, _ in KOMPONEN]
    data = {"minggu": minggu, "basis": semua["basis"], "komponen": komponen, "seri": seri,
            "angkatan": list(ANGKATAN), "pembagi": PEMBAGI, "bimtek": _jadwal(),
            "data_per": data_per.isoformat(timespec="minutes"), "file": [f.name for f in files],
            "dibuat": datetime.now().isoformat(timespec="seconds")}
    _cache.update(kunci=kunci, data=data)
    return data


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
