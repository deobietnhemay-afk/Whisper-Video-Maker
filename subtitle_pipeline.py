#!/usr/bin/env python3
import re
import sys
import math
import logging
import unicodedata
from html import unescape
import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path


TIME_RE = re.compile(
    r"^\s*((?:\d+:)?\d{2}:\d{2}[.,]\d{3})\s+-->\s+"
    r"((?:\d+:)?\d{2}:\d{2}[.,]\d{3})(?:\s+.*)?$"
)

NOISE_RE = re.compile(
    r"\[(?:âm\s*nhạc|nhạc|music|ca\s*hát|singing)\]",
    re.IGNORECASE
)

INLINE_AD_RE = re.compile(
    r"(?i)(?:đừng quên|hãy|nhớ|vui lòng)\s+"
    r"(?:nhấn\s+)?"
    r"(?:đăng ký|subscribe|theo dõi|like|follow|"
    r"bật chuông|nhấn chuông)"
    r"(?:\s+(?:kênh|ngay|nhé|nha|thông báo|channel))?"
    r".*$"
)

URL_RE = re.compile(
    r"(?:https?://\S+|www\.\S+)",
    re.IGNORECASE
)

AD_PATTERNS = [
    r"\bdang ky kenh\b",
    r"\bsubscribe kenh\b",
    r"\blike va subscribe\b",
    r"\blike and subscribe\b",
    r"\bbat chuong thong bao\b",
    r"\bnhan chuong thong bao\b",
    r"\btheo doi kenh\b",
    r"\blink o mo ta\b",
    r"\blink in description\b",
    r"\bma giam gia\b",
    r"\bkhuyen mai\b",
    r"\bmua ngay\b",
    r"\bdat hang ngay\b",
    r"\bquang cao\b",
    r"\btai tro\b",
    r"\bsponsored by\b",
    r"\bung ho kenh\b",
]


def parse_time(value):
    value = value.replace(",", ".")
    parts = value.split(":")

    if len(parts) == 3:
        hours, minutes, seconds = parts
    elif len(parts) == 2:
        hours = 0
        minutes, seconds = parts
    else:
        raise ValueError("Thời gian VTT không hợp lệ: " + value)

    return (
        int(hours) * 3600
        + int(minutes) * 60
        + float(seconds)
    )


def format_time(value):
    value = max(0.0, value)
    milliseconds = round(value * 1000)

    hours = milliseconds // 3600000
    milliseconds %= 3600000

    minutes = milliseconds // 60000
    milliseconds %= 60000

    seconds = milliseconds // 1000
    milliseconds %= 1000

    return (
        f"{hours:02}:{minutes:02}:"
        f"{seconds:02}.{milliseconds:03}"
    )


def parse_vtt(path):
    content = Path(path).read_text(
        encoding="utf-8-sig",
        errors="replace"
    )

    cues = []

    for block in re.split(r"\n\s*\n", content):
        lines = block.strip().splitlines()

        if not lines:
            continue

        if lines[0].startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue

        timing_index = None
        match = None

        for index, line in enumerate(lines):
            match = TIME_RE.match(line.strip())
            if match:
                timing_index = index
                break

        if timing_index is None:
            continue

        start = parse_time(match.group(1))
        end = parse_time(match.group(2))

        if end <= start:
            continue

        text = " ".join(lines[timing_index + 1:])
        # Decode WebVTT HTML entities (e.g. &gt;&gt; speaker markers) before cleanup.
        text = unescape(text)
        text = re.sub(r"<[^>]*>", "", text)
        # YouTube/WebVTT speaker markers are metadata, not spoken lyrics.
        text = re.sub(r"(?<!\w)>{2,}(?!\w)", " ", text)
        text = re.sub(r"\s+", " ", text).strip()

        if text:
            cues.append({
                "start": start,
                "end": end,
                "text": text
            })

    return sorted(cues, key=lambda cue: cue["start"])


def normalize_for_matching(text):
    text = text.lower().replace("đ", "d")
    text = unicodedata.normalize("NFKD", text)
    return "".join(
        char for char in text
        if not unicodedata.combining(char)
    )



def normalize_duplicate_text(text):
    """Normalize visible text for exact duplicate-cue comparison."""
    normalized = normalize_for_matching(str(text))
    normalized = re.sub(r"[^a-z0-9\s]", " ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def deduplicate_overlapping_cues(cues):
    """Remove only near-identical cues occupying the same time window.

    Repeated lyrics at different timestamps are intentionally preserved.
    This targets duplicated ASR/VTT records, not musical repetition.
    Returns (deduplicated_cues, removed_count).
    """
    kept = []
    by_text = {}
    removed = 0

    for cue in sorted(cues, key=lambda item: (float(item["start"]), float(item["end"]))):
        key = normalize_duplicate_text(cue.get("text", ""))
        if not key:
            kept.append(cue.copy())
            continue

        start = float(cue["start"])
        end = float(cue["end"])
        duplicate = None

        for previous in reversed(by_text.get(key, [])):
            previous_start = float(previous["start"])
            previous_end = float(previous["end"])
            overlap = max(0.0, min(end, previous_end) - max(start, previous_start))
            shorter_duration = max(0.05, min(end - start, previous_end - previous_start))
            overlap_ratio = overlap / shorter_duration
            close_same_window = (
                abs(start - previous_start) <= 0.35
                and abs(end - previous_end) <= 0.75
            )

            # Both text and timing must match closely. A chorus repeated later
            # has a different time window and is never removed by this rule.
            if close_same_window and overlap_ratio >= 0.80:
                duplicate = previous
                break

        if duplicate is not None:
            # Keep one cue spanning the union of the duplicate records.
            duplicate["start"] = min(float(duplicate["start"]), start)
            duplicate["end"] = max(float(duplicate["end"]), end)
            removed += 1
            continue

        item = cue.copy()
        kept.append(item)
        by_text.setdefault(key, []).append(item)

    kept.sort(key=lambda item: (float(item["start"]), float(item["end"])))
    return kept, removed


def clean_text(text):
    text = NOISE_RE.sub(" ", text)
    text = URL_RE.sub("", text)
    text = re.sub(r"<[^>]*>", "", text)
    text = re.sub(r"\s+", " ", text).strip()

    if not text:
        return ""

    normalized = normalize_for_matching(text)

    # Lọc lời kết video: cần đồng thời có lời chào/cảm ơn,
    # lời tạm biệt và ngữ cảnh video/clip.
    has_host = re.search(
        r"\b(?:cam on|xin chao|chao cac ban)\b", normalized
    )
    has_farewell = re.search(
        r"\b(?:hen gap lai|chao tam biet|tam biet)\b", normalized
    )
    has_video = re.search(
        r"\b(?:video|clip)\b", normalized
    )

    if has_host and has_farewell and has_video:
        return ""

    # Lọc quảng cáo và lời kêu gọi tương tác.
    cta_patterns = [
        r"(?i)\b(?:đừng\s+quên\s+|hãy\s+|vui\s+lòng\s+|nhớ\s+)?"
        r"(?:nhấn\s+)?(?:đăng\s+ký|subscribe|subcribe)"
        r"\s+(?:cho\s+)?(?:kênh|channel)\b.*$",

        r"(?i)\b(?:đừng\s+quên|hãy|vui\s+lòng)\s+"
        r"(?:nhấn\s+)?(?:đăng\s+ký|subscribe|subcribe)\b.*$",

        r"(?i)\b(?:like\s+(?:and|và)\s+subscribe|"
        r"theo\s+dõi\s+kênh|bật\s+chuông\s+thông\s+báo|"
        r"nhấn\s+chuông)\b.*$",
    ]

    for pattern in cta_patterns:
        match = re.search(pattern, text)

        if match:
            prefix = text[:match.start()].strip(" ,.;:-")

            # Giữ lời nhạc đứng trước quảng cáo nếu đủ dài.
            if len(prefix.split()) >= 4:
                text = prefix
            else:
                return ""

    normalized = normalize_for_matching(text)

    # Chỉ loại bỏ những dấu hiệu quảng cáo rõ ràng.
    strong_ads = [
        r"\bdang ky kenh\b",
        r"\bsubscribe cho kenh\b",
        r"\bsubscribe kenh\b",
        r"\blike va subscribe\b",
        r"\blike and subscribe\b",
        r"\bbat chuong thong bao\b",
        r"\btheo doi kenh\b",
        r"\blink o mo ta\b",
        r"\bsponsored by\b",
    ]

    if any(re.search(pattern, normalized) for pattern in strong_ads):
        return ""

    return re.sub(r"\s+", " ", text).strip()

def merge_cues(cues):
    """Merge display cues while retaining the source cue indexes for alignment.

    Alignment is performed on the original, short Whisper cues. The merged
    groups are used only for final subtitle presentation.
    """
    merged = []

    for index, cue in enumerate(cues):
        current = cue.copy()
        current["_member_indices"] = [index]

        if not merged:
            merged.append(current)
            continue

        previous = merged[-1]
        gap = current["start"] - previous["end"]
        combined = previous["text"] + " " + current["text"]

        previous_finished = bool(
            re.search(r"[.!?…]$", previous["text"])
        )

        can_merge = (
            -0.15 <= gap <= 0.65
            and len(combined) <= 110
            and not previous_finished
            and current["end"] - previous["start"] <= 9.0
        )

        if can_merge:
            previous["text"] = combined.strip()
            previous["end"] = max(previous["end"], current["end"])
            previous["_member_indices"].extend(current["_member_indices"])
        else:
            merged.append(current)

    return merged


ALIGN_MODEL_ID = "nguyenvulebinh/wav2vec2-base-vi-vlsp2020"
# Pin the model repository commit so the custom architecture cannot silently change.
ALIGN_MODEL_REVISION = "5d70e2668170eeeb1ad33c0c182d5f84faeefa47"


def load_vietnamese_align_model(device):
    """Load the checkpoint with its own feature_transform architecture.

    WhisperX's generic Wav2Vec2ForCTC loader drops the checkpoint's custom
    feature_transform layers. The model author publishes the matching class
    in model_handling.py; load that reviewed, pinned source instead.
    """
    from huggingface_hub import hf_hub_download
    from transformers import Wav2Vec2Processor

    print("Model căn chỉnh:", ALIGN_MODEL_ID)
    print("Kiến trúc: custom Wav2Vec2ForCTC (có feature_transform)")
    model_code = hf_hub_download(
        repo_id=ALIGN_MODEL_ID,
        filename="model_handling.py",
        revision=ALIGN_MODEL_REVISION,
    )

    module_name = "_whisperx_vietnamese_align_model"
    loader = SourceFileLoader(module_name, model_code)
    spec = importlib.util.spec_from_loader(module_name, loader)
    if spec is None:
        raise RuntimeError("Không tạo được module kiến trúc model tiếng Việt.")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)

    processor = Wav2Vec2Processor.from_pretrained(
        ALIGN_MODEL_ID,
        revision=ALIGN_MODEL_REVISION,
    )
    loaded = module.Wav2Vec2ForCTC.from_pretrained(
        ALIGN_MODEL_ID,
        revision=ALIGN_MODEL_REVISION,
        output_loading_info=True,
    )
    if not isinstance(loaded, tuple) or len(loaded) != 2:
        raise RuntimeError(
            "Transformers không trả loading_info; không thể xác minh trọng số model."
        )

    model, loading_info = loaded
    missing = list(loading_info.get("missing_keys", []))
    unexpected = list(loading_info.get("unexpected_keys", []))
    mismatched = list(loading_info.get("mismatched_keys", []))
    feature_issues = [
        key for key in missing + unexpected + [item[0] for item in mismatched]
        if "feature_transform" in key
    ]
    if feature_issues:
        details = ", ".join(feature_issues[:8])
        raise RuntimeError(
            "Checkpoint vẫn chưa nạp đúng feature_transform: " + details
        )

    if not hasattr(model, "feature_transform"):
        raise RuntimeError("Model đã tải không có lớp feature_transform.")

    model = model.to(device)
    model.eval()

    dictionary = {
        token.lower(): int(token_id)
        for token, token_id in processor.tokenizer.get_vocab().items()
    }
    pad_token = processor.tokenizer.pad_token
    if not pad_token or pad_token.lower() not in dictionary:
        raise RuntimeError("Tokenizer tiếng Việt không có pad token hợp lệ.")

    metadata = {
        "language": "vi",
        "dictionary": dictionary,
        "type": "huggingface",
    }
    print(
        "[OK] Đã nạp kiến trúc tùy chỉnh; "
        f"missing={len(missing)}, unexpected={len(unexpected)}, "
        f"mismatched={len(mismatched)}."
    )
    print("[OK] feature_transform được giữ lại trong model.")
    return model, metadata


def prepare_alignment_text(text):
    """Remove VTT markers and unsupported punctuation from the alignment copy.

    Original text is kept for display. The Vietnamese CTC alphabet is
    character-based; forcing punctuation/symbols through wildcard tokens can
    make an otherwise valid forced-alignment path impossible.
    """
    text = unescape(str(text))
    text = re.sub(r"(?<!\w)>{2,}(?!\w)", " ", text)
    text = unicodedata.normalize("NFC", text).lower()
    output = []
    for char in text:
        category = unicodedata.category(char)
        if char.isspace() or category.startswith("L") or category.startswith("M"):
            output.append(char)
        else:
            output.append(" ")
    return re.sub(r"\s+", " ", "".join(output)).strip()


def build_alignment_groups(cues, max_gap=0.85, max_duration=8.0, max_chars=220):
    """Group adjacent source cues into short acoustic windows for CTC alignment.

    This is deliberately separate from display grouping: it adds acoustic
    context for the aligner without changing the final subtitle layout.
    """
    groups = []
    for index, cue in enumerate(cues):
        current_text = prepare_alignment_text(cue["text"])
        if not current_text:
            continue

        if not groups:
            groups.append({"start": cue["start"], "end": cue["end"],
                           "text_parts": [current_text], "member_indices": [index],
                           "char_count": len(current_text)})
            continue

        previous = groups[-1]
        gap = float(cue["start"]) - float(previous["end"])
        candidate_end = max(float(previous["end"]), float(cue["end"]))
        candidate_text_len = previous["char_count"] + 1 + len(current_text)
        candidate_duration = candidate_end - float(previous["start"])

        can_group = (
            -0.25 <= gap <= max_gap
            and candidate_duration <= max_duration
            and candidate_text_len <= max_chars
        )
        if can_group:
            previous["end"] = candidate_end
            previous["text_parts"].append(current_text)
            previous["member_indices"].append(index)
            previous["char_count"] = candidate_text_len
        else:
            groups.append({"start": cue["start"], "end": cue["end"],
                           "text_parts": [current_text], "member_indices": [index],
                           "char_count": len(current_text)})

    for group in groups:
        group["text"] = " ".join(group.pop("text_parts"))
    return groups


def build_audio_context_window(start, end, audio_duration, pad_seconds):
    """Return an audio window with context before and after a target group."""
    duration = max(0.0, float(audio_duration))
    start = max(0.0, min(duration, float(start)))
    end = max(start, min(duration, float(end)))
    pad = max(0.0, float(pad_seconds))
    return max(0.0, start - pad), min(duration, end + pad)


def validate_group_alignment(mapped, group, cues, window_start, window_end,
                              max_cue_drift=1.75):
    """Reject alignments that escape the context window or drift far from cues."""
    if not isinstance(mapped, dict):
        return False

    expected_indexes = list(group.get("member_indices", []))
    if not expected_indexes or set(mapped) != set(expected_indexes):
        return False

    previous_start = float("-inf")
    for cue_index in expected_indexes:
        try:
            aligned_start, aligned_end = map(float, mapped[cue_index])
            source_start = float(cues[cue_index]["start"])
            source_end = float(cues[cue_index]["end"])
        except (KeyError, IndexError, TypeError, ValueError):
            return False

        values = (aligned_start, aligned_end, source_start, source_end)
        if not all(math.isfinite(value) for value in values):
            return False
        if aligned_end <= aligned_start:
            return False
        if aligned_start < window_start - 0.05 or aligned_end > window_end + 0.05:
            return False
        if aligned_start < source_start - max_cue_drift:
            return False
        if aligned_end > source_end + max_cue_drift:
            return False
        if aligned_start < previous_start - 0.05:
            return False
        previous_start = aligned_start

    return True


def distribute_group_word_times(group, word_segments):
    """Map aligned words back to each original cue in an alignment group.

    Returns a dict {source_cue_index: (start, end)} or None when the word
    sequence cannot be mapped completely and safely.
    """
    cue_words = [
        prepare_alignment_text(group["_cue_texts"][cue_index]).split()
        for cue_index in group["member_indices"]
    ]
    expected_count = sum(len(words) for words in cue_words)
    if expected_count != len(word_segments):
        return None

    mapped = {}
    cursor = 0
    for cue_index, expected_words in zip(group["member_indices"], cue_words):
        count = len(expected_words)
        subset = word_segments[cursor:cursor + count]
        cursor += count
        if not subset:
            return None

        bounds = []
        for expected_word, word in zip(expected_words, subset):
            actual_word = prepare_alignment_text(str(word.get("word", ""))).strip()
            if actual_word != expected_word:
                return None
            try:
                word_start = float(word["start"])
                word_end = float(word["end"])
            except (KeyError, TypeError, ValueError):
                return None
            if word_end <= word_start:
                return None
            bounds.append((word_start, word_end))

        mapped[cue_index] = (min(x[0] for x in bounds), max(x[1] for x in bounds))

    return mapped


def get_plausible_alignment(result, text, start, end):
    """Return aligned cue bounds if enough word timestamps are valid."""
    words = result.get("word_segments", []) if isinstance(result, dict) else []
    valid = []
    for word in words:
        try:
            word_start = float(word["start"])
            word_end = float(word["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if word_end > word_start and word_start >= start - 0.05 and word_end <= end + 0.05:
            valid.append((word_start, word_end))

    expected = max(1, len(text.split()))
    coverage = min(1.0, len(valid) / expected)
    candidate_start = min((item[0] for item in valid), default=None)
    candidate_end = max((item[1] for item in valid), default=None)
    base_duration = max(0.0, end - start)

    if candidate_start is None or candidate_end is None:
        return None

    candidate_duration = candidate_end - candidate_start
    # Do not impose a fixed 0.65 s floor: one-word lyrics often last less.
    minimum_duration = max(0.03, min(0.20, expected * 0.035, base_duration * 0.20))
    plausible = (
        coverage >= 0.60
        and candidate_duration >= minimum_duration
        and candidate_duration <= base_duration + 0.10
        and candidate_start >= start - 0.05
        and candidate_end <= end + 0.05
    )
    if not plausible:
        return None

    return max(start, candidate_start), min(end, candidate_end), coverage



def split_alignment_group(group, cues):
    """Split a failed alignment group at original VTT cue boundaries.

    Text is never deduplicated or rewritten here: repeated lyrics remain
    separate source cues and retain their original order and timestamps.
    """
    indexes = list(group.get("member_indices", []))
    if len(indexes) < 2:
        return []

    midpoint = len(indexes) // 2
    halves = (indexes[:midpoint], indexes[midpoint:])
    source_texts = group.get("_cue_texts") or [cue["text"] for cue in cues]
    result = []

    for member_indexes in halves:
        if not member_indexes:
            continue
        parts = [prepare_alignment_text(source_texts[i]) for i in member_indexes]
        parts = [part for part in parts if part]
        if not parts:
            continue
        result.append({
            "start": min(float(cues[i]["start"]) for i in member_indexes),
            "end": max(float(cues[i]["end"]) for i in member_indexes),
            "text": " ".join(parts),
            "member_indices": list(member_indexes),
            "_cue_texts": source_texts,
        })
    return result


def align_group_with_recovery(group, cues, attempt_alignment):
    """Align a group, then recursively split failures at original cue borders.

    attempt_alignment(group, pad_seconds) must return a complete cue-index to
    (start, end) mapping, or None. Each level gets a normal context attempt
    and one wider-context retry. Failed multi-cue groups are bisected until
    their parts align or a single unalignable source cue remains.

    Returns (partial_mapping, failed_source_indexes, statistics).
    """
    stats = {
        "attempts": 0,
        "wide_attempts": 0,
        "split_attempts": 0,
        "split_rescued_cues": 0,
        "wide_rescued_cues": 0,
    }

    def recurse(current, is_split=False):
        indexes = list(current.get("member_indices", []))
        if not indexes:
            return {}, []

        for attempt_number, pad_seconds in enumerate((1.5, 3.0)):
            stats["attempts"] += 1
            if attempt_number == 1:
                stats["wide_attempts"] += 1
            mapped = attempt_alignment(current, pad_seconds)
            if mapped is not None:
                if attempt_number == 1:
                    stats["wide_rescued_cues"] += len(indexes)
                if is_split:
                    stats["split_rescued_cues"] += len(indexes)
                return mapped, []

        if len(indexes) == 1:
            return {}, indexes

        children = split_alignment_group(current, cues)
        if len(children) != 2:
            return {}, indexes

        stats["split_attempts"] += 1
        combined = {}
        failed = []
        for child in children:
            child_mapping, child_failed = recurse(child, is_split=True)
            combined.update(child_mapping)
            failed.extend(child_failed)
        return combined, failed

    mapping, failed_indexes = recurse(group, is_split=False)
    return mapping, failed_indexes, stats


class _SuppressRecoverableBacktrackWarning(logging.Filter):
    """Hide low-level retry warnings; final unrecovered cues are reported once."""
    def filter(self, record):
        message = record.getMessage().lower()
        return not (
            "failed to align segment" in message
            and "backtrack failed" in message
        )

def write_vtt(cues, output):
    lines = ["WEBVTT", ""]

    last_end = 0.0

    for cue in cues:
        start = max(cue["start"], last_end)
        end = max(cue["end"], start + 0.05)

        lines.append(
            f"{format_time(start)} --> {format_time(end)}"
        )
        lines.append(cue["text"])
        lines.append("")

        last_end = end

    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_text(
        "\n".join(lines),
        encoding="utf-8"
    )


def main():
    if len(sys.argv) != 4:
        print(
            "Cách dùng: subtitle_pipeline.py "
            "audio.mp3 input.vtt output.vtt"
        )
        return 2

    audio_path = Path(sys.argv[1]).resolve()
    input_vtt = Path(sys.argv[2]).resolve()
    output_vtt = Path(sys.argv[3]).resolve()

    if not audio_path.is_file() or not input_vtt.is_file():
        print("[ERROR] Không tìm thấy MP3 hoặc VTT.")
        return 1

    original = parse_vtt(input_vtt)
    cleaned = []
    noise_removed = 0
    ad_removed = 0

    for cue in original:
        before = cue["text"]
        if NOISE_RE.search(before):
            noise_removed += 1
        after = clean_text(before)
        if not after:
            ad_removed += 1
            continue
        item = cue.copy()
        item["text"] = after
        cleaned.append(item)

    # Keep the old visual grouping, but align each original Whisper cue
    # separately. Long merged text windows are a common cause of CTC backtrack
    # failures, especially on short lyric phrases.
    display_cues = merge_cues(cleaned)

    print("===== LÀM SẠCH VTT =====")
    print("Số đoạn ban đầu:", len(original))
    print("Đoạn có nhãn âm thanh:", noise_removed)
    print("Đoạn bị loại bỏ:", ad_removed)
    print("Số cụm hiển thị sau khi ghép:", len(display_cues))
    print("Số đoạn nguồn đưa vào căn chỉnh:", len(cleaned))

    if not cleaned:
        write_vtt([], output_vtt)
        print("[OK] Không còn nội dung cần hiển thị.")
        return 0

    print("\n===== WHISPERX CĂN CHỈNH =====")
    print("Thiết bị: CPU")
    print("Ngôn ngữ: Vietnamese")
    print("Lần đầu chạy có thể tải file kiến trúc model nhỏ.")

    import torch
    import whisperx

    torch.set_num_threads(4)
    audio = whisperx.load_audio(str(audio_path))
    audio_duration = len(audio) / 16000.0

    model, metadata = load_vietnamese_align_model(device="cpu")

    aligned_ranges = [None] * len(cleaned)
    aligned_count = 0
    fallback_count = 0
    exception_count = 0
    retry_count = 0
    context_attempt_count = 0

    alignment_groups = build_alignment_groups(cleaned)
    for group in alignment_groups:
        group["_cue_texts"] = [cue["text"] for cue in cleaned]

    print(f"Số cụm âm thanh đưa vào WhisperX: {len(alignment_groups)}")
    print("Chiến lược: căn cụm có ngữ cảnh ±1,5/±3 giây; cụm lỗi tự chia nhỏ theo cue để cứu từng phần.")
    print("Kiểm tra độ lệch timestamp để tránh bắt nhầm câu lặp ở vùng âm thanh lân cận.")

    alignment_logger = logging.getLogger("whisperx.alignment")
    backtrack_filter = _SuppressRecoverableBacktrackWarning()
    alignment_logger.addFilter(backtrack_filter)
    final_failed_indexes = []
    split_attempt_count = 0
    split_rescued_count = 0
    wide_rescued_count = 0

    def attempt_alignment(group, pad_seconds):
        nonlocal context_attempt_count, retry_count, exception_count
        base_start = min(audio_duration, max(0.0, float(group["start"])))
        base_end = min(audio_duration, max(0.0, float(group["end"])))
        align_text = group.get("text", "")
        if not align_text or base_end <= base_start:
            return None

        window_start, window_end = build_audio_context_window(
            base_start, base_end, audio_duration, pad_seconds=pad_seconds
        )
        if pad_seconds <= 1.5:
            context_attempt_count += 1
        else:
            retry_count += 1

        try:
            segment = {
                "start": window_start,
                "end": window_end,
                "text": align_text,
            }
            result = whisperx.align(
                [segment], model, metadata, audio,
                device="cpu", return_char_alignments=False,
            )
            mapped = distribute_group_word_times(
                group, result.get("word_segments", [])
            )
            max_drift = 1.75 if pad_seconds <= 1.5 else 3.25
            if validate_group_alignment(
                mapped, group, cleaned, window_start, window_end,
                max_cue_drift=max_drift,
            ):
                return mapped
            return None
        except Exception as error:
            exception_count += 1
            if exception_count <= 5:
                indexes = group.get("member_indices", [])
                label = f"cue {indexes[0] + 1}" if indexes else "cụm không rõ"
                print(
                    f"[WARN] Lỗi căn {label}: "
                    f"{type(error).__name__}: {error}"
                )
            return None

    try:
        for group_index, group in enumerate(alignment_groups):
            accepted_map, failed_indexes, recovery_stats = align_group_with_recovery(
                group, cleaned, attempt_alignment
            )
            split_attempt_count += recovery_stats["split_attempts"]
            split_rescued_count += recovery_stats["split_rescued_cues"]
            wide_rescued_count += recovery_stats["wide_rescued_cues"]

            for cue_index, cue_range in accepted_map.items():
                start = max(0.0, float(cue_range[0]))
                end = min(audio_duration, max(start, float(cue_range[1])))
                aligned_ranges[cue_index] = (start, end)
                aligned_count += 1

            for cue_index in failed_indexes:
                cue = cleaned[cue_index]
                start = min(audio_duration, max(0.0, float(cue["start"])))
                end = min(audio_duration, max(start, float(cue["end"])))
                aligned_ranges[cue_index] = (start, end)
                fallback_count += 1
                final_failed_indexes.append(cue_index)

            if (group_index + 1) % 20 == 0 or group_index + 1 == len(alignment_groups):
                print(f"Tiến độ căn chỉnh: {group_index + 1}/{len(alignment_groups)} cụm")
    finally:
        alignment_logger.removeFilter(backtrack_filter)

    if final_failed_indexes:
        for cue_index in final_failed_indexes[:20]:
            print(
                f"[WARN] Không thể căn cue {cue_index + 1}: "
                f"{cleaned[cue_index]['text']!r}; giữ timestamp gốc."
            )
        if len(final_failed_indexes) > 20:
            print(
                f"[WARN] Còn {len(final_failed_indexes) - 20} cue không căn được; "
                "đều đã giữ timestamp gốc."
            )

    # Defensive fallback for any source cue skipped by empty alignment text.
    for cue_index, cue_range in enumerate(aligned_ranges):
        if cue_range is None:
            cue = cleaned[cue_index]
            start = min(audio_duration, max(0.0, float(cue["start"])))
            end = min(audio_duration, max(start, float(cue["end"])))
            aligned_ranges[cue_index] = (start, end)
            fallback_count += 1

    del model

    # Reassemble the original display groups from the individual aligned
    # source cues. Thus visual subtitle grouping stays unchanged.
    output_cues = []
    for group in display_cues:
        member_indexes = group.get("_member_indices", [])
        member_ranges = [aligned_ranges[i] for i in member_indexes if i < len(aligned_ranges)]
        if member_ranges:
            start = min(item[0] for item in member_ranges)
            end = max(item[1] for item in member_ranges)
        else:
            start = float(group["start"])
            end = float(group["end"])
        output_cues.append({
            "start": max(0.0, start),
            "end": max(start + 0.05, end),
            "text": group["text"],
        })

    output_cues.sort(key=lambda cue: cue["start"])
    last_end = 0.0
    for cue in output_cues:
        if cue["start"] < last_end:
            cue["start"] = last_end
        if cue["end"] <= cue["start"]:
            cue["end"] = cue["start"] + 0.15
        cue["end"] = min(cue["end"], audio_duration)
        if cue["end"] <= cue["start"]:
            cue["start"] = max(0.0, cue["end"] - 0.05)
        last_end = cue["end"]

    write_vtt(output_cues, output_vtt)

    total = len(cleaned)
    success_rate = (aligned_count / total * 100.0) if total else 100.0
    print("\n===== KẾT QUẢ CĂN CHỈNH =====")
    print("Đoạn nguồn đã căn chỉnh:", aligned_count)
    print("Đoạn giữ timestamp gốc:", fallback_count)
    print("Số lượt căn chỉnh có ngữ cảnh ±1,5 giây:", context_attempt_count)
    print("Số lượt thử mở rộng lên ±3 giây:", retry_count)
    print("Số cụm phải chia nhỏ sau khi thất bại:", split_attempt_count)
    print("Số cue được căn lại sau khi chia nhỏ:", split_rescued_count)
    print("Số cue được cứu bằng cửa sổ mở rộng:", wide_rescued_count)
    print("Lỗi ngoại lệ trong align:", exception_count)
    print(f"Tỷ lệ căn chỉnh thành công: {success_rate:.1f}%")
    if aligned_count == 0:
        print("[WARN] Không có đoạn nào được căn; VTT dùng timestamp gốc.")
    elif fallback_count:
        print("[WARN] Một số đoạn không căn được; đã giữ timestamp gốc cho các đoạn đó.")
    print("[OK] VTT:", output_vtt)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n[STOP] Đã nhận Ctrl+C.")
        sys.exit(130)
    except Exception as error:
        import traceback
        print("\n[ERROR]", error)
        traceback.print_exc()
        sys.exit(1)
