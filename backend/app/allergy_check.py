"""Does a medicine clash with a recorded allergy? A short, careful list of common
drug groups, matched by name. It warns; the doctor decides."""
from __future__ import annotations

import re

# group -> (words that name the allergy, medicines in the group)
GROUPS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "sulfa drug": (("sulfa", "sulpha", "sulfonamide", "sulphonamide"),
                   ("co-trimoxazole", "cotrimoxazole", "sulfamethoxazole", "sulphamethoxazole", "septran", "bactrim",
                    "sulfasalazine", "sulfadiazine", "trimethoprim-sulfa")),
    "penicillin": (("penicillin", "amoxicillin", "beta-lactam", "beta lactam"),
                   ("penicillin", "amoxicillin", "amoxycillin", "ampicillin", "augmentin", "amoxiclav", "cloxacillin",
                    "piperacillin", "flucloxacillin", "benzathine")),
    "cephalosporin": (("cephalosporin",),
                      ("cefixime", "cefuroxime", "ceftriaxone", "cefpodoxime", "cephalexin", "cefalexin", "cefadroxil",
                       "cefotaxime", "ceftazidime", "cefazolin")),
    "NSAID painkiller": (("nsaid", "aspirin", "ibuprofen", "diclofenac"),
                         ("aspirin", "ibuprofen", "diclofenac", "naproxen", "ketorolac", "mefenamic", "aceclofenac",
                          "piroxicam", "etoricoxib", "indomethacin", "nimesulide")),
    "macrolide": (("macrolide", "erythromycin", "azithromycin"), ("azithromycin", "erythromycin", "clarithromycin")),
    "quinolone": (("quinolone", "fluoroquinolone"),
                  ("ciprofloxacin", "levofloxacin", "ofloxacin", "norfloxacin", "moxifloxacin")),
}


def _words(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower())


def clashes(medicine: str, allergies: list[tuple[str, str | None]]) -> list[dict]:
    """[(allergen, severity)] -> the allergies this medicine clashes with."""
    med = _words(medicine)
    if not med.strip():
        return []
    out = []
    for allergen, severity in allergies:
        a = _words(allergen)
        if not a.strip():
            continue
        hit = None
        if a in med or (len(med.split()[0]) > 3 and med.split()[0] in a):
            hit = allergen
        else:
            for group, (names, members) in GROUPS.items():
                if any(n in a for n in names) and any(m in med for m in members):
                    hit = group
                    break
        if hit:
            out.append({"medicine": medicine, "allergen": allergen, "severity": severity, "group": hit})
    return out
