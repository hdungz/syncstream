"""Spike S0.03 (SRS mục 9, điểm 1): kênh IVS authorized và token xem ES384.

Kênh chưa phát nên playlist không tồn tại: kỳ vọng token hợp lệ nhận 404 (qua được kiểm tra quyền),
không token / token hết hạn / token ký sai khóa nhận 403.

Chạy:   AWS_PROFILE=hdungz uv run --with "boto3[crt]" --with "pyjwt[crypto]" --with requests python spikes/s0.03/spike.py run
Dọn:    ... spike.py cleanup
Khóa riêng `playback-private.pem` chỉ nằm ở máy (đã gitignore).
"""

import pathlib
import sys
import time

import boto3
import jwt
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

HERE = pathlib.Path(__file__).parent
ivs = boto3.Session(region_name="ap-south-1").client("ivs")


def sign(channel_arn, key_pem, exp_offset):
    now = int(time.time())
    return jwt.encode({"aws:channel-arn": channel_arn, "aws:access-control-allow-origin": "*", "exp": now + exp_offset},
                      key_pem, algorithm="ES384")


def run():
    pub = (HERE / "playback-public.pem").read_text()
    try:
        kp = ivs.import_playback_key_pair(name="ss-spike-playback", publicKeyMaterial=pub, tags={"project": "syncstream"})["keyPair"]["arn"]
    except ivs.exceptions.ConflictException:
        kp = next(k["arn"] for k in ivs.list_playback_key_pairs()["keyPairs"] if k["name"] == "ss-spike-playback")
    ch = ivs.create_channel(name="ss-spike-s003", latencyMode="LOW", type="BASIC", authorized=True,
                            tags={"project": "syncstream", "purpose": "spike-S0.03"})["channel"]
    url = ch["playbackUrl"]
    priv = (HERE / "playback-private.pem").read_bytes()
    other = ec.generate_private_key(ec.SECP384R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    cases = {
        "không token": url,
        "token hợp lệ (10 phút)": f"{url}?token={sign(ch['arn'], priv, 600)}",
        "token hết hạn": f"{url}?token={sign(ch['arn'], priv, -60)}",
        "token ký bằng khóa khác": f"{url}?token={sign(ch['arn'], other, 600)}",
        "token của kênh khác": f"{url}?token={sign(ch['arn'][:-4] + 'XXXX', priv, 600)}",
    }
    print("key pair:", kp, "\nchannel:", ch["arn"])
    for name, u in cases.items():
        r = requests.get(u, timeout=15)
        print(f"  {name:28s} HTTP {r.status_code}  {r.text[:80]!r}")


def cleanup():
    for c in ivs.list_channels(filterByName="ss-spike-s003")["channels"]:
        ivs.delete_channel(arn=c["arn"])
    for k in ivs.list_playback_key_pairs()["keyPairs"]:
        if k["name"] == "ss-spike-playback":
            ivs.delete_playback_key_pair(arn=k["arn"])
    print("đã dọn")


if __name__ == "__main__":
    {"run": run, "cleanup": cleanup}[sys.argv[1]]()
