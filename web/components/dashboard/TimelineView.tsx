"use client";

import { Fragment, useEffect, useState } from "react";
import { api, post } from "@/lib/api";
import { Notice, Spinner } from "@/components/ui";
import d from "./dashboard.module.css";
import l from "./logprogres.module.css";
import s from "./timeline.module.css";

type Basis = "pks" | "salur1";
type Seri = (number | null)[];
type Timeline = {
  minggu: { bulan: string; w: string; mulai: string; selesai: string }[];
  basis: Record<Basis, Seri>;
  komponen: ({ kode: string; label: string } & Record<Basis, Seri>)[];
  /** Seri per "<angkatan>|<kelompok>" ("" = semua; kelompok "undang" = diundang Bimtek Pelaporan, "tidak" = tidak). */
  seri?: Record<string, { basis: Record<Basis, Seri>; komponen: Record<string, Record<Basis, Seri>> }>;
  angkatan?: string[];
  /** Pembagi tetap per komponen: Lap. Pendahuluan = sudah PKS, lainnya = sudah salur tahap 1. */
  pembagi?: Record<string, Basis>;
  /** Kelompok Bimtek Pelaporan yang sudah dijadwalkan (pilihan filter). */
  bimtek?: { kode: string; tag: string }[];
  data_per: string;
  file: string[];
  /** Per kode intervensi: per minggu, kegiatan yang berlangsung minggu itu. */
  intervensi: Record<string, Isi[][]>;
  /** Kegiatan intervensi yang diinput (tab Intervensi Timeline di LK). */
  kegiatan?: { intervensi: string; kegiatan: string; mulai: string; selesai: string; id: string }[];
  bisa_ubah?: boolean;
};
type Isi = { kode: string; nama: string; mulai: string; selesai: string };

// Baris tabel intervensi bawaan. Bimtek dari jadwal bimtek; lainnya dari kegiatan yang diinput (nama baris baru ikut jadi baris).
const AKSI = [
  { kode: "bimtek", label: "Bimtek Pelaporan" },
  { kode: "survei", label: "Survey Cepat" },
  { kode: "wa_blast", label: "WA Blast" },
  { kode: "dm", label: "Direct Message" },
  { kode: "weekly", label: "Weekly Meeting" },
  { kode: "wa_sekolah", label: "WA Blast Sekolah" },
  { kode: "one_on_one", label: "One on One" },
  { kode: "eskalasi", label: "Eskalasi" },
];
const KUNCI_URUT = "lkm-timeline-urutan";

// Tiga garis per komponen (warna kategorikal tetap, lolos cek CVD; identitas juga lewat legenda + tabel)
const GARIS = [
  { kode: "", label: "Semua sekolah", warna: "#257de0" },
  { kode: "undang", label: "Diundang Bimtek Pelaporan", warna: "#f47230" },
  { kode: "tidak", label: "Tidak diundang bimtek", warna: "#00b894" },
];
// Urutan gambar garis (terakhir = paling atas): garis peserta putus-putus di atas "semua" supaya tetap terlihat bila berimpit
const URUT_GARIS = ["tidak", "", "undang"];

const angka = (n: number) => n.toLocaleString("id-ID");
const persen = (p: number) => `${p.toLocaleString("id-ID", { maximumFractionDigits: 1 })}%`;
const tgl = (t: string) => new Date(t).toLocaleDateString("id-ID", { day: "numeric", month: "short" });

/** Timeline mingguan (Senin–Minggu) Sep–Nov: persen sekolah yang sudah kirim/direviu tiap komponen LK. */
export function TimelineView() {
  const [data, setData] = useState<Timeline | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ang, setAng] = useState("");
  const [bt, setBt] = useState("");
  const [hover, setHover] = useState<{ kode: string; i: number } | null>(null);
  const [urut, setUrut] = useState(AKSI.map((a) => a.kode));
  const [seret, setSeret] = useState<string | null>(null);
  const [form, setForm] = useState({ intervensi: AKSI[1].label, baru: "", kegiatan: "", mulai: "", selesai: "" });
  const [simpan, setSimpan] = useState<{ jalan: boolean; error?: string }>({ jalan: false });

  // Urutan baris intervensi diingat per browser
  useEffect(() => {
    try {
      const simpan = JSON.parse(localStorage.getItem(KUNCI_URUT) ?? "[]") as string[];
      const ada = simpan.filter((k) => AKSI.some((a) => a.kode === k));
      // eslint-disable-next-line react-hooks/set-state-in-effect
      if (ada.length) setUrut([...ada, ...AKSI.map((a) => a.kode).filter((k) => !ada.includes(k))]);
    } catch { /* abaikan */ }
  }, []);
  const pindah = (kode: string, ke: number, semua: string[]) => {
    setUrut(() => {
      const baru = semua.filter((k) => k !== kode);
      baru.splice(Math.max(0, Math.min(baru.length, ke)), 0, kode);
      try { localStorage.setItem(KUNCI_URUT, JSON.stringify(baru)); } catch { /* abaikan */ }
      return baru;
    });
  };

  const muat = () => api<Timeline>("/api/dashboard/timeline").then(setData);
  useEffect(() => {
    muat().catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const ubah = async (kerja: () => Promise<unknown>) => {
    setSimpan({ jalan: true });
    try {
      await kerja();
      await muat();
      setSimpan({ jalan: false });
      return true;
    } catch (e) {
      setSimpan({ jalan: false, error: e instanceof Error ? e.message : String(e) });
      return false;
    }
  };

  if (error) return <Notice tone="bad" title="Timeline tidak bisa dimuat">{error}</Notice>;
  if (!data) return <div className={d.loading}><Spinner label="Memuat" /> Menghitung timeline dari file export…</div>;

  // Seri per garis sesuai filter angkatan; kombinasi tanpa sekolah = kosong. JSON lama (tanpa seri) hanya punya "semua".
  const kosong: Seri = data.minggu.map(() => null);
  const tagBt = data.bimtek?.find((b) => b.kode === bt)?.tag;
  // Garis oranye = semua peserta bimtek terjadwal, atau satu kelompok bila filter Bimtek Pelaporan dipilih
  const garis = (data.seri ? GARIS : GARIS.slice(0, 1)).map((g) =>
    g.kode === "undang" && tagBt ? { ...g, kunci: bt, label: `Peserta ${tagBt}` } : { ...g, kunci: g.kode });
  const basisDari = (kode: string): Basis => data.pembagi?.[kode] ?? (kode === "lp" ? "pks" : "salur1");
  const pembagiDari = (g: string, b: Basis): Seri => {
    const x = data.seri?.[`${ang}|${g}`];
    return x ? x.basis[b] : !data.seri && !ang && !g ? data.basis[b] : kosong;
  };
  const hitung = (k: Timeline["komponen"][number], g: string) => {
    const b = basisDari(k.kode);
    const x = data.seri?.[`${ang}|${g}`];
    const v = x ? x.komponen[k.kode]?.[b] ?? kosong : !data.seri && !ang && !g ? k[b] : kosong;
    const pb = pembagiDari(g, b);
    const p = v.map((n, i) => (n == null || !pb[i] ? null : (n / pb[i]!) * 100));
    return { v, pb, p };
  };
  const bulan = data.minggu.filter((_, i) => i % 4 === 0).map((m) => m.bulan);

  // Baris intervensi: bawaan + nama intervensi baru dari kegiatan. Kode baris baru = namanya.
  const kodeDari = (nama: string) =>
    AKSI.find((a) => a.label.toLowerCase() === nama.trim().toLowerCase())?.kode ?? nama.trim();
  const keg = data.kegiatan ?? [];
  const aksi = [...AKSI, ...[...new Set(keg.map((k) => kodeDari(k.intervensi)))]
    .filter((k) => !AKSI.some((a) => a.kode === k)).map((k) => ({ kode: k, label: k }))];
  const baris = [...urut.filter((k) => aksi.some((a) => a.kode === k)), ...aksi.map((a) => a.kode).filter((k) => !urut.includes(k))];
  const perBaris = (kode: string): Isi[][] | undefined => {
    const dariKeg = keg.filter((k) => kodeDari(k.intervensi) === kode);
    const bawaan = data.intervensi?.[kode];
    if (!dariKeg.length) return bawaan;
    return data.minggu.map((m, i) => [...(bawaan?.[i] ?? []),
      ...dariKeg.filter((k) => k.mulai <= m.selesai && k.selesai >= m.mulai)
        .map((k) => ({ kode: "", nama: k.kegiatan, mulai: k.mulai, selesai: k.selesai }))]);
  };
  const namaBaru = form.intervensi === "__baru" ? form.baru.trim() : form.intervensi;

  return (
    <div className={d.page}>
      <div className={d.head}>
        <div>
          <h1>Timeline</h1>
          <p className={s.sub}>Kumulatif sampai hari Minggu tiap pekan · data per {new Date(data.data_per).toLocaleString("id-ID",
            { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</p>
        </div>
        <div className={s.pilih}>
          {data.seri && (
            <>
              <label>Angkatan
                <select value={ang} onChange={(e) => setAng(e.target.value)}>
                  <option value="">Semua (1–3)</option>
                  {(data.angkatan ?? []).map((a) => <option key={a} value={a}>Angkatan {a}</option>)}
                </select>
              </label>
              {!!data.bimtek?.length && (
                <label>Bimtek Pelaporan
                  <select value={bt} onChange={(e) => setBt(e.target.value)}>
                    <option value="">Semua peserta</option>
                    {data.bimtek.map((b) => <option key={b.kode} value={b.kode}>{b.tag}</option>)}
                  </select>
                </label>
              )}
            </>
          )}
        </div>
      </div>

      <section className={d.card}>
        <div className={d.cardHead}>
          <h2>Timeline per komponen LK</h2>
          <span>Angkatan 1–3 · pembagi Lap. Pendahuluan = sudah PKS, lainnya = sudah salur tahap 1 · arahkan kursor ke grafik untuk detail</span>
        </div>
        <ul className={s.legenda}>
          {garis.map((g) => <li key={g.kode}><i style={{ background: g.kode === "undang" ? `repeating-linear-gradient(90deg, ${g.warna} 0 5px, transparent 5px 8px)` : g.warna }} />{g.label}</li>)}
        </ul>
        <div className={s.kartu}>
        <div className={s.grid}>
          <div className={`${s.sudut} ${s.atas1}`}><b>Bulan</b><small>2026</small></div>
          {bulan.map((b) => <div key={b} className={s.bulan}>{b}</div>)}
          <div className={`${s.sudut} ${s.atas2}`}><b>Minggu</b><small>Senin–Minggu · tgl Senin</small></div>
          {data.minggu.map((m) => (
            <div key={m.mulai} className={s.minggu} title={`${tgl(m.mulai)} – ${tgl(m.selesai)}`}>
              {m.w}<small>{tgl(m.mulai)}</small>
            </div>
          ))}

          {data.komponen.map((k) => {
            const per = garis.map((g) => ({ ...g, ...hitung(k, g.kunci) }));
            const titikDari = (p: (number | null)[]) =>
              p.map((v, i) => (v == null ? null : { x: ((i + 0.5) / 12) * 100, y: 100 - v, v, i })).filter((t) => t !== null);
            const utama = titikDari(per[0].p);
            const akhir = utama[utama.length - 1];
            const h = hover?.kode === k.kode ? hover.i : null;
            return (
              <div key={k.kode} className={s.baris}>
                <div className={s.label}>
                  <b>{k.label}</b>
                  {akhir && <span>{persen(akhir.v)} · {angka(per[0].v[akhir.i]!)} sekolah</span>}
                </div>
                <div className={s.plot} onMouseLeave={() => setHover(null)}>
                  {h !== null && <span className={s.sorot} style={{ left: `${(h / 12) * 100}%` }} />}
                  <span className={s.y100}>100%</span><span className={s.y0}>0</span>
                  <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                    <line x1="0" x2="100" y1="50" y2="50" className={s.bantu} />
                    {[...per].sort((a, b) => URUT_GARIS.indexOf(a.kode) - URUT_GARIS.indexOf(b.kode)).map((g) => (
                      <polyline key={g.kode} points={titikDari(g.p).map((t) => `${t.x},${t.y}`).join(" ")} className={s.garis}
                        style={{ stroke: g.warna, strokeDasharray: g.kode === "undang" ? "5 4" : undefined }} />
                    ))}
                  </svg>
                  {[...per].reverse().map((g) => titikDari(g.p).map((t) => (
                    <span key={`${g.kode}${t.i}`} className={`${s.titik} ${h === t.i ? s.aktif : ""}`}
                      style={{ left: `${t.x}%`, top: `calc(18px + (100% - 32px) * ${t.y / 100})`, background: g.warna }}>
                      {g.kode === "" && <em>{persen(t.v)}</em>}
                    </span>
                  )))}
                  {utama.map((t) => (
                    <span key={t.i} className={s.zona} style={{ left: `${(t.i / 12) * 100}%` }} tabIndex={0}
                      aria-label={`${data.minggu[t.i].bulan} ${data.minggu[t.i].w}: ${per.map((g) =>
                        `${g.label} ${g.p[t.i] == null ? "–" : persen(g.p[t.i]!)}`).join(", ")}`}
                      onMouseEnter={() => setHover({ kode: k.kode, i: t.i })} onFocus={() => setHover({ kode: k.kode, i: t.i })}
                      onBlur={() => setHover(null)} />
                  ))}
                  {h !== null && per[0].p[h] != null && (() => {
                    const m = data.minggu[h];
                    const kanan = h < 6;
                    return (
                      <div className={s.tip} role="tooltip"
                        style={kanan ? { left: `calc(${((h + 1) / 12) * 100}% + 6px)` } : { right: `calc(${((12 - h) / 12) * 100}% + 6px)` }}>
                        <header>{m.bulan} {m.w} · {tgl(m.mulai)} – {tgl(m.selesai)}</header>
                        <dl className={s.tipGaris}>
                          {per.map((g) => (
                            <Fragment key={g.kode}>
                              <dt><i style={{ background: g.warna }} />{g.label}</dt>
                              <dd>{g.p[h] == null ? "–" : persen(g.p[h]!)}
                                <small>{g.v[h] == null || g.pb[h] == null ? "" : `${angka(g.v[h]!)} / ${angka(g.pb[h]!)}`}</small></dd>
                            </Fragment>
                          ))}
                        </dl>
                      </div>
                    );
                  })()}
                </div>
              </div>
            );
          })}

          <div className={`${s.sudut} ${s.intHead}`}><b>Intervensi</b><small>seret baris untuk menukar</small></div>
          <div className={s.intJudul}>Kegiatan yang berjalan tiap minggu</div>
          {baris.map((kode, idx) => {
            const a = aksi.find((x) => x.kode === kode)!;
            const per = perBaris(kode);
            return (
              <div key={kode} className={`${s.baris} ${seret === kode ? s.diseret : ""}`}
                onDragOver={(e) => { if (seret) e.preventDefault(); }}
                onDrop={(e) => { e.preventDefault(); if (seret && seret !== kode) pindah(seret, idx, baris); setSeret(null); }}>
                <div className={s.intLabel} draggable onDragStart={(e) => { setSeret(kode); e.dataTransfer.effectAllowed = "move"; }}
                  onDragEnd={() => setSeret(null)}>
                  <span className={s.pegangan} aria-hidden="true">⋮⋮</span>
                  <span className={s.intNama}>{a.label}{!per && <small>Belum ada data</small>}</span>
                  <span className={s.geser}>
                    <button type="button" disabled={idx === 0} onClick={() => pindah(kode, idx - 1, baris)} aria-label={`Naikkan ${a.label}`}>▲</button>
                    <button type="button" disabled={idx === baris.length - 1} onClick={() => pindah(kode, idx + 1, baris)} aria-label={`Turunkan ${a.label}`}>▼</button>
                  </span>
                </div>
                {data.minggu.map((m, i) => {
                  const isi = per?.[i] ?? [];
                  return (
                    <div key={m.mulai} className={`${s.intSel} ${per ? "" : s.intKosong}`}>
                      {isi.length > 0 && (
                        <span className={s.cek} tabIndex={0}
                          title={isi.map((x) => `${x.nama} · ${tgl(x.mulai)} – ${tgl(x.selesai)}`).join("\n")}>
                          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.5l3 3 6-7" /></svg>
                          <small>{isi.map((x) => x.kode).filter(Boolean).join(", ") || (isi.length > 1 ? `${isi.length}×` : "")}</small>
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>
        </div>
        {data.bisa_ubah && (
          <details className={l.wajib}>
            <summary>Kelola kegiatan intervensi ({keg.length})</summary>
            <form className={s.form} onSubmit={async (e) => {
              e.preventDefault();
              const ok = await ubah(() => post("/api/dashboard/timeline/kegiatan", {
                intervensi: namaBaru, kegiatan: form.kegiatan, mulai: form.mulai, selesai: form.selesai || form.mulai }));
              if (ok) setForm((f) => ({ ...f, baru: "", kegiatan: "", mulai: "", selesai: "" }));
            }}>
              <label>Baris intervensi
                <select value={form.intervensi} onChange={(e) => setForm({ ...form, intervensi: e.target.value })}>
                  {aksi.filter((a) => a.kode !== "bimtek").map((a) => <option key={a.kode} value={a.label}>{a.label}</option>)}
                  <option value="__baru">+ Baris baru…</option>
                </select>
              </label>
              {form.intervensi === "__baru" && (
                <label>Nama baris baru
                  <input value={form.baru} maxLength={80} required onChange={(e) => setForm({ ...form, baru: e.target.value })} />
                </label>
              )}
              <label className={s.lebar}>Kegiatan
                <input value={form.kegiatan} maxLength={160} placeholder="mis. Weekly meeting PIC"
                  onChange={(e) => setForm({ ...form, kegiatan: e.target.value })} />
              </label>
              <label>Mulai
                <input type="date" value={form.mulai} required onChange={(e) => setForm({ ...form, mulai: e.target.value })} />
              </label>
              <label>Selesai
                <input type="date" value={form.selesai} min={form.mulai || undefined}
                  onChange={(e) => setForm({ ...form, selesai: e.target.value })} />
              </label>
              <button type="submit" disabled={simpan.jalan || !namaBaru || !form.mulai}>{simpan.jalan ? "Menyimpan…" : "Tambah"}</button>
            </form>
            {simpan.error && <Notice tone="bad" title="Gagal menyimpan">{simpan.error}</Notice>}
            {keg.length > 0 && (
              <div className={l.tabelWrap}>
                <table className={l.tabel}>
                  <thead><tr><th>Intervensi</th><th>Kegiatan</th><th>Tanggal</th><th /></tr></thead>
                  <tbody>
                    {[...keg].sort((a, b) => a.mulai.localeCompare(b.mulai)).map((k) => (
                      <tr key={k.id || `${k.intervensi}${k.mulai}${k.kegiatan}`}>
                        <td>{k.intervensi}</td>
                        <td>{k.kegiatan}</td>
                        <td>{tgl(k.mulai)}{k.selesai !== k.mulai && ` – ${tgl(k.selesai)}`}</td>
                        <td>{k.id && (
                          <button type="button" className={s.hapus} disabled={simpan.jalan}
                            onClick={() => void ubah(() => api(`/api/dashboard/timeline/kegiatan/${k.id}`, { method: "DELETE" }))}>
                            Hapus
                          </button>
                        )}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p className={s.catatan}>Disimpan di tab &quot;Intervensi Timeline&quot; di LK; bisa juga diubah langsung di sheet.</p>
          </details>
        )}
        <details className={l.wajib}>
          <summary>Lihat sebagai tabel</summary>
          <div className={l.tabelWrap}>
            <table className={l.tabel}>
              <thead><tr><th>Komponen</th>{data.minggu.map((m) => <th key={m.mulai}>{m.bulan} {m.w}</th>)}</tr></thead>
              <tbody>
                {data.komponen.flatMap((k) => garis.map((g) => {
                  const { v, pb } = hitung(k, g.kunci);
                  return (
                    <tr key={`${k.kode}${g.kode}`}>
                      <td>{k.label} · {g.label}</td>
                      {v.map((n, i) => (
                        <td key={i} className={l.num}>
                          {n == null || !pb[i] ? "–" : `${angka(n)} / ${angka(pb[i]!)} (${persen((n / pb[i]!) * 100)})`}
                        </td>
                      ))}
                    </tr>
                  );
                }))}
              </tbody>
            </table>
          </div>
        </details>
      </section>

      <p className={s.catatan}>
        Hanya angkatan 1–3. Diundang = peserta Bimtek Pelaporan yang sudah dijadwalkan (Lap 5 belum dihitung sampai jadwalnya diisi); tidak diundang = sisanya.
        Satu pekan = Senin–Minggu; W1 = Senin pertama tiap bulan. Tanggal per sekolah diambil yang paling awal dari semua file
        export ({data.file.length} file), jadi kirim ulang setelah revisi tidak menggeser minggunya. Laporan Mingguan,
        Bulanan, BKU, BPP, dan progres fisik tidak punya riwayat tanggal di export, jadi tidak ditampilkan.
      </p>
    </div>
  );
}
