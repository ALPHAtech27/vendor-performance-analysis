# Vendor Performance & Inventory Analytics — Warehouse upgrade
An additive extension to the original analytics notebooks, tailored to a SQL / ETL / BI workflow. Original notebooks and reports are untouched.

## Architecture

```
Original six CSV files
   -> Python streaming ETL + SQL dimensional schema
   -> SQLite warehouse (four dimensions, five facts)
   -> reconciliation / data quality checks
   -> reporting views + CSV exports
   -> Tableau dashboard workbook starter
SSIS (Windows) optionally orchestrates ETL and independent reconciliation.
```

### Run (Python 3.10+, no dependencies)
From this directory, place the original CSVs in a local directory (not committed):
```sh
python etl.py --data "../data"
python verify_output.py --db output/warehouse.db
python tableau/create_workbook.py --csv output/vendor_performance.csv --workbook output/vendor_dashboard.twb
python -m unittest discover -s tests -v
```
If you keep your data elsewhere, replace ../data with that directory. Required filenames: purchases.csv, sales.csv, vendor_invoice.csv, begin_inventory.csv, end_inventory.csv, purchase_prices.csv. Input headers are based on the original SQL notebook's displayed columns. The input CSVs are not in this repository, and no real-data run has been performed; there may be unexpected nulls, malformed dates, or encodings that need adjustment.

### Demonstration with explicitly synthetic data
```sh
python -c "import sys; from pathlib import Path; sys.path.insert(0,'tests'); from test_etl import fixture; fixture(Path('demo_data'))"
python etl.py --data demo_data --db output/demo_warehouse.db --out output/demo
python tableau/create_workbook.py --csv output/demo/vendor_performance.csv --workbook output/demo/vendor_dashboard.twb
```
The demo is tiny and artificial, not a reproduction of the original project totals.

## Dimensional model and grains

| Table | Grain | Keys / measures |
|---|---|---|
| dim_vendor | One vendor number | Surrogate key, trimmed vendor name |
| dim_product | One brand code | Surrogate key, description, size |
| dim_store | One store number | Surrogate key, city if available |
| dim_date | One observed calendar date | YYYYMMDD, year, month, day |
| fact_purchase | One source purchase line | Vendor, product, store, PO date; quantity, spend, unit cost |
| fact_sale | One source sale row | Vendor, product, store, sale date; quantity, revenue, excise |
| fact_invoice | One source invoice row | Vendor, invoice date; invoice amount, freight |
| fact_inventory | One inventory ID per snapshot/date | Product, store, date; on-hand units, retail price |
| fact_price_quote | One source price quote | Vendor, product; purchase and retail prices |

This is a fact constellation of related star schemas. Dimensions are Type 1 first-seen labels (store city is filled from snapshots if missing), not historical SCD2. Product brand is the source identifier; confirm brand uniqueness/business meaning on the full dataset. Purchase date means PO date; invoice and sale facts use their own dates. No invented vendor attribution on inventory snapshots. Prices and monetary values are stored in integer cents. Inventory value is at **retail price**, not inventory carrying cost. All source facts retain their own grain; duplicate purchase/sale rows are not removed without a proven transaction identifier. Do not add sales and invoice amounts or use purchase spend as cost of goods sold.

## Data quality checks
- Required fields, nonnegative integer quantities and monetary values, ISO dates.
- Foreign-key validation, unique inventory snapshots, row counts and control totals for all six sources.
- Vendor dashboard reconciliation against independent purchase, sales and freight facts.
- Full refresh into a temporary database; bad source records stop the run with filename and line, leaving any previous database intact.
- Controls verify accepted row counts and rounded cents; they do not certify source business accuracy.
- Tests exercise fan-out prevention, reruns, missing inputs, invalid amounts and duplicate snapshots.

## Tableau
Open `output/vendor_dashboard.twb` in Tableau Desktop or Public. The generator creates an XML starter with three vendor bar worksheets (purchase spend, sales revenue, freight cost), combined into a dashboard; **the Tableau runtime is not installed in the development environment, so the workbook has not been opened or validated in Tableau**. If the Tableau version rejects the generated workbook, use the supported manual steps below:
1. Connect > Text File, select `output/vendor_performance.csv`. Set vendor_number to String.
2. Create three sheets named Purchase Spend, Sales Revenue and Freight Cost. Put vendor_name on Rows; the corresponding measure on Columns (SUM); select Bar. Sort descending; apply a Top 10 vendor filter separately using the measure on the sheet.
3. Create a dashboard and add the three sheets. Use a vendor_name filter applied to all relevant worksheets. Display dollar formatting based on the original source currency. Save a TWB/TWBX locally. Connect to monthly_vendor_activity.csv for monthly PO spend and sales separately, or inventory_snapshots.csv for snapshot retail value (do not join the datasets directly).
4. Do not publish the original dataset to Tableau Public without confirming that it is authorized for public sharing.

Official guidance: https://help.tableau.com/current/pro/desktop/en-us/examples_text.htm

## SSIS (optional Windows orchestration)
Install the SQL Server Integration Services runtime and locate Microsoft.SqlServer.ManagedDTS.dll (typically under the installed SQL Server SDK assemblies). In Windows PowerShell 5.1:
```powershell
.\ssis\New-VendorWarehousePackage.ps1 -ManagedDtsDll "C:\path\Microsoft.SqlServer.ManagedDTS.dll" -PythonExe "C:\path\python.exe" -DataDirectory "C:\path\data"
dtexec /F ".\ssis\VendorWarehouse.dtsx"
```
This builds a real SSIS package using ManagedDTS on the target machine. Its two Execute Process Tasks run the Python/SQL ETL and then the independent reconciliation script on success. Nonzero process exit fails the package. **It is SSIS control-flow orchestration, not a native SSIS Data Flow or SQL Server warehouse.** Windows SSIS execution is not available here; the generator requires verification on the installed runtime. Absolute paths are resolved at generation time; regenerate after relocating the files. Documentation: https://learn.microsoft.com/en-us/sql/integration-services/building-packages-programmatically/saving-a-package-programmatically

## Interview talking points
- Explain why independent fact grains prevent double-counting sales, freight and purchases.
- Walk through exact-cent amounts and row reconciliation; demonstrate a test rejecting a duplicate inventory snapshot.
- Describe the output grain (one row per vendor) and the distinction between sales revenue and purchase spend.
- State the verification status accurately: tested Python/SQLite against synthetic input, Tableau template and SSIS generator not runtime verified; full dataset remains pending.
