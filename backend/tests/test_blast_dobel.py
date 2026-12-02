"""Blast tidak memeriksa kiriman sebelumnya: petugas boleh blast ulang ke nomor yang sama kapan pun."""

from datetime import datetime

import pytest

from app import db, schedule, store
from app.sheets import message_hash
from app.routers import blast as rb

HARI = datetime(2026, 11, 12, 11, 0, tzinfo=schedule.TZ)


@pytest.fixture(autouse=True)
def _siap(monkeypatch):
    with db.tx() as c:
        c.execute("DELETE FROM sends")
    monkeypatch.setattr(rb.schedule, "now", lambda: HARI)
    monkeypatch.setattr(rb.komunikasi, "wa_otomatis", lambda: True)
    monkeypatch.setattr(rb, "_nomor_penerima", lambda jenis: {"a": ("6281100000001", "Fasil A"),
                                                              "b": ("6281100000002", "Fasil B")})
    dimulai = {}

    def start(daftar, aturan, judul, coba, topik="", abaikan_jam=False):
        dimulai["nomor"] = [p.nomor for p in daftar]
        return {"running": True}

    monkeypatch.setattr(rb.blast.mesin, "start", start)
    yield dimulai
    with db.tx() as c:  # jangan tinggalkan kiriman palsu untuk tes lain
        c.execute("DELETE FROM sends")


def _kirim(nomor, pesan, waktu="2026-11-12T10:00:00", status="terkirim", coba=False):
    store.record_send(tanggal=waktu[:10], waktu=waktu, sesi=0, nama_fasil="", nomor=nomor,
                      hash_pesan="blast:" + message_hash(pesan), status=status, coba=coba, topik="Lap. Pendahuluan")


def _req(**kw):
    dasar = {"jenis": "fasil", "judul": "Tanya kendala", "topik": "Tanya kendala",
             "aturan": {"jeda_min": 50, "jeda_max": 60, "istirahat_setiap": 10, "istirahat_menit": 5},
             "kirim": [{"kunci": "a", "pesan": "halo A"}, {"kunci": "b", "pesan": "halo B"}]}
    return rb.StartReq(**{**dasar, **kw})


def test_blast_ulang_hari_yang_sama_tetap_dikirim(_siap):
    _kirim("6281100000001", "halo A")
    _kirim("6281100000002", "halo B")
    rb.start(_req())
    assert _siap["nomor"] == ["6281100000001", "6281100000002"]
