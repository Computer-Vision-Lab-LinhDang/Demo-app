import csv
import re
from pathlib import Path


class FingerprintPair:
    def __init__(self, subject_id, finger_id, probe_image, gallery_image, source):
        self.subject_id = subject_id
        self.finger_id = finger_id
        self.probe_image = probe_image
        self.gallery_image = gallery_image
        self.source = source

    def as_dict(self):
        return {
            "subject_id": self.subject_id,
            "finger_id": self.finger_id,
            "probe_image": str(self.probe_image),
            "gallery_image": str(self.gallery_image),
            "source": self.source,
        }


def find_pair(
    nist_root,
    manifest=None,
    preferred_subject="00002313",
    preferred_finger="10",
):
    root = Path(nist_root).expanduser().resolve()
    if manifest is not None:
        manifest_pair = _find_manifest_pair(
            root,
            Path(manifest).expanduser().resolve(),
            preferred_subject,
            preferred_finger,
        )
        if manifest_pair:
            return manifest_pair
    return _find_combined_pair(root, preferred_subject, preferred_finger)


def _find_manifest_pair(
    root,
    manifest,
    preferred_subject,
    preferred_finger,
):
    if not manifest.is_file():
        return None
    with manifest.open("r", newline="") as handle:
        rows = list(csv.DictReader(handle))

    rows.sort(
        key=lambda row: (
            row.get("subject") != preferred_subject,
            row.get("fgp") != preferred_finger,
            row.get("subject") or "",
            row.get("fgp") or "",
        )
    )
    for row in rows:
        probe = _map_manifest_path(root, row.get("latent", ""))
        gallery = _map_manifest_path(root, row.get("mate", ""))
        if probe and gallery and probe.is_file() and gallery.is_file():
            return FingerprintPair(
                subject_id=row.get("subject") or "unknown",
                finger_id=row.get("fgp") or "unknown",
                probe_image=probe,
                gallery_image=gallery,
                source=f"manifest:{manifest}",
            )
    return None


def _map_manifest_path(root, raw_path):
    if not raw_path:
        return None
    original = Path(raw_path)
    if original.is_file():
        return original

    filename = original.name
    subject_match = re.search(r"/([0-9]{8})/", raw_path)
    subject = subject_match.group(1) if subject_match else None

    if "nist302g_png" in raw_path and "/baseline/irr/V/1000/" in raw_path:
        return root / "nist_302b" / "images" / "baseline" / "V" / "1000" / "roll" / "png" / filename

    if "nist302e" in raw_path and subject:
        candidates = [
            root / "302e" / "images" / "latent" / "png" / "original" / "masked" / "full_resolution" / subject / filename,
            root / "nist_302e" / "images" / "latent" / "png" / "original" / "masked" / "full_resolution" / subject / filename,
        ]
        for candidate in candidates:
            if candidate.is_file():
                return candidate
    return None


def _find_combined_pair(
    root,
    preferred_subject,
    preferred_finger,
):
    train_dir = root / "combined_nist" / "train"
    if not train_dir.is_dir():
        raise FileNotFoundError(f"Cannot find combined_nist train directory: {train_dir}")

    preferred = train_dir / f"d302_{preferred_subject}_fp{preferred_finger}"
    dirs = [preferred] if preferred.is_dir() else []
    dirs.extend(path for path in sorted(train_dir.glob("d302_*_fp*")) if path != preferred)

    for item_dir in dirs:
        match = re.match(r"d302_([0-9]+)_fp([0-9]+)$", item_dir.name)
        if not match:
            continue
        subject_id, finger_id = match.groups()
        l_images = sorted(item_dir.glob("*_L_500_plain_*.png"))
        p_images = sorted(item_dir.glob("*_P_500_plain_*.png"))
        if l_images and p_images:
            return FingerprintPair(
                subject_id=subject_id,
                finger_id=finger_id,
                probe_image=l_images[0].resolve(),
                gallery_image=p_images[0].resolve(),
                source=f"combined_nist:{item_dir}",
            )
    raise FileNotFoundError(f"No local L/P plain pair found under {train_dir}")
