"""Kubernetes-family support for ``thothctl scan iac``."""

from .detection import K8S_TYPES, KubernetesProject, detect_kubernetes_types, discover

__all__ = ["K8S_TYPES", "KubernetesProject", "detect_kubernetes_types", "discover"]
