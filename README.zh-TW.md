# AiAgentSkills

[English](README.md) · **繁體中文**

每個 skill 都放在 `skills/` 下的獨立目錄。你可以用 Git sparse-checkout 選取需要的 skill。

## 可用的 skill

[git-commit-conventions](skills/git-commit-conventions/) 規範 Git 提交訊息的格式、可用類型與繁體中文用語。

## 選取 skill

在想存放 `AiAgentSkills` 的位置執行以下指令。Git 會保留根目錄的兩份 README，並從 `skills/` 取出指定的目錄。

```sh
git clone --sparse --filter=blob:none https://github.com/kakuun333/AiAgentSkills.git
cd AiAgentSkills
git sparse-checkout set skills/git-commit-conventions
```

若要一次選取多個 skill，請在 `set` 後列出所有需要的目錄，以空格分隔。若要保留目前的選擇並新增目錄，請使用 `git sparse-checkout add`。執行 `git sparse-checkout list` 可查看目前的選擇。

## 更新所有已選取的 skill

在 `AiAgentSkills` 目錄內執行以下指令。Git 會記住你選取的目錄。

```sh
git pull --ff-only
```
