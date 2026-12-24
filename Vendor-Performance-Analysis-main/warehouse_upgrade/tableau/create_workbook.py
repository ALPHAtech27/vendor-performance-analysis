"""Generate a Tableau XML workbook starter with three vendor KPI bar sheets.
The workbook must be opened/verified with Tableau Desktop or Public.
"""
import argparse, os, xml.etree.ElementTree as ET
from pathlib import Path

MEASURES = [("purchase_spend","Purchase Spend"),("sales_revenue","Sales Revenue"),("freight_cost","Freight Cost")]
DIMS = [("vendor_number","Vendor Number"),("vendor_name","Vendor Name")]
FIELDS = DIMS + MEASURES + [("purchase_lines","Purchase Lines"),("purchased_units","Purchased Units"),("sold_units","Sold Units"),("invoice_amount","Invoice Amount"),("sales_to_purchase_units","Sales to Purchase Units"),("weighted_unit_purchase_cost","Weighted Unit Purchase Cost")]
def add(node,tag,**attrs): return ET.SubElement(node,tag,{k.replace("_","-"):str(v) for k,v in attrs.items()})
def generate(csv_file, output):
    root=ET.Element("workbook",{"version":"18.1","original-version":"18.1","source-build":"2024.2","source-platform":"win"})
    datasources=add(root,"datasources")
    ds=add(datasources,"datasource",caption="Vendor Performance",inline="true",name="vendor_performance",version="18.1")
    connection=add(ds,"connection",**{"class":"textscan","directory":os.path.relpath(csv_file.resolve().parent,output.resolve().parent).replace(os.sep,"/"),"filename":csv_file.name,"password":"","server":""})
    relation=add(connection,"relation",name=csv_file.name,table=f"[{csv_file.name}]",type="table")
    cols=add(relation,"columns",character_set="UTF-8",header="yes",locale="en_US",separator=",")
    ordered=["vendor_number","vendor_name","purchase_lines","purchased_units","sold_units","purchase_spend","sales_revenue","invoice_amount","freight_cost","sales_to_purchase_units","weighted_unit_purchase_cost"]
    for idx,field in enumerate(ordered):
        add(cols,"column",datatype="string" if field in dict(DIMS) else "real",name=field,ordinal=idx)
    for field,caption in FIELDS:
        dim=field in dict(DIMS)
        add(ds,"column",caption=caption,datatype="string" if dim else "real",name=f"[{field}]",role="dimension" if dim else "measure",type="nominal" if dim else "quantitative")
    worksheets=add(root,"worksheets")
    for measure,label in MEASURES:
        ws=add(worksheets,"worksheet",name=label)
        table=add(ws,"table"); view=add(table,"view")
        add(add(view,"datasources"),"datasource",caption="Vendor Performance",name="vendor_performance")
        deps=add(view,"datasource-dependencies",datasource="vendor_performance")
        for field,caption,dim in [("vendor_name","Vendor Name",True),(measure,label,False)]:
            add(deps,"column",caption=caption,datatype="string" if dim else "real",name=f"[{field}]",role="dimension" if dim else "measure",type="nominal" if dim else "quantitative")
            add(deps,"column-instance",column=f"[{field}]",derivation="None" if dim else "Sum",name=f"[none:{field}:nk]" if dim else f"[sum:{field}:qk]",pivot="key",type="nominal" if dim else "quantitative")
        add(view,"aggregation",value="true")
        add(table,"style")
        panes=add(table,"panes");pane=add(panes,"pane",selection_relaxation_option="selection-relaxation-allow")
        add(pane,"view");add(pane,"mark",**{"class":"Bar"})
        add(table,"rows").text="[vendor_performance].[none:vendor_name:nk]"
        add(table,"cols").text=f"[vendor_performance].[sum:{measure}:qk]"
    dashboards=add(root,"dashboards");dash=add(dashboards,"dashboard",name="Vendor Performance Dashboard")
    add(dash,"style")
    add(dash,"size",maxheight=850,maxwidth=1200,minheight=850,minwidth=1200,sizing_mode="fixed")
    zones=add(dash,"zones")
    container=add(zones,"zone",id=1,type_v2="layout-basic",x=0,y=0,w=100000,h=100000)
    for idx,(_,label) in enumerate(MEASURES):
        add(container,"zone",id=idx+2,name=label,x=0,y=idx*33333,w=100000,h=33333)
    windows=add(root,"windows",saved_dpi_scale_factor="1")
    for _,label in MEASURES: add(windows,"window",**{"class":"worksheet","name":label})
    add(windows,"window",**{"class":"dashboard","name":"Vendor Performance Dashboard"})
    tree=ET.ElementTree(root); ET.indent(tree,space="  ")
    output.parent.mkdir(parents=True,exist_ok=True)
    tree.write(output,encoding="utf-8",xml_declaration=True)
    ET.parse(output)  # XML well-formedness only; the Tableau runtime is required for compatibility.
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv",type=Path,required=True)
    parser.add_argument("--workbook",type=Path,required=True)
    args=parser.parse_args()
    if not args.csv.is_file(): parser.error("Run the warehouse ETL first; vendor_performance.csv is required.")
    generate(args.csv,args.workbook)
    print(f"Tableau workbook starter: {args.workbook}")
