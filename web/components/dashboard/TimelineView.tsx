"use client";

import { Fragment, useEffect, useRef, useState, type CSSProperties } from "react";
import { api, ApiError, post, upload } from "@/lib/api";
import { Notice, Spinner } from "@/components/ui";
import d from "./dashboard.module.css";
import s from "./timeline.module.css";

/** [persen, pembilang, pembagi] satu minggu; null = minggu belum berjalan. */
type Titik = [number | null, number | null, number | null];
/** Data dari server: jumlah sekolah per kurva per angkatan, per komponen per minggu [pembilang, pembagi]. */
type Mentah = Omit<Timeline, "kurva" | "dampak"> & {
  angkatan: string[];
  kurva: Record<string, Record<string, [number | null, number | null][][]>>;
};
/** Tampilan: angkatan terpilih sudah dijumlah, persen dihitung. */
type Timeline = {
  minggu: { ke: number; label: string; senin: string }[];
  komponen: { no: number; label: string; pembagi: string }[];
  /** Per kurva: per komponen (urut `komponen`) per minggu. */
  kurva: Record<string, { k: Titik[][] }>;
  bimtek: { pin: string; ke: number }[];
  intervensi: { ke: number; nama: string; catatan: string | null }[];
  dampak: Dampak[];
  ditarik: string | null;
  file: string;
  dibuat: string;
  /** Kegiatan intervensi yang diinput (tab Intervensi Timeline di LK). */
  kegiatan?: { intervensi: string; kegiatan: string; mulai: string; selesai: string; id: string }[];
  bisa_ubah?: boolean;
};
type Dampak = {
  pin: string; ke: number; intervensi: string; minggu_intervensi: string; no_komponen: number;
  laju_sebelum: number | null; laju_sesudah: number | null;
  laju_tidak_diundang_sebelum: number | null; laju_tidak_diundang_sesudah: number | null;
  dampak_poin_per_minggu: number | null; intervensi_lain_di_jendela: string | null; keterangan: string | null;
};
/** Isi satu sel intervensi: dari file data (terkunci) atau dari tab Intervensi Timeline di LK (punya id). */
type Isi = { kode: string; nama: string; id?: string; file?: boolean };

// Baris tabel intervensi bawaan. Bimtek dari Query 2; lainnya dari Query 3 (nama baru ikut jadi baris).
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

const OVERALL = "Overall", DIUNDANG = "Diundang Bimtek (semua tahap)", TIDAK = "Tidak Diundang Bimtek";
// Tiga garis: biru semua, hijau diundang (putus-putus), merah tidak diundang. Lolos cek CVD all-pairs (merah-hijau ΔE 8,3:
// batas bawah, aman karena garis diundang putus-putus + legenda + tabel)
const GARIS = [
  { kode: "", kurva: OVERALL, label: "Semua sekolah", warna: "#257de0" },
  { kode: "undang", kurva: DIUNDANG, label: "Diundang Bimtek Pelaporan", warna: "#008a17" },
  { kode: "tidak", kurva: TIDAK, label: "Tidak diundang bimtek", warna: "#ec4647" },
];
// Urutan gambar garis (terakhir = paling atas): garis peserta putus-putus di atas "semua" supaya tetap terlihat bila berimpit
const URUT_GARIS = ["tidak", "", "undang"];
const LONJAK = 0.2; // pembagi naik > 20% dalam seminggu = banyak sekolah baru masuk kurva
// Garis yang angka persennya ditulis di atas titik
const LABEL = [
  { kode: "", label: "Semua", garis: [""] },
  { kode: "undang", label: "Diundang", garis: ["undang"] },
  { kode: "tidak", label: "Tidak diundang", garis: ["tidak"] },
  { kode: "semua", label: "Ketiganya", garis: ["", "undang", "tidak"] },
];
// Singkatan penanda laju di grafik untuk intervensi selain bimtek
const singkat = (nama: string) => nama.split(/\s+/).map((w) => w[0]).join("").toUpperCase().slice(0, 3);

const angka = (n: number) => n.toLocaleString("id-ID");
const persen = (p: number) => `${p.toLocaleString("id-ID", { maximumFractionDigits: 1 })}%`;
const laju = (n: number | null) =>
  n == null ? "–" : `${n > 0 ? "+" : ""}${n.toLocaleString("id-ID", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}`;
const tgl = (t: string) => new Date(`${t}T00:00:00`).toLocaleDateString("id-ID", { day: "numeric", month: "short" });
const tambahHari = (t: string, n: number) => {
  const x = new Date(`${t}T00:00:00`);
  x.setDate(x.getDate() + n);
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
};

/** Jumlahkan angkatan terpilih (pembilang & pembagi dulu, baru dibagi) lalu hitung laju sebelum/sesudah tiap intervensi:
 *  jendela 2 minggu (awal = 3 minggu sebelum, titik tengah = minggu sebelum intervensi, akhir = minggu sesudahnya). */
function gabung(m: Mentah, ang: string[]): Timeline {
  const kurva: Timeline["kurva"] = {};
  for (const [nm, per] of Object.entries(m.kurva)) {
    const ada = ang.filter((a) => per[a]);
    if (!ada.length) continue;
    kurva[nm] = {
      k: m.komponen.map((_, c) => m.minggu.map((_, i) => {
        const isi = ada.map((a) => per[a][c][i]);
        if (isi.some(([v, pb]) => v == null || pb == null)) return [null, null, null] as Titik;
        const v = isi.reduce((t, x) => t + x[0]!, 0), pb = isi.reduce((t, x) => t + x[1]!, 0);
        return [pb ? (v / pb) * 100 : null, v, pb] as Titik;
      })),
    };
  }
  const idx = (ke: number) => m.minggu.findIndex((x) => x.ke === ke);
  const pct = (nm: string, c: number, i: number) => kurva[nm]?.k[c][i]?.[0] ?? null;
  const lajuDari = (nm: string, c: number, i: number) => {
    const a = pct(nm, c, i - 3), t = pct(nm, c, i - 1), z = pct(nm, c, i + 1);
    return [a == null || t == null ? null : (t - a) / 2, t == null || z == null ? null : (z - t) / 2];
  };
  const penanda = [
    ...m.bimtek.map((b) => ({ pin: b.pin, ke: b.ke, nama: `Bimtek Pelaporan ${b.pin.slice(1)}`, bimtek: true })),
    ...m.intervensi.map((v) => ({ pin: `P${v.ke}`, ke: v.ke, nama: v.nama, bimtek: false })),
  ];
  const dampak: Dampak[] = penanda.flatMap((p) => m.komponen.map((k, c) => {
    const i = idx(p.ke);
    const [ls, lz] = lajuDari(p.bimtek ? `Bimtek Pelaporan ${p.pin.slice(1)}` : OVERALL, c, i);
    const [ts, tz] = p.bimtek ? lajuDari(TIDAK, c, i) : [null, null];
    const dampak = ls == null || lz == null ? null
      : p.bimtek ? (ts == null || tz == null ? null : (lz - ls) - (tz - ts)) : lz - ls;
    const lain = penanda.filter((x) => x !== p && x.ke >= p.ke - 2 && x.ke <= p.ke + 1).map((x) => x.nama);
    const w = m.minggu[i];
    return {
      pin: p.pin, ke: p.ke, intervensi: p.nama, minggu_intervensi: w ? `${w.label} (${tgl(w.senin)})` : "",
      no_komponen: k.no, laju_sebelum: ls, laju_sesudah: lz, laju_tidak_diundang_sebelum: ts, laju_tidak_diundang_sesudah: tz,
      dampak_poin_per_minggu: dampak, intervensi_lain_di_jendela: lain.join("; ") || null,
      keterangan: lz == null ? "Belum ada data sesudah intervensi." : null,
    };
  }));
  return { ...m, kurva, dampak };
}

/** Timeline mingguan (Senin–Minggu) Agustus–Desember per komponen, dari workbook data tren aplikasi pusat. */
export function TimelineView({ online = false }: { online?: boolean }) {
  const [asli, setAsli] = useState<Mentah | null>(null);
  const [ang, setAng] = useState<string[] | null>(null); // null = bawaan (semua kecuali Angkatan 4)
  const [rentang, setRentang] = useState<{ dari: number | null; sampai: number | null }>({ dari: null, sampai: null });
  const [error, setError] = useState<{ status: number; pesan: string } | null>(null);
  const [bt, setBt] = useState("");
  const [hover, setHover] = useState<{ no: number; i: number } | null>(null);
  const [urut, setUrut] = useState(AKSI.map((a) => a.kode));
  const [seret, setSeret] = useState<string | null>(null);
  const [unggah, setUnggah] = useState<{ jalan: boolean; error?: string }>({ jalan: false });
  const [lbl, setLbl] = useState("");
  const [tandaLaju, setTandaLaju] = useState(true);
  const [tab, setTab] = useState(-1); // -1 = semua komponen, selain itu indeks komponen
  const [klik, setKlik] = useState<{ no: number; i: number } | null>(null);
  const [sel, setSel] = useState<{ kode: string; i: number } | null>(null); // sel intervensi yang popover-nya terbuka
  const [barisBaru, setBarisBaru] = useState<string[]>([]); // baris intervensi baru yang belum punya centang
  const [namaBaris, setNamaBaris] = useState("");
  const [menuBaris, setMenuBaris] = useState<string | null>(null); // kode baris yang menu edit-nya terbuka
  const [yakinHapus, setYakinHapus] = useState(false);
  const [simpan, setSimpan] = useState<{ jalan: boolean; error?: string }>({ jalan: false });

  const infoRef = useRef<HTMLDetailsElement>(null);
  // Popover laju & info ditutup dengan Escape; info juga ditutup bila klik di luar
  useEffect(() => {
    const tutup = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setKlik(null);
      if (infoRef.current) infoRef.current.open = false;
    };
    const luar = (e: MouseEvent) => {
      if (infoRef.current?.open && !infoRef.current.contains(e.target as Node)) infoRef.current.open = false;
    };
    addEventListener("keydown", tutup);
    addEventListener("click", luar);
    return () => { removeEventListener("keydown", tutup); removeEventListener("click", luar); };
  }, []);

  // Urutan baris intervensi diingat per browser
  useEffect(() => {
    try {
      const simpan = JSON.parse(localStorage.getItem(KUNCI_URUT) ?? "[]") as string[];
      // eslint-disable-next-line react-hooks/set-state-in-effect
      if (simpan.length) setUrut(simpan);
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

  const muat = () => api<Mentah>("/api/dashboard/timeline").then(setAsli);
  useEffect(() => {
    muat().catch((e) =>
      setError({ status: e instanceof ApiError ? e.status : 0, pesan: e instanceof Error ? e.message : String(e) }));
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

  const kirim = async (f: File) => {
    setUnggah({ jalan: true });
    try {
      await upload("/api/dashboard/timeline/file", f);
      await muat();
      setError(null);
      setUnggah({ jalan: false });
    } catch (e) {
      setUnggah({ jalan: false, error: e instanceof Error ? e.message : String(e) });
    }
  };
  const tombolUnggah = !online && (asli?.bisa_ubah || error?.status === 404) && (
    <label className={s.unggah}>
      <input type="file" accept=".xlsx" disabled={unggah.jalan}
        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void kirim(f); }} />
      {unggah.jalan ? <><Spinner /> Memeriksa file…</> : asli ? "Ganti data (.xlsx)" : "Unggah data (.xlsx)"}
    </label>
  );
  const galatUnggah = unggah.error && <Notice tone="bad" title="File ditolak">{unggah.error}</Notice>;

  if (error && !asli) {
    return (
      <div className={d.page}>
        <Notice tone={error.status === 404 ? "info" : "bad"} title="Timeline belum bisa ditampilkan">{error.pesan}</Notice>
        {tombolUnggah && <div>{tombolUnggah}</div>}
        {galatUnggah}
      </div>
    );
  }
  if (!asli) return <div className={d.loading}><Spinner label="Memuat" /> Memuat timeline…</div>;

  // Rentang minggu yang ditampilkan (bawaan: semua). Popover laju tetap memakai data penuh (indeks asli).
  const ke0 = rentang.dari ?? asli.minggu[0].ke, ke1 = rentang.sampai ?? asli.minggu.at(-1)!.ke;
  const awal = Math.max(0, asli.minggu.findIndex((m) => m.ke === Math.min(ke0, ke1)));
  const akhir = asli.minggu.findIndex((m) => m.ke === Math.max(ke0, ke1));
  // Angkatan 4 tidak ikut bawaan: belum ada yang diundang bimtek dan baru mulai, jadi menarik turun kurva pembanding
  const angPilih = ang ?? asli.angkatan.filter((a) => a !== "Angkatan 4");
  const penuh = gabung(asli, angPilih);
  const data: Timeline = {
    ...penuh, minggu: penuh.minggu.slice(awal, akhir + 1),
    kurva: Object.fromEntries(Object.entries(penuh.kurva).map(([k, v]) => [k, { k: v.k.map((x) => x.slice(awal, akhir + 1)) }])),
  };

  const n = data.minggu.length;
  const minggu = data.minggu.map((m) => {
    const [bulan, w] = m.label.split(" ");
    return { ...m, bulan, w, mulai: m.senin, selesai: tambahHari(m.senin, 6) };
  });
  const bulan = minggu.reduce<{ nama: string; span: number }[]>((a, m) => {
    if (a.at(-1)?.nama === m.bulan) a.at(-1)!.span++;
    else a.push({ nama: m.bulan, span: 1 });
    return a;
  }, []);
  // Garis oranye = semua sekolah diundang bimtek, atau satu tahap bila filter Bimtek Pelaporan dipilih
  const garis = GARIS.map((g) =>
    g.kode === "undang" && bt ? { ...g, kurva: `Bimtek Pelaporan ${bt.slice(1)}`, label: `Diundang ${bt}` } : g)
    .filter((g) => data.kurva[g.kurva]);
  const seri = (g: (typeof garis)[number], komp: number) => data.kurva[g.kurva].k[komp];
  const lonjakan = (g: (typeof garis)[number], komp: number, i: number) => {
    const sr = seri(g, komp), p = sr[i - 1]?.[2], b = sr[i]?.[2];
    return p != null && b != null && b - p > Math.max(50, p * LONJAK) ? b - p : null;
  };

  // Baris intervensi: bawaan + nama baru dari workbook (Query 3) dan tab Intervensi Timeline. Kode baris baru = namanya.
  const kodeDari = (nama: string) =>
    AKSI.find((a) => a.label.toLowerCase() === nama.trim().toLowerCase())?.kode ?? nama.trim();
  const keg = data.kegiatan ?? [];
  const aksi = [...AKSI, ...[...new Set([...data.intervensi.map((v) => kodeDari(v.nama)), ...keg.map((k) => kodeDari(k.intervensi)),
    ...barisBaru.map(kodeDari)])]
    .filter((k) => !AKSI.some((a) => a.kode === k)).map((k) => ({ kode: k, label: k }))];
  const baris = [...urut.filter((k) => aksi.some((a) => a.kode === k)), ...aksi.map((a) => a.kode).filter((k) => !urut.includes(k))];
  const perBaris = (kode: string): Isi[][] | undefined => {
    if (kode === "bimtek") {
      return data.bimtek.length ? minggu.map((m) => data.bimtek.filter((b) => b.ke === m.ke)
        .map((b) => ({ kode: b.pin, nama: `Bimtek Pelaporan ${b.pin.slice(1)}` }))) : undefined;
    }
    const dariFile = data.intervensi.filter((v) => kodeDari(v.nama) === kode);
    const dariKeg = keg.filter((k) => kodeDari(k.intervensi) === kode);
    if (!dariFile.length && !dariKeg.length) return undefined;
    return minggu.map((m) => [
      ...dariFile.filter((v) => v.ke === m.ke).map((v) => ({ kode: "", nama: v.nama + (v.catatan ? ` – ${v.catatan}` : ""), file: true })),
      ...dariKeg.filter((k) => k.mulai <= m.selesai && k.selesai >= m.mulai)
        .map((k) => ({ kode: "", nama: `${k.kegiatan} · ${tgl(k.mulai)}${k.selesai !== k.mulai ? ` – ${tgl(k.selesai)}` : ""}`, id: k.id })),
    ]);
  };
  const penanda = (i: number) => baris.flatMap((k) => perBaris(k)?.[i] ?? []).map((x) => x.nama);
  const bisaUbah = !!data.bisa_ubah && !online; // admin / petugas cutoff di aplikasi laptop
  const centang = (label: string, senin: string, on: boolean) =>
    ubah(() => post("/api/dashboard/timeline/ceklis", { intervensi: label, senin, centang: on }));
  const gaya = { "--n": n } as CSSProperties;
  const tampilLabel = LABEL.find((x) => x.kode === lbl)!.garis;
  // Laju sebelum/sesudah (Query 4) per minggu intervensi
  const mingguLaju = (r: Dampak) => data.minggu.findIndex((m) => m.ke === r.ke);
  const lajuDi = (komp: number, i: number) =>
    data.dampak.filter((r) => r.no_komponen === data.komponen[komp].no && mingguLaju(r) === i);

  return (
    <div className={d.page}>
      <div className={d.head}>
        <div>
          <h1>Timeline</h1>
          <p className={s.sub}>Kumulatif sampai hari Minggu tiap pekan{data.ditarik && ` · data ditarik ${data.ditarik}`}</p>
        </div>
        {tombolUnggah}
      </div>
      {galatUnggah}

      <div className={s.filter}>
        <div className={s.f}>
          <span>Periode</span>
          <div className={s.rentang}>
            <select value={ke0} aria-label="Dari minggu" onChange={(e) => setRentang({ ...rentang, dari: Number(e.target.value) })}>
              {asli.minggu.map((m) => <option key={m.ke} value={m.ke}>{m.label}</option>)}
            </select>
            <em>s.d.</em>
            <select value={ke1} aria-label="Sampai minggu" onChange={(e) => setRentang({ ...rentang, sampai: Number(e.target.value) })}>
              {asli.minggu.map((m) => <option key={m.ke} value={m.ke}>{m.label}</option>)}
            </select>
          </div>
        </div>
        <div className={s.f}>
          <span>Angkatan</span>
          <div className={`${s.seg} ${s.multi}`} role="group" aria-label="Angkatan (bisa pilih lebih dari satu)">
            {asli.angkatan.map((a) => {
              const on = angPilih.includes(a);
              return (
                <button key={a} type="button" aria-pressed={on} title={a}
                  onClick={() => { if (!on || angPilih.length > 1) { setAng(on ? angPilih.filter((x) => x !== a) : [...angPilih, a].sort()); setKlik(null); } }}>
                  <i aria-hidden="true">{on ? "✓" : "✕"}</i>{a.replace("Angkatan ", "")}
                </button>
              );
            })}
          </div>
        </div>
        <div className={s.f}>
          <span>Angka persen</span>
          <div className={s.seg} role="group" aria-label="Angka persen">
            {LABEL.map((x) => <button key={x.kode} type="button" aria-pressed={lbl === x.kode} onClick={() => setLbl(x.kode)}>{x.label}</button>)}
          </div>
        </div>
        {!!data.bimtek.length && (
          <div className={s.f}>
            <span>Bimtek Pelaporan</span>
            <div className={s.seg} role="group" aria-label="Bimtek Pelaporan">
              {[{ pin: "", label: "Semua" }, ...data.bimtek.map((b) => ({ pin: b.pin, label: b.pin }))].map((b) => (
                <button key={b.pin} type="button" aria-pressed={bt === b.pin} onClick={() => setBt(b.pin)}>{b.label}</button>
              ))}
            </div>
          </div>
        )}
        <div className={s.f}>
          <span title="Penanda intervensi (B1, WM, ...) di grafik">Penanda</span>
          <button type="button" className={s.saklar} role="switch" aria-checked={tandaLaju}
            onClick={() => { setTandaLaju(!tandaLaju); setKlik(null); }}>
            <i aria-hidden="true" />{tandaLaju ? "Tampil" : "Sembunyi"}
          </button>
        </div>
      </div>

      <div className={s.tabs} role="tablist" aria-label="Komponen">
        {[{ no: -1, label: "Semua komponen" }, ...data.komponen.map((k, i) => ({ no: i, label: k.label }))].map((t) => (
          <button key={t.no} type="button" role="tab" aria-selected={tab === t.no}
            onClick={() => { setTab(t.no); setKlik(null); setHover(null); }}>{t.label}</button>
        ))}
      </div>

      <section className={d.card}>
        <div className={d.cardHead}>
          <div className={s.judulInfo}>
            <h2>Timeline per komponen LK</h2>
            <details className={s.info} ref={infoRef}>
              <summary aria-label="Informasi timeline">i</summary>
              <div className={s.infoIsi}>
                <b>Tentang timeline ini</b>
                <ul>
                  <li>Angkatan sesuai filter (bawaan tanpa Angkatan 4: belum ada yang diundang bimtek dan baru mulai). Kumulatif sampai hari Minggu tiap pekan.</li>
                  <li>Persen gabungan angkatan = jumlah sekolah dijumlah dulu, baru dibagi.</li>
                  <li>Pembagi Lap. Pendahuluan = sekolah sudah PKS.</li>
                  <li>Pembagi Mingguan/Bulanan (komplit) = sekolah dinilai (punya laporan lewat batas).</li>
                  <li>Pembagi lainnya = sekolah sudah salur tahap 1.</li>
                  <li>Arahkan kursor ke grafik untuk detail; klik penanda (B1, WM, …) untuk kenaikan sebelum vs sesudah intervensi.</li>
                </ul>
              </div>
            </details>
          </div>
        </div>
        <ul className={s.legenda}>
          {garis.map((g) => <li key={g.kode}><i style={{ background: g.kode === "undang" ? `repeating-linear-gradient(90deg, ${g.warna} 0 5px, transparent 5px 8px)` : g.warna }} />{g.label}</li>)}
        </ul>
        <div className={s.kartu}>
        <div className={s.grid} style={gaya}>
          <div className={`${s.sudut} ${s.atas1}`}><b>Bulan</b><small>2026</small></div>
          {bulan.map((b) => <div key={b.nama} className={s.bulan} style={{ gridColumn: `span ${b.span}` }}>{b.nama}</div>)}
          <div className={`${s.sudut} ${s.atas2}`}><b>Minggu</b><small>Senin–Minggu · tgl Senin</small></div>
          {minggu.map((m) => (
            <div key={m.mulai} className={s.minggu} title={`${tgl(m.mulai)} – ${tgl(m.selesai)}`}>
              {m.w}<small>{tgl(m.mulai)}</small>
            </div>
          ))}

          {data.komponen.map((k, komp) => (tab === -1 || tab === komp) && (() => {
            const per = garis.map((g) => {
              const sr = seri(g, komp);
              return { ...g, p: sr.map((v) => v[0]), v: sr.map((v) => v[1]), pb: sr.map((v) => v[2]) };
            });
            const titikDari = (p: (number | null)[]) =>
              p.map((v, i) => (v == null ? null : { x: ((i + 0.5) / n) * 100, y: 100 - v, v, i })).filter((t) => t !== null);
            const utama = titikDari(per[0].p);
            const akhir = utama[utama.length - 1];
            const h = hover?.no === k.no ? hover.i : null;
            return (
              <div key={k.no} className={s.baris}>
                <div className={s.label}>
                  <b>{k.label}</b>
                  {akhir && <span>{persen(akhir.v)} · {angka(per[0].v[akhir.i] ?? 0)} sekolah</span>}
                </div>
                <div className={`${s.plot} ${tab === komp ? s.plotBesar : ""}`} onMouseLeave={() => setHover(null)}
                  style={h !== null || klik?.no === k.no ? { zIndex: 1 } : undefined}>
                  {h !== null && <span className={s.sorot} style={{ left: `${(h / n) * 100}%` }} />}
                  <span className={s.y100}>100%</span><span className={s.y0}>0</span>
                  {tab === komp && [20, 40, 60, 80].map((v) => (
                    <span key={v} className={s.yBantu} style={{ top: `calc(18px + (100% - 32px) * ${1 - v / 100})` }}>{v}%</span>
                  ))}
                  <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                    {(tab === komp ? [20, 40, 60, 80] : [50]).map((v) => <line key={v} x1="0" x2="100" y1={v} y2={v} className={s.bantu} />)}
                    {[...per].sort((a, b) => URUT_GARIS.indexOf(a.kode) - URUT_GARIS.indexOf(b.kode)).map((g) => (
                      <polyline key={g.kode} points={titikDari(g.p).map((t) => `${t.x},${t.y}`).join(" ")} className={s.garis}
                        style={{ stroke: g.warna, strokeDasharray: g.kode === "undang" ? "5 4" : undefined }} />
                    ))}
                  </svg>
                  {[...per].reverse().map((g) => titikDari(g.p).map((t) => (
                    <span key={`${g.kode}${t.i}`} className={`${s.titik} ${h === t.i ? s.aktif : ""}`}
                      style={{ left: `${t.x}%`, top: `calc(18px + (100% - 32px) * ${t.y / 100})`, background: g.warna }}>
                      {tampilLabel.includes(g.kode) && <em>{persen(t.v)}</em>}
                    </span>
                  )))}
                  {utama.map((t) => {
                    const ada = lajuDi(komp, t.i).length > 0;
                    return (
                      <span key={t.i} className={`${s.zona} ${ada ? s.bisaKlik : ""}`} style={{ left: `${(t.i / n) * 100}%` }} tabIndex={0}
                        aria-label={`${minggu[t.i].bulan} ${minggu[t.i].w}: ${per.map((g) =>
                          `${g.label} ${g.p[t.i] == null ? "–" : persen(g.p[t.i]!)}`).join(", ")}`}
                        onMouseEnter={() => setHover({ no: k.no, i: t.i })} onFocus={() => setHover({ no: k.no, i: t.i })}
                        onBlur={() => setHover(null)}
                        onClick={ada ? () => setKlik(klik?.no === k.no && klik.i === t.i ? null : { no: k.no, i: t.i }) : undefined} />
                    );
                  })}
                  {/* Penanda minggu intervensi: klik untuk laju sebelum vs sesudah */}
                  {tandaLaju && minggu.map((_, i) => {
                    const r = lajuDi(komp, i);
                    if (!r.length) return null;
                    const buka = klik?.no === k.no && klik.i === i;
                    return (
                      <button key={i} type="button" className={`${s.laju} ${buka ? s.lajuBuka : ""}`}
                        style={{ left: `${((i + 0.5) / n) * 100}%` }} aria-expanded={buka}
                        aria-label={`Laju sebelum vs sesudah ${r.map((x) => x.intervensi).join(", ")}`}
                        onClick={() => setKlik(buka ? null : { no: k.no, i })}>
                        {r.map((x) => (x.pin.startsWith("B") ? x.pin : singkat(x.intervensi))).join("·")}
                      </button>
                    );
                  })}
                  {klik?.no === k.no && (
                    <LajuPopover data={penuh} komp={komp} i={klik.i + awal} rows={lajuDi(komp, klik.i)}
                      gaya={klik.i < n / 2 ? { left: `calc(${((klik.i + 1) / n) * 100}% + 6px)` } : { right: `calc(${((n - klik.i) / n) * 100}% + 6px)` }}
                      onTutup={() => setKlik(null)} />
                  )}
                  {h !== null && klik?.no !== k.no && per[0].p[h] != null && (() => {
                    const m = minggu[h];
                    const kanan = h < n / 2;
                    return (
                      <div className={s.tip} role="tooltip"
                        style={kanan ? { left: `calc(${((h + 1) / n) * 100}% + 6px)` } : { right: `calc(${((n - h) / n) * 100}% + 6px)` }}>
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
                        {per.map((g) => [g, lonjakan(g, komp, h)] as const).filter(([, j]) => j).map(([g, j]) => (
                          <p key={g.kode}>+{angka(j!)} sekolah baru masuk pembagi {g.label.toLowerCase()}: persen bisa turun walau yang mengirim naik</p>
                        ))}
                        {penanda(h).map((t) => <p key={t} className={s.tipPin}>▸ {t}</p>)}
                      </div>
                    );
                  })()}
                </div>
              </div>
            );
          })())}

          <div className={`${s.sudut} ${s.intHead}`}><b>Intervensi</b><small>seret baris untuk menukar</small></div>
          <div className={s.intJudul}>Kegiatan tiap minggu</div>
          {baris.map((kode, idx) => {
            const a = aksi.find((x) => x.kode === kode)!;
            const per = perBaris(kode);
            return (
              <div key={kode} className={`${s.baris} ${seret === kode ? s.diseret : ""}`}
                onDragOver={(e) => { if (seret) e.preventDefault(); }}
                onDrop={(e) => { e.preventDefault(); if (seret && seret !== kode) pindah(seret, idx, baris); setSeret(null); }}>
                <div className={s.intLabel} draggable onDragStart={(e) => { setSeret(kode); e.dataTransfer.effectAllowed = "move"; }}
                  onDragEnd={() => setSeret(null)} style={menuBaris === kode ? { zIndex: 7 } : undefined}>
                  <span className={s.pegangan} aria-hidden="true">⋮⋮</span>
                  <span className={s.intNama}>{a.label}{!per && <small>Belum ada data</small>}</span>
                  {bisaUbah && kode !== "bimtek" && (
                    <button type="button" className={s.editBaris} aria-label={`Ubah baris ${a.label}`} aria-expanded={menuBaris === kode}
                      onClick={() => { setMenuBaris(menuBaris === kode ? null : kode); setYakinHapus(false); setSel(null); }}>
                      <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M11 2.5l2.5 2.5L6 12.5H3.5V10z" /></svg>
                    </button>
                  )}
                  {menuBaris === kode && (() => {
                    const lokal = barisBaru.some((x) => x.toLowerCase() === a.label.toLowerCase());
                    const adaLk = keg.some((k) => k.intervensi.toLowerCase() === a.label.toLowerCase());
                    const bawaan = AKSI.some((x) => x.kode === kode);
                    const tutup = () => { setMenuBaris(null); setYakinHapus(false); };
                    return (
                      <div className={`${s.menuBaris} ${idx > baris.length / 2 ? s.menuAtas : ""}`} role="dialog" aria-label={`Ubah baris ${a.label}`} draggable={false}
                        onDragStart={(e) => e.preventDefault()}>
                        <button type="button" className={s.selTutup} onClick={tutup} aria-label="Tutup">×</button>
                        <b>{a.label}</b>
                        {!bawaan && (
                          <form onSubmit={async (e) => {
                            e.preventDefault();
                            const baru = String(new FormData(e.currentTarget).get("baru") ?? "").trim();
                            if (!baru || baru === a.label) return;
                            if (adaLk && !(await ubah(() => post("/api/dashboard/timeline/baris/ganti-nama", { intervensi: a.label, baru })))) return;
                            setBarisBaru((b) => b.map((x) => (x === a.label ? baru : x)));
                            tutup();
                          }}>
                            <label>Ganti nama baris</label>
                            <div className={s.menuIsi}>
                              <input name="baru" defaultValue={a.label} maxLength={80} />
                              <button type="submit" disabled={simpan.jalan}>Simpan</button>
                            </div>
                          </form>
                        )}
                        <form onSubmit={async (e) => {
                          e.preventDefault();
                          const f = new FormData(e.currentTarget);
                          const mulai = String(f.get("mulai") ?? ""), selesai = String(f.get("selesai") ?? "") || mulai;
                          if (!mulai) return;
                          if (await ubah(() => post("/api/dashboard/timeline/baris/rentang", { intervensi: a.label, mulai, selesai }))) {
                            setBarisBaru((b) => b.filter((x) => x !== a.label));
                            tutup();
                          }
                        }}>
                          <label>Centang rentang tanggal</label>
                          <div className={s.menuIsi}>
                            <input type="date" name="mulai" required aria-label="Dari tanggal" />
                            <span>s.d.</span>
                            <input type="date" name="selesai" aria-label="Sampai tanggal" />
                          </div>
                          <button type="submit" className={s.menuUtama} disabled={simpan.jalan}>Centang minggu-minggunya</button>
                        </form>
                        {(adaLk || lokal) && (yakinHapus ? (
                          <div className={s.menuHapus}>
                            <span>Hapus semua centang baris ini?</span>
                            <button type="button" className={s.selHapus} disabled={simpan.jalan} onClick={async () => {
                              if (adaLk && !(await ubah(() => post("/api/dashboard/timeline/baris/hapus", { intervensi: a.label })))) return;
                              setBarisBaru((b) => b.filter((x) => x !== a.label));
                              tutup();
                            }}>Ya, hapus</button>
                            <button type="button" onClick={() => setYakinHapus(false)}>Batal</button>
                          </div>
                        ) : (
                          <button type="button" className={s.selHapus} onClick={() => setYakinHapus(true)}>
                            {bawaan ? "Kosongkan baris" : "Hapus baris"}
                          </button>
                        ))}
                      </div>
                    );
                  })()}
                  <span className={s.geser}>
                    <button type="button" disabled={idx === 0} onClick={() => pindah(kode, idx - 1, baris)} aria-label={`Naikkan ${a.label}`}>▲</button>
                    <button type="button" disabled={idx === baris.length - 1} onClick={() => pindah(kode, idx + 1, baris)} aria-label={`Turunkan ${a.label}`}>▼</button>
                  </span>
                </div>
                {minggu.map((m, i) => {
                  const isi = per?.[i] ?? [];
                  const ubahSel = bisaUbah && kode !== "bimtek" && !(isi.length && isi.every((x) => x.file));
                  const buka = sel?.kode === kode && sel.i === i;
                  const tanda = isi.length > 0 && (
                    <span className={s.cek} title={ubahSel ? undefined : isi.map((x) => x.nama).join("\n")}>
                      <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.5l3 3 6-7" /></svg>
                      <small>{isi.map((x) => x.kode).filter(Boolean).join(", ") || (isi.length > 1 ? `${isi.length}×` : "")}</small>
                    </span>
                  );
                  return (
                    <div key={m.mulai} className={`${s.intSel} ${per || ubahSel ? "" : s.intKosong}`}>
                      {ubahSel ? (
                        <button type="button" className={`${s.selTombol} ${buka ? s.selBuka : ""}`} disabled={simpan.jalan}
                          aria-label={`${a.label} ${m.bulan} ${m.w}: ${isi.length ? "lihat / ubah" : "centang"}`}
                          onClick={() => (isi.length ? setSel(buka ? null : { kode, i }) : void centang(a.label, m.mulai, true))}>
                          {tanda || <span className={s.plus} aria-hidden="true">+</span>}
                        </button>
                      ) : tanda}
                      {buka && (
                        <div className={`${s.selPop} ${i > n / 2 ? s.selPopKanan : ""} ${idx > baris.length / 2 ? s.selPopAtas : ""}`} role="dialog" aria-label={`${a.label} ${m.bulan} ${m.w}`}>
                          <header><b>{a.label}</b><span>{m.bulan} {m.w} · {tgl(m.mulai)} – {tgl(m.selesai)}</span></header>
                          {isi.map((x) => x.file ? (
                            <p key={x.nama} className={s.selKunci}>{x.nama}</p>
                          ) : (
                            <form key={x.id} className={s.selNama} onSubmit={(e) => {
                              e.preventDefault();
                              const nama = String(new FormData(e.currentTarget).get("nama") ?? "").trim();
                              if (nama) void ubah(() => api(`/api/dashboard/timeline/kegiatan/${x.id}`, {
                                method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ nama }) }));
                            }}>
                              <input name="nama" defaultValue={x.nama.split(" · ")[0]} maxLength={160} aria-label="Nama kegiatan" />
                              <button type="submit" disabled={simpan.jalan}>Simpan</button>
                            </form>
                          ))}
                          {isi.some((x) => !x.file) && (
                            <button type="button" className={s.selHapus} disabled={simpan.jalan}
                              onClick={async () => { if (await centang(a.label, m.mulai, false)) setSel(null); }}>
                              Hapus centang minggu ini
                            </button>
                          )}
                          <button type="button" className={s.selTutup} onClick={() => setSel(null)} aria-label="Tutup">×</button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })}
          {bisaUbah && (
            <form className={s.barisBaru} onSubmit={(e) => {
              e.preventDefault();
              const nama = namaBaris.trim();
              if (nama && !aksi.some((x) => x.label.toLowerCase() === nama.toLowerCase())) setBarisBaru((b) => [...b, nama]);
              setNamaBaris("");
            }}>
              <input value={namaBaris} maxLength={80} placeholder="+ Tambah baris intervensi (mis. Sosialisasi RTL)"
                onChange={(e) => setNamaBaris(e.target.value)} aria-label="Nama baris intervensi baru" />
              {namaBaris.trim() && <button type="submit">Tambah</button>}
            </form>
          )}
        </div>
        </div>
        {simpan.error && <Notice tone="bad" title="Gagal menyimpan">{simpan.error}</Notice>}
        <details className={s.tabelDetail}>
          <summary>Lihat sebagai tabel</summary>
          {(() => {
            // Mengikuti tab, periode, angkatan, dan Bimtek yang sedang dipilih
            const jalan = minggu.map((_, i) => i).filter((i) => seri(garis[0], 0)[i]?.[0] != null);
            const tabel = tab === -1
              ? {
                  judul: ["Komponen", ...jalan.map((i) => `${minggu[i].bulan} ${minggu[i].w}`)],
                  baris: data.komponen.flatMap((k, komp) => garis.filter((g) => tampilLabel.includes(g.kode)).map((g) => ({
                    kunci: `${k.no}${g.kode}`, label: tampilLabel.length > 1 ? `${k.label} · ${g.label}` : k.label, warna: g.warna,
                    sel: jalan.map((i) => seri(g, komp)[i]),
                  }))),
                }
              : {
                  judul: ["Minggu", ...garis.map((g) => g.label)],
                  baris: jalan.map((i) => ({
                    kunci: String(i), label: `${minggu[i].bulan} ${minggu[i].w} · ${tgl(minggu[i].mulai)}`, warna: "",
                    sel: garis.map((g) => seri(g, tab)[i]),
                  })),
                };
            const unduh = () => {
              const teks = [tabel.judul, ...tabel.baris.map((b) => [b.label, ...b.sel.map(([p, v, pb]) =>
                p == null ? "" : `${p.toFixed(1).replace(".", ",")}% (${v}/${pb})`)])]
                .map((r) => r.map((x) => `"${String(x).replace(/"/g, '""')}"`).join(";")).join("\n");
              const url = URL.createObjectURL(new Blob(["\ufeff" + teks], { type: "text/csv;charset=utf-8" }));
              const el = document.createElement("a");
              el.href = url;
              el.download = `timeline-${tab === -1 ? "semua-komponen" : data.komponen[tab].label.replace(/[^\w]+/g, "-")}.csv`;
              el.click();
              URL.revokeObjectURL(url);
            };
            return (
              <>
                <div className={s.tabelAtas}>
                  <span>{tab === -1 ? "Persen per komponen tiap minggu" : `${data.komponen[tab].label}: persen dan jumlah sekolah tiap minggu`}
                    {" · "}angkatan {angPilih.map((x) => x.replace("Angkatan ", "")).join(", ")}</span>
                  <button type="button" onClick={unduh}>Unduh CSV</button>
                </div>
                <div className={s.tabelGulir}>
                  <table className={s.tabelData}>
                    <thead><tr>{tabel.judul.map((j, i) => <th key={i}>{j}</th>)}</tr></thead>
                    <tbody>
                      {tabel.baris.map((b) => (
                        <tr key={b.kunci}>
                          <th scope="row">{b.warna && <i style={{ background: b.warna }} />}{b.label}</th>
                          {b.sel.map(([p, v, pb], i) => (
                            <td key={i} title={v == null ? undefined : `${angka(v)} dari ${angka(pb ?? 0)} sekolah`}>
                              {p == null ? "–" : persen(p)}
                              {tab !== -1 && v != null && <small>{angka(v)} / {angka(pb ?? 0)}</small>}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            );
          })()}
        </details>
      </section>

      <p className={s.catatan}>
        Sumber: kurva &quot;Tren Mingguan per Komponen&quot;, halaman Pemantauan Kinerja Konstruksi (Tab Pusat){data.file && ` · file ${data.file}`}.
        Angkatan sesuai filter (bawaan Angkatan 1–3). Satu pekan = Senin–Minggu; minggu terakhir baru berisi data s.d. hari penarikan. Diundang = sekolah yang
        diundang Bimtek Pelaporan tahap mana pun (kehadiran tidak tercatat); diundang + tidak diundang = semua sekolah. Persen
        Mingguan/Bulanan (komplit) bisa turun saat laporan baru lewat batas. Riwayat disusun ulang dari tanggal yang tercatat,
        dan tanggal kirim pendahuluan/mingguan/bulanan adalah perkiraan.
      </p>
    </div>
  );
}

/** Popover klik: kecepatan naik sebelum vs sesudah intervensi pada satu komponen (Query 4). */
function LajuPopover({ data, komp, i, rows, gaya, onTutup }: {
  data: Timeline; komp: number; i: number; rows: Dampak[]; gaya: CSSProperties; onTutup: () => void;
}) {
  const per = (n: number | null) => (n == null ? "–" : `${laju(n)}%`);
  return (
    <div className={s.pop} role="dialog" aria-label="Kecepatan naik sebelum vs sesudah intervensi" style={gaya}>
      <button type="button" className={s.popTutup} onClick={onTutup} aria-label="Tutup">×</button>
      {rows.map((r) => {
        const bimtek = r.pin.startsWith("B");
        // Jumlah sekolah kurva berubah besar di jendela (awal jendela i-3 s.d. akhir i+1): kecepatan ikut terdorong sekolah baru
        const cek = bimtek ? [[TIDAK, "tidak diundang"], [`Bimtek Pelaporan ${r.pin.slice(1)}`, "diundang"]] : [[OVERALL, "semua sekolah"]];
        const naik = cek.filter(([nm]) => data.kurva[nm]).flatMap(([nm, nama]) => {
          const sr = data.kurva[nm].k[komp], a = sr[i - 3]?.[2], z = sr[i + 1]?.[2];
          return a && z && (z - a) / a > LONJAK ? [`Jumlah sekolah ${nama} berubah ${angka(a)} → ${angka(z)}, angka ini kurang bisa dipegang.`] : [];
        });
        const d = r.dampak_poin_per_minggu;
        const baca = d == null ? "" : bimtek
          ? `Sekolah diundang naik ${laju(Math.abs(d)).replace("+", "")}% per minggu lebih ${d >= 0 ? "cepat" : "lambat"} dibanding yang tidak diundang.`
          : `Sesudah intervensi naik ${laju(Math.abs(d)).replace("+", "")}% per minggu lebih ${d >= 0 ? "cepat" : "lambat"}.`;
        return (
          <section key={r.pin}>
            <header><b>{r.intervensi}</b><span>{data.komponen[komp].label} · {r.minggu_intervensi}</span></header>
            <table>
              <thead><tr><th>Naik per minggu</th><th>Sebelum</th><th>Sesudah</th></tr></thead>
              <tbody>
                <tr><td>{bimtek ? "Diundang" : "Semua sekolah"}</td><td>{per(r.laju_sebelum)}</td><td>{per(r.laju_sesudah)}</td></tr>
                {bimtek && <tr><td>Tidak diundang</td><td>{per(r.laju_tidak_diundang_sebelum)}</td><td>{per(r.laju_tidak_diundang_sesudah)}</td></tr>}
              </tbody>
            </table>
            {baca && <p className={`${s.popBaca} ${d! >= 0 ? s.naik : s.turun}`}>{baca}</p>}
            {r.intervensi_lain_di_jendela && <p className={s.popKet}>Bersamaan dengan: {r.intervensi_lain_di_jendela}</p>}
            {naik.map((t) => <p key={t} className={s.popWarn}>⚠ {t}</p>)}
          </section>
        );
      })}
    </div>
  );
}
