import type { Metadata } from "next";
import { StatusBimtek } from "@/components/online/StatusBimtek";

export const metadata: Metadata = { title: "Peserta Bimtek – LK Monitoring" };

export default function Halaman() {
  return <StatusBimtek />;
}
