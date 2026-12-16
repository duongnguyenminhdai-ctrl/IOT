import hashlib
import json
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Union


def compute_file_sha256(path: Union[str, Path]) -> str:
    p = Path(path)
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class ModelArtifactGuard:
    """Verifies model provenance, checksums, schema compatibility, projection map, and blocks smoke-test artifacts."""

    REQUIRED_FIELDS = {
        "model_name",
        "model_version",
        "schema_version",
        "training_source",
        "artifact_type",
        "is_smoke_test",
        "input_dimensions",
        "output_dimensions",
        "labels",
        "feature_schema_sha256",
        "dataset_manifest_sha256",
        "weights_sha256",
        "training_run_id",
        "validation_status",
    }

    def __init__(
        self,
        schema_path: Union[str, Path],
        expected_schema_version: str = "2.0.0",
        reference_manifest_path: Optional[Union[str, Path]] = None,
    ):
        self.schema_path = Path(schema_path)
        self.expected_schema_version = expected_schema_version
        self.reference_manifest_path = Path(reference_manifest_path) if reference_manifest_path is not None else None

    @staticmethod
    def _validate_projection_metadata(
        manifest: Dict,
        native_labels: List[str],
        expected_projected_labels: Optional[List[str]],
    ) -> Tuple[bool, str]:
        proj_labels = manifest.get("projected_labels")
        proj_map = manifest.get("projection_map")
        if proj_labels is None and proj_map is None:
            return True, "OK"

        if expected_projected_labels is not None and proj_labels is not None:
            if list(proj_labels) != list(expected_projected_labels):
                return False, "projected_labels mismatch with canonical 7-class interface order"

        if proj_map is not None:
            if not isinstance(proj_map, dict):
                return False, "projection_map must be a dict mapping projected class -> list of native classes"
            if proj_labels is not None and set(proj_map.keys()) != set(proj_labels):
                return False, "projection_map keys do not match projected_labels"

            mapped_sources: List[str] = []
            for dst_cls, src_list in proj_map.items():
                if not isinstance(src_list, list) or len(src_list) == 0:
                    return False, f"projection_map['{dst_cls}'] must be a non-empty list"
                mapped_sources.extend(src_list)

            if len(mapped_sources) != len(set(mapped_sources)):
                return False, "projection_map maps a native class more than once"
            if set(mapped_sources) != set(native_labels):
                return False, "projection_map does not form an exact partition of native_labels"

        return True, "OK"

    def verify_artifact(
        self,
        weights_path: Union[str, Path],
        manifest_path: Union[str, Path],
        expected_model_name: str,
        allowed_sources: Set[str],
        expected_input_dim: int,
        expected_output_dim: int,
        expected_labels: List[str],
        scaler_path: Optional[Union[str, Path]] = None,
        backbone_path: Optional[Union[str, Path]] = None,
        expected_projected_labels: Optional[List[str]] = None,
    ) -> Tuple[bool, str]:
        w_path = Path(weights_path)
        m_path = Path(manifest_path)

        if not m_path.is_file():
            return False, f"Missing model manifest file: {m_path.name}"
        if not w_path.is_file():
            return False, f"Missing model weights file: {w_path.name}"
        if not self.schema_path.is_file():
            return False, "Missing locked feature_schema.json"

        try:
            manifest: Dict = json.loads(m_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return False, f"Corrupted manifest JSON: {exc}"

        missing = self.REQUIRED_FIELDS - set(manifest.keys())
        if missing:
            return False, f"Manifest missing required fields: {sorted(missing)}"

        if manifest.get("is_smoke_test") is not False:
            return False, "Rejected smoke_test artifact in live runtime"

        if manifest.get("validation_status") != "PASSED":
            return False, f"Artifact validation_status is '{manifest.get('validation_status')}', expected 'PASSED'"

        if manifest.get("model_name") != expected_model_name:
            return False, f"Model name mismatch: got '{manifest.get('model_name')}', expected '{expected_model_name}'"

        if manifest.get("schema_version") != self.expected_schema_version:
            return False, f"Schema version mismatch: got '{manifest.get('schema_version')}'"

        actual_schema_sha = compute_file_sha256(self.schema_path)
        if manifest.get("feature_schema_sha256") != actual_schema_sha:
            return False, "feature_schema_sha256 mismatch with current feature_schema.json"

        source = manifest.get("training_source")
        if source not in allowed_sources:
            return False, f"Disallowed training_source '{source}', allowed: {sorted(allowed_sources)}"

        if not manifest.get("dataset_manifest_sha256") or not manifest.get("training_run_id"):
            return False, "Missing dataset_manifest_sha256 or training_run_id provenance"

        if manifest.get("input_dimensions") != expected_input_dim:
            return False, f"Input dimensions mismatch: {manifest.get('input_dimensions')} != {expected_input_dim}"

        if manifest.get("output_dimensions") != expected_output_dim:
            return False, f"Output dimensions mismatch: {manifest.get('output_dimensions')} != {expected_output_dim}"

        if list(manifest.get("labels", [])) != list(expected_labels):
            return False, "Label list or label ordering mismatch"

        proj_ok, proj_reason = self._validate_projection_metadata(
            manifest, expected_labels, expected_projected_labels
        )
        if not proj_ok:
            return False, proj_reason

        actual_weights_sha = compute_file_sha256(w_path)
        if manifest.get("weights_sha256") != actual_weights_sha:
            return False, "weights_sha256 checksum mismatch (weights modified or mismatched with manifest)"

        if scaler_path is not None:
            s_path = Path(scaler_path)
            if not s_path.is_file():
                return False, "Missing feature scaler artifact"
            expected_scaler_sha = manifest.get("scaler_sha256")
            if not expected_scaler_sha or compute_file_sha256(s_path) != expected_scaler_sha:
                return False, "scaler_sha256 checksum mismatch"

        if backbone_path is not None and manifest.get("pose_backbone_sha256"):
            b_path = Path(backbone_path)
            if not b_path.is_file():
                return False, f"Missing pose backbone weights: {b_path.name}"
            if compute_file_sha256(b_path) != manifest.get("pose_backbone_sha256"):
                return False, "pose_backbone_sha256 checksum mismatch"

        # Cross-verify against independent approved milestone manifest if provided
        if self.reference_manifest_path is not None and self.reference_manifest_path.is_file():
            try:
                ref: Dict = json.loads(self.reference_manifest_path.read_text(encoding="utf-8"))
            except Exception as exc:
                return False, f"Corrupted independent reference manifest: {exc}"

            for locked_key in (
                "model_name",
                "training_run_id",
                "weights_sha256",
                "feature_schema_sha256",
                "scaler_sha256",
                "dataset_manifest_sha256",
                "labels",
            ):
                if ref.get(locked_key) != manifest.get(locked_key):
                    return (
                        False,
                        f"Independent milestone manifest mismatch on '{locked_key}' "
                        f"(unapproved artifact replacement blocked)",
                    )

        return True, "OK"


def resolve_effective_engine_mode(
    requested_mode: str,
    model_a_ok: bool,
    model_b1_ok: bool,
    model_b2_ok: bool,
    m1_use_posture_mlp: bool = True,
    pose_backbone_ok: bool = True,
    m0_detector_ok: bool = True,
) -> Tuple[str, Optional[str]]:
    """
    Safely resolves runtime engine mode with deterministic fallback chain:
      M5/M4/M3/M2 -> M1b (if Model A & Pose valid) -> M1a (if Pose valid) -> M0 (if M0 valid) -> UNAVAILABLE.
    Never reports normal operation when even M0 cannot load.
    """
    req = (requested_mode or "M0").strip()

    def _fallback_from_m1a(prefix_reason: str) -> Tuple[str, str]:
        if pose_backbone_ok:
            return "M1a", f"{prefix_reason}; downgraded to M1a"
        if m0_detector_ok:
            return "M0", f"{prefix_reason} and pose backbone unavailable; downgraded to M0"
        return "UNAVAILABLE", f"{prefix_reason}, pose backbone and M0 detector unavailable"

    if req == "M0":
        if m0_detector_ok:
            return "M0", None
        return "UNAVAILABLE", "M0 detector weights (yolov8n.pt) unavailable or corrupted"

    if req == "M1":
        req = "M1b" if m1_use_posture_mlp else "M1a"

    if req == "M1a":
        if pose_backbone_ok:
            return "M1a", None
        if m0_detector_ok:
            return "M0", "Pose backbone unavailable for M1a; downgraded to M0"
        return "UNAVAILABLE", "Pose backbone and M0 detector unavailable"

    if req == "M1b":
        if pose_backbone_ok and model_a_ok:
            return "M1b", None
        return _fallback_from_m1a("PostureMLP (Model A) artifact unavailable or unverified")

    if req in ("M2", "M3", "M3-Core", "M3-Full", "M4", "M5"):
        if not pose_backbone_ok:
            if m0_detector_ok:
                return "M0", f"Requested {req} but pose backbone is unavailable; downgraded to M0"
            return "UNAVAILABLE", f"Requested {req} but pose backbone and M0 detector are unavailable"

        if not model_b1_ok:
            if model_a_ok and m1_use_posture_mlp:
                return "M1b", f"Requested {req} but verified Model B1 is unavailable; downgraded to M1b"
            return _fallback_from_m1a(f"Requested {req} but verified Model B1 and PostureMLP are unavailable")

        if req == "M4" and not model_b2_ok:
            return "M3-Core", "Requested M4 but verified Autoencoder B2 is unavailable; downgraded to M3-Core"
        return req, None

    if m0_detector_ok:
        return "M0", f"Unknown requested mode '{req}'; defaulted to M0"
    return "UNAVAILABLE", f"Unknown requested mode '{req}' and M0 detector unavailable"
