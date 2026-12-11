"""Inspect Git and saved app image layers without printing secret values."""

import json
import subprocess
import sys
import tarfile
from pathlib import Path

from dotenv import dotenv_values

CREDENTIAL_NAMES = ("OPENAI_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "APP_ACCESS_TOKEN")


def scan_stream(contents, fingerprints):
    overlap = max(map(len, fingerprints)) - 1
    tail = b""
    while chunk := contents.read(1 << 20):
        data = tail + chunk
        if any(value in data for value in fingerprints):
            raise RuntimeError("Configured credential matched in inspected content")
        tail = data[-overlap:] if overlap else b""


def scan_git(fingerprints):
    tracked = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    if any(Path(name).name == ".env" for name in tracked):
        raise RuntimeError("A dotenv file is tracked")
    subprocess.run(["git", "check-ignore", "-q", ".env"], check=True)
    objects = subprocess.check_output(["git", "rev-list", "--objects", "--all", "--no-object-names"])
    history = subprocess.check_output(["git", "cat-file", "--batch"], input=objects)
    if any(value in history for value in fingerprints):
        raise RuntimeError("Configured credential matched in Git history")
    print("PASS: .env is ignored and reachable Git history contains none of the configured credential values")


def scan_image(image, fingerprints):
    report = json.loads(subprocess.check_output(["docker", "image", "inspect", image]))
    environment = report[0]["Config"]["Env"]
    if any(item.split("=", 1)[0] in CREDENTIAL_NAMES for item in environment):
        raise RuntimeError("Provider or application credentials are declared in the image environment")
    layer_count = 0
    with subprocess.Popen(["docker", "image", "save", image], stdout=subprocess.PIPE) as saved:
        with tarfile.open(fileobj=saved.stdout, mode="r|*") as outer:
            for member in outer:
                if not member.isfile():
                    continue
                with outer.extractfile(member) as contents:
                    header = contents.peek(512)
                    if (header.startswith((b"\x1f\x8b", b"BZh", b"\xfd7zXZ")) or header[257:262] == b"ustar"):
                        with tarfile.open(fileobj=contents, mode="r|*") as layer:
                            layer_count += 1
                            for artifact in layer:
                                if Path(artifact.name).name == ".env":
                                    raise RuntimeError("A dotenv file exists in a Docker image layer")
                                if artifact.isfile():
                                    with layer.extractfile(artifact) as file:
                                        scan_stream(file, fingerprints)
                    else:
                        if header.startswith(b"\x28\xb5\x2f\xfd"):
                            raise RuntimeError("Unsupported zstd image layer compression")
                        scan_stream(contents, fingerprints)
        if saved.wait() or layer_count == 0:
            raise RuntimeError("The exported image did not provide inspectable layers")
    print(f"PASS: {image}: {layer_count} layers scanned; no dotenv or configured credential values")


def main():
    config = dotenv_values(".env")
    fingerprints = tuple(config[name].encode() for name in CREDENTIAL_NAMES if config.get(name))
    if len(fingerprints) < 3:
        raise RuntimeError("At least the configured provider credentials are needed for the scan")
    production_token = Path(".opspulse/railway-access-token")
    if production_token.is_file():
        token = production_token.read_bytes().strip()
        if token:
            fingerprints += (token,)
    try:
        scan_git(fingerprints)
        for image in sys.argv[1:] or ("opspulse-app:latest", "opspulse-qa:latest"):
            scan_image(image, fingerprints)
    except RuntimeError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
