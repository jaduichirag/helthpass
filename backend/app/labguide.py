"""Plain-language notes for common lab tests, so a patient can read their own report.

Each test has the usual adult range (used only when the lab didn't print its own), what it
measures, and what a high or low value usually means. Never a diagnosis: the doctor decides.
"""
from __future__ import annotations

import re

# key, names it is printed as, unit, (low, high) or {"male": (..), "female": (..)}, what, high, low
TESTS = [
    ("hb", ["haemoglobin", "hemoglobin", "hb", "hgb"], "g/dL", {"male": (13.0, 17.0), "female": (12.0, 15.5)},
     "The protein in red blood cells that carries oxygen.",
     "Can happen with dehydration, smoking or living at high altitude.",
     "Anaemia: you may feel tired or breathless. Often from low iron, B12 or blood loss."),
    ("wbc", ["wbc", "total wbc", "white blood cells", "total leucocyte count", "tlc", "leukocytes"], "/µL", (4000, 11000),
     "White blood cells, which fight infection.",
     "Usually means the body is fighting an infection or inflammation.",
     "Can make infections more likely. Some medicines and viral fevers lower it."),
    ("plt", ["platelets", "platelet count", "plt"], "/µL", (150000, 410000),
     "Platelets help blood clot and stop bleeding.",
     "Can rise after an infection, inflammation or low iron.",
     "Bruising or bleeding more easily. Common in dengue and some viral fevers."),
    ("rbc", ["rbc", "red blood cells", "rbc count"], "million/µL", {"male": (4.5, 5.9), "female": (4.1, 5.1)},
     "The number of red blood cells.",
     "Can happen with dehydration or lung problems.",
     "Often seen with anaemia."),
    ("esr", ["esr", "erythrocyte sedimentation rate"], "mm/hr", (0, 20),
     "A general sign of inflammation in the body.",
     "Points to inflammation or infection somewhere; the doctor looks for the cause.",
     None),
    ("fbs", ["fasting blood sugar", "fbs", "fasting glucose", "glucose fasting", "fasting plasma glucose", "blood sugar fasting"], "mg/dL", (70, 99),
     "Sugar in the blood after not eating for 8 hours.",
     "100 to 125 is prediabetes; 126 or more on two tests means diabetes.",
     "Low sugar can cause shaking, sweating or confusion. Eat something sweet and tell your doctor."),
    ("ppbs", ["post prandial blood sugar", "ppbs", "pp sugar", "post meal glucose", "glucose pp", "2 hr post prandial"], "mg/dL", (70, 139),
     "Sugar in the blood 2 hours after a meal.",
     "140 to 199 is prediabetes; 200 or more means diabetes.",
     "Low sugar can cause shaking, sweating or confusion."),
    ("rbs", ["random blood sugar", "rbs", "random glucose"], "mg/dL", (70, 139),
     "Sugar in the blood at any time of day.",
     "200 or more with symptoms suggests diabetes; a fasting test or HbA1c confirms it.",
     "Low sugar can cause shaking, sweating or confusion."),
    ("hba1c", ["hba1c", "glycated haemoglobin", "glycated hemoglobin", "a1c"], "%", (4.0, 5.6),
     "Your average blood sugar over the last 3 months.",
     "5.7 to 6.4 is prediabetes; 6.5 or more is diabetes. For people with diabetes the usual goal is below 7.",
     None),
    ("chol", ["total cholesterol", "cholesterol", "serum cholesterol"], "mg/dL", (0, 199),
     "All the cholesterol (a fat) in your blood.",
     "Raises the risk of heart attack and stroke over time. Diet, exercise and sometimes medicine bring it down.",
     None),
    ("ldl", ["ldl", "ldl cholesterol", "ldl-c", "bad cholesterol"], "mg/dL", (0, 99),
     "The 'bad' cholesterol that builds up in blood vessels.",
     "Raises the risk of heart disease. Your doctor sets a goal based on your other risks.",
     None),
    ("hdl", ["hdl", "hdl cholesterol", "hdl-c", "good cholesterol"], "mg/dL", {"male": (40, 999), "female": (50, 999)},
     "The 'good' cholesterol that clears fat from blood vessels.",
     None,
     "Low good cholesterol raises heart risk. Exercise and stopping smoking help raise it."),
    ("tg", ["triglycerides", "tg", "serum triglycerides"], "mg/dL", (0, 149),
     "A type of fat in the blood, from food and extra calories.",
     "Raises heart risk. Sugar, sweets, alcohol and refined flour push it up.",
     None),
    ("creat", ["creatinine", "serum creatinine", "s. creatinine"], "mg/dL", {"male": (0.7, 1.3), "female": (0.5, 1.1)},
     "A waste product that healthy kidneys remove.",
     "The kidneys may not be filtering well. Dehydration and some medicines can also raise it.",
     "Usually not a concern; can be seen with low muscle mass."),
    ("urea", ["urea", "blood urea", "serum urea"], "mg/dL", (15, 40),
     "A waste product from protein, removed by the kidneys.",
     "Can mean dehydration or the kidneys working less well.",
     "Usually not a concern."),
    ("bun", ["bun", "blood urea nitrogen"], "mg/dL", (7, 20),
     "A waste product from protein, removed by the kidneys.",
     "Can mean dehydration or the kidneys working less well.",
     "Usually not a concern."),
    ("uric", ["uric acid", "serum uric acid"], "mg/dL", {"male": (3.4, 7.0), "female": (2.4, 6.0)},
     "A waste product from the breakdown of some foods.",
     "Can cause gout (painful swollen joints) or kidney stones.",
     None),
    ("sgpt", ["sgpt", "alt", "alanine aminotransferase", "alt (sgpt)", "sgpt (alt)"], "U/L", (7, 56),
     "A liver enzyme.",
     "The liver may be under strain: fatty liver, alcohol, hepatitis or some medicines.",
     None),
    ("sgot", ["sgot", "ast", "aspartate aminotransferase", "ast (sgot)", "sgot (ast)"], "U/L", (8, 48),
     "An enzyme found in the liver and muscles.",
     "Can mean liver strain or muscle injury.",
     None),
    ("bili", ["total bilirubin", "bilirubin", "serum bilirubin", "bilirubin total"], "mg/dL", (0.1, 1.2),
     "A yellow substance the liver clears from the blood.",
     "Can cause yellow eyes or skin (jaundice). The liver or gallbladder may need checking.",
     None),
    ("alb", ["albumin", "serum albumin"], "g/dL", (3.5, 5.0),
     "The main protein in blood, made by the liver.",
     "Usually from dehydration.",
     "Can be from poor nutrition, liver or kidney problems."),
    ("tsh", ["tsh", "thyroid stimulating hormone"], "µIU/mL", (0.4, 4.0),
     "A hormone that tells the thyroid gland how hard to work.",
     "The thyroid may be underactive (hypothyroidism): tiredness, weight gain, feeling cold.",
     "The thyroid may be overactive (hyperthyroidism): weight loss, fast heartbeat, feeling hot."),
    ("t3", ["t3", "total t3"], "ng/dL", (80, 200), "A thyroid hormone.",
     "Can mean an overactive thyroid.", "Can mean an underactive thyroid."),
    ("t4", ["t4", "total t4"], "µg/dL", (5.0, 12.0), "A thyroid hormone.",
     "Can mean an overactive thyroid.", "Can mean an underactive thyroid."),
    ("vitd", ["vitamin d", "25-oh vitamin d", "vit d", "25 hydroxy vitamin d", "vitamin d3"], "ng/mL", (30, 100),
     "Vitamin D keeps bones and muscles strong.",
     "Very high levels usually come from too many supplements.",
     "Very common in India. Morning sunlight and supplements (as your doctor advises) help."),
    ("b12", ["vitamin b12", "b12", "vit b12", "cobalamin"], "pg/mL", (200, 900),
     "Vitamin B12 is needed for nerves and red blood cells.",
     "Usually not a concern.",
     "Can cause tiredness, tingling in hands and feet, or anaemia. Common in vegetarians."),
    ("na", ["sodium", "serum sodium", "na", "na+"], "mmol/L", (135, 145),
     "A salt that keeps the body's water balance.",
     "Often from not drinking enough water.",
     "Can cause weakness, confusion or headache; some BP medicines lower it."),
    ("k", ["potassium", "serum potassium", "k", "k+"], "mmol/L", (3.5, 5.1),
     "A salt that keeps nerves and the heart working.",
     "Can affect the heartbeat; kidneys or some BP medicines can cause it. Tell your doctor soon.",
     "Can cause weakness or cramps; vomiting, loose motions or water tablets can cause it."),
    ("ca", ["calcium", "serum calcium", "total calcium"], "mg/dL", (8.5, 10.5),
     "A mineral for bones, muscles and nerves.",
     "Can come from too many supplements or a gland problem.",
     "Can cause cramps or tingling. Low vitamin D is a common reason."),
    ("crp", ["crp", "c-reactive protein", "c reactive protein"], "mg/L", (0, 5),
     "A sign of inflammation or infection in the body.",
     "The body is fighting an infection or inflammation; the doctor looks for where.",
     None),
    ("ferritin", ["ferritin", "serum ferritin"], "ng/mL", {"male": (30, 400), "female": (15, 150)},
     "How much iron the body has stored.",
     "Can rise with inflammation or too much iron.",
     "Low iron stores, the most common cause of anaemia."),
    ("psa", ["psa", "prostate specific antigen"], "ng/mL", (0, 4.0),
     "A protein made by the prostate gland.",
     "Can rise with an enlarged prostate, infection or, less often, cancer. Your doctor will advise.",
     None),
]

_INDEX: dict[str, tuple] = {}
for _t in TESTS:
    for _n in _t[1]:
        _INDEX[_n] = _t


def _norm(name: str) -> str:
    s = (name or "").lower().strip()
    s = re.sub(r"[\s_]+", " ", s)
    return s.strip(" :.-")


def find(name: str) -> tuple | None:
    s = _norm(name)
    if s in _INDEX:
        return _INDEX[s]
    s2 = re.sub(r"\(.*?\)", "", s).strip()
    if s2 in _INDEX:
        return _INDEX[s2]
    return None


def number(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(value).replace(",", ""))
    return float(m.group()) if m else None


def default_range(t: tuple, sex: str | None) -> tuple[float | None, float | None]:
    r = t[3]
    if isinstance(r, dict):
        s = (sex or "").lower()
        if s.startswith("f"):
            return r["female"]
        if s.startswith("m"):
            return r["male"]
        return (min(r["male"][0], r["female"][0]), max(r["male"][1], r["female"][1]))
    return r


NAMES = {"hb": "Haemoglobin", "wbc": "WBC (total white cells)", "plt": "Platelets", "rbc": "RBC count", "esr": "ESR",
         "fbs": "Fasting blood sugar", "ppbs": "Post-meal blood sugar (PP)", "rbs": "Random blood sugar", "hba1c": "HbA1c",
         "chol": "Total cholesterol", "ldl": "LDL cholesterol", "hdl": "HDL cholesterol", "tg": "Triglycerides",
         "creat": "Creatinine", "urea": "Urea", "bun": "BUN", "uric": "Uric acid", "sgpt": "SGPT (ALT)", "sgot": "SGOT (AST)",
         "bili": "Total bilirubin", "alb": "Albumin", "tsh": "TSH", "t3": "T3", "t4": "T4", "vitd": "Vitamin D",
         "b12": "Vitamin B12", "na": "Sodium", "k": "Potassium", "ca": "Calcium", "crp": "CRP", "ferritin": "Ferritin", "psa": "PSA"}
PANELS = [("Complete blood count (CBC)", ["hb", "wbc", "plt", "rbc", "esr"]), ("Blood sugar", ["fbs", "ppbs", "hba1c"]),
          ("Lipid profile", ["chol", "ldl", "hdl", "tg"]), ("Kidney function (KFT)", ["creat", "urea", "uric", "na", "k"]),
          ("Liver function (LFT)", ["sgpt", "sgot", "bili", "alb"]), ("Thyroid profile", ["tsh", "t3", "t4"]),
          ("Vitamins", ["vitd", "b12"])]
for _t in TESTS:
    _INDEX[NAMES[_t[0]].lower()] = _t


def catalogue() -> dict:
    """For the hospital's results form: names, units and the usual range."""
    tests = []
    for t in TESTS:
        lo, hi = default_range(t, None)
        tests.append({"key": t[0], "name": NAMES[t[0]], "unit": t[2], "low": lo, "high": None if hi and hi >= 999 else hi})
    return {"tests": tests, "panels": [{"name": n, "tests": k} for n, k in PANELS]}


def explain(test: str, value, unit: str | None, low: float | None, high: float | None, sex: str | None) -> dict:
    """One result, with its range, a status and what it means."""
    t = find(test)
    v = number(value)
    src = "lab"
    if (low is None and high is None) and t:
        same_unit = not unit or _norm(unit).replace("µ", "u") == _norm(t[2]).replace("µ", "u")
        if same_unit:
            low, high = default_range(t, sex)
            src = "usual"
    if high is not None and high >= 999:
        high = None
    status = "unknown"
    if v is not None and (low is not None or high is not None):
        status = "normal"
        if high is not None and v > high:
            status = "slightly_high" if v <= high * 1.1 else "high"
        elif low is not None and v < low:
            status = "slightly_low" if v >= low * 0.9 else "low"
    meaning = None
    if t:
        if status in ("high", "slightly_high"):
            meaning = t[5]
        elif status in ("low", "slightly_low"):
            meaning = t[6]
    return {"test": test, "value": value, "unit": unit or (t[2] if t else None), "low": low, "high": high,
            "range_from": src if (low is not None or high is not None) else None, "status": status,
            "what": t[4] if t else None, "meaning": meaning, "known": bool(t), "key": key_of(test)}


def key_of(test: str) -> str:
    """The same test under different names on different reports ("HbA1c", "Glycated haemoglobin") shares one key."""
    t = find(test)
    return t[0] if t else "x:" + re.sub(r"\(.*?\)", "", _norm(test)).strip()
