# B2B Wholesale Quotation & Negotiation Agent

A runnable local demo for automating wholesale B2B RFQs.

## Features
- Accepts RFQ as JSON or simple text such as `SKU-100 x 120`
- Validates SKUs and checks stock across multiple warehouses
- Applies quantity-based discount slabs
- Estimates freight using delivery zone, pallet count and weight
- Enforces a configurable 12% gross-margin floor
- Suggests a counter-offer when the buyer target is too low
- Evaluates revised buyer offers against the margin floor
- Suggests warehouse split shipments
- Generates a downloadable PDF and structured JSON quote
- Stores quote history in local SQLite

## Requirements
- Python 3.9 or newer
- Internet connection only for installing packages

## Run on Windows
1. Extract the ZIP file.
2. Open the extracted `b2b_quotation_agent` folder.
3. Open Command Prompt in that folder.
4. Run:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Run on macOS / Linux
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The app opens in your browser, usually at http://localhost:8501.

## Demo RFQ
The app starts with this sample RFQ:

```json
{
  "buyer": "Acme Retail Pvt Ltd",
  "delivery_location": "Chennai, Tamil Nadu",
  "delivery_zone": "Local",
  "payment_terms": "30% advance, 70% before dispatch",
  "items": [
    {"sku": "SKU-100", "quantity": 120},
    {"sku": "SKU-200", "quantity": 60}
  ]
}
```

## Project structure
```
b2b_quotation_agent/
  app.py
  requirements.txt
  README.md
  data/
    inventory.csv
    pricing.csv
    warehouses.csv
```

## Important demo assumptions
- All inventory, costs, prices, freight rates and warehouses are sample data.
- Freight is a transparent demo estimate, not a live carrier rate.
- The margin policy is a 12% gross-margin floor.
- The app does not send quotes to real buyers or make binding commitments.
- A below-floor quote is flagged for human approval. Configure policy values and validate with your business before production use.

## Suggested presentation
1. Paste the sample RFQ.
2. Click **Process RFQ & generate quote**.
3. Show the stock, discounts, freight and margin result.
4. Enter a buyer's lower revised offer and demonstrate the guardrail.
5. Download the PDF and JSON quote.
6. Expand the split-shipment plan.
