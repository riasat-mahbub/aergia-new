"""Shared CV text flattening for every scanner branch — old and new."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

_NON_TEXT_KEYS = frozenset({"id", "url", "href", "enabled", "style", "layout", "type", "policy"})


@dataclass(frozen=True, slots=True)
class CVTextField:
    section_id: str | None
    section_type: str
    entry_id: str | None
    field_path: str
    field_key: str
    text: str


def _value(obj: object, key: str, default: object = None) -> object:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _text_parts(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [part for item in value for part in _text_parts(item)]
    if isinstance(value, Mapping):
        text = value.get("text")
        if isinstance(text, str):
            return [text]
        return [
            part
            for key, item in value.items()
            if str(key).casefold() not in _NON_TEXT_KEYS
            for part in _text_parts(item)
        ]
    return []


def _field_content(field: object) -> str:
    blocks = _value(field, "blocks")
    if isinstance(blocks, Sequence) and not isinstance(blocks, (str, bytes, bytearray)) and blocks:
        parts = [part for block in blocks for part in _text_parts(_value(block, "items", []))]
    else:
        parts = _text_parts(_value(field, "runs", []))
    return " ".join(part.strip() for part in parts if part.strip())


def flatten_cv_text(cv: object) -> list[CVTextField]:
    """Flatten visible AST text while preserving field and entry provenance."""

    if hasattr(cv, "model_dump"):
        cv = cv.model_dump(mode="python")  # type: ignore[union-attr]
    sections = _value(cv, "sections", [])
    if not isinstance(sections, Sequence) or isinstance(sections, (str, bytes, bytearray)):
        return []
    fields: list[CVTextField] = []
    for section_index, section in enumerate(sections):
        if _value(section, "enabled", True) is False:
            continue
        section_id_raw = _value(section, "id")
        section_id = str(section_id_raw) if section_id_raw is not None else None
        section_type = str(_value(section, "type", "other"))
        section_fields = _value(section, "fields", [])
        found_ast_content = False
        if isinstance(section_fields, Sequence) and not isinstance(section_fields, (str, bytes, bytearray)):
            for field_index, field in enumerate(section_fields):
                text = _field_content(field)
                if not text:
                    continue
                found_ast_content = True
                key = str(_value(field, "key", f"field_{field_index}"))
                fields.append(
                    CVTextField(
                        section_id=section_id,
                        section_type=section_type,
                        entry_id=None,
                        field_path=f"sections[{section_index}].fields[{key}]",
                        field_key=key,
                        text=text,
                    )
                )
        entries = _value(section, "entries", [])
        if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes, bytearray)):
            entries = []
        for entry_index, entry in enumerate(entries):
            entry_id_raw = _value(entry, "id")
            entry_id = str(entry_id_raw) if entry_id_raw is not None else f"entry-{entry_index}"
            entry_fields = _value(entry, "fields", [])
            if not isinstance(entry_fields, Sequence) or isinstance(entry_fields, (str, bytes, bytearray)):
                continue
            for field_index, field in enumerate(entry_fields):
                text = _field_content(field)
                if not text:
                    continue
                found_ast_content = True
                key = str(_value(field, "key", f"field_{field_index}"))
                fields.append(
                    CVTextField(
                        section_id=section_id,
                        section_type=section_type,
                        entry_id=entry_id,
                        field_path=f"sections[{section_index}].entries[{entry_index}].fields[{key}]",
                        field_key=key,
                        text=text,
                    )
                )

        # Persisted/editor wire sections store profile values in a mapping and
        # entry-based values in a list under `data`; flatten both that shape
        # and the renderer Document AST above.
        if found_ast_content:
            continue
        data = _value(section, "data")
        if isinstance(data, Mapping):
            for key, value in data.items():
                values = list(value) if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)) else [value]
                for value_index, item in enumerate(values):
                    text = " ".join(part.strip() for part in _text_parts(item) if part.strip())
                    if text:
                        suffix = f"[{value_index}]" if len(values) > 1 else ""
                        fields.append(
                            CVTextField(
                                section_id=section_id,
                                section_type=section_type,
                                entry_id=None,
                                field_path=f"sections[{section_index}].data[{key}]{suffix}",
                                field_key=str(key),
                                text=text,
                            )
                        )
        elif isinstance(data, Sequence) and not isinstance(data, (str, bytes, bytearray)):
            for entry_index, entry in enumerate(data):
                if not isinstance(entry, Mapping):
                    continue
                entry_id_raw = entry.get("id")
                entry_id = str(entry_id_raw) if entry_id_raw is not None else f"entry-{entry_index}"
                for key, value in entry.items():
                    if str(key).casefold() in _NON_TEXT_KEYS:
                        continue
                    values = list(value) if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)) else [value]
                    for value_index, item in enumerate(values):
                        text = " ".join(part.strip() for part in _text_parts(item) if part.strip())
                        if text:
                            suffix = f"[{value_index}]" if len(values) > 1 else ""
                            fields.append(
                                CVTextField(
                                    section_id=section_id,
                                    section_type=section_type,
                                    entry_id=entry_id,
                                    field_path=f"sections[{section_index}].data[{entry_index}][{key}]{suffix}",
                                    field_key=str(key),
                                    text=text,
                                )
                            )
    return fields
