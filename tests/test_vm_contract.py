"""What the onboard VM will accept (FLIGHT_VM_SPEC sections 1 and 2), checked
against the controller source and against tools/lint_vm.py.

A compile error on the stand is free; a runtime script_error costs $2,000. So
these tests go after the runtime class too: unknown names and missing telem keys.
"""
import ast
import os
import re
import tempfile
import unittest

import helpers
import lint_vm

VM_SPEC = helpers.read_doc("docs_flight-vm.txt")
with open(helpers.CONTROLLER_PATH, "rb") as _fh:
    SRC_BYTES = _fh.read()
TREE = ast.parse(SRC_BYTES.decode())
STEP = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "step"][0]

VM_BUILTINS = {
    "abs", "fabs", "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
    "hypot", "exp", "log", "log10", "pow", "floor", "ceil", "round", "radians",
    "degrees", "clamp", "min", "max", "sum", "len", "int", "float", "bool",
    "isnan", "isinf", "range"}

# The keys CLAUDE.md says the controller reads. A change here is a change to
# the first suspect list for a script_error, so it should be deliberate.
EXPECTED_TELEM_KEYS = {
    "r_m", "body_radius_m", "v_radial_ms", "v_tangential_ms",
    "alt_m", "dyn_pressure_pa", "max_q_limit_pa", "stage_fuel_t", "stage_idx",
    "v_rel_tangential_ms", "v_air_ms", "target_alt_m", "fairing_attached", "g_load"}

# Read with telem.get(key, 0.0): the flight continues if they are absent.
# max_thrust_kn / mass_t fall back to g_load. body_mu_m3_s2 is in the 18.4.0
# ICD but NOT on the live 18.3.0 server (the first HITL run died on it), so mu
# falls back to local_g_ms2 * r^2 and then to Earth's constant. See
# tests/test_live_contract.py.
OPTIONAL_TELEM_KEYS = {"max_thrust_kn", "mass_t", "body_mu_m3_s2", "local_g_ms2"}

ASCENT_COMMAND_KEYS = {"throttle", "active_engines", "pitch_deg", "stage_sep",
                       "fairing_jettison"}


def telem_keys_read():
    keys = set()
    for n in ast.walk(STEP):
        if (isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name)
                and n.value.id == "telem"):
            sl = n.slice
            if isinstance(sl, ast.Index):          # Python 3.8
                sl = sl.value
            keys.add(sl.value)
    return keys


def telem_keys_optional():
    keys = set()
    for n in ast.walk(STEP):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "get" and isinstance(n.func.value, ast.Name)
                and n.func.value.id == "telem"):
            keys.add(n.args[0].value)
    return keys


def spec_telem_keys():
    keys = set()
    lines = VM_SPEC.splitlines()
    for head in ("Kinematics & Planetary Constants:", "Aerodynamics, Thermal & Propulsion:"):
        i = lines.index(head)
        body = next(l for l in lines[i + 1:] if l.strip())
        keys |= set(re.findall(r"[a-z][a-z0-9_]*", body))
    return keys


class Budgets(unittest.TestCase):
    def test_source_size(self):
        self.assertIn("Max source size: 24,576 bytes", VM_SPEC)
        self.assertLess(len(SRC_BYTES), 24576)
        self.assertEqual(lint_vm.MAX_BYTES, 24576)

    def test_source_is_plain_ascii(self):
        SRC_BYTES.decode("ascii")

    def test_ops_per_step_has_a_static_bound(self):
        # No loops and no calls to our own functions, so one step can never
        # execute more syntax nodes than the function contains.
        self.assertIn("4,000 ops/step", VM_SPEC)
        self.assertEqual([n for n in ast.walk(STEP) if isinstance(n, (ast.For, ast.While))], [])
        self.assertLess(sum(1 for _ in ast.walk(STEP)), 4000)

    def test_persistent_memory_stays_tiny(self):
        r = helpers.fly_traced(azimuth=133.63)
        self.assertEqual(r["mem"], {"seco": 1})


class Grammar(unittest.TestCase):
    ALLOWED_NODES = {
        "Module", "FunctionDef", "arguments", "arg", "Return", "Assign", "AugAssign",
        "If", "While", "For", "Break", "Continue", "Pass", "Expr", "Import", "alias",
        "BoolOp", "And", "Or", "UnaryOp", "Not", "USub", "UAdd", "BinOp", "Add", "Sub",
        "Mult", "Div", "FloorDiv", "Mod", "Pow", "Compare", "Eq", "NotEq", "Lt", "LtE",
        "Gt", "GtE", "In", "NotIn", "IfExp", "Call", "Constant", "Name", "Load", "Store",
        "Attribute", "Subscript", "Index", "List", "Dict"}

    def test_linter_passes_the_controller(self):
        errs, n = lint_vm.lint(helpers.CONTROLLER_PATH, "step")
        self.assertEqual(errs, [])
        self.assertEqual(n, len(SRC_BYTES))

    def test_controller_uses_only_grammar_the_spec_lists_as_supported(self):
        # Stricter than the linter, which only rejects what the spec bans.
        used = {type(n).__name__ for n in ast.walk(TREE)}
        self.assertEqual(used - self.ALLOWED_NODES, set())

    def test_only_get_is_called_as_a_method(self):
        for n in ast.walk(TREE):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                self.assertEqual(n.func.attr, "get")
                self.assertEqual(len(n.args), 2)       # d.get(k, default)

    def test_every_name_is_a_local_or_a_vm_builtin(self):
        # An unknown name compiles and then raises at run time on the stand.
        params = {a.arg for a in STEP.args.args}
        assigned = {n.id for n in ast.walk(STEP)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        loaded = {n.id for n in ast.walk(STEP)
                  if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        self.assertEqual(loaded - params - assigned - VM_BUILTINS, set())

    def test_twin_installs_only_real_vm_builtins(self):
        # run_ascent patches builtins onto the module; a name the twin provides
        # but the VM does not would hide a script_error until the paid run.
        import ascent_v1
        patched = {k for k in vars(ascent_v1)
                   if not k.startswith("__") and k != "step"}
        self.assertEqual(patched - VM_BUILTINS, set())

    def test_entry_point_signature(self):
        self.assertEqual([a.arg for a in STEP.args.args], ["telem", "mem"])
        self.assertEqual(STEP.args.defaults, [])

    def test_linter_builtin_list_matches_the_spec(self):
        line = next(l for l in VM_SPEC.splitlines() if l.startswith("abs, fabs, sqrt"))
        names = {w.split("(")[0] for w in re.split(r",\s*", line)
                 if not w.startswith("math.")}
        names.discard("lo")
        names.discard("hi)")
        self.assertEqual(names, VM_BUILTINS)
        self.assertEqual(lint_vm.ALLOWED_CALLS - {"get"}, VM_BUILTINS)


class LinterRejects(unittest.TestCase):
    CASES = {
        "is None": "def step(telem, mem):\n    return {} if telem is None else {}\n",
        "is not": "def step(telem, mem):\n    return {} if telem is not None else {}\n",
        "lambda": "f = lambda x: x\ndef step(telem, mem):\n    return {}\n",
        "class": "class A:\n    pass\ndef step(telem, mem):\n    return {}\n",
        "try": "def step(telem, mem):\n    try:\n        x = 1\n    except Exception:\n        x = 2\n    return {}\n",
        "with": "def step(telem, mem):\n    with telem:\n        pass\n    return {}\n",
        "del": "def step(telem, mem):\n    del mem['a']\n    return {}\n",
        "assert": "def step(telem, mem):\n    assert telem\n    return {}\n",
        "global": "def step(telem, mem):\n    global x\n    return {}\n",
        "nonlocal": "def step(telem, mem):\n    x = 0\n    def g():\n        nonlocal x\n    return {}\n",
        "yield": "def step(telem, mem):\n    yield {}\n",
        "list comprehension": "def step(telem, mem):\n    return {'a': [i for i in range(3)]}\n",
        "dict comprehension": "def step(telem, mem):\n    return {i: i for i in range(3)}\n",
        "generator": "def step(telem, mem):\n    return {'a': sum(i for i in range(3))}\n",
        "//=": "def step(telem, mem):\n    x = 5\n    x //= 2\n    return {}\n",
        "%=": "def step(telem, mem):\n    x = 5\n    x %= 2\n    return {}\n",
        "**=": "def step(telem, mem):\n    x = 5\n    x **= 2\n    return {}\n",
        "import os": "import os\ndef step(telem, mem):\n    return {}\n",
        "from os import": "from os import path\ndef step(telem, mem):\n    return {}\n",
        "print": "def step(telem, mem):\n    print(telem)\n    return {}\n",
        "open": "def step(telem, mem):\n    open('x')\n    return {}\n",
        "unknown method": "def step(telem, mem):\n    return {'a': list(telem.keys())}\n",
        "no entry point": "def other(telem, mem):\n    return {}\n",
        "entry point nested": "def outer():\n    def step(telem, mem):\n        return {}\n",
        "too big": "def step(telem, mem):\n    return {}\n" + "# pad\n" * 5000,
        "long literal": "def step(telem, mem):\n    return {'a': [" + "0, " * 300 + "]}\n",
    }
    ACCEPTED = {
        "minimal": "def step(telem, mem):\n    return {'throttle': 0.0, 'pitch_deg': 90.0}\n",
        "import math": "import math\ndef step(telem, mem):\n    return {'pitch_deg': math.pi}\n",
        "== None": "def step(telem, mem):\n    if telem['target_alt_m'] == None:\n        return {}\n    return {}\n",
        "while and for": "def step(telem, mem):\n    i = 0\n    while i < 3:\n        i += 1\n    for j in range(3):\n        i -= 1\n    return {}\n",
        "ternary": "def step(telem, mem):\n    x = 1.0 if telem['alt_m'] > 0 else 0.0\n    return {'throttle': x}\n",
        "allowed augmented": "def step(telem, mem):\n    x = 1.0\n    x += 1\n    x -= 1\n    x *= 2\n    x /= 2\n    return {}\n",
    }

    def _lint(self, src):
        fd, path = tempfile.mkstemp(suffix=".py")
        try:
            with os.fdopen(fd, "w") as fh:
                fh.write(src)
            return lint_vm.lint(path, "step")[0]
        finally:
            os.remove(path)

    def test_banned_constructs(self):
        for name, src in self.CASES.items():
            with self.subTest(construct=name):
                self.assertNotEqual(self._lint(src), [])

    def test_supported_constructs(self):
        for name, src in self.ACCEPTED.items():
            with self.subTest(construct=name):
                self.assertEqual(self._lint(src), [])

    def test_errors_carry_a_line_number(self):
        errs = self._lint("def step(telem, mem):\n    x = 1\n    x //= 2\n    return {}\n")
        self.assertEqual(len(errs), 1)
        self.assertTrue(errs[0].startswith("line 3:"))


class TelemetryContract(unittest.TestCase):
    def test_keys_read_are_exactly_the_documented_fifteen(self):
        self.assertEqual(telem_keys_read(), EXPECTED_TELEM_KEYS)

    def test_optional_keys_are_exactly_the_documented_two(self):
        self.assertEqual(telem_keys_optional(), OPTIONAL_TELEM_KEYS)

    def test_keys_read_exist_in_the_flight_vm_spec(self):
        self.assertEqual((telem_keys_read() | telem_keys_optional()) - spec_telem_keys(), set())

    def test_keys_read_exist_in_the_twin(self):
        twin = set(helpers.AscentSim(helpers.starter_lifter(), helpers.BAJA).telem())
        self.assertEqual((telem_keys_read() | telem_keys_optional()) - twin, set())

    def test_twin_thrust_and_mass_are_in_the_units_the_controller_assumes(self):
        # kN / t must be the acceleration in m/s^2 that the engines can give.
        sim = helpers.AscentSim(helpers.starter_lifter(), helpers.BAJA)
        t = sim.telem()
        e = sim.advance({"throttle": 1.0, "pitch_deg": 90.0})
        self.assertAlmostEqual(t["max_thrust_kn"] / t["mass_t"],
                               e["F"] / (t["mass_t"] * 1000.0), places=9)

    def test_twin_offers_no_key_the_server_will_not(self):
        twin = set(helpers.AscentSim(helpers.starter_lifter(), helpers.BAJA).telem())
        self.assertEqual(twin - spec_telem_keys(), set())

    def test_twin_withholds_the_presolved_helpers(self):
        twin = set(helpers.AscentSim(helpers.starter_lifter(), helpers.BAJA).telem())
        for k in ("apoapsis_m", "periapsis_m", "target_orb_vel_ms", "max_accel_ms2",
                  "twr_local", "stopping_dist_m"):
            self.assertIn(k, VM_SPEC)
            self.assertNotIn(k, twin)

    def test_controller_never_reads_the_clock(self):
        # Hard rule 2: decisions test measured state, never elapsed time.
        used = telem_keys_read() | telem_keys_optional()
        self.assertNotIn("t", used)
        self.assertNotIn("downrange_m", used)

    def test_flight_is_identical_when_only_the_keys_it_reads_are_supplied(self):
        def only_read(t):
            return {k: t[k] for k in EXPECTED_TELEM_KEYS | OPTIONAL_TELEM_KEYS}
        full = helpers.fly_traced(azimuth=133.63, seed=3)
        thin = helpers.fly_traced(azimuth=133.63, seed=3, telem_filter=only_read)
        self.assertTrue(full["ok"])
        self.assertEqual((full["apo_m"], full["peri_m"], full["t"]),
                         (thin["apo_m"], thin["peri_m"], thin["t"]))


class CommandContract(unittest.TestCase):
    def test_every_command_of_a_full_flight_is_valid(self):
        self.assertIn('"throttle": 0.0 | 0.32..1.0', VM_SPEC)
        self.assertIn('"pitch_deg": -90.0..90.0', VM_SPEC)
        for plan in (helpers.LEO_RETURN, helpers.LEO_FREEFLYER):
            r = helpers.fly_traced(azimuth=plan["azimuth"], target_alt=plan["target_alt"],
                                   seed=11, wind=26.0)
            self.assertTrue(r["ok"])
            for cmd in r["cmds"]:
                self.assertEqual(set(cmd) - ASCENT_COMMAND_KEYS, set())
                self.assertIn("throttle", cmd)
                self.assertIn("pitch_deg", cmd)
                thr = cmd["throttle"]
                self.assertTrue(thr == 0.0 or 0.32 <= thr <= 1.0, thr)
                self.assertTrue(-90.0 <= cmd["pitch_deg"] <= 90.0, cmd["pitch_deg"])
                for flag in ("stage_sep", "fairing_jettison"):
                    if flag in cmd:
                        self.assertIs(cmd[flag], True)


if __name__ == "__main__":
    unittest.main()
