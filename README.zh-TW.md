# AiAgentSkills

[English](README.md) · **繁體中文**

建議使用 [Vercel Skills CLI](https://github.com/vercel-labs/skills) 在專案中安裝需要的 skill。

## 安裝 skill

在目標專案的根目錄執行下列指令，選擇要安裝的 skill 和使用的 AI 助理。

```sh
npx skills add kakuun333/AiAgentSkills
```

若要只安裝一個 skill，請使用對應的指令。

[git-commit-conventions](skills/git-commit-conventions/) 規範 Git 提交訊息的格式、可用類型與繁體中文用語。

```sh
npx skills add kakuun333/AiAgentSkills --skill git-commit-conventions
```

[godot-cpp-guide](skills/godot-cpp-guide/) 提供 Godot C++ GDExtension 開發、建置與匯出指南，涵蓋 CMake 和 SCons。

```sh
npx skills add kakuun333/AiAgentSkills --skill godot-cpp-guide
```

## 更新已安裝的 skill

在目標專案根目錄檢查更新，再更新已安裝的 skill。

```sh
npx skills check
npx skills update
```

## 使用 Git 手動同步

如果你想直接用 Git 管理原始檔，可以用 sparse-checkout 選取需要的目錄。

```sh
git clone --sparse --filter=blob:none https://github.com/kakuun333/AiAgentSkills.git
cd AiAgentSkills
git sparse-checkout set skills/git-commit-conventions
```

若要一次選取多個 skill，請在 `set` 後列出所有需要的目錄，以空格分隔。若要保留目前的選擇並新增目錄，請使用 `git sparse-checkout add`。執行 `git sparse-checkout list` 可查看目前的選擇。

若要更新用 sparse-checkout 選取的 skill，請在 `AiAgentSkills` 目錄內執行以下指令。Git 會記住你選取的目錄。

```sh
git pull --ff-only
```
