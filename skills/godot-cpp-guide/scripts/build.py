#!/usr/bin/env python3
"""Interactive and non-interactive, project-agnostic Godot C++ build runner."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import tempfile
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

CONFIG_NAME = "godot-cpp.build.json"
PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
PLATFORM_NAMES = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}
PLATFORM_IDS = {**{key: key for key in PLATFORM_NAMES}, "darwin": "macos"}


class BuildError(Exception):
    """Invalid or unavailable build configuration."""

    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Step:
    cwd: Path
    argv: Tuple[str, ...]


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a positive integer") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def platform_id(value: str) -> str:
    try:
        return PLATFORM_IDS[value.lower()]
    except KeyError as exc:
        raise argparse.ArgumentTypeError("expected windows, macos, or linux") from exc


def expand(value: str, variables: Dict[str, str]) -> str:
    def substitute(match: re.Match) -> str:
        name = match.group(1)
        if name not in variables:
            raise BuildError(f"Unknown placeholder {{{name}}}")
        return variables[name]

    return PLACEHOLDER.sub(substitute, value)


def inside_project(root: Path, value: str, label: str) -> Path:
    path = (root / value).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise BuildError(f"{label} must be inside the project: {path}") from exc
    return path


def directory(root: Path, value: str, label: str) -> Path:
    path = inside_project(root, value, label)
    if not path.is_dir():
        raise BuildError(f"{label} does not exist: {path}")
    return path


def command(raw: object, variables: Dict[str, str], label: str) -> Tuple[str, ...]:
    if not isinstance(raw, list) or not raw or not all(isinstance(x, str) for x in raw):
        raise BuildError(f"{label} must be a non-empty array of argument strings")
    argv = tuple(expand(arg, variables) for arg in raw)
    if not argv[0].strip() or any("\x00" in arg for arg in argv):
        raise BuildError(f"{label} has an empty executable or NUL character")
    return argv


def require_keys(value: dict, allowed: set, label: str) -> None:
    unknown = set(value) - allowed
    if unknown:
        raise BuildError(f"Unknown {label} field(s): {', '.join(sorted(unknown))}")


def load_config(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise BuildError(f"Cannot read build configuration {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise BuildError("Build configuration must be a JSON object")
    require_keys(data, {"version", "workingDirectory", "operations"}, "configuration")
    if type(data.get("version")) is not int or data["version"] != 1:
        raise BuildError("Build configuration requires version: 1")
    if not isinstance(data.get("operations"), dict) or not data["operations"]:
        raise BuildError("Build configuration requires a non-empty operations object")
    if not isinstance(data.get("workingDirectory", "."), str):
        raise BuildError("workingDirectory must be a string")
    return data


def config_steps(root: Path, path: Path, operation: str, variables: Dict[str, str]) -> List[Step]:
    return operation_steps(root, load_config(path), operation, variables)

def operation_steps(root, data, operation, variables):
    operations = data["operations"]
    if operation not in operations:
        available = ", ".join(sorted(operations))
        raise BuildError(f"Operation '{operation}' is not configured. Available: {available}")
    entry = operations[operation]
    work = data.get("workingDirectory", ".")
    if isinstance(entry, list):
        commands = [entry]
    elif isinstance(entry, dict):
        require_keys(entry, {"workingDirectory", "commands"}, f"operation '{operation}'")
        work = entry.get("workingDirectory", work)
        commands = entry.get("commands")
        if not isinstance(commands, list) or not commands:
            raise BuildError(f"Operation '{operation}' requires a non-empty commands array")
    else:
        raise BuildError(f"Operation '{operation}' must be an argument array or object")
    if not isinstance(work, str):
        raise BuildError(f"Operation '{operation}' workingDirectory must be a string")
    cwd = directory(root, expand(work, variables), "workingDirectory")
    return [Step(cwd, command(raw, variables, f"{operation} command {i}"))
            for i, raw in enumerate(commands, 1)]


def fallback_steps(args: argparse.Namespace, root: Path, variables: Dict[str, str]) -> List[Step]:
    if args.operation != "build":
        raise BuildError("Without a project configuration only the explicit 'build' operation is supported")
    cwd = directory(root, args.source_dir or ".", "source directory")
    if args.configure_preset or args.build_preset:
        if args.scons or args.scons_arg:
            raise BuildError("CMake Presets and SCons options cannot be combined")
        if not args.configure_preset or not args.build_preset:
            raise BuildError("Specify both --configure-preset and --build-preset")
        if not any((cwd / name).is_file() for name in ("CMakePresets.json", "CMakeUserPresets.json")):
            raise BuildError(f"No CMake Presets file in {cwd}")
        return [
            Step(cwd, ("cmake", "--preset", args.configure_preset)),
            Step(cwd, ("cmake", "--build", "--preset", args.build_preset,
                       "--config", args.configuration, "--parallel", str(args.jobs))),
        ]
    if args.scons:
        if not (cwd / "SConstruct").is_file():
            raise BuildError(f"No SConstruct in {cwd}")
        return [Step(cwd, ("scons", *[expand(arg, variables) for arg in args.scons_arg]))]
    if args.scons_arg:
        raise BuildError("--scons-arg requires --scons")
    raise BuildError(
        f"No {CONFIG_NAME} found. Configure project commands, explicitly select both CMake presets, "
        "or use --scons with the project's known build arguments."
    )


def resolve_executable(argv: Tuple[str, ...], cwd: Path) -> Tuple[str, ...]:
    executable = argv[0]
    candidate = Path(executable)
    if candidate.is_absolute() or "/" in executable or "\\" in executable:
        found = shutil.which(str((cwd / candidate).resolve()))
    else:
        found = shutil.which(executable)
    if found is None:
        raise BuildError(f"Executable not found or not executable: {executable}", 127)
    return (str(Path(found).resolve()), *argv[1:])


def run_steps(steps: Sequence[Step], dry_run: bool) -> int:
    for index, step in enumerate(steps, 1):
        print(f"[{index}/{len(steps)}] cwd={step.cwd}", flush=True)
        print(json.dumps(list(step.argv), ensure_ascii=False), flush=True)
        if dry_run:
            continue
        argv = resolve_executable(step.argv, step.cwd)
        try:
            result = subprocess.run(argv, cwd=step.cwd, stdin=subprocess.DEVNULL, shell=False,
                                    check=False)
        except OSError as exc:
            raise BuildError(f"Cannot execute {step.argv[0]}: {exc}", 127) from exc
        if result.returncode != 0:
            print(f"Build command failed (exit code {result.returncode}).", file=sys.stderr, flush=True)
            return result.returncode if result.returncode > 0 else 128 - result.returncode
    print("Dry run: no commands executed." if dry_run else "Build operation completed successfully.", flush=True)
    return 0


SCHEMA = Path(__file__).resolve().parents[1] / "assets/godot-cpp.build.schema.json"
STANDARD_OPERATIONS = ("export", "build", "rebuild-bindings", "clean-export")
OPERATION_LABELS = (
    "Build C++ GDExtension and export Godot project",
    "Build C++ GDExtension only",
    "Rebuild godot-cpp only",
    "Clean and rebuild everything, then export",
)
LIBRARY_EXTENSIONS = {"windows": ".dll", "macos": ".dylib", "linux": ".so"}
GODOT_REPOSITORY = "https://github.com/godotengine/godot.git"
# Previously verified SDK hashes. Other versions use the upstream release asset digest.
ACCESSKIT_DIGESTS = {
    "0.17.0": "053ce758ae9a84c4870ebc64894ab8798773fcca221840f262001e0eaa305b18",
    "0.22.3": "41b30b1382d03b225b6f7e8721269a32557a68065804f3797bdffc34a3273498",
    "0.23.1": "b9b42ccf2443c880afdb69057347c0d359e10865e29c35bff92ef7a4981ec3f7",
    "0.21.2": "02a08691b78fc6f8f88f6546e997b9f90b4ecbedf5ca5c621dbab144a4b18964",
    "0.18.0": "967c457e13c6adbe43f875b3c3bd9984e9e0e8e9708a1e82f396ea0364b5e593",
}
COMPACT_TEMPLATES = {
    "windows": "godot.windows.template_release.x86_64.exe",
    "macos": "godot_macos.zip",
    "linux": "godot.linuxbsd.template_release.x86_64",
}


class Cancelled(Exception):
    pass


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise BuildError(f"Cannot read build configuration {path}: {exc}") from exc


def validate_schema(value, spec, document, location="$"):
    """Validate the keywords used by the bundled Draft 2020-12 schema, dependency-free."""
    if "$ref" in spec:
        ref = spec["$ref"]
        if not ref.startswith("#/"):
            raise BuildError(f"Unsupported schema reference {ref}")
        resolved = document
        for segment in ref[2:].split("/"):
            resolved = resolved[segment.replace("~1", "/").replace("~0", "~")]
        validate_schema(value, resolved, document, location)
    if "oneOf" in spec:
        matches = 0
        for choice in spec["oneOf"]:
            try:
                validate_schema(value, choice, document, location)
                matches += 1
            except BuildError:
                pass
        if matches != 1:
            raise BuildError(f"{location}: expected exactly one allowed shape")
    kind = spec.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}
    if kind and type(value) is not types[kind]:
        raise BuildError(f"{location}: expected {kind}")
    if "const" in spec and value != spec["const"]:
        raise BuildError(f"{location}: expected {spec['const']!r}")
    if "enum" in spec and value not in spec["enum"]:
        raise BuildError(f"{location}: expected one of {spec['enum']}")
    if isinstance(value, str):
        if len(value) < spec.get("minLength", 0):
            raise BuildError(f"{location}: empty string not allowed")
        if "\x00" in value or ("pattern" in spec and not re.search(spec["pattern"], value)):
            raise BuildError(f"{location}: invalid value {value!r}")
    if isinstance(value, list):
        if len(value) < spec.get("minItems", 0):
            raise BuildError(f"{location}: array is empty")
        if "items" in spec:
            for i, item in enumerate(value):
                validate_schema(item, spec["items"], document, f"{location}[{i}]")
    if isinstance(value, dict):
        if len(value) < spec.get("minProperties", 0):
            raise BuildError(f"{location}: object is empty")
        for required in spec.get("required", []):
            if required not in value:
                raise BuildError(f"{location}: missing required field {required}")
        properties = spec.get("properties", {})
        additional = spec.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                validate_schema(item, properties[key], document, f"{location}.{key}")
            elif additional is False:
                raise BuildError(f"{location}: unknown field {key}")
            elif isinstance(additional, dict):
                validate_schema(item, additional, document, f"{location}.{key}")


def load_native(path):
    data, schema = read_json(path), read_json(SCHEMA)
    validate_schema(data, schema, schema)
    for target, item in data["platforms"].items():
        if item.get("compactStaticLink"):
            if target not in ("windows", "linux") or data["gdExtension"]["backend"] != "cmake":
                raise BuildError("compactStaticLink requires Windows or Linux and a CMake GDExtension")
            if not item.get("compactExportPreset"):
                raise BuildError(f"{target}.compactStaticLink requires compactExportPreset")
            if item.get("compactStaticExportPreset") and item["compactStaticExportPreset"] == item.get("exportPreset"):
                raise BuildError(f"{target}: static and standard export presets must be distinct")
    return data


def input_line(prompt):
    try:
        return input(prompt + ": ").strip()
    except EOFError as exc:
        raise Cancelled() from exc


def menu(title, options, default=1):
    print(f"\n{title}")
    for i, label in enumerate(options, 1):
        print(f"  {i}) {label}{' [default]' if i == default else ''}")
    print("  0) Cancel")
    while True:
        value = input_line(f"Select [{default}]") or str(default)
        if value == "0":
            raise Cancelled()
        if value.isdecimal() and 1 <= int(value) <= len(options):
            return int(value) - 1
        print(f"Invalid choice. Enter a number from 0 to {len(options)}.")


def ask_path(prompt, current=None, required=False):
    while True:
        value = input_line(f"{prompt} [{current or 'Enter for none'}] (0 to cancel)").strip('"')
        if value == "0":
            raise Cancelled()
        if not value:
            if current:
                return current
            if not required:
                return None
        elif Path(value).expanduser().is_file():
            return str(Path(value).expanduser().resolve())
        print("File not found. Enter a valid path.")


def release_version(value):
    match = re.fullmatch(r"4\.(0|[1-9]\d*)(?:\.(0|[1-9]\d*))?(?:-stable)?", value)
    if not match:
        raise argparse.ArgumentTypeError("Expected a stable Godot 4.x version, e.g. 4.7 or 4.5.1-stable")
    minor, patch = match.groups()
    return "4." + minor + ("." + patch if patch and patch != "0" else "")


def version_key(version):
    return tuple(map(int, version.split(".")))


def official_versions():
    result = subprocess.run(["git", "ls-remote", "--tags", "--refs", GODOT_REPOSITORY, "refs/tags/4.*-stable"],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if result.returncode:
        raise BuildError(f"Cannot list official Godot tags: {result.stderr.strip()}")
    versions = re.findall(r"refs/tags/(4\.\d+(?:\.\d+)?)-stable$", result.stdout, re.MULTILINE)
    if not versions:
        raise BuildError("No stable Godot 4.x tags found")
    return sorted(versions, key=version_key, reverse=True)


def choose_interactive(args, data, host):
    ordered = [p for p in PLATFORM_NAMES if p in data["platforms"]]
    enabled = [p for p in ordered if data["platforms"][p]["enabled"] or data["platforms"][p].get("compactExportPreset")]
    if not enabled:
        raise BuildError("No target platforms enabled")
    default = ordered.index(host if host in enabled else enabled[0]) + 1
    labels = []
    for p in ordered:
        item = data["platforms"][p]
        label = item["architecture"]
        if label == "universal":
            label = "Universal"
        if not item["enabled"]:
            label = label + ", Compact only" if item.get("compactExportPreset") else "not implemented"
        labels.append(f"{PLATFORM_NAMES[p]} ({label})")
    while True:
        args.platform = ordered[menu("Select target platform:", labels, default)]
        if args.platform in enabled:
            break
        print(f"{PLATFORM_NAMES[args.platform]} builds are not implemented. Select another platform.")
    operations = list(zip(STANDARD_OPERATIONS, OPERATION_LABELS))
    item = data["platforms"][args.platform]
    compact_only = not item["enabled"] or args.compact
    if compact_only:
        operations = [op for op in operations if op[0] in ("export", "clean-export")]
    if "godotCpp" not in data:
        operations = [entry for entry in operations if entry[0] != "rebuild-bindings"]
    if not args.template_only:
        args.operation = operations[menu("Select operation:", [entry[1] for entry in operations])][0]
    bindings_only = args.operation == "rebuild-bindings"
    rebuilding = bindings_only or args.operation == "clean-export"
    if compact_only:
        args.configuration = "Release"
    elif not bindings_only:
        args.configuration = ("Release", "Debug")[menu("Select build type:", ["Release", "Debug"])]
    if (args.operation in ("export", "clean-export") and args.configuration == "Release"
            and item.get("compactExportPreset") and not args.template_only):
        variants = [] if compact_only else ["Standard"]
        variants.append("Compact")
        if args.operation == "export":
            variants.append("Compact template only")
        choice = variants[menu("Select export variant:", variants)]
        args.compact = choice != "Standard"
        args.template_only = choice == "Compact template only"
    if args.compact and not args.godot_version:
        choices = ["Detect from the Godot editor", "Enter a stable 4.x version"]
        if not args.dry_run:
            choices.append("Browse official stable releases (online)")
        selection = menu("Select Godot version:", choices)
        if selection == 1:
            while True:
                try:
                    args.godot_version = release_version(input_line("Godot version (e.g. 4.7.2)"))
                    break
                except argparse.ArgumentTypeError as exc:
                    print(exc)
        elif selection == 2:
            versions = official_versions()
            args.godot_version = versions[menu("Select a stable release:", versions)]
    if args.compact and not args.explicit_jobs:
        args.jobs = min(args.jobs, 8)
    if bindings_only:
        args.godot_cpp_rebuild_mode = ("clean", "incremental")[menu("Select godot-cpp rebuild mode:",
            ["Clean and rebuild Debug + Release", "Incremental rebuild (keep existing build cache)"])]
    customize = menu("Build settings:", ["Automatic (recommended)", "Customize"]) == 1
    if customize:
        while True:
            answer = input_line(f"Parallel build jobs [{args.jobs}]")
            if not answer:
                break
            if answer.isdecimal() and 1 <= int(answer) <= 1024:
                args.jobs = int(answer)
                break
            print("Enter a number from 1 to 1024.")
        if not bindings_only and not args.template_only and data["gdExtension"]["backend"] == "cmake":
            args.cmake_generator = input_line("CMake generator (Enter for automatic)") or None
        if rebuilding:
            args.debug_symbols_for_release = menu("Include debug symbols in the godot-cpp Release library?",
                                                  ["No", "Yes"]) == 1
            if args.platform == "macos":
                if bindings_only:
                    args.macos_architecture = ("universal", "x86_64", "arm64")[menu(
                        "Select macOS godot-cpp architecture:", ["Universal (x86_64 + arm64)", "x86_64", "arm64"])]
                default_target = data["platforms"]["macos"].get("macosDeploymentTarget", "10.15")
                while True:
                    value = input_line(f"macOS deployment target [{default_target}]") or default_target
                    if re.fullmatch(r"\d+\.\d+(\.\d+)?", value):
                        args.macos_deployment_target = value
                        break
                    print("Enter a version such as 10.15 or 11.0.")
    cross = args.platform != host and not args.compact
    if not bindings_only and not args.template_only and data["gdExtension"]["backend"] == "cmake" and (customize or cross):
        configured = data["platforms"][args.platform].get("cmakeToolchainFile")
        if not configured or customize:
            args.cmake_toolchain_file = ask_path("CMake toolchain file", configured, required=cross)
    args.customize = customize


def validate_options(args, config, host):
    if not 1 <= args.jobs <= 1024:
        raise BuildError("Parallel jobs must be between 1 and 1024")
    if args.platform not in config["platforms"]:
        raise BuildError(f"Platform not configured: {PLATFORM_NAMES[args.platform]}")
    item = config["platforms"][args.platform]
    if args.godot_version and not args.compact:
        raise BuildError("--godot-version requires --compact or --template-only")
    if args.compact:
        if args.operation not in ("export", "clean-export") or args.configuration != "Release":
            raise BuildError("Compact mode requires a Release export or clean-export")
        if args.template_only and args.operation != "export":
            raise BuildError("--template-only cannot be combined with clean-export")
        if not item.get("compactExportPreset"):
            raise BuildError(f"No compactExportPreset configured for {args.platform}")
        if item["compactExportPreset"] == item.get("exportPreset"):
            raise BuildError("Compact and standard export presets must be distinct")
        if item["architecture"] != ("universal" if args.platform == "macos" else "x86_64"):
            raise BuildError("Compact builds support Windows/Linux x86_64 and macOS universal")
        if not args.dry_run and (args.platform != host or (host != "macos" and platform.machine().lower() not in ("amd64", "x86_64"))):
            raise BuildError("Run compact builds on the target OS and architecture or use --dry-run")
    elif not item["enabled"]:
        raise BuildError(f"{PLATFORM_NAMES[args.platform]} builds are not implemented (disabled in configuration).")
    bindings_only = args.operation == "rebuild-bindings"
    rebuilding = bindings_only or args.operation == "clean-export"
    if bindings_only and args.explicit_configuration:
        raise BuildError("rebuild-bindings builds Debug and Release; omit --configuration")
    if not bindings_only and args.godot_cpp_rebuild_mode is not None:
        raise BuildError("--godot-cpp-rebuild-mode requires rebuild-bindings")
    if not rebuilding and args.debug_symbols_for_release:
        raise BuildError("--debug-symbols-for-release requires rebuild-bindings or clean-export")
    if bindings_only and (args.cmake_generator or args.cmake_toolchain_file):
        raise BuildError("rebuild-bindings uses SCons; omit CMake-specific parameters")
    if args.macos_architecture and (not bindings_only or args.platform != "macos"):
        raise BuildError("--macos-architecture requires macOS rebuild-bindings")
    if args.macos_deployment_target and args.platform != "macos":
        raise BuildError("--macos-deployment-target requires macOS")
    if args.macos_deployment_target and not re.fullmatch(r"\d+\.\d+(\.\d+)?", args.macos_deployment_target):
        raise BuildError("Invalid macOS deployment target")
    if config["gdExtension"]["backend"] == "scons" and (args.cmake_generator or args.cmake_toolchain_file):
        raise BuildError("The SCons backend does not accept CMake options")
    if bindings_only and "godotCpp" not in config:
        raise BuildError("No standalone godotCpp build is configured.")


def search_tool(name, env, cwd):
    candidate = str((cwd / name).resolve()) if Path(name).is_absolute() or "/" in name or "\\" in name else name
    return shutil.which(candidate, path=env.get("PATH"))


def normalized_path(value):
    return os.path.normcase(str(Path(value).expanduser().resolve())) if value else ""


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for data in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(data)
    return digest.digest()


def windows_output_available(path):
    if os.name != "nt" or not path.is_file() or path.suffix.lower() != ".exe":
        return True
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    handle = create(str(path), 0x40000000, 0, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        return False
    close(handle)
    return True



def accesskit_version(engine, target):
    # Read upstream metadata as text. The old workflows predate install_accesskit.py.
    installer = engine / "misc/scripts/install_accesskit.py"
    workflow = engine / f".github/workflows/{target}_builds.yml"
    for path, pattern in ((installer, r"""(?m)^ac_version\s*=\s*["']([\d.]+(?:-\d+)?)["']"""),
                          (workflow, r"accesskit-c-(\d+\.\d+\.\d+(?:-\d+)?)")):
        if path.is_file():
            match = re.search(pattern, path.read_text(encoding="utf-8"))
            if match:
                return match[1]
    raise BuildError(f"Unable to identify the required AccessKit SDK from {engine}")


def sdk_checksum(version, filename):
    if version in ACCESSKIT_DIGESTS:
        return bytes.fromhex(ACCESSKIT_DIGESTS[version])
    url = f"https://api.github.com/repos/godotengine/godot-accesskit-c-static/releases/tags/{version}"
    with urllib.request.urlopen(url, timeout=30) as response:
        assets = json.load(response)["assets"]
    for asset in assets:
        digest = asset.get("digest") or ""
        if asset["name"] == filename and re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            return bytes.fromhex(digest.split(":")[1])
    raise BuildError(f"No verified SHA-256 available for {filename}")


def prepare_accesskit(sdk, target, version):
    """Use the static SDK from the pinned Godot desktop workflows."""
    build = sdk.parent
    archive = build / (sdk.name + ".zip")
    digest = sdk_checksum(version, archive.name)
    if not archive.exists():
        url = f"https://github.com/godotengine/godot-accesskit-c-static/releases/download/{version}/{archive.name}"
        print(f"Downloading {url}", flush=True)
        with tempfile.TemporaryDirectory(dir=build) as temp:
            download = Path(temp) / archive.name
            urllib.request.urlretrieve(url, download)
            if file_hash(download) != digest:
                raise BuildError("AccessKit download checksum mismatch")
            download.replace(archive)
    elif file_hash(archive) != digest:
        raise BuildError(f"AccessKit checksum mismatch: {archive}")
    libraries = {
        "windows": ["windows/x86_64/msvc/static/accesskit.lib"],
        "linux": ["linux/x86_64/static/libaccesskit.a"],
        "macos": ["macos/x86_64/static/libaccesskit.a", "macos/arm64/static/libaccesskit.a"],
    }
    with zipfile.ZipFile(archive) as bundle:
        for path in ["include/accesskit.h", *("lib/" + lib for lib in libraries[target])]:
            bundle.extract(f"{sdk.name}/{path}", build)


class NativeBuild:
    def __init__(self, root, data, args, host):
        self.root, self.data, self.args, self.host = root, data, args, host
        self.extension = data["gdExtension"]
        self.project = directory(root, data["project"]["root"], "project root")
        self.source = directory(root, self.extension["sourceDirectory"], "GDExtension source")
        self.deployment = inside_project(root, self.extension["deploymentDirectory"], "deployment directory")
        self.export_root = inside_project(root, data["paths"].get("exportRoot", "Export"), "export root")
        if self.export_root == root or self.export_root == self.project or self.export_root in self.project.parents:
            raise BuildError("exportRoot must not contain the Godot project")
        self.env = os.environ.copy()
        self.dry = args.dry_run

    def variables(self, target, configuration, generator="", architecture=None):
        architecture = architecture or self.data["platforms"][target]["architecture"]
        return {
            "project_root": str(self.root), "projectRoot": str(self.project),
            "extensionRoot": str(self.source), "target": self.extension["target"],
            "projectName": self.data["project"]["name"], "deploymentDirectory": str(self.deployment),
            "exportRoot": str(self.export_root),
            "platform": PLATFORM_NAMES[target], "platform_lower": target,
            "platformName": PLATFORM_NAMES[target], "platformId": target,
            "architecture": architecture, "configuration": configuration,
            "configuration_lower": configuration.lower(), "jobs": str(self.args.jobs),
            "generator": re.sub(r"[^A-Za-z0-9_.-]", "-", generator),
            "libraryExtension": LIBRARY_EXTENSIONS[target],
        }

    def path(self, value, variables, label):
        return inside_project(self.root, expand(value, variables), label)

    def tool(self, key, env, variables, override=None, optional=False):
        raw = override or self.data.get("tools", {}).get(key, key)
        argv = command([raw] if isinstance(raw, str) else raw, variables, key)
        if self.dry:
            return argv
        executable = search_tool(argv[0], env, self.root)
        if executable:
            return (executable, *argv[1:])
        if optional:
            return None
        raise BuildError(f"Executable not found: {argv[0]}", 127)

    def run(self, argv, cwd, env):
        print(f"cwd={cwd}\n{json.dumps(list(argv), ensure_ascii=False)}", flush=True)
        if not self.dry:
            result = subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, check=False)
            if result.returncode:
                raise BuildError(f"Command failed (exit code {result.returncode}): {argv[0]}",
                                 result.returncode if result.returncode > 0 else 128 - result.returncode)

    def probe(self, argv, env):
        result = subprocess.run(argv, cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, errors="replace", check=False)
        if result.returncode:
            raise BuildError(f"Tool discovery failed: {argv[0]}: {result.stderr.strip()}")
        return result.stdout

    def msvc_environment(self, env, architecture):
        if self.dry or self.host != "windows" or env.get("CC") or env.get("CXX") or search_tool("cl", env, self.root):
            return env
        vswhere = Path(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio/Installer/vswhere.exe"
        if not vswhere.is_file():
            return env
        installations = self.probe((str(vswhere), "-latest", "-products", "*", "-requires",
                                    "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                                    "-property", "installationPath"), env).splitlines()
        if not installations:
            return env
        dev = Path(installations[0].strip()) / "Common7/Tools/VsDevCmd.bat"
        if not dev.is_file():
            return env
        arch = {"x86_64": "x64", "x86_32": "x86", "arm64": "arm64"}.get(architecture, architecture)
        print(f"Initializing Visual Studio {arch} build environment...", flush=True)
        with tempfile.TemporaryDirectory(prefix="godot-cpp-vs-") as temporary:
            batch = Path(temporary) / "environment.bat"
            batch.write_bytes(f'@echo off\r\ncall "{dev}" -arch={arch} -host_arch=x64 >nul\r\nif errorlevel 1 exit /b 1\r\nset\r\n'.encode("mbcs"))
            result = subprocess.run((env.get("ComSpec", "cmd.exe"), "/d", "/u", "/c", str(batch)),
                                    cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if result.returncode:
            raise BuildError("Visual Studio environment initialization failed")
        new_env = dict(env)
        for line in result.stdout.decode("utf-16-le", errors="replace").splitlines():
            if "=" in line and not line.startswith("="):
                key, value = line.split("=", 1)
                new_env[key] = value
        if not search_tool("cl", new_env, self.root):
            raise BuildError("Visual Studio initialized but cl.exe was not found")
        return new_env

    def choose_generator(self, requested, env, cmake, cross):
        requested = requested or env.get("CMAKE_GENERATOR")
        if requested:
            if requested.lower() in ("visual studio", "vs") or re.fullmatch(r"Visual Studio \d+", requested):
                if self.dry:
                    return requested
                generators = json.loads(self.probe((*cmake, "-E", "capabilities"), env))["generators"]
                choices = [g["name"] for g in generators if g["name"].startswith("Visual Studio")]
                if re.fullmatch(r"Visual Studio \d+", requested):
                    choices = [name for name in choices if name.startswith(requested + " ")]
                if not choices:
                    raise BuildError(f"No matching Visual Studio CMake generator: {requested}")
                return max(choices, key=lambda s: int(s.split()[2]))
            return requested
        if env.get("CMAKE_GENERATOR"):
            return env["CMAKE_GENERATOR"]
        if cross or (search_tool("ninja", env, self.root) and
                     (self.host != "windows" or search_tool("cl", env, self.root) or env.get("CC") or self.dry)):
            return "Ninja"
        if self.dry:
            return "Automatic"
        help_text = self.probe((*cmake, "--help"), env)
        match = re.search(r"^\s*\*\s+(.+?)\s*=", help_text, re.MULTILINE)
        if match:
            return match.group(1).strip()
        raise BuildError("Could not determine CMake default generator; specify --cmake-generator")

    def binding_info(self):
        info = self.data["godotCpp"]
        source = directory(self.root, info["sourceDirectory"], "godot-cpp source")
        if not (source / "SConstruct").is_file():
            raise BuildError(f"Missing godot-cpp SConstruct in {source}")
        libs = inside_project(source, info.get("libraryDirectory", "bin"), "godot-cpp library directory")
        sentinel = inside_project(source, info.get("bindingsFile", "gen/include/godot_cpp/classes/object.hpp"), "bindings file")
        return info, source, libs, sentinel

    @staticmethod
    def binding_libraries(libs, target, configuration, architecture):
        return [libs / f"{prefix}.{target.lower()}.template_{configuration.lower()}{suffix}.{architecture}{ext}"
                for prefix in ("libgodot-cpp", "godot-cpp") for suffix in ("", ".dev") for ext in (".lib", ".a")]

    def ensure_bindings(self, target, architecture, cross=False, force=False, clean=False, deployment_target=None):
        if "godotCpp" not in self.data:
            return
        info, source, libs, sentinel = self.binding_info()
        pending = []
        for cfg in ("Debug", "Release"):
            candidates = self.binding_libraries(libs, target, cfg, architecture)
            if not force and sentinel.is_file() and any(p.is_file() for p in candidates):
                print(f"Using existing godot-cpp ({target.lower()}/{architecture}/{cfg}).")
                continue
            if cross and not force and not self.dry:
                raise BuildError(f"Missing godot-cpp library or bindings for {target}/{architecture}/{cfg}. "
                                 "Rebuild bindings with a matching SCons cross-compiler first.")
            pending.append((cfg, candidates))
        if not pending:
            return
        env = self.msvc_environment(self.env, architecture) if target == self.host == "windows" and not cross else self.env
        commands = []
        for cfg, candidates in pending:
            variables = self.variables(target, cfg, architecture=architecture)
            scons = self.tool("scons", env, variables)
            yes = lambda value: "yes" if value else "no"
            switches = [f"platform={target.lower()}", f"arch={architecture}", f"target=template_{cfg.lower()}",
                        f"dev_build={yes(info.get('debugDevBuild', True) if cfg == 'Debug' else info.get('releaseDevBuild', False))}",
                        f"debug_symbols={yes(cfg == 'Debug' or self.args.debug_symbols_for_release)}",
                        f"use_static_cpp={yes(info.get('useStaticCpp', True))}", f"-j{self.args.jobs}"]
            if target == "macos":
                switches.append(f"macos_deployment_target={deployment_target or '10.15'}")
            switches += [expand(a, variables) for a in info.get("sconsArguments", [])]
            commands.append((cfg, candidates, (*scons, *switches)))
        if clean:
            for cfg, candidates, argv in commands:
                print(f"Cleaning godot-cpp ({target}/{architecture}/{cfg})...")
                self.run((*argv, "--clean"), source, env)
                if not self.dry:
                    for path in candidates:
                        if path.is_file():
                            inside_project(source, str(path), "godot-cpp library").unlink()
        for cfg, candidates, argv in commands:
            print(f"Building godot-cpp ({target}/{architecture}/{cfg})...")
            self.run(argv, source, env)
            if not self.dry and (not sentinel.is_file() or not any(p.is_file() for p in candidates)):
                raise BuildError(f"SCons did not produce expected godot-cpp {cfg} library and bindings")

    def publish(self, library, destinations):
        print(f"GDExtension source: {library}")
        for output in destinations:
            print(f"GDExtension ready: {output}")
        if self.dry:
            return
        if not library.is_file():
            raise BuildError(f"Expected GDExtension library not found: {library}")
        digest = file_hash(library)
        for output in destinations:
            output.parent.mkdir(parents=True, exist_ok=True)
            if not output.is_file() or file_hash(output) != digest:
                shutil.copy2(library, output)
            if file_hash(output) != digest:
                raise BuildError(f"Published library verification failed: {output}")


    def build_extension(self, target, cfg, clean=False, native_host=False, static=False):
        item = self.data["platforms"][target]
        v = self.variables(target, cfg)
        architecture = v["architecture"]
        backend = self.extension["backend"]
        env = dict(self.env)
        toolchain = None if native_host else (self.args.cmake_toolchain_file or item.get("cmakeToolchainFile") or env.get("CMAKE_TOOLCHAIN_FILE"))
        if toolchain:
            toolchain = str((self.root / expand(toolchain, v)).resolve())
            if not Path(toolchain).is_file():
                raise BuildError(f"CMake toolchain file not found: {toolchain}")
        if native_host:
            env.pop("CMAKE_TOOLCHAIN_FILE", None)
        cross = target != self.host or bool(toolchain)
        if cross and backend == "cmake" and not toolchain:
            raise BuildError(f"Cross-compiling for {PLATFORM_NAMES[target]} requires a CMake toolchain file")
        deployment_target = (self.args.macos_deployment_target if target == self.args.platform else None) or item.get("macosDeploymentTarget", "10.15")
        for required in [("CMakeLists.txt" if backend == "cmake" else "SConstruct"), *self.extension.get("requiredFiles", [])]:
            if not inside_project(self.source, expand(required, v), "required file").is_file():
                raise BuildError(f"Missing required file {self.source / required}; initialize dependencies first")
        self.ensure_bindings(target, architecture, cross=cross, deployment_target=deployment_target)
        generator = "SCons"
        if backend == "cmake":
            requested = (None if native_host and toolchain else self.args.cmake_generator) or item.get("cmakeGenerator")
            if native_host and self.args.cmake_toolchain_file:
                requested = item.get("cmakeGenerator")
            requested = requested or env.get("CMAKE_GENERATOR")
            if target == self.host == "windows" and not cross and (not requested or requested.startswith("Ninja")):
                env = self.msvc_environment(env, architecture)
            cmake = self.tool("cmake", env, v)
            generator = self.choose_generator(requested, env, cmake, cross)
        v = self.variables(target, cfg, generator)
        if static:
            v["libraryExtension"] = ".lib" if target == "windows" else ".a"
        name = expand(self.extension.get("libraryName", "{target}.{platformId}.{configuration_lower}.{architecture}{libraryExtension}"), v)
        if not name or Path(name).name != name or name in (".", "..") or "/" in name or "\\" in name:
            raise BuildError("libraryName must be a single filename")
        v["libraryName"] = name
        cmake_dir = self.data["paths"]["cmake"].rstrip("/\\") + "-Static" if static else self.data["paths"]["cmake"]
        v["cmakeDir"] = str(self.path(cmake_dir, v, "CMake build directory"))
        v["artifacts"] = str(self.path(self.data["paths"]["artifacts"], v, "artifact directory"))
        artifact = inside_project(Path(v["artifacts"]), name, "artifact file")
        deployed = inside_project(self.deployment, name, "deployed file")
        library = self.path(self.extension["librarySource"], v, "linked library")
        if backend == "cmake":
            build_dir = Path(v["cmakeDir"])
            if build_dir == self.source or build_dir in self.source.parents:
                raise BuildError("CMake build directory must not contain extension source")
            reset = clean
            cache = build_dir / "CMakeCache.txt"
            if cache.is_file():
                match = re.search(r"^CMAKE_TOOLCHAIN_FILE:[^=]+=(.*)$", cache.read_text(encoding="utf-8", errors="replace"), re.MULTILINE)
                previous = match.group(1).strip() if match else ""
                if normalized_path(previous) != normalized_path(toolchain):
                    print("CMake toolchain changed; refreshing the build tree.")
                    reset = True
            configure = [*cmake, "-S", str(self.source), "-B", str(build_dir),
                         "-DCMAKE_BUILD_TYPE=" + cfg, "-G", generator]
            if target == "windows" and generator.startswith("Visual Studio"):
                vs_arch = {"x86_64": "x64", "x86_32": "Win32", "arm64": "ARM64"}.get(architecture, architecture)
                configure += ["-A", vs_arch]
            if toolchain:
                configure += ["-DCMAKE_TOOLCHAIN_FILE=" + toolchain]
            if target == "macos":
                configure += ["-DCMAKE_OSX_ARCHITECTURES=" + ("x86_64;arm64" if architecture == "universal" else architecture),
                              "-DCMAKE_OSX_DEPLOYMENT_TARGET=" + deployment_target]
            configure += [expand(a, v) for a in self.extension.get("cmakeArguments", []) + item.get("cmakeArguments", [])]
            if static:
                configure.append("-DGODOT_COMPACT_STATIC=ON")
            if reset:
                configure += ["--fresh"]
            print(f"Configuring C++ GDExtension ({PLATFORM_NAMES[target]}/{cfg})...")
            self.run(configure, self.source, env)
            argv = [*cmake, "--build", str(build_dir), "--config", cfg,
                    "--target", self.extension.get("buildTarget", self.extension["target"]), "--parallel", str(self.args.jobs)]
            if reset:
                argv += ["--clean-first"]
            self.run(argv, self.source, env)
        else:
            scons = self.tool("scons", env, v)
            argv = [*scons, *[expand(a, v) for a in self.extension.get("sconsArguments", []) + item.get("sconsArguments", [])]]
            if clean:
                self.run([*argv, "--clean"], self.source, env)
            self.run(argv, self.source, env)
        if static:
            self.publish(library, (artifact,))
            modules = build_dir / "CompactModules"
            if not self.dry:
                for filename in ("config.py", "SCsub", "register_types.h"):
                    if not (modules / "static_gdextension" / filename).is_file():
                        raise BuildError(f"Missing static_gdextension/{filename} in {modules}")
            return modules
        self.publish(library, (artifact, deployed))

    def godot(self, v):
        configured = self.data.get("tools", {}).get("godot")
        override = self.args.godot_path or (self.env.get("GODOT_PATH") if not configured else None)
        if self.args.interactive and getattr(self.args, "customize", False):
            override = ask_path("Godot executable path", override, required=False) or override
        if override or configured:
            result = self.tool("godot", self.env, v, override)
        else:
            result = None
            for name in ("godot_console", "godot4_console", "godot", "godot4"):
                result = self.tool("godot", self.env, v, name, optional=True)
                if result:
                    break
            if result is None and self.args.interactive:
                print("Godot was not found in PATH or GODOT_PATH.")
                result = self.tool("godot", self.env, v, ask_path("Godot executable path", required=True))
            if result is None:
                if self.args.template_only:
                    raise BuildError("No Godot editor found. Supply --godot-version for an editor-free template build.", 127)
                raise BuildError("Godot not found. Specify --godot-path, GODOT_PATH, or tools.godot", 127)
        if self.args.godot_version and len(result) == 1 and not self.args.godot_path and not configured and not getattr(self.args, "customize", False):
            # Prefer a matching sibling of the configured editor, never replace an explicit path.
            editor = Path(result[0])
            sibling = editor.with_name(re.sub(r"(?<=Godot_v)\d+\.\d+(?:\.\d+)?(?=-stable)",
                                              self.args.godot_version, editor.name))
            if sibling != editor and sibling.is_file():
                result = (str(sibling),)
        if self.host == "windows" and len(result) == 1:
            path = Path(result[0])
            if path.suffix.lower() == ".exe" and not path.stem.lower().endswith("_console"):
                console = path.with_name(path.stem + "_console.exe")
                if console.is_file():
                    result = (str(console),)
        if self.args.compact and not self.dry:
            actual = self.probe((*result, "--version"), self.env).strip()
            match = re.search(r"(?m)^(4\.\d+(?:\.\d+)?)\.stable(?:\.|$)", actual)
            if not match:
                raise BuildError(f"Expected a stable Godot 4.x editor at {result[0]}, found {actual!r}")
            detected = release_version(match[1])
            if self.args.godot_version and detected != self.args.godot_version:
                raise BuildError(f"Compact requires Godot {self.args.godot_version}-stable, found {actual!r} "
                                 f"at {result[0]}. Specify the matching editor with --godot-path.")
            self.args.godot_version = detected
            print(f"Detected Godot editor: {actual} ({result[0]})")
        if self.args.godot_version and not self.args.template_only:
            for extension in self.deployment.glob("*.gdextension"):
                minimum = re.search(r'(?m)^\s*compatibility_minimum\s*=\s*"(4\.\d+(?:\.\d+)?)"',
                                    extension.read_text(encoding="utf-8-sig"))
                if minimum and version_key(self.args.godot_version) < version_key(release_version(minimum[1])):
                    raise BuildError(f"{extension.name} requires Godot {minimum[1]} or newer. "
                                     "Use --template-only to build the older engine without exporting this project.")
        return result

    def export_destination(self, target, cfg):
        item = self.data["platforms"][target]
        v = self.variables(target, cfg)
        extension = {"windows": ".exe", "linux": "." + v["architecture"],
                     "macos": ".dmg" if self.host == "macos" else ".zip"}[target]
        v["exportExtension"] = extension
        name = expand(item.get("exportFile", "{projectName}{exportExtension}"), v)
        if not name or Path(name).name != name or name in (".", "..") or "/" in name or "\\" in name:
            raise BuildError("exportFile must be a single filename")
        folder = self.path(self.data["paths"]["export"] + ("-Compact" if self.args.compact else ""), v, "export directory")
        inside_project(self.export_root, str(folder), "export directory")
        return inside_project(folder, name, "export file")

    def wait_output(self, path):
        if self.dry:
            return
        while not windows_output_available(path):
            if not self.args.interactive:
                raise BuildError(f"Export file is in use: {path}. Close the application first.")
            print(f"Export file is in use: {path}. Close the application first.")
            if menu("Export file unavailable:", ["Retry"]) != 0:
                raise Cancelled()

    def compact_template(self, target, static_modules=None):
        build = inside_project(self.root, str(self.source / "Build"), "compact build directory")
        version = self.args.godot_version
        if self.dry and not version:
            print("Would query the editor with --version and build the matching official 4.x-stable tag. "
                  "Pass --godot-version for a version-specific preview.")
            return
        tag = version + "-stable"
        # Reuse the original 4.6.2 cache. Other releases have independent source and object trees.
        engine = build / ("GodotTemplate462" if version == "4.6.2" else f"GodotTemplate-{version}")
        print(f"Godot source: {tag}", flush=True)
        destination = self.compact_template_path(target, static_modules is not None)
        scons = self.tool("scons", self.env, self.variables(target, "Release"))
        git = self.tool("git", self.env, {})

        def check_source():
            revision = self.probe((*git, "-C", str(engine), "rev-parse", "HEAD"), self.env).strip()
            if revision != expected_revision:
                raise BuildError(f"Expected Godot {tag} at {expected_revision} in {engine}, found {revision}")
            if self.probe((*git, "-C", str(engine), "status", "--porcelain"), self.env).strip():
                raise BuildError(f"Expected unmodified Godot sources in {engine}")

        if not self.dry:
            build.mkdir(parents=True, exist_ok=True)
        if not engine.exists():
            if not self.dry:
                refs = self.probe((*git, "ls-remote", "--tags", GODOT_REPOSITORY,
                                   f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"), self.env)
                if not refs.strip():
                    raise BuildError(f"No official {tag} tag. Check --list-godot-versions.")
                revisions = dict(reversed(line.split()) for line in refs.splitlines())
                expected_revision = revisions.get(f"refs/tags/{tag}^{{}}") or revisions[f"refs/tags/{tag}"]
            self.run((*git, "clone", "--depth", "1", "--branch", tag, "--single-branch",
                      GODOT_REPOSITORY, str(engine)), build, self.env)
        elif not self.dry:
            remote = self.probe((*git, "-C", str(engine), "config", "--get", "remote.origin.url"), self.env).strip()
            if remote != GODOT_REPOSITORY:
                raise BuildError(f"Unexpected Godot cache origin in {engine}: {remote}")
            expected_revision = self.probe((*git, "-C", str(engine), "rev-parse",
                                            f"refs/tags/{tag}^{{commit}}"), self.env).strip()
        if not self.dry:
            pin = build / f"godot-{tag}.revision"
            if pin.exists() and pin.read_text(encoding="ascii").strip() != expected_revision:
                raise BuildError(f"Godot release {tag} no longer matches the cached revision in {pin}")
            check_source()
            if not pin.exists():
                pin.write_text(expected_revision + "\n", encoding="ascii")
            print(f"Verified {tag} at {expected_revision}", flush=True)
        sconstruct = engine / "SConstruct"
        platform_name = "linuxbsd" if target == "linux" else target
        flags = ""
        if sconstruct.is_file():
            flags = sconstruct.read_text(encoding="utf-8") + (engine / "platform" / platform_name / "detect.py").read_text(encoding="utf-8")

        def supports(option, since):
            if not flags:
                return version_key(version) >= since  # Offline preview of an uncached version.
            return f'"{option}"' in flags or f"'{option}'" in flags

        modules = ("text_server_adv", "freetype", "svg", "jpg", "webp", "bmp", "mbedtls")
        options = [
            *scons, "platform=" + platform_name, "target=template_release",
            "optimize=size_extra" if supports("size_extra", (4, 5)) else "optimize=size",
            "lto=full", "graphite=no", "production=no", "vulkan=no", "opengl3=yes", "disable_3d=yes",
            "modules_enabled_by_default=no", *(f"module_{name}_enabled=yes" for name in modules),
            f"-j{self.args.jobs}",
        ]
        if static_modules:
            options += ["custom_modules=" + static_modules.as_posix(), "module_static_gdextension_enabled=yes"]
        for option in ("disable_physics_2d", "disable_navigation_2d"):
            if supports(option, (4, 5)):
                options.append(option + "=yes")
        if supports("accesskit_sdk_path", (4, 5)):
            if flags:
                sdk_version = accesskit_version(engine, target)
                sdk = build / f"accesskit-c-{sdk_version}"
                print(f"AccessKit {sdk_version}")
                if not self.dry:
                    prepare_accesskit(sdk, target, sdk_version)
                options.append("accesskit_sdk_path=" + sdk.as_posix())
            else:
                print("Would resolve the AccessKit SDK from the selected release after checkout.")
        if target == "macos":
            if supports("metal", (4, 4)):
                options.append("metal=no")
            bundle = supports("generate_bundle", (4, 3))
            self.run([*options, "arch=x86_64"], engine, self.env)
            self.run([*options, "arch=arm64"] + (["generate_bundle=yes"] if bundle else []), engine, self.env)
            if not bundle and not self.dry:
                with tempfile.TemporaryDirectory(dir=build) as tmp:
                    app = Path(tmp) / "macos_template.app"
                    shutil.copytree(engine / "misc/dist/macos_template.app", app)
                    executable = app / "Contents/MacOS/godot_macos_release.universal"
                    executable.parent.mkdir(exist_ok=True)
                    self.run(["lipo", "-create", "bin/godot.macos.template_release.x86_64",
                              "bin/godot.macos.template_release.arm64", "-output", str(executable)], engine, self.env)
                    shutil.make_archive(str(engine / "bin/godot_macos"), "zip", tmp, app.name)
        else:
            if target == "windows" and supports("d3d12", (4, 3)):
                options.append("d3d12=no")
            self.run([*options, "arch=x86_64"], engine, self.env)
        if self.dry:
            print(f"Expected compact template: {destination}")
            return
        check_source()
        if static_modules:
            enabled = engine / "modules/modules_enabled.gen.h"
            if not enabled.is_file() or "#define MODULE_STATIC_GDEXTENSION_ENABLED" not in enabled.read_text(encoding="utf-8").splitlines():
                raise BuildError("Godot did not enable the static_gdextension module")
        binary = engine / "bin" / destination.name
        if target == "linux":
            llvm = binary.with_name(binary.name + ".llvm")
            if llvm.is_file() and binary.is_file():
                raise BuildError(f"Both GCC and Clang templates exist in {binary.parent}. Keep only the active compiler's output.")
            if llvm.is_file():
                binary = llvm
        if not binary.is_file() or not binary.stat().st_size:
            raise BuildError(f"Missing template: {binary}")
        if target == "macos":
            member = "macos_template.app/Contents/MacOS/godot_macos_release.universal"
            with zipfile.ZipFile(binary) as bundle, tempfile.TemporaryDirectory(dir=build) as tmp:
                if member not in bundle.namelist():
                    raise BuildError(f"Missing macOS template executable in {binary}")
                executable = bundle.extract(member, tmp)
                self.run(["lipo", executable, "-verify_arch", "x86_64", "arm64"], build, self.env)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if target == "windows":
            # Godot silently skips the console launcher if it is missing beside the template.
            wrapper = binary.with_suffix(".console.exe")
            if not wrapper.is_file() or not wrapper.stat().st_size:
                raise BuildError(f"Missing console wrapper: {wrapper}")
            shutil.copy2(wrapper, destination.with_suffix(".console.exe"))
        shutil.copy2(binary, destination)
        print(f"Compact template: {destination} ({destination.stat().st_size / 2**20:.2f} MiB)", flush=True)

    def compact_template_path(self, target, static):
        folder = self.source / "Build" / "CompactTemplates"
        return (folder / "Static" if static else folder) / COMPACT_TEMPLATES[target]

    def export_static(self, command, output, launcher):
        # Detect extra files even when an earlier export left a DLL in the output folder.
        with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
            folder = Path(tmp)
            self.run((*command, str(folder / output.name)), self.project, self.env)
            expected = {folder / dest.name: dest for dest in (launcher, output) if dest}
            for src in expected:
                if not src.is_file() or not src.stat().st_size:
                    raise BuildError(f"Missing or empty static export: {src.name}")
            extras = [p.name for p in folder.iterdir() if p not in expected]
            if extras:
                raise BuildError(f"Unexpected files in static export: {extras}. Check the export preset.")
            for src, dest in expected.items():
                src.replace(dest)

    def execute(self):
        a = self.args
        target, cfg, operation = a.platform, a.configuration, a.operation
        item = self.data["platforms"][target]
        exporting = operation in ("export", "clean-export")
        static = a.compact and item.get("compactStaticLink", False)
        print(f"\nBuild summary\n  Platform: {PLATFORM_NAMES[target]}\n  Architecture: {a.macos_architecture or item['architecture']}"
              f"\n  Build type: {'Debug + Release' if operation == 'rebuild-bindings' else cfg}"
              f"\n  Operation: {'Compact template only' if a.template_only else operation}\n  Parallel jobs: {a.jobs}")
        if a.template_only:
            if not a.godot_version and not self.dry:
                self.godot(self.variables(target, cfg))
            self.compact_template(target)
            return
        if exporting:
            print(f"  Export variant: {'Compact' if a.compact else 'Standard'}")
        if operation != "rebuild-bindings" and self.extension["backend"] == "cmake":
            print(f"  CMake generator: {a.cmake_generator or item.get('cmakeGenerator', 'Automatic')}")
        clean = operation == "clean-export"
        deployment = a.macos_deployment_target or item.get("macosDeploymentTarget", "10.15")
        if not (self.project / "project.godot").is_file():
            raise BuildError(f"Missing project.godot in {self.project}")
        if operation != "rebuild-bindings":
            variables = self.variables(target, cfg)
            backend = self.extension["backend"]
            required = ["CMakeLists.txt" if backend == "cmake" else "SConstruct",
                        *self.extension.get("requiredFiles", [])]
            for name in required:
                if not inside_project(self.source, expand(name, variables), "required file").is_file():
                    raise BuildError(f"Missing required file: {name}. Initialize dependencies first.")
            if backend == "cmake":
                toolchain = a.cmake_toolchain_file or item.get("cmakeToolchainFile") or self.env.get("CMAKE_TOOLCHAIN_FILE")
                if target != self.host and not toolchain:
                    raise BuildError(f"Cross-compiling for {PLATFORM_NAMES[target]} requires a CMake toolchain file")
                if toolchain and not (self.root / expand(toolchain, variables)).resolve().is_file():
                    raise BuildError(f"CMake toolchain file not found: {toolchain}")
                self.tool("cmake", self.env, variables)
        if exporting:
            preset = item.get("compactExportPreset" if a.compact else "exportPreset")
            if static:
                preset = item.get("compactStaticExportPreset", preset)
            preset_file = self.project / "export_presets.cfg"
            if not preset or not preset_file.is_file():
                raise BuildError(f"Export preset not configured for {PLATFORM_NAMES[target]}")
            presets = preset_file.read_text(encoding="utf-8-sig")
            if preset not in re.findall(r'^name\s*=\s*"([^"]+)"', presets, re.MULTILINE):
                raise BuildError(f"Godot export preset not found: {preset}")
            if a.compact:
                blocks = re.split(r'(?m)^\[preset\.\d+\]\s*$', presets)
                block = next(b for b in blocks if re.search(r'(?m)^name\s*=\s*"' + re.escape(preset) + '"', b))
                match = re.search(r'(?m)^custom_template/release\s*=\s*"([^"]+)"', block)
                expected = self.compact_template_path(target, static)
                if not match or (self.project / match[1].removeprefix("res://")).resolve() != expected:
                    raise BuildError(f"Set custom_template/release for {preset} to {expected}")
            output = self.export_destination(target, cfg)
            launcher = None
            if static and re.search(r'(?m)^debug/export_console_wrapper\s*=\s*2\s*$', block):
                launcher = output.with_suffix(".console.exe" if target == "windows" else ".sh")
                print(f"Console launcher: {launcher}")
            godot = self.godot(self.variables(target, cfg))
            print(f"Godot: {godot[0]}\nExport destination: {output}")
            self.wait_output(output)
            if a.compact and not static:
                self.compact_template(target)
        if operation == "rebuild-bindings" or (clean and "godotCpp" in self.data):
            if target != self.host or a.cmake_toolchain_file or item.get("cmakeToolchainFile"):
                print("Cross-compiling godot-cpp requires compatible SCons compiler tools; CMake toolchain files do not configure SCons.")
            self.ensure_bindings(target, a.macos_architecture or item["architecture"],
                                 cross=target != self.host or bool(a.cmake_toolchain_file or item.get("cmakeToolchainFile")),
                                 force=True, clean=clean or (a.godot_cpp_rebuild_mode or "clean") == "clean",
                                 deployment_target=deployment)
        if operation == "rebuild-bindings":
            return
        cross = target != self.host or bool(a.cmake_toolchain_file or item.get("cmakeToolchainFile") or self.env.get("CMAKE_TOOLCHAIN_FILE"))
        if exporting and (cross or cfg == "Release"):
            if not self.data["platforms"].get(self.host, {}).get("enabled") and not (a.compact and target == self.host):
                raise BuildError(f"Export requires a configured and enabled host Debug GDExtension ({PLATFORM_NAMES[self.host]})")
            self.build_extension(self.host, "Debug", clean, native_host=True)
        modules = self.build_extension(target, cfg, clean, static=static)
        if static:
            self.compact_template(target, modules)
        if exporting:
            if not self.dry:
                output.parent.mkdir(parents=True, exist_ok=True)
                ignore_file = self.export_root / ".gdignore"
                if not ignore_file.exists():
                    ignore_file.touch()
            self.wait_output(output)
            print(f"Exporting {preset} ({cfg})...")
            command = (*godot, "--headless", "--path", str(self.project), "--export-" + cfg.lower(), preset)
            if static and not self.dry:
                self.export_static(command, output, launcher)
                print(f"Static export completed: {output}")
                return
            previous = output.stat().st_mtime_ns if not self.dry and output.is_file() else None
            self.run((*command, str(output)), self.project, self.env)
            if not self.dry and (not output.is_file() or output.stat().st_size == 0):
                raise BuildError(f"Godot did not produce the expected file: {output}")
            if not self.dry and previous is not None and output.stat().st_mtime_ns == previous:
                raise BuildError(f"Godot did not update the existing export: {output}")
            print(f"Export completed: {output}" if not self.dry else f"Expected export: {output}")


def make_parser():
    parser = argparse.ArgumentParser(description="Portable Godot C++ build and export runner")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--interactive", action="store_true", help="Show interactive menus")
    mode.add_argument("--non-interactive", action="store_true", help="Never prompt for input")
    parser.add_argument("--project-root", default=".", help="Workspace directory (default: current directory)")
    parser.add_argument("--config", help=f"Project-relative configuration (default: {CONFIG_NAME})")
    parser.add_argument("--operation", help="build, export, rebuild-bindings, clean-export, or configured operation")
    parser.add_argument("--configuration", choices=("Debug", "Release"))
    parser.add_argument("--platform", type=platform_id, help="Target platform: windows, macos, or linux (case-insensitive)")
    parser.add_argument("--compact", action="store_true", help="Build a compact Godot 2D template and export Release")
    parser.add_argument("--godot-version", type=release_version, metavar="4.X[.Y]",
                        help="Stable version for Compact (default: detect from godot --version)")
    parser.add_argument("--list-godot-versions", action="store_true", help="List official stable 4.x tags and exit")
    parser.add_argument("--template-only", action="store_true", help="Build only the compact template (implies --compact)")
    parser.add_argument("--jobs", type=positive_int, help="Parallel jobs (CPU count, capped at 8 by default for Compact)")
    parser.add_argument("--cmake-generator")
    parser.add_argument("--cmake-toolchain-file")
    parser.add_argument("--godot-path")
    parser.add_argument("--godot-cpp-rebuild-mode", choices=("clean", "incremental"))
    parser.add_argument("--debug-symbols-for-release", action="store_true")
    parser.add_argument("--macos-architecture", choices=("universal", "x86_64", "arm64"))
    parser.add_argument("--macos-deployment-target")
    parser.add_argument("--dry-run", action="store_true", help="Print commands without executing or writing files")
    parser.add_argument("--validate-config", action="store_true")
    parser.add_argument("--source-dir")
    parser.add_argument("--configure-preset")
    parser.add_argument("--build-preset")
    parser.add_argument("--scons", action="store_true")
    parser.add_argument("--scons-arg", action="append", default=[])
    return parser


def main(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    a = make_parser().parse_args(raw)
    try:
        if a.list_godot_versions:
            if a.dry_run:
                print(f"Would list stable Godot 4.x tags from {GODOT_REPOSITORY}")
            else:
                print("\n".join(official_versions()))
            return 0
        root = Path(a.project_root).expanduser().resolve()
        if not root.is_dir():
            raise BuildError(f"Project directory does not exist: {root}")
        host = PLATFORM_IDS.get(platform.system().lower())
        if not host:
            raise BuildError("Unsupported host platform")
        a.explicit_configuration = a.configuration is not None
        a.compact = a.compact or a.template_only
        a.explicit_jobs = a.jobs is not None
        if not a.explicit_jobs:
            a.jobs = os.cpu_count() or 1
            if a.compact:
                a.jobs = min(a.jobs, 8)
        a.configuration = a.configuration or ("Release" if a.compact else "Debug")
        a.platform = a.platform or host
        a.operation = a.operation or ("export" if a.compact else "build")
        if not a.operation.strip():
            raise BuildError("Operation must not be empty")
        config = inside_project(root, a.config or CONFIG_NAME, "configuration path")
        if (a.compact or a.godot_version) and not config.is_file():
            raise BuildError("Compact builds require a version 2 configuration")
        fallback = any((a.source_dir, a.configure_preset, a.build_preset, a.scons, a.scons_arg))
        v = {"project_root": str(root), "configuration": a.configuration,
             "configuration_lower": a.configuration.lower(), "platform": PLATFORM_NAMES[a.platform],
             "platform_lower": a.platform, "platformName": PLATFORM_NAMES[a.platform],
             "platformId": a.platform, "jobs": str(a.jobs)}
        if config.is_file():
            if fallback:
                raise BuildError("Project configuration exists; do not combine it with explicit fallback options")
            data = read_json(config)
            if isinstance(data, dict) and data.get("version") == 2:
                data = load_native(config)
                if a.validate_config:
                    print(f"Configuration valid: {config}")
                    return 0
                # Root/config-only invocations also open the menu in a real terminal.
                mode_only = not any(word.startswith("--") and word.split("=")[0] not in
                                    ("--project-root", "--config") for word in raw)
                a.interactive = a.interactive or (mode_only and not a.non_interactive and sys.stdin.isatty())
                # A bare invocation is interactive even when input is piped (e.g. scripted menu tests).
                if not raw:
                    a.interactive = True
                if a.interactive:
                    print(f"\n========================================\n {data['project']['name']} - Build & Export\n========================================")
                    choose_interactive(a, data, host)
                if a.operation in data.get("operations", {}):
                    if a.compact or a.godot_version:
                        raise BuildError("Compact builds require the native export operation, not a custom override")
                    native = NativeBuild(root, data, a, host)
                    if a.platform not in data["platforms"] or not data["platforms"][a.platform]["enabled"]:
                        raise BuildError(f"Platform not enabled: {PLATFORM_NAMES[a.platform]}")
                    return run_steps(operation_steps(root, data, a.operation,
                                                     native.variables(a.platform, a.configuration)), a.dry_run)
                if a.operation not in STANDARD_OPERATIONS:
                    raise BuildError(f"Operation '{a.operation}' is not configured")
                validate_options(a, data, host)
                # A compact dry run previews the commands on the target host.
                NativeBuild(root, data, a, a.platform if a.compact and a.dry_run else host).execute()
                print("Dry run: no commands executed." if a.dry_run else "Build operation completed successfully.", flush=True)
                return 0
            if a.compact or a.godot_version:
                raise BuildError("Compact builds require a version 2 configuration")
            if a.interactive:
                raise BuildError("Interactive mode requires a version 2 configuration")
            if a.validate_config:
                load_config(config)
                print(f"Configuration valid: {config}")
                return 0
            return run_steps(config_steps(root, config, a.operation, v), a.dry_run)
        if a.config or a.validate_config:
            raise BuildError(f"Specified configuration does not exist: {config}")
        if a.interactive:
            raise BuildError("Interactive mode requires a version 2 configuration")
        return run_steps(fallback_steps(a, root, v), a.dry_run)
    except Cancelled:
        print("Cancelled.")
        return 0
    except BuildError as exc:
        print(f"Error: {exc}", file=sys.stderr, flush=True)
        return exc.code
    except (OSError, UnicodeError, zipfile.BadZipFile) as exc:
        print(f"Error: {exc}", file=sys.stderr, flush=True)
        return 1
    except KeyboardInterrupt:
        print("Build interrupted.", file=sys.stderr, flush=True)
        return 130


if __name__ == "__main__":
    sys.exit(main())

