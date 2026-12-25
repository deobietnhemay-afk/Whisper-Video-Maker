#!/usr/bin/env python3
"""Linux dependency/model updater for Whisper Video Maker.

Uses only the Python standard library for its own startup. Installs missing
packages into the project's existing environments and never upgrades working
packages or deletes project data.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterable

CPU_TORCH_INDEX_DEFAULT = "https://download.pytorch.org/whl/cpu"
PYPI_RETRIES = "3"
PYPI_TIMEOUT = "30"


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if data.get("schema_version") != 1:
        raise ValueError("Unsupported updater config schema_version")
    return data


def read_os_release(path: Path = Path("/etc/os-release")) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in raw or raw.lstrip().startswith("#"):
            continue
        key, value = raw.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def version_tuple(value: str) -> tuple[int, ...] | None:
    match = re.match(r"^(\d+)(?:\.(\d+))?", str(value).strip())
    if not match:
        return None
    return tuple(int(part or 0) for part in match.groups())


def python_version_supported(version: tuple[int, int, int], minimum: str = "3.10",
                             maximum: str = "3.13") -> bool:
    low = version_tuple(minimum)
    high = version_tuple(maximum)
    if low is None or high is None:
        return False
    return version[:2] >= low[:2] and version[:2] <= high[:2]


def parse_python_version(executable: str) -> tuple[int, int, int] | None:
    try:
        result = subprocess.run(
            [executable, "-c", "import sys; print('.'.join(map(str, sys.version_info[:3])))"],
            capture_output=True, text=True, check=False, timeout=8,
        )
        if result.returncode != 0:
            return None
        parts = result.stdout.strip().split(".")
        if len(parts) != 3:
            return None
        return tuple(int(part) for part in parts)  # type: ignore[return-value]
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def choose_python(candidates: Iterable[str], minimum: str = "3.10",
                  maximum: str = "3.13") -> str | None:
    for candidate in candidates:
        resolved = shutil.which(candidate) or (candidate if Path(candidate).is_file() else None)
        if not resolved:
            continue
        version = parse_python_version(resolved)
        if version and python_version_supported(version, minimum, maximum):
            return str(resolved)
    return None


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def whisper_model_cache_status(model_name: str, cache_root: Path,
                               model_urls: dict[str, str]) -> tuple[bool, str]:
    url = model_urls.get(model_name)
    if not url:
        return False, f"Unknown Whisper model: {model_name}"
    filename = url.split("?", 1)[0].rsplit("/", 1)[-1]
    match = re.search(r"/([0-9a-f]{64})/", url)
    expected_hash = match.group(1) if match else None
    path = cache_root / filename
    if not path.is_file():
        return False, str(path)
    if expected_hash:
        actual_hash = sha256_file(path)
        if actual_hash != expected_hash:
            return False, f"Corrupt cache: {path}"
    elif path.stat().st_size == 0:
        return False, f"Empty cache: {path}"
    return True, str(path)


def alignment_cache_missing(cache_results: dict[str, bool], required: Iterable[str]) -> list[str]:
    return [name for name in required if not cache_results.get(name, False)]


def free_gb(path: Path) -> float:
    target = path
    while not target.exists() and target != target.parent:
        target = target.parent
    return shutil.disk_usage(target).free / (1024 ** 3)


def available_ram_gb() -> float | None:
    """Return available physical RAM on Linux, or None if it cannot be read."""
    try:
        page_size = os.sysconf("SC_PAGE_SIZE")
        available_pages = os.sysconf("SC_AVPHYS_PAGES")
        return (page_size * available_pages) / (1024 ** 3)
    except (AttributeError, OSError, ValueError):
        return None


def whisper_cache_dir(env: dict[str, str] | None = None) -> Path:
    env = env or os.environ
    base = env.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base).expanduser() / "whisper"


def huggingface_cache_dir(env: dict[str, str] | None = None) -> Path:
    env = env or os.environ
    if env.get("HF_HUB_CACHE"):
        return Path(env["HF_HUB_CACHE"]).expanduser()
    if env.get("HF_HOME"):
        return Path(env["HF_HOME"]).expanduser() / "hub"
    return Path(env.get("XDG_CACHE_HOME") or (Path.home() / ".cache")).expanduser() / "huggingface" / "hub"


def run_checked(command: list[str], *, env: dict[str, str] | None = None,
                cwd: Path | None = None) -> None:
    print("\n[RUN] " + " ".join(command), flush=True)
    subprocess.run(command, check=True, env=env, cwd=cwd)


class Updater:
    def __init__(self, project_dir: Path, config: dict[str, Any], *, yes: bool = False,
                 check_only: bool = False, skip_models: bool = False,
                 force_low_space: bool = False, quick_check: bool = False) -> None:
        self.project_dir = project_dir.resolve()
        self.config = config
        self.yes = yes
        self.quick_check = quick_check
        # Quick-check is strictly read-only and skips heavyweight model loading.
        self.check_only = check_only or quick_check
        self.skip_models = skip_models
        self.force_low_space = force_low_space
        self.minimum = config["python"]["minimum"]
        self.maximum = config["python"]["maximum"]
        self.alignment_env = self.project_dir / config["environments"]["alignment"]
        self.asr_env = self.project_dir / config["environments"]["asr"]
        self.system_python: str | None = None
        self.shared_env = False
        self.failed = False

    def say(self, message: str) -> None:
        print(message, flush=True)

    def ask(self, message: str, default: bool = True) -> bool:
        if self.yes:
            return True
        suffix = "[Y/n]" if default else "[y/N]"
        try:
            answer = input(f"{message} {suffix} ").strip().lower()
        except EOFError:
            return False
        if not answer:
            return default
        return answer in {"y", "yes", "c", "co", "có"}

    def confirm_low_space(self, message: str) -> bool:
        """Keep the disk-space guard active even when --yes is supplied."""
        if self.force_low_space:
            self.say("[OVERRIDE] Đã cho phép tiếp tục dù dung lượng thấp.")
            return True
        if self.yes:
            self.say(
                "[BLOCKED] --yes không bỏ qua bảo vệ dung lượng. "
                "Dùng --force-low-space nếu đã kiểm tra ổ đĩa."
            )
            return False
        return self.ask(message, default=False)

    def detect_platform(self) -> bool:
        info = read_os_release()
        distro = info.get("ID", "unknown").lower()
        like = info.get("ID_LIKE", "").lower().split()
        apt_available = shutil.which("apt-get") is not None
        self.say(f"Hệ điều hành: {info.get('PRETTY_NAME', platform.platform())}")
        if not apt_available or not ({"ubuntu", "debian", "linuxmint", "pop"} & ({distro} | set(like))):
            self.say("[ERROR] Updater bản này chỉ tự cài gói hệ thống trên Ubuntu/Debian và dẫn xuất dùng APT.")
            return False
        return True

    def sudo_prefix(self) -> list[str]:
        if os.geteuid() == 0:
            return []
        sudo = shutil.which("sudo")
        if not sudo:
            raise RuntimeError("Thiếu sudo. Hãy cài gói hệ thống bằng tài khoản quản trị.")
        run_checked([sudo, "-v"])
        return [sudo]

    def apt_package_installed(self, package: str) -> bool:
        if not shutil.which("dpkg-query"):
            return False
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${db:Status-Status}", package],
            capture_output=True, text=True, check=False,
        )
        return result.returncode == 0 and result.stdout.strip() == "installed"

    def system_packages_missing(self) -> list[str]:
        missing = [pkg for pkg in self.config["packages"]["system"]
                   if not self.apt_package_installed(pkg)]
        # A package can be registered as installed while its executable is absent
        # (for example after a partial/manual removal), so verify the commands too.
        binary_checks = {
            "ffmpeg": ("ffmpeg", "ffprobe"),
            "fontconfig": ("fc-match",),
            "util-linux": ("flock",),
        }
        for package, commands in binary_checks.items():
            if package in self.config["packages"]["system"] and any(
                shutil.which(command) is None for command in commands
            ) and package not in missing:
                missing.append(package)
        return missing

    def install_system_packages(self, missing: list[str]) -> bool:
        if not missing:
            self.say("[OK] Gói hệ thống đã đủ.")
            return True
        self.say("Thiếu gói hệ thống: " + ", ".join(missing))
        if self.check_only:
            return False
        if not self.ask("Cài các gói còn thiếu bằng APT?", default=True):
            self.say("Đã bỏ qua cài gói hệ thống.")
            return False
        prefix = self.sudo_prefix()
        try:
            run_checked(prefix + ["apt-get", "update"])
            run_checked(prefix + ["apt-get", "install", "-y", "--no-install-recommends"] + missing)
            binary_checks = {
                "ffmpeg": ("ffmpeg", "ffprobe"),
                "fontconfig": ("fc-match",),
                "util-linux": ("flock",),
            }
            broken_installed = [
                pkg for pkg, commands in binary_checks.items()
                if pkg in self.config["packages"]["system"]
                and self.apt_package_installed(pkg)
                and any(shutil.which(command) is None for command in commands)
            ]
            if broken_installed:
                run_checked(prefix + ["apt-get", "install", "--reinstall", "-y",
                                      "--no-install-recommends"] + broken_installed)
            return True
        except (subprocess.CalledProcessError, RuntimeError) as error:
            self.say(f"[ERROR] APT cài đặt thất bại: {error}")
            return False

    def verify_ffmpeg(self) -> bool:
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            self.say("[FAIL] Thiếu ffmpeg hoặc ffprobe.")
            return False
        filters = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True,
                                 text=True, check=False).stdout
        encoders = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True,
                                  text=True, check=False).stdout
        has_subtitles = re.search(r"\bsubtitles\b", filters) is not None
        has_x264 = re.search(r"\blibx264\b", encoders) is not None
        has_flock = shutil.which("flock") is not None
        if not (has_subtitles and has_x264 and has_flock):
            missing = []
            if not has_subtitles:
                missing.append("FFmpeg subtitles/libass")
            if not has_x264:
                missing.append("FFmpeg libx264")
            if not has_flock:
                missing.append("flock/util-linux")
            self.say("[FAIL] Thiếu: " + ", ".join(missing))
            return False
        self.say("[OK] FFmpeg, ffprobe, subtitles/libass, libx264 và flock.")
        return True

    def repair_ffmpeg_features(self) -> bool:
        """Offer a targeted APT reinstall if a custom FFmpeg lacks required features."""
        if self.check_only:
            return False
        if not self.ask(
            "FFmpeg thiếu subtitles/libass hoặc libx264. Thử cài lại gói ffmpeg từ APT?",
            default=True,
        ):
            return False
        try:
            prefix = self.sudo_prefix()
            run_checked(prefix + ["apt-get", "install", "--reinstall", "-y",
                                  "--no-install-recommends", "ffmpeg"])
        except (subprocess.CalledProcessError, RuntimeError) as error:
            self.say(f"[ERROR] Không thể cài lại FFmpeg: {error}")
            return False
        return self.verify_ffmpeg()

    def verify_fonts(self) -> bool:
        fc_match = shutil.which("fc-match")
        if not fc_match:
            self.say("[FAIL] Thiếu fontconfig/fc-match.")
            return False
        result = subprocess.run([fc_match, "-f", "%{file}", "DejaVu Sans:style=Bold"],
                                capture_output=True, text=True, check=False)
        path = result.stdout.strip()
        if result.returncode != 0 or not path or not Path(path).is_file():
            self.say("[FAIL] Không tìm thấy DejaVu Sans Bold.")
            return False
        self.say(f"[OK] Font: {path}")
        return True

    def find_python(self) -> str | None:
        candidates = ["python3"] + list(self.config["python"].get("preferred", []))
        env_python = self.alignment_env / "bin" / "python"
        if env_python.is_file():
            version = parse_python_version(str(env_python))
            if version and python_version_supported(version, self.minimum, self.maximum):
                return str(env_python)
        selected = choose_python(candidates, self.minimum, self.maximum)
        if selected:
            return selected
        # On Ubuntu/Debian, try installing the newest supported interpreter from
        # the configured repositories; never add third-party PPAs automatically.
        if not self.check_only and self.ask(
            "Không tìm thấy Python 3.10–3.13. Thử cài Python 3.13 từ APT?", default=True
        ):
            try:
                prefix = self.sudo_prefix()
                run_checked(prefix + ["apt-get", "update"])
                run_checked(prefix + ["apt-get", "install", "-y", "python3.13", "python3.13-venv"])
            except (subprocess.CalledProcessError, RuntimeError) as error:
                self.say(f"[ERROR] Không cài được Python 3.13: {error}")
                return None
            selected = choose_python(["python3.13"], self.minimum, self.maximum)
        return selected

    def pip_env(self, python: Path, extra_env: dict[str, str] | None = None) -> dict[str, str]:
        env = os.environ.copy()
        env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
        if self.config["storage"].get("disable_pip_cache", True):
            env["PIP_NO_CACHE_DIR"] = "1"
        else:
            env.pop("PIP_NO_CACHE_DIR", None)
        env["PIP_RETRIES"] = PYPI_RETRIES
        env["PIP_DEFAULT_TIMEOUT"] = PYPI_TIMEOUT
        if extra_env:
            env.update(extra_env)
        return env

    def create_environment(self, path: Path) -> bool:
        if path.exists():
            python = path / "bin" / "python"
            if python.is_file() and os.access(python, os.X_OK):
                version = parse_python_version(str(python))
                if version and python_version_supported(version, self.minimum, self.maximum):
                    return True
            self.say(f"[ERROR] Môi trường tồn tại nhưng không hợp lệ: {path}")
            self.say("Không tự xóa hoặc ghi đè môi trường cũ. Hãy kiểm tra thủ công trước.")
            return False
        if self.check_only:
            self.say(f"[MISSING] Chưa có môi trường: {path.name}")
            return False
        if not self.system_python:
            return False
        if not self.ask(f"Tạo môi trường Python {path.name}?", default=True):
            return False
        try:
            run_checked([self.system_python, "-m", "venv", str(path)])
            return True
        except subprocess.CalledProcessError as error:
            self.say(f"[ERROR] Tạo venv thất bại: {error}")
            return False

    def pip_install(self, python: Path, packages: list[str], *, cpu_torch: bool = False) -> bool:
        if self.check_only:
            self.say("[MISSING] Cần cài: " + ", ".join(packages))
            return False
        low_space = free_gb(self.project_dir) < float(
            self.config["storage"]["warn_below_gb_for_python_install"]
        )
        if low_space and not self.confirm_low_space(
            "Ổ đĩa còn ít dung lượng. Vẫn tiếp tục cài package (không lưu pip cache)?"
        ):
            self.say("Đã dừng cài package vì dung lượng trống thấp.")
            return False
        command = [str(python), "-m", "pip", "install",
                   "--disable-pip-version-check", "--retries", PYPI_RETRIES,
                   "--timeout", PYPI_TIMEOUT]
        if self.config["storage"].get("disable_pip_cache", True):
            command.append("--no-cache-dir")
        if cpu_torch:
            command += ["--index-url", self.config["packages"].get(
                "cpu_torch_index", CPU_TORCH_INDEX_DEFAULT
            )]
        command += packages
        try:
            run_checked(command, env=self.pip_env(python))
            return True
        except subprocess.CalledProcessError as error:
            self.say(f"[ERROR] pip cài thất bại (exit {error.returncode}).")
            self.say("Không tự chuyển sang wheel CUDA hoặc nguồn không chính thức.")
            return False

    def python_imports(self, python: Path, imports: list[str]) -> bool:
        code = "import importlib; " + "; ".join(
            f"importlib.import_module({name!r})" for name in imports
        )
        result = subprocess.run([str(python), "-c", code], capture_output=True,
                                text=True, check=False, timeout=60)
        return result.returncode == 0

    def python_distributions(self, python: Path, distributions: list[str]) -> bool:
        """Check installed distribution metadata without importing heavy ML frameworks."""
        code = r'''import importlib.metadata as metadata
import sys
missing = []
for name in sys.argv[1:]:
    try:
        metadata.version(name)
    except metadata.PackageNotFoundError:
        missing.append(name)
if missing:
    print("MISSING:" + ",".join(missing))
    raise SystemExit(1)
print("OK")
'''
        result = subprocess.run(
            [str(python), "-c", code, *distributions],
            capture_output=True, text=True, check=False, timeout=30,
        )
        if result.returncode != 0 and result.stdout:
            self.say(result.stdout.strip())
        return result.returncode == 0

    @staticmethod
    def import_names_to_distributions(imports: list[str]) -> list[str]:
        mapping = {"whisper": "openai-whisper", "huggingface_hub": "huggingface-hub"}
        return [mapping.get(name, name) for name in imports]

    def packages_present(self, python: Path, imports: list[str]) -> bool:
        if self.quick_check:
            return self.python_distributions(python, self.import_names_to_distributions(imports))
        return self.python_imports(python, imports)

    def verify_env(self, python: Path, imports: list[str], label: str) -> bool:
        if not python.is_file():
            self.say(f"[FAIL] Không tìm thấy Python của {label}: {python}")
            return False
        present = self.packages_present(python, imports)
        if not present:
            check_type = "package metadata" if self.quick_check else "import"
            self.say(f"[FAIL] {check_type} {label} chưa đủ: {', '.join(imports)}")
            return False
        check = subprocess.run([str(python), "-m", "pip", "check"],
                               capture_output=True, text=True, check=False, timeout=120)
        if check.returncode != 0:
            self.say(f"[FAIL] pip check ({label}): {check.stdout}{check.stderr}")
            return False
        self.say(f"[OK] {label}: {'package metadata' if self.quick_check else 'import'} và pip check.")
        return True

    def env_has_whisper(self, python: Path) -> bool:
        return self.packages_present(python, ["whisper"])

    def env_has_whisperx(self, python: Path) -> bool:
        return self.packages_present(
            python, ["whisperx", "torch", "torchaudio", "torchvision",
                     "transformers", "huggingface_hub"]
        )

    def make_shared_compat_shims(self) -> bool:
        """Create lightweight legacy venv/bin entrypoints pointing to one shared env."""
        if self.asr_env.exists():
            return False
        if self.check_only:
            self.say("[MISSING] ASR compatibility shims are not present.")
            return False
        bin_dir = self.asr_env / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        python_shim = bin_dir / "python"
        whisper_shim = bin_dir / "whisper"
        python_shim.write_text(
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            "DIR=\"$(cd -- \"$(dirname -- \"${BASH_SOURCE[0]}\")/../..\" && pwd -P)\"\n"
            "exec \"$DIR/whisperx-venv/bin/python\" \"$@\"\n",
            encoding="utf-8",
        )
        whisper_shim.write_text(
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            "DIR=\"$(cd -- \"$(dirname -- \"${BASH_SOURCE[0]}\")/../..\" && pwd -P)\"\n"
            "exec \"$DIR/whisperx-venv/bin/whisper\" \"$@\"\n",
            encoding="utf-8",
        )
        os.chmod(python_shim, 0o755)
        os.chmod(whisper_shim, 0o755)
        (self.asr_env / ".shared-python-env").write_text(
            "Compatibility shims -> ../whisperx-venv. Do not install a second PyTorch copy here.\n",
            encoding="utf-8",
        )
        self.shared_env = True
        self.say("[OK] Tạo shim tương thích venv/bin; chỉ dùng một bộ PyTorch để tiết kiệm ổ đĩa.")
        return True

    def ensure_python_dependencies(self) -> bool:
        self.system_python = self.find_python()
        if not self.system_python:
            self.say("[ERROR] Cần Python 3.10–3.13. Không cài package Python vào system Python.")
            return False
        self.say(f"Python dùng để tạo môi trường: {self.system_python}")

        alignment_ok = self.create_environment(self.alignment_env)
        if not alignment_ok:
            return False
        align_python = self.alignment_env / "bin" / "python"

        if not self.packages_present(align_python, ["torch", "torchaudio", "torchvision"]):
            # Install all three matching CPU wheels together. This avoids pulling
            # CUDA runtime wheels from PyPI on CPU-only systems.
            cpu_packages = self.config["packages"].get(
                "cpu_torch_packages", ["torch", "torchvision", "torchaudio"]
            )
            if not self.pip_install(align_python, cpu_packages, cpu_torch=True):
                return False

        if not self.packages_present(align_python, ["whisperx"]):
            if not self.pip_install(align_python, [self.config["packages"]["alignment_pip"]]):
                return False

        # A fresh installation shares one venv for Whisper + WhisperX, avoiding a
        # second multi-GB PyTorch installation. Existing real venvs are preserved.
        if not self.asr_env.exists():
            if not self.env_has_whisper(align_python):
                if not self.pip_install(align_python, [self.config["packages"]["asr_pip"]]):
                    return False
            if not self.make_shared_compat_shims():
                return False
            asr_python = align_python
        else:
            asr_python = self.asr_env / "bin" / "python"
            if not asr_python.is_file() or not os.access(asr_python, os.X_OK):
                self.say(f"[ERROR] ASR environment tồn tại nhưng thiếu Python: {asr_python}")
                self.say("Updater không tự xóa hoặc ghi đè môi trường này.")
                return False
            if not self.packages_present(asr_python, ["torch"]):
                if not self.pip_install(asr_python, ["torch"], cpu_torch=True):
                    return False
            if not self.env_has_whisper(asr_python):
                if not self.pip_install(asr_python, [self.config["packages"]["asr_pip"]]):
                    return False

        # Whisper CLI must be callable at the path expected by mode1-worker.sh.
        if self.asr_env.joinpath(".shared-python-env").is_file():
            whisper_cli = self.alignment_env / "bin" / "whisper"
        else:
            whisper_cli = self.asr_env / "bin" / "whisper"
        if not whisper_cli.is_file() or not os.access(whisper_cli, os.X_OK):
            self.say(f"[FAIL] Thiếu lệnh Whisper: {whisper_cli}")
            self.say("Whisper có thể import được nhưng console command chưa được tạo đúng.")
            return False

        align_ok = self.verify_env(
            align_python,
            ["torch", "torchaudio", "torchvision", "whisperx", "transformers", "huggingface_hub"],
            "WhisperX",
        )
        asr_ok = self.verify_env(asr_python, ["torch", "whisper"], "Whisper ASR")
        if not (align_ok and asr_ok):
            return False
        return True

    def run_project_checks(self) -> bool:
        """Run cheap syntax checks and the project's offline unit suite."""
        self.say("\n===== KIỂM TRA CÚ PHÁP VÀ UNIT TEST =====")
        shell_files = sorted(self.project_dir.glob("*.sh"))
        for script in shell_files:
            result = subprocess.run(["bash", "-n", str(script)], check=False)
            if result.returncode != 0:
                self.say(f"[FAIL] Bash syntax: {script.name}")
                return False
        python = self.alignment_env / "bin" / "python"
        python_files = [str(path) for path in self.project_dir.glob("*.py")]
        python_files.extend(str(path) for path in (self.project_dir / "setup").glob("*.py"))
        python_files.extend(str(path) for path in (self.project_dir / "tests").glob("*.py"))
        check_code = (
            "from pathlib import Path; import sys; "
            "[compile(Path(p).read_text(encoding='utf-8'), p, 'exec') for p in sys.argv[1:]]"
        )
        if python_files:
            result = subprocess.run([str(python), "-c", check_code] + python_files,
                                    cwd=self.project_dir, check=False)
            if result.returncode != 0:
                self.say("[FAIL] Python compile.")
                return False
        tests_dir = self.project_dir / "tests"
        if tests_dir.is_dir():
            test_env = os.environ.copy()
            test_env["PYTHONDONTWRITEBYTECODE"] = "1"
            result = subprocess.run(
                [str(python), "-m", "unittest", "discover", "-s", "tests", "-v"],
                cwd=self.project_dir, env=test_env, check=False,
            )
            if result.returncode != 0:
                self.say("[FAIL] Unit test. Chưa tải model; sửa lỗi test trước.")
                return False
        else:
            self.say("[WARN] Không tìm thấy thư mục tests; bỏ qua unit test.")
        self.say("[OK] Bash syntax, Python compile và unit tests.")
        return True

    def get_asr_model_name(self) -> str:
        # User-selected local Model Profile takes precedence; retain the legacy
        # worker/config fallback for older installations.
        settings_file = self.project_dir / ".state" / "feature-settings.json"
        try:
            settings = json.loads(settings_file.read_text(encoding="utf-8"))
            selected = settings.get("asr_model")
            if isinstance(selected, str) and selected in {"tiny", "base", "small", "medium", "large"}:
                return selected
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
        worker = self.project_dir / "mode1-worker.sh"
        if worker.is_file():
            text = worker.read_text(encoding="utf-8", errors="replace")
            match = re.search(r"--model\s+([A-Za-z0-9_.-]+)", text)
            if match:
                return match.group(1)
        return self.config["models"]["asr_model"]

    def asr_python_path(self) -> Path:
        if self.asr_env.joinpath(".shared-python-env").is_file():
            return self.alignment_env / "bin" / "python"
        return self.asr_env / "bin" / "python"

    def check_asr_model(self, model_name: str) -> tuple[bool, str]:
        python = self.asr_python_path()
        code = r'''
import ast, importlib.util, os, re, sys, hashlib
from pathlib import Path
name = sys.argv[1]
spec = importlib.util.find_spec("whisper")
if not spec or not spec.origin:
    print("WHISPER_PACKAGE_NOT_FOUND")
    raise SystemExit(2)
tree = ast.parse(Path(spec.origin).read_text(encoding="utf-8"))
models = None
for node in tree.body:
    if isinstance(node, ast.Assign) and any(
        isinstance(target, ast.Name) and target.id == "_MODELS"
        for target in node.targets
    ):
        try:
            models = ast.literal_eval(node.value)
        except (ValueError, TypeError):
            models = None
        break
if not isinstance(models, dict):
    print("MODEL_MAP_UNAVAILABLE")
    raise SystemExit(2)
url = models.get(name)
if not url:
    print("UNKNOWN_MODEL")
    raise SystemExit(3)
filename = url.split("?", 1)[0].rsplit("/", 1)[-1]
cache_base = os.getenv("XDG_CACHE_HOME") or (Path.home() / ".cache")
cache = Path(cache_base) / "whisper"
path = cache / filename
if not path.is_file():
    print("MISSING:" + str(path))
    raise SystemExit(1)
match = re.search(r"/([0-9a-f]{64})/", url)
if match:
    digest_obj = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest_obj.update(chunk)
    if digest_obj.hexdigest() != match.group(1):
        print("CORRUPT:" + str(path))
        raise SystemExit(1)
print("OK:" + str(path))
'''
        result = subprocess.run([str(python), "-c", code, model_name], capture_output=True,
                                text=True, check=False, timeout=180)
        return result.returncode == 0, (result.stdout or result.stderr).strip()

    def download_asr_model(self, model_name: str) -> bool:
        python = self.asr_python_path()
        code = r'''
import os, sys
from pathlib import Path
import whisper
name = sys.argv[1]
url = whisper._MODELS.get(name)
if not url:
    raise SystemExit("Unknown Whisper model: " + name)
cache_base = os.getenv("XDG_CACHE_HOME") or (Path.home() / ".cache")
cache = Path(cache_base) / "whisper"
cache.mkdir(parents=True, exist_ok=True)
path = whisper._download(url, str(cache))
print("[OK] Whisper model cache:", path)
'''
        for attempt in (1, 2):
            try:
                run_checked([str(python), "-c", code, model_name])
                return True
            except subprocess.CalledProcessError:
                self.say(f"[WARN] Tải Whisper model thất bại, lần {attempt}/2.")
                if attempt == 2:
                    return False
                time.sleep(2)
        return False

    def check_alignment_model(self) -> tuple[list[str], dict[str, str]]:
        python = self.alignment_env / "bin" / "python"
        code = r'''
import sys, json
import subtitle_pipeline as p
from huggingface_hub import try_to_load_from_cache
files = sys.argv[1].split("|")
result = {}
for filename in files:
    cached = try_to_load_from_cache(
        repo_id=p.ALIGN_MODEL_ID, filename=filename,
        revision=p.ALIGN_MODEL_REVISION,
    )
    result[filename] = bool(cached and isinstance(cached, str))
print(json.dumps(result))
'''
        files = self.config["models"]["alignment_files"]
        result = subprocess.run(
            [str(python), "-c", code, "|".join(files)], cwd=self.project_dir,
            capture_output=True, text=True, check=False, timeout=60,
        )
        if result.returncode != 0:
            return list(files), {"error": (result.stderr or result.stdout).strip()}
        try:
            status = json.loads(result.stdout.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            return list(files), {"error": "Could not parse cache status"}
        return alignment_cache_missing(status, files), {k: str(v) for k, v in status.items()}

    def download_alignment_model(self) -> bool:
        python = self.alignment_env / "bin" / "python"
        config = self.config["models"]
        files = "|".join(config["alignment_files"])
        code = r'''
import sys
import subtitle_pipeline as p
from huggingface_hub import snapshot_download
files = sys.argv[1].split("|")
path = snapshot_download(
    repo_id=p.ALIGN_MODEL_ID,
    revision=p.ALIGN_MODEL_REVISION,
    allow_patterns=files,
    max_workers=2,
)
print("[OK] Alignment model cached at:", path)
'''
        for attempt in (1, 2):
            try:
                run_checked([str(python), "-c", code, files], cwd=self.project_dir)
                missing, _ = self.check_alignment_model()
                if not missing:
                    return True
                self.say("[ERROR] Snapshot tải xong nhưng cache vẫn thiếu: " + ", ".join(missing))
                return False
            except subprocess.CalledProcessError:
                self.say(f"[WARN] Tải Alignment model thất bại, lần {attempt}/2.")
                if attempt == 2:
                    return False
                time.sleep(2)
        return False

    def verify_alignment_model_load(self) -> bool:
        """Load the real cached checkpoint offline and verify its custom layer."""
        threshold = float(self.config["storage"].get(
            "minimum_available_ram_gb_for_model_check", 3.0
        ))
        available = available_ram_gb()
        if available is not None and available < threshold:
            self.say(
                f"[WARN] RAM khả dụng {available:.2f} GB, thấp hơn ngưỡng "
                f"{threshold:.2f} GB; bỏ qua nạp thử model để tránh thiếu RAM. "
                "Các file cache đã được kiểm tra."
            )
            return True

        self.say("\n===== NẠP THỬ MODEL ALIGNMENT THẬT (OFFLINE) =====")
        python = self.alignment_env / "bin" / "python"
        code = "\n".join([
            "import gc",
            "import subtitle_pipeline as pipeline",
            "model, metadata = pipeline.load_vietnamese_align_model(device='cpu')",
            "if not hasattr(model, 'feature_transform'):",
            "    raise RuntimeError('Model thiếu feature_transform sau khi nạp thật.')",
            "print('[OK] Model căn chỉnh thật đã nạp; feature_transform còn nguyên.')",
            "del metadata",
            "del model",
            "gc.collect()",
            "print('[OK] Đã giải phóng RAM sau bước xác minh.')",
        ])
        env = os.environ.copy()
        env["HF_HUB_OFFLINE"] = "1"
        env["TRANSFORMERS_OFFLINE"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            result = subprocess.run(
                [str(python), "-c", code], cwd=self.project_dir, env=env,
                check=False,
                timeout=int(self.config["models"].get("verify_load_timeout_seconds", 600)),
            )
        except subprocess.TimeoutExpired:
            self.say("[FAIL] Nạp thử model vượt quá thời gian cho phép.")
            return False
        if result.returncode != 0:
            self.say("[FAIL] Model có file trong cache nhưng nạp thật không thành công.")
            self.say("Không tự xóa cache hoặc tải lại mù quáng; cần xem lỗi ở trên.")
            return False
        return True

    def prefetch_models(self) -> bool:
        if self.skip_models:
            self.say("Đã bỏ qua bước tải model (--skip-models).")
            return True
        model_config = self.config["models"]
        model_name = self.get_asr_model_name()
        self.say("\n===== KIỂM TRA MODEL ASR =====")
        asr_ok, asr_message = self.check_asr_model(model_name)
        if asr_ok:
            self.say(f"[OK] Whisper {model_name}: {asr_message}")
        else:
            self.say(f"[MISSING/CORRUPT] Whisper {model_name}: {asr_message}")
            if asr_message == "UNKNOWN_MODEL":
                self.say("[ERROR] Model đang chọn không thuộc danh sách model OpenAI Whisper mà CLI hiện tại hỗ trợ.")
                self.failed = True
                return False
            if self.check_only:
                self.failed = True
            elif model_config.get("prefetch_missing", True) and self.ask(
                f"Tải model Whisper {model_name} vào cache?", default=True
            ):
                model_space_floor = {"tiny": 0.5, "base": 0.8, "small": 1.5, "medium": 3.0, "large": 5.0}.get(model_name, 1.5)
                required_model_space = max(
                    model_space_floor,
                    float(model_config.get("min_free_gb", self.config["storage"]["warn_below_gb_for_model_download"])),
                )
                if free_gb(whisper_cache_dir()) < required_model_space:
                    self.say(f"[DISK] Model {model_name} yêu cầu ít nhất khoảng {required_model_space:.1f} GB trống.")
                    if not self.confirm_low_space("Ổ đĩa còn ít. Vẫn tải model Whisper? "):
                        self.failed = True
                        return False
                if not self.download_asr_model(model_name):
                    self.failed = True
                    return False
            else:
                self.failed = True
                return False

        self.say("\n===== KIỂM TRA MODEL ALIGNMENT =====")
        missing, status = self.check_alignment_model()
        if missing and "error" in status:
            self.say("[ERROR] Không kiểm tra được Hugging Face cache: " + status["error"])
            self.failed = True
            return False
        if missing:
            self.say("Thiếu file cache: " + ", ".join(missing))
            if self.check_only:
                self.failed = True
                return False
            if not model_config.get("prefetch_missing", True) or not self.ask(
                "Tải các file còn thiếu của model căn chỉnh tiếng Việt?", default=True
            ):
                self.failed = True
                return False
            if free_gb(huggingface_cache_dir()) < float(self.config["storage"]["warn_below_gb_for_model_download"]):
                if not self.confirm_low_space("Ổ đĩa còn ít. Vẫn tải model căn chỉnh khoảng 385 MB?"):
                    self.failed = True
                    return False
            if not self.download_alignment_model():
                self.failed = True
                return False
        else:
            self.say("[OK] Model căn chỉnh tiếng Việt đã có đủ file trong cache.")

        if self.quick_check:
            self.say("[OK] Cache ASR và Alignment tồn tại; bỏ qua nạp model vào RAM trong quick-check.")
            return not self.failed

        if not self.verify_alignment_model_load():
            self.failed = True
            return False
        return not self.failed

    def report_dependency_drift(self) -> None:
        """Report local lock drift without mutating any installed package."""
        if not self.config.get("dependency_manager", {}).get("enabled", True):
            return
        try:
            from dependency_manager import DependencyVersionManager
            manager = DependencyVersionManager(self.project_dir, self.config)
            locks = [manager.lock_path(label) for label, _ in manager.environments()]
            if not any(path.is_file() for path in locks):
                return
            self.say("\n===== DEPENDENCY VERSION MANAGER =====")
            if not manager.verify():
                self.say("[WARN] Có dependency lệch snapshot. Không tự nâng cấp hoặc thay đổi package.")
                self.say("Dùng menu Bảo trì để xem chi tiết hoặc restore phiên bản đã khóa.")
        except Exception as error:  # diagnostic must not break the working pipeline
            self.say(f"[WARN] Không chạy được Dependency Version Manager: {error}")

    def run(self) -> int:
        offline_state = self.project_dir / ".state" / "offline.enabled"
        if offline_state.is_file() and offline_state.read_text(encoding="utf-8").strip() == "1":
            if not (self.quick_check or self.check_only):
                self.say("[BLOCKED] Offline Mode đang bật; updater không được tải/cài từ mạng.")
                self.say("Tắt Offline Mode trong Bảo trì → 10) Công cụ nâng cao trước khi tải dependency/model. Hoặc dùng Bảo trì → 9) Auto Setup để chỉ kiểm tra local.")
                return 2
        self.say("============================================")
        self.say(" WHISPER VIDEO MAKER - LINUX UPDATER")
        self.say("============================================")
        self.say("Chế độ: chỉ cài phần thiếu; không nâng cấp hàng loạt; không xóa dữ liệu.")
        if self.check_only:
            self.say("CHỈ KIỂM TRA: không cài đặt hoặc tải model.")
        if not self.detect_platform():
            return 2

        missing = self.system_packages_missing()
        if missing:
            self.say("Thiếu gói APT: " + ", ".join(missing))
            if self.check_only or not self.install_system_packages(missing):
                return 1
        else:
            self.say("[OK] Gói APT đã đủ.")

        ffmpeg_ok = self.verify_ffmpeg()
        if not ffmpeg_ok:
            ffmpeg_ok = self.repair_ffmpeg_features()
        system_ok = ffmpeg_ok and self.verify_fonts()
        if not system_ok:
            self.say("[ERROR] Thành phần hệ thống chưa đạt. Không cài Python packages khi FFmpeg/font chưa đạt.")
            return 1

        if not self.ensure_python_dependencies():
            return 1

        self.report_dependency_drift()

        if self.quick_check:
            self.say("[QUICK-CHECK] Bỏ qua unit test; không cài đặt, không tải và không nạp model nặng.")
        elif not self.run_project_checks():
            return 1

        if not self.prefetch_models():
            if not self.skip_models:
                self.say("[WARN] Một hoặc nhiều model chưa sẵn sàng. Dependency đã được kiểm tra/cài riêng.")
                return 1

        self.say("\n===== UPDATER HOÀN TẤT =====")
        self.say("[OK] Dependency đã được xác minh.")
        if not self.skip_models:
            self.say("[OK] Model đã có trong cache hoặc đã tải xong.")
        self.say("Không chạy pip upgrade toàn bộ; pip cache đã tắt trong lần cài này.")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check and repair Whisper Video Maker dependencies on Ubuntu/Debian.")
    parser.add_argument("--check", action="store_true", help="Kiểm tra đầy đủ, không cài/tải; có thể nạp thử model.")
    parser.add_argument("--quick-check", action="store_true", help="Kiểm tra nhanh, chỉ đọc; bỏ qua test suite và nạp model vào RAM.")
    parser.add_argument("--skip-models", action="store_true", help="Không pre-download model AI.")
    parser.add_argument("--yes", action="store_true", help="Tự đồng ý cài/tải mục thiếu; vẫn giữ bảo vệ dung lượng.")
    parser.add_argument("--force-low-space", action="store_true", help="Cho phép cài/tải dù dung lượng thấp (chỉ khi đã kiểm tra ổ đĩa).")
    args = parser.parse_args()

    project_dir = Path(__file__).resolve().parents[1]
    config_path = project_dir / "setup" / "updater_config.json"
    try:
        config = load_config(config_path)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"[ERROR] Không đọc được updater config: {error}", file=sys.stderr)
        return 2

    updater = Updater(project_dir, config, yes=args.yes,
                      check_only=args.check, skip_models=args.skip_models,
                      force_low_space=args.force_low_space,
                      quick_check=args.quick_check)
    return updater.run()


if __name__ == "__main__":
    raise SystemExit(main())
