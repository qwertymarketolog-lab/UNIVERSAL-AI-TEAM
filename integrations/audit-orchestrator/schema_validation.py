"""Small, strict validators for audit records (standard library only)."""
from __future__ import annotations

import re
from typing import Any, Mapping


class SchemaValidationError(ValueError):
    pass


SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SEVERITIES = {"CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"}
EVIDENCE_STATUSES = {"VERIFIED", "INFERRED", "UNVERIFIED", "UNKNOWN", "INCONCLUSIVE", "HOLD"}
TASK_STATES = {"PROPOSED", "READY", "RUNNING", "BLOCKED", "REVIEW", "ACCEPTED", "REJECTED", "CANCELLED"}


def _object(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise SchemaValidationError(f"{name} must be an object")
    return value


def _required(obj: Mapping[str, Any], fields: set[str], name: str) -> None:
    missing = fields - obj.keys()
    if missing:
        raise SchemaValidationError(f"{name} missing required fields: {', '.join(sorted(missing))}")


def _string(value: Any, name: str, *, nonempty: bool = True) -> None:
    if not isinstance(value, str) or (nonempty and not value.strip()):
        raise SchemaValidationError(f"{name} must be a non-empty string")


def _sha(value: Any, name: str) -> None:
    _string(value, name)
    if not SHA_RE.fullmatch(value):
        raise SchemaValidationError(f"{name} must be a full 40-character lowercase commit SHA")


def validate_audit_report(value: Any) -> dict[str, Any]:
    obj = _object(value, "audit report")
    required = {"schema_version", "run_id", "auditor", "repository", "commit_sha",
                "independent_first_pass", "findings"}
    _required(obj, required, "audit report")
    if obj["schema_version"] != "1.0":
        raise SchemaValidationError("unsupported audit report schema_version")
    if obj["auditor"] not in {"claude", "sol"}:
        raise SchemaValidationError("auditor must be claude or sol")
    if obj["independent_first_pass"] is not True:
        raise SchemaValidationError("independent_first_pass must be true")
    _string(obj["run_id"], "run_id")
    _string(obj["repository"], "repository")
    _sha(obj["commit_sha"], "commit_sha")
    if not isinstance(obj["findings"], list):
        raise SchemaValidationError("findings must be an array")
    seen: set[str] = set()
    for index, raw in enumerate(obj["findings"]):
        finding = _object(raw, f"findings[{index}]")
        _required(finding, {"id", "title", "severity", "status", "target",
                            "evidence", "recommendation", "acceptance_criteria"},
                  f"findings[{index}]")
        for field in ("id", "title", "target", "recommendation"):
            _string(finding[field], f"findings[{index}].{field}")
        if finding["id"] in seen:
            raise SchemaValidationError(f"duplicate finding id: {finding['id']}")
        seen.add(finding["id"])
        if finding["severity"] not in SEVERITIES:
            raise SchemaValidationError(f"invalid severity in findings[{index}]")
        if finding["status"] not in EVIDENCE_STATUSES:
            raise SchemaValidationError(f"invalid evidence status in findings[{index}]")
        for field in ("evidence", "acceptance_criteria"):
            if not isinstance(finding[field], list) or not all(isinstance(x, str) for x in finding[field]):
                raise SchemaValidationError(f"findings[{index}].{field} must be an array of strings")
        if not finding["acceptance_criteria"]:
            raise SchemaValidationError(f"findings[{index}].acceptance_criteria cannot be empty")
    return dict(obj)


def validate_implementation_task(value: Any) -> dict[str, Any]:
    obj = _object(value, "implementation task")
    required = {"task_id", "status", "repository", "base_commit_sha", "branch",
                "approved_by_owner", "approved_finding_ids", "allowed_paths",
                "forbidden_paths", "allowed_models", "paid_inference",
                "automatic_paid_fallback", "acceptance_criteria"}
    _required(obj, required, "implementation task")
    _string(obj["task_id"], "task_id")
    _string(obj["repository"], "repository")
    _string(obj["branch"], "branch")
    _sha(obj["base_commit_sha"], "base_commit_sha")
    if obj["status"] not in TASK_STATES:
        raise SchemaValidationError("invalid implementation task status")
    if not isinstance(obj["approved_by_owner"], bool):
        raise SchemaValidationError("approved_by_owner must be a boolean")
    if obj["status"] in {"READY", "RUNNING", "REVIEW", "ACCEPTED"} and obj["approved_by_owner"] is not True:
        raise SchemaValidationError(f"status {obj['status']} requires explicit owner approval")
    if obj["approved_by_owner"]:
        _string(obj.get("approval_reference"), "approval_reference")
    if obj["paid_inference"] is not False or obj["automatic_paid_fallback"] is not False:
        raise SchemaValidationError("paid inference and automatic paid fallback are disabled")
    for field in ("approved_finding_ids", "allowed_paths", "forbidden_paths",
                  "allowed_models", "acceptance_criteria"):
        if not isinstance(obj[field], list) or not all(isinstance(x, str) for x in obj[field]):
            raise SchemaValidationError(f"{field} must be an array of strings")
    return dict(obj)


def validate_record_for_path(path: str, value: Any) -> dict[str, Any]:
    if path.startswith("audit/reports/"):
        return validate_audit_report(value)
    if path.startswith("audit/tasks/"):
        return validate_implementation_task(value)
    raise SchemaValidationError("only audit/reports/* and audit/tasks/* JSON records are writable")
