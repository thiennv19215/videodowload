import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import boto3
from dotenv import load_dotenv

load_dotenv()

REGION = os.getenv("AWS_REGION", "ap-southeast-1")
INSTANCE_ID = os.getenv("AWS_INSTANCE_ID", "").strip()
SSH_USER = os.getenv("DEPLOY_SSH_USER", "ubuntu").strip() or "ubuntu"
REMOTE_BASE = f"/home/{SSH_USER}/apps/video-downloader"

if not INSTANCE_ID:
    raise RuntimeError("AWS_INSTANCE_ID must be configured")
if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", SSH_USER):
    raise RuntimeError("DEPLOY_SSH_USER is not a safe Linux username")


def run(command: list[str], **kwargs) -> subprocess.CompletedProcess:
    kwargs.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(command, check=True, **kwargs)


def host_key_args() -> list[str]:
    configured = os.getenv("DEPLOY_KNOWN_HOSTS", "").strip()
    known_hosts = Path(configured).expanduser() if configured else Path.home() / ".ssh" / "known_hosts"
    if not known_hosts.is_file():
        raise RuntimeError(
            f"SSH known_hosts không tồn tại: {known_hosts}. "
            "Hãy cấu hình DEPLOY_KNOWN_HOSTS với host key đã xác minh."
        )
    return [
        "-o",
        "UserKnownHostsFile=" + str(known_hosts),
        "-o",
        "StrictHostKeyChecking=yes",
    ]


def ssh_args(private_key: Path, public_ip: str) -> list[str]:
    return [
        "ssh",
        "-n",
        "-i",
        str(private_key),
        *host_key_args(),
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=15",
        f"{SSH_USER}@{public_ip}",
    ]


def scp_args(private_key: Path) -> list[str]:
    return [
        "scp",
        "-i",
        str(private_key),
        *host_key_args(),
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=15",
    ]


def main() -> None:
    dirty = run(
        ["git", "status", "--porcelain"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    if dirty:
        raise RuntimeError("Working tree must be clean before deployment")

    revision = run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not revision or any(character not in "0123456789abcdef" for character in revision):
        raise RuntimeError("Cannot resolve a safe Git revision")

    ec2 = boto3.client("ec2", region_name=REGION)
    response = ec2.describe_instances(InstanceIds=[INSTANCE_ID])
    instance = response["Reservations"][0]["Instances"][0]
    availability_zone = instance["Placement"]["AvailabilityZone"]
    public_ip = instance.get("PublicIpAddress")
    if not public_ip:
        raise RuntimeError("EC2 instance does not have a public IP")

    ssh_key_env = os.getenv("DEPLOY_SSH_KEY", "").strip()
    candidate_keys = [
        Path(ssh_key_env) if ssh_key_env else None,
        Path(r"C:\Users\nguye\Documents\aws\vps1-key.pem"),
        Path.home() / ".ssh" / "vps1-key.pem",
        Path.home() / ".ssh" / "vps1.pem",
        Path.home() / ".ssh" / "id_rsa",
    ]
    private_key_path = next((p for p in candidate_keys if p and p.is_file()), None)
    if not private_key_path:
        raise RuntimeError("No suitable SSH private key found for deployment (~/.ssh/id_rsa or vps1-key.pem)")

    candidate_pubs = [
        private_key_path.with_suffix(".pub"),
        Path(str(private_key_path) + ".pub"),
        Path.home() / ".ssh" / "id_rsa.pub",
    ]
    public_key_path = next((p for p in candidate_pubs if p and p.is_file()), None)

    eic = boto3.client("ec2-instance-connect", region_name=REGION)

    def authorize_ssh() -> None:
        if not public_key_path:
            return
        try:
            eic.send_ssh_public_key(
                InstanceId=INSTANCE_ID,
                InstanceOSUser=SSH_USER,
                SSHPublicKey=public_key_path.read_text(encoding="utf-8").strip(),
                AvailabilityZone=availability_zone,
            )
        except Exception as exc:
            print(f"[*] EC2 Instance Connect notice: {exc}. Continuing with direct key authorization.")

    release_dir = f"{REMOTE_BASE}/releases/{revision}"
    remote_archive = f"/tmp/video-downloader-{revision}.tar.gz"
    print(f"[*] Deploying revision {revision[:12]} to {public_ip}")

    with tempfile.TemporaryDirectory(prefix="gendownload-release-") as temporary_dir:
        archive_path = Path(temporary_dir) / "release.tar.gz"
        run(
            [
                "git",
                "archive",
                "--format=tar.gz",
                f"--output={archive_path}",
                revision,
            ]
        )

        authorize_ssh()
        print("[*] Creating remote release directory...", flush=True)
        run(
            ssh_args(private_key_path, public_ip)
            + [f"mkdir -p {REMOTE_BASE}/shared {REMOTE_BASE}/releases {release_dir}"]
        )

        if os.getenv("DEPLOY_UPLOAD_ENV", "false").lower() in {"true", "1", "yes"}:
            local_env = Path(".env")
            if not local_env.is_file():
                raise RuntimeError("DEPLOY_UPLOAD_ENV is enabled but local .env is missing")
            print("[*] Uploading local .env to remote shared...", flush=True)
            run(
                scp_args(private_key_path)
                + [str(local_env), f"{SSH_USER}@{public_ip}:{REMOTE_BASE}/shared/.env"]
            )

        print("[*] Uploading release archive...", flush=True)
        run(
            scp_args(private_key_path)
            + [str(archive_path), f"{SSH_USER}@{public_ip}:{remote_archive}"]
        )

    remote_setup = f"""
set -eu
release='{release_dir}'
base='{REMOTE_BASE}'
archive='{remote_archive}'
previous=$(readlink -f "$base/current" 2>/dev/null || true)
legacy_dir=$(docker inspect video-downloader-service --format '{{{{ index .Config.Labels "com.docker.compose.project.working_dir" }}}}' 2>/dev/null || true)
legacy_project=$(docker inspect video-downloader-service --format '{{{{ index .Config.Labels "com.docker.compose.project" }}}}' 2>/dev/null || true)
test -f "$base/shared/.env" || {{ echo 'Shared .env is missing' >&2; exit 1; }}
grep -Eq '^CLOUDFLARE_TUNNEL_TOKEN=.+$' "$base/shared/.env" || {{ echo 'CLOUDFLARE_TUNNEL_TOKEN is missing' >&2; exit 1; }}
chmod 600 "$base/shared/.env"
tar -xzf "$archive" -C "$release"
ln -sfn "$base/shared/.env" "$release/.env"
mkdir -p "$base/shared/downloads" "$base/shared/state"
sudo chown 10001:10001 "$base/shared/state"
sudo chmod 700 "$base/shared/state"
ln -sfn "$base/shared/downloads" "$release/downloads"
ln -sfn "$base/shared/state" "$release/state"
cd "$release"
docker compose -p video-downloader down --remove-orphans || true
if test -n "$legacy_dir" && test "$legacy_dir" != "$release" && test -f "$legacy_dir/docker-compose.yml"; then
  (cd "$legacy_dir" && docker compose -p "$legacy_project" down --remove-orphans || true)
fi
if docker compose -p video-downloader up -d --build --remove-orphans; then
  for i in $(seq 1 30); do
    if curl --fail --silent --max-time 3 http://127.0.0.1:8001/health >/dev/null; then
      ln -sfn "$release" "$base/current"
      rm -f "$archive"
      # Clean old releases, keeping the 3 most recent
      (cd "$base/releases" && ls -1dt */ 2>/dev/null | tail -n +4 | xargs -r rm -rf || true)
      # Clean docker build cache keeping max 1GB and remove dangling images
      docker builder prune --keep-storage 1GB -f >/dev/null 2>&1 || true
      docker image prune -f >/dev/null 2>&1 || true
      docker compose -p video-downloader ps
      docker compose -p video-downloader logs --tail=30 cloudflared
      exit 0
    fi
    sleep 2
  done
fi
docker compose -p video-downloader logs --tail=100 video-downloader || true
docker compose -p video-downloader down --remove-orphans || true
if test -n "$previous" && test -f "$previous/docker-compose.yml"; then
  cd "$previous"
  docker compose -p video-downloader up -d --build --remove-orphans || true
elif test -n "$legacy_dir" && test -f "$legacy_dir/docker-compose.yml"; then
  cd "$legacy_dir"
  docker compose -p "$legacy_project" up -d || true
fi
exit 1
"""

    authorize_ssh()
    print("[*] Executing remote deployment script...", flush=True)
    process = subprocess.Popen(
        ssh_args(private_key_path, public_ip) + [remote_setup],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    if process.stdout:
        for line in process.stdout:
            print(line, end="", flush=True)
    process.wait()
    if process.returncode != 0:
        raise RuntimeError(f"Deployment failed with code {process.returncode}")
    print(f"[+] Deployment {revision[:12]} completed", flush=True)


if __name__ == "__main__":
    main()
