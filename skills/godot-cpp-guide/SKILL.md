---
name: godot-cpp-guide
description: "Develop, modify, review, build, and export Godot C++ GDExtension projects. Use for godot-cpp API, class registration, CMake, SCons, and headless compilation or export."
---

# Godot C++ Guide

## Workflow

1. Identify the project root, AGENTS.md, Godot/godot-cpp versions, and existing build process. The Godot project and GDExtension source directories may differ.
2. Follow the project's existing naming conventions and architecture first. If no explicit conventions exist, refer to the [C++ Coding Style](references/cpp-style.md).
3. Prefer Godot APIs, containers, ownership models, and lifecycle management rules compatible with the current version. Use the C++ STL when necessary.
4. Use UTF-8 and LF unless the project specifies otherwise.
5. After modifying C++ code, run a non-interactive Debug build. Verify the exit code and actual artifacts, not just the output text.

## Build Entry Point

`<skill-dir>` is the actual installation directory of this skill. Do not hardcode its installation path. Run the following from the project root:

```shell
python "<skill-dir>/scripts/build.py"
```

The interactive menu provides options for the platform, operation, build type, export variant, parallel jobs, CMake generator, toolchain, and applicable godot-cpp/Godot settings. Operations include `export` (build and export), `build` (build only), `rebuild-bindings` (rebuild godot-cpp for Debug and Release), and `clean-export` (clean, rebuild, and export). Standard builds require an enabled platform. Compact exports require a separate opt-in.

AI agents and CI must use non-interactive mode without relying on menus or waiting for input:

```shell
python "<skill-dir>/scripts/build.py" --non-interactive --project-root . --operation build --configuration Debug
python "<skill-dir>/scripts/build.py" --non-interactive --project-root . --operation export --configuration Release --platform windows --godot-path "C:/Godot/godot.exe"
python "<skill-dir>/scripts/build.py" --non-interactive --project-root . --operation rebuild-bindings --godot-cpp-rebuild-mode incremental
```

Use `--help` to view all arguments and `--dry-run` to preview the planned commands. A dry run does not execute builds or write files and may not determine the actual generator or tool versions. Non-interactive mode defaults to the build operation, Debug configuration, and host platform. Interactive mode defaults to the export operation and Release configuration.

## Compact desktop exports

Projects using the Godot 4.x 2D profile can opt in with `platforms.<id>.compactExportPreset`. Use a distinct preset with `custom_template/release` pointing to the corresponding file under the extension's `Build/CompactTemplates/` directory. Check the [profile requirements](references/scons.md#compact-desktop-templates) before enabling it. A disabled platform with this preset is available for Compact only.

The Release export menu offers Standard (default), Compact and Compact template only. Release clean-export also offers Compact. The default job count for Compact is limited to 8. The following commands run on the target host.

```shell
python "<skill-dir>/scripts/build.py" --non-interactive --compact --jobs 8
python "<skill-dir>/scripts/build.py" --list-godot-versions
python "<skill-dir>/scripts/build.py" --non-interactive --template-only --godot-version 4.7.2
python "<skill-dir>/scripts/build.py" --non-interactive --operation clean-export --configuration Release --compact
```

Compact defaults to the selected editor’s `--version`. Use `--godot-path` to select an installed editor. The menu also accepts manual input or a selection from the official stable 4.x tags. `--list-godot-versions` queries those tags using Git. `--godot-version` accepts a stable version such as `4.7`, `4.7.2` or `4.5.1-stable`. Full exports require a matching editor and must respect the deployed GDExtension minimum version. The runner does not install editors.

`--compact` defaults to a Release export and appends `-Compact` to the export directory. `--template-only` skips the GDExtension and export. Supply `--godot-version` with it to skip editor discovery too. Dry runs never probe executables or access the network. To preview SCons arguments use an explicit version, for example `--template-only --dry-run --platform macos --godot-version 4.7.2`. Debug, build-only, custom overrides and binding-only operations do not accept Compact.

For a standalone Windows or Linux executable, a CMake project can opt into `platforms.<id>.compactStaticLink` (default `false`). This requires a project-provided Godot module, a static archive target and a matching export preset. The preset can also include a console launcher. See [static linking](references/scons.md#static-linking). The editor and Standard exports still use shared libraries. Template-only builds remain independent of the application.

## Project Configuration

Use camelCase for configuration fields (for example, `gdExtension` and `macosDeploymentTarget`) and lowercase platform identifiers: `windows`, `macos`, and `linux`. Windows, macOS, and Linux are used for display names and output directories only. For new configurations, prefer `{platformId}` for lowercase identifiers and `{platformName}` for official display names. The legacy placeholders `{platform_lower}` and `{platform}` remain supported. The CLI argument `--platform` still accepts case-insensitive variants.

Create `godot-cpp.build.json` in the project root. Start with the [configuration template](assets/godot-cpp.build.example.json), complete it according to the [JSON Schema](assets/godot-cpp.build.schema.json), and validate it:

```shell
python "<skill-dir>/scripts/build.py" --project-root . --validate-config
```

- `project`: The Godot project directory (relative to the workspace) and application name.
- `gdExtension`: The source directory, CMake/SCons backend, target, output library source, and deployment directory. CMake and SCons arguments are declared by the project.
- `godotCpp`: Settings for standalone godot-cpp sources, static libraries, and generated bindings. Omit this field if the project backend manages them itself.
- `paths`: The CMake build tree, final GDExtension artifacts, Godot export directory, and export root directory.
- `platforms`: Whether each platform is enabled, its architecture, export preset, toolchain, and other settings.
- `tools`: Optional executable paths or argv prefixes. When unspecified, tools are located through PATH. Godot also supports GODOT_PATH.
- `operations`: Optional project-specific command overrides (an argv array or workingDirectory + commands). Standard native operations do not require overrides.

Paths are relative to the workspace, except that `godotCpp.libraryDirectory` and `bindingsFile` are relative to the godot-cpp directory, and `requiredFiles` is relative to the extension source directory. Absolute output paths must still be inside the workspace. Toolchains and external tools may be located outside it. Common placeholders include `{project_root}`, `{projectRoot}`, `{extensionRoot}`, `{target}`, `{projectName}`, `{platform}`, `{platform_lower}`, `{architecture}`, `{configuration}`, `{configuration_lower}`, `{generator}`, `{jobs}`, `{deploymentDirectory}`, `{exportRoot}`, and `{libraryExtension}`. Library source paths may also use `{cmakeDir}`, `{artifacts}`, and `{libraryName}`; export filenames may use `{exportExtension}`. The configuration file may optionally specify `$schema` with the actual schema path for editor assistance.

When no configuration file exists, use an explicit fallback only if the project is confirmed to support CMake Presets or SCons (see [CMake](references/cmake.md) and [SCons](references/scons.md)). Do not guess build targets or presets, or treat a dependency's SConstruct as the application build entry point. The legacy version 1 command contract remains supported in non-interactive mode.

## Validation and Cleanup

- For routine C++ modifications, run only a Debug build. Rebuild bindings or run clean-export only when requested by the user or when cleanup is confirmed to be necessary, avoiding unnecessary build time.
- Before a Release or cross-platform export, build the host Debug GDExtension. Cross-platform CMake builds require a compatible toolchain and godot-cpp static libraries. A CMake toolchain does not automatically configure SCons.
- Confirm that the Godot version, export preset, export templates, and target architecture are compatible. If a Windows export file is in use, close the application first; do not forcibly terminate it.
- Verify the exit code, final artifacts, and deployment locations. Stop subsequent commands on failure. If actual compilation or export cannot be performed, disclose what remains unverified. Do not treat a dry run as an actual build.
