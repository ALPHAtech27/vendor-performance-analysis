PRAGMA foreign_keys=ON;
CREATE TABLE dim_vendor(vendor_key INTEGER PRIMARY KEY, vendor_number TEXT UNIQUE NOT NULL, vendor_name TEXT NOT NULL);
CREATE TABLE dim_product(product_key INTEGER PRIMARY KEY, brand TEXT UNIQUE NOT NULL, description TEXT NOT NULL, size TEXT NOT NULL);
CREATE TABLE dim_store(store_key INTEGER PRIMARY KEY, store_number TEXT UNIQUE NOT NULL, city TEXT);
CREATE TABLE dim_date(date_key INTEGER PRIMARY KEY, full_date TEXT UNIQUE NOT NULL, year INTEGER NOT NULL, month INTEGER NOT NULL, day INTEGER NOT NULL);
CREATE TABLE fact_purchase(id INTEGER PRIMARY KEY, vendor_key INTEGER NOT NULL REFERENCES dim_vendor, product_key INTEGER NOT NULL REFERENCES dim_product, store_key INTEGER NOT NULL REFERENCES dim_store, date_key INTEGER NOT NULL REFERENCES dim_date, po_number TEXT NOT NULL, receive_date TEXT, quantity INTEGER NOT NULL, unit_cost_cents INTEGER NOT NULL, spend_cents INTEGER NOT NULL);
CREATE TABLE fact_sale(id INTEGER PRIMARY KEY, vendor_key INTEGER NOT NULL REFERENCES dim_vendor, product_key INTEGER NOT NULL REFERENCES dim_product, store_key INTEGER NOT NULL REFERENCES dim_store, date_key INTEGER NOT NULL REFERENCES dim_date, quantity INTEGER NOT NULL, revenue_cents INTEGER NOT NULL, excise_cents INTEGER NOT NULL);
CREATE TABLE fact_invoice(id INTEGER PRIMARY KEY, vendor_key INTEGER NOT NULL REFERENCES dim_vendor, date_key INTEGER NOT NULL REFERENCES dim_date, po_number TEXT NOT NULL, quantity INTEGER NOT NULL, invoice_cents INTEGER NOT NULL, freight_cents INTEGER NOT NULL, pay_date TEXT);
CREATE TABLE fact_inventory(id INTEGER PRIMARY KEY, product_key INTEGER NOT NULL REFERENCES dim_product, store_key INTEGER NOT NULL REFERENCES dim_store, date_key INTEGER NOT NULL REFERENCES dim_date, snapshot TEXT CHECK(snapshot IN ('begin','end')), inventory_id TEXT NOT NULL, on_hand INTEGER NOT NULL, retail_price_cents INTEGER NOT NULL, UNIQUE(snapshot,inventory_id,date_key));
CREATE TABLE fact_price_quote(id INTEGER PRIMARY KEY, vendor_key INTEGER NOT NULL REFERENCES dim_vendor, product_key INTEGER NOT NULL REFERENCES dim_product, quoted_cost_cents INTEGER NOT NULL, retail_price_cents INTEGER NOT NULL);
CREATE TABLE audit_source(source TEXT PRIMARY KEY, accepted_rows INTEGER NOT NULL, amount_cents INTEGER NOT NULL, PRIMARY_CHECK TEXT NOT NULL);
CREATE INDEX ix_purchase_vendor ON fact_purchase(vendor_key);
CREATE INDEX ix_sale_vendor ON fact_sale(vendor_key);
CREATE INDEX ix_invoice_vendor ON fact_invoice(vendor_key);
CREATE INDEX ix_inventory_snapshot ON fact_inventory(snapshot);
-- Aggregate independently before joining to avoid fan-out from price quotes or invoices.
CREATE VIEW vendor_performance AS
WITH p AS (SELECT vendor_key,SUM(quantity) purchased_units,SUM(spend_cents) spend_cents,COUNT(*) purchase_lines FROM fact_purchase GROUP BY vendor_key),
s AS (SELECT vendor_key,SUM(quantity) sold_units,SUM(revenue_cents) revenue_cents FROM fact_sale GROUP BY vendor_key),
i AS (SELECT vendor_key,SUM(invoice_cents) invoice_cents,SUM(freight_cents) freight_cents FROM fact_invoice GROUP BY vendor_key)
SELECT v.vendor_number,v.vendor_name,COALESCE(p.purchase_lines,0) purchase_lines,
COALESCE(p.purchased_units,0) purchased_units,COALESCE(s.sold_units,0) sold_units,
COALESCE(p.spend_cents,0)/100.0 purchase_spend,COALESCE(s.revenue_cents,0)/100.0 sales_revenue,
COALESCE(i.invoice_cents,0)/100.0 invoice_amount,COALESCE(i.freight_cents,0)/100.0 freight_cost,
CASE WHEN p.purchased_units>0 THEN 1.0*s.sold_units/p.purchased_units END sales_to_purchase_units,
CASE WHEN p.purchased_units>0 THEN p.spend_cents/100.0/p.purchased_units END weighted_unit_purchase_cost
FROM dim_vendor v LEFT JOIN p USING(vendor_key) LEFT JOIN s USING(vendor_key) LEFT JOIN i USING(vendor_key);
CREATE VIEW inventory_snapshots AS SELECT d.full_date,f.snapshot,s.store_number,s.city,p.brand,p.description,
f.on_hand,f.retail_price_cents/100.0 retail_unit_price,f.on_hand*f.retail_price_cents/100.0 retail_inventory_value
FROM fact_inventory f JOIN dim_date d USING(date_key) JOIN dim_product p USING(product_key) JOIN dim_store s USING(store_key);
CREATE VIEW monthly_vendor_activity AS
WITH a AS (SELECT vendor_key,date_key,spend_cents,0 revenue_cents FROM fact_purchase UNION ALL SELECT vendor_key,date_key,0,revenue_cents FROM fact_sale)
SELECT v.vendor_number,v.vendor_name,substr(d.full_date,1,7) month,
SUM(a.spend_cents)/100.0 purchase_spend,SUM(a.revenue_cents)/100.0 sales_revenue FROM a JOIN dim_vendor v USING(vendor_key) JOIN dim_date d USING(date_key) GROUP BY v.vendor_key,substr(d.full_date,1,7);
