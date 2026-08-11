#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
钉钉群文件上传模块（某企业数据群）

支持两种模式（环境变量 DINGTALK_MODE 切换，默认 oapi）：
- oapi  : 经典企业内部应用 API  gettoken -> media/upload -> chat/send
- robot : 新版机器人 API          v1.0 oauth2 -> robot/messageFiles/upload -> robot/groupMessages/send

输入可以是本地文件路径，也可以是 http(s) 文件链接（先下载到临时文件再上传）。

配置（环境变量，脚本内不落盘）：
    DINGTALK_APP_KEY          企业内部应用 AppKey
    DINGTALK_APP_SECRET       企业内部应用 AppSecret
    DINGTALK_CONVERSATION_ID  「某企业数据群」的 chatid 或 openConversationId
    DINGTALK_MODE             oapi（默认）或 robot
    DINGTALK_ROBOT_CODE       robot 模式必填
    DINGTALK_GROUPS           可选，群名 -> 会话ID 的 JSON 映射
    DINGTALK_DEFAULT_GROUP    默认群名，默认「某企业数据群」
    TEABLE_DIR                工作区根目录（用于解析相对路径，默认 D:\\TeableDB）

命令行:
    python dingtalk.py <文件路径或URL> [群名]
"""
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

OAPI_BASE = "https://oapi.dingtalk.com"
OPEN_BASE = "https://api.dingtalk.com"

_token_cache = {"token": None, "expires_at": 0.0}


def _env(name, default=None):
    value = os.environ.get(name)
    return value if value else default


def _groups_map():
    raw = _env("DINGTALK_GROUPS", "{}")
    try:
        mapping = json.loads(raw)
        return mapping if isinstance(mapping, dict) else {}
    except Exception:
        return {}


def _resolve_conversation(group):
    """按群名找会话ID；未配置映射时回退到 DINGTALK_CONVERSATION_ID。"""
    if group:
        mapping = _groups_map()
        if group in mapping:
            return str(mapping[group])
    return _env("DINGTALK_CONVERSATION_ID")


def _http_json(url, method="GET", body=None, headers=None, timeout=60):
    req = urllib.request.Request(url, method=method)
    data = None
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            req.add_header("Content-Type", "application/json; charset=utf-8")
        else:
            data = body
    try:
        with urllib.request.urlopen(req, data=data, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"钉钉 HTTP {e.code}: {raw}")
    return json.loads(raw) if raw.strip() else {}


def _oapi_token():
    now = time.time()
    cached = _token_cache["token"]
    if cached and _token_cache["expires_at"] > now + 60:
        return cached
    app_key = _env("DINGTALK_APP_KEY")
    app_secret = _env("DINGTALK_APP_SECRET")
    if not app_key or not app_secret:
        raise RuntimeError("缺少环境变量 DINGTALK_APP_KEY / DINGTALK_APP_SECRET（钉钉企业内部应用凭证）")
    url = (
        f"{OAPI_BASE}/gettoken?appkey={urllib.parse.quote(app_key)}"
        f"&appsecret={urllib.parse.quote(app_secret)}"
    )
    data = _http_json(url)
    if data.get("errcode"):
        raise RuntimeError(f"钉钉 gettoken 失败: errcode={data.get('errcode')} errmsg={data.get('errmsg')}")
    token = data.get("access_token")
    if not token:
        raise RuntimeError(f"钉钉 gettoken 未返回 access_token: {data}")
    _token_cache["token"] = token
    _token_cache["expires_at"] = now + 7200
    return token


def _robot_token():
    now = time.time()
    cached = _token_cache["token"]
    if cached and _token_cache["expires_at"] > now + 60:
        return cached
    app_key = _env("DINGTALK_APP_KEY")
    app_secret = _env("DINGTALK_APP_SECRET")
    if not app_key or not app_secret:
        raise RuntimeError("缺少环境变量 DINGTALK_APP_KEY / DINGTALK_APP_SECRET（钉钉企业内部应用凭证）")
    data = _http_json(
        f"{OPEN_BASE}/v1.0/oauth2/accessToken",
        method="POST",
        body={"appKey": app_key, "appSecret": app_secret},
    )
    token = data.get("accessToken")
    if not token:
        raise RuntimeError(f"钉钉 oauth2 accessToken 获取失败: {data}")
    _token_cache["token"] = token
    _token_cache["expires_at"] = now + 7200
    return token


def _multipart_body(fields, file_field, file_path, filename):
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8")
        )
    parts.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
            f'filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'
        ).encode("utf-8")
    )
    with open(file_path, "rb") as f:
        parts.append(f.read())
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _resolve_file(file_ref):
    """输入可以是 URL 或本地路径，返回 (绝对路径, 原始文件名)。"""
    ref = str(file_ref).strip()
    if re.match(r"^https?://", ref, re.I):
        with urllib.request.urlopen(ref, timeout=120) as resp:
            data = resp.read()
        parsed = urllib.parse.urlparse(ref)
        name = urllib.parse.unquote(Path(parsed.path).name) or "download"
        suffix = Path(name).suffix or ".xlsx"
        fd, tmp = tempfile.mkstemp(prefix="dingtalk-", suffix=suffix)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return tmp, name
    p = Path(ref).expanduser()
    if not p.is_file():
        base = Path(_env("TEABLE_DIR", r"D:\TeableDB"))
        cand = base / p
        if cand.is_file():
            p = cand
        else:
            raise FileNotFoundError(f"文件不存在: {ref}")
    return str(p.resolve()), p.name


def _oapi_upload(token, path, filename):
    url = f"{OAPI_BASE}/media/upload?access_token={urllib.parse.quote(token)}&type=file"
    body, ctype = _multipart_body({}, "media", path, filename)
    req = urllib.request.Request(url, method="POST", data=body, headers={"Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"钉钉 media/upload HTTP {e.code}: {raw}")
    data = json.loads(raw) if raw.strip() else {}
    if data.get("errcode"):
        raise RuntimeError(
            f"钉钉 media/upload 失败: errcode={data.get('errcode')} errmsg={data.get('errmsg')}"
        )
    media_id = data.get("media_id")
    if not media_id:
        raise RuntimeError(f"钉钉 media/upload 未返回 media_id: {data}")
    return media_id


def _oapi_send(token, chatid, media_id):
    data = _http_json(
        f"{OAPI_BASE}/chat/send?access_token={urllib.parse.quote(token)}",
        method="POST",
        body={"chatid": chatid, "msgtype": "file", "file": {"media_id": media_id}},
    )
    if data.get("errcode"):
        raise RuntimeError(f"钉钉 chat/send 失败: errcode={data.get('errcode')} errmsg={data.get('errmsg')}")
    return data


def _robot_upload(token, robot_code, path, filename):
    url = f"{OPEN_BASE}/v1.0/robot/messageFiles/upload"
    body, ctype = _multipart_body({"robotCode": robot_code}, "file", path, filename)
    req = urllib.request.Request(
        url,
        method="POST",
        data=body,
        headers={"x-acs-dingtalk-access-token": token, "Content-Type": ctype},
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"钉钉 robot/messageFiles/upload HTTP {e.code}: {raw}")
    data = json.loads(raw) if raw.strip() else {}
    media_id = data.get("mediaId")
    if not media_id:
        raise RuntimeError(f"钉钉 robot/messageFiles/upload 未返回 mediaId: {data}")
    return media_id


def _robot_send(token, robot_code, open_conv, media_id, filename):
    file_type = Path(filename).suffix.lstrip(".").lower() or "xlsx"
    msg_param = json.dumps(
        {"fileName": filename, "fileType": file_type, "mediaId": media_id},
        ensure_ascii=False,
    )
    return _http_json(
        f"{OPEN_BASE}/v1.0/robot/groupMessages/send",
        method="POST",
        headers={"x-acs-dingtalk-access-token": token},
        body={
            "robotCode": robot_code,
            "openConversationId": open_conv,
            "msgKey": "sampleFile",
            "msgParam": msg_param,
        },
    )


def upload_file_to_group(file_ref, group=None):
    """上传文件到钉钉群，返回结构化结果。"""
    mode = _env("DINGTALK_MODE", "oapi").strip().lower()
    path, filename = _resolve_file(file_ref)
    conversation = _resolve_conversation(group or _env("DINGTALK_DEFAULT_GROUP", "某企业数据群"))
    if not conversation:
        raise RuntimeError("缺少环境变量 DINGTALK_CONVERSATION_ID（「某企业数据群」的会话ID）")

    if mode == "robot":
        robot_code = _env("DINGTALK_ROBOT_CODE")
        if not robot_code:
            raise RuntimeError("robot 模式缺少环境变量 DINGTALK_ROBOT_CODE")
        token = _robot_token()
        media_id = _robot_upload(token, robot_code, path, filename)
        send_result = _robot_send(token, robot_code, conversation, media_id, filename)
        return {
            "ok": True,
            "mode": mode,
            "conversation": conversation,
            "file": filename,
            "media_id": media_id,
            "send": send_result,
        }

    if mode != "oapi":
        raise RuntimeError(f"未知 DINGTALK_MODE: {mode}（支持 oapi / robot）")
    token = _oapi_token()
    media_id = _oapi_upload(token, path, filename)
    send_result = _oapi_send(token, conversation, media_id)
    return {
        "ok": True,
        "mode": mode,
        "conversation": conversation,
        "file": filename,
        "media_id": media_id,
        "send": send_result,
    }


def main():
    if len(sys.argv) < 2:
        print("用法: python dingtalk.py <文件路径或URL> [群名]")
        return 1
    group = sys.argv[2] if len(sys.argv) > 2 else None
    result = upload_file_to_group(sys.argv[1], group)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
