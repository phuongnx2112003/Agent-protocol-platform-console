from __future__ import annotations

from typing import Any

from deepagents.backends import (
    CompositeBackend,
    FilesystemBackend,
    LocalShellBackend,
    StateBackend,
    StoreBackend,
)

from agent_platform.application.agents.components import BackendRegistry
from agent_platform.application.agents.definitions import BackendDefinition, BackendKind


class BackendFactory:
    def __init__(self, *, registry: BackendRegistry, secret_resolver: Any) -> None:
        self._registry = registry
        self._secret_resolver = secret_resolver

    def create(self, definition: BackendDefinition) -> Any:
        if definition.kind == BackendKind.STATE:
            return StateBackend()
        if definition.kind == BackendKind.FILESYSTEM:
            return FilesystemBackend(
                root_dir=definition.root_dir,
                virtual_mode=definition.virtual_mode,
            )
        if definition.kind == BackendKind.LOCAL_SHELL:
            env = dict(definition.env)
            for env_name, secret_name in definition.env_from_secrets.items():
                env[env_name] = self._secret_resolver.resolve(secret_name)
            return LocalShellBackend(root_dir=definition.root_dir, env=env)
        if definition.kind == BackendKind.STORE:
            static_namespace = tuple(definition.namespace)
            context_keys = tuple(definition.namespace_context_keys)

            def namespace(runtime: Any) -> tuple[str, ...]:
                values = list(static_namespace)
                context = getattr(runtime, "context", None)
                for key in context_keys:
                    value = None
                    if isinstance(context, dict):
                        value = context.get(key)
                    elif context is not None:
                        value = getattr(context, key, None)
                    if value is None:
                        raise RuntimeError(
                            f"Store backend namespace context key {key!r} is missing"
                        )
                    values.append(str(value))
                return tuple(values)

            return StoreBackend(namespace=namespace)
        if definition.kind == BackendKind.REGISTRY:
            return self._registry.resolve(definition.registry_name)
        if definition.kind == BackendKind.COMPOSITE:
            if definition.default is None:
                raise RuntimeError("Composite backend requires default")
            return CompositeBackend(
                default=self.create(definition.default),
                routes={path: self.create(item) for path, item in definition.routes.items()},
            )
        raise RuntimeError(f"Unsupported backend kind: {definition.kind}")
