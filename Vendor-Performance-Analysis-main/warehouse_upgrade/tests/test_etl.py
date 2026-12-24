import csv, sqlite3, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from etl import build, verify

def fixture(folder):
    folder.mkdir(parents=True,exist_ok=True)
    def write(name, header, rows):
        with (folder / f"{name}.csv").open("w",newline="") as f:
            w=csv.writer(f); w.writerow(header.split(","));w.writerows(rows)
    # Deliberately repeated supplier/product keys, distinct measures, and separate freight.
    write("purchases","VendorNumber,VendorName,Brand,Description,Size,Store,PODate,PONumber,ReceivingDate,Quantity,PurchasePrice,Dollars",[
        [1," Demo Supplier A ",10,"Item X","1 L",2,"2024-01-01",100,"2024-01-02",2,5,10],
        [1,"Demo Supplier A",10,"Item X","1 L",2,"2024-01-02",101,"2024-01-03",3,6,18],
        [2,"Demo Supplier B",20,"Item Y","2 L",3,"2024-01-02",102,"",1,8,8]])
    write("sales","VendorNo,VendorName,Brand,Description,Size,Store,SalesDate,SalesQuantity,SalesDollars,ExciseTax",[
        [1,"Demo Supplier A",10,"Item X","1 L",2,"2024-01-05",2,20,1],
        [1,"Demo Supplier A",10,"Item X","1 L",2,"2024-01-06",1,10,.5]])
    write("vendor_invoice","VendorNumber,VendorName,InvoiceDate,PONumber,Quantity,Dollars,Freight,PayDate",[
        [1,"Demo Supplier A","2024-01-05",100,2,10,2,"2024-02-01"],
        [1,"Demo Supplier A","2024-01-06",101,3,18,3,""]])
    for side,day,qty in [("begin","2024-01-01",2),("end","2024-12-31",4)]:
        write(side+"_inventory","InventoryId,Store,City,Brand,Description,Size,onHand,Price,"+("startDate" if side=="begin" else "endDate"),[
            ["2_DEMO_10",2,"Demo City",10,"Item X","1 L",qty,10,day]])
    write("purchase_prices","VendorNumber,VendorName,Brand,Description,Size,PurchasePrice,Price",[
        [1,"Demo Supplier A",10,"Item X","1 L",5,10],
        [1,"Demo Supplier A",10,"Item X","1 L",6,10],
        [2,"Demo Supplier B",20,"Item Y","2 L",8,15]])

class WarehouseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.data=self.root/"data";fixture(self.data)
        self.output=self.root/"out";self.target=self.output/"warehouse.db"
    def tearDown(self): self.tmp.cleanup()
    def test_counts_and_no_fanout(self):
        build(self.data,self.target,self.output)
        with sqlite3.connect(self.target) as c:
            self.assertEqual(len(verify(c)),7)
            self.assertEqual(c.execute("SELECT purchase_spend,sales_revenue,freight_cost,purchased_units,sold_units FROM vendor_performance WHERE vendor_number='1'").fetchone(),(28,30,5,5,3))
            self.assertEqual(c.execute("SELECT purchase_spend,sales_revenue FROM vendor_performance WHERE vendor_number='2'").fetchone(),(8,0))
            self.assertEqual(c.execute("SELECT retail_inventory_value FROM inventory_snapshots WHERE snapshot='end'").fetchone()[0],40)
            self.assertEqual(c.execute("SELECT city FROM dim_store WHERE store_number='2'").fetchone()[0],"Demo City")
        self.assertTrue((self.output/"vendor_performance.csv").exists())
    def test_rerun(self):
        for _ in range(2): build(self.data,self.target,self.output)
        with sqlite3.connect(self.target) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM fact_purchase").fetchone()[0],3)
    def test_invalid_amount_preserves_last_db(self):
        build(self.data,self.target,self.output)
        old=self.target.read_bytes()
        p=self.data/"purchases.csv"
        p.write_text(p.read_text().replace(",3,6,18",",3,6,-18"))
        with self.assertRaisesRegex(ValueError,"purchases.csv line"):
            build(self.data,self.target,self.output)
        self.assertEqual(old,self.target.read_bytes())
    def test_duplicate_snapshot_rejected(self):
        p=self.data/"end_inventory.csv"
        p.write_text(p.read_text()+p.read_text().splitlines()[1]+"\n")
        with self.assertRaisesRegex(ValueError,"UNIQUE"):
            build(self.data,self.target,self.output)
    def test_missing_source(self):
        (self.data/"sales.csv").unlink()
        with self.assertRaises(FileNotFoundError): build(self.data,self.target,self.output)

if __name__=="__main__":
    unittest.main()
