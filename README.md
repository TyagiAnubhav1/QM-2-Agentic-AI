# Commerce Profitability

A Streamlit decision-support dashboard for reviewing e-commerce contribution, diagnosing losses and testing interventions. Nothing is loaded on startup. Upload a compatible CSV in the sidebar; the filename does not matter. Do not upload confidential or personal data to a public classroom instance.

## Run locally

Use **Python 3.12** (tested with 3.12.14). Create an isolated environment once if needed, then install and run with its interpreter explicitly.

Windows PowerShell:

```powershell
& 'C:\path\to\python3.12\python.exe' -m venv .venv
& ./.venv/Scripts/python.exe -m pip install -r requirements.txt
& ./.venv/Scripts/python.exe -m streamlit run app.py
```

macOS or Linux:

```sh
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -m streamlit run app.py
```

Open [http://localhost:8501](http://localhost:8501). Stop the server with Ctrl+C.

## CSV contract

- UTF-8 (BOM accepted), comma-separated, one row per order, up to 20 MB and 200,000 rows. Header whitespace is stripped; names are otherwise case-sensitive. Other columns are ignored.
- Required: `Units`, `Gross_Sales_INR`, `Net_Sales_INR`, `Unit_Cost_INR`, `Delivery_Cost_INR`, `Return_Handling_Cost_INR`, `Returned`.
- Use positive whole units, nonnegative numeric amounts without currency symbols, and Yes/No, True/False, or 1/0 for returns. Use zero for expenses you know did not occur.
- Optional: `Order_ID` (unique if supplied; identical rows with the same ID are deduplicated), `Order_Date` (YYYY-MM-DD), `City`, `Category`, `Product`, `Sales_Channel`, `Campaign`, `Return_Reason`, `Customer_Rating` (1–5), `Actual_Delivery_Hours`, `Promised_Delivery_Hours`, `List_Price_INR`, `Discount_Pct` (0–100), and `Contribution_Profit_INR`. Invalid optional metrics are excluded only from the affected analysis. See **Definitions & data quality** for validation and reconciliation notes.

### Accounting

`Net_Sales_INR` means **after discount, before refunds**. Discount is gross less this booked value. For a returned order, reverse the entire booked value and still expense the product (units × unit cost), outbound delivery and return handling. For a kept order, retain booked revenue and deduct the same cost fields. Contribution margin is total contribution divided by recognized revenue after refunds; it is undefined when revenue is zero. There is no assumption about allocating overhead or tax, partial refunds, or recovering returned stock.

### Scenario and target model

A markdown reduction recovers a share of the observed gross-to-booked difference. Return prevention converts a share of observed returns into kept sales and avoids their handling charge. Delivery savings reduce outbound delivery cost. New discounts are applied **before** refunds, so joint effects use the repriced sale only once. Order count, product costs and mix remain fixed. Implementation cost, lost demand and operational side effects are not modeled.

Goal-seek tests the eight or fewer corners of the intervention limits. Profit and revenue are multi-affine, so profit cannot exceed its best corner. For margin, positive-revenue interior points cannot beat the best positive-revenue corner; zero-revenue corners have nonpositive profit. The app searches from the baseline toward feasible corners and reports a checked low-setting option, not a globally cheapest intervention. Historical comparisons describe associations, and scenario estimates are not forecasts.

## Deploy later

When ready, publish only the application code, requirements, Streamlit config, README and tests. Keep the dataset, virtual environment, credentials and secrets out of Git. In Streamlit Community Cloud, create an app from the intended repository and branch, set the entry point to `app.py`, and choose **Python 3.12** in Advanced settings. No APIs, keys, database, or bundled data are needed. The same app works on a Python 3.12 host using the local install/run instructions.

Uploads are parsed in server memory, never written to disk or placed in a shared cache. Removing or replacing an upload clears its filter and scenario widget state. Fresh sessions do not inherit uploads or settings. Streamlit usage statistics are disabled in the included configuration.

## Run the checks

From the project root:

```powershell
& ./.venv/Scripts/python.exe -m unittest discover -s tests -v
```

On macOS/Linux, substitute `./.venv/bin/python`. The tests generate their inputs in memory; they do not need the classroom dataset.
