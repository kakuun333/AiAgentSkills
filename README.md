# AiAgentSkills

**English** · [繁體中文](README.zh-TW.md)

Each skill lives in its own directory under `skills/`. Use Git sparse-checkout to select the skills you need.

## Available skills

[git-commit-conventions](skills/git-commit-conventions/) defines the format, allowed types, and Traditional Chinese wording for Git commit messages.

## Select skills

Run these commands where you want to store `AiAgentSkills`. Git checks out both root README files and the selected directory under `skills/`.

```sh
git clone --sparse --filter=blob:none https://github.com/kakuun333/AiAgentSkills.git
cd AiAgentSkills
git sparse-checkout set skills/git-commit-conventions
```

To select several skills at once, list all desired directories after `set`, separated by spaces. Use `git sparse-checkout add` to extend the current selection. Run `git sparse-checkout list` to see which directories you selected.

## Update all selected skills

Run this command inside `AiAgentSkills`. Git remembers your directory selection.

```sh
git pull --ff-only
```

