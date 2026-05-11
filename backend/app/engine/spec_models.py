from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ArtifactIndexSpec(BaseModel):
    kind: str
    path: str


class ArtifactSpec(BaseModel):
    kind: str | None = None
    scope: Literal["sample", "cohort", "run"] | None = None
    path: str | None = None
    path_prefix: str | None = None
    glob: str | None = None
    index: ArtifactIndexSpec | None = None
    alias_of: str | None = None
    virtual: bool | None = None
    satisfied_by_any_of: list[str] | None = None
    expected_files: list[str] | None = None
    produced_by: str | None = None
    consumed_by: list[str] | None = None
    notes: str | None = None
    optional: bool | None = None

    model_config = {"extra": "allow"}


class ModuleSpec(BaseModel):
    scope: Literal["sample", "cohort"] | None = None
    description: str | None = None
    enabled_by_default: bool | None = None
    forced_when: list[dict[str, str]] | None = None
    requires_modules: list[str] | None = None
    requires_modules_any_of: list[str] | None = None
    requires_artifacts: list[str] | None = None
    optional_requires_artifacts: list[str] | None = None
    requires_artifacts_any_of: list[str] | None = None
    produces_artifacts: list[str] | None = None
    input_aggregation_strategy: str | None = None
    eligibility: dict[str, Any] | None = None
    params: dict[str, Any] | None = None

    model_config = {"extra": "allow"}


class ModulesSpec(BaseModel):
    schema_version: int
    contract_version: str
    run_root_relative: bool | None = None
    module_keys_order: list[str]
    modules: dict[str, ModuleSpec]


class ArtifactsSpec(BaseModel):
    schema_version: int
    contract_version: str
    artifacts: dict[str, ArtifactSpec] = Field(default_factory=dict)
    external_inputs: dict[str, ArtifactSpec] = Field(default_factory=dict)
    virtual_inputs: dict[str, dict[str, Any]] = Field(default_factory=dict)


class SpecBundle(BaseModel):
    modules: ModulesSpec
    artifacts: ArtifactsSpec
