# CMake Builds

Prefer the version 2 `godot-cpp.build.json` in the project root. Set `gdExtension.backend` to `cmake` and specify `sourceDirectory`, `target`, `librarySource`, `cmakeArguments`, and `paths`. The CMake target must actually produce the shared library specified by `librarySource`. The project is responsible for CMake's output directories and naming rules.

```shell
python "<skill-dir>/scripts/build.py" --non-interactive --operation build --configuration Debug --cmake-generator Ninja
```

On Windows, the Visual Studio Developer Environment can be initialized automatically. If a compiler or generator is specified, respect the project and environment settings. CMake 3.25+ supports `--fresh`, which is used for clean builds. macOS Universal uses x86_64 + arm64. Cross-platform CMake builds require `--cmake-toolchain-file` or a per-platform `cmakeToolchainFile`. CMake caches account for differences in generator, toolchain, platform, architecture, and build type. A toolchain change triggers reconfiguration.

## Explicit Fallback Without a Configuration File

Confirm the configure preset, build preset, and source directory specified in CMakePresets.json or CMakeUserPresets.json:

```shell
python "<skill-dir>/scripts/build.py" --project-root . --source-dir Native --configure-preset debug --build-preset debug --configuration Debug
```

For a single-config generator, CMAKE_BUILD_TYPE is determined by the configure preset; `--config` does not change it. If neither a preset nor a project configuration exists, do not guess build targets or arguments. Complete the required configuration first.
