"""Validate mobile and desktop i18n packs and contract constraints for bb10-volte."""
import json
import re
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check_mobile_packs():
    errors = []
    pack_dir = ROOT / "mobile" / "native" / "assets" / "i18n"
    en_path = pack_dir / "en.json"
    if not en_path.is_file():
        return [f"[mobile] Missing canonical en.json: {en_path}"], 0
    en_strings = (json.loads(en_path.read_text(encoding="utf-8"))).get("strings") or {}
    packs = sorted(pack_dir.glob("*.json"))
    for p in packs:
        data = json.loads(p.read_text(encoding="utf-8"))
        meta = data.get("_meta") or {}
        for req in ("code", "name", "native_name", "direction"):
            if not str(meta.get(req) or "").strip():
                errors.append(f"[mobile:{p.name}] _meta.{req} missing")
        strings = data.get("strings") or {}
        if p.name == "zh.json":
            missing = set(en_strings.keys()) - set(strings.keys())
            extra = set(strings.keys()) - set(en_strings.keys())
            if missing:
                errors.append(f"[mobile:zh.json] missing keys: {sorted(missing)[:10]}")
            if extra:
                errors.append(f"[mobile:zh.json] extra keys: {sorted(extra)[:10]}")
        for k, v in strings.items():
            if not isinstance(v, str) or not v.strip():
                errors.append(f"[mobile:{p.name}] empty string for key {k}")
    return errors, len(packs)


def _format_fields(text):
    formatter = string.Formatter()
    return [
        (field, spec, conversion)
        for _, field, spec, conversion in formatter.parse(text)
        if field is not None
    ]


def check_desktop_packs():
    errors = []
    pack_dir = ROOT / "i18n" / "desktop"
    en_path = pack_dir / "en.json"
    if not en_path.is_file():
        return [f"[desktop] Missing canonical en.json: {en_path}"], 0
    en_strings = (json.loads(en_path.read_text(encoding="utf-8"))).get("strings") or {}
    packs = sorted(pack_dir.glob("*.json"))
    for p in packs:
        data = json.loads(p.read_text(encoding="utf-8"))
        meta = data.get("_meta") or {}
        for req in ("code", "name", "native_name", "direction"):
            if not str(meta.get(req) or "").strip():
                errors.append(f"[desktop:{p.name}] _meta.{req} missing")
        strings = data.get("strings") or {}
        if p.name == "zh.json":
            missing = set(en_strings.keys()) - set(strings.keys())
            extra = set(strings.keys()) - set(en_strings.keys())
            if missing:
                errors.append(f"[desktop:zh.json] missing keys: {sorted(missing)[:10]}")
            if extra:
                errors.append(f"[desktop:zh.json] extra keys: {sorted(extra)[:10]}")
        for k, v in strings.items():
            if not isinstance(v, str) or not v.strip():
                errors.append(f"[desktop:{p.name}] empty string for key {k[:40]}")
                continue
            if k in en_strings:
                try:
                    if _format_fields(v) != _format_fields(en_strings[k]):
                        errors.append(f"[desktop:{p.name}] placeholder mismatch on {k[:40]}")
                except ValueError:
                    errors.append(f"[desktop:{p.name}] invalid format string on {k[:40]}")
    return errors, len(packs)


def check_cpp_qt4():
    errors = []
    for src in (ROOT / "mobile" / "native" / "src").glob("*"):
        if src.is_file() and src.suffix in (".h", ".cpp"):
            text = src.read_text(encoding="utf-8", errors="replace")
            if "QJsonDocument" in text:
                errors.append(f"{src.name} uses QJsonDocument (not available in Qt 4.8)")
    return errors


def main():
    errors = []
    e_mob, c_mob = check_mobile_packs()
    e_desk, c_desk = check_desktop_packs()
    errors.extend(e_mob)
    errors.extend(e_desk)
    errors.extend(check_cpp_qt4())
    if errors:
        for e in errors:
            print("ERROR:", e, file=sys.stderr)
        return 1
    print(f"OK: q10-unicom-volte i18n validated (mobile={c_mob}, desktop={c_desk})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
