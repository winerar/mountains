#!/usr/bin/env python3
"""Every translatable string exists in English, Spanish and Russian, lowercase in each,
with the same %1$s placeholders. Exits 1 and lists what is wrong."""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

RES = Path(__file__).resolve().parent.parent / "app/src/main/res"


def load(folder):
    root = ET.parse(RES / folder / "strings.xml").getroot()
    return {
        s.get("name"): (s.text or "")
        for s in root.iter("string")
        if s.get("translatable") != "false"
    }


HOLES = r"%\d\$(?:\.\d)?[sdf]"
en, others = load("values"), {lang: load(f"values-{lang}") for lang in ("es", "ru")}
errors = [f"{name} (en): not lowercase" for name, text in en.items() if text != text.lower()]
for lang, there in others.items():
    errors += [f"{name}: missing in values-{lang}" for name in en.keys() - there.keys()]
    errors += [f"{name}: only in values-{lang}" for name in there.keys() - en.keys()]
    for name in en.keys() & there.keys():
        if there[name] != there[name].lower():
            errors.append(f"{name} ({lang}): not lowercase")
        if sorted(re.findall(HOLES, en[name])) != sorted(re.findall(HOLES, there[name])):
            errors.append(f"{name} ({lang}): placeholders differ")
if errors:
    print("\n".join(sorted(errors)))
    sys.exit(1)
print(f"strings ok: {len(en)} in en, {' and '.join(others)}")
