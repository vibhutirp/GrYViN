"""ground/actions.py: builders, validate() and idempotency keys.

    python3 -I -m unittest discover -s tests -p 'test_actions.py'

No network. The schema comes from docs/api/schema.json.
"""
import json
import os
import re
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
_GROUND = os.path.join(ROOT, "ground")
if _GROUND not in sys.path:
    sys.path.insert(0, _GROUND)

import actions      # noqa: E402

ASM = "asm_starter_lifter_1"

# One minimal valid example per kind, written from docs/docs_actions.txt.
EXAMPLES = {
    "register_blueprint": {"name": "relay-1", "frame": "frame_orbital",
                           "modules": ["solar_array", "comms_relay"]},
    "design_parametric_vehicle": {"name": "lifter-2", "stages": [
        {"name": "S1", "propellant": "methalox", "propellant_mass_t": 410.0,
         "engine_count": 9, "thrust_per_engine_kn": 890.0,
         "nozzle_expansion_ratio": 16.0, "reusable": True}]},
    "delete_blueprint": {"blueprint_id": "bp-1"},
    "upload_flight_software": {"name": "ascent_v1", "phase": "ascent",
                               "source": "def step(telem, mem):\n    return {}\n"},
    "bind_flight_software": {"assembly_id": ASM, "phase": "ascent",
                             "program_id": "gnc-1"},
    "delete_flight_software": {"program_id": "gnc-1"},
    "upload_site_autonomy": {"name": "site_v1",
                             "source": "def step_site(telem, mem):\n    return {}\n"},
    "bind_site_autonomy": {"assembly_id": "asm-2", "program_id": "edge-1"},
    "delete_site_autonomy": {"program_id": "edge-1"},
    "build_earth_pad": {"spaceport_id": "earth_baja"},
    "set_earth_pad_tariff": {"spaceport_id": "earth_baja", "public_access": True},
    "earth_surface_transfer": {"from_spaceport": "earth_baja",
                               "to_spaceport": "earth_kourou"},
    "cancel_queued_command": {"command_id": "cmd-0041"},
    "build_assembly": {"blueprint_id": "bp_starter_lifter_mk1", "node_id": "earth_baja"},
    "deploy_kit": {"kit_id": "kit-1"},
    "repack_assembly": {"assembly_id": "asm-2"},
    "scrap_assembly": {"assembly_id": "asm-2"},
    "repair_assembly": {"assembly_id": "asm-2"},
    "refuel_assembly": {"assembly_id": ASM, "lox_tonnes": 414.1},
    "transfer_propellant": {"from_assembly_id": "asm-1", "to_assembly_id": "asm-2",
                            "lox_tonnes": 5.0},
    "dock_assemblies": {"primary_assembly_id": "asm-1", "secondary_assembly_id": "asm-2"},
    "undock_assembly": {"assembly_id": "asm-1"},
    "commission_shipyard_build": {"shipyard_assembly_id": "asm-9",
                                  "blueprint_id": "bp-1", "max_fee_per_t": 18000.0},
    "launch_transit": {"assembly_id": ASM, "destination_node": "leo_return",
                       "launch_azimuth_deg": 133.63},
    "fire_mass_driver": {"assembly_id": "asm-3", "destination_node": "llo_depot",
                         "cargo": {"metals": 20.0}},
    "scan_surface_swathe": {"assembly_id": "asm-3", "body_id": "moon",
                            "center_lat_deg": -89.4, "center_lon_deg": 122.0},
    "set_policy": {"assembly_id": "asm-3", "duty_cycle": 1.0, "priority": 3},
    "spot_trade": {"node_id": "earth", "commodity": "lox", "delta_tonnes": 414.1},
    "post_market_order": {"node_id": "llo_depot", "commodity": "lox", "side": "sell",
                          "limit_price": 1280.0, "quantity": 12.5},
    "cancel_market_order": {"order_id": "ord-1"},
    "draw_credit": {"amount": 250000.0},
    "repay_credit": {"amount": 250000.0},
    "submit_rfp_bid": {"rfp_id": "rfp-1", "ask_payout": 90000.0},
    "set_utility_tariff": {"assembly_id": "asm-4", "tariff": {"public_access": True}},
    "buy_depot_fuel": {"spacecraft_id": "asm-1", "depot_assembly_id": "asm-7",
                       "propellant": {"lox": 10.0}, "max_unit_price": 1500.0},
    "subscribe_power_grid": {"target_node": "shackleton_rim",
                             "provider_assembly_id": "asm-8", "max_kw": 50.0,
                             "max_price_per_kwh": 0.9},
    "set_peering_policy": {"max_auto_relay_fee": 150.0, "max_auto_pad_fee": 5000.0},
    "publish_service_listing": {"service_kind": "depot_fuel", "node_id": "llo_depot",
                                "unit_price": 1400.0, "capacity": 40.0,
                                "description": "LOX at LLO"},
    "cancel_listing": {"listing_id": "lst-1"},
    "propose_p2p_contract": {"counterparty_id": "co-z9y8x7", "payment": 50000.0,
                             "duration_ticks": 200,
                             "terms": {"kind": "survey_data_transfer",
                                       "node_id": "shackleton_rim"}},
    "accept_p2p_contract": {"contract_id": "ctr-1"},
    "cancel_p2p_proposal": {"contract_id": "ctr-1"},
    "propose_consortium": {"title": "Lunar LOX", "legs": [
        {"description": "a", "kind": "commodity_delivery", "node_id": "earth",
         "share_bps": 6000},
        {"description": "b", "kind": "body_survey", "node_id": "moon",
         "share_bps": 4000}]},
    "claim_consortium_leg": {"consortium_id": "con-1", "leg_index": 0},
    "set_trusted_peers": {"trusted_companies": ["co-z9y8x7"]},
    "transfer_cargo": {"node_id": "leo_return", "to_company_id": "co-z9y8x7",
                       "cargo": {"lox": 1.0}},
    "transfer_power": {"from_assembly_id": "asm-1", "to_assembly_id": "asm-2",
                       "kwh": 10.0},
    "send_comms": {"topic": "hello", "body": "hi", "recipient_id": None},
}


def example(kind, **changes):
    action = dict(EXAMPLES[kind], kind=kind)
    for k, v in changes.items():
        if v is KeyError:
            action.pop(k, None)
        else:
            action[k] = v
    return action


class TestSchema(unittest.TestCase):
    def setUp(self):
        self.schema = actions.load_action_schema()

    def test_all_48_kinds_are_loaded(self):
        self.assertEqual(len(self.schema), 48)
        for kind in ("spot_trade", "refuel_assembly", "upload_flight_software",
                     "bind_flight_software", "launch_transit", "draw_credit",
                     "repay_credit", "send_comms"):
            self.assertIn(kind, self.schema)

    def test_shape_is_kind_to_required_and_fields(self):
        for kind, spec in self.schema.items():
            self.assertIsInstance(spec["required"], list, kind)
            self.assertIsInstance(spec["fields"], dict, kind)
            self.assertEqual(spec["required"][0], "kind", kind)
            self.assertNotIn("kind", spec["fields"], kind)
            for name in spec["required"][1:]:
                self.assertIn(name, spec["fields"], (kind, name))

    def test_kinds_match_the_actions_reference_text(self):
        with open(os.path.join(ROOT, "docs", "docs_actions.txt"), encoding="utf-8") as fh:
            text = fh.read()
        in_docs = set(re.findall(r"^\| ([a-z_0-9]+) \|", text, re.M)) - {"kind"}
        self.assertEqual(in_docs, set(self.schema))

    def test_examples_cover_every_kind(self):
        self.assertEqual(set(EXAMPLES), set(self.schema))

    def test_every_field_type_text_is_understood(self):
        # If the server ships a new type spelling, validate() would stop
        # type-checking that field silently. Fail here instead.
        for kind, spec in self.schema.items():
            for name, text in spec["fields"].items():
                typ, _ = actions._parse_type(text)
                self.assertNotEqual(typ[0], "any", (kind, name, text))
                if typ[0] == "list":
                    self.assertNotEqual(typ[1][0], "any", (kind, name, text))

    def test_type_text_parsing(self):
        p = actions._parse_type
        self.assertEqual(p("string (asm-* or label)"), (("str",), False))
        self.assertEqual(p("f64? (0..1.5)"), (("num",), False))
        self.assertEqual(p("u64? (default 240, range 1..1000)"), (("uint",), False))
        self.assertEqual(p("bool (default false; x)"), (("bool",), False))
        self.assertEqual(p("Commodity?"), (("enum", "commodities"), False))
        self.assertEqual(p("Vec<KitId>? (default [])"), (("list", ("str",)), False))
        self.assertEqual(p("BTreeMap<Commodity, f64> (default {})"), (("map",), False))
        self.assertEqual(p("buy|sell"), (("oneof", ("buy", "sell")), False))
        self.assertEqual(p("hohmann|lambert|fast_burn|low_energy?")[0][1][-1], "low_energy")
        self.assertEqual(p("Option<f64>"), (("num",), False))
        self.assertEqual(p("CompanyId | null (null broadcasts publicly)"),
                         (("str",), True))
        self.assertEqual(p("UtilityTariff"), (("obj", "UtilityTariff"), False))

    def test_load_returns_a_fresh_copy(self):
        self.schema["spot_trade"]["fields"]["bogus"] = "string"
        self.schema.pop("draw_credit")
        again = actions.load_action_schema()
        self.assertNotIn("bogus", again["spot_trade"]["fields"])
        self.assertIn("draw_credit", again)
        self.assertEqual(actions.validate(example("draw_credit")), [])

    def test_explicit_path_and_custom_schema(self):
        path = os.path.join(ROOT, "docs", "api", "schema.json")
        self.assertEqual(actions.load_action_schema(path), actions.load_action_schema())
        tiny = {"ping": {"required": ["kind", "n"], "fields": {"n": "u64"}}}
        self.assertEqual(actions.validate({"kind": "ping", "n": 1}, tiny), [])
        self.assertTrue(actions.validate({"kind": "spot_trade"}, tiny))
        self.assertTrue(actions.validate({"kind": "ping"}, tiny))


class TestValidate(unittest.TestCase):
    def assertProblem(self, action, fragment):
        problems = actions.validate(action)
        self.assertTrue(any(fragment in p for p in problems),
                        "expected a problem containing %r, got %r" % (fragment, problems))

    def test_every_example_is_valid(self):
        for kind in EXAMPLES:
            self.assertEqual(actions.validate(example(kind)), [], kind)

    def test_every_example_is_json_serializable(self):
        for kind in EXAMPLES:
            json.dumps(example(kind), allow_nan=False)

    def test_unknown_kind(self):
        self.assertProblem({"kind": "launch_rocket"}, "unknown kind")
        self.assertProblem({"kind": "Spot_Trade"}, "unknown kind")

    def test_not_an_action(self):
        for bad in (None, "spot_trade", [], {"node_id": "earth"}, {"kind": 3}):
            self.assertTrue(actions.validate(bad), bad)

    def test_missing_required_field_for_every_kind(self):
        schema = actions.load_action_schema()
        for kind, spec in schema.items():
            for name in spec["required"][1:]:
                problems = actions.validate(example(kind, **{name: KeyError}))
                self.assertTrue(any("missing required field %s" % name in p
                                    for p in problems), (kind, name, problems))

    def test_unknown_field_for_every_kind(self):
        for kind in EXAMPLES:
            problems = actions.validate(example(kind, not_a_field=1))
            self.assertTrue(any("unknown field 'not_a_field'" in p for p in problems),
                            (kind, problems))

    def test_misspelled_field(self):
        self.assertProblem(example("launch_transit", azimuth_deg=90.0), "unknown field")
        self.assertProblem(example("refuel_assembly", lox_tons=1.0), "unknown field")

    def test_null_optional_field_is_reported(self):
        self.assertProblem(example("refuel_assembly", lh2_tonnes=None), "lh2_tonnes is null")
        self.assertProblem(example("launch_transit", cargo=None), "cargo is null")
        self.assertProblem(example("spot_trade", delta_tonnes=None), "delta_tonnes is null")

    def test_spot_trade_cap(self):
        self.assertEqual(actions.validate(example("spot_trade", delta_tonnes=500.0)), [])
        self.assertEqual(actions.validate(example("spot_trade", delta_tonnes=-500.0)), [])
        self.assertProblem(example("spot_trade", delta_tonnes=500.01), "outside")
        self.assertProblem(example("spot_trade", delta_tonnes=-501), "outside")

    def test_launch_azimuth_range(self):
        for ok in (0, 0.0, 133.63, 360.0):
            self.assertEqual(actions.validate(example("launch_transit",
                                                      launch_azimuth_deg=ok)), [], ok)
        for bad in (-0.1, 360.5, 1000):
            self.assertProblem(example("launch_transit", launch_azimuth_deg=bad), "outside")

    def test_tof_hours_range(self):
        base = dict(launch_azimuth_deg=KeyError)
        for ok in (1, 1.0, 72.5, 200000.0):
            self.assertEqual(actions.validate(example("launch_transit", tof_hours=ok,
                                                      **base)), [], ok)
        for bad in (0.99, 0, -5, 200000.1):
            self.assertProblem(example("launch_transit", tof_hours=bad, **base), "outside")

    def test_other_documented_ranges(self):
        self.assertProblem(example("launch_transit", entry_fpa_deg=0.0), "outside")
        self.assertProblem(example("launch_transit", entry_fpa_deg=-90.0), "outside")
        self.assertEqual(actions.validate(example("launch_transit", entry_fpa_deg=-6.5)), [])
        self.assertProblem(example("launch_transit", target_lat_deg=90.0), "outside")
        self.assertProblem(example("launch_transit", target_lon_deg=181.0), "outside")
        self.assertProblem(example("scan_surface_swathe", radius_deg=1.9), "outside")
        self.assertProblem(example("scan_surface_swathe", radius_deg=25.1), "outside")
        self.assertEqual(actions.validate(example("scan_surface_swathe", radius_deg=12.0)), [])
        self.assertProblem(example("set_policy", duty_cycle=1.6), "outside")
        self.assertProblem(example("set_policy", priority=0), "outside")
        self.assertProblem(example("set_policy", priority=6), "outside")
        self.assertProblem(example("post_market_order", quantity=500.5), "outside")
        self.assertProblem(example("post_market_order", ttl_ticks=0), "outside")
        self.assertProblem(example("post_market_order", ttl_ticks=1001), "outside")
        self.assertEqual(actions.validate(example("post_market_order", ttl_ticks=1000)), [])
        self.assertProblem(example("build_assembly", label="x" * 65), "characters")
        self.assertEqual(actions.validate(example("build_assembly", label="x" * 64)), [])

    def test_launch_transit_needs_a_destination(self):
        self.assertProblem(example("launch_transit", destination_node=KeyError),
                           "needs destination_node")
        land_anywhere = example("launch_transit", destination_node=KeyError,
                                launch_azimuth_deg=KeyError, tof_hours=80.0,
                                target_body="moon", target_lat_deg=-89.4,
                                target_lon_deg=122.0)
        self.assertEqual(actions.validate(land_anywhere), [])
        land_anywhere.pop("target_lon_deg")
        self.assertProblem(land_anywhere, "needs destination_node")

    def test_launch_transit_needs_azimuth_or_tof(self):
        self.assertProblem(example("launch_transit", launch_azimuth_deg=KeyError),
                           "launch_azimuth_deg")

    def test_types(self):
        self.assertProblem(example("spot_trade", delta_tonnes="10"), "must be a number")
        self.assertProblem(example("spot_trade", delta_tonnes=True), "must be a number")
        self.assertProblem(example("spot_trade", delta_tonnes=float("nan")), "finite")
        self.assertProblem(example("spot_trade", delta_tonnes=float("inf")), "finite")
        self.assertProblem(example("spot_trade", node_id=7), "must be a string")
        self.assertProblem(example("spot_trade", node_id=""), "is empty")
        self.assertProblem(example("launch_transit", weather_override="false"),
                           "true or false")
        self.assertProblem(example("launch_transit", weather_override=0), "true or false")
        self.assertProblem(example("launch_transit", kits="kit-1"), "must be a list")
        self.assertProblem(example("launch_transit", kits=[1]), "must be a string")
        self.assertProblem(example("launch_transit", cargo=[("lox", 1.0)]), "must be an object")
        self.assertProblem(example("post_market_order", ttl_ticks=10.0), "must be an integer")
        self.assertProblem(example("claim_consortium_leg", leg_index=-1), ">= 0")
        self.assertProblem(example("set_utility_tariff", tariff="cheap"), "must be an object")

    def test_enums(self):
        self.assertProblem(example("spot_trade", commodity="kerosene"), "allowed values")
        self.assertProblem(example("upload_flight_software", phase="landing"), "allowed values")
        self.assertProblem(example("post_market_order", side="short"), "allowed values")
        self.assertProblem(example("launch_transit", transfer_mode="warp"), "allowed values")
        self.assertProblem(example("launch_transit", cargo={"gold": 1.0}), "not a commodity")
        self.assertProblem(example("launch_transit", cargo={"lox": -1.0}), ">= 0")
        self.assertProblem(example("register_blueprint", frame="solar_array"), "frame_*")
        self.assertProblem(example("register_blueprint", modules=["warp_core"]),
                           "allowed values")
        for mode in ("hohmann", "lambert", "fast_burn", "low_energy"):
            self.assertEqual(actions.validate(example(
                "launch_transit", launch_azimuth_deg=KeyError, tof_hours=5.0,
                transfer_mode=mode)), [], mode)
        for phase in ("ascent", "booster_landing", "atmospheric_reentry",
                      "powered_descent", "orbital_docking"):
            self.assertEqual(actions.validate(example("upload_flight_software",
                                                      phase=phase)), [], phase)

    def test_source_size_limit(self):
        ok = "x" * 24576
        self.assertEqual(actions.validate(example("upload_flight_software", source=ok)), [])
        self.assertProblem(example("upload_flight_software", source=ok + "x"), "bytes")
        self.assertProblem(example("upload_site_autonomy", source=ok + "x"), "bytes")
        # The limit is bytes, not characters.
        self.assertProblem(example("upload_flight_software", source="é" * 12289), "bytes")
        self.assertEqual(actions.validate(example("upload_flight_software",
                                                  source="é" * 12288)), [])

    def test_sanity_rules_for_amounts(self):
        self.assertProblem(example("draw_credit", amount=0), "> 0")
        self.assertProblem(example("repay_credit", amount=-1.0), "> 0")
        self.assertProblem(example("refuel_assembly", lox_tonnes=-1.0), ">= 0")
        self.assertProblem(example("transfer_propellant", lox_tonnes=-1.0), ">= 0")

    def test_consortium_shares_must_sum_to_10000(self):
        legs = [dict(g) for g in EXAMPLES["propose_consortium"]["legs"]]
        legs[0]["share_bps"] = 5000
        self.assertProblem(example("propose_consortium", legs=legs), "10000")

    def test_send_comms_recipient_follows_schema_json(self):
        # schema.json: recipient_id is required and may be null.
        self.assertEqual(actions.validate(example("send_comms")), [])
        self.assertEqual(actions.validate(example("send_comms", recipient_id="co-z9y8x7")), [])
        self.assertProblem(example("send_comms", recipient_id=KeyError),
                           "missing required field recipient_id")

    def test_several_problems_are_all_reported(self):
        problems = actions.validate({"kind": "spot_trade", "node_id": "earth",
                                     "delta_tonnes": 900, "price": 1})
        self.assertEqual(len(problems), 3, problems)


class TestBuilders(unittest.TestCase):
    def check(self, action, expected):
        self.assertEqual(action, expected)
        self.assertEqual(actions.validate(action), [])
        json.dumps(action, allow_nan=False)

    def test_spot_trade(self):
        self.check(actions.spot_trade("earth", "lox", 414.1),
                   {"kind": "spot_trade", "node_id": "earth", "commodity": "lox",
                    "delta_tonnes": 414.1})
        self.check(actions.spot_trade("earth_baja", "refined_rare", -12),
                   {"kind": "spot_trade", "node_id": "earth_baja",
                    "commodity": "refined_rare", "delta_tonnes": -12})
        for bad in (("earth", "lox", 500.5), ("earth", "lox", -600),
                    ("earth", "water", 1.0), ("earth", "lox", "1"),
                    ("earth", "lox", None), (None, "lox", 1.0)):
            with self.assertRaises(ValueError):
                actions.spot_trade(*bad)

    def test_refuel_assembly_omits_none(self):
        # The exact starter-lifter load from CLAUDE.md.
        self.check(actions.refuel_assembly(ASM, lox_tonnes=414.1, lch4_tonnes=90.2,
                                           lh2_tonnes=15.8),
                   {"kind": "refuel_assembly", "assembly_id": ASM, "lox_tonnes": 414.1,
                    "lh2_tonnes": 15.8, "lch4_tonnes": 90.2})
        self.check(actions.refuel_assembly(ASM), {"kind": "refuel_assembly",
                                                  "assembly_id": ASM})
        self.check(actions.refuel_assembly(ASM, 1.0, 2.0, 3.0, 4.0, 5.0, "asm-tanker"),
                   {"kind": "refuel_assembly", "assembly_id": ASM,
                    "from_assembly_id": "asm-tanker", "lox_tonnes": 1.0,
                    "lh2_tonnes": 2.0, "lch4_tonnes": 3.0, "rp1_tonnes": 4.0,
                    "xenon_tonnes": 5.0})
        with self.assertRaises(ValueError):
            actions.refuel_assembly(ASM, lox_tonnes=-1.0)
        with self.assertRaises(ValueError):
            actions.refuel_assembly(ASM, lox_tonnes="414.1")
        with self.assertRaises(ValueError):
            actions.refuel_assembly(None, lox_tonnes=1.0)

    def test_upload_flight_software(self):
        src = "def step(telem, mem):\n    return {\"throttle\": 1.0}\n"
        self.check(actions.upload_flight_software("ascent_v1", "ascent", src),
                   {"kind": "upload_flight_software", "name": "ascent_v1",
                    "phase": "ascent", "source": src})
        with self.assertRaises(ValueError) as ctx:
            actions.upload_flight_software("big", "ascent", "#" * 24577)
        self.assertIn("24577 bytes", str(ctx.exception))
        self.assertLess(len(str(ctx.exception)), 300)     # the source is not echoed
        self.check(actions.upload_flight_software("edge", "ascent", "#" * 24576),
                   {"kind": "upload_flight_software", "name": "edge",
                    "phase": "ascent", "source": "#" * 24576})
        with self.assertRaises(ValueError):
            actions.upload_flight_software("x", "liftoff", src)
        with self.assertRaises(ValueError):
            actions.upload_flight_software("x", "ascent", src.encode("utf-8"))

    def test_real_controller_source_builds(self):
        path = os.path.join(ROOT, "flight_sw", "ascent_v1.py")
        if not os.path.isfile(path):
            self.skipTest("flight_sw/ascent_v1.py not present")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        action = actions.upload_flight_software("ascent_v1", "ascent", src)
        self.assertEqual(action["source"], src)

    def test_bind_flight_software(self):
        self.check(actions.bind_flight_software(ASM, "ascent", "gnc-7"),
                   {"kind": "bind_flight_software", "assembly_id": ASM,
                    "phase": "ascent", "program_id": "gnc-7"})
        with self.assertRaises(ValueError):
            actions.bind_flight_software(ASM, "ascent", None)

    def test_power_satellite_builders(self):
        self.check(actions.register_blueprint("sat", "frame_orbital", ["solar_power_transmitter", "radiator"]),
                   {"kind": "register_blueprint", "name": "sat", "frame": "frame_orbital",
                    "modules": ["solar_power_transmitter", "radiator"]})
        self.check(actions.build_assembly("sat", "earth_baja", packed=True, label="sat-1"),
                   {"kind": "build_assembly", "blueprint_id": "sat", "node_id": "earth_baja",
                    "packed": True, "label": "sat-1"})
        self.check(actions.deploy_kit("sat-1"), {"kind": "deploy_kit", "kit_id": "sat-1"})
        self.check(actions.upload_site_autonomy("fdir", "def step_site(telem, mem):\n    return {}\n"),
                   {"kind": "upload_site_autonomy", "name": "fdir",
                    "source": "def step_site(telem, mem):\n    return {}\n"})
        self.check(actions.bind_site_autonomy("asm-1", "edge-1"),
                   {"kind": "bind_site_autonomy", "assembly_id": "asm-1", "program_id": "edge-1"})
        self.check(actions.set_policy("asm-1", enabled=True, duty_cycle=1.0),
                   {"kind": "set_policy", "assembly_id": "asm-1", "enabled": True, "duty_cycle": 1.0})
        self.check(actions.launch_surface(ASM, "leo_return", 133.63, kits=["sat-1"],
                                          cargo={"structural_parts": 1.0}),
                   {"kind": "launch_transit", "assembly_id": ASM, "destination_node": "leo_return",
                    "launch_azimuth_deg": 133.63, "kits": ["sat-1"],
                    "cargo": {"structural_parts": 1.0}, "weather_override": False})
        for bad in (lambda: actions.register_blueprint("sat", "frame_orbital", None),
                    lambda: actions.build_assembly(None, "earth_baja"),
                    lambda: actions.deploy_kit(None),
                    lambda: actions.bind_site_autonomy("asm-1", None),
                    lambda: actions.set_policy(None, enabled=True),
                    lambda: actions.set_policy("asm-1", duty_cycle=2.0)):
            with self.assertRaises((ValueError, TypeError)):
                bad()

    def test_launch_surface(self):
        self.check(actions.launch_surface(ASM, "leo_return", 133.63),
                   {"kind": "launch_transit", "assembly_id": ASM,
                    "destination_node": "leo_return", "launch_azimuth_deg": 133.63,
                    "weather_override": False})
        self.check(actions.launch_surface(ASM, "sso_polar", 188.87,
                                          cargo={"lox": 2.0}, kits=["kit-1"],
                                          weather_override=True),
                   {"kind": "launch_transit", "assembly_id": ASM,
                    "destination_node": "sso_polar", "launch_azimuth_deg": 188.87,
                    "cargo": {"lox": 2.0}, "kits": ["kit-1"], "weather_override": True})
        for bad in (-1.0, 361.0, None, "133.63"):
            with self.assertRaises(ValueError):
                actions.launch_surface(ASM, "leo_return", bad)
        with self.assertRaises(ValueError):
            actions.launch_surface(ASM, None, 133.63)
        with self.assertRaises(ValueError):          # a truthy string must not launch
            actions.launch_surface(ASM, "leo_return", 133.63, weather_override="false")
        # None means "not given": the field is left out and the server default
        # (false: hold on the pad during a scrub) applies.
        self.assertNotIn("weather_override", actions.launch_surface(
            ASM, "leo_return", 133.63, weather_override=None))

    def test_launch_surface_has_no_tof_and_transfer_has_no_azimuth(self):
        self.assertNotIn("tof_hours", actions.launch_surface(ASM, "leo_return", 133.63))
        transfer = actions.launch_transfer(ASM, "llo_depot", 96.0)
        self.assertNotIn("launch_azimuth_deg", transfer)
        self.assertNotIn("weather_override", transfer)

    def test_launch_transfer(self):
        self.check(actions.launch_transfer(ASM, "llo_depot", 96.0),
                   {"kind": "launch_transit", "assembly_id": ASM,
                    "destination_node": "llo_depot", "tof_hours": 96.0})
        self.check(actions.launch_transfer(ASM, "llo_depot", 96.0,
                                           transfer_mode="fast_burn",
                                           cargo={"lox": 1.5}, kits=["kit-2"]),
                   {"kind": "launch_transit", "assembly_id": ASM,
                    "destination_node": "llo_depot", "tof_hours": 96.0,
                    "transfer_mode": "fast_burn", "cargo": {"lox": 1.5},
                    "kits": ["kit-2"]})
        for bad in (0.5, 200001.0, None, "96"):
            with self.assertRaises(ValueError):
                actions.launch_transfer(ASM, "llo_depot", bad)
        with self.assertRaises(ValueError):
            actions.launch_transfer(ASM, "llo_depot", 96.0, transfer_mode="bielliptic")

    def test_credit(self):
        self.check(actions.draw_credit(100000.0), {"kind": "draw_credit", "amount": 100000.0})
        self.check(actions.repay_credit(2500), {"kind": "repay_credit", "amount": 2500})
        for fn in (actions.draw_credit, actions.repay_credit):
            for bad in (0, -1.0, None, "100", float("nan")):
                with self.assertRaises(ValueError):
                    fn(bad)

    def test_send_comms(self):
        # recipient_id is always present: schema.json marks it required, and
        # both documents agree that null means a public broadcast.
        self.check(actions.send_comms("lox", "selling 40 t"),
                   {"kind": "send_comms", "recipient_id": None, "topic": "lox",
                    "body": "selling 40 t"})
        self.check(actions.send_comms("lox", "for you", recipient_id="co-z9y8x7"),
                   {"kind": "send_comms", "recipient_id": "co-z9y8x7", "topic": "lox",
                    "body": "for you"})
        with self.assertRaises(ValueError):
            actions.send_comms(None, "x")
        with self.assertRaises(ValueError):
            actions.send_comms("x", 5)

    def test_no_builder_output_contains_none_except_broadcast_recipient(self):
        built = [actions.spot_trade("earth", "lh2", 15.8),
                 actions.refuel_assembly(ASM, lox_tonnes=1.0),
                 actions.upload_flight_software("a", "ascent", "x"),
                 actions.bind_flight_software(ASM, "ascent", "gnc-1"),
                 actions.launch_surface(ASM, "leo_return", 133.63),
                 actions.launch_transfer(ASM, "llo_depot", 96.0),
                 actions.draw_credit(1.0), actions.repay_credit(1.0),
                 actions.send_comms("t", "b", "co-1")]
        for action in built:
            self.assertEqual(actions.validate(action), [], action)
            self.assertNotIn(None, list(action.values()), action)


class TestIdempotencyKey(unittest.TestCase):
    ALLOWED = re.compile(r"[A-Za-z0-9._-]{1,120}")

    def test_deterministic(self):
        a = actions.idempotency_key("co-36971", "fuel-and-launch", 3)
        b = actions.idempotency_key("co-36971", "fuel-and-launch", 3)
        self.assertEqual(a, b)
        self.assertEqual(a, "co-36971.fuel-and-launch.s3.a1")
        self.assertEqual(a, actions.idempotency_key("co-36971", "fuel-and-launch", 3, 1))
        self.assertEqual(a, actions.idempotency_key("co-36971", "fuel-and-launch", 3,
                                                    attempt=1))

    def test_differs_by_every_argument(self):
        base = actions.idempotency_key("co-36971", "plan", 1, 1)
        others = [actions.idempotency_key("co-36972", "plan", 1, 1),
                  actions.idempotency_key("co-36971", "plan2", 1, 1),
                  actions.idempotency_key("co-36971", "plan", 2, 1),
                  actions.idempotency_key("co-36971", "plan", 1, 2),
                  actions.idempotency_key("co-36971", "plan", "refuel", 1)]
        self.assertEqual(len(set(others + [base])), 6)

    def test_many_steps_and_attempts_are_unique(self):
        keys = set()
        for step in range(40):
            for attempt in range(1, 6):
                keys.add(actions.idempotency_key("co-36971", "plan", step, attempt))
        self.assertEqual(len(keys), 200)

    def test_allowed_characters_only(self):
        samples = [("co-36971", "plan", 1, 1),
                   ("co 36971", "fuel & launch", "step/1", 2),
                   ("co-36971", "tick:813 launch#01", 4, 1),
                   ("co-36971", "火箭", "étape", 1),
                   ("co-36971", "a.b", "c", 1),
                   ("co-36971", "plan\n", "step\n", 1),
                   ("co-36971", "x" * 500, 9, 12)]
        for args in samples:
            key = actions.idempotency_key(*args)
            self.assertTrue(self.ALLOWED.fullmatch(key), (args, key))
            self.assertEqual(key, actions.idempotency_key(*args))

    def test_length_limit(self):
        for n in (80, 100, 101, 120, 121, 5000):
            for attempt in (1, 123456):
                key = actions.idempotency_key("co-36971", "p" * n, 7, attempt)
                self.assertLessEqual(len(key), 120, (n, attempt))
                self.assertTrue(self.ALLOWED.fullmatch(key))

    def test_long_or_sanitized_inputs_do_not_collide(self):
        long_a = actions.idempotency_key("co-1", "p" * 300 + "a", 1)
        long_b = actions.idempotency_key("co-1", "p" * 300 + "b", 1)
        self.assertNotEqual(long_a, long_b)
        self.assertNotEqual(actions.idempotency_key("co-1", "p" * 300, 1, 1),
                            actions.idempotency_key("co-1", "p" * 300, 1, 2))
        self.assertNotEqual(actions.idempotency_key("co-1", "a b", 1),
                            actions.idempotency_key("co-1", "a_b", 1))
        self.assertNotEqual(actions.idempotency_key("co-1", "a/b", 1),
                            actions.idempotency_key("co-1", "a:b", 1))
        # A dot inside a part must not blur the part boundary.
        self.assertNotEqual(actions.idempotency_key("co-1", "a.sb", "c"),
                            actions.idempotency_key("co-1", "a", "b.sc"))

    def test_bad_arguments(self):
        for args in (("co-1", "plan", 1, 0), ("co-1", "plan", 1, -1),
                     ("co-1", "plan", 1, 1.0), ("co-1", "plan", 1, True),
                     ("co-1", "plan", 1, "1"), ("", "plan", 1), ("co-1", "", 1),
                     ("co-1", "plan", ""), (None, "plan", 1), ("co-1", None, 1),
                     ("co-1", "plan", None)):
            with self.assertRaises(ValueError):
                actions.idempotency_key(*args)

    def test_step_zero_is_allowed(self):
        self.assertEqual(actions.idempotency_key("co-1", "plan", 0), "co-1.plan.s0.a1")


if __name__ == "__main__":
    unittest.main()
