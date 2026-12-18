from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from typing import Self

_OTEL_PREFIX = "OTEL_"
_CODEGUARD_OTEL_PREFIX = "CODEGUARD_OTEL_"


@dataclass(frozen=True)
class CodeguardOtel:
    variables: Mapping[str, str]

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> Self:
        return cls(
            {
                _OTEL_PREFIX + name.removeprefix(_CODEGUARD_OTEL_PREFIX): value
                for name, value in environment.items()
                if name.startswith(_CODEGUARD_OTEL_PREFIX)
            }
        )

    def apply_to(self, environment: MutableMapping[str, str]) -> None:
        if not self.variables:
            return
        for name in [name for name in environment if name.startswith(_OTEL_PREFIX)]:
            del environment[name]
        environment.update(self.variables)
