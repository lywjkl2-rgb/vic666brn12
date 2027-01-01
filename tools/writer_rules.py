"""Read only writer-related facts from a local Civ VI gameplay cache or base XML."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sqlite3
import xml.etree.ElementTree as ET

TABLES={
    "Eras":("Eras","EraType GreatPersonBaseCost"),
    "GameSpeeds":("GameSpeeds","GameSpeedType CostMultiplier"),
    "District_GreatPersonPoints":("Districts","DistrictType GreatPersonClassType PointsPerTurn"),
    "Building_GreatPersonPoints":("Buildings","BuildingType GreatPersonClassType PointsPerTurn"),
    "Building_GreatWorks":("Buildings","BuildingType GreatWorkSlotType NumSlots"),
    "GreatPersonIndividuals":("GreatPeople_Writers","GreatPersonIndividualType GreatPersonClassType EraType"),
    "GreatWorks":("GreatWorks","GreatPersonIndividualType GreatWorkObjectType Tourism")
}


def load(path):
    if path.is_file():
        db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.row_factory=sqlite3.Row
            return {t:[dict(row) for row in db.execute(f"SELECT {','.join(cols.split())} FROM {t}")]
                    for t,(_,cols) in TABLES.items()}
        finally:
            db.close()
    if (path/"Base/Assets/Gameplay/Data").is_dir():
        path=path/"Base/Assets/Gameplay/Data"
    result={}
    for table,(stem,_) in TABLES.items():
        root=ET.parse(path/(stem+".xml"))
        result[table]=[dict(r.attrib,**{x.tag:x.text for x in r}) for r in root.findall(table+"/Row")]
    return result


def extract(path):
    data=load(path)
    writers={r["GreatPersonIndividualType"]:r["EraType"] for r in data["GreatPersonIndividuals"]
             if r["GreatPersonClassType"]=="GREAT_PERSON_CLASS_WRITER"}
    if not writers:
        raise ValueError("No Great Writers in data")
    works=[r for r in data["GreatWorks"] if r.get("GreatPersonIndividualType") in writers
           and r["GreatWorkObjectType"]=="GREATWORKOBJECT_WRITING"]
    counts=Counter(r["GreatPersonIndividualType"] for r in works)
    # Link each anonymous pair to its era without exporting names or game text.
    pairs={era:[] for era in sorted(set(writers.values()))}
    for writer,era in writers.items():
        pairs[era].append(sorted(int(r["Tourism"]) for r in works
                                 if r["GreatPersonIndividualType"]==writer))
    for items in pairs.values():
        items.sort()
    points={}
    for kind,items in (("District",("DISTRICT_THEATER",)),("Building",("BUILDING_AMPHITHEATER",
                       "BUILDING_MUSEUM_ARTIFACT","BUILDING_MUSEUM_ART"))):
        for r in data[kind+"_GreatPersonPoints"]:
            if r[kind+"Type"] in items and r["GreatPersonClassType"]=="GREAT_PERSON_CLASS_WRITER":
                points[r[kind+"Type"]]=int(r["PointsPerTurn"])
    return dict(tourism_by_era=pairs,source="base_xml" if path.is_dir() else "gameplay_cache",
                points=points,slots=sum(int(r["NumSlots"]) for r in data["Building_GreatWorks"]
                if r["BuildingType"]=="BUILDING_AMPHITHEATER" and r["GreatWorkSlotType"]=="GREATWORKSLOT_WRITING"),
                online=next(int(r["CostMultiplier"]) for r in data["GameSpeeds"] if r["GameSpeedType"]=="GAMESPEED_ONLINE"),
                candidates=Counter(writers.values()),works_per_writer=Counter(counts[w] for w in writers),
                tourism_column=Counter(str(r["Tourism"]) for r in works),
                base_cost={r["EraType"]:int(r["GreatPersonBaseCost"]) for r in data["Eras"] if r["EraType"] in writers.values()})


def locate():
    local=Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData/Local"))
    for folder in (local/"Firaxis Games",Path.home()/"Documents/My Games",Path.home()/"OneDrive/Documents/My Games"):
        for path in folder.glob("*Civilization VI/Cache/DebugGameplay.sqlite"):
            return path
    raise FileNotFoundError("DebugGameplay.sqlite를 찾지 못했습니다. 게임 설치 폴더 또는 DB 파일 경로를 인수로 지정하세요.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",nargs="?",type=Path)
    parser.add_argument("--out",type=Path,default=Path("writer-rules.json"))
    args=parser.parse_args()
    try:
        facts=extract(args.path or locate())
        if args.out.suffix.lower()!=".json":
            parser.error("Output must be a JSON file")
        args.out.write_text(json.dumps(facts,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        print(args.out,facts["source"])
    except (OSError,sqlite3.Error,ET.ParseError,KeyError,ValueError,StopIteration) as exc:
        parser.error(str(exc) or "Incomplete rules")
