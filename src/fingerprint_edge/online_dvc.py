"""DVC/MinIO path planning for online mode."""

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class DvcRemoteConfig:
    remote_name: str = "minio"
    endpoint_url: str = "http://minio:9000"
    bucket: str = "fingerprint-dvc"
    access_key_env: str = "MINIO_ROOT_USER"
    secret_key_env: str = "MINIO_ROOT_PASSWORD"

    def dvc_commands(self) -> List[str]:
        url = "s3://{}".format(self.bucket)
        return [
            "dvc remote add -d {} {}".format(self.remote_name, url),
            "dvc remote modify {} endpointurl {}".format(self.remote_name, self.endpoint_url),
            "dvc remote modify {} access_key_id ${}".format(self.remote_name, self.access_key_env),
            "dvc remote modify {} secret_access_key ${}".format(self.remote_name, self.secret_key_env),
        ]


@dataclass
class DvcLayout:
    raw_root: str = "data/raw"
    enhanced_root: str = "data/enhanced"
    models_root: str = "models"
    galleries_root: str = "gallery/full"
    calibration_root: str = "data/calibration"

    def sample_path(self, subject_id: str, finger_id: str, sample_id: str, suffix: str = "pgm") -> str:
        return "{}/{}/{}/{}.{}".format(self.raw_root, subject_id, finger_id, sample_id, suffix.lstrip("."))

    def model_path(self, family: str, version: str) -> str:
        return "{}/{}/{}".format(self.models_root, family, version)

    def full_gallery_path(self, version: str) -> str:
        return "{}/{}".format(self.galleries_root, version)

    def manifest(self) -> Dict[str, str]:
        return {
            "raw_root": self.raw_root,
            "enhanced_root": self.enhanced_root,
            "models_root": self.models_root,
            "galleries_root": self.galleries_root,
            "calibration_root": self.calibration_root,
        }


@dataclass
class GallerySyncPlan:
    model_id: str
    gallery_version: str
    dvc_paths: List[str] = field(default_factory=list)
    full_gallery: bool = True

    def pull_commands(self) -> List[str]:
        return ["dvc pull {}".format(path) for path in self.dvc_paths]
