import json, re, sqlite3
from datetime import datetime, timedelta
from io import BytesIO
import pandas as pd
import streamlit as st
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm

ROOT = __import__("pathlib").Path(__file__).parent
DB = ROOT / "quotes.db"
INVENTORY = pd.read_csv(ROOT / "data" / "inventory.csv")
PRICING = pd.read_csv(ROOT / "data" / "pricing.csv")
WAREHOUSES = pd.read_csv(ROOT / "data" / "warehouses.csv")

def init_db():
    with sqlite3.connect(DB) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS quotes (
            quote_id TEXT PRIMARY KEY, buyer TEXT, created_at TEXT,
            total REAL, status TEXT, quote_json TEXT)""")

def parse_rfq(raw):
    """Accept JSON or a simple text RFQ containing SKU and quantity."""
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    # Simple natural-language fallback: SKU-100 x 120, etc.
    items = []
    for sku, qty in re.findall(r'(SKU-\d+)\s*(?:x|:|,)\s*(\d+)', raw.upper()):
        items.append({"sku": sku, "quantity": int(qty)})
    if not items:
        raise ValueError("Could not identify any SKU/quantity pairs. Use the JSON example.")
    return {"buyer":"Demo Buyer", "delivery_location":"Chennai", "payment_terms":"30% advance, balance before dispatch", "items":items}

def freight_for(zone, pallets, weight_kg):
    zone_rate = {"Local": 850, "South": 1800, "West": 2600, "North": 3400, "East": 3000}
    return zone_rate.get(zone, 2600) * max(1, pallets) + max(0, weight_kg-500) * 1.5

def build_quote(rfq, target_price=None):
    buyer = rfq.get("buyer", "B2B Buyer")
    location = rfq.get("delivery_location", "Chennai")
    zone = rfq.get("delivery_zone", "Local")
    items = rfq.get("items", [])
    if not items:
        raise ValueError("RFQ must contain at least one item.")
    lines, shortages, total_cost, total_sell, total_weight, total_pallets = [], [], 0, 0, 0, 0
    for item in items:
        sku, qty = item["sku"].upper(), int(item["quantity"])
        inv = INVENTORY[INVENTORY.sku == sku]
        price_row = PRICING[PRICING.sku == sku]
        if inv.empty or price_row.empty:
            shortages.append(f"{sku}: SKU not found in demo catalogue")
            continue
        unit = float(price_row.iloc[0].unit_price)
        cost = float(price_row.iloc[0].unit_cost)
        stock = int(inv.available.sum())
        discount = 0.0
        for _, slab in price_row.iterrows():
            if qty >= int(slab.min_qty):
                discount = max(discount, float(slab.discount_pct))
        # Requested price is considered as buyer's target for the whole line.
        discounted = unit * (1-discount/100)
        line_total = discounted * qty
        line_cost = cost * qty
        total_cost += line_cost
        total_sell += line_total
        weight = float(inv.iloc[0].weight_kg)
        pallet_qty = float(inv.iloc[0].units_per_pallet)
        total_weight += weight * qty
        pallets = max(1, int((qty + pallet_qty - 1)//pallet_qty))
        total_pallets += pallets
        lines.append({"sku":sku,"description":str(inv.iloc[0].description),"quantity":qty,
                      "unit_price":unit,"discount_pct":discount,"net_unit_price":round(discounted,2),
                      "line_total":round(line_total,2),"available_stock":stock,
                      "weight_kg":weight*qty,"pallets":pallets})
        if stock < qty:
            shortages.append(f"{sku}: requested {qty}, available {stock}")
    if not lines:
        raise ValueError("No valid SKUs found.")
    freight = freight_for(zone, total_pallets, total_weight)
    subtotal = total_sell
    grand_total = subtotal + freight
    margin = ((subtotal-total_cost)/subtotal*100) if subtotal else 0
    min_margin = 12.0
    status = "APPROVAL REQUIRED" if margin < min_margin else "READY TO QUOTE"
    # Buyer target applies as a requested total selling price; never accept below floor.
    counter_offer = None
    if target_price is not None and float(target_price) < grand_total:
        floor_subtotal = total_cost/(1-min_margin/100)
        floor_total = floor_subtotal + freight
        counter_offer = round(max(floor_total, grand_total*0.985), 2)
        if counter_offer < floor_total:
            counter_offer = round(floor_total,2)
    # Greedy split-shipment suggestion by warehouse, where feasible.
    split = []
    for line in lines:
        remaining = line["quantity"]
        for _, wh in inv_for(line["sku"]).sort_values("available", ascending=False).iterrows():
            take = min(remaining, int(wh.available))
            if take:
                split.append({"sku":line["sku"],"warehouse":wh.warehouse,"quantity":take})
                remaining -= take
            if remaining <= 0: break
        if remaining > 0:
            split.append({"sku":line["sku"],"warehouse":"UNFULFILLED","quantity":remaining})
    return {"buyer":buyer,"delivery_location":location,"delivery_zone":zone,
            "payment_terms":rfq.get("payment_terms","30% advance, 70% before dispatch"),
            "lines":lines,"subtotal":round(subtotal,2),"freight":round(freight,2),
            "grand_total":round(grand_total,2),"estimated_margin_pct":round(margin,2),
            "margin_floor_pct":min_margin,"status":status,"shortages":shortages,
            "counter_offer":counter_offer,"split_shipments":split,
            "created_at":datetime.now().isoformat(timespec="seconds"),
            "expires_at":(datetime.now()+timedelta(days=7)).isoformat(timespec="seconds")}

def inv_for(sku):
    return INVENTORY[INVENTORY.sku == sku].copy()

def make_pdf(q, quote_id):
    buff=BytesIO()
    doc=SimpleDocTemplate(buff,pagesize=A4,rightMargin=18*mm,leftMargin=18*mm,topMargin=18*mm,bottomMargin=18*mm)
    styles=getSampleStyleSheet()
    story=[Paragraph("B2B COMMERCIAL QUOTATION",styles["Title"]),Spacer(1,8)]
    story += [Paragraph(f"<b>Quote ID:</b> {quote_id}",styles["Normal"]),
              Paragraph(f"<b>Buyer:</b> {q['buyer']} &nbsp;&nbsp; <b>Delivery:</b> {q['delivery_location']}",styles["Normal"]),
              Paragraph(f"<b>Created:</b> {q['created_at']} &nbsp;&nbsp; <b>Expires:</b> {q['expires_at']}",styles["Normal"]),Spacer(1,12)]
    data=[["SKU","Description","Qty","Unit price","Discount","Line total"]]
    for x in q["lines"]:
        data.append([x["sku"],x["description"],str(x["quantity"]),f"₹{x['unit_price']:,.2f}",f"{x['discount_pct']}%",f"₹{x['line_total']:,.2f}"])
    t=Table(data,repeatRows=1,colWidths=[22*mm,48*mm,15*mm,27*mm,20*mm,30*mm])
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#183153")),("TEXTCOLOR",(0,0),(-1,0),colors.white),
                           ("GRID",(0,0),(-1,-1),.4,colors.grey),("PADDING",(0,0),(-1,-1),6),
                           ("VALIGN",(0,0),(-1,-1),"MIDDLE")]))
    story += [t,Spacer(1,12)]
    totals=[["Subtotal",f"₹{q['subtotal']:,.2f}"],["Freight",f"₹{q['freight']:,.2f}"],["Grand total",f"₹{q['grand_total']:,.2f}"]]
    tt=Table(totals,colWidths=[120*mm,42*mm],hAlign="RIGHT")
    tt.setStyle(TableStyle([("GRID",(0,0),(-1,-1),.4,colors.grey),("PADDING",(0,0),(-1,-1),7),("FONTNAME",(0,2),(-1,2),"Helvetica-Bold")]))
    story += [tt,Spacer(1,12),Paragraph(f"<b>Payment terms:</b> {q['payment_terms']}",styles["Normal"]),
              Paragraph(f"<b>Status:</b> {q['status']}",styles["Normal"]),
              Paragraph("This is a system-generated demo quotation. Final acceptance is subject to human approval where flagged.",styles["Italic"])]
    doc.build(story)
    return buff.getvalue()

init_db()
st.set_page_config(page_title="B2B Quotation Agent",page_icon="📦",layout="wide")
st.title("📦 B2B Wholesale Quotation & Negotiation Agent")
st.caption("Live local demo • RFQ parsing • inventory • tiered discounts • freight • margin guardrails • PDF quote")
with st.sidebar:
    st.header("Demo controls")
    st.metric("Minimum gross margin", "12%")
    st.write("Sample warehouse catalogue")
    st.dataframe(INVENTORY[["sku","warehouse","available"]],hide_index=True,use_container_width=True)
    st.info("No external API key required. Sample data is included.")

sample={"buyer":"Acme Retail Pvt Ltd","delivery_location":"Chennai, Tamil Nadu","delivery_zone":"Local",
        "payment_terms":"30% advance, 70% before dispatch",
        "items":[{"sku":"SKU-100","quantity":120},{"sku":"SKU-200","quantity":60}]}
left,right=st.columns([1,1])
with left:
    st.subheader("1. Inbound buyer RFQ")
    raw=st.text_area("Paste RFQ JSON or simple text (SKU-100 x 120)",value=json.dumps(sample,indent=2),height=300)
    target=st.number_input("Buyer's target total price (₹, optional)",min_value=0.0,value=0.0,step=500.0)
    run=st.button("⚡ Process RFQ & generate quote",type="primary",use_container_width=True)
with right:
    st.subheader("2. What the agent checks")
    st.markdown("- SKU and quantity validation\n- Available stock across warehouses\n- Volume-based discount slabs\n- Freight by delivery zone, pallets and weight\n- Gross margin floor (12%)\n- Split-shipment feasibility")
    st.subheader("Supported delivery zones")
    st.write("Local • South • West • North • East")

if run:
    try:
        rfq=parse_rfq(raw)
        q=build_quote(rfq,target if target>0 else None)
        quote_id="Q-"+datetime.now().strftime("%Y%m%d-%H%M%S")
        with sqlite3.connect(DB) as con:
            con.execute("INSERT OR REPLACE INTO quotes VALUES (?,?,?,?,?,?)",
                        (quote_id,q["buyer"],q["created_at"],q["grand_total"],q["status"],json.dumps(q)))
        st.session_state["last_quote"]=q
        st.session_state["last_id"]=quote_id
    except Exception as e:
        st.error(str(e))

if "last_quote" in st.session_state:
    q=st.session_state["last_quote"]; quote_id=st.session_state["last_id"]
    st.divider()
    st.subheader("3. Agent's commercial decision")
    c1,c2,c3=st.columns(3)
    c1.metric("Grand total",f"₹{q['grand_total']:,.2f}")
    c2.metric("Estimated gross margin",f"{q['estimated_margin_pct']}%")
    c3.metric("Quote status",q["status"])
    if q["status"]=="APPROVAL REQUIRED":
        st.warning("Margin is below the approved 12% floor. Route this quote to a human approver; do not auto-issue it.")
    else:
        st.success("Quote is within the configured margin policy.")
    if q["shortages"]:
        st.warning("Stock exceptions: "+"; ".join(q["shortages"]))
    st.dataframe(pd.DataFrame(q["lines"]),use_container_width=True,hide_index=True)
    st.write(f"**Subtotal:** ₹{q['subtotal']:,.2f}  |  **Freight:** ₹{q['freight']:,.2f}  |  **Total:** ₹{q['grand_total']:,.2f}")
    st.write(f"**Payment milestones:** {q['payment_terms']}")
    st.write(f"**Quote expires:** {q['expires_at']}")
    with st.expander("Warehouse split-shipment plan"):
        st.dataframe(pd.DataFrame(q["split_shipments"]),use_container_width=True,hide_index=True)
    if q["counter_offer"] is not None:
        st.info(f"Buyer target is below the quote. Suggested safe counter-offer: ₹{q['counter_offer']:,.2f}")
    st.subheader("4. Conversational counter-offer")
    buyer_offer=st.number_input("Enter buyer's revised offer (₹)",min_value=0.0,value=float(q["grand_total"]*0.95),step=250.0,key="buyer_offer")
    if st.button("Evaluate buyer's offer"):
        floor_subtotal=sum(x["quantity"]*float(INVENTORY[INVENTORY.sku==x["sku"]].iloc[0].unit_cost) for x in q["lines"])/(1-q["margin_floor_pct"]/100)
        floor_total=floor_subtotal+q["freight"]
        if buyer_offer>=floor_total:
            st.success(f"Offer is within margin policy. It can be considered for acceptance at ₹{buyer_offer:,.2f}, subject to authorized approval.")
        else:
            st.error(f"Offer rejected by automated guardrail. Minimum safe total is ₹{floor_total:,.2f}. Escalate to human sales manager.")
    pdf=make_pdf(q,quote_id)
    st.download_button("⬇ Download quotation PDF",data=pdf,file_name=f"{quote_id}.pdf",mime="application/pdf")
    st.download_button("⬇ Download structured quote JSON",data=json.dumps(q,indent=2),file_name=f"{quote_id}.json",mime="application/json")
    st.caption(f"Quote saved locally in SQLite • {quote_id}")

st.divider()
st.subheader("5. Previously generated quotes")
with sqlite3.connect(DB) as con:
    history=pd.read_sql_query("SELECT quote_id,buyer,created_at,total,status FROM quotes ORDER BY created_at DESC",con)
if history.empty: st.caption("No saved quotes yet. Process an RFQ to create one.")
else: st.dataframe(history,use_container_width=True,hide_index=True)
