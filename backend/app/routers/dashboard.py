"""Dashboard: distribusi binaan, capaian komponen, tren per cutoff, dan frekuensi komunikasi.

Semua angka dihitung dari isi komponen LK dan Log Komunikasi (bukan dari to-do; to-do hanya dipakai di halaman LK).
Hasil hitungan disimpan dan dihitung ulang di latar tiap 10 menit, jadi halaman langsung terbuka.
Semua petugas bisa memilih PIC mana pun atau "semua" (nasional), sama seperti dashboard online, termasuk Ranking PIC. Filter Bimtek Pelaporan membatasi ke sekolah satu kelompok bimtek.
"""

import logging
import threading
import time
from collections import Counter, defaultdict
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from .. import bimtek_lap, cutoff_baru, komunikasi, lk_baru, ranking, rekap_bimtek, schedule, status_bimtek, timeline, todo
from ..access import Access
from ..sheets import normalize_petugas
from .deps import require_access
from .lkb import _jalan

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/dashboard")

SEGAR_DETIK = 600          # hitung ulang di latar bila hasil lebih tua dari ini
DIPANTAU_DETIK = 3 * 3600  # dashboard yang dibuka dalam 3 jam terakhir ikut dihitung ulang berkala
NASIONAL = "__semua__"
PISAH = ""  # target = PIC [+ PISAH + kelompok bimtek + PISAH + angkatan]


def target(pic: str, bimtek: str = "", angkatan: str = "") -> str:
    return f"{pic}{PISAH}{bimtek}{PISAH}{angkatan}" if bimtek or angkatan else pic


def _pisah(t: str) -> tuple[str, str, str]:
    pic, bt, ak = (t.split(PISAH) + ["", ""])[:3]
    return pic, bt, ak

KOLOM_TREN = {
    "lp": "Lap. Pendahuluan terkirim (%)", "lp_rev": "Lap. Pendahuluan direviu (%)",
    "progres": "Progres fisik rata-rata (%)", "mg": "Lap. Mingguan lengkap (%)", "mg_rev": "Reviu Mingguan (%)",
    "bl": "Lap. Bulanan lengkap (%)", "bl_rev": "Reviu Bulanan (%)", "l50": "Lap. 50% terunggah (%)",
    "l50_rev": "Reviu Lap. 50% (%)", "l100": "Lap. 100% terunggah (%)",
}


def _angka(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _capaian(st: list[dict[str, todo.Status]]) -> list[dict[str, Any]]:
    out = []
    for k in lk_baru.KOMPONEN:
        c = Counter(x[k.kode].status for x in st)
        a = sum(x[k.kode].rasio[0] for x in st if x[k.kode].rasio)
        b = sum(x[k.kode].rasio[1] for x in st if x[k.kode].rasio)
        relevan = c["selesai"] + c["belum"]
        out.append({"kode": k.kode, "label": k.label, "tahap": k.tahap, "pelaku": k.pelaku,
                    "selesai": c["selesai"], "belum": c["belum"], "due": c["due"], "kosong": c["kosong"],
                    "tanpa_data": c["tanpa_data"], "relevan": relevan,
                    "persen": round(c["selesai"] / relevan * 100, 1) if relevan else None,
                    "rasio": [a, b] if b else None})
    return out


def _progres(st: list[dict[str, todo.Status]]) -> dict[str, Any]:
    p = [x["progres"].persen for x in st if x["progres"].persen is not None]
    ember = [("0–24%", 0, 25), ("25–49%", 25, 50), ("50–74%", 50, 75), ("75–99%", 75, 100), ("100%", 100, 101)]
    return {"rata": round(sum(p) / len(p), 1) if p else None, "ada": len(p),
            "sebaran": [{"nama": n, "jumlah": sum(1 for v in p if a <= v < b)} for n, a, b in ember]}


def _reviu(sekolah: list[lk_baru.Sekolah], st: list[dict[str, todo.Status]]) -> dict[str, Any]:
    """Waktu tunggu reviu dari kolom LK, hanya untuk komponen reviu yang belum selesai."""
    per: dict[str, list[float]] = defaultdict(list)
    for s, x in zip(sekolah, st):
        for kode, hari in s.tunggu.items():
            if hari and x.get(kode) and x[kode].status == "belum":
                per[kode].append(hari)
    semua = [v for xs in per.values() for v in xs]
    return {"rata": round(sum(semua) / len(semua), 1) if semua else None,
            "lewat3": sum(1 for v in semua if v > 3), "menunggu": len(semua),
            "komponen": [{"label": lk_baru.KOMP[k].label, "menunggu": len(v), "rata": round(sum(v) / len(v), 1),
                          "lewat3": sum(1 for x in v if x > 3)} for k, v in per.items()]}


def _distribusi(sekolah: list[lk_baru.Sekolah]) -> dict[str, Any]:
    def top(f, n=8):
        c = Counter(f(s) or "(kosong)" for s in sekolah)
        return [{"nama": k, "jumlah": v} for k, v in c.most_common(n)]

    fasil = {komunikasi.kunci_fasil(s) for s in sekolah}
    koor = {normalize_petugas(s.koor) for s in sekolah if s.koor}
    per_fasil = Counter(komunikasi.kunci_fasil(s) for s in sekolah)
    return {
        "sekolah": len(sekolah), "fasil": len(fasil), "koor": len(koor),
        "jml_ptn": len({s.ptn for s in sekolah if s.ptn}), "jml_kab": len({s.kab for s in sekolah if s.kab}),
        "jml_prov": len({s.provinsi for s in sekolah if s.provinsi}),
        "rata_sekolah_per_fasil": round(len(sekolah) / len(fasil), 1) if fasil else 0,
        "maks_sekolah_per_fasil": max(per_fasil.values()) if per_fasil else 0,
        "angkatan": [{"nama": f"Angkatan {k}" if k != "(kosong)" else k, "jumlah": v}
                     for k, v in sorted(Counter(s.angkatan or "(kosong)" for s in sekolah).items())],
        "provinsi": top(lambda s: s.provinsi.replace("Prov. ", "")),
        "kab": top(lambda s: s.kab),
        "ptn": top(lambda s: s.ptn),
        "tanpa_hp_fasil": sum(1 for s in sekolah if not s.nomor_fasil()),
    }


def _komunikasi(fasil: dict[str, komunikasi.Fasil], logkom: lk_baru.LogKom) -> dict[str, Any]:
    tanggal = sorted(logkom.tanggal)
    hari = schedule.now().date().isoformat()
    tampil = [d for d in tanggal if d <= hari][-10:] or tanggal[:5]
    per_hari = []
    total: Counter[str] = Counter()
    kode_f = {k: komunikasi.kode_fasil(f, logkom) for k, f in fasil.items()}
    for d in tampil:
        c: Counter[str] = Counter()
        for k in fasil:
            c[kode_f[k].get(d, "") or "-"] += 1
        total.update({k: v for k, v in c.items() if k != "-"})
        per_hari.append({"tanggal": d, "kode": dict(c), "tercatat": sum(v for k, v in c.items() if k != "-"),
                         "fasil": len(fasil)})
    return {"hari": per_hari, "total": dict(total), "kode": komunikasi.kode_label()}


def _tren(pic: str | None) -> dict[str, Any]:
    """Tren per cutoff. Per PIC dari tab Log Progres PIC; bila riwayat PIC kurang dari 2 cutoff (atau dashboard
    nasional), tren nasional dari tab Log Progres dipakai supaya grafik tetap terisi."""
    out = _tren_pic(pic)
    try:
        nas = cutoff_baru.tren_nasional()
    except Exception:
        nas = {"cutoff": [], "seri": {}}
    out["nasional"] = {"cutoff": nas["cutoff"],
                       "seri": [{"kode": k, "label": KOLOM_TREN[k].replace(" (%)", ""), "nilai": nas["seri"].get(k, [])}
                                for k in KOLOM_TREN]}
    out["sumber"] = "pic"
    if pic is None or len(out["cutoff"]) < 2:
        if len(nas["cutoff"]) >= len(out["cutoff"]):
            out["sumber"] = "nasional"
            out["cutoff"], out["seri"] = out["nasional"]["cutoff"], out["nasional"]["seri"]
    return out


def _tren_pic(pic: str | None) -> dict[str, Any]:
    rows = cutoff_baru.baca_log_pic()
    cut = list(dict.fromkeys(r["Cutoff"] for r in rows if r.get("Cutoff")))
    per: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if pic and normalize_petugas(str(r.get("PIC", ""))) != normalize_petugas(pic):
            continue
        for kode, kol in KOLOM_TREN.items():
            v = _angka(r.get(kol))
            if v is not None:
                per[r["Cutoff"]][kode].append(v)
    seri = []
    for kode, kol in KOLOM_TREN.items():
        seri.append({"kode": kode, "label": kol.replace(" (%)", ""),
                     "nilai": [round(sum(per[c][kode]) / len(per[c][kode]), 1) if per[c][kode] else None for c in cut]})
    nasional = {}
    if cut:
        akhir = [r for r in rows if r.get("Cutoff") == cut[-1]]
        for kode, kol in KOLOM_TREN.items():
            v = [x for x in (_angka(r.get(kol)) for r in akhir) if x is not None]
            nasional[kode] = round(sum(v) / len(v), 1) if v else None
    return {"cutoff": cut, "seri": seri, "rata_pic": nasional}


def _seri(rows: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    """Satu baris per cutoff (urut tab) -> seri per kolom KOLOM_TREN."""
    cut = list(dict.fromkeys(r["Cutoff"] for r in rows if r.get("Cutoff")))
    per = {r["Cutoff"]: r for r in rows if r.get("Cutoff")}
    return cut, [{"kode": k, "label": kol.replace(" (%)", ""), "nilai": [_angka(per[c].get(kol)) for c in cut]}
                 for k, kol in KOLOM_TREN.items()]


def _tren_bimtek(pic: str | None) -> dict[str, Any]:
    """Pergerakan dokumen per kelompok bimtek per cutoff (tab Log Progres Bimtek), untuk PIC atau semua PIC."""
    try:
        rows = cutoff_baru.baca_log_bimtek()
    except Exception:
        rows = []
    want = normalize_petugas(pic) if pic else normalize_petugas(cutoff_baru.SEMUA_PIC)
    cut = list(dict.fromkeys(r["Cutoff"] for r in rows if r.get("Cutoff")))
    per: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if r.get("Bimtek") and normalize_petugas(str(r.get("PIC", ""))) == want:
            per[str(r["Bimtek"])].append(r)
    kelompok = []
    for bt in sorted(per, key=bimtek_lap.urut):
        by = {r["Cutoff"]: r for r in per[bt]}
        kelompok.append({"bimtek": bt, "sekolah": [_angka(by[c].get("Sekolah")) if c in by else None for c in cut],
                         "seri": {k: [_angka(by[c].get(kol)) if c in by else None for c in cut]
                                  for k, kol in KOLOM_TREN.items()}})
    return {"cutoff": cut, "kelompok": kelompok,
            "kolom": [{"kode": k, "label": kol.replace(" (%)", "")} for k, kol in KOLOM_TREN.items()]}


def _per_bimtek(cakupan: list[lk_baru.Sekolah], status: dict[str, dict[str, todo.Status]]) -> list[dict[str, Any]]:
    """Ringkasan sekarang per kelompok bimtek di cakupan PIC/nasional (tanpa filter bimtek)."""
    per: dict[str, list[lk_baru.Sekolah]] = defaultdict(list)
    for s in cakupan:
        if s.bimtek:
            per[s.bimtek].append(s)
    out = []
    for bt in sorted(per, key=bimtek_lap.urut):
        xs = per[bt]
        st = [status.get(s.npsn) or todo.semua_status(s) for s in xs]
        p = [x["progres"].persen for x in st if x["progres"].persen is not None]
        out.append({"bimtek": bt, "sekolah": len(xs), "fasil": len({komunikasi.kunci_fasil(s) for s in xs}),
                    "lengkap": sum(1 for x in st if not any(v.status == "belum" for v in x.values())),
                    "progres": round(sum(p) / len(p), 1) if p else None, "capaian": _capaian(st)})
    return out


def _tabel_fasil(fasil: dict[str, komunikasi.Fasil], status: dict[str, dict[str, todo.Status]],
                 logkom: lk_baru.LogKom) -> list[dict[str, Any]]:
    hari = schedule.now().date().isoformat()
    out = []
    for f in fasil.values():
        st = [status[s.npsn] for s in f.sekolah]
        belum = sum(1 for x in st for v in x.values() if v.status == "belum")
        lengkap = sum(1 for x in st if not any(v.status == "belum" for v in x.values()))
        p = [x["progres"].persen for x in st if x["progres"].persen is not None]
        kode = komunikasi.kode_fasil(f, logkom)
        c = Counter(kode.values())
        tunggu = [h for s in f.sekolah for k, h in s.tunggu.items() if h and status[s.npsn][k].status == "belum"]
        out.append({"nama": f.nama, "ptn": f.ptn, "sekolah": len(f.sekolah), "lengkap": lengkap, "belum": belum,
                    "progres": round(sum(p) / len(p), 1) if p else None,
                    "terhubung": c["T"] + c["TP"], "lambat": c["T1"] + c["T2"],
                    "tidak": c["R"] + c["C"] + c["C2"] + c["N"] + c["TX"], "telepon": c["TP"],
                    "hari_tercatat": len(kode), "kode_hari_ini": kode.get(hari, ""),
                    "tunggu_maks": max(tunggu) if tunggu else None})
    out.sort(key=lambda x: (-x["belum"], x["nama"]))
    return out


def _hitung(t: str) -> dict[str, Any]:
    target, bt, ak = _pisah(t)
    nasional = target == NASIONAL
    cakupan = lk_baru.tanpa_mundur(lk_baru.baca_semua()) if nasional else lk_baru.baca_petugas(target)
    if ak:
        cakupan = [s for s in cakupan if (s.angkatan or "-") == ak]
    sekolah = [s for s in cakupan if bimtek_lap.cocok(s, bt)]
    try:
        logkom = lk_baru.baca_log_kom()
    except Exception:
        logkom = lk_baru.LogKom({}, {}, {})
    status = {s.npsn: todo.semua_status(s) for s in sekolah}
    st = [status[s.npsn] for s in sekolah]
    fasil = komunikasi.kelompokkan(sekolah)
    lengkap = sum(1 for x in st if not any(v.status == "belum" for v in x.values()))
    return {
        "pic": "Nasional" if nasional else target,
        "nasional": nasional,
        "week": lk_baru.week_aktif(),
        "cutoff": komunikasi.label_cutoff(),
        "dibuat": schedule.now().strftime("%d/%m %H.%M"),
        "distribusi": _distribusi(sekolah),
        "capaian": _capaian(st),
        "progres": _progres(st),
        "reviu": _reviu(sekolah, st),
        "lengkap": lengkap,
        "komunikasi": _komunikasi(fasil, logkom),
        "tren": _tren(None if nasional else target),
        "fasil": [] if nasional else _tabel_fasil(fasil, status, logkom),
        "bimtek": bt,
        "angkatan": ak,
        "pilihan_angkatan": sorted({s.angkatan or "-" for s in lk_baru.baca_semua()}, key=lambda a: (len(a), a)),
        "pilihan_bimtek": bimtek_lap.pilihan(lk_baru.baca_semua()),
        "per_bimtek": _per_bimtek(cakupan, status),
        "tren_bimtek": _tren_bimtek(None if nasional else target),
    }


# ---------- simpanan hasil & hitung ulang di latar ----------

_hasil: dict[str, tuple[float, dict[str, Any]]] = {}
_dibuka: dict[str, float] = {}
_jalan_hitung: set[str] = set()
_lock = threading.Lock()
_loop_mulai = False


def _kunci(t: str) -> str:
    target, bt, ak = _pisah(t)
    k = target if target == NASIONAL else normalize_petugas(target)
    return f"{k}{PISAH}{bt.casefold()}{PISAH}{ak}" if bt or ak else k


def _hitung_simpan(target: str) -> dict[str, Any]:
    k = _kunci(target)
    try:
        data = _hitung(target)
        with _lock:
            _hasil[k] = (time.time(), data)
        return data
    finally:
        with _lock:
            _jalan_hitung.discard(k)


def _latar(target: str) -> None:
    k = _kunci(target)
    with _lock:
        if k in _jalan_hitung:
            return
        _jalan_hitung.add(k)

    def run() -> None:
        try:
            _hitung_simpan(target)
        except Exception:
            log.exception("Dashboard %s gagal dihitung ulang", target)

    threading.Thread(target=run, name=f"dashboard-{k[:20]}", daemon=True).start()


def _loop() -> None:
    while True:
        time.sleep(SEGAR_DETIK)
        batas = time.time() - DIPANTAU_DETIK
        with _lock:
            target = [t for t, w in _dibuka.items() if w >= batas]
        for t in target:
            try:
                with _lock:
                    if _kunci(t) in _jalan_hitung:
                        continue
                    _jalan_hitung.add(_kunci(t))
                _hitung_simpan(t)
            except Exception:
                log.exception("Dashboard %s gagal dihitung ulang", t)


def mulai_latar() -> None:
    """Hitung dashboard petugas ini saat aplikasi dibuka, lalu ulang tiap 10 menit."""
    global _loop_mulai
    with _lock:
        if _loop_mulai:
            return
        _loop_mulai = True
    threading.Thread(target=_loop, name="dashboard-loop", daemon=True).start()
    # halaman dibuka dengan tampilan nasional (seperti dashboard online)
    for t in (NASIONAL, komunikasi.petugas_saya()):
        if t:
            _dibuka.setdefault(t, time.time())
            _latar(t)


def ambil(target: str, paksa: bool = False) -> dict[str, Any]:
    k = _kunci(target)
    with _lock:
        _dibuka[target] = time.time()
        ada = _hasil.get(k)
        sedang = k in _jalan_hitung
    if ada and not paksa:
        umur = time.time() - ada[0]
        if umur > SEGAR_DETIK:
            _latar(target)
        return {**ada[1], "umur_detik": int(umur), "menghitung": sedang or umur > SEGAR_DETIK}
    if sedang and not paksa:
        # hitungan pertama sedang berjalan di latar; tunggu sebentar
        for _ in range(120):
            time.sleep(0.5)
            with _lock:
                ada = _hasil.get(k)
            if ada:
                return {**ada[1], "umur_detik": int(time.time() - ada[0]), "menghitung": False}
    with _lock:
        _jalan_hitung.add(k)
    data = _hitung_simpan(target)
    return {**data, "umur_detik": 0, "menghitung": False}


@router.get("")
def dashboard(pic: str = Query("", max_length=120), bimtek: str = Query("", max_length=60),
              angkatan: str = Query("", max_length=20), paksa: bool = False,
              acc: Access = Depends(require_access)) -> dict[str, Any]:
    """`pic` kosong = nasional (seperti dashboard online). `angkatan` "-" = sekolah tanpa angkatan."""
    out = dict(_jalan(ambil, target(pic or NASIONAL, bimtek, angkatan), paksa))
    try:
        out["pilihan_pic"] = [p["nama"] for p in lk_baru.daftar_petugas()]
    except Exception:
        out["pilihan_pic"] = []
    out["admin"] = acc.admin
    out["saya"] = komunikasi.petugas_saya()
    return out


def _boleh_hitung(acc: Access) -> bool:
    return (acc.admin or acc.has("cutoff")) and rekap_bimtek.folder().exists()


@router.get("/bimtek")
def bimtek_rekap(acc: Access = Depends(require_access)) -> dict[str, Any]:
    """Rekap pertumbuhan sekolah setelah Bimtek Pelaporan (dari tab Rekap Bimtek di LK)."""
    rekap = _jalan(rekap_bimtek.baca)
    if _boleh_hitung(acc):
        try:
            rekap_bimtek.hitung_bila_ada_cutoff_baru(rekap)
        except Exception:  # noqa: BLE001 - pemeriksaan otomatis tidak boleh menggagalkan halaman
            log.warning("Cek cutoff baru untuk rekap bimtek gagal", exc_info=True)
    return {"rekap": rekap, "bisa_hitung": _boleh_hitung(acc), "status": rekap_bimtek.status(),
            "folder": str(rekap_bimtek.folder()) if _boleh_hitung(acc) else "",
            "admin": acc.admin, "saya": komunikasi.petugas_saya()}


@router.post("/bimtek/hitung")
def bimtek_hitung(acc: Access = Depends(require_access)) -> dict[str, Any]:
    if not (acc.admin or acc.has("cutoff")):
        raise HTTPException(403, "Hanya admin / petugas cutoff yang bisa menghitung ulang rekap.")
    if not rekap_bimtek.folder().exists():
        raise HTTPException(400, f"Folder data bimtek tidak ada di laptop ini: {rekap_bimtek.folder()}")
    rekap_bimtek.mulai_hitung()
    return rekap_bimtek.status()


def _boleh_ubah(acc: Access) -> bool:
    return acc.admin or acc.has("cutoff")


@router.get("/timeline")
def timeline_(acc: Access = Depends(require_access)) -> dict[str, Any]:
    """Tren mingguan per komponen dari workbook yang terakhir diunggah (tab Timeline di LK)."""
    data = _jalan(timeline.baca)
    if not data:
        raise HTTPException(404, "Timeline belum ada. Admin / petugas cutoff: unggah file Data Tren Mingguan per Komponen (.xlsx).")
    return {**data, "bisa_ubah": _boleh_ubah(acc)}


@router.post("/timeline/file")
async def timeline_unggah(file: UploadFile = File(...), acc: Access = Depends(require_access)) -> dict[str, Any]:
    if not _boleh_ubah(acc):
        raise HTTPException(403, "Hanya admin / petugas cutoff yang bisa mengganti data Timeline.")
    isi = await file.read()
    if len(isi) > 20 * 1024 * 1024:
        raise HTTPException(400, "File terlalu besar (maks 20 MB).")
    try:
        data = timeline.unggah(isi, file.filename or "timeline.xlsx")
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        raise HTTPException(502, f"LK tidak bisa ditulis: {e}") from e
    return {**data, "bisa_ubah": True}


class CeklisReq(BaseModel):
    intervensi: str = Field(min_length=1, max_length=80)
    senin: str = Field(min_length=10, max_length=10)
    centang: bool
    nama: str = Field("", max_length=160)


class NamaReq(BaseModel):
    nama: str = Field(min_length=1, max_length=160)


def _tulis_kegiatan(acc: Access, kerja) -> dict[str, Any]:
    if not _boleh_ubah(acc):
        raise HTTPException(403, "Hanya admin / petugas cutoff yang bisa mengubah kegiatan intervensi.")
    try:
        kerja()
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        raise HTTPException(502, f"LK tidak bisa ditulis: {e}") from e
    return {"ok": True}


@router.post("/timeline/ceklis")
def kegiatan_ceklis(req: CeklisReq, acc: Access = Depends(require_access)) -> dict[str, Any]:
    """Centang / hapus centang satu minggu di tabel intervensi (tab Intervensi Timeline di LK). Admin / cutoff saja."""
    return _tulis_kegiatan(acc, lambda: timeline.ceklis(req.intervensi, req.senin, req.centang, req.nama))


class BarisReq(BaseModel):
    intervensi: str = Field(min_length=1, max_length=80)
    baru: str = Field("", max_length=80)
    mulai: str = Field("", max_length=10)
    selesai: str = Field("", max_length=10)


@router.post("/timeline/baris/rentang")
def baris_rentang(req: BarisReq, acc: Access = Depends(require_access)) -> dict[str, Any]:
    """Centang semua minggu dalam rentang tanggal pada satu baris intervensi."""
    return _tulis_kegiatan(acc, lambda: timeline.rentang(req.intervensi, req.mulai, req.selesai))


@router.post("/timeline/baris/ganti-nama")
def baris_ganti(req: BarisReq, acc: Access = Depends(require_access)) -> dict[str, Any]:
    return _tulis_kegiatan(acc, lambda: timeline.ganti_baris(req.intervensi, req.baru))


@router.post("/timeline/baris/hapus")
def baris_hapus(req: BarisReq, acc: Access = Depends(require_access)) -> dict[str, Any]:
    return _tulis_kegiatan(acc, lambda: timeline.hapus_baris(req.intervensi))


@router.patch("/timeline/kegiatan/{id_}")
def kegiatan_ubah(id_: str, req: NamaReq, acc: Access = Depends(require_access)) -> dict[str, Any]:
    return _tulis_kegiatan(acc, lambda: timeline.ubah_nama(id_, req.nama))


@router.get("/ranking")
def ranking_pic(bimtek: str = Query("", max_length=60), _: Access = Depends(require_access)) -> dict[str, Any]:
    """Ranking PIC: terbuka untuk semua pengguna yang terdaftar di sheet Akses."""
    return {**_jalan(ranking.ambil, bimtek), "saya": komunikasi.petugas_saya()}


@router.get("/status-bimtek")
def status_bimtek_(_: Access = Depends(require_access)) -> dict[str, Any]:
    """Status peserta Bimtek Pelaporan hari ini per sekolah (cluster masalah pertama)."""
    return _jalan(status_bimtek.hitung)


@router.get("/log-progres")
def log_progres(pic: str = Query("", max_length=120), _: Access = Depends(require_access)) -> dict[str, Any]:
    """Log Progres nasional (tab Log Progres di LK); dengan `pic` dari tab Log Progres PIC."""
    return _jalan(cutoff_baru.log_progres_pic, pic) if pic and pic != NASIONAL else _jalan(cutoff_baru.baca_log_progres)
