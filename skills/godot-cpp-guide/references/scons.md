# SCons Builds

The SCons backend of a Godot C++ project and the standalone godot-cpp dependency are separate build targets.

## Project Backend

If the extension's SConstruct supports the following arguments, specify them in the `gdExtension` object of the version 2 configuration:

```json
{
    "sourceDirectory": "Native",
    "target": "MyExtension",
    "backend": "scons",
    "deploymentDirectory": "bin",
    "librarySource": "{extensionRoot}/bin/{libraryName}",
    "sconsArguments": [
        "platform={platformId}",
        "arch={architecture}",
        "target=template_{configuration_lower}",
        "-j{jobs}"
    ]
}
```

The actual arguments and output filenames must follow the project's SConstruct. If the extension backend builds godot-cpp itself, there is no need to configure a separate `godotCpp` dependency.

## Standalone godot-cpp

Set `godotCpp.sourceDirectory` to the godot-cpp directory containing SConstruct. Routine builds verify the Debug and Release static libraries and generated bindings without rebuilding existing dependencies. Explicit rebuilds:

```shell
python "<skill-dir>/scripts/build.py" --non-interactive --operation rebuild-bindings --godot-cpp-rebuild-mode incremental
python "<skill-dir>/scripts/build.py" --non-interactive --operation rebuild-bindings --godot-cpp-rebuild-mode clean
```

Clean mode removes only SCons targets and matching library flavors for the selected platform, architecture, and Debug/Release configurations. Cross-platform compilation requires a separately configured compatible SCons toolchain.

## Compact desktop templates

The optional Compact profile targets native 2D GDExtensions using Godot 4.6.2, OpenGL, advanced text shaping and SVG/JPG/WebP/BMP decoding. It omits 3D, physics, navigation, GDScript, Vulkan, Metal and D3D12. Confirm the project can run with these modules. Git and SCons are required. The first build downloads the pinned upstream Godot sources and verifies the static AccessKit SDK checksum. The build checks the source revision and clean working tree before and after compilation.

Set `compactExportPreset` in the corresponding platform object, for example `"compactExportPreset": "Windows Desktop Compact"`. In Godot, duplicate the platform's export preset and set its Release template under `res://<extension-directory>/Build/CompactTemplates/` as follows.

| Host | Architecture | Release template |
| --- | --- | --- |
| Windows (MSVC) | x86_64 | `godot.windows.template_release.x86_64.exe` |
| macOS (Xcode) | universal | `godot_macos.zip` |
| Linux | x86_64 | `godot.linuxbsd.template_release.x86_64` |

Set `debug/export_console_wrapper=2` on the preset to include the platform launcher. Windows stages the companion console executable. macOS verifies both architecture slices with `lipo`. Enable ETC2/ASTC import for universal macOS exports.

## Explicit Fallback Without a Configuration File

```shell
python "<skill-dir>/scripts/build.py" --project-root . --source-dir Native --scons "--scons-arg=platform={platformId}" "--scons-arg=target=template_{configuration_lower}" "--scons-arg=-j{jobs}" --configuration Debug
```

Each `--scons-arg` passes one argv entry. Do not guess unknown SConstruct arguments.
