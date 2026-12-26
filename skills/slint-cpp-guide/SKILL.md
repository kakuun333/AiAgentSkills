---
name: slint-cpp-guide
description: 使用 Slint 實作、重構或審查 C++ 應用程式時，必須遵循專案的程式碼風格，並優先使用 Slint API，而非 C++ 標準函式庫的替代方案。適用於涉及 .slint 檔案、自動產生的 Slint Binding，或其與 C++ 整合的修改。
---

# Slint C++ 指南

優先遵循專案內的開發規範與程式碼格式設定。選擇 API 前，應先檢查目前安裝或專案內包含的 Slint 版本之公開標頭檔與範例，不得假設其他 Slint 版本提供的 API 在目前版本中同樣存在。

## API 選擇原則

實作任何功能時，應依照以下優先順序：

1. 若專案中由 Slint 自動產生的型別、Callback、Global 或 Model 已能滿足需求，應優先重複使用。
2. 若 Slint C++ 函式庫已提供相對應的公開 API，應優先使用。對於提供給 UI 使用的字串、Model、集合、圖片、Timer、Event Loop 相關操作、Weak Component Handle，以及透過自動產生的 Component 介面進行的通訊，應優先使用 Slint 提供的功能。
3. 僅當 Slint 未提供相對應的公開功能，或程式碼屬於與 Slint 物件所有權無關的領域邏輯（Domain Logic）時，才使用 C++ 標準函式庫，例如檔案系統操作、演算法、封存檔處理及僅供內部使用的容器。

若 Slint 已提供相同功能，不得自行實作或使用 `std` 建立重複的抽象層。不得僅為了避免使用 `std`，而在純粹的領域邏輯中強制使用 Slint 型別。Slint 型別與 C++ 標準函式庫或領域型別之間的轉換，應在明確的程式邊界進行，避免不必要的反覆轉換。

若不確定 Slint 是否提供特定功能，應先搜尋專案中的 Slint 標頭檔與範例。應使用公開 API，而非 Slint 內部實作細節的標頭檔。

## C++ 程式碼風格

- 以專案中的 `.clang-format` 為最高依據，並在驗證前格式化所有已修改的 C++ 檔案。
- 若專案沒有其他規範，應使用四個空格縮排、不使用 Tab 縮排、採用 Allman 大括號風格、對 `#include` 進行排序與重新分組，並將 Pointer 與 Reference 符號緊鄰型別。
- 遵循專案既有的命名規範：型別、函式、區域變數與參數使用 PascalCase；Boolean 變數使用 `b` 作為前綴；實作細節中的 struct 可使用 `F` 作為前綴。
- 優先使用 `const`、以作用域管理物件生命週期、range-based algorithms，以及對具有重要回傳值的函式使用 `[[nodiscard]]`。
- 對於可預期的檔案系統操作失敗，若使用 Exception 無法改善錯誤處理，應使用 `std::error_code`，並在應用程式邊界回報可供後續處理的錯誤資訊。
- 標頭檔應保持精簡，並將實作細節放在原始碼檔案的 unnamed namespace 中。

## Slint 程式架構

- UI 呈現與簡單的狀態 Binding 應以 Declarative 方式在 `.slint` 檔案中實作；檔案系統操作、資料解析、封存檔處理及其他領域邏輯應在 C++ 中實作。
- 已匯出的 struct 與 Component 使用 PascalCase；Slint 的 Property 與 Callback 使用 kebab-case。
- 重複出現的 UI 狀態應使用 Slint Model 表示，並優先更新 Model 的資料列，而非維護多個透過 Index 相互對應的平行陣列。
- 提供給 UI 使用的資料應透過 Slint 自動產生的介面傳遞。進入 C++ 時，應僅轉換一次為領域型別；回傳結果時，也應僅進行一次型別轉換。
- 避免耗時操作阻塞 UI Event Loop。若需要在背景執行工作，應透過 Slint 提供的 Event Loop 機制將結果交回 UI 執行緒處理。

## 驗證

透過正常建置流程重新產生 Slint Binding，編譯受影響的 Target，並執行相關測試。重新檢查每個新增的 `std` 功能，確認 Slint 沒有適合的對應功能，或該功能屬於與 UI 無關的領域邏輯。