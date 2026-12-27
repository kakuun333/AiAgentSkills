---
name: slint-cpp-guide
description: 在 MmtmAssistant 實作、除錯或審查 C++23、Slint UI 與產生的 Binding。適用於元件追蹤、視窗與事件、Model 更新、非同步資料、主題翻譯、效能及原生驗證。優先採用專案現有介面與 Slint 公開 API。
---

# Slint C++ 指南

## 從畫面追到資料來源

- 先辨認需求是調查、設計討論或實作。詢問「用了哪個元件」「為什麼」時，列出實際檔案、呼叫點及生效條件。要求繼承樹時只沿 `inherits`，將實例、`@children`、條件掛載和重複列另列為組裝樹。先還原 import 別名和 re-export。
- 從 `SlintUi/app-window.slint`、頁面或畫面上的翻譯字串定位實例，追到共用元件、輸入綁定、callback、`Source/AppController.cpp` 或對應的 `.inl`。找出資料由誰持有、事件從何處發出、結果在哪裡回填。修改共用預設前先查其他使用處。
- 通用元件放在 `SlintUi/UniversalComponents/`，只依賴通用角色和公開輸入。應用樣式、遊戲資料和介面轉接放在 `SlintUi/AppComponents/`，頁面負責組裝。沿用 kebab-case 檔名、屬性和回呼，匯出型別與元件使用 PascalCase。
- 涉及 CFUC 契約、主題、標準元件對照或互動驗收時，使用 `cross-framework-ui-components` 的 Slint adapter。從 `Docs/CFUC.zh-TW.md` 找對照，依現行原始碼與契約確認。資料處理或建置修正可直接走下列 C++ 流程。

### 常見的追查入口

| 問題 | 先查哪些邊界 |
| --- | --- |
| 點搜尋框外要按兩次 | `SearchField` 繼承 `CfucSearch`。從 `cfuc-input-focus.slint` 查 `CfucInputFocus` 與 `OutsideInputArea`，再追 `AppLineEditFocus` 別名。分開測空白、會接收按下事件的控制項、搜尋框內的清除鍵和建議捲軸。 |
| 彈窗遮罩只蓋了部分區域 | `AppDialog` 繼承 `CfucDialog`。查掛載位置是否落在 `PageViewport` 的裁切或縮放內。全視窗彈窗應與頁面內容分層，卡片尺寸由可用空間決定。 |
| 圖片清單卡頓、捲動後點錯列 | 查 `CfucScrollView.index-for`、`GridIndex` 和圖片 Model。區分可見槽位、模型列號及資料鍵，確認捲動沒有逐像素重新查圖，舊結果不會寫到新列。 |
| 動畫只換文字或關閉後又出現 | 查 `AppWindow.show-snackbar` 和 `CfucSnackbar.restart` 的分工。分辨顯示請求、退場時保留的內容、重新計時與帳號切換取消。 |

## 選擇介面與資料邊界

1. 先重用產生的 struct、callback、global、model 與元件方法。對照目前建置的 `app-window.h` 和使用端，修改來源 `.slint` 並重新產生 Binding。不要手改產物。
2. 查 `Dependencies/slint/api/cpp/include/` 的公開入口、同版本範例和專案用法。UI 字串、Model、圖片、Timer、事件迴圈與弱元件參照優先用 Slint。透過公開標頭引入，避免依賴私有實作。檔案、網路、演算法、工作階段及內部容器可用 C++ 標準庫。
3. 在邊界轉換一次。空 UI 字串使用 `slint::SharedString{}`。檢查可空指標、暫時物件和非擁有的 `std::string_view`，跨工作佇列前保留有效資料。用空草稿、清除欄位和取消後重開測試。
4. Slint 處理呈現與短暫互動。由 C++ 處理規則、篩選排序、持久化、檔案與網路。保持純 callback 可重複求值，避免在繫結、繪製或取列時發送請求、同步讀檔或解碼。

## 狀態、事件與非同步

- 一列資料用一個具穩定鍵的型別。顯示索引只定位目前的列，選取、拖曳、刪除及非同步回填都要確認實體身分。排序候選或翻譯標籤時保留原始鍵和使用者指定的執行順序。
- 優先更新受影響的列。自訂 Model 在資料更新後發出相符的變更通知。替換、縮短或過濾清單時重新核對選取鍵、鍵盤游標及捲動範圍。分清目前帳號、預設帳號、登入狀態和反白列。
- 區分使用者提出變更、宿主接受或拒絕、程式回填。不要同時從 `changed` 和啟用回呼提交同一操作。Slint 1.19 的回填可能立即觸發觀察者，同一輪變更也可能合併。先備妥相關資料，再發布可見狀態。相同值也代表新請求時，使用明確的函式或事件。
- 耗時工作移出 UI 執行緒。透過 `slint::invoke_from_event_loop` 回傳結果，在 UI 執行緒鎖定弱參照並確認工作階段、請求和目標資料仍有效。視窗仍開著不代表原 Controller 或 Model 仍可用，捕獲 `this` 前檢查生命週期。背景帳號可更新自己的狀態，只有符合當前畫面的結果能更新前景。
- 視窗操作沿用現有回呼和 Slint Window API。無框視窗分清畫面內座標、視窗位置與 DPI。驗證最小化後還原、最大化後拖曳的游標錨點及正常退出等受影響路徑。

## 樣式、資源與翻譯

- 先查 `UniversalTheme` → `AppTheme` → 元件預設 → 實例覆寫及狀態。限定單一畫面的配色留在應用層，同時核對文字、圖示、邊框和停用狀態。共用色或字級調整要檢查引用範圍。
- 字型先查 `AppWindowBase`、實際字族名稱與嵌入設定，再查子元件的 `font-family`、SVG 文字及測試視窗。分開處理隨程式打包的圖示和動態下載圖片。缺少字型時指出所需資源。
- Slint 文案沿用 `@tr`，同步更新 `Translations/zh-TW`、`Translations/ja` 的 PO。C++ 動態訊息追查 `BackendTranslations` 和實際翻譯呼叫點。切換語言時確認既有 Model、建議清單與狀態文字也更新。

## C++ 風格

遵循 `.clang-format`，只格式化本次涉及的 C++ 檔案。沿用四個空格、Allman 大括號、排序及分組的 include、緊鄰型別的指標與參照。型別、函式、區域變數與參數使用 PascalCase，布林值加 `b` 前綴，內部 struct 可加 `F`。實作細節放在原始檔 unnamed namespace，保持標頭精簡。優先用 const、作用域管理、ranges 演算法及必要的 `[[nodiscard]]`。可預期的檔案錯誤可用 `std::error_code`，在應用邊界回報。

## 驗證

修改 C++ 或 Slint 後依根目錄 `AGENTS.md` 建置，執行受影響的原生測試。升級 Slint、排查 Binding 或建置異常、挑選 UI 回歸案例及量測效能時，讀取 [建置與原生驗證](references/verification.md)。分開回報已建置、實際測過的行為、未驗證項目與執行檔是否已發布。
