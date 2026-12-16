#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Count the number of directories (folders) in a Huawei Cloud OBS bucket.

Default (``--format count``) prints ONLY the count (a single integer).
``--format md`` additionally renders the same count into a local Markdown
report (``obs_dir_count_<region>_<timestamp>.md`` by default) and prints the
report path — the OBS side stays read-only in both modes.

Primary executor : KooCLI obsutil-backed `hcloud OBS ls <cloud_url> -d`
                   (counts immediate subdirectories at the given level).
Fallback executor: huaweicloudsdkobs Python SDK
                   (supports immediate and recursive directory counting).

Usage:
  python3 count_obs_directories.py --bucket <bucket> [--prefix <prefix>]
      [--recursive] [--region <region>] [--executor cli|sdk|auto]
      [--format count|md] [--output <path.md>]

Examples:
  python3 count_obs_directories.py --bucket my-bucket
  python3 count_obs_directories.py --bucket my-bucket --prefix photos
  python3 count_obs_directories.py --bucket my-bucket --recursive
  python3 count_obs_directories.py --bucket my-bucket --format md
  python3 count_obs_directories.py --bucket my-bucket --format md --output reports/count.md
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime

# Keep the shipped skill directory clean: never emit __pycache__/*.pyc.
sys.dont_write_bytecode = True


DEFAULT_FILENAME_PREFIX = "obs_dir_count"
REPORT_TITLE = "华为云 OBS 目录数量统计报表"
# Fallback marker used when an optional field is empty in the report table.
_FIELD_MISSING = "-"


CONFIG_GUIDANCE = (
    "请先在您的终端完成以下配置后重试：\n"
    "  1) 安装 KooCLI(hcloud) 并配置 obsutil 凭证：\n"
    "     hcloud obs config -i=<YourAK> -k=<YourSK> -e=obs.<Region>.myhuaweicloud.com\n"
    "     示例(cn-north-4)：hcloud obs config -i=<YourAK> -k=<YourSK> -e=obs.cn-north-4.myhuaweicloud.com\n"
    "  2) 或在环境变量中设置 AK/SK：HUAWEI_ACCESS_KEY / HUAWEI_SECRET_KEY\n"
    "     （或 HUAWEICLOUD_SDK_AK / HUAWEICLOUD_SDK_SK）\n"
    "  AK/SK 可在华为云控制台『我的凭证』页面获取。请勿在对话中粘贴 AK/SK。"
)


def _translate_cli_error(raw):
    """把 obsutil / KooCLI 的常见报错文本翻译成清晰的中文提示。

    用途：
        解析 CLI 执行失败时捕获到的原始输出，命中已知错误特征时返回对应的
        中文排查提示，便于用户直接定位问题（桶名 / 凭证 / 权限 / 安装）。

    入参：
        raw：CLI 进程的原始输出或报错文本（stdout/stderr 合并后的字符串），
            可能为空（None 或空串）。

    匹配方式：
        先对 raw 调用 lower() 统一转小写，再做**大小写不敏感的子串匹配**，
        因此上游错误码（如 NoSuchBucket）与大小写变体都能命中。

    返回值：
        命中任一分支 → 返回该分支对应的中文提示字符串；
        全部未命中   → 返回 None，表示无法识别，由调用方按原始错误输出处理。
    """
    lower = (raw or "").lower()
    # 分支 1：桶不存在（NoSuchBucket / bucket does not exist），也可能是 AK/SK 无权访问导致
    if "nosuchbucket" in lower or "bucket does not exist" in lower:
        return (
            "错误：指定的 OBS 桶不存在，或当前 AK/SK 无权访问该桶（NoSuchBucket）。\n"
            "请检查桶名是否正确，以及 IAM 权限是否包含 obs:bucket:ListBucket / obs:object:List。"
        )
    # 分支 2：AK/SK 无效或已过期（InvalidAccessKeyId）
    if "invalidaccesskeyid" in lower:
        return (
            "错误：AK/SK 无效或已过期（InvalidAccessKeyId）。\n"
            "请检查 obsutil 配置中的 AK/SK 是否正确：hcloud obs config -i=<YourAK> -k=<YourSK> -e=obs.<Region>.myhuaweicloud.com"
        )
    # 分支 3：请求签名校验失败（SignatureDoesNotMatch；同时兜住仅含 signature 关键字的变体）
    if "signaturedoesnotmatch" in lower or "signature" in lower:
        return "错误：请求签名校验失败，请核对 AK/SK 与端点配置是否正确。"
    # 分支 4：访问被拒绝（AccessDenied / forbidden / HTTP 403），通常为 IAM 权限不足
    if "accessdenied" in lower or "forbidden" in lower or "403" in lower:
        return (
            "错误：访问被拒绝（AccessDenied）。当前 AK/SK 无权限读取该桶，\n"
            "请检查 IAM 策略是否包含 obs:bucket:ListBucket / obs:object:List。"
        )
    # 分支 5：未配置 obsutil 凭证（提示需设置 AK/SK 与 endpoint，或缺少配置文件）
    if "please set ak, sk and endpoint" in lower or "configure the ak, sk and endpoint" in lower or "configuration file" in lower:
        return "错误：未检测到 obsutil 凭证配置。\n" + CONFIG_GUIDANCE
    # 分支 6：hcloud (KooCLI) 命令不存在，通常为未安装或未加入 PATH
    if "command not found" in lower or "not found: hcloud" in lower or "hcloud: command not found" in lower:
        return (
            "错误：未找到 hcloud (KooCLI) 命令。\n"
            "请先安装 KooCLI，安装说明见 SKILL.md 的 references/cli-installation-guide.md。"
        )
    # 兜底：未命中任何已知错误特征，返回 None 交由调用方展示原始错误
    return None


def _translate_sdk_error(exc):
    """Map common huaweicloudsdkobs exceptions to clear Chinese hints."""
    msg = str(exc)
    lower = msg.lower()
    try:
        code = getattr(exc, "error_code", None) or ""
        lower = (msg + " " + str(code)).lower()
    except Exception:
        pass
    if "nosuchbucket" in lower or "bucket does not exist" in lower:
        return (
            "错误：指定的 OBS 桶不存在，或当前 AK/SK 无权访问该桶（NoSuchBucket）。\n"
            "请检查桶名是否正确，以及 IAM 权限是否包含 obs:bucket:ListBucket / obs:object:List。"
        )
    if "invalidaccesskeyid" in lower:
        return (
            "错误：AK/SK 无效或已过期（InvalidAccessKeyId）。\n"
            "请检查环境变量中的 AK/SK 是否正确（HUAWEI_ACCESS_KEY / HUAWEI_SECRET_KEY）。"
        )
    if "signaturedoesnotmatch" in lower:
        return "错误：请求签名校验失败，请核对 AK/SK 与区域(region)参数是否正确。"
    if "accessdenied" in lower or "forbidden" in lower or "403" in lower:
        return (
            "错误：访问被拒绝（AccessDenied）。当前 AK/SK 无权限读取该桶，\n"
            "请检查 IAM 策略是否包含 obs:bucket:ListBucket / obs:object:List。"
        )
    if "connection" in lower or "timed out" in lower or "timeout" in lower:
        return "错误：网络连接失败或超时，请检查网络与区域(region)参数。"
    return None


def _get_ak_sk():
    """Resolve AK/SK from common Huawei Cloud environment variables."""
    ak = (
        os.environ.get("HUAWEI_ACCESS_KEY")
        or os.environ.get("HUAWEICLOUD_SDK_AK")
        or os.environ.get("HUAWEI_CLOUD_ACCESS_KEY")
        or os.environ.get("HW_ACCESS_KEY")
    )
    sk = (
        os.environ.get("HUAWEI_SECRET_KEY")
        or os.environ.get("HUAWEICLOUD_SDK_SK")
        or os.environ.get("HUAWEI_CLOUD_SECRET_KEY")
        or os.environ.get("HW_SECRET_KEY")
    )
    return ak, sk


def _build_sdk_client(region):
    from huaweicloudsdkobs.v1.obs_client import ObsClient
    from huaweicloudsdkobs.v1.obs_credentials import ObsCredentials
    from huaweicloudsdkobs.v1.region.obs_region import ObsRegion

    ak, sk = _get_ak_sk()
    if not ak or not sk:
        raise RuntimeError(
            "错误：未找到 AK/SK 凭证（HUAWEI_ACCESS_KEY / HUAWEI_SECRET_KEY，"
            "或 HUAWEICLOUD_SDK_AK / HUAWEICLOUD_SDK_SK）。\n" + CONFIG_GUIDANCE
        )
    credentials = ObsCredentials(ak, sk)
    return ObsClient.new_builder().with_credentials(credentials).with_region(ObsRegion.value_of(region)).build()


def _parse_folder_number(text):
    m = re.search(r"Folder number:\s*(\d+)", text)
    return int(m.group(1)) if m else None


def count_cli_immediate(bucket, prefix):
    """Count immediate subdirectories under bucket/prefix via hcloud OBS ls -d."""
    url = "obs://%s" % bucket
    if prefix:
        url += "/" + prefix.strip("/")
    url += "/"
    try:
        proc = subprocess.run(
            ["hcloud", "OBS", "ls", url, "-d"],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except FileNotFoundError:
        raise RuntimeError(
            "错误：未找到 hcloud (KooCLI) 命令。请先安装 KooCLI（见 "
            "references/cli-installation-guide.md），或使用 --executor sdk 走 SDK 路径。"
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("错误：执行 hcloud OBS ls 超时，请检查网络后重试。")
    if proc.returncode != 0:
        raw = (proc.stderr or proc.stdout or "").strip()
        hint = _translate_cli_error(raw)
        raise RuntimeError(hint if hint else raw)
    n = _parse_folder_number(proc.stdout)
    if n is None:
        raise RuntimeError("Could not parse 'Folder number' from hcloud output")
    return n


def count_sdk_immediate(client, bucket, prefix):
    """Count immediate subdirectories via SDK (delimiter='/'), paginated."""
    from huaweicloudsdkobs.v1.model import ListObjectsRequest

    # OBS lists delimiter groups only when the prefix ends with '/', otherwise
    # it may return the folder marker itself instead of its children.
    if prefix and not prefix.endswith("/"):
        prefix = prefix + "/"

    count = 0
    marker = None
    while True:
        req = ListObjectsRequest(
            bucket_name=bucket,
            prefix=prefix or None,
            delimiter="/",
            max_keys=1000,
            marker=marker,
        )
        d = client.list_objects(req).to_dict()
        count += len(d.get("common_prefixes") or [])
        marker = d.get("next_marker")
        if not d.get("is_truncated") or not marker:
            break
    return count


def count_sdk_recursive(client, bucket, prefix):
    """Count all directories (all levels) under bucket/prefix via SDK.

    Walks every object key and records each ancestor prefix ending with '/'.
    Zero-byte folder-marker keys (e.g. "photos/") are directories themselves.
    When a prefix is given, only directories strictly under it are counted
    (the prefix itself is not included).
    """
    from huaweicloudsdkobs.v1.model import ListObjectsRequest

    base = prefix.rstrip("/") + "/" if prefix else ""

    dirs = set()
    marker = None
    while True:
        req = ListObjectsRequest(
            bucket_name=bucket,
            prefix=prefix or None,
            max_keys=1000,
            marker=marker,
        )
        d = client.list_objects(req).to_dict()
        for c in d.get("contents") or []:
            key = c.get("key") or ""
            if base:
                if not key.startswith(base):
                    continue
                rel = key[len(base):]
            else:
                rel = key
            parts = rel.split("/")
            # Ancestor prefixes of each object key; a trailing empty part (folder
            # marker) makes the marker itself a directory.
            for i in range(1, len(parts)):
                dirs.add("/".join(parts[:i]) + "/")
        marker = d.get("next_marker")
        if not d.get("is_truncated") or not marker:
            break
    return len(dirs)


def _check_prerequisites(executor, recursive):
    """Best-effort startup validation so the user gets actionable hints before
    a raw English failure. Never touches stdout."""
    if executor == "sdk":
        return  # _build_sdk_client raises a clear Chinese hint when AK/SK is missing
    # cli / auto: only warn about a missing hcloud binary; obsutil credential
    # problems surface through _translate_cli_error at runtime.
    have_hcloud = False
    try:
        proc = subprocess.run(
            ["bash", "-lc", "command -v hcloud"], capture_output=True, text=True, timeout=10
        )
        have_hcloud = proc.returncode == 0
    except Exception:
        have_hcloud = False
    if not have_hcloud:
        print(
            "提示：未检测到 hcloud (KooCLI)。若需 CLI 方式执行，请先安装；"
            "也可用 --executor sdk 走 SDK 路径。\n"
            "安装说明见 references/cli-installation-guide.md。",
            file=sys.stderr,
        )


class ReportError(Exception):
    """Markdown 报表无法写出（路径不可用 / 写入失败）。"""


def _md_cell(value):
    """把单个单元格渲染成字符串；空值显示为 '-' 并防止破坏表格结构。"""
    if value is None or value == "":
        return _FIELD_MISSING
    return (str(value).replace("|", "\\|")
            .replace("\n", " ").replace("\r", " "))


def count_mode_label(recursive):
    """统计模式标签：recursive / immediate。"""
    return "recursive" if recursive else "immediate"


def render_markdown(bucket, prefix, recursive, count, region, generated_at):
    """把一次目录计数的结果渲染成 Markdown 报表文本。

    入参：
        bucket       桶名
        prefix       统计使用的前缀（空串表示桶根目录）
        recursive    是否递归统计（决定「统计模式」一列）
        count        目录数量（int）
        region       区域
        generated_at 统计时间（已格式化字符串）

    返回：报表正文（str）；表头固定为 项目 / 值，字段顺序固定，便于外部解析。
    """
    mode = count_mode_label(recursive)
    prefix_display = (prefix.strip("/") + "/") if prefix else "/"
    scope = ("前缀 %s" % prefix_display) if prefix else "桶根目录 /"
    rows = [
        ("桶名", bucket),
        ("前缀", prefix_display),
        ("统计模式", mode),
        ("目录数量", count),
        ("Region", region),
        ("统计时间", generated_at),
    ]

    lines = ["# " + REPORT_TITLE, ""]
    lines.append("| 项目 | 值 |")
    lines.append("| --- | --- |")
    for key, value in rows:
        lines.append("| %s | %s |" % (_md_cell(key), _md_cell(value)))
    lines.append("")
    lines.append("## 说明")
    lines.append("")
    if recursive:
        lines.append("- 统计模式 `recursive`：统计 %s 下所有层级目录的总数。" % scope)
    else:
        lines.append("- 统计模式 `immediate`：只统计 %s 下的直接子目录数量，不含更深层级。" % scope)
    lines.append("- 目录口径为 OBS 公共前缀（common prefix，以 `/` 结尾）；本报表不统计文件/对象数量。")
    lines.append("- 本次统计为只读查询，未对 OBS 桶做任何创建、修改或删除操作。")
    return "\n".join(lines)


def default_output_path(region):
    """默认文件名：obs_dir_count_<region>_<timestamp>.md（落在当前工作目录）。"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return "%s_%s_%s.md" % (DEFAULT_FILENAME_PREFIX, region, stamp)


def write_markdown_report(output_path, text):
    """把报表文本写到 output_path，返回写出的绝对路径。

    父目录按需自动创建；先写临时文件再原子替换，中断或失败不会留下半成品文件。
    失败（目录不可建 / 不可写）→ 抛 ReportError（中文提示），调用方按 exit 1 处理。
    """
    output_path = os.path.abspath(output_path)
    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.isdir(output_dir):
        try:
            os.makedirs(output_dir, exist_ok=True)
        except OSError as exc:
            raise ReportError(
                "错误：无法创建报表输出目录 %r：%s。请检查 --output 路径是否存在且可写。"
                % (output_dir, exc)
            )

    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(
            prefix=".%s." % DEFAULT_FILENAME_PREFIX, suffix=".tmp",
            dir=output_dir or ".",
        )
        os.close(fd)
        with open(tmp_path, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
        os.replace(tmp_path, output_path)
    except Exception as exc:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise ReportError(
            "错误：Markdown 报表写出失败：%r：%s。请检查目标目录是否存在且可写。"
            % (output_path, exc)
        )
    return output_path


def _count_directories(executor, region, bucket, prefix, recursive):
    """按 executor 选择执行路径，返回目录数量（int）；统计逻辑与既有行为一致。"""
    # --- Auto: prefer CLI for immediate counts, SDK for recursive ---
    if executor == "auto":
        if recursive:
            _check_prerequisites("sdk", recursive)
            client = _build_sdk_client(region)
            return count_sdk_recursive(client, bucket, prefix)
        _check_prerequisites("auto", recursive)
        try:
            return count_cli_immediate(bucket, prefix)
        except Exception as exc:
            try:
                client = _build_sdk_client(region)
                return count_sdk_immediate(client, bucket, prefix)
            except Exception as sdk_exc:
                raise sdk_exc from exc

    # --- Explicit executor ---
    if executor == "cli":
        if recursive:
            # CLI has no recursive flag; fall back to the SDK for recursive counting.
            _check_prerequisites("sdk", recursive)
            client = _build_sdk_client(region)
            return count_sdk_recursive(client, bucket, prefix)
        _check_prerequisites("cli", recursive)
        return count_cli_immediate(bucket, prefix)

    _check_prerequisites("sdk", recursive)
    client = _build_sdk_client(region)
    if recursive:
        return count_sdk_recursive(client, bucket, prefix)
    return count_sdk_immediate(client, bucket, prefix)


def main():
    parser = argparse.ArgumentParser(
        description="Count directories in a Huawei Cloud OBS bucket. "
                    "--format count prints ONLY the count; --format md writes a local Markdown report."
    )
    parser.add_argument("--bucket", required=True, help="OBS bucket name")
    parser.add_argument("--prefix", default="", help="Optional directory prefix to count under")
    parser.add_argument("--recursive", action="store_true", help="Count all nested directories")
    parser.add_argument("--region", default="cn-north-4", help="Huawei Cloud region (default cn-north-4)")
    parser.add_argument(
        "--executor", default="auto", choices=["auto", "cli", "sdk"],
        help="Execution method: cli (hcloud obsutil), sdk (python SDK), auto (try cli first, fallback to sdk)",
    )
    parser.add_argument(
        "--format", default="count", choices=["count", "md"],
        help="count (default): print only the integer; md: also write a local Markdown report",
    )
    parser.add_argument(
        "--output", default=None,
        help="Markdown 报表写出路径（仅 --format md 生效；缺省 = 当前目录 obs_dir_count_<region>_<timestamp>.md）",
    )
    args = parser.parse_args()

    recursive = args.recursive

    try:
        count = _count_directories(args.executor, args.region, args.bucket, args.prefix, recursive)
    except Exception as exc:
        hint = _translate_sdk_error(exc)
        if hint:
            print(hint, file=sys.stderr)
        else:
            print(str(exc), file=sys.stderr)
        sys.exit(1)

    if args.format != "md":
        # Zero regression: count mode keeps stdout to a single integer.
        if args.output:
            print("提示：--output 仅在 --format md 时生效，本次已忽略（count 模式只输出目录数量）。",
                  file=sys.stderr)
        print(count)
        return

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report = render_markdown(
        bucket=args.bucket, prefix=args.prefix, recursive=recursive,
        count=count, region=args.region, generated_at=generated_at,
    )
    target = args.output or default_output_path(args.region)
    try:
        written = write_markdown_report(target, report)
    except ReportError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    print("已生成 Markdown 报表：%s" % written)


if __name__ == "__main__":
    main()
