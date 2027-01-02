"""Read a narrow set of numeric tourism facts. No network or game content export."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import xml.etree.ElementTree as ET

PARAMS = ("CULTURE_PER_CITIZEN", "TOURISM_TO_MOVE_CITIZEN", "TRADE_ROUTE_BONUS",
          "OPEN_BORDERS_BONUS", "BASE_FROM_WONDER", "FROM_HOLY_CITY",
          "DIFFERENT_RELIGION_REDUCTION", "CONFLICTING_GOVERNMENT_MULTIPLIER")
WORKS = "WRITING ARTIFACT RELIC MUSIC LANDSCAPE PORTRAIT RELIGIOUS SCULPTURE".split()


def locate(interactive=False):
    home = Path.home()
    local = Path(os.environ.get("LOCALAPPDATA", home/"AppData/Local"))
    roots = (local/"Firaxis Games", home/"Documents/My Games",
             Path(os.environ.get("OneDrive", home/"OneDrive"))/"Documents/My Games")
    paths = {p.resolve() for root in roots
             for p in root.glob("*Civilization VI/Cache/DebugGameplay.sqlite") if p.is_file()}
    if not paths:
        raise ValueError("캐시를 찾지 못했습니다. 게임을 불러온 뒤 DebugGameplay.sqlite 경로를 직접 지정하세요.")
    if len(paths) == 1:
        return paths.pop()
    choices = sorted(paths, key=lambda p: (-p.stat().st_mtime, str(p)))
    print("캐시가 여러 개입니다. 원하는 대국을 불러온 시간과 수정 시각을 비교하세요.", file=sys.stderr)
    for index, path in enumerate(choices, 1):
        stamp = datetime.fromtimestamp(path.stat().st_mtime)
        print(f"[{index}] {stamp:%Y-%m-%d %H:%M:%S}  {path}", file=sys.stderr)
    if interactive:
        choice = input("사용할 파일 번호 (Enter로 취소) > ").strip()
        if choice in {str(i) for i in range(1, len(choices)+1)}:
            return choices[int(choice)-1]
    raise ValueError("선택된 캐시가 없습니다. 번호를 선택하거나 파일 경로를 직접 지정하세요.")


def selected(rows, prefix, names):
    values = {}
    for key, value in rows:
        if key not in {prefix+n for n in names}:
            continue
        name = key[len(prefix):]
        if name in values:
            raise ValueError("Duplicate parameter "+name)
        values[name] = int(str(value))
    return values


def validate(result):
    for name in PARAMS[:2]:
        if result["parameters"].get(name, 0) <= 0:
            raise ValueError("Missing or invalid "+name)
    if result["cost"].get("ONLINE", 0) <= 0 or result["cost"].get("STANDARD", 0) <= 0:
        raise ValueError("Missing game speed data")
    return result


def extract(path):
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        tables = {r[0].lower() for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        params = selected(db.execute("SELECT Name,Value FROM GlobalParameters"), "TOURISM_", PARAMS)
        speeds = selected(db.execute("SELECT GameSpeedType,CostMultiplier FROM GameSpeeds"),
                          "GAMESPEED_", ("ONLINE","STANDARD"))
        result = dict(source="gameplay_cache", parameters=params, cost=speeds)
        if "gamespeed_scalings" in tables:
            result["other_online_scales"] = selected(db.execute(
                "SELECT ScalingType,DefaultCostMultiplier FROM GameSpeed_Scalings "
                "WHERE GameSpeedType='GAMESPEED_ONLINE'"), "SCALING_", ("HALF","SLIGHT"))
        if "greatworks" in tables:
            result["work_counts_by_tourism"] = {k:dict(Counter(str(int(str(v))) for v, in db.execute(
                "SELECT Tourism FROM GreatWorks WHERE GreatWorkObjectType=?", ("GREATWORKOBJECT_"+k,))))
                for k in WORKS}
        if "improvement_tourism" in tables:
            result["appeal_scaling"] = selected(db.execute(
                "SELECT ImprovementType,ScalingFactor FROM Improvement_Tourism "
                "WHERE TourismSource='TOURISMSOURCE_APPEAL'"), "IMPROVEMENT_", ("BEACH_RESORT","SKI_RESORT"))
        return validate(result)
    finally:
        db.close()


def public(path):
    # Only the named XML tables. This is not a mod/DLC loading engine.
    hashes = {}

    def read(name, query):
        raw = (path/name).read_bytes()
        hashes[name] = hashlib.sha256(raw).hexdigest()
        for r in ET.fromstring(raw).findall(query):
            yield {**r.attrib, **{x.tag:x.text for x in r}}

    def params(name):
        return selected(((r["Name"],r["Value"]) for r in read(name,"GlobalParameters/Replace")),
                        "TOURISM_", PARAMS)

    base = params("Data/GlobalParameters.xml")
    changes = params("Data_dlc2/Expansion2_GlobalParameters.xml")
    speeds = selected(((r["GameSpeedType"],r["CostMultiplier"]) for r in
                       read("Data/GameSpeeds.xml","GameSpeeds/Row")), "GAMESPEED_", ("STANDARD","ONLINE"))
    scales = selected(((r["ScalingType"],r["DefaultCostMultiplier"]) for r in
                       read("Data/GameSpeeds.xml","GameSpeed_Scalings/Row")
                       if r["GameSpeedType"]=="GAMESPEED_ONLINE"), "SCALING_", ("HALF","SLIGHT"))
    appeal = selected(((r["ImprovementType"],r["ScalingFactor"]) for file in
                      ("Data/Improvements.xml","Data_dlc2/Expansion2_Improvements.xml")
                      for r in read(file,"Improvement_Tourism/Row")
                      if r.get("TourismSource")=="TOURISMSOURCE_APPEAL"),
                      "IMPROVEMENT_", ("BEACH_RESORT","SKI_RESORT"))
    return validate(dict(source="public_xml_subset", base=base, expansion2=changes,
                         parameters=base | changes, cost=speeds, other_online_scales=scales,
                         appeal_scaling=appeal, sha256=hashes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path)
    parser.add_argument("--public", action="store_true", help="Read the documented public XML directory")
    parser.add_argument("--out", type=Path, default=Path("tourism-rules.json"))
    args = parser.parse_args()
    try:
        if args.public and not args.path:
            parser.error("Specify the XML repository root")
        if args.out.suffix.lower() != ".json":
            parser.error("Output must have a .json extension")
        result = public(args.path) if args.public else extract(args.path or locate(interactive=sys.stdin.isatty()))
        with args.out.open("x",encoding="utf-8") as f:
            json.dump(result,f,indent=2,sort_keys=True)
            f.write("\n")
        print("저장 완료", args.out)
    except FileExistsError:
        parser.error("파일이 이미 있습니다. --out으로 다른 JSON 이름을 지정하세요.")
    except (ValueError, KeyError, OSError, sqlite3.Error, ET.ParseError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
