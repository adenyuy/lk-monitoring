import type { ReactNode } from "react";
import { SubMenu } from "@/components/dasbor/SubMenu";

/** Dashboard, Ranking, Paparan, dan Log + Bimtek (peserta-bimtek): satu menu Dashboard dengan tab di atasnya. */
export default function DasborLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <SubMenu />
      {children}
    </>
  );
}
