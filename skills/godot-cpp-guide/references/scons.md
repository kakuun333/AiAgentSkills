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

The Compact profile targets Godot 4.x native 2D GDExtensions using OpenGL, advanced text shaping and image decoding. It disables 3D, GDScript and non-OpenGL renderers. The script checks SCons options in the selected release before disabling 2D physics and navigation or using `optimize=size_extra`. Older releases may retain extra features. Confirm that the project can run with the selected modules.

The first build resolves the exact upstream `X.Y[.Z]-stable` Git tag. Subsequent builds verify the cached tag, revision, origin and clean source tree. If the engine supports AccessKit, the build reads the required version from the upstream installer or platform workflow and verifies the SDK against a known SHA-256 or the official GitHub release asset digest. Each version has a separate source and object cache. Building a different version updates the active template in `Build/CompactTemplates/` and exports share the `Release-Compact` output directory. A listed tag is not a guarantee of toolchain or extension compatibility.

Set `compactExportPreset` in the corresponding platform object, for example `"compactExportPreset": "Windows Desktop Compact"`. In Godot, duplicate the platform's export preset and set its Release template under `res://<extension-directory>/Build/CompactTemplates/` as follows.

| Host | Architecture | Release template |
| --- | --- | --- |
| Windows (MSVC) | x86_64 | `godot.windows.template_release.x86_64.exe` |
| macOS (Xcode) | universal | `godot_macos.zip` |
| Linux | x86_64 | `godot.linuxbsd.template_release.x86_64` |

Set `debug/export_console_wrapper=2` on the preset to include the platform launcher. Windows stages the companion console executable. macOS verifies both architecture slices with `lipo`. Enable ETC2/ASTC import for universal macOS exports.

### Static linking

Set `compactStaticLink` to `true` for a Windows or Linux x86_64 CMake project that supplies a static Godot module. Keep `compactExportPreset` configured. Set `compactStaticExportPreset` to select a separate preset when static linking is enabled. Otherwise the runner uses `compactExportPreset`. macOS and other projects default to dynamic loading.

1. Build the host Debug library for the editor as usual. The runner configures Release in a separate CMake tree ending in `-Static`, with `-DGODOT_COMPACT_STATIC=ON`. Use `{libraryExtension}` in library names so the archive resolves to `.lib` or `.a`. Keep the archive out of the project's deployment directory.
2. Have CMake provide `CompactModules/static_gdextension/` under the build tree. Include `config.py`, `SCsub`, `register_types.h` and the module implementation. Link the archive and its dependencies in SCsub. Use SCons file nodes for archives so changes trigger relinking. Register the extension entry point once before Godot initializes scene extensions. With Godot 4.6, use `GDExtensionManager::load_extension_from_function` and a `libgodot://` path.
3. The runner passes `custom_modules` and `module_static_gdextension_enabled=yes` to SCons. Point the static preset at the matching template in `Build/CompactTemplates/Static/`. Embed the PCK and exclude the linked extension's `.gdextension` descriptor. Set `debug/export_console_wrapper=2` to keep a terminal launcher beside the executable (`.console.exe` on Windows or `.sh` on Linux). The runner verifies the executable and any requested launcher, then rejects unexpected files such as extension libraries.
4. Run the executable in a clean folder with no shared extension library. Check startup and shutdown. System libraries may still be required.

The ordinary `--template-only` operation builds a reusable engine template without the application. Run a full `--compact` export to update the statically linked executable.

## Explicit Fallback Without a Configuration File

```shell
python "<skill-dir>/scripts/build.py" --project-root . --source-dir Native --scons "--scons-arg=platform={platformId}" "--scons-arg=target=template_{configuration_lower}" "--scons-arg=-j{jobs}" --configuration Debug
```

Each `--scons-arg` passes one argv entry. Do not guess unknown SConstruct arguments.
