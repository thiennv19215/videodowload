import boto3
import os
import subprocess
import time
from dotenv import load_dotenv

load_dotenv()

REGION = os.getenv("AWS_REGION", "ap-southeast-1")
INSTANCE_ID = os.getenv("AWS_INSTANCE_ID", "").strip()
USER = "ubuntu"

if not INSTANCE_ID:
    raise RuntimeError("AWS_INSTANCE_ID must be configured in .env or the process environment")

ec2 = boto3.client("ec2", region_name=REGION)
resp = ec2.describe_instances(InstanceIds=[INSTANCE_ID])
inst = resp["Reservations"][0]["Instances"][0]
AZ = inst["Placement"]["AvailabilityZone"]
PUBLIC_IP = inst.get("PublicIpAddress")
if not PUBLIC_IP:
    raise RuntimeError("EC2 instance does not have a public IP")

print(f"[*] Connecting to EC2: {INSTANCE_ID} ({AZ}) @ IP: {PUBLIC_IP}")

ssh_dir = os.path.expanduser("~/.ssh")
pub_key_path = os.path.join(ssh_dir, "id_rsa.pub")
priv_key_path = os.path.join(ssh_dir, "id_rsa")

with open(pub_key_path, "r") as f:
    pub_key = f.read().strip()

# Send public key to EC2
eic = boto3.client("ec2-instance-connect", region_name=REGION)
eic.send_ssh_public_key(
    InstanceId=INSTANCE_ID,
    InstanceOSUser=USER,
    SSHPublicKey=pub_key,
    AvailabilityZone=AZ,
)
print("[+] Sent temporary SSH key to EC2 successfully!")

# 1. Create remote dir
subprocess.run([
    "ssh", "-i", priv_key_path, "-o", "StrictHostKeyChecking=accept-new",
    f"{USER}@{PUBLIC_IP}", "mkdir -p ~/projects/videodowload/core ~/projects/videodowload/platforms ~/projects/videodowload/downloads"
], check=True)

# 2. Upload files via SCP
files_to_copy = [
    "main.py", "requirements.txt", "README.md", "Dockerfile", "docker-compose.yml"
]
if os.getenv("DEPLOY_UPLOAD_ENV", "false").lower() in {"true", "1", "yes"}:
    files_to_copy.insert(0, ".env")
print("[*] Uploading root files...")
for f in files_to_copy:
    if os.path.exists(f):
        subprocess.run([
            "scp", "-i", priv_key_path, "-o", "StrictHostKeyChecking=accept-new",
            f, f"{USER}@{PUBLIC_IP}:~/projects/videodowload/{f}"
        ], check=True)

print("[*] Uploading core and platforms...")
for folder in ["core", "platforms"]:
    for item in os.listdir(folder):
        if item.endswith(".py"):
            local_path = os.path.join(folder, item)
            subprocess.run([
                "scp", "-i", priv_key_path, "-o", "StrictHostKeyChecking=accept-new",
                local_path, f"{USER}@{PUBLIC_IP}:~/projects/videodowload/{folder}/{item}"
            ], check=True)

print("[+] All files uploaded to VPS successfully!")

# 3. Build and restart the Docker Compose release on VPS
remote_setup = """
set -e
cd ~/projects/videodowload
test -f .env || { echo "Remote .env is missing" >&2; exit 1; }
docker compose up -d --build --remove-orphans
for i in $(seq 1 30); do
  if curl --fail --silent --max-time 3 http://127.0.0.1:8001/health >/dev/null; then
    docker compose ps
    exit 0
  fi
  sleep 2
done
docker compose logs --tail=100 video-downloader
exit 1
"""

print("[*] Setting up dependencies & restarting service...")
# Re-send EIC key just in case
eic.send_ssh_public_key(
    InstanceId=INSTANCE_ID,
    InstanceOSUser=USER,
    SSHPublicKey=pub_key,
    AvailabilityZone=AZ,
)

res = subprocess.run([
    "ssh", "-i", priv_key_path, "-o", "StrictHostKeyChecking=accept-new",
    f"{USER}@{PUBLIC_IP}", remote_setup
], capture_output=True, text=True)

print("STDOUT:\n", res.stdout)
if res.stderr:
    print("STDERR:\n", res.stderr)

if res.returncode == 0:
    print("\n[🎉] VPS DEPLOYMENT FINISHED 100%!")
else:
    print(f"\n[-] Error with code {res.returncode}")
