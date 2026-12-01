#!/usr/bin/env python3
"""Build the OOXML reference from the checked-in schemas and provenance."""
import argparse
import hashlib
import io
import json
import shutil
import sqlite3
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from lxml import etree

PROJECT = Path(__file__).resolve().parent.parent
ROOT = PROJECT / "schema"
SOURCE = ROOT / "sources" / "xsd"
MANIFEST = ROOT / "sources.json"
WEB_OUTPUT = PROJECT / "public" / "reference-data"
OFFLINE_OUTPUT = PROJECT / "reference-offline"
ECMA = "https://ecma-international.org/wp-content/uploads/"
RELEASES = {
    n: f"ECMA-376-{n}_5th_edition_december_{year}.zip"
    for n, year in enumerate((2016, 2021, 2015, 2016), 1)
}
XS = "http://www.w3.org/2001/XMLSchema"
XML = "http://www.w3.org/XML/1998/namespace"
PART_PROFILES = {1: "strict", 2: "opc", 3: "mc", 4: "transitional"}
EXTERNAL = {
    "xml.xsd": "https://www.w3.org/2001/xml.xsd",
    **{name: f"https://www.dublincore.org/schemas/xmls/qdc/2003/04/02/{name}"
       for name in ("dc.xsd", "dcterms.xsd", "dcmitype.xsd")},
}
PARTICLES = {"all", "any", "choice", "element", "group", "sequence"}
TYPE_KINDS = {"complexType", "simpleType"}
KNOWN_COMPONENTS = TYPE_KINDS | {"attribute", "attributeGroup", "element", "group", "notation"}


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def parser():
    return etree.XMLParser(no_network=True, resolve_entities=False)


def kind(node):
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def xchild(node, name):
    return node.find(f"{{{XS}}}{name}")


def integer_or_unbounded(value):
    return None if value == "unbounded" else int(value)


def qname(namespace, name):
    return f"{{{namespace}}}{name}" if namespace else name


def split_name(name):
    if name.startswith("{"):
        return tuple(name[1:].split("}", 1))
    return "", name


def xsd_members(archive, container=""):
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        name = container + entry.filename
        if entry.filename.lower().endswith(".xsd"):
            yield name, archive.read(entry)
        elif entry.filename.lower().endswith(".zip"):
            with ZipFile(io.BytesIO(archive.read(entry))) as nested:
                bad = nested.testzip()
                if bad:
                    raise ValueError(f"Corrupt nested member: {name}!{bad}")
                yield from xsd_members(nested, name + "!")


def extract(archives):
    releases = []
    packages = defaultdict(dict)
    for part, name in RELEASES.items():
        path = archives / name
        with ZipFile(path) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError(f"Corrupt ZIP member: {name}!{bad}")
            members = list(xsd_members(archive))
            with path.open("rb") as binary:
                sha256 = hashlib.file_digest(binary, "sha256").hexdigest()
            releases.append({
                "part": part, "url": ECMA + name, "archive": name,
                "sha256": sha256,
                "entries": archive.namelist(), "xsd_count": len(members),
            })
        profile = PART_PROFILES[part]
        for member, contents in sorted(members):
            filename = PurePosixPath(member.rsplit("!", 1)[-1]).name
            if filename in packages[profile]:
                raise ValueError(f"Duplicate schema filename in {profile}: {member}")
            target = SOURCE / profile / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)
            packages[profile][filename] = {
                "part": part, "member": member, "sha256": hashlib.sha256(contents).hexdigest(),
                "path": f"sources/xsd/{profile}/{filename}",
            }
    for profile, members in packages.items():
        for name, url in EXTERNAL.items():
            if name != "xml.xsd" and profile != "opc":
                continue
            path = ROOT / "sources" / "dependencies" / name
            members[name] = {"url": url, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                             "path": path.relative_to(ROOT).as_posix()}
    return releases, packages


class SchemaSet:
    def __init__(self, profile, members):
        self.profile = profile
        self.files = {}
        self.roots = {}
        self.documents = {}
        self.globals = {}
        self.elements = {}
        self.types = {}
        self.attributes = {}
        self.groups = {}
        self.attribute_groups = {}
        self.notations = {}
        self.substitution_heads = defaultdict(list)
        self.type_children = defaultdict(list)
        self.namespaces = Counter()
        for name, info in sorted(members.items()):
            root = etree.parse(str(ROOT / info["path"]), parser()).getroot()
            if root.tag != qname(XS, "schema"):
                raise ValueError(f"{name}: expected xs:schema")
            namespace = root.get("targetNamespace", "")
            for prefix, uri in root.nsmap.items():
                if prefix:
                    self.namespaces[(uri, prefix)] += 1
            self.roots[name] = root
            self.documents[root] = name
            self.files[name] = {**info, "namespace": namespace, "dependencies": []}
            for node in root:
                tag = kind(node)
                if tag in KNOWN_COMPONENTS:
                    family = "type" if tag in TYPE_KINDS else tag
                    key = family, qname(namespace, node.attrib["name"])
                    if key in self.globals:
                        raise ValueError(f"Duplicate {key} in {profile}")
                    self.globals[key] = node
                elif tag not in {"", "annotation", "import", "include"}:
                    raise ValueError(f"Unhandled top-level XSD component: {name}: {tag}")
        for name, root in self.roots.items():
            self.load_dependencies(name, root)

    def load_dependencies(self, name, root):
        for node in root:
            tag = kind(node)
            if tag not in {"import", "include"}:
                continue
            location = node.get("schemaLocation")
            namespace = node.get("namespace", "") if tag == "import" else root.get("targetNamespace", "")
            target = None
            if location:
                filename = PurePosixPath(unquote(urlsplit(location).path)).name
                if filename in self.files:
                    target = filename
            else:
                matches = [f for f, record in self.files.items() if record["namespace"] == namespace]
                if len(matches) == 1:
                    target = matches[0]
            if target is None or self.files[target]["namespace"] != namespace:
                raise ValueError(f"{self.profile}/{name}:{node.sourceline}: unresolved {tag} {namespace} ({location})")
            self.files[name]["dependencies"].append({
                "kind": tag, "namespace": namespace, "location": location, "target": target,
                "line": node.sourceline,
            })

    def resolve(self, node, value):
        if ":" in value:
            prefix, local = value.split(":", 1)
            return qname(XML if prefix == "xml" else node.nsmap[prefix], local)
        return qname(node.nsmap.get(None, ""), value)

    def declared_name(self, node):
        root = node.getroottree().getroot()
        form = node.get("form", root.get(kind(node) + "FormDefault", "unqualified"))
        namespace = root.get("targetNamespace", "") if node.getparent() is root or form == "qualified" else ""
        return qname(namespace, node.attrib["name"])

    def source(self, node):
        return [self.documents[node.getroottree().getroot()], node.sourceline]

    @cache
    def key(self, node):
        tree = node.getroottree()
        return self.documents[tree.getroot()] + "#" + tree.getelementpath(node)

    def builtin(self, name):
        namespace, local = split_name(name)
        if namespace != XS:
            raise KeyError(f"{self.profile}: unknown type {name}")
        key = "xs:" + local
        if key not in self.types:
            record = {"name": name, "kind": "builtin", "source": None}
            if local == "anyType":
                record.update({
                    "mixed": True,
                    "model": {"kind": "any", "min": 0, "max": None, "namespace": "##any", "process": "lax"},
                    "attributes": [],
                    "wildcards": [{"namespace": "##any", "process": "lax"}],
                })
            self.types[key] = record
        return key

    def global_node(self, family, node, value):
        name = self.resolve(node, value)
        try:
            return self.globals[family, name]
        except KeyError as error:
            raise ValueError(f"{self.profile}/{self.source(node)}: unresolved {family} {name}") from error

    def named_type(self, node, value):
        name = self.resolve(node, value)
        if split_name(name)[0] == XS:
            return self.builtin(name)
        return self.type(self.global_node("type", node, value))

    def inline_or_named_type(self, node, fallback):
        for child in node:
            if kind(child) in TYPE_KINDS:
                return self.type(child)
        return self.named_type(node, node.get("type")) if node.get("type") else self.builtin(qname(XS, fallback))

    def local_options(self, node, names):
        return {name: node.get(name) for name in names if node.get(name) is not None}

    def type(self, node):
        key = self.key(node)
        if key not in self.types:
            self.types[key] = {
                "name": self.declared_name(node) if node.get("name") else None,
                "kind": kind(node), "source": self.source(node),
            }
        return key

    def element(self, node):
        key = self.key(node)
        if key in self.elements:
            return key
        root = node.getroottree().getroot()
        record = {
            "name": self.declared_name(node), "source": self.source(node),
            "global": node.getparent() is root,
            **self.local_options(node, ("default", "fixed", "nillable", "abstract", "block", "final")),
        }
        self.elements[key] = record
        if node.get("block") is None and root.get("blockDefault"):
            record["block"] = root.get("blockDefault")
        head = node.get("substitutionGroup")
        if head:
            record["substitution_head"] = self.element(self.global_node("element", node, head))
            self.substitution_heads[record["substitution_head"]].append(key)
        if head and not node.get("type") and not any(kind(child) in TYPE_KINDS for child in node):
            record["type"] = self.elements[record["substitution_head"]]["type"]
        else:
            record["type"] = self.inline_or_named_type(node, "anyType")
        return key

    def attribute(self, node):
        key = self.key(node)
        if key not in self.attributes:
            self.attributes[key] = {
                "name": self.declared_name(node), "source": self.source(node),
                "type": self.inline_or_named_type(node, "anySimpleType"),
                "global": node.getparent() is node.getroottree().getroot(),
                **self.local_options(node, ("default", "fixed")),
            }
        return key

    def wildcard(self, node):
        return {
            "namespace": node.get("namespace", "##any"), "process": node.get("processContents", "strict"),
            "target_namespace": node.getroottree().getroot().get("targetNamespace", ""),
            "source": self.source(node),
        }

    def particle(self, node):
        tag = kind(node)
        result = {
            "kind": tag, "min": int(node.get("minOccurs", "1")),
            "max": integer_or_unbounded(node.get("maxOccurs", "1")), "source": self.source(node),
        }
        if tag == "element":
            declaration = self.global_node("element", node, node.get("ref")) if node.get("ref") else node
            result["element"] = self.element(declaration)
        elif tag == "any":
            result.update(self.wildcard(node))
        elif tag == "group":
            declaration = self.global_node("group", node, node.attrib["ref"])
            result["group"] = self.group(declaration)
        else:
            children = []
            for child in node:
                if kind(child) in PARTICLES:
                    children.append(self.particle(child))
                elif kind(child) not in {"", "annotation"}:
                    raise ValueError(f"Unhandled particle: {self.source(child)} {kind(child)}")
            result["children"] = children
        return result

    def group(self, node):
        key = self.key(node)
        if key not in self.groups:
            self.groups[key] = {
                "name": self.declared_name(node), "source": self.source(node),
                "model": self.read_model(node),
            }
        return key

    def read_model(self, container):
        matches = [node for node in container if kind(node) in PARTICLES]
        if len(matches) > 1:
            raise ValueError(f"Multiple particle roots: {self.source(container)}")
        return self.particle(matches[0]) if matches else None

    def attribute_content(self, container):
        uses = {}
        wildcards = []
        for node in container:
            tag = kind(node)
            if tag == "attribute":
                declaration = self.global_node("attribute", node, node.get("ref")) if node.get("ref") else node
                key = self.attribute(declaration)
                uses[self.attributes[key]["name"]] = {
                    "attribute": key, "use": node.get("use", "optional"), "source": self.source(node),
                    **self.local_options(node, ("default", "fixed")),
                }
            elif tag == "attributeGroup":
                reference = self.global_node("attributeGroup", node, node.attrib["ref"])
                group = self.attribute_groups[self.attribute_group(reference)]
                for use in group["attributes"]:
                    uses[self.attributes[use["attribute"]]["name"]] = use
                wildcards.extend(group["wildcards"])
            elif tag == "anyAttribute":
                wildcards.append(self.wildcard(node))
        return uses, wildcards

    def attribute_group(self, node):
        key = self.key(node)
        if key not in self.attribute_groups:
            uses, wildcards = self.attribute_content(node)
            self.attribute_groups[key] = {
                "name": self.declared_name(node), "source": self.source(node),
                "attributes": list(uses.values()), "wildcards": wildcards,
            }
        return key

    def simple_structure(self, container, derivation):
        record = {"derivation": derivation, "facets": []}
        if container.get("base"):
            record["base"] = self.named_type(container, container.get("base"))
        if container.get("itemType"):
            record["item_type"] = self.named_type(container, container.get("itemType"))
        if container.get("memberTypes"):
            record["members"] = [self.named_type(container, value) for value in container.get("memberTypes").split()]
        for child in container:
            if kind(child) == "simpleType":
                record.setdefault("inline_types", []).append(self.type(child))
            elif child.get("value") is not None:
                record["facets"].append({"kind": kind(child), "value": child.get("value"),
                                         "source": self.source(child), **self.local_options(child, ("fixed",))})
        return record

    @cache
    def fill_type(self, node):
        key = self.type(node)
        record = self.types[key]
        tag = kind(node)
        root = node.getroottree().getroot()
        record.update(self.local_options(node, ("abstract", "block", "final")))
        for setting in ("block", "final"):
            if setting not in record and root.get(setting + "Default"):
                record[setting] = root.get(setting + "Default")
        if tag == "simpleType":
            container = next(child for child in node if kind(child) in {"list", "restriction", "union"})
            record.update(self.simple_structure(container, kind(container)))
            if "base" not in record and record["derivation"] == "restriction":
                record["base"] = record["inline_types"][0]
            return key
        container = node
        mode = None
        for name in ("complexContent", "simpleContent"):
            wrapper = xchild(node, name)
            if wrapper is not None:
                mode = name
                container = next(child for child in wrapper if kind(child) in {"extension", "restriction"})
                break
        record["mixed"] = node.get("mixed") in {"true", "1"}
        record["text"] = mode == "simpleContent"
        if mode == "complexContent" and wrapper.get("mixed") is not None:
            record["mixed"] = wrapper.get("mixed") in {"true", "1"}
        model = self.read_model(container)
        uses, wildcards = self.attribute_content(container)
        base = {}
        if mode:
            derivation = kind(container)
            record.update(self.simple_structure(container, derivation))
            base_key = record["base"]
            if split_name(self.types[base_key]["name"] or "")[0] != XS:
                self.fill_type(self.global_node("type", container, container.attrib["base"]))
            base = self.types[base_key]
            inherited_uses = {self.attributes[use["attribute"]]["name"]: use for use in base.get("attributes", [])}
            inherited_uses.update(uses)
            uses = inherited_uses
            if derivation == "extension":
                if base.get("model"):
                    model = ({"kind": "sequence", "min": 1, "max": 1,
                              "children": [base["model"], model]} if model else base["model"])
                wildcards = base.get("wildcards", []) + wildcards
        record["model"] = model
        record["attributes"] = [use for use in uses.values() if use["use"] != "prohibited"]
        record["prohibited_attributes"] = [use for use in uses.values() if use["use"] == "prohibited"]
        record["wildcards"] = wildcards
        return key

    @cache
    def substitution(self, element):
        original = self.elements[element]
        block = original.get("block", "").split()
        selected = [] if original.get("abstract") in {"true", "1"} else [element]
        if "substitution" in block or "#all" in block:
            return tuple(selected)
        for member in self.substitution_heads.get(element, ()):
            for candidate in self.substitution(member):
                methods = self.derivation_methods(self.elements[candidate]["type"], original["type"])
                if methods is not None and not methods.intersection(block):
                    selected.append(candidate)
        return tuple(dict.fromkeys(selected))

    def derivation_methods(self, derived, base):
        methods = set()
        while derived != base:
            record = self.types[derived]
            if "base" not in record:
                if base == "xs:anyType":
                    return methods | {"restriction"}
                return None
            methods.add(record["derivation"])
            derived = record["base"]
        return methods

    @cache
    def alternatives(self, type_key, block):
        block = set(block.split())
        result = []
        for child in self.type_children[type_key]:
            if self.types[child]["derivation"] in block or "#all" in block:
                continue
            if self.types[child].get("abstract") not in {"true", "1"} and self.types[child]["name"]:
                result.append(child)
            result.extend(self.alternatives(child, " ".join(sorted(block))))
        return tuple(dict.fromkeys(result))

    def particles_for(self, model):
        if not model or model["max"] == 0:
            return
        tag = model["kind"]
        if tag in {"element", "any"}:
            yield model
        elif tag == "group":
            yield from self.particles_for(self.groups[model["group"]]["model"])
        else:
            for item in model["children"]:
                yield from self.particles_for(item)

    def build(self):
        for (family, name), node in self.globals.items():
            if family == "type":
                self.fill_type(node)
            elif family == "group":
                self.group(node)
            elif family == "attributeGroup":
                self.attribute_group(node)
            elif family == "attribute":
                self.attribute(node)
            elif family == "element":
                self.element(node)
            elif family == "notation":
                self.notations[self.key(node)] = {"name": name, "source": self.source(node),
                                                  **self.local_options(node, ("public", "system"))}
        for root in self.roots.values():
            for node in root.iter():
                tag = kind(node)
                if tag in TYPE_KINDS:
                    self.fill_type(node)
                elif tag == "element" and node.get("name"):
                    self.element(node)
                elif tag == "attribute" and node.get("name"):
                    self.attribute(node)

        for key, record in self.types.items():
            if record.get("base"):
                self.type_children[record["base"]].append(key)
        for record in self.elements.values():
            type_key = record["type"]
            block = " ".join(sorted(set((record.get("block", "") + " " + self.types[type_key].get("block", "")).split())))
            alternatives = self.alternatives(type_key, block)
            if alternatives:
                record["derived_types"] = alternatives

        edges = set()
        wildcard_sites = []
        for parent, record in self.elements.items():
            for type_key in (record["type"], *record.get("derived_types", ())):
                for leaf in self.particles_for(self.types[type_key].get("model")):
                    if leaf["kind"] == "element":
                        for child in self.substitution(leaf["element"]):
                            edges.add((parent, child, type_key))
                    else:
                        wildcard_sites.append([parent, type_key, leaf])
        prefixes = self.prefixes()
        return {
            "files": self.files, "prefixes": prefixes, "elements": self.elements,
            "types": self.types, "attributes": self.attributes, "groups": self.groups,
            "attribute_groups": self.attribute_groups, "notations": self.notations, "edges": sorted(edges),
            "substitutions": {key: self.substitution(key) for key in sorted(self.substitution_heads)},
            "wildcard_sites": wildcard_sites,
        }

    def prefixes(self):
        preferred = {
            "w": "wordprocessingml/main", "s": "spreadsheetml/main", "p": "presentationml/main",
            "a": "drawingml/main", "wp": "drawingml/wordprocessingDrawing", "pic": "drawingml/picture",
            "xdr": "drawingml/spreadsheetDrawing", "c": "drawingml/chart", "cdr": "drawingml/chartDrawing",
            "dgm": "drawingml/diagram", "m": "officeDocument/math", "r": "officeDocument/relationships",
            "ct": "package/2006/content-types", "pr": "package/2006/relationships",
            "cp": "package/2006/metadata/core-properties", "dig": "package/2006/digital-signature",
            "mc": "markup-compatibility/2006", "b": "officeDocument/bibliography",
            "ep": "officeDocument/extendedProperties", "cust": "officeDocument/customProperties",
            "vt": "officeDocument/docPropsVTypes", "dc": "dc/elements/1.1",
            "dcterms": "dc/terms", "dcmitype": "dc/dcmitype",
            "lc": "drawingml/lockedCanvas", "st": "officeDocument/sharedTypes",
            "cx": "officeDocument/customXml", "ac": "officeDocument/characteristics",
            "sl": "schemaLibrary/main",
        }
        prefixes = {"xs": XS, "xml": XML}
        uris = {record["namespace"] for record in self.files.values()} - {""}
        endings = {uri: {
            uri.rstrip("/"),
            uri.rstrip("/").replace("/2006/", "/").replace("/extended-properties", "/extendedProperties")
            .replace("/custom-properties", "/customProperties"),
        } for uri in uris}
        for prefix, suffix in preferred.items():
            matches = sorted(uri for uri, aliases in endings.items()
                             if any(alias.endswith("/" + suffix) for alias in aliases))
            if len(matches) == 1:
                prefixes[prefix] = matches[0]
        for (uri, prefix), _ in self.namespaces.most_common():
            if uri in uris and uri not in prefixes.values() and prefix not in prefixes:
                prefixes[prefix] = uri
        for uri in sorted(uris - set(prefixes.values())):
            i = 1
            while f"ns{i}" in prefixes:
                i += 1
            prefixes[f"ns{i}"] = uri
        return prefixes


class LocalSchemas(etree.Resolver):
    def __init__(self, schema, copies):
        self.schema = schema
        self.copies = copies

    def resolve(self, url, public_id, context):
        name = PurePosixPath(unquote(urlsplit(url).path)).name
        if name in self.copies:
            return self.resolve_string(self.copies[name], context, base_url=url)
        raise OSError(f"{self.schema.profile}: XML Schema requested unavailable resource {url}")


def compile_schemas(schema):
    copies = {}
    source_lines = {}
    for filename, info in schema.files.items():
        root = etree.parse(str(ROOT / info["path"]), parser()).getroot()
        nodes = [node for node in root if kind(node) in {"import", "include"}]
        for node, import_ in zip(nodes, info["dependencies"], strict=True):
            node.set("schemaLocation", import_["target"])
        copies[filename] = etree.tostring(root)
        compiled = etree.fromstring(copies[filename], parser())
        source_lines[filename] = {
            fresh.sourceline: original.sourceline
            for fresh, original in zip(compiled.iter(), root.iter(), strict=True)
            if isinstance(fresh.tag, str)
        }

    xml_parser = parser()
    xml_parser.resolvers.add(LocalSchemas(schema, copies))
    failures = {}
    for filename, content in copies.items():
        try:
            root = etree.fromstring(content, xml_parser, base_url=str(SOURCE / schema.profile / filename))
            etree.XMLSchema(root)
        except etree.XMLSchemaParseError as error:
            diagnostics = []
            for item in error.error_log:
                source = Path(item.filename).name if item.filename else filename
                line = source_lines.get(source, {}).get(item.line)
                diagnostics.append({"file": source, "line": line, "compiled_line": item.line,
                                    "code": item.type_name, "message": item.message})
            failures[filename] = diagnostics
    return failures


def write_database(data, output):
    path = output / "ooxml.sqlite"
    temporary = path.with_suffix(".sqlite.tmp")
    if temporary.exists():
        temporary.unlink()
    with sqlite3.connect(temporary) as db:
        db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE releases(part INTEGER PRIMARY KEY, url TEXT NOT NULL, sha256 TEXT NOT NULL, data TEXT NOT NULL);
            CREATE TABLE files(profile TEXT, filename TEXT, namespace TEXT, data TEXT,
                               PRIMARY KEY(profile, filename));
            CREATE TABLE compile_diagnostics(profile TEXT, entry_schema TEXT, data TEXT,
                                             PRIMARY KEY(profile, entry_schema));
            CREATE TABLE prefixes(profile TEXT, prefix TEXT, namespace TEXT, PRIMARY KEY(profile, prefix));
            CREATE TABLE types(profile TEXT, id TEXT, name TEXT, kind TEXT, data TEXT, PRIMARY KEY(profile, id));
            CREATE TABLE elements(profile TEXT, id TEXT, name TEXT, display_name TEXT, local_name TEXT,
                                  type_id TEXT, is_global INTEGER, data TEXT, PRIMARY KEY(profile, id),
                                  FOREIGN KEY(profile, type_id) REFERENCES types(profile, id));
            CREATE INDEX element_name ON elements(profile, name);
            CREATE INDEX element_local ON elements(local_name, profile);
            CREATE INDEX element_display ON elements(display_name, profile);
            CREATE TABLE attributes(profile TEXT, id TEXT, name TEXT, display_name TEXT, local_name TEXT, type_id TEXT,
                                    data TEXT, PRIMARY KEY(profile, id),
                                    FOREIGN KEY(profile, type_id) REFERENCES types(profile, id));
            CREATE INDEX attribute_local ON attributes(local_name, profile);
            CREATE TABLE type_attributes(profile TEXT, type_id TEXT, attribute_id TEXT, use TEXT, data TEXT,
                                         PRIMARY KEY(profile, type_id, attribute_id),
                                         FOREIGN KEY(profile, type_id) REFERENCES types(profile, id),
                                         FOREIGN KEY(profile, attribute_id) REFERENCES attributes(profile, id));
            CREATE TABLE components(profile TEXT, kind TEXT, id TEXT, name TEXT, data TEXT,
                                    PRIMARY KEY(profile, kind, id));
            CREATE TABLE child_edges(profile TEXT, parent_id TEXT, child_id TEXT, type_id TEXT,
                                     PRIMARY KEY(profile, parent_id, child_id, type_id),
                                     FOREIGN KEY(profile, parent_id) REFERENCES elements(profile, id),
                                     FOREIGN KEY(profile, child_id) REFERENCES elements(profile, id),
                                     FOREIGN KEY(profile, type_id) REFERENCES types(profile, id));
            CREATE INDEX child_edges_reverse ON child_edges(profile, child_id, parent_id, type_id);
            CREATE TABLE wildcard_sites(profile TEXT, parent_id TEXT, type_id TEXT, data TEXT,
                                        FOREIGN KEY(profile, parent_id) REFERENCES elements(profile, id),
                                        FOREIGN KEY(profile, type_id) REFERENCES types(profile, id));
            CREATE INDEX wildcard_parent ON wildcard_sites(profile, parent_id, type_id);
            CREATE VIEW child_lookup AS
            SELECT e.profile, parent.display_name AS parent, child.display_name AS child,
                   e.parent_id, e.child_id, e.type_id, t.name AS type_name, e.type_id != parent.type_id AS via_xsi_type
            FROM child_edges e
            JOIN elements parent ON parent.profile = e.profile AND parent.id = e.parent_id
            JOIN elements child ON child.profile = e.profile AND child.id = e.child_id
            JOIN types t ON t.profile = e.profile AND t.id = e.type_id;
            CREATE VIEW attribute_lookup AS
            SELECT e.profile, e.display_name AS element, a.display_name AS attribute, u.use, e.id AS element_id,
                   a.id AS attribute_id, u.data
            FROM elements e
            JOIN type_attributes u ON u.profile = e.profile AND u.type_id = e.type_id
            JOIN attributes a ON a.profile = u.profile AND a.id = u.attribute_id;
        """)
        db.executemany("INSERT INTO releases VALUES (?,?,?,?)",
                       [(r["part"], r["url"], r["sha256"], encode(r)) for r in data["releases"]])
        for profile, p in data["profiles"].items():
            reverse = {uri: prefix for prefix, uri in p["prefixes"].items()}

            def display(name):
                uri, local = split_name(name)
                return reverse[uri] + ":" + local if uri else local

            db.executemany("INSERT INTO files VALUES (?,?,?,?)",
                           [(profile, name, info["namespace"], encode(info)) for name, info in p["files"].items()])
            db.executemany("INSERT INTO compile_diagnostics VALUES (?,?,?)",
                           [(profile, name, encode(items)) for name, items in p["compile_failures"].items()])
            db.executemany("INSERT INTO prefixes VALUES (?,?,?)",
                           [(profile, prefix, uri) for prefix, uri in p["prefixes"].items()])
            db.executemany("INSERT INTO types VALUES (?,?,?,?,?)",
                           [(profile, key, r["name"], r["kind"], encode(r)) for key, r in p["types"].items()])
            db.executemany("INSERT INTO elements VALUES (?,?,?,?,?,?,?,?)", [
                (profile, key, r["name"], display(r["name"]), split_name(r["name"])[1], r["type"], r["global"], encode(r))
                for key, r in p["elements"].items()
            ])
            db.executemany("INSERT INTO attributes VALUES (?,?,?,?,?,?,?)", [
                (profile, key, r["name"], display(r["name"]), split_name(r["name"])[1], r["type"], encode(r))
                for key, r in p["attributes"].items()
            ])
            db.executemany("INSERT INTO type_attributes VALUES (?,?,?,?,?)", [
                (profile, key, use["attribute"], use["use"], encode(use))
                for key, t in p["types"].items()
                for use in t.get("attributes", []) + t.get("prohibited_attributes", [])
            ])
            for section, tag in (("groups", "group"), ("attribute_groups", "attributeGroup"), ("notations", "notation")):
                db.executemany("INSERT INTO components VALUES (?,?,?,?,?)", [
                    (profile, tag, key, r["name"], encode(r)) for key, r in p[section].items()
                ])
            db.executemany("INSERT INTO child_edges VALUES (?,?,?,?)", [(profile, *edge) for edge in p["edges"]])
            db.executemany("INSERT INTO wildcard_sites VALUES (?,?,?,?)", [
                (profile, parent, type_id, encode(wildcard)) for parent, type_id, wildcard in p["wildcard_sites"]
            ])
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Failed SQLite integrity check")
    temporary.replace(path)


def write_sources(output, releases, profiles):
    (output / "sources.json").write_text(json.dumps({
        "releases": releases,
        "profiles": profiles,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_reference_files(output, data):
    output.mkdir(parents=True, exist_ok=True)
    sources = output / "sources"
    if sources.exists():
        shutil.rmtree(sources)
    files = {record["path"] for profile in data["profiles"].values() for record in profile["files"].values()}
    for relative in sorted(files):
        path = output / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, path)
    write_sources(output, data["releases"], {
        name: {key: profile[key] for key in ("files", "prefixes", "compile_failures")}
        for name, profile in data["profiles"].items()
    })


def write_offline(data):
    write_reference_files(OFFLINE_OUTPUT, data)
    write_database(data, OFFLINE_OUTPUT)
    reference = PROJECT / "reference"
    page = (reference / "index.html").read_text(encoding="utf-8")
    page = "".join(line for line in page.splitlines(keepends=True) if "%BASE_URL%" not in line)
    css = (reference / "reference.css").read_text(encoding="utf-8")
    script = (reference / "reference.js").read_text(encoding="utf-8")
    index = encode(data).replace("<", "\\u003c")
    page = page.replace('<link rel="stylesheet" href="./reference.css">', f"<style>\n{css}</style>")
    page = page.replace(
        '<script type="module" src="./main.js"></script>',
        f'<script type="application/json" id="schema-index">{index}</script>\n'
        f'<script type="module">\n{script}\n'
        'startReference(JSON.parse(document.getElementById("schema-index").textContent), "./");\n'
        '</script>',
    )
    (OFFLINE_OUTPUT / "index.html").write_text(page, encoding="utf-8")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--extract-from", type=Path, metavar="DIRECTORY",
                      help="refresh checked-in schemas and provenance from local Ecma ZIP files")
    mode.add_argument("--offline", action="store_true",
                      help="build the standalone HTML and SQLite download instead of web assets")
    args = cli.parse_args()
    if args.extract_from:
        releases, packages = extract(args.extract_from)
        write_sources(ROOT, releases, {name: {"files": members} for name, members in packages.items()})
        return

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    releases = manifest["releases"]
    profiles = {}
    for profile, source in manifest["profiles"].items():
        members = source["files"]
        for record in members.values():
            path = ROOT / record["path"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
                raise ValueError(f"SHA-256 mismatch: {path}")
        schema = SchemaSet(profile, members)
        profiles[profile] = data = schema.build()
        data["compile_failures"] = compile_schemas(schema)
        official = sum("part" in record for record in members.values())
        print(f"{profile}: {len(members)} schemas, {len(data['elements'])} element declarations, "
              f"{len(data['types'])} types, {len(data['attributes'])} attribute declarations, "
              f"{len(data['edges'])} explicit direct edges; {official} official XSDs; "
              f"{len(data['compile_failures'])} schema entries with compiler diagnostics")
    result = {"releases": releases, "profiles": profiles}
    if args.offline:
        write_offline(result)
    else:
        write_reference_files(WEB_OUTPUT, result)
        (WEB_OUTPUT / "index.json").write_text(encode(result), encoding="utf-8")


if __name__ == "__main__":
    main()
