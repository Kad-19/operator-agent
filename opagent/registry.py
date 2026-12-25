"""Registries: owners, products, agents, rules and delivery channels are YAML entries checked by a schema.

Files are the source of truth. An entry that fails its schema is refused, so no agent ever reads it.
Agent records inherit from a base record and state only what differs; `locked` fields of the base
cannot be overridden.
"""
import copy
import hashlib
import json
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = ROOT / "registries" / "schemas"


class RegistryError(Exception):
    pass


def validate(kind, entry):
    schema = json.loads((SCHEMAS / f"{kind}.schema.json").read_text())
    try:
        jsonschema.validate(entry, schema)
    except jsonschema.ValidationError as e:
        where = "/".join(str(p) for p in e.path) or "(top)"
        raise RegistryError(f"{kind} {entry.get('id', '?')}: {where}: {e.message}") from e
    return entry


def entry_hash(entry):
    return hashlib.sha256(json.dumps(entry, sort_keys=True, default=str).encode()).hexdigest()[:12]


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_agents(folder=None):
    folder = Path(folder or ROOT / "registries" / "agents")
    raw = {}
    for f in sorted(folder.glob("*.yaml")):
        e = yaml.safe_load(f.read_text())
        raw[e["id"]] = e

    def resolve(aid, seen=()):
        if aid in seen:
            raise RegistryError(f"agent {aid} inherits from itself")
        e = raw[aid]
        if not e.get("base"):
            return copy.deepcopy(e)
        if e["base"] not in raw:
            raise RegistryError(f"agent {aid}: unknown base {e['base']}")
        parent = resolve(e["base"], seen + (aid,))
        for path in parent.get("locked", []):
            if path in e and e[path] != parent.get(path):
                raise RegistryError(f"agent {aid} may not override locked field {path}")
        merged = _merge(parent, e)
        merged["always"] = parent.get("always", []) + [x for x in e.get("always", []) if x not in parent.get("always", [])]
        return merged

    out = {}
    for aid in raw:
        a = resolve(aid)
        if a.get("abstract") and raw[aid].get("abstract"):
            continue
        a["abstract"] = False
        out[aid] = validate("agent", a)
    return out


class Business:
    """The owner, the products they sell, their rules and delivery channels: one source for every shared fact."""

    def __init__(self, owner, products, rules, channels, evidence_root=None):
        self.owner = validate("owner", owner)
        self.products = {p["id"]: validate("product", p) for p in products}
        self.rules = [validate("rule", r) for r in rules]
        self.channels = {c["id"]: c for c in channels}
        self.evidence_root = Path(evidence_root) if evidence_root else None
        for p in self.products.values():
            if p["owner"] != owner["id"]:
                raise RegistryError(f"product {p['id']}: unknown owner {p['owner']}")
            if p["delivery"]["channel"] not in self.channels:
                raise RegistryError(f"product {p['id']}: unknown delivery channel {p['delivery']['channel']}")
            for ev in p["evidence"]:
                if self.evidence_root and ev.get("file") and not (self.evidence_root / ev["file"]).exists():
                    raise RegistryError(f"product {p['id']}: evidence file {ev['file']} does not exist")

    @classmethod
    def from_files(cls, folder=None, owner_id=None):
        folder = Path(folder or ROOT / "registries")
        owners = [yaml.safe_load(f.read_text()) for f in sorted((folder / "owners").glob("*.yaml"))]
        owner = next(o for o in owners if owner_id in (None, o["id"]))
        products = [yaml.safe_load(f.read_text()) for f in sorted((folder / "products").glob("*.yaml"))]
        products = [p for p in products if p["owner"] == owner["id"]]
        rules = yaml.safe_load((folder / "rules.yaml").read_text())["rules"]
        channels = [yaml.safe_load(f.read_text()) for f in sorted((folder / "channels").glob("*.yaml"))]
        return cls(owner, products, rules, channels, evidence_root=ROOT)

    # -- the only readers of a price, an evidence entry or a limit --
    def live_products(self):
        return [p for p in self.products.values() if p["status"] == "live"]

    def price(self, product_id, kind="pilot"):
        return self.products[product_id]["prices"][kind]["cents"]

    def all_prices(self):
        return {(p["id"], k): v["cents"] for p in self.products.values() for k, v in p["prices"].items()}

    def evidence(self):
        return {e["id"]: e for p in self.live_products() for e in p["evidence"]}

    def limits(self):
        return [l for p in self.live_products() for l in p["limits"]]

    def set_price(self, product_id, kind, cents, by, when, why):
        """An owner's change makes a new version of the entry; the old price stays in its lineage."""
        p = copy.deepcopy(self.products[product_id])
        old = p["prices"].get(kind, {}).get("cents")
        p["prices"].setdefault(kind, {"unit": kind})["cents"] = int(cents)
        p["version"] += 1
        p["lineage"].append({"version": p["version"], "by": by, "at": when, "why": why, "was": {kind: old}})
        self.products[product_id] = validate("product", p)
        return old

    def add_rule(self, rule):
        rule = validate("rule", rule)
        self.rules = [r for r in self.rules if r["id"] != rule["id"]] + [rule]

    def versions(self):
        return {"owner": f"{self.owner['id']}@{self.owner['version']}",
                "products": {p["id"]: p["version"] for p in self.products.values()},
                "rules": entry_hash({"r": self.rules})}

    def dump(self):
        return {"owner": self.owner, "products": list(self.products.values()), "rules": self.rules,
                "channels": list(self.channels.values())}

    @classmethod
    def load(cls, d):
        return cls(d["owner"], d["products"], d["rules"], d["channels"])


def money(cents):
    return f"${cents // 100:,}" if cents % 100 == 0 else f"${cents / 100:,.2f}"
