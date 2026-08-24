import os
import time
from typing import Dict, Any, Optional
import requests

_last_rotation_time: float = 0.0
_COOLDOWN_SECONDS: float = 60.0


def is_ip_blocking_error(error: Any) -> bool:
    """Nhận diện các lỗi liên quan đến việc bị TikTok/FB chặn IP (403, 429, Cloudflare)"""
    err_str = str(error or "").lower()
    blocking_keywords = [
        "403", "forbidden",
        "429", "too many requests",
        "rate limit", "captcha",
        "cloudflare", "just a moment",
        "access denied", "blocked",
        "ip ban", "banned",
    ]
    return any(kw in err_str for kw in blocking_keywords)


def get_current_public_ip(timeout: int = 5) -> Dict[str, Any]:
    """Lấy địa chỉ Public IP hiện tại của VPS thông qua các dịch vụ tra cứu uy tín."""
    check_services = [
        ("https://api.ipify.org?format=json", lambda r: r.json().get("ip")),
        ("https://ifconfig.me/ip", lambda r: r.text.strip()),
        ("https://icanhazip.com", lambda r: r.text.strip()),
    ]
    for url, parser in check_services:
        try:
            resp = requests.get(url, timeout=timeout)
            if resp.status_code == 200:
                ip = parser(resp)
                if ip:
                    return {"success": True, "ip": ip, "source": url}
        except Exception:
            continue
    return {"success": False, "ip": "unknown", "error": "Không thể lấy Public IP"}


def rotate_vps_elastic_ip(force: bool = False) -> Dict[str, Any]:
    """
    Tự động xoay Elastic IP của EC2 Instance trên AWS khi bị chặn.
    Hỗ trợ tự động dò tìm AllocationId hiện tại của Instance nếu không cấu hình trước.
    
    Yêu cầu cấu hình (biến môi trường hoặc AWS IAM Role gắn vào EC2):
    - AWS_REGION (Mặc định: ap-southeast-1)
    - AWS_INSTANCE_ID
    - AWS_ACCESS_KEY_ID (Tùy chọn nếu dùng EC2 IAM Role)
    - AWS_SECRET_ACCESS_KEY (Tùy chọn nếu dùng EC2 IAM Role)
    """
    global _last_rotation_time
    now = time.time()
    if not force and (now - _last_rotation_time < _COOLDOWN_SECONDS):
        remaining = int(_COOLDOWN_SECONDS - (now - _last_rotation_time))
        return {
            "success": False,
            "message": f"Đang trong thời gian chờ giãn cách ({remaining}s)",
            "recently_rotated": True,
            "cooldown_remaining": remaining,
        }

    instance_id = os.getenv("AWS_INSTANCE_ID")
    region = os.getenv("AWS_REGION", "ap-southeast-1")
    alloc_id = os.getenv("AWS_ALLOCATION_ID")

    # Kiểm tra xem có cấu hình URL webhook xoay proxy bên thứ 3 không
    proxy_rotation_url = os.getenv("PROXY_ROTATION_URL")
    if proxy_rotation_url:
        try:
            resp = requests.get(proxy_rotation_url, timeout=10)
            _last_rotation_time = now
            current_ip_info = get_current_public_ip()
            return {
                "success": True,
                "type": "proxy_webhook",
                "response": resp.text[:200],
                "current_ip": current_ip_info.get("ip"),
            }
        except Exception as exc:
            return {"success": False, "type": "proxy_webhook", "error": str(exc)}

    if not instance_id:
        return {
            "success": False,
            "message": "Chưa cấu hình AWS_INSTANCE_ID trong biến môi trường để xoay Elastic IP.",
        }

    try:
        import boto3
        # boto3 tự động đọc credentials từ ENV hoặc IAM Role của EC2
        ec2 = boto3.client("ec2", region_name=region)

        # 1. Tự động tìm Allocation ID và Association ID hiện tại của Instance
        old_alloc_id = alloc_id
        old_association_id = None
        old_public_ip = None

        try:
            addresses = ec2.describe_addresses(
                Filters=[{"Name": "instance-id", "Values": [instance_id]}]
            ).get("Addresses", [])

            if addresses:
                current_addr = addresses[0]
                old_alloc_id = current_addr.get("AllocationId")
                old_association_id = current_addr.get("AssociationId")
                old_public_ip = current_addr.get("PublicIp")
        except Exception as e:
            print(f"[IP_ROTATOR] Cảnh báo khi tra cứu IP hiện tại: {e}")

        # 2. Cấp phát Elastic IP mới
        alloc_response = ec2.allocate_address(Domain="vpc")
        new_alloc_id = alloc_response["AllocationId"]
        new_public_ip = alloc_response.get("PublicIp", "")

        # 3. Gán IP mới vào Instance (AllowReassociation=True để đè IP cũ an toàn)
        ec2.associate_address(
            InstanceId=instance_id,
            AllocationId=new_alloc_id,
            AllowReassociation=True,
        )

        # 4. Giải phóng IP cũ để tránh phát sinh chi phí AWS
        if old_alloc_id and old_alloc_id != new_alloc_id:
            try:
                # Đợi 2 giây cho việc chuyển mạch IP ổn định
                time.sleep(2)
                ec2.release_address(AllocationId=old_alloc_id)
            except Exception as e:
                print(f"[IP_ROTATOR] Không thể release IP cũ {old_alloc_id}: {e}")

        _last_rotation_time = now
        return {
            "success": True,
            "old_ip": old_public_ip,
            "new_ip": new_public_ip,
            "new_allocation_id": new_alloc_id,
            "rotation_applied": True,
            "timestamp": now,
        }
    except ImportError:
        return {"success": False, "message": "Chưa cài đặt thư viện boto3 (pip install boto3)"}
    except Exception as exc:
        return {"success": False, "message": f"Lỗi xoay IP: {exc}"}

