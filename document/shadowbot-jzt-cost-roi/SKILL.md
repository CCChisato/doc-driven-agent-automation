---
name: shadowbot-jzt-cost-roi
description: Maintain, run, diagnose, or validate the ShadowBot workflow that captures JD Jingzhuntong yesterday cost and ROI source values. Use when updating the `某广告平台cost与ROI获取` application, checking its JSON output, recovering after Studio overwrote custom Python, or preparing the data for the JD daily report.
---

# ShadowBot JD Cost/ROI Capture

Use this workflow to capture three raw values for yesterday: total cost, fast-car total order amount, and all-site-marketing transaction amount. Do not calculate or write the final ROI in ShadowBot.

## Application Files

- Application: `某广告平台cost与ROI获取`
- Application ID: `5a209ba3-c687-4c7a-9e82-270b5f9d7eae`
- App root: `C:\Users\<用户名>\AppData\Local\ShadowBot\users\<用户ID>\apps\5a209ba3-c687-4c7a-9e82-270b5f9d7eae\xbot_robot`
- Visual workflow: `.dev\main.flow.json`
- Workflow backup: `.dev\main.flow.json.bak`
- User-recorded selectors: `selectorsV2.xml`
- Selector backup: `selectorsV2.xml.bak`
- Compiled executable source: `main.py`
- Custom-source backup: `main.py.bak`
- JSON output directory: `D:\TeableDB\data\raw\JD`

## Editing Rule

**This workflow runs custom Python and must not be edited manually. Work with Codex for every change.**

Studio saves regenerate `main.py` from `.dev\main.flow.json` and remove custom Python that writes JSON. Do not save the visual workflow after custom-source changes. Preserve the user-recorded `selectorsV2.xml`; do not replace it with generated selectors.

Before a required visual edit, keep a `.bak` copy of `main.flow.json`, then ask Codex to reapply and verify the `main.py` JSON export code.

## Run And Validate

1. Run the application in ShadowBot Studio while the JD session is logged in.
2. The flow opens `https://jzt.jd.com/home/#/index`, selects `昨天`, waits three seconds, reads `总花费金额`, selects `快车` and waits six seconds, reads `快车总订单金额`, then selects `全站营销`, waits six seconds, and reads `全站营销全站交易额`.
3. Confirm a new file exists at `D:\TeableDB\data\raw\JD\jzt_cost_roi_capture_YYYYMMDD_HHMMSS.json`.
4. Check the required JSON fields are non-empty strings: `total_cost_raw`, `fast_car_total_order_amount_raw`, and `all_site_marketing_transaction_amount_raw`.
5. In the Python executor, normalize currency by removing `¥` and commas, parse with `Decimal`, then calculate `ROI = (fast_car_total_order_amount + all_site_marketing_transaction_amount) / total_cost`.

Expected JSON schema:

```json
{
  "source": "shadowbot_jzt_cost_roi",
  "captured_at": "2026-08-06T10:57:26+08:00",
  "total_cost_raw": "某金额",
  "fast_car_total_order_amount_raw": "某金额",
  "all_site_marketing_transaction_amount_raw": "某金额"
}
```

## Recovery

If no new JSON file appears, inspect the three selectors in Studio and re-run. If a Studio save has overwritten the custom export, compare `main.py` with the JSON-export implementation and have Codex restore it; the visual-flow backup protects nodes and labels but does not contain the custom Python.

Do not proceed to SQLite, report generation, screenshots, or Rust orchestration until a newly generated JSON file has been checked.
