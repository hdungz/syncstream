"""EXTRACT_AUDIO với bản ghi nhiều mức (kênh ADVANCED_HD) và một mức (BASIC).

Chạy:  uv run --python 3.12 --with pytest --with boto3 pytest -q -p no:cacheprovider pipeline/ffmpeg
Cần ffmpeg trên máy (tạo HLS giả); S3 giả đọc từ thư mục tạm.
"""

import os
import pathlib
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
# Credential giả: extract.py tạo client S3 lúc import; test thay client bằng S3 giả, không gọi AWS thật.
os.environ.pop("AWS_PROFILE", None)
os.environ.update(AWS_DEFAULT_REGION="ap-south-1", AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test",
                  AWS_CONFIG_FILE=os.devnull, AWS_SHARED_CREDENTIALS_FILE=os.devnull)
import extract

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")

IVS_MASTER = """#EXTM3U
#EXT-X-SESSION-DATA:DATA-ID="net.live-video.content.id",VALUE="x"
#EXT-X-MEDIA:TYPE=VIDEO,GROUP-ID="720p30",NAME="720p",AUTOSELECT=YES,DEFAULT=YES
#EXT-X-STREAM-INF:BANDWIDTH=2140000,CODECS="avc1.4D401F,mp4a.40.2",RESOLUTION=1280x720,VIDEO="720p30"
720p30/playlist.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=900000,CODECS="avc1.4D401E,mp4a.40.2",RESOLUTION=852x480,VIDEO="480p30"
480p30/playlist.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=300000,CODECS="avc1.42C00C,mp4a.40.2",RESOLUTION=284x160,VIDEO="160p30"
160p30/playlist.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=90000,CODECS="mp4a.40.2",VIDEO="audio_only"
audio_only/playlist.m3u8
"""


def test_pick_audio_variant_prefers_lightest_rendition_with_audio():
    assert extract.pick_audio_variant(IVS_MASTER) == "audio_only/playlist.m3u8"
    no_audio_only = "\n".join(IVS_MASTER.splitlines()[:-2])  # bỏ mức chỉ âm thanh (hai dòng cuối)
    assert extract.pick_audio_variant(no_audio_only) == "160p30/playlist.m3u8"
    video_only = '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1,CODECS="avc1.4D401F"\nv/playlist.m3u8\n'
    assert extract.pick_audio_variant(video_only) is None
    assert extract.pick_audio_variant("#EXTM3U\n#EXTINF:6.0,\n0.ts\n") is None


def make_hls(root: pathlib.Path, renditions: dict[str, str], seconds: int = 4) -> None:
    """Tạo media/hls/ có master và các playlist con (mã hóa thật bằng ffmpeg, rất ngắn)."""
    hls = root / "media" / "hls"
    lines = ["#EXTM3U"]
    for name, size in renditions.items():
        out = hls / name
        out.mkdir(parents=True)
        video_in = [] if size == "audio" else ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate=15"]
        video_out = [] if size == "audio" else ["-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset",
                                                "ultrafast", "-g", "30"]
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *video_in,
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", str(seconds),
                        *video_out, "-c:a", "aac",
                        "-f", "hls", "-hls_time", "2", "-hls_playlist_type", "vod",
                        str(out / "playlist.m3u8")], check=True)
        codecs = "mp4a.40.2" if size == "audio" else "avc1.42C00C,mp4a.40.2"
        bandwidth = 90000 if size == "audio" else int(size.split("x")[1]) * 3000
        lines += [f'#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},CODECS="{codecs}"', f"{name}/playlist.m3u8"]
    (hls / "master.m3u8").write_text("\n".join(lines) + "\n")


class DirS3:
    """S3 giả: key là đường dẫn tương đối trong `root`; ghi lại key đã tải để kiểm chỉ tải một mức."""

    def __init__(self, root: pathlib.Path):
        self.root, self.downloaded, self.uploaded = root, [], {}

    def download_file(self, bucket, key, filename):
        self.downloaded.append(key)
        shutil.copy(self.root / key, filename)

    def upload_file(self, filename, bucket, key, ExtraArgs=None):
        self.uploaded[key] = pathlib.Path(filename).read_bytes()

    def get_paginator(self, name):
        def paginate(Bucket, Prefix):
            keys = sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file())
            yield {"Contents": [{"Key": k} for k in keys if k.startswith(Prefix)]}
        return SimpleNamespace(paginate=paginate)


@pytest.fixture
def s3(tmp_path, monkeypatch):
    fake = DirS3(tmp_path / "bucket")
    monkeypatch.setattr(extract, "s3", fake)
    monkeypatch.setenv("RECORDINGS_BUCKET", "b")
    monkeypatch.setenv("SESSION_ID", "s1")
    monkeypatch.setenv("WORK_DIR", str(tmp_path))
    return fake


def test_multi_rendition_recording_downloads_only_the_audio_rendition(s3):
    make_hls(s3.root / "ivs/rec1", {"720p30": "1280x720", "160p30": "284x160", "audio_only": "audio"})
    os.environ["RECORDING_PREFIXES"] = '["ivs/rec1/"]'
    try:
        assert extract.main() == 0
    finally:
        del os.environ["RECORDING_PREFIXES"]
    assert "derived/s1/audio.m4a" in s3.uploaded
    downloaded = [k for k in s3.downloaded if k.endswith(".ts")]
    assert downloaded and all("/audio_only/" in k for k in downloaded)


def test_single_rendition_basic_recording_still_works(s3):
    make_hls(s3.root / "ivs/rec1", {"720p30": "1280x720"})
    make_hls(s3.root / "ivs/rec2", {"720p30": "1280x720"})
    os.environ["RECORDING_PREFIXES"] = '["ivs/rec1/", "ivs/rec2/"]'
    try:
        assert extract.main() == 0
    finally:
        del os.environ["RECORDING_PREFIXES"]
    audio = s3.root.parent / "out.m4a"
    audio.write_bytes(s3.uploaded["derived/s1/audio.m4a"])
    assert extract.probe_duration(audio) == pytest.approx(8, abs=0.5)  # hai mảnh 4 giây nối lại
