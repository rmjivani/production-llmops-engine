import json

SERVICES = {
    "vpn": {"state": "degraded", "detail": "Intermittent MFA handshakes in the demo region."},
    "identity": {"state": "operational", "detail": "Synthetic identity checks are passing."},
    "staging Kubernetes": {"state": "operational", "detail": "Synthetic control-plane checks pass."},
    "email": {"state": "operational", "detail": "Synthetic delivery checks are passing."},
}
INCIDENTS = {
    "INC-1042": {"state": "investigating", "severity": "SEV-2", "service": "vpn",
                 "detail": "The simulated network team is reviewing MFA failures."},
    "INC-1038": {"state": "resolved", "severity": "SEV-3", "service": "identity",
                 "detail": "The simulated identity team completed a rollback."},
}

TOOL_FIELDS = {"incident_status": "incident_id", "service_health": "service"}
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {field: {"type": "string", "enum": list(values)}},
                "required": [field],
                "additionalProperties": False,
            },
        },
    }
    for name, field, values, description in (
        ("incident_status", "incident_id", INCIDENTS,
         "Read the status of a known incident in the simulated enterprise incident system."),
        ("service_health", "service", SERVICES,
         "Read the status of a known service in the simulated enterprise health system."),
    )
]


def run_tool(name: str, raw_args: str) -> dict:
    result = {"source": "simulated enterprise system"}
    if name not in TOOL_FIELDS or len(raw_args) > 256:
        return {**result, "error": "unsupported tool request"}
    try:
        arguments = json.loads(raw_args)
    except ValueError:
        return {**result, "error": "invalid tool arguments"}
    field = TOOL_FIELDS[name]
    if (not isinstance(arguments, dict) or set(arguments) != {field}
            or not isinstance(arguments[field], str)):
        return {**result, "error": "invalid tool arguments"}
    fixtures = INCIDENTS if name == "incident_status" else SERVICES
    value = arguments[field]
    if value not in fixtures:
        return {**result, "error": "fixture not found"}
    return {**result, field: value, **fixtures[value]}
