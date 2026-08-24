import os
import time
from typing import Dict, Any

_last_rotation_time: float = 0.0
_COOLDOWN_SECONDS: float = 120.0


def is_ip_blocking_error(error: Any) -> bool:
    """Nhận diện các lỗi liên quan đến việc bị TikTok/FB chặn IP (403, 429, Cloudflare)"""
    err_str = str(error or "").lower()
    blocking_keywords = [
        "403", "forbidden",
        "429", "too many requests",
        "rate limit", "captcha",
        "cloudflare", "just a moment",
        "access denied", "blocked",
    ]
    return any(kw in err_str for kw in blocking_keywords)


def rotate_vps_elastic_ip() -> Dict[str, Any]:
    """
    Tự động xoay Elastic IP của EC2 Instance trên AWS khi bị chặn.
    Yêu cầu biến môi trường:
    - AWS_ACCESS_KEY_ID
    - AWS_SECRET_ACCESS_KEY
    - AWS_REGION
    - AWS_INSTANCE_ID
    - AWS_ALLOCATION_ID
    """
    global _last_rotation_time
    now = time.time()
    if now - _last_rotation_time < _COOLDOWN_SECONDS:
        return {
            "success": False,
            "message": f"Đang trong thời gian chờ giãn cách ({int(_COOLDOWN_SECONDS - (now - _last_rotation_time))}s)",
            "recently_rotated": True,
        }

    instance_id = os.getenv("AWS_INSTANCE_ID")
    alloc_id = os.getenv("AWS_ALLOCATION_ID")
    region = os.getenv("AWS_REGION", "ap-southeast-1")

    if not instance_id or not alloc_id:
        return {
            "success": False,
            "message": "Chưa cấu hình AWS_INSTANCE_ID hoặc AWS_ALLOCATION_ID để xoay IP.",
        }

    try:
        import boto3
        ec2 = boto3.client("ec2", region_name=region)

        # 1. Cấp phát Elastic IP mới
        alloc_response = ec2.allocate_address(Domain="vpc")
        new_alloc_id = alloc_response["AllocationId"]
        new_public_ip = alloc_response.get("PublicIp", "")

        # 2. Gán IP mới vào Instance
        ec2.associate_address(InstanceId=instance_id, AllocationId=new_alloc_id)

        # 3. Giải phóng IP cũ
        try:
            ec2.release_address(AllocationId=alloc_id)
        except Exception:
            pass

        _last_rotation_time = now
        return {
            "success": True,
            "new_ip": new_public_ip,
            "new_allocation_id": new_alloc_id,
            "rotation_applied": True,
        }
    except ImportError:
        return {"success": False, "message": "Chưa cài đặt thư viện boto3 (pip install boto3)"}
    except Exception as exc:
        return {"success": False, "message": f"Lỗi xoay IP: {exc}"}
