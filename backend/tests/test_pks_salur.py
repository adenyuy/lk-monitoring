from app import cutoff_baru, pks_salur


def test_peta_dan_susun():
    lain = [c for c in cutoff_baru.WAJIB if c not in ("NPSN", *pks_salur.JUDUL)]
    kosong = ";" * len(lain)
    csv = (";".join(["NPSN", *pks_salur.JUDUL, *lain]) + "\n"
           f"11111111;26/02/2026;06/04/2026;19/11/2026{kosong}\n"
           f"22222222;23/10/2026;10/11/2026;{kosong}\n").encode()
    p = pks_salur.peta(csv, "export.csv")
    assert p["11111111"] == ["26/02/2026", "06/04/2026", "19/11/2026"]
    assert p["22222222"] == ["23/10/2026", "10/11/2026", ""]
    # baris LK tanpa NPSN / tidak ada di file -> kosong, urutan ikut LK
    assert pks_salur.susun(["22222222", "", "99999999"], p) == [["23/10/2026", "10/11/2026", ""], ["", "", ""],
                                                                 ["", "", ""]]
