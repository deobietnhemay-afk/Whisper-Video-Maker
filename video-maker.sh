#!/usr/bin/env bash

DIR="$HOME/Whisper"
DOWNLOADS="$HOME/Downloads"
AUTO_CHECK_STATE="$DIR/.state/auto-check.enabled"
OFFLINE_STATE="$DIR/.state/offline.enabled"
MENU_NOTICE=""

# Offline mode is local and persistent. It blocks model/package network access.
if [[ -f "$OFFLINE_STATE" ]] && [[ "$(<"$OFFLINE_STATE")" == "1" ]]; then
    export WHISPER_OFFLINE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PIP_NO_INDEX=1
fi

# Redraw the current menu in place instead of appending another menu below it.
# Only clear an interactive terminal; captured logs and scripted input stay intact.
clear_menu_screen() {
    if [[ -t 1 ]]; then
        printf '\033[2J\033[H'
    fi
}

# Keep operation output visible until the user is ready to return to a menu.
pause_before_menu() {
    local prompt="${1:-Nhấn Enter để quay lại menu...}"
    if [[ -t 0 ]]; then
        printf '\n'
        read -r -p "$prompt" _ || true
    fi
}

# Auto Checker is ON by default. The maintenance menu can persistently disable it.
auto_checker_is_enabled() {
    local saved="1"
    if [[ -f "$AUTO_CHECK_STATE" ]]; then
        IFS= read -r saved < "$AUTO_CHECK_STATE" || saved="1"
    fi
    [[ "$saved" != "0" ]]
}

# Read-only preflight on launch. If disabled in Maintenance, skip it completely.
if [[ "${WHISPER_SKIP_AUTO_SETUP:-0}" != "1" ]] && auto_checker_is_enabled; then
    if [[ -f "$DIR/updater.sh" ]]; then
        echo
        echo "===== KIỂM TRA THÀNH PHẦN WHISPER ====="
        if ! bash "$DIR/updater.sh" --quick-check; then
            echo
            if [[ "${WHISPER_OFFLINE:-0}" == "1" ]]; then
                echo "[ERROR] Offline Mode đang bật nhưng thiếu thành phần/model trong cache."
                echo "Tắt Offline Mode trong Bảo trì hoặc bổ sung cache trước khi chạy."
                exit 1
            fi
            echo "[SETUP] Phát hiện thành phần còn thiếu hoặc chưa hợp lệ."
            echo "[SETUP] Mở trình tự cài đặt; chỉ cài phần thiếu, không xóa môi trường hiện có."
            if ! bash "$DIR/updater.sh"; then
                echo "[ERROR] Thiết lập chưa hoàn tất. Whisper Video Maker sẽ không khởi chạy."
                exit 1
            fi
        fi
    fi
elif [[ "${WHISPER_SKIP_AUTO_SETUP:-0}" != "1" ]]; then
    echo "[QUICK-CHECK] Auto Checker đang TẮT trong Bảo trì."
fi

MP3_DIR="$HOME/Videos/bán thành phẩm mp3"
VTT_DIR="$HOME/Videos/bán thành phẩm vtt"
OLD_VTT_DIR="$HOME/Videos/file vtt để tạo chữ"
VERSION_FILE="$DIR/VERSION"

LOG_DIR="$DIR/logs"

project_version() {
    local version="unknown"
    if [[ -f "$VERSION_FILE" ]]; then
        IFS= read -r version < "$VERSION_FILE" || version="unknown"
    fi
    printf '%s' "$version"
}

mkdir -p "$MP3_DIR" "$VTT_DIR"

SELECTED=""
SELECTED_FILES=()
MATCHED_VTT=""

pick_file() {
    local title="$1"
    local pattern="$2"
    shift 2

    local -a files=()
    local -a groups=()

    local d f group choice previous=""
    local i

    for d in "$@"; do
        [[ -d "$d" ]] || continue

        case "$d" in
            "$MP3_DIR"|"$VTT_DIR")
                group="BÁN THÀNH PHẨM"
                ;;
            "$DOWNLOADS")
                group="MỤC TẢI"
                ;;
            "$OLD_VTT_DIR")
                group="VTT CŨ"
                ;;
            *)
                group="$(basename -- "$d")"
                ;;
        esac

        while IFS= read -r -d '' f; do
            files+=("$f")
            groups+=("$group")
        done < <(
            find "$d" -maxdepth 1 -type f -iname "$pattern" -print0 |
                sort -z
        )
    done

    clear_menu_screen

    if (( ${#files[@]} == 0 )); then
        echo "Không tìm thấy file: $pattern"
        return 1
    fi

    echo
    echo "===== $title ====="

    for i in "${!files[@]}"; do
        if [[ "${groups[$i]}" != "$previous" ]]; then
            echo
            echo "${groups[$i]}"
            previous="${groups[$i]}"
        fi

        printf '%d) %s\n' "$((i + 1))" "$(basename -- "${files[$i]}")"
    done

    echo
    read -r -p "Chọn số: " choice || return 1

    if ! [[ "$choice" =~ ^[0-9]+$ ]] ||
       (( choice < 1 || choice > ${#files[@]} )); then
        echo "Lựa chọn không hợp lệ."
        return 1
    fi

    SELECTED="${files[$((choice - 1))]}"
}

pick_multiple_files() {
    local title="$1"
    local pattern="$2"
    shift 2

    local -a files=()
    local -a groups=()
    local d f group previous="" choice
    local i index number
    local -a requested=()
    local -A seen=()

    SELECTED_FILES=()

    for d in "$@"; do
        [[ -d "$d" ]] || continue

        case "$d" in
            "$MP3_DIR"|"$VTT_DIR") group="BÁN THÀNH PHẨM" ;;
            "$DOWNLOADS") group="MỤC TẢI" ;;
            "$OLD_VTT_DIR") group="VTT CŨ" ;;
            *) group="$(basename -- "$d")" ;;
        esac

        while IFS= read -r -d '' f; do
            files+=("$f")
            groups+=("$group")
        done < <(find "$d" -maxdepth 1 -type f -iname "$pattern" -print0 | sort -z)
    done

    clear_menu_screen

    if (( ${#files[@]} < 2 )); then
        echo "Cần ít nhất 2 file MP3 để ghép nhiều."
        return 1
    fi

    echo
    echo "===== $title ====="

    for i in "${!files[@]}"; do
        if [[ "${groups[$i]}" != "$previous" ]]; then
            echo
            echo "${groups[$i]}"
            previous="${groups[$i]}"
        fi
        printf '%d) %s\n' "$((i + 1))" "$(basename -- "${files[$i]}")"
    done

    echo
    echo "Nhập các số cần ghép, phân cách bằng dấu phẩy hoặc khoảng trắng."
    read -r -p "Ví dụ 1,2,3: " choice || return 1
    choice="${choice//,/ }"
    read -r -a requested <<< "$choice"

    if (( ${#requested[@]} < 2 )); then
        echo "Bạn cần chọn ít nhất 2 file."
        return 1
    fi

    for index in "${requested[@]}"; do
        if ! [[ "$index" =~ ^[0-9]+$ ]]; then
            echo "Số lựa chọn không hợp lệ: $index"
            return 1
        fi
        number=$((10#$index))
        if (( number < 1 || number > ${#files[@]} )); then
            echo "Số lựa chọn nằm ngoài danh sách: $index"
            return 1
        fi
        if [[ -n "${seen[$number]+x}" ]]; then
            echo "Bạn đã chọn trùng file số $number."
            return 1
        fi
        seen[$number]=1
        SELECTED_FILES+=("${files[$((number - 1))]}")
    done
}

find_matching_vtt() {
    local mp3="$1"
    local stem directory file base
    local -a search_dirs=()
    local -a matches=()

    stem="$(basename -- "${mp3%.*}")"

    case "$mp3" in
        "$MP3_DIR"/*) search_dirs=("$VTT_DIR" "$DOWNLOADS" "$OLD_VTT_DIR") ;;
        "$DOWNLOADS"/*) search_dirs=("$DOWNLOADS" "$VTT_DIR" "$OLD_VTT_DIR") ;;
        *) search_dirs=("$VTT_DIR" "$DOWNLOADS" "$OLD_VTT_DIR") ;;
    esac

    for directory in "${search_dirs[@]}"; do
        [[ -d "$directory" ]] || continue
        matches=()
        while IFS= read -r -d '' file; do
            base="$(basename -- "$file")"
            if [[ "${base,,}" == "${stem,,}.vtt" ]]; then
                matches+=("$file")
            fi
        done < <(find "$directory" -maxdepth 1 -type f -iname '*.vtt' -print0)

        if (( ${#matches[@]} > 1 )); then
            echo "Có nhiều VTT cùng tên '$stem.vtt' trong: $directory" >&2
            return 2
        fi
        if (( ${#matches[@]} == 1 )); then
            MATCHED_VTT="${matches[0]}"
            return 0
        fi
    done

    echo "Không tìm thấy VTT tương ứng với: $(basename -- "$mp3")" >&2
    return 1
}

start_mode1() {
    pick_file "CHỌN MP4" "*.mp4" "$DOWNLOADS" || return 1

    local source="$SELECTED"
    local number=1
    while [[ -e "$MP3_DIR/$number.mp3" || -e "$VTT_DIR/$number.vtt" ]]; do
        ((number++))
    done

    local final_mp3="$MP3_DIR/$number.mp3"
    local final_vtt="$VTT_DIR/$number.vtt"

    echo
    echo "===== CHẾ ĐỘ 1: MP4 -> MP3 + VTT ====="
    echo "MP4: $(basename -- "$source")"
    echo "MP4 gốc được giữ nguyên."
    echo "Log: $LOG_DIR"
    echo
    echo "===== BẮT ĐẦU XỬ LÝ TRỰC TIẾP ====="
    echo

    if env PYTHONUNBUFFERED=1 bash "$DIR/mode1-worker.sh" \
        "$source" "$final_mp3" "$final_vtt"; then
        echo
        echo "===== CHẾ ĐỘ 1 HOÀN TẤT ====="
    else
        local status=$?
        echo
        echo "===== CHẾ ĐỘ 1 THẤT BẠI (mã lỗi: $status) ====="
        return "$status"
    fi
}

start_mode2_single() {
    pick_file "CHỌN MP3" "*.mp3" "$MP3_DIR" "$DOWNLOADS" || return 1
    local mp3="$SELECTED"

    # Giữ nguyên cách chọn VTT riêng của chế độ ghép một cặp.
    pick_file "CHỌN VTT" "*.vtt" \
        "$VTT_DIR" "$DOWNLOADS" "$OLD_VTT_DIR" || return 1
    local vtt="$SELECTED"

    local answer

    clear_menu_screen
    echo
    echo "MP3: $(basename -- "$mp3")"
    echo "VTT: $(basename -- "$vtt")"
    echo
    echo "CẢ HAI FILE ĐƯỢC CHỌN SẼ BỊ XÓA"
    echo "chỉ sau khi MP4 hoàn thành và kiểm tra thành công."

    read -r -p "Bắt đầu? [y/N] " answer || return 1

    [[ "$answer" =~ ^[Yy]$ ]] || {
        echo "Đã hủy. Không xóa file."
        return 0
    }

    echo
    echo "===== CHẾ ĐỘ 2: MP3 + VTT -> MP4 ====="
    echo "Log: $LOG_DIR"
    echo
    echo "===== BẮT ĐẦU XỬ LÝ TRỰC TIẾP ====="
    echo

    if env PYTHONUNBUFFERED=1 bash "$DIR/mode2-worker.sh" "$mp3" "$vtt"; then
        echo
        echo "===== CHẾ ĐỘ 2 HOÀN TẤT ====="
    else
        local status=$?
        echo
        echo "===== CHẾ ĐỘ 2 THẤT BẠI (mã lỗi: $status) ====="
        return "$status"
    fi
}

start_mode2_multi() {
    local mp3 answer
    local -a matched_vtts=()
    local -A used_vtts=()

    pick_multiple_files "CHỌN NHIỀU MP3" "*.mp3" "$MP3_DIR" "$DOWNLOADS" || return 1

    for mp3 in "${SELECTED_FILES[@]}"; do
        if ! find_matching_vtt "$mp3"; then
            echo "Đã hủy ghép. Không file nào bị xóa."
            return 1
        fi
        if [[ -n "${used_vtts[$MATCHED_VTT]+x}" ]]; then
            echo "Một VTT đang được ghép với nhiều MP3: $MATCHED_VTT"
            echo "Đã hủy ghép. Không file nào bị xóa."
            return 1
        fi
        used_vtts[$MATCHED_VTT]=1
        matched_vtts+=("$MATCHED_VTT")
    done

    clear_menu_screen
    echo
    echo "===== DANH SÁCH CẶP SẼ GHÉP ====="
    for i in "${!SELECTED_FILES[@]}"; do
        printf '%02d. %s  +  %s\n' \
            "$((i + 1))" \
            "$(basename -- "${SELECTED_FILES[$i]}")" \
            "$(basename -- "${matched_vtts[$i]}")"
    done
    echo
    echo "Thứ tự ghép đúng theo thứ tự số bạn đã nhập."
    echo "Các file MP3/VTT gốc sẽ được giữ nguyên sau khi ghép."

    read -r -p "Bắt đầu ghép? [y/N] " answer || return 1
    [[ "$answer" =~ ^[Yy]$ ]] || {
        echo "Đã hủy. Không xóa file."
        return 0
    }

    echo
    echo "===== CHẾ ĐỘ 2.2: GHÉP NHIỀU CẶP -> MỘT MP4 ====="
    echo

    if env PYTHONUNBUFFERED=1 bash "$DIR/mode2-multi-worker.sh" \
        "${#SELECTED_FILES[@]}" "${SELECTED_FILES[@]}" "${matched_vtts[@]}"; then
        echo
        echo "===== GHÉP NHIỀU HOÀN TẤT ====="
    else
        local status=$?
        echo
        echo "===== GHÉP NHIỀU THẤT BẠI (mã lỗi: $status) ====="
        return "$status"
    fi
}

toggle_auto_checker() {
    local current="1" next tmp
    if [[ -f "$AUTO_CHECK_STATE" ]]; then
        IFS= read -r current < "$AUTO_CHECK_STATE" || current="1"
    fi
    if [[ "$current" == "0" ]]; then
        next="1"
    else
        next="0"
    fi

    mkdir -p "$DIR/.state" || return 1
    tmp="$AUTO_CHECK_STATE.tmp.$$"
    (umask 077; printf '%s\n' "$next" > "$tmp") || {
        rm -f -- "$tmp"
        echo "[ERROR] Không lưu được trạng thái Auto Checker."
        return 1
    }
    mv -f -- "$tmp" "$AUTO_CHECK_STATE" || {
        rm -f -- "$tmp"
        echo "[ERROR] Không cập nhật được trạng thái Auto Checker."
        return 1
    }

    if [[ "$next" == "1" ]]; then
        echo "[OK] Auto Checker đã BẬT. Sẽ kiểm tra dependency/model ở lần mở tiếp theo."
    else
        echo "[OK] Auto Checker đã TẮT. Lần mở tiếp theo sẽ bỏ qua quick-check và auto-setup."
    fi
}

show_user_guide() {
    local guide="$DIR/docs/HUONG_DAN_SU_DUNG_VI.md"
    local viewer="$DIR/tools/guide_viewer.py"
    clear_menu_screen

    if [[ ! -f "$guide" ]]; then
        echo "[ERROR] Không tìm thấy tài liệu hướng dẫn: $guide"
        pause_before_menu "Nhấn Enter để quay lại menu chính..."
        return 1
    fi

    if [[ -f "$viewer" ]] && command -v python3 >/dev/null 2>&1; then
        python3 "$viewer" "$guide"
    else
        echo "[WARN] Trình xem theo trang chưa có; hiển thị toàn bộ hướng dẫn."
        cat -- "$guide"
        pause_before_menu "Nhấn Enter để quay lại menu chính..."
    fi
}

start_project_updater() {
    if [[ "${WHISPER_OFFLINE:-0}" == "1" ]]; then
        MENU_NOTICE="[BLOCKED] Offline Mode đang bật; tắt Offline Mode trước khi tải/cài bản cập nhật."
        return 1
    fi
    local python="$DIR/whisperx-venv/bin/python"
    [[ -x "$python" ]] || python="$(command -v python3 || true)"
    [[ -n "$python" ]] || {
        MENU_NOTICE="[ERROR] Không tìm thấy Python để chạy Updater."
        return 1
    }

    while true; do
        clear_menu_screen
        if [[ -n "$MENU_NOTICE" ]]; then
            printf '%s\n\n' "$MENU_NOTICE"
            MENU_NOTICE=""
        fi
        echo "=========================================="
        echo "          WHISPER PROJECT UPDATER"
        echo "=========================================="
        echo "Phiên bản hiện tại: v$(project_version)"
        echo
        echo "1) Cài bản cập nhật trong Downloads"
        echo "2) Khôi phục bản cập nhật gần nhất"
        echo "0) Quay lại Bảo trì"
        echo

        local choice status archive
        local -a updates=()
        read -r -p "Chọn: " choice || return 0
        case "$choice" in
            1)
                updates=()
                local candidate
                for candidate in "$DOWNLOADS"/Whisper-v*-updater.zip "$DOWNLOADS"/Whisper-v*-update.zip; do
                    [[ -f "$candidate" ]] || continue
                    [[ "$(basename -- "$candidate")" =~ ^Whisper-v[0-9]+\.[0-9]+-(updater|update)\.zip$ ]] || continue
                    updates+=("$candidate")
                done
                clear_menu_screen
                echo "===== GÓI CẬP NHẬT TRONG DOWNLOADS ====="
                if (( ${#updates[@]} == 0 )); then
                    echo "Chưa tìm thấy gói cập nhật hợp lệ."
                    echo "Đặt file theo mẫu: Whisper-vx.x-updater.zip (không khóa số phiên bản)."
                    echo "Gói phải có manifest tương thích với phiên bản hiện tại; có thể dùng để quay về bản cũ."
                    pause_before_menu "Nhấn Enter để quay lại Updater..."
                    continue
                fi
                local i
                for i in "${!updates[@]}"; do
                    printf '%d) %s\n' "$((i + 1))" "$(basename -- "${updates[$i]}")"
                done
                echo
                read -r -p "Chọn gói cập nhật: " choice || continue
                if ! [[ "$choice" =~ ^[0-9]+$ ]] || (( choice < 1 || choice > ${#updates[@]} )); then
                    MENU_NOTICE="[WARN] Lựa chọn gói cập nhật không hợp lệ."
                    continue
                fi
                archive="${updates[$((choice - 1))]}"
                echo
                echo "Đang kiểm tra và áp dụng gói cập nhật..."
                echo "Lưu ý: ZIP đã chọn sẽ tự xóa sau lần thử, kể cả khi gói lỗi hoặc bị từ chối."
                status=0
                "$python" "$DIR/setup/project_updater.py" apply "$archive" || status=$?
                if (( status == 0 )); then
                    MENU_NOTICE="[OK] Cập nhật hoàn tất. Phiên bản hiện tại: v$(project_version). Nên thoát và mở lại Whisper."
                else
                    MENU_NOTICE="[WARN] Cập nhật không được áp dụng (mã lỗi: $status). ZIP đã chọn đã được xử lý/xóa theo chính sách dọn gói."
                fi
                pause_before_menu "Nhấn Enter để quay lại Updater..."
                ;;
            2)
                status=0
                "$python" "$DIR/setup/project_updater.py" rollback || status=$?
                if (( status == 0 )); then
                    MENU_NOTICE="[OK] Rollback hoàn tất về v$(project_version). Nên thoát và mở lại Whisper."
                else
                    MENU_NOTICE="[WARN] Không thể rollback (mã lỗi: $status)."
                fi
                pause_before_menu "Nhấn Enter để quay lại Updater..."
                ;;
            0)
                return 0
                ;;
            *)
                MENU_NOTICE="[WARN] Lựa chọn không hợp lệ."
                ;;
        esac
    done
}


run_manual_auto_setup() {
    clear_menu_screen
    echo "=========================================="
    echo "       AUTO SETUP — THIẾT LẬP THỦ CÔNG"
    echo "=========================================="
    echo "Chức năng này chạy độc lập với Auto Checker."
    echo "Auto Checker đang TẮT vẫn có thể dùng Auto Setup tại đây."
    echo
    local status=0
    if [[ "${WHISPER_OFFLINE:-0}" == "1" ]]; then
        echo "[OFFLINE] Offline Mode đang bật. Chỉ kiểm tra thành phần local; không tải hoặc cài qua mạng."
        bash "$DIR/updater.sh" --check || status=$?
    else
        echo "[SETUP] Kiểm tra và chỉ cài/tải những thành phần còn thiếu."
        bash "$DIR/updater.sh" || status=$?
    fi

    if (( status == 0 )); then
        MENU_NOTICE="[OK] Auto Setup hoàn tất hoặc xác minh môi trường thành công."
    else
        MENU_NOTICE="[WARN] Auto Setup chưa hoàn tất (mã lỗi: $status). Xem chi tiết ở trên."
    fi
    pause_before_menu "Nhấn Enter để quay lại Bảo trì..."
}

run_feature_manager() {
    local python="$DIR/whisperx-venv/bin/python"
    [[ -x "$python" ]] || python="$(command -v python3 || true)"
    [[ -n "$python" ]] || return 1
    env WHISPER_OFFLINE="${WHISPER_OFFLINE:-0}" "$python" "$DIR/setup/feature_manager.py" menu
    if [[ -f "$OFFLINE_STATE" ]] && [[ "$(<"$OFFLINE_STATE")" == "1" ]]; then
        export WHISPER_OFFLINE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PIP_NO_INDEX=1
    else
        unset WHISPER_OFFLINE HF_HUB_OFFLINE TRANSFORMERS_OFFLINE PIP_NO_INDEX || true
    fi
}

start_batch_queue() {
    while true; do
        clear_menu_screen
        echo "=========================================="
        echo "             BATCH QUEUE"
        echo "=========================================="
        echo "1) Nhiều MP4 → MP3 + VTT (mỗi MP4 tạo 1 cặp riêng)"
        echo "   Dùng khi muốn tách phụ đề cho nhiều video; MP4 gốc được giữ."
        echo "2) Nhiều cặp MP3 + VTT → nhiều MP4 riêng"
        echo "   Mỗi cặp tạo 1 MP4; KHÔNG nối các bài thành một video."
        echo "0) Quay lại menu chính"
        echo
        local choice source number final_mp3 final_vtt status=0 total=0 failed=0 answer i
        local -a queue=() vtts=()
        read -r -p "Chọn: " choice || return 0
        case "$choice" in
            1)
                pick_multiple_files "CHỌN NHIỀU MP4" "*.mp4" "$DOWNLOADS" || {
                    pause_before_menu; continue;
                }
                queue=("${SELECTED_FILES[@]}")
                clear_menu_screen
                echo "===== BATCH MODE 1: ${#queue[@]} VIDEO ====="
                printf 'Sẽ xử lý lần lượt %d MP4. File MP4 gốc được giữ nguyên.\n' "${#queue[@]}"
                if ! { read -r -p "Bắt đầu hàng đợi? [y/N] " answer && [[ "$answer" =~ ^[Yy]$ ]]; }; then
                    echo "Đã hủy hàng đợi."
                    pause_before_menu
                    continue
                fi
                for source in "${queue[@]}"; do
                    number=1
                    while [[ -e "$MP3_DIR/$number.mp3" || -e "$VTT_DIR/$number.vtt" ]]; do ((number++)); done
                    final_mp3="$MP3_DIR/$number.mp3"
                    final_vtt="$VTT_DIR/$number.vtt"
                    echo
                    echo "[$((total + 1))/${#queue[@]}] $(basename -- "$source") → $number.mp3 / $number.vtt"
                    if env PYTHONUNBUFFERED=1 bash "$DIR/mode1-worker.sh" "$source" "$final_mp3" "$final_vtt"; then
                        echo "[OK] Hoàn tất: $number.mp3 + $number.vtt"
                    else
                        status=$?
                        failed=$((failed + 1))
                        echo "[FAIL] $(basename -- "$source") (mã $status)"
                    fi
                    total=$((total + 1))
                done
                echo
                echo "===== BATCH KẾT THÚC: $((total - failed))/$total THÀNH CÔNG ====="
                pause_before_menu
                ;;
            2)
                pick_multiple_files "CHỌN NHIỀU MP3" "*.mp3" "$MP3_DIR" "$DOWNLOADS" || {
                    pause_before_menu; continue;
                }
                queue=("${SELECTED_FILES[@]}")
                vtts=()
                local -A seen_batch_vtt=()
                local pair_ok=1
                for source in "${queue[@]}"; do
                    if ! find_matching_vtt "$source"; then pair_ok=0; break; fi
                    if [[ -n "${seen_batch_vtt[$MATCHED_VTT]+x}" ]]; then
                        echo "[ERROR] VTT bị ghép trùng: $MATCHED_VTT"
                        pair_ok=0; break
                    fi
                    seen_batch_vtt[$MATCHED_VTT]=1
                    vtts+=("$MATCHED_VTT")
                done
                if (( pair_ok == 0 )); then
                    echo "Batch bị hủy; file nguồn được giữ nguyên."
                    pause_before_menu; continue
                fi
                clear_menu_screen
                echo "===== BATCH MODE 2: ${#queue[@]} CẶP ====="
                for source in "${queue[@]}"; do
                    echo " - $(basename -- "$source")"
                done
                echo "File nguồn được giữ nguyên trong Batch Queue."
                if ! { read -r -p "Bắt đầu? [y/N] " answer && [[ "$answer" =~ ^[Yy]$ ]]; }; then
                    echo "Đã hủy."; pause_before_menu; continue
                fi
                total=0; failed=0
                for i in "${!queue[@]}"; do
                    source="${queue[$i]}"
                    echo
                    echo "[$((i + 1))/${#queue[@]}] $(basename -- "$source") + $(basename -- "${vtts[$i]}")"
                    if WHISPER_KEEP_INPUTS=1 env PYTHONUNBUFFERED=1 bash "$DIR/mode2-worker.sh" "$source" "${vtts[$i]}"; then
                        echo "[OK] Cặp hoàn tất."
                    else
                        status=$?; failed=$((failed + 1))
                        echo "[FAIL] Cặp thất bại (mã $status)."
                    fi
                    total=$((total + 1))
                done
                echo
                echo "===== BATCH KẾT THÚC: $((total - failed))/$total THÀNH CÔNG ====="
                pause_before_menu
                ;;
            0) return 0 ;;
            *) MENU_NOTICE="[WARN] Lựa chọn không hợp lệ." ;;
        esac
    done
}

start_maintenance() {
    local python="$DIR/whisperx-venv/bin/python"
    [[ -x "$python" ]] || python="$(command -v python3 || true)"
    [[ -n "$python" ]] || {
        echo "[ERROR] Không tìm thấy Python để mở công cụ bảo trì."
        pause_before_menu
        return 1
    }

    while true; do
        local auto_status="BẬT"
        auto_checker_is_enabled || auto_status="TẮT"

        clear_menu_screen
        if [[ -n "$MENU_NOTICE" ]]; then
            printf '%s\n\n' "$MENU_NOTICE"
            MENU_NOTICE=""
        fi
        echo "=========================================="
        echo "       BẢO TRÌ HỆ THỐNG WHISPER"
        echo "=========================================="
        echo "Phiên bản: v$(project_version)"
        echo "1) Báo cáo dung lượng — chỉ xem, không xóa file"
        echo "2) Dọn file tạm cũ — có xác nhận, không đụng media/model/venv"
        echo "3) Kiểm tra dependency — so phiên bản đang cài với snapshot"
        echo "4) Tạo snapshot lần đầu — lưu mốc phiên bản đang chạy ổn"
        echo "5) Cập nhật snapshot — thay mốc sau khi bạn xác nhận môi trường mới ổn"
        echo "6) Khôi phục dependency — cài lại phiên bản trong snapshot"
        echo "7) Auto Checker: $auto_status — kiểm tra tự động khi mở app"
        echo "8) Updater — cài ZIP cập nhật nhỏ từ Downloads hoặc rollback"
        echo "9) Auto Setup — kiểm tra/cài thành phần còn thiếu (độc lập Auto Checker)"
        echo "10) Công cụ nâng cao — âm thanh, model, xuất video, offline, profile"
        echo "0) Quay lại menu chính"
        echo

        local choice
        read -r -p "Chọn: " choice || return 0
        case "$choice" in
            1)
                "$python" "$DIR/setup/disk_manager.py" --report
                pause_before_menu "Nhấn Enter để quay lại Bảo trì..."
                ;;
            2)
                "$python" "$DIR/setup/disk_manager.py" --clean
                pause_before_menu "Nhấn Enter để quay lại Bảo trì..."
                ;;
            3)
                "$python" "$DIR/setup/dependency_manager.py" --report
                pause_before_menu "Nhấn Enter để quay lại Bảo trì..."
                ;;
            4)
                "$python" "$DIR/setup/dependency_manager.py" --capture
                pause_before_menu "Nhấn Enter để quay lại Bảo trì..."
                ;;
            5)
                "$python" "$DIR/setup/dependency_manager.py" --refresh
                pause_before_menu "Nhấn Enter để quay lại Bảo trì..."
                ;;
            6)
                "$python" "$DIR/setup/dependency_manager.py" --restore
                pause_before_menu "Nhấn Enter để quay lại Bảo trì..."
                ;;
            7)
                toggle_auto_checker >/dev/null
                if auto_checker_is_enabled; then
                    MENU_NOTICE="[OK] Auto Checker đã BẬT. Sẽ kiểm tra ở lần mở tiếp theo."
                else
                    MENU_NOTICE="[OK] Auto Checker đã TẮT. Lần mở tiếp theo sẽ bỏ qua quick-check và auto-setup."
                fi
                ;;
            8)
                start_project_updater
                ;;
            9)
                run_manual_auto_setup
                ;;
            10)
                run_feature_manager
                pause_before_menu "Nhấn Enter để quay lại Bảo trì..."
                ;;
            0)
                return 0
                ;;
            *)
                MENU_NOTICE="[WARN] Lựa chọn không hợp lệ."
                ;;
        esac
    done
}

start_mode2() {
    while true; do
        clear_menu_screen
        if [[ -n "$MENU_NOTICE" ]]; then
            printf '%s\n\n' "$MENU_NOTICE"
            MENU_NOTICE=""
        fi
        echo "=========================================="
        echo "             CHẾ ĐỘ GHÉP VIDEO"
        echo "=========================================="
        echo
        echo "1) Một MP3 + một VTT → một MP4"
        echo "   File MP3/VTT đã chọn sẽ bị xóa sau khi MP4 xuất thành công."
        echo "2) Nhiều cặp MP3 + VTT → một MP4 dài duy nhất"
        echo "   Tự ghép theo tên; giữ nguyên toàn bộ MP3/VTT gốc."
        echo "0) Quay lại menu chính"
        echo

        local choice
        read -r -p "Chọn: " choice || return 0

        case "$choice" in
            1)
                start_mode2_single || true
                pause_before_menu "Nhấn Enter để quay lại Chế độ ghép video..."
                ;;
            2)
                start_mode2_multi || true
                pause_before_menu "Nhấn Enter để quay lại Chế độ ghép video..."
                ;;
            0)
                return 0
                ;;
            *)
                MENU_NOTICE="[WARN] Lựa chọn không hợp lệ."
                ;;
        esac
    done
}

while true; do
    clear_menu_screen
    if [[ -n "$MENU_NOTICE" ]]; then
        printf '%s\n\n' "$MENU_NOTICE"
        MENU_NOTICE=""
    fi

    echo "=========================================="
    echo "          WHISPER VIDEO MAKER"
    echo "=========================================="
    echo "Phiên bản: v$(project_version)"
    echo
    echo "1) MP4 → MP3 + VTT"
    echo "   Tách âm thanh và tạo phụ đề từ một video; MP4 gốc được giữ."
    echo "2) MP3 + VTT → MP4"
    echo "   Dựng một video hoặc nối nhiều bài thành một video dài."
    echo "3) Bảo trì (dung lượng / dependency)"
    echo "   Xem dung lượng, quản lý thư viện, Auto Checker và cập nhật."
    echo "4) Hàng đợi xử lý (Batch Queue)"
    echo "   Chạy nhiều việc lần lượt; mỗi đầu vào tạo đầu ra riêng."
    echo "5) Hướng dẫn sử dụng"
    echo "   Xem ví dụ chọn chế độ, giải thích từng công cụ và lưu ý xóa file."
    echo "0) Thoát"
    echo

    read -r -p "Chọn: " MODE || MODE=0

    case "$MODE" in
        1)
            start_mode1 || true
            pause_before_menu "Nhấn Enter để quay lại menu chính..."
            ;;
        2)
            start_mode2
            ;;
        3)
            start_maintenance
            ;;
        4)
            start_batch_queue
            ;;
        5)
            show_user_guide
            ;;
        0)
            echo "Đã thoát."
            break
            ;;
        *)
            MENU_NOTICE="[WARN] Lựa chọn không hợp lệ."
            ;;
    esac
done
