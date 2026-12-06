#!/usr/bin/env python3
"""Screenshot-only: swap the demo's fictional job/client/GC/street-style names for neutral sample names in a TEST COPY,
so landing/social screenshots show no client names, GC names or address-like names. Never run on the live demo."""
import sys, re
from pathlib import Path
D = Path(sys.argv[1]).resolve(); assert D.name == "run" and (D.parent / "tests" / "sample_data.py").is_file(), "test copy only"
M = [("Northwind Field Services (demo)", "Sample Shop (sample data)"),
     ("Maple St. Office Refit", "Office Refit"), ("Bluebird Dental", "Owner A"), ("Riverside Clinic Phase 2", "Clinic Addition"), ("Riverside Health", "Owner B"),
     ("Oak Park Retail Shell", "Retail Shell"), ("Oak Park Partners", "Owner C"), ("Harbor Cafe Remodel", "Cafe Remodel"), ("Harbor Cafe LLC", "Owner D"),
     ("Summit School Restrooms", "School Restrooms"), ("Summit USD", "the owner"), ("Lakeside Fitness Center", "Fitness Center"), ("Granite GC", "GC A"),
     ("Elm Street Daycare", "Daycare Addition"), ("Cornerstone Builders", "GC B"), ("Midtown Coffee Bar", "Coffee Bar"), ("Urban Build Co", "GC C"),
     ("County Library Annex", "Library Annex"), ("Prairie Construction", "GC D"), ("Westgate Vet Clinic", "Vet Clinic"), ("Pine Ridge Townhomes", "Townhomes"),
     ("Riverside", "Clinic Addition"), ("Lakeside", "Fitness Center"), ("Harbor Cafe", "Cafe Remodel"), ("Oak Park", "Retail Shell"), ("Maple St.", "Office Refit"),
     ("Summit", "School"), ("Elm Street", "Daycare"), ("Midtown", "Coffee Bar"), ("Westgate", "Vet Clinic"), ("Bluebird", "Owner A")]
for f in ["server.py", "office.py", "app.html", "index.html", "chief.py"]:
    p = D / f; s = p.read_text()
    for a, b in M:
        s = s.replace(a, b)
        if f == "chief.py": s = s.replace('"' + a.lower() + '"', '"' + b.lower() + '"')
    p.write_text(s)
for f in ["data/skills/registry.json", "data/skills/changes.jsonl", "data/lessons.jsonl", "data/office.json"]:
    (D / f).unlink(missing_ok=True)
print("sample names applied to test copy")
