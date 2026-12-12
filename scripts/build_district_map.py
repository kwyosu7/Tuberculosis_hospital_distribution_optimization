"""Build the district boundary map in the Dryad layout (one-off; output is committed).

Input:
  data_aux/korea_map/sgg_20221001.parquet, sido_20221001.parquet
      SGIS boundaries as of 2022-10-01 from https://github.com/vuski/admdongkor (CC BY 4.0), EPSG:5179
  RNRD_DIR/2022_RNRD.txt   pre-Dryad district file with Korean names, same row order as Dryad (not in the repo)
Output:
  data_aux/korea_map/sigungu_2022.parquet   do/si, si/gun/gu (Dryad names), geometry; 228 districts + Sejong
  Cities with sub-districts (e.g. 수원시 장안구) are dissolved to the city, as in the Dryad tables.

python scripts/build_district_map.py RNRD_DIR
"""
import sys

import geopandas as gpd
import pandas as pd

from tbopt import config, data

MAP = config.AUX_DIR / "korea_map"


def main(rnrd_dir):
    sgg = gpd.read_parquet(MAP / "sgg_20221001.parquet")
    code = pd.read_csv(config.AUX_DIR / "sido_code.csv", encoding="utf-8-sig", dtype={"cd": str})
    sgg["sido"] = sgg["sidocd"].astype(str).map(dict(zip(code["cd"], code["sido"])))
    sgg["sgg_ko"] = (sgg["sggnm"].str.replace(r"^(\S+?시)\S+구$", r"\1", regex=True)  # "수원시장안구" -> "수원시"
                     .replace({"미추홀구": "남구"}))  # Incheon Nam-gu renamed 2018; Dryad keeps "Nam"
    city = sgg.dissolve(by=["sido", "sgg_ko"], as_index=False)[["sido", "sgg_ko", "geom"]]

    d = data.load_district(2022)
    rn = pd.read_csv(f"{rnrd_dir}/2022_RNRD.txt", sep="\t")
    assert (rn[["h", "A", "N", "D"]].values == d[["h", "A", "N", "D"]].values).all()
    keys = pd.DataFrame({"do/si": d["sido"], "si/gun/gu": d["sigungu"], "sgg_ko": rn["sigungu"].str.strip()})
    out = keys.merge(city.rename(columns={"sido": "do/si"}), on=["do/si", "sgg_ko"], how="left", validate="1:1")
    missing = out[out["geom"].isna()]
    assert missing.empty, f"no boundary for:\n{missing}"
    sejong = city[city["sido"] == "Sejong"].rename(columns={"sido": "do/si"}).assign(**{"si/gun/gu": "Sejong"})
    out = gpd.GeoDataFrame(pd.concat([out, sejong], ignore_index=True), geometry="geom", crs=sgg.crs)
    unused = set(zip(city["sido"], city["sgg_ko"])) - set(zip(out["do/si"], out["sgg_ko"]))
    assert not unused, f"boundaries not matched to any district: {unused}"
    out.drop(columns="sgg_ko").to_parquet(MAP / "sigungu_2022.parquet")
    print(len(out), "districts written")


if __name__ == "__main__":
    main(sys.argv[1])
