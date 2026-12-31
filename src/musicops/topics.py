"""Task guidance for the authenticated protocol. Contracts stay in the registry."""

import json
import os
from pathlib import Path
from typing import Any


# Keep directory labels short. Details are served only for the selected task.
TOPICS = {
    "files": (
        "查这首的真实音质、标签和资源",
        ("navidrome.search", "library.read", "library.search"),
        "已有 ID、路径或搜索引用就直接 read；否则先按关键词搜索引。found 后报文件格式、码率、采样率和所需标签即可。"
        "同名先辨版本。漏检才按 title+artist 用 locate；complete 可遍历全库，非普通查歌步骤。"
        "只有 search_exhaustive=true、partial=false 且无读取错误才支持范围内的否定结论。",
    ),
    "quality": (
        "这首值得升级吗？只比较",
        ("navidrome.search", "download.search", "download.inspect"),
        "已有文件基线就复用；否则从 files 读取。仅筛索引可用 audio 或 bitrate_asc。"
        "比对录音、发行版与版本标记，再按需 inspect 可归属的候选和已展示档位。"
        "报可用证据、收益和不确定项即可；身份分歧影响选择时再问。Never fetch to bypass inspection.",
    ),
    "replace": (
        "只换音频，保留原资料",
        ("library.read", "temporary.inspect", "library.import.prepare", "library.move", "library.import", "navidrome.verify"),
        "默认 read 留基线；已有授权的 normalized_staged 下载就复用，无需重新获取。"
        "核对临时文件和录音身份。prepare 用 download_ref、原文件 lyrics_source 和 cover_source；普通标签来自清单，并非自动继承。"
        "检查 audio_evidence 和 comparisons；无基线用 compare_to。重要损失未解决先问。"
        "同路径冲突需先安全移存原件；发布后核对文件回读、资源差异、恢复点，索引另验。",
    ),
    "tags": (
        "补标签和封面，不换音频",
        ("library.read", "metadata.search", "metadata.fetch", "library.update_metadata", "library.update_cover"),
        "已知目标及可信字段可直接小补丁；缺发行证据才选清单。来源字段与手填字段不重叠。"
        "仅同版需要时换图；多次写同一文件以上次写后证据为准。看逐项 verified 与 resource_diff，保留个人选择，有实质冲突再问。",
    ),
    "album": (
        "同一张专辑怎么分成两组了？",
        ("navidrome.search", "library.album_diagnose", "library.update_metadata", "navidrome.verify"),
        "按关键词找跨组成员；已有结果直接传 candidate_source，必要时加 metadata_operation_id。"
        "对照 local_tracks、index_group_evidence 和发行清单，仅修确认的差异。省略曲号或总数都保留。"
        "先看逐项文件验证和自动刷新；扫描收敛后按组反查或 verify(expected_album_group)。仍分组就报差异，身份存疑先问。",
    ),
    "editions": (
        "两个版本是重复的吗？",
        ("navidrome.search", "library.album_diagnose", "metadata.fetch", "library.album_metadata_audit"),
        "区分录音与发行版：比较地区、日期、版本标记、碟号、曲序和清单。album_id 仅列一组。"
        "跨版同录音不等于错误副本；身份明确即可报告，不顺带删重或收齐其它版本。album_metadata_audit 是全库审计，不用于普通辨版。",
    ),
    "lyrics": (
        "有歌词吗？核对时间轴或修正已有歌词",
        ("library.read", "library.update_lyrics"),
        "只查存在性读默认摘要或 lyrics_summary 即可。核对时间轴才取 lyrics_text，区分 choices 的 tag、摘要与语言。"
        "按录音、可靠原文和时轴选，不只看双语。可引用另一文件或已获授权的 fetch，保留个人译文；"
        "核对写后文本摘要和语义属性，风格或含义冲突再问。",
    ),
    "sources": (
        "核对歌词来源和遮盖",
        ("lyrics.search", "lyrics.fetch", "lyrics.resolve_masks", "audio.transcribe"),
        "已有授权原文不必重搜。供应商可达不等于获准使用。按 provider 和 provider_id 绑定，核对录音、时间和文本摘要。"
        "masked_lyrics_stt 与评级用途不同；片段识别只是提示。不猜缺词；无法核实的遮盖保留原样。",
    ),
    "translation": (
        "处理已有原文和中文译文",
        ("lyrics.fetch", "library.update_lyrics", "library.import.prepare"),
        "区分个人、供应商及 Agent 译文。沿用获准原文与时间轴；绑定翻译按 canonical records 原顺序逐条对齐，"
        "不合并、不补造。检查覆盖、语境、语气和原文保留。大幅重译既有个人版本先确认。",
    ),
    "cover": (
        "检查或更换封面",
        ("library.read", "library.update_cover"),
        "只看摘要用 cover_summary；要看图才取 cover_data。Discuss without writing. "
        "同版确认后可直接引用另一文件或 metadata_fetch，多个不同图片按哈希选择。写后验摘要；特殊版本有分歧先问。",
    ),
    "acquire": (
        "选取并获取已授权录音",
        ("metadata.search", "metadata.fetch", "download.search", "download.inspect", "download.fetch"),
        "复用有效清单和搜索结果。核对录音与发行身份，按需 inspect；不靠下载绕过归属不明。"
        "优先 inspect_ref。入库用 normalized_staged 绑定清单和曲目，audio_only 不能直接作此用途。"
        "临时文件成功不等于已入库；版本取舍影响结果再问。",
    ),
    "rating": (
        "能判断 Explicit / Clean 吗？",
        ("audio.transcribe", "library.import.prepare"),
        "区分标题、内容警告和实际音频。无矛盾的 Vmomo Explicit 后缀可支持默认判断；相反清单标记使该默认失效。"
        "授权片段须绑定同一 temporary_file_id，评级引用 content_rating_stt_operation_id 和理由。"
        "预测不是版本证明；未识别、静音或失败不证明 Clean。证据不足报 unknown；硬性要求未满足先停。",
    ),
    "import": (
        "暂存、检查并入库",
        ("library.import.prepare", "library.import", "navidrome.verify"),
        "核对暂存目标、摘要、警告和资源差异；需要继承时显式给来源。"
        "发布会消费暂存和下载；发布回读与索引可见分开判断。索引延迟不重发入库。",
    ),
    "manage": (
        "移动或永久删除",
        ("library.move", "library.delete", "library.add", "temporary.delete"),
        "核对来源、目标和冲突，逐项检查 verified。保留原件；升级不授权永久删除。"
        "add 直接放置临时文件，不等于规范化入库。temporary.delete 只清理指定临时件。无法确定处置意图先问。"
    ),
    "recover": (
        "上次中断、部分失败或需要恢复",
        ("library.read", "library.move", "navidrome.verify", "navidrome.refresh"),
        "已有 ID 直接查原操作；断线按 request_id 找回。对照 results[].index 和路径，成功项不重做。"
        "未知项先读现状。恢复核对 recovery_points、原操作和当前哈希；仅在身份一致、目标空闲且获准时移回。"
        "索引落后先看已有刷新，不等于文件失败。证据冲突或需覆盖先问。",
    ),
}

# Existing protocol defaults; private advice is supplied by the operator, never a write policy.
PREFERENCES = {
    "quality": "Compare quality only within a supported recording identity.",
    "acquire": "Check uncensored version evidence separately from advertised quality.",
    "translation": "Keep canonical records aligned. Only a confirmed credit can use __MUSICOPS_REMOVE_CREDIT__.",
}

RELATED = {
    "quality": ("files", "rating", "replace"),
    "replace": ("acquire", "tags", "import", "recover"),
    "tags": ("album", "cover"),
    "album": ("editions", "tags", "recover"),
    "editions": ("album",),
    "lyrics": ("sources", "translation"),
    "sources": ("translation",),
    "translation": ("sources", "import"),
    "acquire": ("quality", "rating", "import"),
    "import": ("rating", "lyrics", "translation", "cover", "manage"),
}

DETAILS = {
    "replace": "旧件单一资源可用同一个 {type: library_file, file_path: 原相对路径} 分别作 lyrics_source 和 cover_source。"
               "有歧义时前者加 tag 或 expected_sha256，后者加 cover_sha256。compare_to 比的是已留存快照。",
    "files": "include 是选择而非追加。not_requested 未请求，absent 才是本项未见；incomplete / unsupported 不确定。"
             "摘要不证明时轴或完整性；unavailable 是入库声明，不是读文件的结论。有损转无损不能恢复信息。",
    "album": "date 与 release_date 不同。独立后者支持 FLAC RELEASEDATE 和现有 ID3v2.4 TDRL，M4A 不支持该独立补丁。"
             "Navidrome 0.65.0 默认也可从 ©day 读发行日期；索引有值不等于能独立修改。"
             "ARTIST 显示不等于 ARTISTS 多值；默认单值分隔含带空格的 /，不是任意斜杠。"
             "补丁只支持 artist 显示字段。以部署映射和真实分组为准，不反推 ID 或试写。",
    "recover": "网络、认证、权限错误不是零候选。查 error、progress 和 retry；等待超时不取消，原 ID 重放不重新执行。"
               "partial_success 不是事务回滚。只在故障已解除、证据已更新后用新意图重试必要项。"
               "自动刷新若已受理仅待核验；未受理才考虑 refresh。无可核实备份不能承诺可逆。",
}

SEMANTICS = {
    "replace": ("download_ref", "staged_file_id", "replacement", "comparison"),
    "quality": ("vmomo_media", "vmomo_recovery"),
    "acquire": ("inspect_ref", "vmomo_media", "vmomo_recovery"),
    "import": ("download_ref", "staged_file_id", "replacement", "comparison"),
    "files": ("read", "comparison"),
    "lyrics": ("lyrics",),
    "cover": ("cover",),
}


def topic_path(name: str) -> str:
    return f"/protocol?topic={name}"


def load_preferences() -> dict[str, str]:
    path = os.getenv("MUSICOPS_HELP_FILE")
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or any(k not in TOPICS or not isinstance(v, str) for k, v in data.items()):
        raise ValueError("invalid_musicops_help_file")
    return data


def topic_view(guide: dict[str, Any], topic: str, preferences: dict[str, str] | None = None) -> dict[str, Any]:
    result = {k: guide[k] for k in ("ok", "service", "protocol_version", "git_commit", "schema_digest")}
    if topic == "start":
        return {
            **result,
            "level": "L0",
            "purpose": "查个人曲库、比音质、整理标签与歌词、核对专辑或授权入库；按意图选主题，已有证据可跳步。",
            "find": "navidrome.search(query) → library.read(index_song_id). Index misses are inconclusive. "
                    "Default reads include lyrics and cover summaries; not_requested ≠ absent.",
            "lookup": "/actions?names=navidrome.search&view=compact",
            "lookup_and_read": "/actions?names=navidrome.search,library.read&view=compact",
            "quick_read": {
                "submit": guide["submit"],
                "observe": guide["operations"]["wait"],
                "active": guide["operations"]["active"],
                "terminal": guide["operations"]["terminal"],
                "result": guide["operations"]["result"],
                "views": {"tracks": guide["operations"]["views"]["tracks"],
                          "evidence": guide["operations"]["views"]["evidence"]},
            },
            "topics": {name: {"for": entry[0], "get": topic_path(name)} for name, entry in TOPICS.items()},
            "catalog": guide["discovery"]["catalog"],
            "contracts": "L1 主题含相关建议（owner_preferences 不是授权）→ contracts_batch (L2) → full_contract (L3)。",
            "policy": "Read-only discussion. Downloads, writes and overwrites need explicit intent; "
                      "permanent deletion needs separate explicit authorization. Live approval policy applies.",
            "execution": topic_path("execution"),
            "when_ready": "Read execution for writes or recovery. Protect approval URLs.",
            "complete_protocol": "/protocol",
        }
    result["start"] = topic_path("start")
    if topic == "execution":
        return {
            **result, **{k: guide[k] for k in ("submit", "operations", "approval")},
            "https": "沿用已配置的认证客户端；非零退出也检查结构化错误。认证失败先停。",
            "recovery": topic_path("recover"),
        }
    title, actions, advice = TOPICS[topic]
    result.update(
        level="L1", purpose=title, guidance=advice,
        contracts_batch="/actions?names=" + ",".join(actions) + "&view=compact",
        contracts={a: f"/actions?name={a}&view=compact" for a in actions},
        execution=topic_path("execution"),
    )
    if topic in SEMANTICS:
        result["evidence"] = {k: guide["resource_semantics"][k] for k in SEMANTICS[topic]}
    if topic in DETAILS:
        result["details"] = DETAILS[topic]
    if advice := (preferences or {}).get(topic, PREFERENCES.get(topic)):
        result["owner_preferences"] = advice
    if topic in RELATED:
        result["related"] = {key: topic_path(key) for key in RELATED[topic]}
    return result
