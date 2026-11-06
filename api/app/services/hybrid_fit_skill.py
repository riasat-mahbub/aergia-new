"""Build a deterministic public ZIP for the portable hybrid fit skill."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


@dataclass(frozen=True)
class HybridFitSkillBundle:
    content: bytes
    sha256: str


def _skill_directory() -> Path:
    service_path = Path(__file__).resolve()
    candidates = (
        service_path.parents[3] / "fit-review-skill" / "skills" / "aergia-fit",
        service_path.parents[2] / "fit-review-skill" / "skills" / "aergia-fit",
    )
    for candidate in candidates:
        if (candidate / "SKILL.md").is_file():
            return candidate
    raise RuntimeError("The packaged aergia-fit skill is unavailable")


def _bundle_files(skill_directory: Path) -> list[Path]:
    files = [skill_directory / "SKILL.md"]
    for directory in ("scripts", "references"):
        files.extend(
            path
            for path in (skill_directory / directory).rglob("*")
            if path.is_file() and not path.is_symlink()
        )
    if any(not path.is_file() for path in files):
        raise RuntimeError("The packaged aergia-fit skill is incomplete")
    return sorted(set(files), key=lambda path: path.relative_to(skill_directory).as_posix())


@lru_cache(maxsize=1)
def build_hybrid_fit_skill_bundle() -> HybridFitSkillBundle:
    """Return a stable ZIP containing exactly one installable skill folder."""

    skill_directory = _skill_directory()
    output = io.BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for source in _bundle_files(skill_directory):
            relative = source.relative_to(skill_directory)
            archive_name = (Path("aergia-fit") / relative).as_posix()
            info = ZipInfo(archive_name, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = (0o755 if relative.parts[0] == "scripts" else 0o644) << 16
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, source.read_bytes())
    content = output.getvalue()
    return HybridFitSkillBundle(content=content, sha256=hashlib.sha256(content).hexdigest())


__all__ = ["HybridFitSkillBundle", "build_hybrid_fit_skill_bundle"]
