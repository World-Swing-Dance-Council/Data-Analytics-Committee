"""Fetch the GeoNames gazetteer used to place dancers' reported hometowns (DECISIONS.md [229]).

Downloads, into the data root's 01_raw/reference/geonames/:
  cities500.txt          every populated place of 500+ people: names in many languages and
                         scripts (alternatenames), country, state/province (admin1), coordinates,
                         population. From cities500.zip.
  admin1CodesASCII.txt   the names of each country's states/provinces (admin1 codes).

GeoNames (geonames.org) publishes these under CC BY 4.0. Whole files are downloaded; no
place or dancer is looked up one by one, so nothing about a dancer leaves this machine.
Re-run to refresh (they change little).

Usage: py fetch_geonames.py
"""
import os
import sys
import urllib.request
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
import config  # noqa: E402

BASE = "https://download.geonames.org/export/dump/"
DEST = config.dest_dir("01_raw", "reference", "geonames")


def fetch(name):
    path = os.path.join(DEST, name)
    with urllib.request.urlopen(BASE + name, timeout=300) as r, open(path + ".part", "wb") as f:
        f.write(r.read())
    os.replace(path + ".part", path)
    return path


def main():
    with zipfile.ZipFile(fetch("cities500.zip")) as z:
        z.extract("cities500.txt", DEST)
    fetch("admin1CodesASCII.txt")
    print("GeoNames files in 01_raw/reference/geonames")


if __name__ == "__main__":
    main()
