# Smart City Traffic Analytics — workload for LLVM + MLIR

This package provides a realistic *synthetic* traffic-sensor analytics workload. It reads CSV sensor records, validates input, calculates a rule-based congestion score, classifies congestion, flags possible anomalies, and writes an enriched CSV report.

It is intended as a C workload for your LLVM/MLIR optimization project. It is not a live traffic service and its scoring rules are illustrative, not validated for operational traffic management.

## Files
- `traffic_analytics.c` — complete C program
- `traffic_data.csv` — synthetic 10,000-row dataset plus header
- `README.md` — commands and workflow
- `requirements.txt` — Python dependency if you use the optional Streamlit UI in your main project

## Run the C program in Ubuntu/WSL
```bash
cd ~/mlir_project
# Put traffic_analytics.c and traffic_data.csv in this directory first.
gcc -O0 -Wall -Wextra traffic_analytics.c -o traffic_analytics
./traffic_analytics traffic_data.csv traffic_report.csv
head traffic_report.csv
```

Or use Clang:
```bash
clang -O0 -Wall -Wextra traffic_analytics.c -o traffic_analytics
./traffic_analytics traffic_data.csv traffic_report.csv
```

## Generate LLVM IR before and after optimization
```bash
clang -O0 -S -emit-llvm traffic_analytics.c -o traffic_O0.ll
clang -O2 -S -emit-llvm traffic_analytics.c -o traffic_O2.ll
```
These files demonstrate LLVM IR generated from the C workload. `-O0` and `-O2` use Clang/LLVM's standard optimization pipelines. They are useful as a baseline comparison.

## How this fits with MLIR
Your existing Streamlit prototype currently accepts MLIR source code, not C source or CSV data. It cannot directly feed `traffic_analytics.c` into MLIR. The C workload can first be compiled to LLVM IR with Clang, but translating arbitrary LLVM IR back into general MLIR is not a standard drop-in path. For an end-to-end C→MLIR demo, you need a C-to-MLIR frontend/integration or you can write representative MLIR kernels (for example, congestion-score calculation) and run those through the existing MLIR pipeline.

## Dataset fields
- `sensor_id`: synthetic sensor identifier
- `timestamp`: Unix timestamp in seconds
- `vehicle_count`: number of vehicles during the sampling window
- `avg_speed_kmh`: average measured speed
- `occupancy_pct`: estimated percentage of detector occupancy
- `road_capacity`: synthetic capacity for the road segment

The generated dataset includes varied traffic conditions and a small number of deliberately malformed rows for testing input validation.
