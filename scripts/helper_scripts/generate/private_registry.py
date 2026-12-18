###############################################################################
#
# Licensed Materials - Property of IBM
#
# (C) Copyright IBM Corp. 2026. All Rights Reserved.
#
# US Government Users Restricted Rights - Use, duplication or
# disclosure restricted by GSA ADP Schedule Contract with IBM Corp.
#
###############################################################################
"""
Private registry (airgap) settings shared by deploy_operator.py and prerequisites.py.

load_images.py copies images to a private registry in one of two layouts:

* keep path (default): ``<registry>/cp/cas/genaiconnector`` - the source path without the
  registry host is kept.
* flatten (``PRIVATE_REGISTRY_FLATTEN_PATH = true``): ``<registry>/genaiconnector`` - only the
  last segment of the source path is used.

deploy_operator.py resolves the airgap settings once (interactive answers or the silent config)
and saves them per namespace in ``airgapDetails/<namespace>/airgap_configuration.toml``:
IMAGE_SOURCE ("private_registry", "mirror" or "connected"), plus PRIVATE_REGISTRY_URL and
FLATTEN_PATH for the airgapped choices.  The same resolved values drive the operator Helm values,
so the operators and the generated CR always agree on the layout.

``load_registry_config`` turns the saved file into a ``RegistryConfig`` for prerequisites.py.  It
returns None unless IMAGE_SOURCE is "private_registry", so mirror and connected deployments (or a
missing file) keep the default image locations.

For the mirror option, ``write_idms`` generates an ImageDigestMirrorSet from imageDetails.toml
(written by load_images.py).  A mirror maps each source image to the same path in the mirror
registry, so it only works with the image path kept.
"""
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import toml
from ruamel.yaml import CommentedMap

PRIVATE_REGISTRY_KEY = "PRIVATE_REGISTRY_URL"
FLATTEN_PATH_KEY = "FLATTEN_PATH"
# Airgap choice saved by deploy_operator.py in airgapDetails/<namespace>/airgap_configuration.toml.
# The generated CR is only pointed at the private registry when it is IMAGE_SOURCE_PRIVATE_REGISTRY.
IMAGE_SOURCE_KEY = "IMAGE_SOURCE"
IMAGE_SOURCE_PRIVATE_REGISTRY = "private_registry"
IMAGE_SOURCE_MIRROR = "mirror"
IMAGE_SOURCE_CONNECTED = "connected"
AIRGAP_DETAILS_DIR = "airgapDetails"
AIRGAP_CONFIGURATION_FILE = "airgap_configuration.toml"
# load_images.py writes imageDetails/imageDetails.toml next to the scripts, so every reader uses the
# same location whatever directory the scripts are run from.
IMAGE_DETAILS_DIR = Path(__file__).resolve().parents[2] / "imageDetails"
IMAGE_DETAILS_FILE = IMAGE_DETAILS_DIR / "imageDetails.toml"

# Content Assistant image: path in the registry when the source path is kept.
_CAS_IMAGE_PATH = "cp/cas/genaiconnector"


def normalize_registry(value: Any) -> str:
    """Return ``host[:port][/path]`` without scheme or trailing slash, or '' if unset."""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if not value or value.startswith("<"):
        return ""
    value = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", value)
    return value.rstrip("/")


def _load_image_details(path: Optional[Path] = None) -> Dict:
    path = Path(path) if path else IMAGE_DETAILS_FILE
    try:
        return toml.load(path) if path.exists() else {}
    except Exception:
        return {}


def airgap_configuration_path(namespace: str, base_dir: Optional[Any] = None) -> Path:
    """``<base_dir or cwd>/airgapDetails/<namespace>/airgap_configuration.toml``."""
    return Path(base_dir or Path.cwd()) / AIRGAP_DETAILS_DIR / (namespace or "default") / AIRGAP_CONFIGURATION_FILE


def save_airgap_configuration(namespace: str, image_source: str, registry: str = "",
                              flatten: bool = False, base_dir: Optional[Any] = None) -> Path:
    """
    Save the airgap settings deploy_operator.py resolved for ``namespace``.

    This is the only place the layout (flatten or keep path) and registry for a deployment are
    recorded, so the operator Helm values and the generated CR cannot disagree.  The file is
    overwritten on every run, so it never keeps a stale choice.
    """
    path = airgap_configuration_path(namespace, base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    data: Dict[str, Any] = {IMAGE_SOURCE_KEY: image_source}
    if image_source != IMAGE_SOURCE_CONNECTED:
        data[PRIVATE_REGISTRY_KEY] = normalize_registry(registry)
        data[FLATTEN_PATH_KEY] = bool(flatten)
    with open(path, "w", encoding="utf-8") as f:
        toml.dump(data, f)
    return path


@dataclass(frozen=True)
class RegistryConfig:
    """
    Private registry settings for the generated CR.

    ``flatten`` is True when the registry holds ``<registry>/<leaf-name>`` images and False when
    the source path is kept.
    """
    registry: str
    flatten: bool = False

    def summary(self) -> Tuple[str, str]:
        """(registry, layout) for log messages."""
        return self.registry, "flatten" if self.flatten else "keep path"


def load_registry_config(airgap_file: Any) -> Optional[RegistryConfig]:
    """
    Read the airgap settings deploy_operator.py saved for a namespace (``airgap_file``, see
    ``airgap_configuration_path``).

    Returns None - meaning the generated CR keeps its default image locations - unless the saved
    airgap choice is a private registry and a registry is set.
    """
    try:
        airgap = toml.load(airgap_file) if Path(airgap_file).exists() else {}
    except Exception:
        airgap = {}
    if airgap.get(IMAGE_SOURCE_KEY) != IMAGE_SOURCE_PRIVATE_REGISTRY:
        return None
    registry = normalize_registry(airgap.get(PRIVATE_REGISTRY_KEY))
    if not registry:
        return None
    return RegistryConfig(registry=registry, flatten=airgap.get(FLATTEN_PATH_KEY) is True)


def _set_path(node: CommentedMap, keys: List[str], value: Any) -> None:
    for key in keys[:-1]:
        child = node.get(key)
        if not isinstance(child, dict):
            child = CommentedMap()
            node[key] = child
        node = child
    node[keys[-1]] = value


def apply_cas_registry(spec: CommentedMap, config: Optional[RegistryConfig]) -> None:
    """
    Point the CASCluster CR spec at the private registry.

    ``sc_image_repository`` is always set.  The operator builds ``<sc_image_repository>/<leaf-name>``,
    which is the flattened layout, so nothing more is needed then.  When the source path is kept
    the Content Assistant image lives at ``<registry>/cp/cas/genaiconnector``, so its repository is
    set explicitly.  No tag is written; the operator supplies its own.
    """
    if not config:
        return
    registry = config.registry
    shared = spec.get("shared_configuration")
    if shared is None:
        shared = CommentedMap()
        spec["shared_configuration"] = shared
    shared["sc_image_repository"] = registry
    if config.flatten:
        return  # the operator builds <sc_image_repository>/<leaf-name>, the flattened layout

    _set_path(spec, ["content_assistant_configuration", "image", "repository"],
              f"{registry}/{_CAS_IMAGE_PATH}")


# ---------------------------------------------------------------------------
# ImageDigestMirrorSet (mirror configuration)
# ---------------------------------------------------------------------------

IDMS_NAME = "ibm-cas-idms"
IDMS_FILE_NAME = "ibm-cas-idms.yaml"


def _repository_path(repository: str) -> str:
    """Source repository without its registry host (mirrors load_images.py keep-path naming)."""
    segments = repository.split("/")
    first = segments[0]
    if len(segments) > 1 and ("." in first or ":" in first or first == "localhost"):
        segments = segments[1:]
    return "/".join(segments)


# Production source registry for each top-level path.  imageDetails.toml may hold dev hosts
# (e.g. preprod.icr.io); the IDMS must always redirect the production registries.
_PRODUCTION_HOSTS = {"cp": "cp.icr.io", "cpopen": "icr.io"}


def _production_source(repository: str) -> str:
    """Rewrite the registry host to cp.icr.io (cp/...) or icr.io (cpopen/...); other hosts are kept."""
    path = _repository_path(repository)
    host = _PRODUCTION_HOSTS.get(path.split("/", 1)[0])
    if host:
        return f"{host}/{path}"
    return repository


def _mirror_scope(source: str) -> str:
    """
    Collapse an image source to ``host/<top-level namespace>`` (cp.icr.io/cp, icr.io/cpopen) so one
    IDMS entry covers every image under it.  Sources without a namespace are kept as they are.
    """
    segments = source.split("/")
    return "/".join(segments[:2]) if len(segments) > 2 else source


def build_idms(registry: str, image_details: Optional[Dict] = None) -> Tuple[Dict, List[str]]:
    """
    Build an ImageDigestMirrorSet for the keep-path layout.  The mirror path equals the source path, so
    all images collapse to one entry per top-level namespace (cp.icr.io/cp and icr.io/cpopen) rather
    than one per image.  Returns (idms, tag_only_images) where tag_only_images lists images that have
    no digest (an ImageDigestMirrorSet only applies to images pulled by digest).
    """
    details = _load_image_details() if image_details is None else image_details
    registry = normalize_registry(registry)
    mirrors, tag_only, seen = [], [], set()
    for name, entry in details.items():
        if not isinstance(entry, dict):
            continue
        repository = (entry.get("REPOSITORY") or "").strip()
        if not repository:
            continue
        image_source = _production_source(repository.rstrip("/"))
        if not entry.get("DIGEST"):
            tag_only.append(name)
        source = _mirror_scope(image_source)
        mirror = f"{registry}/{_repository_path(source)}"
        if source in seen or source == mirror:
            continue
        seen.add(source)
        mirrors.append({"source": source, "mirrors": [mirror]})
    mirrors.sort(key=lambda m: m["source"])
    idms = {
        "apiVersion": "config.openshift.io/v1",
        "kind": "ImageDigestMirrorSet",
        "metadata": {"name": IDMS_NAME},
        "spec": {"imageDigestMirrors": mirrors},
    }
    return idms, tag_only


def write_idms(registry: str, namespace: str, image_details: Optional[Dict] = None) -> Tuple[Optional[Path], int, List[str]]:
    """
    Write generatedFiles/<namespace>/ibm-cas-idms.yaml.
    Returns (path, number_of_mirrors, tag_only_images); path is None when there is nothing to mirror.
    """
    from ruamel.yaml import YAML

    idms, tag_only = build_idms(registry, image_details)
    count = len(idms["spec"]["imageDigestMirrors"])
    if not count:
        return None, 0, tag_only
    out_dir = Path.cwd() / "generatedFiles" / namespace
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / IDMS_FILE_NAME
    yaml = YAML()
    yaml.default_flow_style = False
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(idms, f)
    return path, count, tag_only
