#!/usr/bin/env python3
"""Every translatable string exists in English and Spanish, lowercase in both,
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


en, es = load("values"), load("values-es")
errors = []
for name in sorted(set(en) | set(es)):
    if name not in es:
        errors.append(f"{name}: missing in values-es")
        continue
    if name not in en:
        errors.append(f"{name}: only in values-es")
        continue
    for lang, text in (("en", en[name]), ("es", es[name])):
        if text != text.lower():
            errors.append(f"{name} ({lang}): not lowercase")
    if sorted(re.findall(r"%\d\$[sd]", en[name])) != sorted(re.findall(r"%\d\$[sd]", es[name])):
        errors.append(f"{name}: placeholders differ")
if errors:
    print("\n".join(errors))
    sys.exit(1)
print(f"strings ok: {len(en)} in en and es")
