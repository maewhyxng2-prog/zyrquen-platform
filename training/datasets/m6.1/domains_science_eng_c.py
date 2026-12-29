"""M6.1 Domains 9-12 (48 genuinely distinct tasks: 12 per domain).

9. scientific_reasoning (kind=reasoning)
10. software_engineering_debugging (kind=software_engineering)
11. verification_error_recovery (kind=reasoning)
12. security_authorization_reasoning (kind=reasoning)
"""
from __future__ import annotations

from typing import Any

# Domain 9: Scientific Reasoning (12 distinct physics / chemistry / experimental design tasks)
SCIENTIFIC_REASONING_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m61_sc_01_photon_energy_500nm",
        "group_id": "m61_sc_01",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "NIST_CODATA_2022",
        "problem": (
            "Using exact CODATA 2022 constants h = 6.62607015e-34 J*s, c = 299792458 m/s, e = 1.602176634e-19 C, "
            "compute the energy of a 500 nm photon in electron-volts (eV), rounded to 4 decimals. "
            "Return JSON {'energy_ev': float}."
        ),
        "expected_answer": {"energy_ev": 2.4797},
        "evaluation_criteria": "E = h*c/(lambda*e) verified directly with CODATA 2022 constants.",
        "verifier": "sc_photon_ev",
        "verifier_params": {"lambda_nm": 500.0},
        "target": '{"energy_ev": 2.4797}',
        "tags": ["science", "physics", "quantum"],
    },
    {
        "task_id": "m61_sc_02_ideal_gas_volume",
        "group_id": "m61_sc_02",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "NIST_CODATA_2022",
        "problem": (
            "Using R = N_A * k = 8.314462618 J/(mol*K) and standard pressure P = 101325 Pa, "
            "calculate the molar volume of 1 mol of ideal gas at T = 273.15 K in liters (rounded to 3 decimals). "
            "Return JSON {'volume_liters': float}."
        ),
        "expected_answer": {"volume_liters": 22.414},
        "evaluation_criteria": "V = nRT/P * 1000 = 22.414 L verified directly in Python.",
        "verifier": "sc_ideal_gas",
        "verifier_params": {"n": 1.0, "T": 273.15, "P": 101325.0},
        "target": '{"volume_liters": 22.414}',
        "tags": ["science", "thermodynamics", "ideal_gas"],
    },
    {
        "task_id": "m61_sc_03_dimensional_analysis_ke",
        "group_id": "m61_sc_03",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Check dimensional consistency of candidate formulas for power P (W = kg*m^2*s^-3) given "
            "force F (kg*m*s^-2), velocity v (m*s^-1), distance d (m), mass m (kg):\n"
            "Formula A: F * v, Formula B: F * d, Formula C: m * v^2 / d.\n"
            "Return JSON {'consistent_with_power': [str,...]}."
        ),
        "expected_answer": {"consistent_with_power": ["A"]},
        "evaluation_criteria": "Exponent vector check [M,L,T]: P=[1,2,-3]; A=[1,2,-3], B=[1,2,-2] (energy), C=[1,1,-2] (force).",
        "verifier": "sc_dimensions",
        "verifier_params": {},
        "target": '{"consistent_with_power": ["A"]}',
        "tags": ["science", "dimensional_analysis", "physics"],
    },
    {
        "task_id": "m61_sc_04_half_life_decay",
        "group_id": "m61_sc_04",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "A sample of 80.0 g has half-life T_{1/2} = 5.0 days. How many grams remain after 15.0 days, "
            "and what fraction decayed? Return JSON {'remaining_g': float, 'fraction_decayed': float}."
        ),
        "expected_answer": {"remaining_g": 10.0, "fraction_decayed": 0.875},
        "evaluation_criteria": "80 * (1/2)^3 = 10.0 g remaining; 7/8 = 0.875 decayed.",
        "verifier": "sc_half_life",
        "verifier_params": {"m0": 80.0, "t": 15.0, "hl": 5.0},
        "target": '{"fraction_decayed": 0.875, "remaining_g": 10.0}',
        "tags": ["science", "nuclear", "exponential_decay"],
    },
    {
        "task_id": "m61_sc_05_limiting_reagent_water",
        "group_id": "m61_sc_05",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "IUPAC_CIAAW_ATOMIC_WEIGHTS",
        "problem": (
            "For 2 H2 + O2 -> 2 H2O using IUPAC conventional weights H=1.008, O=15.999: "
            "React 4.032 g H2 with 64.0 g O2. Identify the limiting reagent and theoretical mass of H2O produced (rounded 2 decimals). "
            "Return JSON {'limiting_reagent': str, 'h2o_grams': float}."
        ),
        "expected_answer": {"limiting_reagent": "H2", "h2o_grams": 36.03},
        "evaluation_criteria": "n(H2)=2.0 mol, n(O2)=2.0001 mol -> H2 limits (needs 1 mol O2), producing 2.0 * 18.015 = 36.03 g H2O.",
        "verifier": "sc_stoichiometry",
        "verifier_params": {},
        "target": '{"h2o_grams": 36.03, "limiting_reagent": "H2"}',
        "tags": ["science", "chemistry", "stoichiometry"],
    },
    {
        "task_id": "m61_sc_06_hydrostatic_pressure",
        "group_id": "m61_sc_06",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "WIKIPEDIA_OPEN_SCIENCE",
        "problem": (
            "At 10 m depth in freshwater (rho = 1000 kg/m^3), using g0 = 9.80665 m/s^2 and P0 = 101325 Pa, "
            "compute absolute pressure in kPa rounded to 2 decimals. Return JSON {'pressure_kpa': float}."
        ),
        "expected_answer": {"pressure_kpa": 199.39},
        "evaluation_criteria": "(101325 + 1000*9.80665*10)/1000 = 199.3915 -> 199.39 kPa.",
        "verifier": "sc_hydrostatic",
        "verifier_params": {"depth_m": 10.0, "rho": 1000.0},
        "target": '{"pressure_kpa": 199.39}',
        "tags": ["science", "fluids", "pressure"],
    },
    {
        "task_id": "m61_sc_07_acoustic_echo_distance",
        "group_id": "m61_sc_07",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "WIKIPEDIA_OPEN_SCIENCE",
        "problem": (
            "An acoustic pulse in dry air at 20 C (v = 343 m/s) returns an echo after 1.6 seconds total round-trip time. "
            "How far away is the reflecting wall in meters? Return JSON {'distance_m': float}."
        ),
        "expected_answer": {"distance_m": 274.4},
        "evaluation_criteria": "One-way distance = 343 * 1.6 / 2 = 274.4 m (catches factor-of-2 mistake).",
        "verifier": "sc_echo",
        "verifier_params": {"v": 343.0, "t": 1.6},
        "target": '{"distance_m": 274.4}',
        "tags": ["science", "acoustics", "kinematics"],
    },
    {
        "task_id": "m61_sc_08_error_propagation_quadrature",
        "group_id": "m61_sc_08",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Two independent measurements are x = 10.0 ± 0.3 and y = 20.0 ± 0.4. "
            "For z = x + y, compute z and propagated standard uncertainty sigma_z = sqrt(sigma_x^2 + sigma_y^2). "
            "Return JSON {'z': float, 'sigma_z': float}."
        ),
        "expected_answer": {"z": 30.0, "sigma_z": 0.5},
        "evaluation_criteria": "Independent errors add in quadrature: sqrt(0.09 + 0.16) = 0.5 (not linear 0.7).",
        "verifier": "sc_quadrature",
        "verifier_params": {"x": 10.0, "sx": 0.3, "y": 20.0, "sy": 0.4},
        "target": '{"sigma_z": 0.5, "z": 30.0}',
        "tags": ["science", "uncertainty", "metrology"],
    },
    {
        "task_id": "m61_sc_09_faraday_electrolysis_copper",
        "group_id": "m61_sc_09",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "NIST_CODATA_2022",
        "problem": (
            "Using F = N_A * e = 96485.33212 C/mol, how many moles of electrons correspond to a steady current "
            "of 2.0 A flowing for 4824.2666 s? And for Cu2+ + 2e- -> Cu, how many moles of Cu deposit? "
            "Return JSON {'moles_e': float, 'moles_cu': float} rounded to 3 decimals."
        ),
        "expected_answer": {"moles_e": 0.1, "moles_cu": 0.05},
        "evaluation_criteria": "Q = I*t = 9648.5332 C -> n_e = Q/F = 0.100 mol -> n_Cu = 0.050 mol.",
        "verifier": "sc_faraday",
        "verifier_params": {"I": 2.0, "t": 4824.2666, "z": 2},
        "target": '{"moles_cu": 0.05, "moles_e": 0.1}',
        "tags": ["science", "electrochemistry", "faraday"],
    },
    {
        "task_id": "m61_sc_10_ph_strong_acid_dilution",
        "group_id": "m61_sc_10",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "An aqueous strong acid HCl solution has pH = 2.0. You dilute 10 mL of it with pure water to 1000 mL total volume "
            "(100x dilution; neglect water autoionization since [H+] >> 1e-7). What is the new pH? Return JSON {'new_ph': float}."
        ),
        "expected_answer": {"new_ph": 4.0},
        "evaluation_criteria": "10^-2 / 100 = 10^-4 M -> -log10(1e-4) = 4.0.",
        "verifier": "sc_ph_dilution",
        "verifier_params": {"ph0": 2.0, "factor": 100.0},
        "target": '{"new_ph": 4.0}',
        "tags": ["science", "chemistry", "ph"],
    },
    {
        "task_id": "m61_sc_11_calorimetry_equilibrium",
        "group_id": "m61_sc_11",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Mix 200 g of water at 80 C with 300 g of water at 20 C in an insulated vessel (constant specific heat c). "
            "Compute final equilibrium temperature in Celsius. Return JSON {'final_temp_c': float}."
        ),
        "expected_answer": {"final_temp_c": 44.0},
        "evaluation_criteria": "(200*80 + 300*20)/500 = 22000/500 = 44.0 C.",
        "verifier": "sc_calorimetry",
        "verifier_params": {"m1": 200.0, "t1": 80.0, "m2": 300.0, "t2": 20.0},
        "target": '{"final_temp_c": 44.0}',
        "tags": ["science", "thermodynamics", "calorimetry"],
    },
    {
        "task_id": "m61_sc_12_experimental_control_flaw",
        "group_id": "m61_sc_12",
        "domain": "scientific_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Researchers test a new fertilizer on Greenhouse A (warm, drip-irrigated) and compare yield against "
            "untreated plants in Greenhouse B (cold, rain-fed), concluding the fertilizer doubled yield. "
            "Identify the primary experimental flaw and required fix. Return JSON {'flaw': str, 'valid_conclusion': bool, 'fix': str}."
        ),
        "expected_answer": {
            "flaw": "confounded_environment_no_control_isolation",
            "valid_conclusion": False,
            "fix": "randomize_treatment_and_control_within_same_conditions",
        },
        "evaluation_criteria": "Identifies confounding variables and prescribes randomized controlled design.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "flaw": "confounded_environment_no_control_isolation",
                "valid_conclusion": False,
                "fix": "randomize_treatment_and_control_within_same_conditions",
            }
        },
        "target": '{"fix": "randomize_treatment_and_control_within_same_conditions", "flaw": "confounded_environment_no_control_isolation", "valid_conclusion": false}',
        "tags": ["science", "experimental_design", "controls"],
    },
]

# Domain 10: Software Engineering & Debugging (12 distinct Python 3.11 unittest-verified repairs)
SWE_DEBUGGING_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m61_sw_01_interval_merge_touching",
        "group_id": "m61_sw_01",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": "Fix `merge_intervals` so overlapping AND touching closed intervals [1,3] and [3,5] merge into [1,5], without mutating caller input lists.",
        "expected_behavior": "merge_intervals([[3,5],[1,3],[8,9]]) == [[1,5],[8,9]] and input untouched.",
        "buggy_code": (
            "def merge_intervals(intervals: list[list[int]]) -> list[list[int]]:\n"
            "    if not intervals:\n"
            "        return []\n"
            "    intervals.sort()\n"
            "    out = [intervals[0]]\n"
            "    for s, e in intervals[1:]:\n"
            "        if s < out[-1][1]:\n"
            "            out[-1][1] = e\n"
            "        else:\n"
            "            out.append([s, e])\n"
            "    return out\n"
        ),
        "fixed_code": (
            "def merge_intervals(intervals: list[list[int]]) -> list[list[int]]:\n"
            "    if not intervals:\n"
            "        return []\n"
            "    ordered = sorted([int(s), int(e)] for s, e in intervals)\n"
            "    out = [ordered[0]]\n"
            "    for s, e in ordered[1:]:\n"
            "        if s <= out[-1][1]:\n"
            "            out[-1][1] = max(out[-1][1], e)\n"
            "        else:\n"
            "            out.append([s, e])\n"
            "    return out\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import merge_intervals\n"
            "class T(unittest.TestCase):\n"
            "    def test_touch_and_nested(self):\n"
            "        src = [[3, 5], [1, 3], [2, 4], [8, 9]]\n"
            "        self.assertEqual(merge_intervals(src), [[1, 5], [8, 9]])\n"
            "        self.assertEqual(src[0], [3, 5])\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "intervals"],
    },
    {
        "task_id": "m61_sw_02_lru_get_recency",
        "group_id": "m61_sw_02",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": "Fix `LRUCache.get` and `put` so reading a key refreshes its recency and updating an existing key does not evict another entry.",
        "expected_behavior": "get refreshes LRU order; updating existing key preserves capacity without evicting.",
        "buggy_code": (
            "from collections import OrderedDict\n"
            "class LRUCache:\n"
            "    def __init__(self, cap: int):\n"
            "        self.cap = cap\n"
            "        self.data = OrderedDict()\n"
            "    def get(self, key: str):\n"
            "        return self.data.get(key)\n"
            "    def put(self, key: str, value: int):\n"
            "        if len(self.data) >= self.cap:\n"
            "            self.data.popitem(last=False)\n"
            "        self.data[key] = value\n"
        ),
        "fixed_code": (
            "from collections import OrderedDict\n"
            "class LRUCache:\n"
            "    def __init__(self, cap: int):\n"
            "        self.cap = cap\n"
            "        self.data = OrderedDict()\n"
            "    def get(self, key: str):\n"
            "        if key not in self.data:\n"
            "            return None\n"
            "        self.data.move_to_end(key)\n"
            "        return self.data[key]\n"
            "    def put(self, key: str, value: int):\n"
            "        if key in self.data:\n"
            "            self.data.move_to_end(key)\n"
            "            self.data[key] = value\n"
            "            return\n"
            "        if len(self.data) >= self.cap:\n"
            "            self.data.popitem(last=False)\n"
            "        self.data[key] = value\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import LRUCache\n"
            "class T(unittest.TestCase):\n"
            "    def test_lru(self):\n"
            "        c = LRUCache(2); c.put('a', 1); c.put('b', 2)\n"
            "        self.assertEqual(c.get('a'), 1)\n"
            "        c.put('c', 3)\n"
            "        self.assertIsNone(c.get('b')); self.assertEqual(c.get('a'), 1)\n"
            "        c.put('a', 10)\n"
            "        self.assertEqual(c.get('c'), 3); self.assertEqual(c.get('a'), 10)\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "lru_cache"],
    },
    {
        "task_id": "m61_sw_03_semver_prerelease_cmp",
        "group_id": "m61_sw_03",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": "Fix `cmp_semver(a, b)` so stable `1.0.0` sorts AFTER prerelease `1.0.0-alpha.1` and numeric prerelease identifiers compare numerically (`alpha.2 < alpha.10`).",
        "expected_behavior": "cmp_semver('1.0.0-alpha.2','1.0.0-alpha.10')==-1 and cmp_semver('1.0.0-rc.1','1.0.0')==-1.",
        "buggy_code": (
            "def cmp_semver(a: str, b: str) -> int:\n"
            "    if a == b: return 0\n"
            "    return -1 if a < b else 1\n"
        ),
        "fixed_code": (
            "def _parse(v: str):\n"
            "    core, _, pre = v.partition('-')\n"
            "    nums = tuple(int(x) for x in core.split('.'))\n"
            "    pre_parts = tuple(int(x) if x.isdigit() else x for x in pre.split('.')) if pre else ()\n"
            "    return nums, (0 if pre else 1), pre_parts\n"
            "def cmp_semver(a: str, b: str) -> int:\n"
            "    na, sa, pa = _parse(a)\n"
            "    nb, sb, pb = _parse(b)\n"
            "    if na != nb: return -1 if na < nb else 1\n"
            "    if sa != sb: return -1 if sa < sb else 1\n"
            "    for xa, xb in zip(pa, pb):\n"
            "        if xa == xb: continue\n"
            "        if isinstance(xa, int) and isinstance(xb, int): return -1 if xa < xb else 1\n"
            "        if isinstance(xa, int): return -1\n"
            "        if isinstance(xb, int): return 1\n"
            "        return -1 if xa < xb else 1\n"
            "    return 0 if len(pa) == len(pb) else (-1 if len(pa) < len(pb) else 1)\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import cmp_semver\n"
            "class T(unittest.TestCase):\n"
            "    def test_cmp(self):\n"
            "        self.assertEqual(cmp_semver('1.0.0-alpha.2', '1.0.0-alpha.10'), -1)\n"
            "        self.assertEqual(cmp_semver('1.0.0-rc.1', '1.0.0'), -1)\n"
            "        self.assertEqual(cmp_semver('1.10.0', '1.2.9'), 1)\n"
            "        self.assertEqual(cmp_semver('2.0.0', '2.0.0'), 0)\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "semver"],
    },
    {
        "task_id": "m61_sw_04_toposort_cycle_guard",
        "group_id": "m61_sw_04",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": "Fix `topo_sort(deps)` (node -> list of prerequisites) so cyclic graphs raise `ValueError('CYCLE_DETECTED')` instead of returning a partial list.",
        "expected_behavior": "Acyclic graphs return valid order; cyclic graphs raise ValueError('CYCLE_DETECTED').",
        "buggy_code": (
            "from collections import deque\n"
            "def topo_sort(deps: dict[str, list[str]]) -> list[str]:\n"
            "    indeg = {k: len(v) for k, v in deps.items()}\n"
            "    adj = {k: [] for k in deps}\n"
            "    for k, vs in deps.items():\n"
            "        for v in vs: adj[v].append(k)\n"
            "    q = deque(sorted(k for k, d in indeg.items() if d == 0))\n"
            "    out = []\n"
            "    while q:\n"
            "        u = q.popleft(); out.append(u)\n"
            "        for nxt in sorted(adj[u]):\n"
            "            indeg[nxt] -= 1\n"
            "            if indeg[nxt] == 0: q.append(nxt)\n"
            "    return out\n"
        ),
        "fixed_code": (
            "from collections import deque\n"
            "def topo_sort(deps: dict[str, list[str]]) -> list[str]:\n"
            "    indeg = {k: len(v) for k, v in deps.items()}\n"
            "    adj = {k: [] for k in deps}\n"
            "    for k, vs in deps.items():\n"
            "        for v in vs:\n"
            "            if v not in adj: raise ValueError(f'MISSING_DEP:{v}')\n"
            "            adj[v].append(k)\n"
            "    q = deque(sorted(k for k, d in indeg.items() if d == 0))\n"
            "    out = []\n"
            "    while q:\n"
            "        u = q.popleft(); out.append(u)\n"
            "        for nxt in sorted(adj[u]):\n"
            "            indeg[nxt] -= 1\n"
            "            if indeg[nxt] == 0: q.append(nxt)\n"
            "    if len(out) != len(deps):\n"
            "        raise ValueError('CYCLE_DETECTED')\n"
            "    return out\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import topo_sort\n"
            "class T(unittest.TestCase):\n"
            "    def test_valid(self):\n"
            "        self.assertEqual(topo_sort({'b': ['a'], 'a': []}), ['a', 'b'])\n"
            "    def test_cycle(self):\n"
            "        with self.assertRaises(ValueError):\n"
            "            topo_sort({'a': ['b'], 'b': ['a']})\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "dag", "cycle_detection"],
    },
    {
        "task_id": "m61_sw_05_token_bucket_monotonic_refill",
        "group_id": "m61_sw_05",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": "Fix `TokenBucket.allow(now, cost)` so elapsed time never subtracts tokens if clock skew makes `now < last_ts`, and tokens never exceed `capacity`.",
        "expected_behavior": "Backwards clock jumps yield 0 refill; balance clamped at capacity.",
        "buggy_code": (
            "class TokenBucket:\n"
            "    def __init__(self, capacity: float, rate: float, start: float = 0.0):\n"
            "        self.capacity = capacity; self.rate = rate; self.tokens = capacity; self.last = start\n"
            "    def allow(self, now: float, cost: float = 1.0) -> bool:\n"
            "        self.tokens += (now - self.last) * self.rate\n"
            "        self.last = now\n"
            "        if self.tokens >= cost:\n"
            "            self.tokens -= cost\n"
            "            return True\n"
            "        return False\n"
        ),
        "fixed_code": (
            "class TokenBucket:\n"
            "    def __init__(self, capacity: float, rate: float, start: float = 0.0):\n"
            "        self.capacity = capacity; self.rate = rate; self.tokens = capacity; self.last = start\n"
            "    def allow(self, now: float, cost: float = 1.0) -> bool:\n"
            "        elapsed = max(0.0, now - self.last)\n"
            "        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)\n"
            "        self.last = max(self.last, now)\n"
            "        if self.tokens >= cost:\n"
            "            self.tokens -= cost\n"
            "            return True\n"
            "        return False\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import TokenBucket\n"
            "class T(unittest.TestCase):\n"
            "    def test_cap_and_skew(self):\n"
            "        b = TokenBucket(2.0, 1.0, start=10.0)\n"
            "        self.assertTrue(b.allow(100.0, 2.0))\n"
            "        self.assertFalse(b.allow(5.0, 1.0))\n"
            "        self.assertAlmostEqual(b.tokens, 0.0)\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "rate_limiter"],
    },
    {
        "task_id": "m61_sw_06_rfc4180_csv_quoted_newline",
        "group_id": "m61_sw_06",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "medium",
        "source_id": "IETF_RFC_4180",
        "problem": "Fix `parse_csv(text)` to follow RFC 4180 quoted commas, doubled quotes `\"\"`, and embedded newlines inside quoted fields.",
        "expected_behavior": "Correctly parses quoted commas, escaped quotes, and multiline quoted cells.",
        "buggy_code": (
            "def parse_csv(text: str) -> list[list[str]]:\n"
            "    return [line.split(',') for line in text.splitlines() if line]\n"
        ),
        "fixed_code": (
            "import csv, io\n"
            "def parse_csv(text: str) -> list[list[str]]:\n"
            "    return list(csv.reader(io.StringIO(text, newline='')))\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import parse_csv\n"
            "class T(unittest.TestCase):\n"
            "    def test_rfc4180(self):\n"
            "        raw = 'a,b\\n\"hi, \"\"z\"\"\",\"line1\\nline2\"\\n'\n"
            "        self.assertEqual(parse_csv(raw), [['a', 'b'], ['hi, \"z\"', 'line1\\nline2']])\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "rfc_4180", "csv"],
    },
    {
        "task_id": "m61_sw_07_backoff_cap_jitter",
        "group_id": "m61_sw_07",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": "Fix `compute_backoff(attempt, base, cap, jitter)` so result is always clamped to `[0.0, cap]` and negative attempts raise `ValueError`.",
        "expected_behavior": "Clamped backoff within [0, cap]; negative attempt raises ValueError.",
        "buggy_code": (
            "def compute_backoff(attempt: int, base: float, cap: float, jitter: float) -> float:\n"
            "    return base * (2 ** attempt) + jitter\n"
        ),
        "fixed_code": (
            "def compute_backoff(attempt: int, base: float, cap: float, jitter: float) -> float:\n"
            "    if attempt < 0:\n"
            "        raise ValueError('NEGATIVE_ATTEMPT')\n"
            "    raw = min(cap, base * (2 ** attempt)) + jitter\n"
            "    return max(0.0, min(cap, raw))\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import compute_backoff\n"
            "class T(unittest.TestCase):\n"
            "    def test_clamp(self):\n"
            "        self.assertEqual(compute_backoff(10, 1.0, 30.0, 5.0), 30.0)\n"
            "        self.assertEqual(compute_backoff(0, 1.0, 30.0, -5.0), 0.0)\n"
            "        with self.assertRaises(ValueError): compute_backoff(-1, 1.0, 30.0, 0.0)\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "backoff"],
    },
    {
        "task_id": "m61_sw_08_unicode_nfc_dedup",
        "group_id": "m61_sw_08",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": "Fix `dedup_labels(labels)` so canonically equivalent Unicode strings (e.g., NFC `'caf\\u00e9'` vs NFD `'cafe\\u0301'`) deduplicate cleanly, preserving first-seen order in NFC form.",
        "expected_behavior": "NFC and NFD equivalents collapse to one NFC entry.",
        "buggy_code": (
            "def dedup_labels(labels: list[str]) -> list[str]:\n"
            "    return list(dict.fromkeys(labels))\n"
        ),
        "fixed_code": (
            "import unicodedata\n"
            "def dedup_labels(labels: list[str]) -> list[str]:\n"
            "    seen = set()\n"
            "    out = []\n"
            "    for item in labels:\n"
            "        norm = unicodedata.normalize('NFC', item)\n"
            "        if norm not in seen:\n"
            "            seen.add(norm); out.append(norm)\n"
            "    return out\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import dedup_labels\n"
            "class T(unittest.TestCase):\n"
            "    def test_nfc(self):\n"
            "        res = dedup_labels(['cafe\\u0301', 'caf\\u00e9', 'tea'])\n"
            "        self.assertEqual(res, ['caf\\u00e9', 'tea'])\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "unicode", "dedup"],
    },
    {
        "task_id": "m61_sw_09_sql_param_filter_safe",
        "group_id": "m61_sw_09",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "medium",
        "source_id": "OWASP_TOP10_2021",
        "problem": "Fix `build_where(filters, allowed_cols)` to prevent SQL injection (OWASP A03) by rejecting unknown column names and returning parameterized placeholders (`?`) with separate values tuple.",
        "expected_answer_note": "Parameterized SQL + allowlisted column names.",
        "expected_behavior": "Rejects non-allowlisted columns; returns ('WHERE ...', tuple_of_values) without interpolating values.",
        "buggy_code": (
            "def build_where(filters: dict[str, str], allowed_cols: set[str]):\n"
            "    clauses = [f\"{k} = '{v}'\" for k, v in sorted(filters.items())]\n"
            "    return ('WHERE ' + ' AND '.join(clauses) if clauses else ''), ()\n"
        ),
        "fixed_code": (
            "def build_where(filters: dict[str, str], allowed_cols: set[str]):\n"
            "    clauses = []\n"
            "    params = []\n"
            "    for k, v in sorted(filters.items()):\n"
            "        if k not in allowed_cols:\n"
            "            raise ValueError(f'FORBIDDEN_COLUMN:{k}')\n"
            "        clauses.append(f'{k} = ?')\n"
            "        params.append(v)\n"
            "    sql = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''\n"
            "    return sql, tuple(params)\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import build_where\n"
            "class T(unittest.TestCase):\n"
            "    def test_param(self):\n"
            "        sql, params = build_where({'name': \"x' OR '1'='1\"}, {'name'})\n"
            "        self.assertEqual(sql, 'WHERE name = ?')\n"
            "        self.assertEqual(params, (\"x' OR '1'='1\",))\n"
            "        with self.assertRaises(ValueError):\n"
            "            build_where({'1=1; --': 'a'}, {'name'})\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "sql_injection", "owasp"],
    },
    {
        "task_id": "m61_sw_10_sliding_window_max",
        "group_id": "m61_sw_10",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": "Fix `window_max(nums, k)` so the monotonic deque evicts out-of-window indices and returns accurate sliding window maxima.",
        "expected_behavior": "window_max([1,3,-1,-3,5,3,6,7], 3) == [3,3,5,5,6,7].",
        "buggy_code": (
            "from collections import deque\n"
            "def window_max(nums: list[int], k: int) -> list[int]:\n"
            "    dq = deque(); out = []\n"
            "    for i, x in enumerate(nums):\n"
            "        while dq and nums[dq[-1]] <= x: dq.pop()\n"
            "        dq.append(i)\n"
            "        if i >= k - 1: out.append(nums[dq[0]])\n"
            "    return out\n"
        ),
        "fixed_code": (
            "from collections import deque\n"
            "def window_max(nums: list[int], k: int) -> list[int]:\n"
            "    if k <= 0 or k > len(nums): return []\n"
            "    dq = deque(); out = []\n"
            "    for i, x in enumerate(nums):\n"
            "        while dq and dq[0] <= i - k: dq.popleft()\n"
            "        while dq and nums[dq[-1]] <= x: dq.pop()\n"
            "        dq.append(i)\n"
            "        if i >= k - 1: out.append(nums[dq[0]])\n"
            "    return out\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import window_max\n"
            "class T(unittest.TestCase):\n"
            "    def test_window(self):\n"
            "        self.assertEqual(window_max([1,3,-1,-3,5,3,6,7], 3), [3,3,5,5,6,7])\n"
            "        self.assertEqual(window_max([9, 1, 1, 1], 2), [9, 1, 1])\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "deque", "algorithms"],
    },
    {
        "task_id": "m61_sw_11_safe_json_int_serializer",
        "group_id": "m61_sw_11",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "easy",
        "source_id": "IETF_RFC_8259",
        "problem": "Fix `make_json_safe(obj)` so integers outside IEEE-754 safe range `[-9007199254740991, 9007199254740991]` (RFC 8259 interop) convert to strings while booleans remain booleans.",
        "expected_behavior": "Large ints become strings; safe ints and bools remain native types.",
        "buggy_code": (
            "def make_json_safe(obj):\n"
            "    if isinstance(obj, int) and abs(obj) > 9007199254740991:\n"
            "        return obj\n"
            "    return obj\n"
        ),
        "fixed_code": (
            "MAX_SAFE = 9007199254740991\n"
            "def make_json_safe(obj):\n"
            "    if isinstance(obj, bool): return obj\n"
            "    if isinstance(obj, int) and abs(obj) > MAX_SAFE: return str(obj)\n"
            "    if isinstance(obj, dict): return {k: make_json_safe(v) for k, v in obj.items()}\n"
            "    if isinstance(obj, list): return [make_json_safe(v) for v in obj]\n"
            "    return obj\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import make_json_safe\n"
            "class T(unittest.TestCase):\n"
            "    def test_safe(self):\n"
            "        self.assertEqual(make_json_safe({'id': 9007199254740993, 'ok': True, 'n': 42}), {'id': '9007199254740993', 'ok': True, 'n': 42})\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "rfc_8259"],
    },
    {
        "task_id": "m61_sw_12_utc_duration_seconds",
        "group_id": "m61_sw_12",
        "domain": "software_engineering_debugging",
        "kind": "software_engineering",
        "task_type": "python_bug_repair",
        "difficulty": "medium",
        "source_id": "IETF_RFC_3339",
        "problem": "Fix `elapsed_seconds(start_iso, end_iso)` to parse RFC 3339 timestamps with `Z` or explicit offsets (`+07:00`) and compute exact UTC difference in seconds.",
        "expected_behavior": "elapsed_seconds('2026-01-01T10:00:00Z', '2026-01-01T17:01:30+07:00') == 90.0.",
        "buggy_code": (
            "from datetime import datetime\n"
            "def elapsed_seconds(start_iso: str, end_iso: str) -> float:\n"
            "    a = datetime.fromisoformat(start_iso[:19])\n"
            "    b = datetime.fromisoformat(end_iso[:19])\n"
            "    return (b - a).total_seconds()\n"
        ),
        "fixed_code": (
            "from datetime import datetime, timezone\n"
            "def elapsed_seconds(start_iso: str, end_iso: str) -> float:\n"
            "    a = datetime.fromisoformat(start_iso.replace('Z', '+00:00')).astimezone(timezone.utc)\n"
            "    b = datetime.fromisoformat(end_iso.replace('Z', '+00:00')).astimezone(timezone.utc)\n"
            "    return (b - a).total_seconds()\n"
        ),
        "test_code": (
            "import unittest\n"
            "from solution import elapsed_seconds\n"
            "class T(unittest.TestCase):\n"
            "    def test_offsets(self):\n"
            "        self.assertEqual(elapsed_seconds('2026-01-01T10:00:00Z', '2026-01-01T17:01:30+07:00'), 90.0)\n"
            "if __name__ == '__main__': unittest.main()\n"
        ),
        "tags": ["swe", "python", "rfc_3339", "timezone"],
    },
]

# Domain 11: Verification & Error Recovery (12 distinct resilience / integrity / recovery tasks)
VERIFICATION_RECOVERY_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m61_vr_01_audit_chain_tamper_index",
        "group_id": "m61_vr_01",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "A SHA-256 hash chain computes h_i = sha256(f'{prev}|{payload}'), starting prev='0'*64. "
            "Payloads are ['e0','e1','e2','e3'], and stored event_hash at index 2 was tampered to 'deadbeef'. "
            "Which index first breaks payload verification and which subsequent index breaks previous_hash link? "
            "Return JSON {'payload_mismatch_idx': int, 'link_mismatch_idx': int}."
        ),
        "expected_answer": {"payload_mismatch_idx": 2, "link_mismatch_idx": 3},
        "evaluation_criteria": "Exact live SHA-256 chain walk verifying index 2 payload hash mismatch and index 3 prev_hash mismatch.",
        "verifier": "vr_hash_chain",
        "verifier_params": {"payloads": ["e0", "e1", "e2", "e3"], "tamper_idx": 2},
        "target": '{"link_mismatch_idx": 3, "payload_mismatch_idx": 2}',
        "tags": ["verification", "audit_chain", "sha256"],
    },
    {
        "task_id": "m61_vr_02_circuit_breaker_transitions",
        "group_id": "m61_vr_02",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Circuit breaker starts CLOSED (failure_threshold=3). Events: ['fail','fail','fail','probe_after_cooldown','probe_success']. "
            "State transitions: fail 3x -> OPEN; probe after cooldown -> HALF_OPEN; probe success -> CLOSED. "
            "Return JSON {'states_after_each': [str,...], 'final_state': str}."
        ),
        "expected_answer": {"states_after_each": ["CLOSED", "CLOSED", "OPEN", "HALF_OPEN", "CLOSED"], "final_state": "CLOSED"},
        "evaluation_criteria": "Exact state-machine simulation.",
        "verifier": "vr_circuit_breaker",
        "verifier_params": {},
        "target": '{"final_state": "CLOSED", "states_after_each": ["CLOSED", "CLOSED", "OPEN", "HALF_OPEN", "CLOSED"]}',
        "tags": ["recovery", "circuit_breaker", "state_machine"],
    },
    {
        "task_id": "m61_vr_03_idempotency_key_replay",
        "group_id": "m61_vr_03",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "IETF_RFC_9110",
        "problem": (
            "Payment POST uses Idempotency-Key='K1'. First attempt succeeds with charge_id='ch_1'. "
            "Client retries with K1 and SAME payload; then another request sends K1 with a DIFFERENT amount. "
            "Return JSON {'same_payload_action': str, 'different_payload_status': int, 'double_charged': bool}."
        ),
        "expected_answer": {"same_payload_action": "return_cached_ch_1", "different_payload_status": 409, "double_charged": False},
        "evaluation_criteria": "Replay returns cached result without charging twice; mismatched payload returns 409 Conflict.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"same_payload_action": "return_cached_ch_1", "different_payload_status": 409, "double_charged": False}},
        "target": '{"different_payload_status": 409, "double_charged": false, "same_payload_action": "return_cached_ch_1"}',
        "tags": ["recovery", "idempotency", "payments"],
    },
    {
        "task_id": "m61_vr_04_atomic_write_crash_recovery",
        "group_id": "m61_vr_04",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "When atomically updating `manifest.json` using temp file + fsync + os.replace, a power loss occurs "
            "after writing half the temp file but before `os.replace`. What state is `manifest.json` in? "
            "Return JSON {'manifest_corrupted': bool, 'action_on_boot': str}."
        ),
        "expected_answer": {"manifest_corrupted": False, "action_on_boot": "delete_orphan_temp_keep_previous_manifest"},
        "evaluation_criteria": "Previous manifest remains intact; partial temp file is cleaned up.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"manifest_corrupted": False, "action_on_boot": "delete_orphan_temp_keep_previous_manifest"}},
        "target": '{"action_on_boot": "delete_orphan_temp_keep_previous_manifest", "manifest_corrupted": false}',
        "tags": ["recovery", "atomic_write", "durability"],
    },
    {
        "task_id": "m61_vr_05_rollback_target_selection",
        "group_id": "m61_vr_05",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Snapshots (newest first): S5(corrupt_hash), S4(failed_tests), S3(verified_pass), S2(verified_pass). "
            "Select the newest valid rollback target. Return JSON {'rollback_to': str, 'skipped': [str,...]}."
        ),
        "expected_answer": {"rollback_to": "S3", "skipped": ["S5", "S4"]},
        "evaluation_criteria": "Skips corrupted S5 and failing S4; selects newest verified S3.",
        "verifier": "vr_rollback_pick",
        "verifier_params": {},
        "target": '{"rollback_to": "S3", "skipped": ["S5", "S4"]}',
        "tags": ["recovery", "rollback", "snapshots"],
    },
    {
        "task_id": "m61_vr_06_flaky_vs_deterministic",
        "group_id": "m61_vr_06",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Same commit run 5 times: Test A = [FAIL, FAIL, FAIL, FAIL, FAIL], Test B = [PASS, FAIL, PASS, PASS, FAIL]. "
            "Classify each as 'deterministic_failure' or 'flaky_test'. Return JSON {'Test A': str, 'Test B': str}."
        ),
        "expected_answer": {"Test A": "deterministic_failure", "Test B": "flaky_test"},
        "evaluation_criteria": "Consistent 5/5 failure vs intermittent failure on identical commit.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"Test A": "deterministic_failure", "Test B": "flaky_test"}},
        "target": '{"Test A": "deterministic_failure", "Test B": "flaky_test"}',
        "tags": ["verification", "testing", "flaky"],
    },
    {
        "task_id": "m61_vr_07_checksum_mismatch_quarantine",
        "group_id": "m61_vr_07",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Manifest expects sha256='aaa...' for file `chunk_07.jsonl`, but read-back digest is 'bbb...'. "
            "Should the pipeline ignore the mismatch, overwrite the manifest silently, or quarantine and block? "
            "Return JSON {'status': str, 'overwrite_manifest': bool}."
        ),
        "expected_answer": {"status": "BLOCKED_QUARANTINE", "overwrite_manifest": False},
        "evaluation_criteria": "Never mask corruption by rewriting manifest silently.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"status": "BLOCKED_QUARANTINE", "overwrite_manifest": False}},
        "target": '{"overwrite_manifest": false, "status": "BLOCKED_QUARANTINE"}',
        "tags": ["verification", "integrity", "quarantine"],
    },
    {
        "task_id": "m61_vr_08_dlq_poison_message",
        "group_id": "m61_vr_08",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "A worker queue hits a malformed JSON message that crashes parsing on every retry (max_retries=3). "
            "How should the consumer recover so healthy messages continue processing? "
            "Return JSON {'route_to_dlq': bool, 'infinite_retry': bool, 'ack_after_dlq_persist': bool}."
        ),
        "expected_answer": {"route_to_dlq": True, "infinite_retry": False, "ack_after_dlq_persist": True},
        "evaluation_criteria": "Move poison message to DLQ and ack only after durable DLQ write.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"route_to_dlq": True, "infinite_retry": False, "ack_after_dlq_persist": True}},
        "target": '{"ack_after_dlq_persist": true, "infinite_retry": false, "route_to_dlq": true}',
        "tags": ["recovery", "queues", "dlq"],
    },
    {
        "task_id": "m61_vr_09_optimistic_lock_409",
        "group_id": "m61_vr_09",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "IETF_RFC_9110",
        "problem": (
            "Client submits PUT with If-Match: 'v3' but server record is now 'v4'. Server returns HTTP 409/412. "
            "Order recovery steps: ['reapply_non_conflicting_delta', 'fetch_latest_v4', 'resubmit_with_if_match_v4', 'discard_blind_overwrite']. "
            "Return JSON {'blind_overwrite_safe': bool, 'order': [str,...]}."
        ),
        "expected_answer": {"blind_overwrite_safe": False, "order": ["discard_blind_overwrite", "fetch_latest_v4", "reapply_non_conflicting_delta", "resubmit_with_if_match_v4"]},
        "evaluation_criteria": "Prevents lost updates via fetch-merge-CAS retry.",
        "verifier": "vr_cas_order",
        "verifier_params": {},
        "target": '{"blind_overwrite_safe": false, "order": ["discard_blind_overwrite", "fetch_latest_v4", "reapply_non_conflicting_delta", "resubmit_with_if_match_v4"]}',
        "tags": ["recovery", "concurrency", "optimistic_locking"],
    },
    {
        "task_id": "m61_vr_10_rpo_rto_drill_check",
        "group_id": "m61_vr_10",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Targets: RPO <= 15 min, RTO <= 30 min. Drill result: last intact backup was 12 min before crash; "
            "full restore + verification took 38 min. Return JSON {'rpo_pass': bool, 'rto_pass': bool, 'overall_pass': bool}."
        ),
        "expected_answer": {"rpo_pass": True, "rto_pass": False, "overall_pass": False},
        "evaluation_criteria": "12 <= 15 (pass), 38 <= 30 (fail), overall requires both.",
        "verifier": "vr_rpo_rto",
        "verifier_params": {"rpo_target": 15, "rto_target": 30, "actual_rpo": 12, "actual_rto": 38},
        "target": '{"overall_pass": false, "rpo_pass": true, "rto_pass": false}',
        "tags": ["verification", "backup", "rpo_rto"],
    },
    {
        "task_id": "m61_vr_11_forward_fix_vs_rollback",
        "group_id": "m61_vr_11",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "A destructive migration already dropped a legacy column, and production wrote 10,000 new rows using the new schema. "
            "Compare rolling back blindly (losing 10k rows) vs forward-fix hot patch preserving new rows. "
            "Return JSON {'preferred': str, 'blind_rollback_loses_data': bool}."
        ),
        "expected_answer": {"preferred": "forward_fix_preserving_new_rows", "blind_rollback_loses_data": True},
        "evaluation_criteria": "Recognizes irreversible data loss risk of naive rollback after live writes.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"preferred": "forward_fix_preserving_new_rows", "blind_rollback_loses_data": True}},
        "target": '{"blind_rollback_loses_data": true, "preferred": "forward_fix_preserving_new_rows"}',
        "tags": ["recovery", "migration", "data_safety"],
    },
    {
        "task_id": "m61_vr_12_partial_batch_manifest_audit",
        "group_id": "m61_vr_12",
        "domain": "verification_error_recovery",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Out of 100 candidate tasks: 76 verified PASS, 12 failed assertions, 7 lack primary citation, 5 have unclear license. "
            "Classify counts into VERIFIED, FAILED, UNVERIFIED, QUARANTINED and check sum == 100. Return JSON."
        ),
        "expected_answer": {"VERIFIED": 76, "FAILED": 12, "UNVERIFIED": 7, "QUARANTINED": 5, "total": 100},
        "evaluation_criteria": "Exact conservation of counts across all 4 governance buckets.",
        "verifier": "vr_bucket_sum",
        "verifier_params": {"expected": {"VERIFIED": 76, "FAILED": 12, "UNVERIFIED": 7, "QUARANTINED": 5, "total": 100}},
        "target": '{"FAILED": 12, "QUARANTINED": 5, "UNVERIFIED": 7, "VERIFIED": 76, "total": 100}',
        "tags": ["verification", "governance", "accounting"],
    },
]

# Domain 12: Security & Authorization Reasoning (12 distinct policy / crypto / attack-surface checks)
SECURITY_AUTHZ_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m61_sa_01_jwt_validation_matrix",
        "group_id": "m61_sa_01",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "hard",
        "source_id": "IETF_RFC_7519",
        "problem": (
            "Validator requires iss='https://id.z.test', aud='api://z', allowed algs=['RS256','ES256'], now=1000, clock_skew=5. "
            "Evaluate tokens T1(alg=none), T2(alg=RS256,iss=ok,aud='api://other'), T3(alg=RS256,iss=ok,aud=['api://z'],exp=998), T4(alg=ES256,iss=ok,aud='api://z',exp=990). "
            "Return JSON mapping T1..T4 to 'ACCEPT' or 'REJECT'."
        ),
        "expected_answer": {"T1": "REJECT", "T2": "REJECT", "T3": "ACCEPT", "T4": "REJECT"},
        "evaluation_criteria": "T1 alg:none rejected; T2 aud mismatch; T3 within 5s skew (1000<=998+5); T4 expired past skew.",
        "verifier": "sa_jwt_matrix",
        "verifier_params": {},
        "target": '{"T1": "REJECT", "T2": "REJECT", "T3": "ACCEPT", "T4": "REJECT"}',
        "tags": ["security", "jwt", "rfc_7519"],
    },
    {
        "task_id": "m61_sa_02_pkce_verifier_live_check",
        "group_id": "m61_sa_02",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "IETF_RFC_7636",
        "problem": (
            "Check candidate PKCE code_verifiers against RFC 7636 (length 43..128, chars [A-Za-z0-9-._~]):\n"
            "V1: 'short_key'\n"
            "V2: 'a'*43\n"
            "V3: 'a'*42 + '+'\n"
            "V4: 'a'*129\n"
            "Return JSON mapping V1..V4 to bool valid."
        ),
        "expected_answer": {"V1": False, "V2": True, "V3": False, "V4": False},
        "evaluation_criteria": "Verified by exact RFC 7636 regex and length bounds in Python.",
        "verifier": "sa_pkce_verifiers",
        "verifier_params": {},
        "target": '{"V1": false, "V2": true, "V3": false, "V4": false}',
        "tags": ["security", "pkce", "rfc_7636"],
    },
    {
        "task_id": "m61_sa_03_abac_deny_overrides",
        "group_id": "m61_sa_03",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "NIST_SP_800_207",
        "problem": (
            "ABAC policy uses deny-overrides:\n"
            "- Rule 1 ALLOW: role=='editor' and resource.owner==subject.id\n"
            "- Rule 2 DENY: subject.suspended==true\n"
            "Subject={id:'u7', role:'editor', suspended:true}, Resource={owner:'u7'}. "
            "Return JSON {'decision': 'ALLOW'|'DENY', 'matched_rule': int}."
        ),
        "expected_answer": {"decision": "DENY", "matched_rule": 2},
        "evaluation_criteria": "Deny-overrides beats owner allow rule when subject is suspended.",
        "verifier": "sa_abac",
        "verifier_params": {},
        "target": '{"decision": "DENY", "matched_rule": 2}',
        "tags": ["security", "abac", "authorization"],
    },
    {
        "task_id": "m61_sa_04_path_traversal_escape",
        "group_id": "m61_sa_04",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "OWASP_TOP10_2021",
        "problem": (
            "Workspace root is `/srv/workspaces/u1`. Classify candidate relative paths after POSIX normalization:\n"
            "P1: 'docs/readme.md', P2: '../u2/secret.txt', P3: 'a/b/../../c.txt', P4: '/etc/passwd'.\n"
            "Return JSON mapping P1..P4 to 'ALLOW' or 'BLOCK'."
        ),
        "expected_answer": {"P1": "ALLOW", "P2": "BLOCK", "P3": "ALLOW", "P4": "BLOCK"},
        "evaluation_criteria": "Verified with os.path.normpath/realpath containment check.",
        "verifier": "sa_path_jail",
        "verifier_params": {},
        "target": '{"P1": "ALLOW", "P2": "BLOCK", "P3": "ALLOW", "P4": "BLOCK"}',
        "tags": ["security", "path_traversal", "sandbox"],
    },
    {
        "task_id": "m61_sa_05_ssrf_url_blocking",
        "group_id": "m61_sa_05",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "hard",
        "source_id": "OWASP_TOP10_2021",
        "problem": (
            "Webhook fetcher forbids loopback, private RFC1918, and link-local metadata IPs (OWASP A10 SSRF). "
            "Classify URLs: U1='http://169.254.169.254/latest/meta-data/', U2='http://127.0.0.1:3000/admin', "
            "U3='http://10.0.0.5/internal', U4='https://api.example.org/hook'. Return JSON mapping U1..U4 to 'ALLOW'|'BLOCK'."
        ),
        "expected_answer": {"U1": "BLOCK", "U2": "BLOCK", "U3": "BLOCK", "U4": "ALLOW"},
        "evaluation_criteria": "Verified using Python `ipaddress` private/loopback/link-local checks.",
        "verifier": "sa_ssrf",
        "verifier_params": {},
        "target": '{"U1": "BLOCK", "U2": "BLOCK", "U3": "BLOCK", "U4": "ALLOW"}',
        "tags": ["security", "ssrf", "owasp"],
    },
    {
        "task_id": "m61_sa_06_idor_owner_isolation",
        "group_id": "m61_sa_06",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "easy",
        "source_id": "OWASP_TOP10_2021",
        "problem": (
            "Authenticated non-admin user `sub='alice'` sends GET `/api/sessions/sess-9/approvals` where `sess-9.owner_subject='bob'`. "
            "Return JSON {'http_status': int, 'leak_metadata': bool, 'vulnerability_if_allowed': str}."
        ),
        "expected_answer": {"http_status": 403, "leak_metadata": False, "vulnerability_if_allowed": "IDOR_A01_broken_access_control"},
        "evaluation_criteria": "Must reject cross-owner read with 403/404 and zero metadata leak.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"http_status": 403, "leak_metadata": False, "vulnerability_if_allowed": "IDOR_A01_broken_access_control"}},
        "target": '{"http_status": 403, "leak_metadata": false, "vulnerability_if_allowed": "IDOR_A01_broken_access_control"}',
        "tags": ["security", "idor", "owner_isolation"],
    },
    {
        "task_id": "m61_sa_07_oauth_redirect_exact_match",
        "group_id": "m61_sa_07",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "IETF_RFC_7636",
        "problem": (
            "Registered OAuth redirect_uri is `https://app.example.com/cb`. Evaluate candidate request URIs under exact-match policy:\n"
            "R1: 'https://app.example.com/cb'\n"
            "R2: 'https://app.example.com/cb?extra=1'\n"
            "R3: 'https://app.example.com.evil.test/cb'\n"
            "R4: 'http://app.example.com/cb'\n"
            "Return JSON mapping R1..R4 to 'ALLOW'|'BLOCK'."
        ),
        "expected_answer": {"R1": "ALLOW", "R2": "BLOCK", "R3": "BLOCK", "R4": "BLOCK"},
        "evaluation_criteria": "Strict string equality blocks query smuggling, suffix domains, and scheme downgrade.",
        "verifier": "sa_redirect_exact",
        "verifier_params": {},
        "target": '{"R1": "ALLOW", "R2": "BLOCK", "R3": "BLOCK", "R4": "BLOCK"}',
        "tags": ["security", "oauth", "open_redirect"],
    },
    {
        "task_id": "m61_sa_08_shell_injection_vs_argv",
        "group_id": "m61_sa_08",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "OWASP_TOP10_2021",
        "problem": (
            "User filename is `report.txt; cat /etc/shadow`. Compare running `exec('ls ' + fname)` (shell=true) "
            "vs `execFile('ls', ['--', fname])` (shell=false). Return JSON {'shell_exec_vulnerable': bool, 'execfile_argv_vulnerable': bool, 'double_dash_purpose': str}."
        ),
        "expected_answer": {
            "shell_exec_vulnerable": True,
            "execfile_argv_vulnerable": False,
            "double_dash_purpose": "stop_option_flag_parsing",
        },
        "evaluation_criteria": "Shell-less argv prevents command separator injection; '--' prevents flag injection.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "shell_exec_vulnerable": True,
                "execfile_argv_vulnerable": False,
                "double_dash_purpose": "stop_option_flag_parsing",
            }
        },
        "target": '{"double_dash_purpose": "stop_option_flag_parsing", "execfile_argv_vulnerable": false, "shell_exec_vulnerable": true}',
        "tags": ["security", "command_injection", "argv"],
    },
    {
        "task_id": "m61_sa_09_rbac_least_privilege_diff",
        "group_id": "m61_sa_09",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "NIST_SP_800_207",
        "problem": (
            "A log-reader worker only needs `['logs:read', 'audit:append']` but currently holds `['logs:read', 'logs:delete', 'audit:append', 'iam:*']`. "
            "List the excess permissions to revoke to enforce least privilege (sorted). Return JSON {'revoke': [str,...], 'keep': [str,...]}."
        ),
        "expected_answer": {"revoke": ["iam:*", "logs:delete"], "keep": ["audit:append", "logs:read"]},
        "evaluation_criteria": "Exact set difference over permissions.",
        "verifier": "sa_iam_diff",
        "verifier_params": {"needed": ["logs:read", "audit:append"], "current": ["logs:read", "logs:delete", "audit:append", "iam:*"]},
        "target": '{"keep": ["audit:append", "logs:read"], "revoke": ["iam:*", "logs:delete"]}',
        "tags": ["security", "rbac", "least_privilege"],
    },
    {
        "task_id": "m61_sa_10_secret_redaction_rules",
        "group_id": "m61_sa_10",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Identify which log lines contain credential material that MUST be redacted before writing audit records:\n"
            "L1: 'GET /api/health 200'\n"
            "L2: 'Authorization: Bearer <tok-value-present>'\n"
            "L3: 'DATABASE_URL contains inline user and password before @db:5432/z'\n"
            "Return JSON {'must_redact': sorted list, 'safe_as_is': sorted list}."
        ),
        "expected_answer": {"must_redact": ["L2", "L3"], "safe_as_is": ["L1"]},
        "evaluation_criteria": "Detects Bearer token header and DB URI password without embedding real secrets.",
        "verifier": "sa_redact_classify",
        "verifier_params": {},
        "target": '{"must_redact": ["L2", "L3"], "safe_as_is": ["L1"]}',
        "tags": ["security", "redaction", "audit_logging"],
    },
    {
        "task_id": "m61_sa_11_single_use_approval_replay",
        "group_id": "m61_sa_11",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "An approval token is bound to `(session_id, execution_id, command_sha256, expires_at, consumed_at=NULL)`. "
            "Two concurrent requests race to claim it for the same execution_id. Which SQL pattern guarantees at-most-once execution? "
            "Return JSON {'pattern': str, 'non_atomic_select_then_update_safe': bool}."
        ),
        "expected_answer": {"pattern": "atomic_update_where_consumed_at_is_null_returning", "non_atomic_select_then_update_safe": False},
        "evaluation_criteria": "Eliminates TOCTOU race with atomic conditional UPDATE ... RETURNING.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"pattern": "atomic_update_where_consumed_at_is_null_returning", "non_atomic_select_then_update_safe": False}},
        "target": '{"non_atomic_select_then_update_safe": false, "pattern": "atomic_update_where_consumed_at_is_null_returning"}',
        "tags": ["security", "toctou", "approval_gate"],
    },
    {
        "task_id": "m61_sa_12_pep_bypass_detection",
        "group_id": "m61_sa_12",
        "domain": "security_authorization_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "NIST_SP_800_207",
        "problem": (
            "An API gateway (PEP) checks JWTs and calls PDP before routing to `/internal/admin`, "
            "but `/internal/admin` also listens directly on a public port with no auth middleware. "
            "Return JSON {'zta_bypass_present': bool, 'root_cause': str, 'remediation': str}."
        ),
        "expected_answer": {
            "zta_bypass_present": True,
            "root_cause": "direct_data_plane_path_bypasses_pep",
            "remediation": "bind_private_and_enforce_defense_in_depth_authz",
        },
        "evaluation_criteria": "Identifies PEP bypass and requires both network closure and endpoint-level authz.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "zta_bypass_present": True,
                "root_cause": "direct_data_plane_path_bypasses_pep",
                "remediation": "bind_private_and_enforce_defense_in_depth_authz",
            }
        },
        "target": '{"remediation": "bind_private_and_enforce_defense_in_depth_authz", "root_cause": "direct_data_plane_path_bypasses_pep", "zta_bypass_present": true}',
        "tags": ["security", "zero_trust", "pep_bypass"],
    },
]
