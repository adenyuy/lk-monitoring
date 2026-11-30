"use client";

import { useEffect, useState } from "react";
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
  /** Seri per filter "<angkatan>|<kode bimtek>" ("" = semua, bimtek "-" = bukan peserta). */
  seri?: Record<string, { basis: Record<Basis, Seri>; komponen: Record<string, Record<Basis, Seri>> }>;
  angkatan?: string[];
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

const BASIS: { kode: Basis; label: string }[] = [
  { kode: "pks", label: "Sudah PKS" },
  { kode: "salur1", label: "Sudah salur tahap 1" },
];

const angka = (n: number) => n.toLocaleString("id-ID");
const persen = (p: number) => `${p.toLocaleString("id-ID", { maximumFractionDigits: 1 })}%`;
const tgl = (t: string) => new Date(t).toLocaleDateString("id-ID", { day: "numeric", month: "short" });

/** Timeline mingguan (Senin–Minggu) Sep–Nov: persen sekolah yang sudah kirim/direviu tiap komponen LK. */
export function TimelineView() {
  const [data, setData] = useState<Timeline | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [basis, setBasis] = useState<Basis>("pks");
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

  // Seri sesuai filter; kombinasi tanpa sekolah = kosong. JSON lama (tanpa seri) hanya punya "semua".
  const kunci = `${ang}|${bt}`;
  const seri = data.seri?.[kunci];
  const kosong: Seri = data.minggu.map(() => null);
  const pembagi = seri ? seri.basis[basis] : kunci === "|" ? data.basis[basis] : kosong;
  const nilai = (k: Timeline["komponen"][number]): Seri =>
    seri ? seri.komponen[k.kode]?.[basis] ?? kosong : kunci === "|" ? k[basis] : kosong;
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
                  <option value="">Semua</option>
                  {(data.angkatan ?? []).map((a) => <option key={a} value={a}>Angkatan {a}</option>)}
                </select>
              </label>
              <label>Bimtek Pelaporan
                <select value={bt} onChange={(e) => setBt(e.target.value)}>
                  <option value="">Semua</option>
                  {(data.bimtek ?? []).map((b) => <option key={b.kode} value={b.kode}>{b.tag}</option>)}
                  <option value="-">Bukan peserta</option>
                </select>
              </label>
            </>
          )}
          <label>Pembagi
            <select value={basis} onChange={(e) => setBasis(e.target.value as Basis)}>
              {BASIS.map((b) => <option key={b.kode} value={b.kode}>{b.label}</option>)}
            </select>
          </label>
        </div>
      </div>

      <section className={d.card}>
        <div className={d.cardHead}>
          <h2>Timeline per komponen LK</h2>
          <span>Pembagi: {BASIS.find((b) => b.kode === basis)!.label} · arahkan kursor ke grafik untuk detail</span>
        </div>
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
            const p = nilai(k).map((v, i) => (v == null || !pembagi[i] ? null : (v / pembagi[i]!) * 100));
            const titik = p.map((v, i) => (v == null ? null : { x: ((i + 0.5) / 12) * 100, y: 100 - v, v, i })).filter((t) => t !== null);
            const akhir = titik[titik.length - 1];
            const h = hover?.kode === k.kode ? hover.i : null;
            return (
              <div key={k.kode} className={s.baris}>
                <div className={s.label}>
                  <b>{k.label}</b>
                  {akhir && <span>{persen(akhir.v)} · {angka(nilai(k)[akhir.i]!)} sekolah</span>}
                </div>
                <div className={s.plot} onMouseLeave={() => setHover(null)}>
                  {h !== null && <span className={s.sorot} style={{ left: `${(h / 12) * 100}%` }} />}
                  <span className={s.y100}>100%</span><span className={s.y0}>0</span>
                  <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                    <line x1="0" x2="100" y1="50" y2="50" className={s.bantu} />
                    <polyline points={titik.map((t) => `${t.x},${t.y}`).join(" ")} className={s.garis} />
                  </svg>
                  {titik.map((t) => (
                    <span key={t.i} className={`${s.titik} ${h === t.i ? s.aktif : ""}`}
                      style={{ left: `${t.x}%`, top: `calc(18px + (100% - 32px) * ${t.y / 100})` }}>
                      <em>{persen(t.v)}</em>
                    </span>
                  ))}
                  {titik.map((t) => (
                    <span key={t.i} className={s.zona} style={{ left: `${(t.i / 12) * 100}%` }} tabIndex={0}
                      aria-label={`${data.minggu[t.i].bulan} ${data.minggu[t.i].w}: ${persen(t.v)}`}
                      onMouseEnter={() => setHover({ kode: k.kode, i: t.i })} onFocus={() => setHover({ kode: k.kode, i: t.i })}
                      onBlur={() => setHover(null)} />
                  ))}
                  {h !== null && p[h] != null && (() => {
                    const m = data.minggu[h];
                    const v = nilai(k)[h]!, lalu = h > 0 ? nilai(k)[h - 1] : null;
                    const poin = h > 0 && p[h - 1] != null ? p[h]! - p[h - 1]! : null;
                    const kanan = h < 6;
                    return (
                      <div className={s.tip} role="tooltip"
                        style={kanan ? { left: `calc(${((h + 1) / 12) * 100}% + 6px)` } : { right: `calc(${((12 - h) / 12) * 100}% + 6px)` }}>
                        <header>{m.bulan} {m.w} · {tgl(m.mulai)} – {tgl(m.selesai)}</header>
                        <div className={s.tipUtama}>
                          <b>{persen(p[h]!)}</b>
                          {poin !== null && Math.abs(poin) >= 0.05 && (
                            <span className={poin > 0 ? l.naikT : l.turunT}>{poin > 0 ? "▲" : "▼"} {Math.abs(poin).toFixed(1).replace(".", ",")} poin</span>
                          )}
                        </div>
                        <dl>
                          <dt>{k.label}</dt><dd>{angka(v)} sekolah</dd>
                          <dt>Pembagi ({BASIS.find((b) => b.kode === basis)!.label.toLowerCase().replace("pks", "PKS")})</dt><dd>{angka(pembagi[h]!)}</dd>
                          <dt>Belum</dt><dd>{angka(pembagi[h]! - v)}</dd>
                          {lalu != null && <><dt>Tambah minggu ini</dt><dd>+{angka(v - lalu)}</dd></>}
                        </dl>
                        {poin !== null && poin < 0 && pembagi[h - 1] != null && pembagi[h]! > pembagi[h - 1]! && (
                          <p>Persen turun karena pembagi naik {angka(pembagi[h]! - pembagi[h - 1]!)} sekolah.</p>
                        )}
                      </div>
                    );
                  })()}
                </div>
              </div>
            );
          })}

          <div className={s.label}><b>Pembagi</b><span>{BASIS.find((b) => b.kode === basis)!.label}</span></div>
          {pembagi.map((v, i) => <div key={i} className={s.pembagi}>{v == null ? "–" : angka(v)}</div>)}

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
                {data.komponen.map((k) => (
                  <tr key={k.kode}>
                    <td>{k.label}</td>
                    {nilai(k).map((v, i) => (
                      <td key={i} className={l.num}>
                        {v == null || !pembagi[i] ? "–" : `${angka(v)} / ${angka(pembagi[i]!)} (${persen((v / pembagi[i]!) * 100)})`}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>

      <p className={s.catatan}>
        Satu pekan = Senin–Minggu; W1 = Senin pertama tiap bulan. Tanggal per sekolah diambil yang paling awal dari semua file
        export ({data.file.length} file), jadi kirim ulang setelah revisi tidak menggeser minggunya. Laporan Mingguan,
        Bulanan, BKU, BPP, dan progres fisik tidak punya riwayat tanggal di export, jadi tidak ditampilkan.
      </p>
    </div>
  );
}
