# AiAgentSkills

**English** · [繁體中文](README.zh-TW.md)

We recommend the [Vercel Skills CLI](https://github.com/vercel-labs/skills) for installing skills in your project.

## Install skills

Run this command from your project root and choose the skills and agents you want to use.

```sh
npx skills add kakuun333/AiAgentSkills
```

To install a single skill, run the corresponding command.

[git-commit-conventions](skills/git-commit-conventions/) defines the format, allowed types, and Traditional Chinese wording for Git commit messages.

```sh
npx skills add kakuun333/AiAgentSkills --skill git-commit-conventions
```

[godot-cpp-guide](skills/godot-cpp-guide/) covers Godot C++ GDExtension development, builds, and exports with CMake and SCons.

```sh
npx skills add kakuun333/AiAgentSkills --skill godot-cpp-guide
```

## Update installed skills

Check for updates from your project root, then update installed skills.

```sh
npx skills check
npx skills update
```

## Sync manually with Git

To manage the source files directly with Git, use sparse-checkout to select the directories you need.

```sh
git clone --sparse --filter=blob:none https://github.com/kakuun333/AiAgentSkills.git
cd AiAgentSkills
git sparse-checkout set skills/git-commit-conventions
```

To select several skills at once, list all desired directories after `set`, separated by spaces. Use `git sparse-checkout add` to extend the current selection. Run `git sparse-checkout list` to see which directories you selected.

To update a sparse checkout, run the following command inside `AiAgentSkills`. Git remembers your directory selection.

```sh
git pull --ff-only
```

