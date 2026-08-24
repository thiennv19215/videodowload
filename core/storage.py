import os
import mimetypes
import logging
from typing import Optional, Dict, Any
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger("video_downloader.storage")


class R2Storage:
    def __init__(self):
        self.account_id = os.getenv("R2_ACCOUNT_ID", "").strip()
        self.access_key_id = os.getenv("R2_ACCESS_KEY_ID", "").strip()
        self.secret_access_key = os.getenv("R2_SECRET_ACCESS_KEY", "").strip()
        self.bucket_name = os.getenv("R2_BUCKET_NAME", "").strip()
        self.public_domain = os.getenv("R2_PUBLIC_DOMAIN", "").strip().rstrip("/")
        self.enabled = os.getenv("ENABLE_R2_STORAGE", "false").lower() in ("true", "1", "yes")
        self.auto_delete_local = os.getenv("R2_AUTO_DELETE_LOCAL", "true").lower() in ("true", "1", "yes")

        self._s3_client = None

    def is_configured(self) -> bool:
        """Kiểm tra xem đã điền đủ thông tin kết nối Cloudflare R2 chưa."""
        return bool(
            self.account_id and 
            self.access_key_id and 
            self.secret_access_key and 
            self.bucket_name
        )

    def is_enabled(self) -> bool:
        """Kiểm tra R2 đã cấu hình và được kích hoạt."""
        return self.is_configured() and self.enabled

    def get_client(self):
        """Khởi tạo S3 Client tương thích Cloudflare R2."""
        if self._s3_client is not None:
            return self._s3_client

        if not self.is_configured():
            return None

        endpoint_url = f"https://{self.account_id}.r2.cloudflarestorage.com"
        
        self._s3_client = boto3.client(
            service_name="s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=self.access_key_id,
            aws_secret_access_key=self.secret_access_key,
            region_name="auto",
            config=Config(
                s3={"addressing_style": "path"},
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"}
            )
        )
        return self._s3_client

    def upload_file(
        self,
        local_file_path: str,
        object_name: Optional[str] = None,
        prefix: str = "videos",
        auto_delete: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """
        Upload 1 file local lên Cloudflare R2.
        
        :param local_file_path: Đường dẫn file trên ổ cứng local
        :param object_name: Tên file trên R2 (mặc định lấy tên file gốc)
        :param prefix: Thư mục tiền tố trên R2 (ví dụ: 'videos', 'downloads/tiktok')
        :param auto_delete: Xóa file local sau khi upload thành công hay không (None = theo env)
        """
        if not os.path.exists(local_file_path):
            return {
                "success": False,
                "error": f"File không tồn tại: {local_file_path}",
                "r2_url": None,
            }

        client = self.get_client()
        if not client:
            return {
                "success": False,
                "error": "Cloudflare R2 chưa được cấu hình (thiếu credentials trong .env)",
                "r2_url": None,
            }

        filename = os.path.basename(local_file_path)
        if not object_name:
            object_name = f"{prefix}/{filename}" if prefix else filename

        # Xác định mime type để xem trực tiếp trên browser được
        content_type, _ = mimetypes.guess_type(local_file_path)
        if not content_type:
            content_type = "video/mp4" if local_file_path.endswith(".mp4") else "application/octet-stream"

        extra_args = {"ContentType": content_type}

        try:
            logger.info(f"[*] Đang tải lên R2: {local_file_path} -> {self.bucket_name}/{object_name}")
            client.upload_file(
                Filename=local_file_path,
                Bucket=self.bucket_name,
                Key=object_name,
                ExtraArgs=extra_args,
            )

            # Tạo URL công khai
            if self.public_domain:
                if not self.public_domain.startswith("http"):
                    r2_url = f"https://{self.public_domain}/{object_name}"
                else:
                    r2_url = f"{self.public_domain}/{object_name}"
            else:
                # Nếu chưa gắn custom domain hoặc pub-xxx.r2.dev, tạo presigned URL có hạn 24h
                r2_url = client.generate_presigned_url(
                    ClientMethod="get_object",
                    Params={"Bucket": self.bucket_name, "Key": object_name},
                    ExpiresIn=86400,
                )

            # Tự động xóa file local để giải phóng ổ cứng VPS nếu được bật
            should_delete = self.auto_delete_local if auto_delete is None else auto_delete
            local_deleted = False
            if should_delete:
                try:
                    os.remove(local_file_path)
                    local_deleted = True
                    logger.info(f"[+] Đã xóa file local giải phóng ổ cứng: {local_file_path}")
                except Exception as e:
                    logger.warning(f"[-] Không thể xóa file local {local_file_path}: {e}")

            return {
                "success": True,
                "bucket": self.bucket_name,
                "key": object_name,
                "r2_url": r2_url,
                "local_deleted": local_deleted,
                "content_type": content_type,
            }

        except ClientError as e:
            logger.error(f"[-] Lỗi upload R2: {e}")
            return {
                "success": False,
                "error": str(e),
                "r2_url": None,
            }
        except Exception as e:
            logger.error(f"[-] Lỗi không xác định khi upload R2: {e}")
            return {
                "success": False,
                "error": str(e),
                "r2_url": None,
            }


# Instance singleton dùng trong toàn bộ dự án
default_storage = R2Storage()
