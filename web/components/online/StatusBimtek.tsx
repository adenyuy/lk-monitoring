"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { Button, Notice, Spinner } from "@/components/ui";
import s from "./online.module.css";
import b from "./statusBimtek.module.css";

type Kode = { kode: string; label: string };
type Sekolah = {
  npsn: string; nama: string; bimtek: string; angkatan: string; fasil: string; cluster: string;
  k: Record<string, [string, boolean | null]>; tunggu: Record<string, number>;
};
type Data = { cluster: Kode[]; komponen: Kode[]; pilihan_bimtek: string[]; sekolah: Sekolah[]; dibuat: string };

const fmt = (n: number) => n.toLocaleString("id-ID");
const persen = (a: number, n: number) => (n ? `${(Math.round((a / n) * 1000) / 10).toLocaleString("id-ID")}%` : "–");
const PER_HAL = 50;
const SESUAI = "sesuai";
// warna per cluster: merah = sekolah perlu bergerak, jingga = menunggu reviu fasil, biru = sesuai timeline
const WARNA: Record<string, string> = {
  lp: "#7a1b14", lp_rev: "#b54708", progres: "#b42318", l50: "#d92d20", l50_rev: "#f79009",
  mg: "#f04438", bl: "#fda29b", [SESUAI]: "#2346a0",
};
const FASIL = new Set(["lp_rev", "l50_rev"]);
const PENDEK: Record<string, string> = {
  lp: "Lap. Pendahuluan", lp_rev: "Reviu LP", progres: "Progres fisik", l50: "Lap. 50%", l50_rev: "Reviu 50%",
  mg: "Mingguan", bl: "Bulanan",
};
const lap = (x: string) => x.replace(/^Bimtek\s+/i, "");
const hitung = (xs: Sekolah[], kunci: (x: Sekolah) => string) => {
  const n: Record<string, number> = {};
  for (const x of xs) n[kunci(x)] = (n[kunci(x)] ?? 0) + 1;
  return n;
};

/** Dashboard › Bimtek: sekolah undangan Bimtek Pelaporan, kondisi hari ini dari LK, satu cluster per sekolah. */
export function StatusBimtek() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [bimtek, setBimtek] = useState("");
  const [angkatan, setAngkatan] = useState("");
  const [cluster, setCluster] = useState("");
  const [komp, setKomp] = useState<string[]>([]); // komponen bermasalah; sekolah ikut bila bermasalah di salah satunya
  const [cari, setCari] = useState("");
  const [hal, setHal] = useState({ kunci: "", n: 0 }); // halaman kembali ke 1 bila saringan berubah

  useEffect(() => {
    api<Data>("/api/dashboard/status-bimtek").then(setData).catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const semua = useMemo(() => data?.sekolah ?? [], [data]);
  const label = useMemo(() => Object.fromEntries((data?.cluster ?? []).map((c) => [c.kode, c.label])), [data]);
  // jumlah di tombol filter mengikuti filter yang lain
  const nBimtek = useMemo(() => hitung(semua.filter((x) => !angkatan || (x.angkatan || "–") === angkatan), (x) => x.bimtek), [semua, angkatan]);
  const sesuaiBimtek = useMemo(() => semua.filter((x) => !bimtek || x.bimtek === bimtek), [semua, bimtek]);
  const nAngkatan = useMemo(() => hitung(sesuaiBimtek, (x) => x.angkatan || "–"), [sesuaiBimtek]);
  const daftarAngkatan = useMemo(() => [...new Set(semua.map((x) => x.angkatan || "–"))].sort(), [semua]);
  const peserta = useMemo(() => sesuaiBimtek.filter((x) => !angkatan || (x.angkatan || "–") === angkatan), [sesuaiBimtek, angkatan]);
  const nCluster = useMemo(() => hitung(peserta, (x) => x.cluster), [peserta]);
  const sesuaiStatus = useMemo(() => peserta.filter((x) => !cluster || x.cluster === cluster), [peserta, cluster]);
  const nKomp = useMemo(() => {
    const n: Record<string, number> = {};
    for (const x of sesuaiStatus) for (const [k, [, m]] of Object.entries(x.k)) if (m) n[k] = (n[k] ?? 0) + 1;
    return n;
  }, [sesuaiStatus]);
  const baris = useMemo(() => {
    const q = cari.trim().toLowerCase();
    return sesuaiStatus.filter((x) => (!komp.length || komp.some((k) => x.k[k]?.[1] === true)) && (!q || `${x.npsn} ${x.nama} ${x.fasil}`.toLowerCase().includes(q)));
  }, [sesuaiStatus, komp, cari]);

  if (error) return <Notice tone="bad" title="Data peserta bimtek tidak bisa dimuat">{error}</Notice>;
  if (!data) return <p className={s.kosong}><Spinner label="Memuat" /> Memuat data peserta bimtek…</p>;

  const kunci = [bimtek, angkatan, cluster, komp.join(), cari].join("|");
  const halMaks = Math.max(0, Math.ceil(baris.length / PER_HAL) - 1);
  const halIni = hal.kunci === kunci ? Math.min(hal.n, halMaks) : 0;
  const totalSemua = Object.values(nBimtek).reduce((a, c) => a + c, 0);
  const maksAngkatan = Math.max(1, ...Object.values(nAngkatan));
  const nSesuai = nCluster[SESUAI] ?? 0;

  const unduh = () => {
    const sel = (v: unknown) => { const t = String(v ?? ""); return /[;"\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
    const judul = ["NPSN", "Nama Sekolah", "Bimtek", "Angkatan", "Fasilitator", "Status",
      ...data.komponen.map((k) => k.label), "Data per"];
    const isi = baris.map((x) => [x.npsn, x.nama, x.bimtek, x.angkatan, x.fasil, label[x.cluster],
      ...data.komponen.map((k) => x.k[k.kode]?.[0] ?? ""), data.dibuat]);
    const csv = "﻿" + [judul, ...isi].map((r) => r.map(sel).join(";")).join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    a.download = ["peserta_bimtek", bimtek && lap(bimtek).replace(/\W+/g, "-"), angkatan && `angkatan-${angkatan}`, cluster, komp.length && `${komp.join("-")}-bermasalah`]
      .filter(Boolean).join("_") + ".csv";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <div className={s.halaman}>
      <header className={b.kepala}>
        <h1>Peserta Bimtek Pelaporan</h1>
        <p>Kondisi sekolah undangan bimtek hari ini, dari LK per {data.dibuat}.</p>
      </header>

      <section className={b.saring} aria-label="Saringan">
        <div className={b.grup}>
          <span className={b.grupJudul}>Bimtek Pelaporan</span>
          <div className={b.pilihan}>
            <button type="button" aria-pressed={!bimtek} onClick={() => setBimtek("")}>
              <span>Semua</span><b>{fmt(totalSemua)}</b>
            </button>
            {data.pilihan_bimtek.map((x) => (
              <button key={x} type="button" aria-pressed={bimtek === x} onClick={() => setBimtek(bimtek === x ? "" : x)}>
                <span>{lap(x)}</span><b>{fmt(nBimtek[x] ?? 0)}</b>
              </button>
            ))}
          </div>
        </div>
        <div className={b.grup}>
          <span className={b.grupJudul}>Angkatan</span>
          <div className={b.pilihan}>
            <button type="button" aria-pressed={!angkatan} onClick={() => setAngkatan("")}>
              <span>Semua</span><b>{fmt(sesuaiBimtek.length)}</b>
            </button>
            {daftarAngkatan.map((a) => {
              const n = nAngkatan[a] ?? 0;
              return (
                <button key={a} type="button" aria-pressed={angkatan === a} onClick={() => setAngkatan(angkatan === a ? "" : a)}
                  disabled={!n} title={`Angkatan ${a}: ${persen(n, sesuaiBimtek.length)} dari peserta`}>
                  <span>{a}</span><b>{fmt(n)}</b>
                  <i className={b.mini} aria-hidden><i style={{ width: `${(n / maksAngkatan) * 100}%` }} /></i>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      <section className={s.kartu}>
        <div className={b.ringkas}>
          <div className={b.angkaUtama}>
            <strong>{persen(nSesuai, peserta.length)}</strong>
            <span>{fmt(nSesuai)} dari {fmt(peserta.length)} sekolah sesuai timeline</span>
          </div>
          <div className={b.batang} role="img" aria-label="Komposisi status sekolah">
            {data.cluster.map((c) => {
              const n = nCluster[c.kode] ?? 0;
              return n ? (
                <span key={c.kode} style={{ flexGrow: n, background: WARNA[c.kode] }} title={`${c.label}: ${fmt(n)}`}
                  className={cluster && cluster !== c.kode ? b.pudar : undefined} />
              ) : null;
            })}
          </div>
        </div>
        <ul className={b.legenda}>
          {data.cluster.filter((c) => nCluster[c.kode] || cluster === c.kode).map((c) => {
            const n = nCluster[c.kode] ?? 0;
            return (
              <li key={c.kode}>
                <button type="button" aria-pressed={cluster === c.kode} disabled={!n}
                  onClick={() => setCluster(cluster === c.kode ? "" : c.kode)}>
                  <i style={{ background: WARNA[c.kode] }} />
                  <span className={b.legLabel}>{c.label}
                    {c.kode !== SESUAI && <small>{FASIL.has(c.kode) ? "tindak lanjut fasil" : "tindak lanjut sekolah"}</small>}
                  </span>
                  <b>{fmt(n)}</b>
                  <em>{persen(n, peserta.length)}</em>
                </button>
              </li>
            );
          })}
        </ul>
      </section>

      <section className={s.kartu}>
        <div className={b.tabelKepala}>
          <h2>{cluster ? label[cluster] : "Semua sekolah"} <span>{fmt(baris.length)} sekolah</span></h2>
          <div className={b.alat}>
            <input className={s.cari} value={cari} onChange={(e) => setCari(e.target.value)}
              placeholder="Cari NPSN, sekolah, atau fasil" aria-label="Cari sekolah" />
            <Button size="sm" variant="secondary" onClick={unduh} disabled={!baris.length}>Unduh CSV</Button>
          </div>
        </div>
        <div className={b.saringKomp}>
          <span className={b.grupJudul}>Komponen bermasalah</span>
          <div className={`${b.pilihan} ${b.kecil}`} role="group" aria-label="Saring komponen bermasalah">
            <button type="button" aria-pressed={!komp.length} onClick={() => setKomp([])}>Semua</button>
            {data.komponen.map((k) => {
              const n = nKomp[k.kode] ?? 0;
              const on = komp.includes(k.kode);
              return (
                <button key={k.kode} type="button" aria-pressed={on} disabled={!n && !on} title={k.label}
                  onClick={() => setKomp(on ? komp.filter((x) => x !== k.kode) : [...komp, k.kode])}>
                  <span>{PENDEK[k.kode] ?? k.label}</span><b>{fmt(n)}</b>
                </button>
              );
            })}
          </div>
          {cluster && (
            <button type="button" className={b.hapusStatus} onClick={() => setCluster("")} title="Hapus saringan status">
              Status: {label[cluster]} <span aria-hidden>×</span>
            </button>
          )}
        </div>
        <div className={s.gulir}>
          <table className={`${s.tabel} ${b.tabel}`}>
            <thead>
              <tr>
                <th>Sekolah</th><th>Fasilitator</th>{!cluster && <th>Status</th>}
                {data.komponen.map((k) => <th key={k.kode} className={b.tengah} title={k.label}>{PENDEK[k.kode] ?? k.label}</th>)}
              </tr>
            </thead>
            <tbody>
              {baris.slice(halIni * PER_HAL, (halIni + 1) * PER_HAL).map((x) => (
                <tr key={x.npsn}>
                  <td className={b.sekolah}>{x.nama}<small>{x.npsn} · {lap(x.bimtek)} · Angkatan {x.angkatan || "–"}</small></td>
                  <td className={b.fasil}>{x.fasil || "–"}</td>
                  {!cluster && (
                    <td className={b.status}><i style={{ background: WARNA[x.cluster] }} />{label[x.cluster]}</td>
                  )}
                  {data.komponen.map((k) => {
                    const [t, m] = x.k[k.kode] ?? ["", null];
                    const tg = x.tunggu[k.kode];
                    return (
                      <td key={k.kode} className={b.tengah}>
                        <span className={m === true ? b.buruk : m === false ? b.baik : b.netral}>{t || "–"}</span>
                        {tg != null && <small>{fmt(tg)} hari</small>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          {!baris.length && <p className={s.kosong}>Tidak ada sekolah yang cocok dengan saringan ini.</p>}
        </div>
        {baris.length > PER_HAL && (
          <div className={b.lagi}>
            <span>{fmt(halIni * PER_HAL + 1)}–{fmt(Math.min(baris.length, (halIni + 1) * PER_HAL))} dari {fmt(baris.length)} sekolah</span>
            <Button size="sm" variant="secondary" disabled={halIni === 0} onClick={() => setHal({ kunci, n: halIni - 1 })}>‹ Sebelumnya</Button>
            <span>Halaman {fmt(halIni + 1)} / {fmt(halMaks + 1)}</span>
            <Button size="sm" variant="secondary" disabled={halIni >= halMaks} onClick={() => setHal({ kunci, n: halIni + 1 })}>Berikutnya ›</Button>
          </div>
        )}
      </section>
    </div>
  );
}
