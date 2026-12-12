"""Action builders and local validation for POST /v1/company/actions.

The server validates with deny_unknown_fields: one unknown or mistyped field
rejects the whole batch with HTTP 400. validate() catches that locally, using
docs/api/schema.json as the source of truth for kinds and field names, plus
the numeric caps written in the ICDs (docs/docs_actions.txt section 1,
docs/docs_physics.txt for tof_hours).

Nothing here talks to the network. Stdlib only.
"""
import hashlib
import json
import math
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import config  # noqa: E402

SCHEMA_PATH = os.path.join(config.ROOT, "docs", "api", "schema.json")
MAX_SOURCE_BYTES = 24576          # FLIGHT_VM_SPEC max_source_bytes
MAX_KEY_CHARS = 120

# ---------------------------------------------------------------- idempotency

_KEY_PART_BAD = re.compile(r"[^A-Za-z0-9_-]")


def idempotency_key(company_id, plan_id, step, attempt=1):
    """Deterministic key for one POST of one plan step.

    Same arguments always give the same key, so a network retry of the same
    POST is deduplicated by the server. Bump `attempt` only when you have
    seen the action_receipt of the previous attempt and decided to redo the
    step on purpose.

    The result is at most 120 characters of [A-Za-z0-9._-]. Parts that hold
    other characters (or a result that would be too long) get a short hash of
    the raw parts appended, so two different inputs never share a key.
    """
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        raise ValueError("attempt must be an integer >= 1")
    parts = [str(company_id), str(plan_id), str(step)]
    if company_id is None or plan_id is None or step is None or "" in parts:
        raise ValueError("company_id, plan_id and step must be non-empty")
    clean = [_KEY_PART_BAD.sub("_", p) for p in parts]
    key = "%s.%s.s%s.a%d" % (clean[0], clean[1], clean[2], attempt)
    if clean != parts or len(key) > MAX_KEY_CHARS:
        raw = json.dumps(parts + [attempt]).encode("utf-8")
        tail = ".a%d.%s" % (attempt, hashlib.sha256(raw).hexdigest()[:16])
        head = "%s.%s.s%s" % (clean[0], clean[1], clean[2])
        key = head[:MAX_KEY_CHARS - len(tail)] + tail
    return key


# --------------------------------------------------------------------- schema

_cache = {}


def _load_file(path):
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    entries = doc.get("actions") if isinstance(doc, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError("%s: no 'actions' list; the schema file changed shape" % path)
    schema = {}
    for entry in entries:
        if (not isinstance(entry, dict) or not isinstance(entry.get("kind"), str)
                or not isinstance(entry.get("required"), list)
                or not isinstance(entry.get("fields"), dict)):
            raise ValueError("%s: an action entry is not {kind, required, fields}" % path)
        schema[entry["kind"]] = {"required": list(entry["required"]),
                                 "fields": dict(entry["fields"])}
    count = doc.get("actions_count")
    if count is not None and count != len(schema):
        raise ValueError("%s: actions_count says %s but %d kinds were read"
                         % (path, count, len(schema)))
    return schema, doc.get("enums") or {}


def load_action_schema(path=None):
    """{kind: {"required": [...], "fields": {name: type text}}} from schema.json.

    "required" is kept exactly as the file has it, so it starts with "kind".
    "fields" does not list "kind". Each call returns a fresh dict.
    """
    schema, _ = _load_file(path or SCHEMA_PATH)
    return schema


def _defaults():
    if "schema" not in _cache:
        _cache["schema"], _cache["enums"] = _load_file(SCHEMA_PATH)
    return _cache["schema"], _cache["enums"]


# ------------------------------------------------------- field type handling
# schema.json describes each field with a short text such as "f64? (0..1.5)",
# "Vec<KitId>?" or "buy|sell". _parse_type turns that into a small tuple.

_STR_NAMES = ("string", "CompanyId", "ContractId", "AssemblyId", "KitId")
_UINT_NAMES = ("u8", "u64", "usize")
_ENUM_NAMES = {"Commodity": "commodities", "FlightPhase": "flight_phases",
               "ModuleKind": "modules"}
_INLINE_ENUM = re.compile(r"^[a-z0-9_]+(\|[a-z0-9_]+)+$")
_STRUCT_NAME = re.compile(r"^[A-Z][A-Za-z0-9]*$")


def _parse_head(head):
    head = head.strip()
    if head in _STR_NAMES:
        return ("str",)
    if head == "f64":
        return ("num",)
    if head in _UINT_NAMES:
        return ("uint",)
    if head == "bool":
        return ("bool",)
    if head in _ENUM_NAMES:
        return ("enum", _ENUM_NAMES[head])
    if head.startswith("Vec<") and head.endswith(">"):
        return ("list", _parse_head(head[4:-1]))
    if head.startswith("BTreeMap<") and head.endswith(">"):
        return ("map",)
    if _INLINE_ENUM.match(head):
        return ("oneof", tuple(head.split("|")))
    if _STRUCT_NAME.match(head):
        return ("obj", head)
    return ("any",)


def _parse_type(text):
    """Returns (type tuple, nullable). nullable is True only when the schema
    text itself says null is a meaningful value (send_comms.recipient_id)."""
    head = str(text).split(" (", 1)[0].strip()
    nullable = False
    if re.search(r"\|\s*null$", head):
        nullable = True
        head = head.rsplit("|", 1)[0].strip()
    if head.endswith("?"):
        head = head[:-1].strip()
    m = re.match(r"^Option<(.+)>$", head)
    if m:
        head = m.group(1)
    return _parse_head(head), nullable


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _short(v):
    text = repr(v)
    return text if len(text) <= 60 else text[:57] + "..."


def _check_type(name, value, typ, enums):
    tag = typ[0]
    if tag == "str":
        if not isinstance(value, str):
            return ["%s must be a string, got %s" % (name, type(value).__name__)]
    elif tag == "num":
        if not _is_num(value):
            return ["%s must be a number, got %s" % (name, type(value).__name__)]
        if not math.isfinite(value):
            return ["%s must be finite, got %s" % (name, _short(value))]
    elif tag == "uint":
        if isinstance(value, bool) or not isinstance(value, int):
            return ["%s must be an integer, got %s" % (name, type(value).__name__)]
        if value < 0:
            return ["%s must be >= 0, got %s" % (name, _short(value))]
    elif tag == "bool":
        if not isinstance(value, bool):
            return ["%s must be true or false, got %s" % (name, type(value).__name__)]
    elif tag in ("enum", "oneof"):
        allowed = enums.get(typ[1]) if tag == "enum" else typ[1]
        if not isinstance(value, str):
            return ["%s must be a string, got %s" % (name, type(value).__name__)]
        if allowed and value not in allowed:
            return ["%s: %s is not one of the allowed values" % (name, _short(value))]
    elif tag == "list":
        if not isinstance(value, list):
            return ["%s must be a list, got %s" % (name, type(value).__name__)]
        out = []
        for i, item in enumerate(value):
            out += _check_type("%s[%d]" % (name, i), item, typ[1], enums)
        return out
    elif tag == "map":
        if not isinstance(value, dict):
            return ["%s must be an object {commodity: tonnes}, got %s"
                    % (name, type(value).__name__)]
        out = []
        allowed = enums.get("commodities")
        for k, v in value.items():
            if allowed and k not in allowed:
                out.append("%s: %s is not a commodity" % (name, _short(k)))
            if not _is_num(v) or not math.isfinite(v):
                out.append("%s[%s] must be a finite number" % (name, _short(k)))
            elif v < 0:
                out.append("%s[%s] must be >= 0, got %s" % (name, _short(k), _short(v)))
        return out
    elif tag == "obj":
        if not isinstance(value, dict):
            return ["%s must be an object (%s), got %s"
                    % (name, typ[1], type(value).__name__)]
    return []


# ------------------------------------------------------------ documented caps
# (kind, field) -> (low, high), both inclusive; None means no bound.
RANGES = {
    ("spot_trade", "delta_tonnes"): (-500.0, 500.0),          # ACTIONS_REF 1
    ("post_market_order", "quantity"): (None, 500.0),         # ACTIONS_REF 1
    ("post_market_order", "ttl_ticks"): (1, 1000),            # ACTIONS_REF 4.6
    ("launch_transit", "launch_azimuth_deg"): (0.0, 360.0),   # compass bearing
    ("launch_transit", "tof_hours"): (1.0, 200000.0),         # PHYSICS_SPEC
    ("launch_transit", "entry_fpa_deg"): (-89.0, -0.1),       # ACTIONS_REF 4.5
    ("launch_transit", "target_lat_deg"): (-89.9, 89.9),
    ("launch_transit", "target_lon_deg"): (-180.0, 180.0),
    ("scan_surface_swathe", "radius_deg"): (2.0, 25.0),
    ("set_policy", "duty_cycle"): (0.0, 1.5),
    ("set_policy", "priority"): (1, 5),
}
# (kind, field) -> max characters
MAX_CHARS = {("build_assembly", "label"): 64}
# (kind, field) -> max UTF-8 bytes
MAX_BYTES = {("upload_flight_software", "source"): MAX_SOURCE_BYTES,
             ("upload_site_autonomy", "source"): MAX_SOURCE_BYTES}

_TONNES = ("lox_tonnes", "lh2_tonnes", "rp1_tonnes", "lch4_tonnes", "xenon_tonnes")


def _check_caps(kind, name, value):
    out = []
    rng = RANGES.get((kind, name))
    if rng is not None and _is_num(value) and math.isfinite(value):
        low, high = rng
        if (low is not None and value < low) or (high is not None and value > high):
            out.append("%s=%s is outside %s..%s"
                       % (name, _short(value),
                          "-inf" if low is None else low,
                          "inf" if high is None else high))
    if isinstance(value, str):
        limit = MAX_CHARS.get((kind, name))
        if limit is not None and len(value) > limit:
            out.append("%s is %d characters, the limit is %d" % (name, len(value), limit))
        limit = MAX_BYTES.get((kind, name))
        if limit is not None:
            size = len(value.encode("utf-8"))
            if size > limit:
                out.append("%s is %d bytes, the limit is %d" % (name, size, limit))
    # Not written in the ICDs, but never meaningful: a negative propellant
    # load or a credit amount that is not positive.
    if _is_num(value) and math.isfinite(value):
        if name in _TONNES and value < 0:
            out.append("%s must be >= 0, got %s" % (name, _short(value)))
        if kind in ("draw_credit", "repay_credit") and name == "amount" and value <= 0:
            out.append("amount must be > 0, got %s" % _short(value))
    return out


def _check_cross_fields(kind, action):
    out = []
    if kind == "launch_transit":
        has_node = action.get("destination_node") is not None
        has_site = all(action.get(k) is not None
                       for k in ("target_body", "target_lat_deg", "target_lon_deg"))
        if not has_node and not has_site:
            out.append("launch_transit needs destination_node, or target_body + "
                       "target_lat_deg + target_lon_deg")
        if action.get("launch_azimuth_deg") is None and action.get("tof_hours") is None:
            out.append("launch_transit needs launch_azimuth_deg (Earth surface "
                       "launch) or tof_hours (orbital / inter-body transfer); the "
                       "server solves neither")
    elif kind == "propose_consortium":
        legs = action.get("legs")
        if isinstance(legs, list) and legs and all(isinstance(g, dict) for g in legs):
            shares = [g.get("share_bps") for g in legs]
            if all(isinstance(s, int) and not isinstance(s, bool) for s in shares):
                if sum(shares) != 10000:
                    out.append("legs share_bps sum to %d, must be 10000" % sum(shares))
    return out


def validate(action, schema=None):
    """Returns a list of problems (strings); an empty list means the action
    looks acceptable. Checks: known kind, every required field present, no
    unknown field, no null where the schema does not allow one, field types,
    enum values, and the documented numeric / size caps.

    It cannot check what only the server knows: the spaceport azimuth
    corridor, cash, inventory, ids, weather.
    """
    default_schema, enums = _defaults()
    if schema is None:
        schema = default_schema
    if not isinstance(action, dict):
        return ["action must be a dict, got %s" % type(action).__name__]
    kind = action.get("kind")
    if not isinstance(kind, str):
        return ["action has no 'kind' string"]
    spec = schema.get(kind)
    if spec is None:
        return ["unknown kind %s" % _short(kind)]
    fields = spec["fields"]
    problems = []
    for name in spec["required"]:
        if name != "kind" and name not in action:
            problems.append("missing required field %s" % name)
    for name in action:
        if name == "kind":
            continue
        if not isinstance(name, str) or name not in fields:
            problems.append("unknown field %s (the server rejects the whole batch)"
                            % _short(name))
            continue
        value = action[name]
        text = fields[name]
        typ, nullable = _parse_type(text)
        if value is None:
            if not nullable:
                problems.append("%s is null; leave the field out instead" % name)
            continue
        found = _check_type(name, value, typ, enums)
        if not found and "frame_*" in str(text) and not value.startswith("frame_"):
            found = ["%s must be a frame_* module, got %s" % (name, _short(value))]
        if not found and typ[0] == "str" and value == "" and name in spec["required"]:
            found = ["%s is empty" % name]
        problems += found
        problems += _check_caps(kind, name, value)
    problems += _check_cross_fields(kind, action)
    return problems


# ------------------------------------------------------------------- builders

def _build(kind, **fields):
    action = {"kind": kind}
    for name, value in fields.items():
        if value is not None:
            action[name] = value
    problems = validate(action)
    if problems:
        raise ValueError("%s: %s" % (kind, "; ".join(problems)))
    return action


def spot_trade(node_id, commodity, delta_tonnes):
    """delta_tonnes > 0 buys, < 0 sells; at most 500 t per action.
    node_id "earth" means the home spaceport."""
    return _build("spot_trade", node_id=node_id, commodity=commodity,
                  delta_tonnes=delta_tonnes)


def refuel_assembly(assembly_id, lox_tonnes=None, lh2_tonnes=None, lch4_tonnes=None,
                    rp1_tonnes=None, xenon_tonnes=None, from_assembly_id=None):
    return _build("refuel_assembly", assembly_id=assembly_id,
                  from_assembly_id=from_assembly_id, lox_tonnes=lox_tonnes,
                  lh2_tonnes=lh2_tonnes, rp1_tonnes=rp1_tonnes,
                  lch4_tonnes=lch4_tonnes, xenon_tonnes=xenon_tonnes)


def upload_flight_software(name, phase, source):
    """source is the program text; more than 24,576 UTF-8 bytes is refused.
    Run tools/lint_vm.py on the file first: this only checks the size."""
    return _build("upload_flight_software", name=name, phase=phase, source=source)


def bind_flight_software(assembly_id, phase, program_id):
    return _build("bind_flight_software", assembly_id=assembly_id, phase=phase,
                  program_id=program_id)


def launch_surface(assembly_id, destination_node, launch_azimuth_deg, cargo=None,
                   kits=None, weather_override=False):
    """Earth surface launch (kind launch_transit). The azimuth must also lie
    inside the spaceport corridor, which only the catalog / server knows."""
    if launch_azimuth_deg is None:
        raise ValueError("launch_transit: launch_azimuth_deg is required for a "
                         "surface launch")
    if destination_node is None:
        raise ValueError("launch_transit: destination_node is required")
    return _build("launch_transit", assembly_id=assembly_id,
                  destination_node=destination_node,
                  launch_azimuth_deg=launch_azimuth_deg, cargo=cargo, kits=kits,
                  weather_override=weather_override)


def launch_transfer(assembly_id, destination_node, tof_hours, transfer_mode=None,
                    cargo=None, kits=None):
    """Orbital or inter-body transfer (kind launch_transit), tof_hours 1..200000."""
    if tof_hours is None:
        raise ValueError("launch_transit: tof_hours is required for a transfer")
    if destination_node is None:
        raise ValueError("launch_transit: destination_node is required")
    return _build("launch_transit", assembly_id=assembly_id,
                  destination_node=destination_node, tof_hours=tof_hours,
                  transfer_mode=transfer_mode, cargo=cargo, kits=kits)


def register_blueprint(name, frame, modules):
    """A station / satellite design: one frame_* plus its modules. The name can
    be used as blueprint_id afterwards."""
    return _build("register_blueprint", name=name, frame=frame, modules=list(modules))


def build_assembly(blueprint_id, node_id, packed=None, label=None, insured=None,
                   use_local_fabrication=None):
    """packed=True builds a stowed PayloadKit instead of a live assembly; its
    label can be used as kit_id in launch_transit kits and deploy_kit."""
    return _build("build_assembly", blueprint_id=blueprint_id, node_id=node_id,
                  packed=packed, label=label, insured=insured,
                  use_local_fabrication=use_local_fabrication)


def deploy_kit(kit_id, label=None):
    return _build("deploy_kit", kit_id=kit_id, label=label)


def upload_site_autonomy(name, source):
    """source defines step_site(telem, mem). Lint it first (entry step_site)."""
    return _build("upload_site_autonomy", name=name, source=source)


def bind_site_autonomy(assembly_id, program_id):
    return _build("bind_site_autonomy", assembly_id=assembly_id, program_id=program_id)


def set_policy(assembly_id, enabled=None, duty_cycle=None, power_beam_target_node=None,
               priority=None, recipe=None, extract_target=None,
               power_beam_target_company=None):
    return _build("set_policy", assembly_id=assembly_id, enabled=enabled,
                  duty_cycle=duty_cycle, power_beam_target_node=power_beam_target_node,
                  power_beam_target_company=power_beam_target_company,
                  priority=priority, recipe=recipe, extract_target=extract_target)


def draw_credit(amount):
    return _build("draw_credit", amount=amount)


def repay_credit(amount):
    return _build("repay_credit", amount=amount)


def send_comms(topic, body, recipient_id=None):
    """recipient_id None broadcasts publicly. schema.json lists recipient_id
    as required and nullable, so it is always sent (null for a broadcast)."""
    action = {"kind": "send_comms", "recipient_id": recipient_id, "topic": topic,
              "body": body}
    problems = validate(action)
    if problems:
        raise ValueError("send_comms: %s" % "; ".join(problems))
    return action
