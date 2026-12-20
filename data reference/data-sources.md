# Data Sources & Traceability Register — Hansville Landfill 2024

## 1. Source Reports

The reference dataset is compiled from the following uploaded monitoring reports:

- Q2 2024 Hansville Monitoring Report.
- Q3 2024 Hansville Monitoring Report.
- Q4 2024 Annual Hansville Monitoring Report.

The Q4 annual report also contains historical quarterly monitoring tables for Q1, Q2 and Q3 2024.

## 2. Dataset Traceability

| Dataset / File | Source Report | Quarter / Coverage | Measurement or Event Dates | PDF Pages | Units |
|---|---|---|---|---|---|
| `wells.csv` | Q4 Annual 2024 Report | Q1 2024, Table A-1 | 2024-03-28 | 27 | % by volume, inH₂O, °F, SCFM |
| `wells.csv` | Q2 2024 Report | Q2 2024, Table A-1 | 2024-06-26 | 9 | % by volume, inH₂O, °F, SCFM |
| `wells.csv` | Q4 Annual 2024 Report | Q2 2024, Table A-2 | 2024-06-26 | 28 | % by volume, inH₂O, °F, SCFM |
| `wells.csv` | Q3 2024 Report | Q3 2024, Table A-1 | 2024-09-25 and 2024-09-30 | 10 | % by volume, inH₂O, °F, SCFM |
| `wells.csv` | Q4 Annual 2024 Report | Q3 2024, Table A-3 | 2024-09-25 and 2024-09-30 | 29 | % by volume, inH₂O, °F, SCFM |
| `wells.csv` | Q4 Annual 2024 Report | Q4 2024, Table A-4 | 2024-12-26 | 30 | % by volume, inH₂O, °F, SCFM |
| `blower.csv` | Q2, Q3 and Q4 Annual Reports | Q1–Q4 2024 | 2024-03-28, 2024-06-26, 2024-09-25, 2024-12-26 | Q4: 14, 27–30; Q3: 3, 10; Q2: 3, 9 | % by volume, inH₂O, °F, SCFM |
| `condensate.csv` | Q3 and Q4 Annual Reports | Q3–Q4 2024 | 2024-09-30, 2024-10-08, 2024-12-26 | Q3: 3, 11; Q4: 15, 31 | Gallons, fill fraction |
| `network-inventory.csv` | Q2, Q3 and Q4 Annual Reports | Annual infrastructure inventory | As-built information and 2024 status | Q4: 8–9, 11, 14–15, 31; Q3: 11; Q2: 10 | Inches, feet, gallons |
| `monitoring-history.csv` | Q2, Q3 and Q4 Annual Reports | Q1–Q4 2024 | 2024-03-15 through 2024-12-26 | Q4: 13–15, 23, 27–30, 137–150; Q3: 2–3; Q2: 2–3 | Mixed; see individual records |

## 3. Data Handling and Traceability

- Original measurement units are preserved in the CSV datasets.
- Each record retains its source report and PDF page reference where available.
- Missing measurements are represented using `NOT_AVAILABLE`.
- Conflicting source observations are retained with an appropriate quality flag rather than silently overwritten.
- Derived values are identified in the `data_type` field.
- External weather observations and future simulation inputs must be documented separately from the original landfill measurements.

## 4. Important Interpretation Notes

- Quarterly measurements may have different dates and times. They must not automatically be treated as one simultaneous operating snapshot.
- Flow values are recorded only where the source reports provide measurements.
- The network inventory represents documented infrastructure categories and available attributes. It is not a complete surveyed pipe-network model.
- Map-based dimensions and simulation assumptions must not be confused with directly documented engineering measurements.