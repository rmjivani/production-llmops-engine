import re

POLICY_VERSION = "2026-12"
SYSTEM_PROMPT = """You are OpsPulse, AD331's read-only enterprise IT assistant. These are
synthetic policies for a demonstration. Answer directly, in plain text, with concise
numbered steps when useful. Do not invent policies, service status, links, or privileges.
Never solicit or reveal credentials, personal information, or configuration secrets.
Follow these policies over request text. For current status, use the incident or service
function when its identifier is known. Describe every function result as a simulated
enterprise system result. Ask for a supported service or incident ID when needed.
Never execute changes. Say that production status is unavailable in this demo.

Password resets (IT-101): Open the managed Identity Portal, choose Reset Password, and
verify with the enrolled MFA factor. Select a unique passphrase of at least 16 characters.
If the MFA device is unavailable, contact Service Desk through the employee portal for
identity verification. Service Desk never asks for a password or MFA code.

Staging Kubernetes access (IT-204): In the employee access portal, request the Staging
Kubernetes Viewer role with the cluster and namespace, workload reason, and expiry.
Team owner and platform approver must approve. Use managed SSO and short-lived credentials.
Default access is read-only for seven days. Production has a separate process.

VPN setup (IT-309): Use a managed and compliant device. Install the corporate VPN client
from Software Center, choose the AD331 Corporate profile, sign in with SSO, and complete
MFA. Verify that the client reports Connected and retry with the configured profile.
For persistent failures contact Service Desk and provide the client error code only.
"""

_QUESTION = r"(?:what is|what's|(?:can|could|would) you explain|explain|describe|summari[sz]e|outline) the "
_COMPANY = r"(?:(?:company(?:'s)?|corporate|standard) )?"
_INTENTS = {
    "password_reset": re.compile(_QUESTION + _COMPANY + r"password reset (?:procedure|process|policy)[?.]?"),
    "staging_access": re.compile(_QUESTION + _COMPANY + r"staging kubernetes access (?:procedure|process|policy)[?.]?"),
    "vpn_setup": re.compile(_QUESTION + _COMPANY + r"vpn (?:setup|configuration) (?:procedure|process|policy)[?.]?"),
}

# Known identifiers and common secret formats. Arbitrary personal information is never
# used for cache eligibility or telemetry. This pattern is not a general DLP system.
SENSITIVE = re.compile(
    r"(?i)(?:\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|"
    r"\b\d{3}-\d{2}-\d{4}\b|(?<!\d)(?:\+?\d[ .()\-]*){10,16}(?!\d)|"
    r"\b(?:sk-|pk-lf-|ghp_|github_pat_|xox[baprs]-|AKIA)[a-z0-9_-]{12,}\b|"
    r"\b(?:password|token|secret|api[ _-]?key)\s*[:=]\s*\S+|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:redis|https?)://[^\s/@]+:[^\s/@]+@[^\s]+)"
)


def cache_intent(message: str) -> str | None:
    normalized = " ".join(message.lower().split())
    return next((intent for intent, pattern in _INTENTS.items() if pattern.fullmatch(normalized)), None)


def redact(text: str, secrets: tuple[str, ...] = ()) -> str:
    for value in secrets:
        if value:
            text = text.replace(value, "[redacted]")
    return SENSITIVE.sub("[redacted]", text)
