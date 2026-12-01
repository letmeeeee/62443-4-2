"""Italy V0.16 register definitions selected by [SYSTEM] projectType."""

import json
import re
from functools import lru_cache
from pathlib import Path


CATALOG = Path(__file__).with_name("italy_point_catalog.json")
BIT_CATALOG = Path(__file__).with_name("italy_bit_catalog.json")


def project_type(ini_data):
    value = str(ini_data.get("SYSTEM", {}).get("projectType", "")).strip()
    if value not in {"1", "2"}:
        raise ValueError("[SYSTEM] projectType must be 1 (10MW) or 2 (5.5MW)")
    return int(value)


@lru_cache(maxsize=1)
def catalog():
    with CATALOG.open(encoding="utf-8") as stream:
        return json.load(stream)


@lru_cache(maxsize=1)
def bit_catalog():
    with BIT_CATALOG.open(encoding="utf-8") as stream:
        return json.load(stream)


def rows(project, sheet, register="input"):
    variant = {1: "10MW", 2: "5.5MW"}.get(project)
    if variant is None:
        raise ValueError("Unsupported projectType")
    return [point for point in catalog()
            if point["sheet"].startswith(sheet)
            and point["register"] == register
            and point["variant"] in (variant, "both")
            and not (project == 2 and "Reserved(for 5.5MW" in point["en"])]


def parameter(point):
    """Convert a workbook row to the existing getParams/getData schema."""
    english = re.sub(r"[^A-Za-z0-9]+", " ", point["en"]).strip()
    if english.lower().startswith(("reserved", "reserve", "pcs reserved", "n pcs reserved")):
        return None
    name = "".join(word[:1].upper() + word[1:] for word in english.split())
    value_type = point["type"].strip().lower()
    value_type = {"u16": "uint16", "s16": "int16", "u32": "uint32",
                  "s32": "int32"}.get(value_type, value_type)
    # These eight named single-register rows have an empty type cell in V0.16.
    # Their address expressions occupy one register; expose them as uint16.
    if not value_type and point["address"] in {
            17204, 17205, 17206, 17207, 27050, 27051, 27116, 27117}:
        value_type = "uint16"
    if value_type not in {"uint16", "int16", "uint32", "int32", "float"}:
        return None  # reserved ranges and rows without a concrete data type
    scale = point["scale"].strip().strip('"')
    match = re.match(r"^(\d+(?:\.\d+)?)", scale)
    precision = match.group(1) if match else "1"
    unit = scale[match.end():].strip() if match else scale
    prefix = ("pcs" if point["sheet"].startswith("PCS") else
              "bms" if point["sheet"].startswith("Battery") else
              "mv" if point["sheet"].startswith("MV") else "system")
    return {"name": f"{prefix}.{name}", "address": point["address"],
            "offset": 2 if value_type in {"uint32", "int32", "float"} else 1,
            "precision": precision, "unit": unit, "valueType": value_type,
            "bitMapping": ""}


def parameters(project, sheet, register="input"):
    result = []
    names = set()
    for point in rows(project, sheet, register):
        if sheet == "PCS System" and point["variant"] == "both":
            continue
        param = parameter(point)
        if param is None:
            continue
        if param["name"] in names:
            param["name"] += f"At{point['address']}"
        names.add(param["name"])
        result.append(param)
    return result


def config_modules(project, data_type):
    """Expose concrete holding points through the existing config schema."""
    if data_type == "systemctl-power":
        source = parameters(project, "System", "holding")
    elif data_type in {"runParaSetting-pcsSetting", "runParaSetting-ParaCalibration"}:
        source = parameters(project, "PCS System", "holding")
    elif data_type == "runParaSetting-pcsGroup":
        source = [item for point in rows(project, "PCS System", "holding")
                  if point["variant"] == "both"
                  if (item := parameter(point)) is not None]
    elif data_type == "italy-mv-holding":
        source = parameters(project, "MV System", "holding")
    else:
        return None
    entries = []
    for item in source:
        if item["offset"] != 1:
            continue
        low, high = holding_limits(project, item["address"])
        entries.append({**item, "minValue": str(low), "maxValue": str(high),
                        "sort": "1"})
    return [{"moduleName": data_type, "params": {"buttom": [], "text": entries}}]


def holding_limits(project, address):
    for sheet in ("System", "PCS System", "MV System"):
        for point in rows(project, sheet, "holding"):
            if point["address"] != address:
                continue
            limit = re.search(r"Limitation\s*:\s*(-?\d+)\s*[~～-]\s*(-?\d+)",
                              point.get("description_en", ""), re.I)
            if limit:
                return int(limit.group(1)), int(limit.group(2))
            item = parameter(point)
            if item and item["valueType"] == "int16":
                return -32768, 32767
            return 0, 65535
    raise ValueError(f"Unknown holding register {address}")


def holding_address(project, base_address, instance=1):
    """Resolve an approved workbook address for one device instance."""
    for point in (rows(project, "System", "holding")
                  + rows(project, "PCS System", "holding")
                  + rows(project, "MV System", "holding")):
        if point["address"] != base_address or parameter(point) is None:
            continue
        expression = point["expression"].splitlines()[0]
        if "n" not in expression:
            return base_address
        step = 600 if "600" in expression else 300 if "300" in expression else None
        if step is None:
            raise ValueError(f"Unsupported holding address expression: {expression}")
        return base_address + step * (instance - 1)
    raise ValueError(f"Address {base_address} is absent from Italy holding register table")


def data_parameters(project, data_type):
    if data_type in {"device-pcs-master", "device-pcs-slave", "systemView-pcs"}:
        return (parameters(project, "PCS System")
                if project == 1 or data_type != "device-pcs-slave" else [])
    if data_type in {"device-bms-info", "systemView-bms"}:
        return parameters(project, "Battery System")
    if data_type in {"italy-system", "homeView-diagram", "homeView-information",
                     "homeView-reserver", "systemView-status"}:
        return parameters(project, "System")
    if data_type in {"italy-pcs-group", "device-pcs-group"}:
        return [item for point in rows(project, "PCS System")
                if point["variant"] == "both"
                if (item := parameter(point)) is not None]
    ranges = {"electra-transformer": (5, 15), "electra-meter": (15, 39),
              "electra-hvip": (39, 48), "electra-ups": (48, 79),
              "electra-mc": (79, 249)}
    if data_type in ranges:
        low, high = ranges[data_type]
        return [item for point in rows(project, "MV System")
                if low <= point["row"] < high
                if (item := parameter(point)) is not None]
    return None


def _word_key(value):
    value = value.split("（")[0].split("(")[0].lower()
    value = value.replace("flarm", "fault").replace("state", "status")
    value = re.sub(r"module\s*[12](?:/2)?", "module", value)
    return re.sub(r"[^a-z0-9]", "", value)


def alarm_points(project):
    """Return every PCS fault/warning word with source-defined bit names."""
    result = []
    words = [item for item in bit_catalog() if item["sheet"].startswith("PCS")]
    for point in rows(project, "PCS System"):
        if point["variant"] == "both" or not re.search(r"fault|warning|alarm", point["en"], re.I):
            continue
        if not re.search(r"word\s*\d+", point["en"], re.I):
            continue
        key = _word_key(point["en"])
        candidates = [item for item in words if key == _word_key(item["word"])]
        if not candidates:
            candidates = [item for item in words if key in _word_key(item["word"])]
        bits = {}
        for candidate in candidates:
            label = candidate["labels"][0] if candidate["labels"] else {}
            bits[candidate["bit"]] = {"en": label.get("en"), "zh": label.get("zh")}
        result.append({"address": point["address"], "expression": point["expression"],
                       "name": point["en"], "type": "warning" if "warning" in key else "fault",
                       "bits": bits})
    return result


def bms_alarm_points(project):
    words = [item for item in bit_catalog() if item["sheet"].startswith("BMS")]
    result = []
    for point in rows(project, "Battery System"):
        if point["address"] not in {38039, 38073}:
            continue
        key = _word_key(point["en"])
        bits = {}
        for candidate in words:
            if key not in _word_key(candidate["word"]):
                continue
            label = candidate["labels"][0] if candidate["labels"] else {}
            bits[candidate["bit"]] = {"en": label.get("en"), "zh": label.get("zh")}
        result.append({"address": point["address"], "name": point["en"],
                       "type": "fault" if point["address"] == 38039 else "status",
                       "bits": bits})
    return result


def mv_alarm_points(project):
    words = [item for item in bit_catalog() if item["sheet"].startswith("MV")]
    result = []
    for point in rows(project, "MV System"):
        if point["address"] not in {27129, 27130, 27131, 27132, 27133}:
            continue
        bits = {}
        key = _word_key(point["en"])
        for candidate in words:
            if key != _word_key(candidate["word"]):
                continue
            label = candidate["labels"][0] if candidate["labels"] else {}
            bits[candidate["bit"]] = {"en": label.get("en"), "zh": label.get("zh")}
        result.append({"address": point["address"], "name": point["en"],
                       "type": "fault", "bits": bits})
    return result


def mv_fault_addresses(project):
    """MV alarm words and individual trip/alarm/fault signals in the workbook."""
    addresses = {item["address"] for item in mv_alarm_points(project)}
    for point in rows(project, "MV System"):
        address = point["address"]
        if not (27600 <= address <= 27717):
            continue
        if parameter(point) is None:
            continue
        name = point["en"].lower()
        if any(term in name for term in ("trip", "alarm", "fault")):
            addresses.add(address)
        elif address in {27600, 27602, 27604}:
            addresses.add(address)
    return sorted(addresses)


def fault_bit_map(project):
    result = {}
    for point in alarm_points(project) + bms_alarm_points(project) + mv_alarm_points(project):
        result[point["address"]] = {
            bit: label["en"] or f"{point['name']} bit{bit}"
            for bit, label in point["bits"].items()
        }
    return result


def firmware_version_layout(project):
    components = ("Controller", "SDSP", "SFPGA", "CDSP", "J1DSP",
                  "J1FPGA", "J2DSP", "J2FPGA")
    result = {}
    for component in components:
        prefix = component + " Version Word"
        addresses = [point["address"] for point in rows(project, "PCS System")
                     if point["variant"] != "both" and point["en"].startswith(prefix)]
        if not addresses:
            raise ValueError(f"Missing {component} firmware version points")
        result[component.lower()] = sorted(addresses)
    return result
