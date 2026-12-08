"""
Generate sample gymnastics judge-evaluation CSV files.
  - sample_mens_wch2025.csv  : Men's gymnastics, 90 gymnasts, 6 events
  - sample_womens_wch2025.csv: Women's gymnastics, 90 gymnasts, 4 events
  - sample_*_control.csv     : the E-control score of every performance (performance_id, control_score)

Judge model: each judge serves on exactly ONE apparatus panel.
  Men's:   6 events × 6 E-judges + 1 E-control judge per event = 36 E-judges, 6 E-control judges
  Women's: 4 events × 6 E-judges + 1 E-control judge per event = 24 E-judges, 4 E-control judges

Run from the repository root (the CSV files are written to data/):
    python3 scripts/generate_sample_data.py
"""
import csv
import random
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP

random.seed(42)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def round_score(v):
    """Clamp to [0,10] and round to the nearest 0.05 (a judge's E score ends in .x0 or .x5)."""
    return round(round(max(0.0, min(10.0, v)) / 0.05) * 0.05, 2)

def final_e_score(scores):
    """Official rule for a panel of 6: drop the highest and the lowest, average the middle four.

    The average is not a multiple of 0.05, so it keeps 3 decimals (rounded half up).
    """
    s = sorted(Decimal(f"{x:.2f}") for x in scores)
    return float((sum(s[1:5]) / 4).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))

def apparatus_code(apparatus):
    codes = {
        "Floor": "FX",
        "Pommel Horse": "PH",
        "Rings": "SR",
        "Vault": "VT",
        "Parallel Bars": "PB",
        "High Bar": "HB",
        "Uneven Bars": "UB",
        "Beam": "BB",
    }
    return codes.get(apparatus, apparatus[:2].upper())

def perf_id(comp_id, round_code, apparatus, gymnast_seq):
    return f"{comp_id}-{round_code}-{apparatus_code(apparatus)}-{gymnast_seq:04d}"


# ---------------------------------------------------------------------------
# Rounds
# ---------------------------------------------------------------------------

ROUNDS = ["Qualification", "Team Final", "All-Around", "Apparatus Final"]
ROUND_CODES = {
    "Qualification":   "Q",
    "Team Final":      "TF",
    "All-Around":      "AA",
    "Apparatus Final": "AF",
}

# ---------------------------------------------------------------------------
# Judge panels — one per apparatus
# Each tuple: (judge_id, judge_name, judge_country, leniency, consistency, home_bias_extra)
# leniency       : systematic offset from true quality (positive = generous)
# consistency    : std-dev of per-score noise
# home_bias_extra: additional leniency applied only to own-country gymnasts
# ---------------------------------------------------------------------------

# --- Men's panels (36 E-judges + 6 E-control judges) ---

MENS_PANELS = {
    "Floor": [
        # E-judges
        ("MJ_FX_E1", "A. Tanaka",      "JPN", +0.05, 0.12, +0.35),
        ("MJ_FX_E2", "B. Lee",         "KOR",  0.00, 0.10, +0.25),
        ("MJ_FX_E3", "C. Petrov",      "RUS", -0.05, 0.11,  0.00),
        ("MJ_FX_E4", "D. Ferreira",    "BRA", +0.10, 0.15, +0.20),
        ("MJ_FX_E5", "E. Rossi",       "ITA", -0.08, 0.09,  0.00),
        ("MJ_FX_E6", "F. Chen",        "CHN", +0.02, 0.13, +0.30),
        # Control
        ("MJ_FX_CT", "H. Expert",      "USA",  0.00, 0.08,  0.00),
    ],
    "Pommel Horse": [
        ("MJ_PH_E1", "I. Nakamura",    "JPN", +0.04, 0.11, +0.30),
        ("MJ_PH_E2", "J. Park",        "KOR", -0.03, 0.10,  0.00),
        ("MJ_PH_E3", "K. Volkov",      "RUS", +0.06, 0.12,  0.00),
        ("MJ_PH_E4", "L. Santos",      "BRA",  0.00, 0.14, +0.15),
        ("MJ_PH_E5", "M. Greco",       "ITA", -0.06, 0.10,  0.00),
        ("MJ_PH_E6", "N. Wang",        "CHN", +0.08, 0.13, +0.40),  # strong home bias
        ("MJ_PH_CT", "P. Advisor",     "GER",  0.00, 0.08,  0.00),
    ],
    "Rings": [
        ("MJ_SR_E1", "Q. Yamamoto",    "JPN",  0.00, 0.11,  0.00),
        ("MJ_SR_E2", "R. Kim",         "KOR", +0.07, 0.10, +0.35),
        ("MJ_SR_E3", "S. Morozov",     "RUS", -0.08, 0.12,  0.00),
        ("MJ_SR_E4", "T. Oliveira",    "BRA", +0.03, 0.14,  0.00),
        ("MJ_SR_E5", "U. Bianchi",     "ITA", +0.05, 0.09, +0.10),
        ("MJ_SR_E6", "V. Li",          "CHN", +0.02, 0.13, +0.25),
        ("MJ_SR_CT", "X. Panel",       "FRA",  0.00, 0.08,  0.00),
    ],
    "Vault": [
        ("MJ_VT_E1", "Y. Suzuki",      "JPN", +0.06, 0.12, +0.20),
        ("MJ_VT_E2", "Z. Choi",        "KOR",  0.00, 0.10,  0.00),
        ("MJ_VT_E3", "A. Sokolov",     "RUS", -0.04, 0.11,  0.00),
        ("MJ_VT_E4", "B. Lima",        "BRA", +0.12, 0.15, +0.30),  # strong bias
        ("MJ_VT_E5", "C. Marini",      "ITA", -0.07, 0.09,  0.00),
        ("MJ_VT_E6", "D. Zhou",        "CHN", +0.03, 0.13, +0.30),
        ("MJ_VT_CT", "F. Expert",      "USA",  0.00, 0.08,  0.00),
    ],
    "Parallel Bars": [
        ("MJ_PB_E1", "G. Fujita",      "JPN", -0.02, 0.11,  0.00),
        ("MJ_PB_E2", "H. Yoon",        "KOR", +0.05, 0.10, +0.20),
        ("MJ_PB_E3", "I. Lebedev",     "RUS", -0.06, 0.12,  0.00),
        ("MJ_PB_E4", "J. Costa",       "BRA",  0.00, 0.14,  0.00),
        ("MJ_PB_E5", "K. Romano",      "ITA", +0.04, 0.09,  0.00),
        ("MJ_PB_E6", "L. Zhang",       "CHN", +0.09, 0.13, +0.35),  # strong home bias
        ("MJ_PB_CT", "N. Reviewer",    "ESP",  0.00, 0.08,  0.00),
    ],
    "High Bar": [
        ("MJ_HB_E1", "O. Hayashi",     "JPN", +0.08, 0.12, +0.40),  # strong home bias
        ("MJ_HB_E2", "P. Shin",        "KOR", -0.03, 0.10,  0.00),
        ("MJ_HB_E3", "Q. Orlov",       "RUS",  0.00, 0.11,  0.00),
        ("MJ_HB_E4", "R. Alves",       "BRA", +0.05, 0.15,  0.00),
        ("MJ_HB_E5", "S. Ferrari",     "ITA", -0.05, 0.09,  0.00),
        ("MJ_HB_E6", "T. Wu",          "CHN", +0.02, 0.13, +0.20),
        ("MJ_HB_CT", "V. Expert",      "NED",  0.00, 0.08,  0.00),
    ],
}

# --- Women's panels (24 E-judges + 4 E-control judges) ------------------------

WOMENS_PANELS = {
    "Vault": [
        ("WJ_VT_E1", "A. Dubois",      "FRA", +0.08, 0.11, +0.30),
        ("WJ_VT_E2", "B. Ivanova",     "RUS", -0.06, 0.10, +0.35),
        ("WJ_VT_E3", "C. Nkosi",       "RSA",  0.00, 0.12,  0.00),
        ("WJ_VT_E4", "D. Lopez",       "MEX", +0.12, 0.14, +0.20),
        ("WJ_VT_E5", "E. Park",        "KOR", -0.03, 0.09,  0.00),
        ("WJ_VT_E6", "F. Muller",      "GER", +0.04, 0.13, +0.25),
        ("WJ_VT_CT", "H. Expert",      "USA",  0.00, 0.07,  0.00),
    ],
    "Uneven Bars": [
        ("WJ_UB_E1", "I. Leroy",       "FRA", +0.05, 0.11,  0.00),
        ("WJ_UB_E2", "J. Smirnova",    "RUS", +0.02, 0.10, +0.40),  # strong home bias
        ("WJ_UB_E3", "K. Dlamini",     "RSA",  0.00, 0.12,  0.00),
        ("WJ_UB_E4", "L. Herrera",     "MEX", -0.05, 0.14,  0.00),
        ("WJ_UB_E5", "M. Choi",        "KOR", +0.07, 0.09, +0.25),
        ("WJ_UB_E6", "N. Schmidt",     "GER", -0.04, 0.13,  0.00),
        ("WJ_UB_CT", "P. Reviewer",    "AUS",  0.00, 0.07,  0.00),
    ],
    "Beam": [
        ("WJ_BB_E1", "Q. Martin",      "FRA", -0.03, 0.11,  0.00),
        ("WJ_BB_E2", "R. Petrova",     "RUS", +0.07, 0.10, +0.30),
        ("WJ_BB_E3", "S. Mokoena",     "RSA",  0.00, 0.12,  0.00),
        ("WJ_BB_E4", "T. Ramirez",     "MEX", +0.10, 0.14, +0.20),
        ("WJ_BB_E5", "U. Kwon",        "KOR", -0.04, 0.09,  0.00),
        ("WJ_BB_E6", "V. Becker",      "GER", +0.05, 0.13, +0.20),
        ("WJ_BB_CT", "X. Expert",      "GBR",  0.00, 0.07,  0.00),
    ],
    "Floor": [
        ("WJ_FX_E1", "Y. Bernard",     "FRA", +0.06, 0.11, +0.25),
        ("WJ_FX_E2", "Z. Sorokina",    "RUS", -0.05, 0.10, +0.30),
        ("WJ_FX_E3", "A. Sithole",     "RSA",  0.00, 0.12,  0.00),
        ("WJ_FX_E4", "B. Flores",      "MEX", +0.08, 0.14, +0.15),
        ("WJ_FX_E5", "C. Lim",         "KOR", +0.03, 0.09,  0.00),
        ("WJ_FX_E6", "D. Weber",       "GER", -0.06, 0.13,  0.00),
        ("WJ_FX_CT", "F. Panelist",    "CAN",  0.00, 0.07,  0.00),
    ],
}

# ---------------------------------------------------------------------------
# Gymnast rosters
# ---------------------------------------------------------------------------

MENS_GYMNASTS = [
    # Floor (G001–G015)
    ("G001", "K. Hashimoto",    "JPN", 8.80),
    ("G002", "L. Whitlock",     "GBR", 8.55),
    ("G003", "M. Verniaiev",    "UKR", 8.70),
    ("G004", "N. Mikulak",      "USA", 8.45),
    ("G005", "O. Zapata",       "MEX", 8.30),
    ("G006", "P. Belyavskiy",   "RUS", 8.60),
    ("G007", "Q. You",          "CHN", 8.75),
    ("G008", "R. Abe",          "JPN", 8.50),
    ("G009", "S. Arican",       "TUR", 8.25),
    ("G010", "T. Petrounias",   "GRE", 8.40),
    ("G011", "U. Barreto",      "BRA", 8.35),
    ("G012", "V. Dragulescu",   "ROU", 8.20),
    ("G013", "W. Horton",       "AUS", 8.65),
    ("G014", "X. Yulo",         "PHI", 8.90),
    ("G015", "Y. Cao",          "CHN", 8.55),
    # Pommel Horse (G016–G030)
    ("G016", "A. Bevan",        "GBR", 8.60),
    ("G017", "B. Berki",        "HUN", 8.45),
    ("G018", "C. Shatilov",     "ISR", 8.30),
    ("G019", "D. Wee",          "SGP", 8.50),
    ("G020", "E. Tvorogal",     "LTU", 8.20),
    ("G021", "F. Breger",       "GER", 8.35),
    ("G022", "G. Kaya",         "TUR", 8.15),
    ("G023", "H. Takeda",       "JPN", 8.70),
    ("G024", "I. Kosmidis",     "GRE", 8.40),
    ("G025", "J. Kovacs",       "HUN", 8.55),
    ("G026", "K. Naddour",      "USA", 8.25),
    ("G027", "L. Sasaki",       "JPN", 8.65),
    ("G028", "M. Chu",          "CHN", 8.80),
    ("G029", "N. Girnyk",       "UKR", 8.30),
    ("G030", "O. Ruzbayev",     "KAZ", 8.10),
    # Rings (G031–G045)
    ("G031", "P. Petrounias",   "GRE", 9.00),
    ("G032", "Q. Liu",          "CHN", 8.70),
    ("G033", "R. Nagornyy",     "RUS", 8.55),
    ("G034", "S. Eleftherios",  "GRE", 8.80),
    ("G035", "T. Abliazin",     "RUS", 8.65),
    ("G036", "U. Zanetti",      "ITA", 8.50),
    ("G037", "V. Landi",        "USA", 8.40),
    ("G038", "W. Radivilov",    "UKR", 8.30),
    ("G039", "X. Chosa",        "JPN", 8.60),
    ("G040", "Y. Ahmad",        "MAS", 8.20),
    ("G041", "Z. Budnik",       "POL", 8.35),
    ("G042", "A. Durand",       "FRA", 8.45),
    ("G043", "B. Malone",       "GBR", 8.25),
    ("G044", "C. Hyodo",        "JPN", 8.75),
    ("G045", "D. Popa",         "ROU", 8.10),
    # Vault (G046–G060)
    ("G046", "E. Yulo",         "PHI", 9.10),
    ("G047", "F. Blanik",       "FRA", 8.80),
    ("G048", "G. Dewey",        "USA", 8.70),
    ("G049", "H. Kenzo",        "JPN", 8.60),
    ("G050", "I. Sarkany",      "HUN", 8.50),
    ("G051", "J. Kolman",       "CZE", 8.40),
    ("G052", "K. Yulo",         "PHI", 8.90),
    ("G053", "L. Lustunov",    "RUS", 8.55),
    ("G054", "M. Cojocar",      "ROU", 8.35),
    ("G055", "N. Endo",         "JPN", 8.65),
    ("G056", "O. Cukrov",       "CRO", 8.25),
    ("G057", "P. Vlasenko",     "UKR", 8.45),
    ("G058", "Q. Ali",          "EGY", 8.20),
    ("G059", "R. Matos",        "BRA", 8.30),
    ("G060", "S. Bui",          "VIE", 8.75),
    # Parallel Bars (G061–G075)
    ("G061", "T. Stretton",     "GBR", 8.50),
    ("G062", "U. Molinari",     "ITA", 8.65),
    ("G063", "V. Nguyen",       "VIE", 8.40),
    ("G064", "W. Dolgopyat",    "ISR", 8.55),
    ("G065", "X. Belyavskiy",   "RUS", 8.30),
    ("G066", "Y. Kulak",        "POL", 8.20),
    ("G067", "Z. Narimanov",    "AZE", 8.45),
    ("G068", "A. Giorgidze",    "GEO", 8.35),
    ("G069", "B. Nguyen",       "GER", 8.60),
    ("G070", "C. Davtyan",      "ARM", 8.25),
    ("G071", "D. Berki",        "HUN", 8.70),
    ("G072", "E. McClenaghan",  "IRL", 8.80),
    ("G073", "F. Landi",        "USA", 8.45),
    ("G074", "G. Lin",          "TPE", 8.35),
    ("G075", "H. Tvorogal",     "LTU", 8.15),
    # High Bar (G076–G090)
    ("G076", "I. Epke",         "NED", 8.60),
    ("G077", "J. Zanetti",      "ITA", 8.45),
    ("G078", "K. Sam",          "GBR", 8.70),
    ("G079", "L. Dolgopyat",    "ISR", 8.55),
    ("G080", "M. Hammoud",      "GBR", 8.40),
    ("G081", "N. Uchimura",     "JPN", 9.00),
    ("G082", "O. Kulesza",      "POL", 8.25),
    ("G083", "P. Hegyes",       "HUN", 8.35),
    ("G084", "Q. Belyavskiy",   "RUS", 8.50),
    ("G085", "R. Bretschneider","GER", 8.65),
    ("G086", "S. Radzivil",     "UZB", 8.30),
    ("G087", "T. Yulo",         "PHI", 8.75),
    ("G088", "U. Guczoghy",     "HUN", 8.45),
    ("G089", "V. Hristov",      "BUL", 8.20),
    ("G090", "W. Karimi",       "GER", 8.55),
]

MENS_EVENT_MAP = {
    "Floor":         [f"G{i:03d}" for i in range(1,  16)],
    "Pommel Horse":  [f"G{i:03d}" for i in range(16, 31)],
    "Rings":         [f"G{i:03d}" for i in range(31, 46)],
    "Vault":         [f"G{i:03d}" for i in range(46, 61)],
    "Parallel Bars": [f"G{i:03d}" for i in range(61, 76)],
    "High Bar":      [f"G{i:03d}" for i in range(76, 91)],
}

WOMENS_GYMNASTS = [
    # Vault (W001–W023)
    ("W001", "A. Biles",        "USA", 9.20),
    ("W002", "B. Andrade",      "BRA", 8.80),
    ("W003", "C. Lustunov",    "RUS", 8.70),
    ("W004", "D. Jurca",        "ROU", 8.50),
    ("W005", "E. Derwael",      "BEL", 8.60),
    ("W006", "F. Larrion",      "ESP", 8.40),
    ("W007", "G. Ferlito",      "ITA", 8.55),
    ("W008", "H. Iliankova",    "RUS", 8.65),
    ("W009", "I. Tang",         "CHN", 8.75),
    ("W010", "J. Kaeslin",      "SUI", 8.45),
    ("W011", "K. Carey",        "USA", 9.00),
    ("W012", "L. Nabieva",      "RUS", 8.30),
    ("W013", "M. Melnikova",    "RUS", 8.60),
    ("W014", "N. Paseka",       "RUS", 8.70),
    ("W015", "O. Steingruber",  "SUI", 8.50),
    ("W016", "P. Doan",         "CAN", 8.35),
    ("W017", "Q. Afanasyeva",   "RUS", 8.45),
    ("W018", "R. Ferrari",      "ITA", 8.55),
    ("W019", "S. Moors",        "CAN", 8.40),
    ("W020", "T. Cheng",        "CHN", 8.65),
    ("W021", "U. Denis",        "FRA", 8.30),
    ("W022", "V. Petrova",      "BUL", 8.20),
    ("W023", "W. Huzan",        "CRO", 8.25),
    # Uneven Bars (W024–W045)
    ("W024", "X. Derwael",      "BEL", 9.00),
    ("W025", "Y. Kocian",       "USA", 8.80),
    ("W026", "Z. Nabieva",      "RUS", 8.70),
    ("W027", "A. Levi",         "ISR", 8.60),
    ("W028", "B. Seitz",        "GER", 8.90),
    ("W029", "C. Tweddle",      "GBR", 8.75),
    ("W030", "D. Chuso",        "RUS", 8.55),
    ("W031", "E. Steingruber",  "SUI", 8.45),
    ("W032", "F. Mustafina",    "RUS", 8.65),
    ("W033", "G. Jurca",        "ROU", 8.40),
    ("W034", "H. Ferrari",      "ITA", 8.30),
    ("W035", "I. Hernandez",    "MEX", 8.50),
    ("W036", "J. Chole",        "FRA", 8.60),
    ("W037", "K. Akhaimova",    "RUS", 8.35),
    ("W038", "L. Voronova",     "RUS", 8.20),
    ("W039", "M. Sands",        "BAH", 8.55),
    ("W040", "N. Barbosu",      "ROU", 8.45),
    ("W041", "O. Iliankova",    "RUS", 8.70),
    ("W042", "P. Bui",          "VIE", 8.25),
    ("W043", "Q. Luo",          "CHN", 8.80),
    ("W044", "R. Sloane",       "USA", 8.50),
    ("W045", "S. Kinsella",     "GBR", 8.40),
    # Beam (W046–W067)
    ("W046", "T. Lee",          "USA", 9.10),
    ("W047", "U. Coline",       "FRA", 8.65),
    ("W048", "V. Skinner",      "USA", 8.55),
    ("W049", "W. Kramarenko",   "UKR", 8.45),
    ("W050", "X. Alfeeva",      "RUS", 8.70),
    ("W051", "Y. Larrion",      "ESP", 8.40),
    ("W052", "Z. Ilyankova",    "RUS", 8.60),
    ("W053", "A. Ponor",        "ROU", 8.75),
    ("W054", "B. Felix",        "USA", 8.50),
    ("W055", "C. Cheng",        "CHN", 8.65),
    ("W056", "D. Gadirova",     "GBR", 8.55),
    ("W057", "E. Ashram",       "ISR", 8.45),
    ("W058", "F. Moors",        "CAN", 8.35),
    ("W059", "G. Dominici",     "ITA", 8.30),
    ("W060", "H. Pena",         "VEN", 8.20),
    ("W061", "I. Yang",         "CHN", 8.80),
    ("W062", "J. Cojocar",      "ROU", 8.40),
    ("W063", "K. Osaki",        "JPN", 8.60),
    ("W064", "L. Schaefer",     "GER", 8.45),
    ("W065", "M. Morgan",       "GBR", 8.35),
    ("W066", "N. Bui",          "VIE", 8.25),
    ("W067", "O. Lustunov",    "RUS", 8.70),
    # Floor (W068–W090)
    ("W068", "P. Biles",        "USA", 9.30),
    ("W069", "Q. Andrade",      "BRA", 8.85),
    ("W070", "R. Dos Santos",   "BRA", 8.70),
    ("W071", "S. Eaker",        "USA", 8.60),
    ("W072", "T. Grozdova",     "BUL", 8.50),
    ("W073", "U. Charkasova",   "UKR", 8.45),
    ("W074", "V. Coline",       "FRA", 8.55),
    ("W075", "W. Gadirova",     "GBR", 8.65),
    ("W076", "X. Larrion",      "ESP", 8.40),
    ("W077", "Y. Levi",         "ISR", 8.35),
    ("W078", "Z. Tang",         "CHN", 8.75),
    ("W079", "A. Ponor",        "ROU", 8.55),
    ("W080", "B. Orozco",       "USA", 8.45),
    ("W081", "C. Kocian",       "USA", 8.60),
    ("W082", "D. Ilyankova",    "RUS", 8.50),
    ("W083", "E. Melnikova",    "RUS", 8.65),
    ("W084", "F. Jurca",        "ROU", 8.30),
    ("W085", "G. Steingruber",  "SUI", 8.40),
    ("W086", "H. Dominici",     "ITA", 8.25),
    ("W087", "I. Carey",        "USA", 8.70),
    ("W088", "J. Akhaimova",    "RUS", 8.35),
    ("W089", "K. Lee",          "KOR", 8.55),
    ("W090", "L. Morgan",       "AUS", 8.45),
]

WOMENS_EVENT_MAP = {
    "Vault":       [f"W{i:03d}" for i in range(1,  24)],
    "Uneven Bars": [f"W{i:03d}" for i in range(24, 46)],
    "Beam":        [f"W{i:03d}" for i in range(46, 68)],
    "Floor":       [f"W{i:03d}" for i in range(68, 91)],
}

# ---------------------------------------------------------------------------
# Score generation
# ---------------------------------------------------------------------------

def build_gymnast_lookup(gymnast_list):
    return {g[0]: g for g in gymnast_list}


def generate_scores(gymnast_quality, panel, gymnast_country, inject_anomaly=False):
    """
    Return (e_scores_list, final_score).
    panel: list of 7 entries — first 6 are E-judges, last is the E-control judge.
    """
    e_judges = panel[:-1]
    e_scores = []
    for idx, judge in enumerate(e_judges):
        jid, jname, jcountry, leniency, consistency, home_bias_extra = judge
        home_bonus = home_bias_extra if gymnast_country == jcountry else 0.0
        noise = random.gauss(0, consistency)
        score = gymnast_quality + leniency + home_bonus + noise
        # Anomaly: judge at position E4 gets a big swing
        if inject_anomaly and idx == 3:
            score += random.choice([-0.65, +0.65])
        e_scores.append((judge, round_score(score)))

    fs = final_e_score([s for _, s in e_scores])
    return e_scores, fs


def build_rows(comp_id, comp_name, comp_date, round_name,
               apparatus, gymnast_entry, gymnast_lookup, panel, seq):
    gid, gname, gcountry, gquality = gymnast_lookup[gymnast_entry]

    quality_jitter = random.gauss(0, 0.05)
    effective_quality = gquality + quality_jitter
    inject_anomaly = random.random() < 0.08

    e_scores, fs = generate_scores(
        effective_quality, panel, gcountry, inject_anomaly=inject_anomaly
    )

    rcode = ROUND_CODES[round_name]
    pid = perf_id(comp_id, rcode, apparatus, seq)
    rows = []

    for idx, (judge, score) in enumerate(e_scores):
        jid, jname, jcountry, *_ = judge
        pos = f"E{idx + 1}"
        note = ""
        if gcountry == jcountry:
            note = "Own-country judge"
        dev = round(score - fs, 3)
        if abs(dev) > 0.5:
            note = (note + (" " if note else "") + "Red flag").strip()
        elif abs(dev) > 0.3:
            note = (note + (" " if note else "") + "Amber flag").strip()

        rows.append([
            comp_id, comp_name, comp_date, round_name, apparatus,
            pid, gid, gname, gcountry,
            jid, jname, jcountry, pos, "E",
            f"{score:.2f}", f"{fs:.3f}", note
        ])

    # E-control score: E-control is all or nothing, so every performance gets one
    ctrl = panel[-1]
    _, _, _, _, consistency, _ = ctrl
    ctrl_score = round_score(effective_quality + random.gauss(0, consistency))
    control_row = [pid, f"{ctrl_score:.2f}"]

    return rows, control_row


# ---------------------------------------------------------------------------
# CSV writer
# ---------------------------------------------------------------------------

HEADER = [
    "competition_id", "competition_name", "competition_date",
    "round", "apparatus", "performance_id",
    "gymnast_id", "gymnast_name", "gymnast_country",
    "judge_id", "judge_name", "judge_country",
    "panel_position", "score_role",
    "e_score", "final_e_score", "notes"
]

CONTROL_HEADER = ["performance_id", "control_score"]


def generate_dataset(comp_id, comp_name, comp_date, events_map,
                     gymnast_list, panels, output_path):
    """
    panels: dict mapping apparatus name → list of 7 judge tuples
    Writes the scores to output_path and the E-control scores to <output_path stem>_control.csv.
    """
    gymnast_lookup = build_gymnast_lookup(gymnast_list)
    rows = []
    control_rows = []
    seq_counter = {}

    for round_name in ROUNDS:
        for apparatus, gymnast_ids in events_map.items():
            panel = panels[apparatus]
            seq_counter.setdefault(apparatus, 1)

            if round_name == "Apparatus Final":
                subset = gymnast_ids[:8]
            elif round_name == "Team Final":
                subset = gymnast_ids[:12]
            else:
                subset = gymnast_ids

            for gid in subset:
                r, control_row = build_rows(
                    comp_id, comp_name, comp_date, round_name,
                    apparatus, gid, gymnast_lookup, panel,
                    seq_counter[apparatus]
                )
                rows.extend(r)
                control_rows.append(control_row)
                seq_counter[apparatus] += 1

    with open(output_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)

    control_path = output_path.replace(".csv", "_control.csv")
    with open(control_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(CONTROL_HEADER)
        w.writerows(control_rows)

    print(f"Written {len(rows)} rows to {output_path} and {len(control_rows)} E-control scores to {control_path}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    generate_dataset(
        comp_id="MWCH2025",
        comp_name="Men's World Championships 2025",
        comp_date="2025-10-14",
        events_map=MENS_EVENT_MAP,
        gymnast_list=MENS_GYMNASTS,
        panels=MENS_PANELS,
        output_path=str(DATA_DIR / "sample_mens_wch2025.csv"),
    )

    generate_dataset(
        comp_id="WWCH2025",
        comp_name="Women's World Championships 2025",
        comp_date="2025-10-16",
        events_map=WOMENS_EVENT_MAP,
        gymnast_list=WOMENS_GYMNASTS,
        panels=WOMENS_PANELS,
        output_path=str(DATA_DIR / "sample_womens_wch2025.csv"),
    )
