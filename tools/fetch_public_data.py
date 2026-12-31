"""Download the public data of the thesis and check that it is the data we used.

    python tools/fetch_public_data.py FOLDER

FOLDER/zenodo   platelet demand of one hospital, 2016-2019 (Zenodo 14651033, CC BY 4.0)
FOLDER/transport   bus and rail trips of Chicago (Chicago Data Portal 6iiy-9s97) and electricity demand of Great Britain (NESO, historic demand data)
Only the standard library. A file that is there and right is not downloaded again. The Chicago file grows every month, so there only
the days 2013-2022 are compared, value by value."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

ZENODO = ("https://zenodo.org/records/14651033/files/data%2Bcode.zip?download=1", "020019181ef072f9e0b2547f6c2fefa1bc4ebfa9c3489a7c3ae92916e87b9d97")
PLATELETS = ("All16-19_feature+demand.csv", "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4")
CHICAGO = "https://data.cityofchicago.org/resource/6iiy-9s97.csv?$limit=50000&$order=service_date"
CHICAGO_DAYS = "c9b74cccd49b12d56d142cd19589ec05e4d836da55463d9b88f7077bdfc8cd26"
NESO = "https://api.neso.energy/dataset/8f2fe0af-871c-488d-8bad-960426f24601/resource/{}/download/demanddata_{}.csv"
YEARS = {
    2013: ("2ff7aaff-8b42-4c1b-b234-9446573a1e27", "f9ed1ed7d56d72bd48f633d8b50ca8a1ced981f76e9fa3c3958bb70517303cdb"),
    2014: ("b9005225-49d3-40d1-921c-03ee2d83a2ff", "58fec6fe4cb12866032cc4b128de7d1999c4382796c51289a33a1170d3d934ba"),
    2015: ("cc505e45-65ae-4819-9b90-1fbb06880293", "da73a3a41b06f9005654cd4230ef9d906f68478463b1caa1773bdf53c97817be"),
    2016: ("3bb75a28-ab44-4a0b-9b1c-9be9715d3c44", "ec031cca6e7a819de73abd48dc8283dcb2949fabeaa1c06e840b6cea3e8bf3dc"),
    2017: ("2f0f75b8-39c5-46ff-a914-ae38088ed022", "ad6c47de0264aa1183336c7ca438631f90056c41f438c86f34da147a51351de4"),
    2018: ("fcb12133-0db0-4f27-a4a5-1669fd9f6d33", "a2e19b4eb4157a190d1e7f2c946ee92c4be2ae196f72d55545c870399d3efb2f"),
    2019: ("dd9de980-d724-415a-b344-d8ae11321432", "0084d546dcdba0af21b7414f1a1b0ab308a9de8460884aa8e550fd0e858b38da"),
    2020: ("33ba6857-2a55-479f-9308-e5c4c53d4381", "7121b6fbf317862febe364f6b702184836b174327bf503ac143de1191f61f141"),
    2021: ("18c69c42-f20d-46f0-84e9-e279045befc6", "b9f7285fecec48b05244c5bd3206c14d2409ab6da9cfc5c3b976104d5d5734ef"),
    2022: ("bb44a1b5-75b1-4db2-8491-257f23385006", "fc6bd5d5a8e8b9094ae748ae6f62d688797577ca3be8e66acbffdda771a5b6c4"),
}


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def chicago_digest(content: bytes) -> str:
    """Of the numbers we use: the bus and rail trips of every day from 2013 to 2022."""
    rows = [f"{r['service_date'][:10]},{int(r['bus'])},{int(r['rail_boardings'])}" for r in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))) if "2013" <= r["service_date"][:4] <= "2022"]
    return digest("\n".join(sorted(rows)).encode())


def get(path: Path, address: str, wanted: str, of=digest) -> bytes:
    if path.exists() and of(path.read_bytes()) == wanted:
        print("có sẵn, đúng:", path)
        return path.read_bytes()
    print("đang tải:", path)
    with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "python-urllib"}), timeout=120) as reply:
        content = reply.read()
    if (found := of(content)) != wanted:
        sys.exit(f"SAI: {path.name} tải về khác với tệp của khóa luận (mã {found[:16]}, cần {wanted[:16]}). Nguồn có thể đã đổi số liệu; tệp chưa được lưu.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return content


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    folder = ap.parse_args().folder
    packed = get(folder / "zenodo/data+code.zip", *ZENODO)
    with zipfile.ZipFile(io.BytesIO(packed)) as z:
        name = next(n for n in z.namelist() if n.endswith(PLATELETS[0]) and "__MACOSX" not in n)
        content = z.read(name)
    if digest(content) != PLATELETS[1]:
        sys.exit("SAI: tệp tiểu cầu trong gói Zenodo khác với tệp của khóa luận")
    (folder / "zenodo" / PLATELETS[0]).write_bytes(content)
    get(folder / "transport/cta.csv", CHICAGO, CHICAGO_DAYS, chicago_digest)
    for year, (part, wanted) in YEARS.items():
        get(folder / f"transport/neso_{year}.csv", NESO.format(part, year), wanted)
    print("XONG: đủ dữ liệu, đúng với khóa luận.")


if __name__ == "__main__":
    main()
