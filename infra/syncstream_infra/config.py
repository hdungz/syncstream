"""Cấu hình chung cho mọi stack. Đổi ở đây, không rải hằng số trong từng stack."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    account: str = "505464394550"
    region: str = "ap-south-1"
    project: str = "syncstream"
    # Tiền tố tên stack và tài nguyên. Môi trường khác (vd. test cho E1) thì đổi stage.
    stage: str = "dev"

    @property
    def prefix(self) -> str:
        return f"SyncStream-{self.stage}"


CONFIG = Config()
