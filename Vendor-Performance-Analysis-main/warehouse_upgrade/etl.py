"""Build a fresh SQLite dimensional warehouse from the six original CSVs.
Standard library only; source inputs are never modified.
"""
import argparse, csv, json, sqlite3, tempfile, os
from pathlib import Path
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from contextlib import closing

ROOT = Path(__file__).resolve().parent

def required(row, field):
    value = row[field].strip()
    if not value: raise ValueError(f"blank {field}")
    return value

def optional(row, field):
    return (row.get(field) or "").strip() or None

def number(row, field):
    value = Decimal(required(row, field))
    if not value.is_finite() or value < 0 or value != value.to_integral_value():
        raise ValueError(f"invalid nonnegative integer {field}: {value}")
    return int(value)

def cents(row, field):
    value = Decimal(required(row, field))
    if not value.is_finite() or value < 0:
        raise ValueError(f"invalid nonnegative amount {field}: {value}")
    return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

def iso(row, field, nullable=False):
    value = optional(row, field)
    if value is None and nullable: return None
    if value is None: raise ValueError(f"blank {field}")
    return date.fromisoformat(value).isoformat()

SOURCES = {
    "purchases": ("fact_purchase", "spend_cents"),
    "sales": ("fact_sale", "revenue_cents"),
    "vendor_invoice": ("fact_invoice", "invoice_cents"),
    "begin_inventory": ("fact_inventory", "retail_price_cents"),
    "end_inventory": ("fact_inventory", "retail_price_cents"),
    "purchase_prices": ("fact_price_quote", "quoted_cost_cents"),
}

def load(data, db):
    @lru_cache(maxsize=100000)
    def vendor(num, name):
        db.execute("INSERT OR IGNORE INTO dim_vendor(vendor_number,vendor_name) VALUES(?,?)",(num,name))
        return db.execute("SELECT vendor_key FROM dim_vendor WHERE vendor_number=?",(num,)).fetchone()[0]
    @lru_cache(maxsize=100000)
    def product(brand, desc, size):
        db.execute("INSERT OR IGNORE INTO dim_product(brand,description,size) VALUES(?,?,?)",(brand,desc,size))
        return db.execute("SELECT product_key FROM dim_product WHERE brand=?",(brand,)).fetchone()[0]
    @lru_cache(maxsize=100000)
    def store(num, city):
        db.execute("INSERT OR IGNORE INTO dim_store(store_number,city) VALUES(?,?)",(num,city))
        if city: db.execute("UPDATE dim_store SET city=? WHERE store_number=? AND city IS NULL",(city,num))
        return db.execute("SELECT store_key FROM dim_store WHERE store_number=?",(num,)).fetchone()[0]
    @lru_cache(maxsize=10000)
    def day(value):
        d=date.fromisoformat(value); k=int(d.strftime("%Y%m%d"))
        db.execute("INSERT OR IGNORE INTO dim_date VALUES(?,?,?,?,?)",(k,value,d.year,d.month,d.day))
        return k
    def v(r, col="VendorNumber"): return vendor(required(r,col),required(r,"VendorName"))
    def p(r): return product(required(r,"Brand"),required(r,"Description"),required(r,"Size"))
    def st(r): return store(required(r,"Store"),optional(r,"City"))
    for source,(fact,metric) in SOURCES.items():
        count=total=0
        with (data/f"{source}.csv").open(encoding="utf-8-sig",newline="") as f:
            reader=csv.DictReader(f)
            if reader.fieldnames is None: raise ValueError(f"{source}: missing CSV header")
            reader.fieldnames=[x.strip() for x in reader.fieldnames]
            for line,r in enumerate(reader,2):
                try:
                    if source=="purchases":
                        amount=cents(r,"Dollars")
                        db.execute("INSERT INTO fact_purchase(vendor_key,product_key,store_key,date_key,po_number,receive_date,quantity,unit_cost_cents,spend_cents) VALUES(?,?,?,?,?,?,?,?,?)",(v(r),p(r),st(r),day(iso(r,"PODate")),required(r,"PONumber"),iso(r,"ReceivingDate",True),number(r,"Quantity"),cents(r,"PurchasePrice"),amount))
                    elif source=="sales":
                        amount=cents(r,"SalesDollars")
                        db.execute("INSERT INTO fact_sale(vendor_key,product_key,store_key,date_key,quantity,revenue_cents,excise_cents) VALUES(?,?,?,?,?,?,?)",(v(r,"VendorNo"),p(r),st(r),day(iso(r,"SalesDate")),number(r,"SalesQuantity"),amount,cents(r,"ExciseTax")))
                    elif source=="vendor_invoice":
                        amount=cents(r,"Dollars")
                        db.execute("INSERT INTO fact_invoice(vendor_key,date_key,po_number,quantity,invoice_cents,freight_cents,pay_date) VALUES(?,?,?,?,?,?,?)",(v(r),day(iso(r,"InvoiceDate")),required(r,"PONumber"),number(r,"Quantity"),amount,cents(r,"Freight"),iso(r,"PayDate",True)))
                    elif source.endswith("_inventory"):
                        snapshot=source.split("_")[0]; amount=cents(r,"Price")
                        db.execute("INSERT INTO fact_inventory(product_key,store_key,date_key,snapshot,inventory_id,on_hand,retail_price_cents) VALUES(?,?,?,?,?,?,?)",(p(r),st(r),day(iso(r,"startDate" if snapshot=="begin" else "endDate")),snapshot,required(r,"InventoryId"),number(r,"onHand"),amount))
                    else:
                        amount=cents(r,"PurchasePrice")
                        db.execute("INSERT INTO fact_price_quote(vendor_key,product_key,quoted_cost_cents,retail_price_cents) VALUES(?,?,?,?)",(v(r),p(r),amount,cents(r,"Price")))
                    count+=1; total+=amount
                except Exception as e:
                    raise ValueError(f"{source}.csv line {line}: {e}") from e
        db.execute("INSERT INTO audit_source VALUES(?,?,?,?)",(source,count,total,metric))
    verify(db)

def verify(db):
    if db.execute("PRAGMA foreign_key_check").fetchone(): raise ValueError("Orphaned dimension key")
    results=[]
    audits=dict((r[0],r[1:]) for r in db.execute("SELECT * FROM audit_source"))
    for source,(fact,metric) in SOURCES.items():
        where=" WHERE snapshot=?" if source.endswith("_inventory") else ""
        args=(source.split("_")[0],) if where else ()
        actual=db.execute(f"SELECT COUNT(*),COALESCE(SUM({metric}),0) FROM {fact}"+where,args).fetchone()
        expected=audits[source][:2]
        if actual!=expected: raise ValueError(f"reconciliation mismatch: {source}: {actual} != {expected}")
        results.append(dict(source=source,rows=actual[0],control_total_cents=actual[1],status="PASS"))
    for field,fact,metric in [("purchase_spend","fact_purchase","spend_cents"),("sales_revenue","fact_sale","revenue_cents"),("freight_cost","fact_invoice","freight_cents")]:
        total=db.execute(f"SELECT COALESCE(SUM({metric}),0) FROM {fact}").fetchone()[0]
        report=db.execute(f"SELECT COALESCE(SUM(ROUND({field}*100)),0) FROM vendor_performance").fetchone()[0]
        if total!=report: raise ValueError(f"dashboard fan-out check failed: {field}")
    results.append(dict(check="foreign keys and dashboard measure reconciliation",status="PASS"))
    return results

def export(db, out):
    out.mkdir(parents=True,exist_ok=True)
    for view in ("vendor_performance","inventory_snapshots","monthly_vendor_activity"):
        cur=db.execute(f"SELECT * FROM {view}")
        tmp=out/f"{view}.csv.tmp"
        with tmp.open("w",newline="",encoding="utf-8") as f:
            w=csv.writer(f);w.writerow([x[0] for x in cur.description]);w.writerows(cur)
        tmp.replace(out/f"{view}.csv")
    (out/"validation.json").write_text(json.dumps(verify(db),indent=2),encoding="utf-8")

def build(data, target, out):
    target.parent.mkdir(parents=True,exist_ok=True)
    fd, name=tempfile.mkstemp(prefix="warehouse-",suffix=".db",dir=target.parent);os.close(fd)
    tmp=Path(name)
    try:
        with closing(sqlite3.connect(tmp)) as db:
            with db:
                db.executescript((ROOT/"sql/schema.sql").read_text());load(data,db)
            export(db,out)
        tmp.replace(target)
    finally: tmp.unlink(missing_ok=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--db",type=Path,default=ROOT/"output/warehouse.db")
    parser.add_argument("--out",type=Path,default=ROOT/"output")
    args=parser.parse_args()
    build(args.data,args.db,args.out)
    print(f"Warehouse and validation exports written: {args.out}")
