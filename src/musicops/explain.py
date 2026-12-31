"""Short, read-time explanations. Never echo paths, provider text or user values."""
from musicops.library import ALLOWED_METADATA_PATCH_FIELDS


def _changes(diff: dict) -> str:
    parts = []
    for group, label in (("lost", "丢失"), ("modified", "修改"), ("added", "新增"), ("preserved", "保留")):
        names = set()
        for entry in diff.get(group, []):
            kind = entry.get("resource")
            if kind == "metadata" and entry.get("key") in ALLOWED_METADATA_PATCH_FIELDS:
                names.add(entry["key"])
            elif kind in ("lyrics", "cover"):
                names.add(kind)
        if names:
            parts.append(label + ",".join(sorted(names)))
    return "；".join(parts)


def _refresh(result: dict) -> str:
    refresh = result.get("navidrome_refresh") or {}
    if refresh.get("ok"):
        return "扫描已受理，未证明索引收敛。"
    if refresh.get("ok") is False:
        return "刷新失败，查 navidrome_refresh；勿重写文件。"
    return "索引未核验。"


def _item(row: dict) -> str:
    if row.get("skipped"):
        return "前项中断，已跳过。"
    reason = row.get("error_type") or row.get("error")
    permission = "权限不足，核对目录和文件权限。" if reason == "PermissionError" else ""
    if row.get("uncertain") or (row.get("applied") and not row.get("verified")):
        return "结果未知，先回读。" + permission
    if row.get("ok") and row.get("verified"):
        return "已执行并验证。" + _changes(row.get("resource_diff") or {})
    if row.get("ok"):
        return "报告成功，验证证据不足。"
    if row.get("candidate_diff"):
        return "候选未通过，未发布；查 candidate_diff。"
    if row.get("applied") is False or row.get("resource_error") or reason in (
        "stale_approval", "stale_target", "stale_temporary_source", "stale_lyrics_payload",
        "invalid_cover_base64", "missing_file", "target_exists", "source_missing", "source_hash_mismatch",
    ):
        return "失败，未写入。" + (permission or "核对错误和当前快照。")
    return "失败，写入情况待查。" + permission


def _failure(error: dict) -> str:
    code = error.get("code")
    detail = error.get("detail")
    if isinstance(detail, dict):
        if detail.get("detail") == "lyrics_not_found":
            return "所选来源未返回歌词；不代表文件中没有。"
        if detail.get("error_type") == "PermissionError":
            return "访问受限，检查权限；不能推断无匹配。"
    if code == "navidrome_album_group_unconfirmed":
        return "分组尚未确认，查扫描状态与 album_group_evidence，勿据此重写。"
    if code in ("navidrome_album_group_mismatch", "navidrome_metadata_mismatch", "navidrome_expectation_not_met"):
        return "索引未满足预期；对照查询范围和文件回读，不等于文件写入失败。"
    if code == "audio_transcribe_failed":
        return "识别失败；检查片段范围及后端，不能判为 Clean。"
    if code in ("provider_connection_failed", "provider_timeout", "provider_rate_limited", "provider_settling"):
        return "供应商连接或等待受阻，并非无候选；查 error.detail、建议及重试时机。"
    if error.get("error_type") == "PermissionError":
        return "权限错误，检查访问条件后再判断。"
    return "执行失败，查 error 与 /protocol?topic=recover；不代表无匹配或零副作用。"


def explain(payload: dict) -> str:
    action, status = payload["action"], payload["status"]
    if status in ("queued", "running"):
        return ("排队中" if status == "queued" else "执行中") + "；按原 operation_id 续查 ?wait_seconds=15，勿重提。"
    if status == "cancelled":
        return "已取消，不等于撤销已有影响。"
    result = payload.get("result") or {}
    if (action.startswith("library.") and "succeeded_count" in result and "failed_count" in result
            and isinstance(result.get("results"), list)):
        rows = result["results"]
        for row in rows:
            row["summary"] = _item(row)
        ok = result["succeeded_count"]
        unknown = sum(bool(row.get("uncertain")) for row in rows)
        skipped = sum(bool(row.get("skipped")) for row in rows)
        return (f"成功 {ok}，失败 {result['failed_count'] - unknown - skipped}，跳过 {skipped}，未知 {unknown}。"
                "按 results[].index（从 0 起）核对，勿重做成功项。" + _refresh(result))
    if status == "uncertain":
        return "结果未知，先核实现场与原操作；勿盲目重试。/protocol?topic=recover"
    if status == "failed":
        if action == "lyrics.search" and result.get("warnings"):
            return "歌词来源查询失败，查 warnings；不能推断歌词不存在。"
        note = _failure(payload.get("error") or {})
        return note + (" 确需重试用新 request_id；原 ID 只重放。" if payload.get("retry") else "")
    if status != "succeeded" or not result:
        return "缺少可判定的结果，核对原操作和现场。"
    if action == "library.read":
        if result.get("match_status") != "found":
            return "未确认文件，查 location_status；不能推断资源缺失。"
        labels = {"present": "存在", "absent": "未见", "not_requested": "未请求", "unsupported": "未解析",
                  "incomplete": "读取不完整"}

        def state(key):
            return labels.get((result.get(key) or {}).get("status"), "未知")

        audio = result.get("audio") or {}
        rate, hz = audio.get("bitrate_bps"), audio.get("sample_rate_hz")
        measured = (f"{rate / 1000:.1f} kbps，{hz} Hz；"
                    if isinstance(rate, (int, float)) and isinstance(hz, int) else "")
        return f"文件只读回查：{measured}歌词{state('lyrics')}，封面{state('cover')}。摘要不证明内容完整。"
    if action in ("navidrome.search", "library.search"):
        count = len(result.get("results") or [])
        scope = "索引候选，非文件回读" if action == "navidrome.search" else "文件搜索"
        limited = result.get("partial") or result.get("limit_reached") or result.get("metadata_error_count")
        return f"{scope}：本次返回 {count} 项。" + ("覆盖不完整。" if limited else "") + (
            "未证明全库不存在。" if not count and not result.get("search_exhaustive") else "")
    if action == "library.album_diagnose":
        group = result.get("index_group_evidence") or {}
        observed = group.get("observation_status") == "observed"
        conclusion = ("扫描中" if group.get("scan_in_progress") else
                      "所选同组" if observed and group.get("same_group_observed") else
                      "所选分组不同" if observed and group.get("split_observed") else "未确认分组")
        return "只读诊断，建议未写入；索引：" + conclusion + ("，范围不完整。" if result.get("partial") else "。")
    if action in ("library.import.prepare", "library.import"):
        stage = action.endswith(".prepare")
        field = "staged_file" if stage else "published_file"
        if (result.get("verification") or {}).get(field) != "verified":
            return "操作已结束，缺少文件验证标记；核实回读。"
        msg = "已暂存，未发布。" if stage else "已发布并回读；检查 recovery_points。" + _refresh(result)
        comparisons = result.get("comparisons") or []
        if len(comparisons) == 1:
            msg += "暂存对照：" + (_changes(comparisons[0].get("resource_diff") or {}) or "查 comparisons。")
        elif comparisons:
            msg += "按来源核对 comparisons 中的资源差异。"
        else:
            msg += "无来源对照，不能推断继承。"
        return msg
    if action in ("metadata.search", "lyrics.search", "download.search"):
        count = len(result.get("candidates") or [])
        return f"供应商返回 {count} 个候选，未确认版本。" + ("有警告，核对来源覆盖。" if result.get("warnings") else "")
    if action == "lyrics.resolve_masks" and result.get("resolution_status") == "unresolved":
        return "仍有未解决遮盖，未生成完整修订稿；未写入曲库。"
    return {
        "navidrome.refresh": "扫描已受理，非完成；按需 navidrome.verify。",
        "navidrome.verify": "本次索引查询符合预期，不验证文件内容。",
        "audio.transcribe": "片段识别预测，非版本证明；缺词不证明 Clean。",
        "temporary.inspect": "临时记录已查；核对 exists、有效期与 current_sha256。",
        "temporary.delete": "临时路径已清理，不是删除曲库文件。",
        "download.inspect": "已检查候选；按归属和 inspect_ref 判断能否复用，未入库。",
        "download.fetch": "已下载至临时区，未入库；核对实际文件与供应商声明。",
        "metadata.fetch": "发行资料来自供应商，未改文件；按 manifest 核对曲目。",
        "lyrics.fetch": "已获取来源结果，未改文件；核对版本和时间轴。",
        "lyrics.resolve_masks": "返回处理结果，未写入曲库。",
        "library.album_metadata_audit": "只读审计，按 overall_status 和失败、跳过范围判读。",
    }.get(action, "操作完成，按 result 核实业务目标。")
