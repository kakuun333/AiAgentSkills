# MmtmAssistant 的 Slint 原生驗證

只選與變更有關的案例。以下路徑從專案根目錄起算。先核對 `AGENTS.md`、`CMakeLists.txt` 與實際存在的測試，`Docs/CFUC.zh-TW.md` 也收錄了舊版量測。

## 建置、升級與異常

- 分開查 `Dependencies/slint` 的 tag、該建置目錄內 `Dependencies/slint/slint-compiler.exe --version` 和 `SlintUi/slint-project.json` 的 `main`、`edition`。目前 release 1.19.1 使用 edition 1.19。主程式將專案檔交給 `slint_target_sources`，獨立測試入口沿用相同 `EDITION`。升級時檢查條件或重複元素、繼承 Layout 的尺寸、部分 state 未設定的預設值及已淘汰的屬性。
- 一般修改從根目錄執行下列 Debug 建置。需要 Release 才切換組態。單跑 Slint 編譯器可先定位語言問題，完整驗證還包括 C++ 編譯及連結。

```powershell
rtk proxy powershell -NoProfile -File .\Scripts\BuildProject.ps1 -NonInteractive -Platform Windows -Operation BuildOnly -BuildType Debug -CMakeGenerator Ninja
```

- 若同組態已有建置，先確認它使用的目錄與進度，避免同時改寫 Ninja 記錄。若執行中程式占用發布路徑，保留使用者程序。可用同一腳本的 `ConfigureOnly`，接著在 MSVC x64 開發環境用相同目錄建置需要的 Target。檢查 `Artifacts` 與 `Build/Windows/x86_64/Debug` 各自的產物，分清編譯、連結與發布。單一實例可能只喚回舊程序，驗證視窗前先辨認實際執行檔。
- 若結構或 Binding 改動後出現退出時堆疊錯誤、舊文案或新舊畫面不一致，先核對組態與產物。用 `ninja -C <建置目錄> -t query app-window.h` 查來源、字型與 PO 相依，再用 `-t deps <物件檔>` 查包含產生標頭的編譯單元。注意本地化 MSVC 的 `/showIncludes` 前綴，檢查相關檔案是否實際重編。確認快取損壞才依專案指示 `CleanBuild`，保留 Debug 檢查。

## 依變更挑測試

`Tests/` 為選用的本機目錄。從 `Tests/LocalTests.cmake` 確認 Target、入口和相依，再讀對應的 `main` 核對參數。缺少本機測試時按需要建立小型測試或使用既有可行驗證，勿將測試設定放進正式 Target。用隔離工作目錄、假帳號與模擬傳輸，避免測試讀寫正式資料。

下表提供測試入口與建議驗收條件。逐項確認測試實際斷言了哪些結果，缺少的部分另測或標記未驗證。例如 `SearchFocusTests.cpp` 啟用減少動態效果，無法單憑它判定一般動畫或拖曳選字正常。

| 變更 | 專案已有的測試入口範例 | 建議驗收條件 |
| --- | --- | --- |
| 開關與卡片 | `MmtmSwitchTests`、`MmtmNestedCardTests` | 點卡片與直接點開關各提案一次，拒絕後值保持，回填不再送出 |
| 搜尋、彈窗與焦點 | `MmtmSearchFocusTests`、`MmtmWorkspaceTests search-popups`、`scrim`、`dialog` | 外部按鈕第一次點擊生效，選字與捲軸不失焦，遮罩無裁切，Esc 僅關最上層 |
| 通知 | `MmtmSnackbarTests`、`MmtmFeedbackTests controller snackbar` | 分開驗證元件計時與宿主替換。不同訊息用獨立的預期文字或字形比對。同文連發須跨過舊期限仍可見，且新期限只關閉一次 |
| 編輯或工作階段 | `MmtmWorkspaceTests controller new-task`、`controller models`、`controller remove` | 空資料與反覆開關、同名操作、延遲結果、帳號切換和清除 |
| 捲動與圖片 | `MmtmWorkspaceTests grid`、`scroll-bench`、`rail-check`、`MmtmLoggerTests` | 上下反向、末列不足、縮短清單、捲動後點到正確資料，閱讀舊日誌時不被拉回底部 |

例如在已設定好的 Debug 建置樹，從根目錄建置並於獨立目錄執行通知測試。若前面透過 `powershell -File` 執行 `ConfigureOnly`，MSVC 環境只在子程序生效。下列命令要在已初始化的 x64 開發人員 PowerShell 中執行，先確認 `cl.exe` 與 `rc.exe` 可用。

```powershell
$build = (Resolve-Path 'Build/CMake/Ninja/Windows/x86_64/Debug').Path
rtk cmake --build $build --config Debug --target MmtmSnackbarTests MmtmFeedbackTests
if ($LASTEXITCODE -ne 0) { throw '測試建置失敗' }
$run = New-Item -ItemType Directory -Path (Join-Path 'Tests' ([guid]::NewGuid().ToString()))
Push-Location $run.FullName
try {
    rtk proxy (Join-Path $build 'MmtmSnackbarTests.exe')
    if ($LASTEXITCODE -ne 0) { throw '元件測試失敗' }
    rtk proxy (Join-Path $build 'MmtmFeedbackTests.exe') controller snackbar
    if ($LASTEXITCODE -ne 0) { throw '主視窗測試失敗' }
} finally {
    Pop-Location
}
```

## 畫面與效能

- 原生測試可參考 `Tests/SnackbarTests.cpp` 的軟體渲染器、輸入事件與 `update_timers_and_animations()`。測量前先處理排隊的 UI 工作並更新時鐘。比較初始、中途和穩定幀，再模擬跨過整段動畫的一幀。對顏色取樣避開邊框、陰影及反鋸齒文字。
- 依受影響配置選擇最小視窗與常用視窗，現有案例有 760 × 520、1220 × 650。切換繁中／日文、展開／收合導覽，加入長字和空資料。由實際幾何定位點擊目標，版面改動後先校正舊測試座標。
- 效能比較固定組態、字型、視窗、資料、輸入序列與渲染後端。分開記錄首次載入、暖機後捲動、模型讀取與解碼次數、幀間隔中位數和 P95。靜止、隱藏、完成及減少動態效果時檢查是否仍有無用更新。
- 軟體渲染適合驗證幾何、畫素和事件。Winit 視窗狀態、實際輸入法、螢幕閱讀器及 GPU 呈現需分別驗證。先查專案功能開關，避免假設已啟用 Testing API 或 Accessibility。渲染回呼間隔無法證明螢幕同步。
