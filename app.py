from __future__ import annotations

import io
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st


# ------------------------------------------------------------
# Project paths and tool detection
# ------------------------------------------------------------
APP_DIR = Path(__file__).resolve().parent
SEARCH_DIRS = [APP_DIR, APP_DIR.parent]
PROJECT_TITLE = "LLVM and MLIR-Based Traffic Code Optimization and Analysis"

TOOL_CANDIDATES = {
    "clang": ["clang-18", "clang"],
    "opt": ["opt-18", "opt"],
    "mlir-opt": ["mlir-opt-18", "mlir-opt"],
    "llvm-config": ["llvm-config-18", "llvm-config"],
}


def find_tool(tool_name: str) -> str | None:
    for candidate in TOOL_CANDIDATES.get(tool_name, [tool_name]):
        path = shutil.which(candidate)
        if path:
            return path
    return None


def find_project_file(names: list[str]) -> Path | None:
    for folder in SEARCH_DIRS:
        for name in names:
            candidate = folder / name
            if candidate.is_file():
                return candidate
    # Search one level below the project folder, excluding virtual environments.
    for folder in SEARCH_DIRS:
        if folder.exists():
            for candidate in folder.glob("**/*"):
                if any(part in {"venv", ".venv", "__pycache__", ".git"} for part in candidate.parts):
                    continue
                if candidate.is_file() and candidate.name in names:
                    return candidate
    return None


def read_text_file(path: Path | None, limit: int = 50000) -> str:
    if not path or not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def run_command(command: list[str], input_text: str | None = None) -> tuple[int, str]:
    try:
        result = subprocess.run(
            command,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=30,
            cwd=str(APP_DIR),
        )
        output = (result.stdout or "") + (result.stderr or "")
        return result.returncode, output.strip()
    except FileNotFoundError:
        return 127, f"Required tool not found: {command[0]}"
    except subprocess.TimeoutExpired:
        return 124, "The command took too long and was stopped."
    except Exception as exc:
        return 1, str(exc)


# ------------------------------------------------------------
# LLVM IR helpers
# ------------------------------------------------------------
def llvm_ir_stats(ir_text: str) -> dict:
    lines = ir_text.splitlines()
    functions = re.findall(r"^\s*define\b.*?@([^(]+)\(", ir_text, flags=re.MULTILINE)
    instruction_count = 0
    basic_blocks = 0
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        if stripped.endswith(":") and not stripped.startswith("!"):
            basic_blocks += 1
            continue
        if stripped.startswith("define ") or stripped == "}":
            continue
        if stripped.startswith("declare ") or stripped.startswith("attributes "):
            continue
        if stripped.startswith("!"):
            continue
        if re.match(r"(%[-\w.$]+\s*=|br\b|ret\b|store\b|call\b|switch\b|unreachable\b|resume\b|invoke\b)", stripped):
            instruction_count += 1
    return {
        "functions": len(functions),
        "function_names": functions,
        "instructions": instruction_count,
        "basic_blocks": basic_blocks,
        "lines": len(lines),
    }


def count_instructions_by_function(ir_text: str) -> list[tuple[str, int]]:
    output = []
    current = None
    count = 0
    for line in ir_text.splitlines():
        stripped = line.strip()
        match = re.match(r"define\b.*?@([^(]+)\(", stripped)
        if match:
            if current is not None:
                output.append((current, count))
            current = match.group(1)
            count = 0
            continue
        if current is not None:
            if stripped == "}":
                output.append((current, count))
                current = None
                count = 0
            elif stripped and not stripped.startswith(";") and not stripped.endswith(":") and not stripped.startswith("!"):
                count += 1
    if current is not None:
        output.append((current, count))
    return output


def discover_artifact(names: list[str]) -> tuple[str, str]:
    path = find_project_file(names)
    return (str(path), read_text_file(path)) if path else ("", "")


# ------------------------------------------------------------
# Traffic data helpers
# ------------------------------------------------------------
DEMO_DATA = pd.DataFrame(
    {
        "vehicle_count": [35, 48, 62, 80, 92, 55, 43, 76, 88, 29],
        "road_capacity": [100] * 10,
        "average_speed": [48, 42, 35, 25.5, 19, 38, 45, 29, 22, 52],
        "sensor_id": ["S1", "S2", "S3", "S4", "S5", "S1", "S2", "S3", "S4", "S5"],
    }
)


def pick_column(columns, keywords):
    lowered = {str(c).lower(): c for c in columns}
    for keyword in keywords:
        for low, original in lowered.items():
            if keyword in low:
                return original
    return None


def make_congestion_series(df: pd.DataFrame, vehicle_col, capacity_col):
    if vehicle_col and capacity_col:
        vehicles = pd.to_numeric(df[vehicle_col], errors="coerce")
        capacity = pd.to_numeric(df[capacity_col], errors="coerce").replace(0, pd.NA)
        return (vehicles / capacity * 100).round(2)
    return None


# ------------------------------------------------------------
# Page configuration and style
# ------------------------------------------------------------
st.set_page_config(
    page_title="LLVM + MLIR Traffic Optimizer",
    page_icon="🚦",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp { background: #f5f7fb; color: #172033; }
    [data-testid="stSidebar"] { background: #101c35; }
    [data-testid="stSidebar"] * { color: #f4f7ff !important; }
    h1, h2, h3 { color: #14213d !important; }
    p, label, li, div { color: inherit; }
    .hero {
        padding: 25px; border-radius: 15px; color: white;
        background: linear-gradient(115deg, #14213d, #245b91);
        margin-bottom: 18px;
    }
    .hero h1, .hero p { color: white !important; }
    .small-note { color: #53627a; font-size: 0.9rem; }
    div[data-testid="stMetric"] {
        background: white; border: 1px solid #e3e8f0;
        padding: 14px; border-radius: 12px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.sidebar.title("🚦 Project Dashboard")
st.sidebar.caption("LLVM • MLIR • Traffic Analysis")
page = st.sidebar.radio(
    "Choose a module",
    [
        "Home Dashboard",
        "Traffic Dataset Analysis",
        "MLIR Code Optimizer",
        "LLVM IR Analyzer",
        "Performance Comparison",
        "Reports Dashboard",
        "About Project",
    ],
)
st.sidebar.divider()
st.sidebar.caption("Compiler tools are detected from the current Ubuntu/WSL environment.")


# ------------------------------------------------------------
# Home Dashboard
# ------------------------------------------------------------
if page == "Home Dashboard":
    st.markdown(
        f"""
        <div class="hero">
            <h1>{PROJECT_TITLE}</h1>
            <p>A supporting dashboard to explore traffic calculations, LLVM intermediate
            representation, MLIR transformations, and analysis results.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    clang_path = find_tool("clang")
    opt_path = find_tool("opt")
    mlir_path = find_tool("mlir-opt")
    llvm_config_path = find_tool("llvm-config")

    c_file = find_project_file(["traffic_analytics.c", "traffic.c"])
    o0_file = find_project_file(["traffic_O0.ll", "traffic_O0.ll.txt"])
    o2_file = find_project_file(["traffic_O2.ll", "traffic_optimized.ll"])
    mlir_file = find_project_file(["traffic_sample.mlir", "traffic.mlir", "traffic_optimized.mlir"])

    a, b, c, d = st.columns(4)
    a.metric("Project source", "Found" if c_file else "Not found")
    b.metric("LLVM Clang", "Available" if clang_path else "Not found")
    c.metric("LLVM opt", "Available" if opt_path else "Not found")
    d.metric("MLIR optimizer", "Available" if mlir_path else "Not found")

    st.subheader("Project workflow")
    st.markdown(
        """
        1. **Traffic C program** – calculates an illustrative congestion indicator.
        2. **Clang** – generates LLVM IR from the C source.
        3. **LLVM opt** – applies standard optimization passes to LLVM IR.
        4. **Custom analysis pass** – counts instructions in each function.
        5. **MLIR tool** – verifies and applies supported MLIR transformations.
        6. **Dashboard** – displays the available inputs, outputs, and comparisons.
        """
    )

    st.subheader("Project files")
    files_table = pd.DataFrame(
        [
            ["traffic_analytics.c", "C traffic example", "Found" if c_file else "Missing"],
            ["traffic_O0.ll", "Baseline LLVM IR", "Found" if o0_file else "Missing"],
            ["traffic_O2.ll / traffic_optimized.ll", "Optimized LLVM IR", "Found" if o2_file else "Missing"],
            ["MLIR input", "MLIR example", "Found" if mlir_file else "Missing"],
            ["Clang", "C to LLVM IR compiler", "Available" if clang_path else "Missing"],
            ["opt", "LLVM optimization tool", "Available" if opt_path else "Missing"],
            ["mlir-opt", "MLIR transformation tool", "Available" if mlir_path else "Missing"],
            ["llvm-config", "LLVM build configuration", "Available" if llvm_config_path else "Missing"],
        ],
        columns=["Item", "Purpose", "Status"],
    )
    st.dataframe(files_table, use_container_width=True, hide_index=True)
    st.info("If LLVM/MLIR tools show as missing, start this dashboard from Ubuntu/WSL, where the tools were installed.")


# ------------------------------------------------------------
# Traffic Dataset Analysis
# ------------------------------------------------------------
elif page == "Traffic Dataset Analysis":
    st.title("Traffic Dataset Analysis")
    st.write("Upload a traffic CSV file to inspect its columns, summary statistics, and traffic indicators.")

    uploaded = st.file_uploader("Upload traffic dataset (CSV)", type=["csv"])
    if uploaded is not None:
        try:
            df = pd.read_csv(uploaded)
            data_source = f"Uploaded file: {uploaded.name}"
        except Exception as exc:
            st.error(f"Could not read this CSV file: {exc}")
            st.stop()
    else:
        default_csv = find_project_file(["smart_city_traffic_dataset_1000.csv", "traffic_data.csv", "traffic_dataset.csv"])
        if default_csv:
            try:
                df = pd.read_csv(default_csv)
                data_source = f"Project file: {default_csv.name}"
            except Exception:
                df = DEMO_DATA.copy()
                data_source = "Built-in demonstration data (synthetic)"
        else:
            df = DEMO_DATA.copy()
            data_source = "Built-in demonstration data (synthetic)"

    st.caption(data_source)
    if df.empty:
        st.warning("The selected dataset has no rows.")
        st.stop()

    st.subheader("Dataset overview")
    x1, x2, x3 = st.columns(3)
    x1.metric("Rows", f"{len(df):,}")
    x2.metric("Columns", len(df.columns))
    x3.metric("Missing cells", int(df.isna().sum().sum()))

    st.write("Preview")
    st.dataframe(df.head(20), use_container_width=True)

    st.subheader("Select traffic columns")
    vehicle_guess = pick_column(df.columns, ["vehicle_count", "vehicle", "traffic_volume", "vehicles", "count"])
    capacity_guess = pick_column(df.columns, ["road_capacity", "capacity"])
    speed_guess = pick_column(df.columns, ["average_speed", "avg_speed", "speed"])

    col1, col2, col3 = st.columns(3)
    with col1:
        vehicle_col = st.selectbox("Vehicle count column", ["None"] + list(df.columns),
                                   index=(list(df.columns).index(vehicle_guess) + 1) if vehicle_guess in df.columns else 0)
    with col2:
        capacity_col = st.selectbox("Road capacity column", ["None"] + list(df.columns),
                                    index=(list(df.columns).index(capacity_guess) + 1) if capacity_guess in df.columns else 0)
    with col3:
        speed_col = st.selectbox("Average speed column", ["None"] + list(df.columns),
                                 index=(list(df.columns).index(speed_guess) + 1) if speed_guess in df.columns else 0)

    vehicle_col = None if vehicle_col == "None" else vehicle_col
    capacity_col = None if capacity_col == "None" else capacity_col
    speed_col = None if speed_col == "None" else speed_col

    congestion = make_congestion_series(df, vehicle_col, capacity_col)
    if congestion is not None:
        valid = congestion.dropna()
        if not valid.empty:
            st.subheader("Illustrative congestion indicator")
            st.metric("Average indicator", f"{valid.mean():.2f}%")
            chart_df = pd.DataFrame({"Congestion indicator (%)": valid.reset_index(drop=True)})
            st.line_chart(chart_df)
            st.caption("Calculated as vehicle count ÷ road capacity × 100. This is an illustrative project indicator, not a validated traffic-engineering measure.")
            status = pd.cut(valid, bins=[-float("inf"), 40, 75, float("inf")],
                            labels=["Low", "Medium", "High"], right=False)
            st.write("Indicator categories")
            st.dataframe(status.value_counts().rename_axis("Category").reset_index(name="Records"),
                         use_container_width=True, hide_index=True)
        else:
            st.warning("No valid values were found for the selected vehicle and capacity columns.")
    else:
        st.info("Select both a vehicle-count column and a road-capacity column to calculate the illustrative congestion indicator.")

    if speed_col:
        speeds = pd.to_numeric(df[speed_col], errors="coerce").dropna()
        if not speeds.empty:
            st.subheader("Speed summary")
            m1, m2, m3 = st.columns(3)
            m1.metric("Average speed", f"{speeds.mean():.2f}")
            m2.metric("Minimum speed", f"{speeds.min():.2f}")
            m3.metric("Maximum speed", f"{speeds.max():.2f}")
            st.bar_chart(speeds.reset_index(drop=True))

    with st.expander("Column names and descriptive statistics"):
        st.write(list(df.columns))
        st.dataframe(df.describe(include="all").transpose(), use_container_width=True)


# ------------------------------------------------------------
# MLIR Code Optimizer
# ------------------------------------------------------------
elif page == "MLIR Code Optimizer":
    st.title("MLIR Code Optimizer")
    st.write("Enter an MLIR program and run the installed MLIR optimizer with canonicalization and common-subexpression elimination.")

    default_mlir = """module {
  func.func @traffic(%vehicles: i32, %capacity: i32) -> i32 {
    %c100 = arith.constant 100 : i32
    %product = arith.muli %vehicles, %c100 : i32
    %result = arith.divsi %product, %capacity : i32
    return %result : i32
  }
}"""

    mlir_path = find_project_file(["traffic_sample.mlir", "traffic.mlir"])
    initial_mlir = read_text_file(mlir_path) if mlir_path else default_mlir
    mlir_input = st.text_area("MLIR input", value=initial_mlir, height=260)
    mlir_tool = find_tool("mlir-opt")

    if mlir_tool:
        st.success(f"MLIR tool found: {mlir_tool}")
    else:
        st.warning("mlir-opt was not found. Install/use the MLIR tools in Ubuntu/WSL to run transformations.")

    if st.button("Run MLIR transformations", type="primary", disabled=not bool(mlir_tool)):
        code, output = run_command([mlir_tool, "--canonicalize", "--cse"], input_text=mlir_input)
        if code == 0:
            st.success("MLIR processing completed successfully.")
            st.subheader("Transformed MLIR output")
            st.code(output or "(The tool returned empty output.)", language="text")
            st.download_button("Download transformed MLIR", output, file_name="traffic_optimized.mlir")
        else:
            st.error("MLIR processing failed. Check the input syntax and the tool version.")
            st.code(output or f"Exit code: {code}")

    st.caption("The input is processed by mlir-opt. This is a separate MLIR workflow; it is not automatically converted from the traffic C source.")


# ------------------------------------------------------------
# LLVM IR Analyzer
# ------------------------------------------------------------
elif page == "LLVM IR Analyzer":
    st.title("LLVM IR Analyzer")
    st.write("Upload an LLVM .ll file or use an IR file already present in the project folder.")

    uploaded_ir = st.file_uploader("Upload LLVM IR file", type=["ll", "txt"])
    if uploaded_ir is not None:
        ir_text = uploaded_ir.getvalue().decode("utf-8", errors="replace")
        ir_name = uploaded_ir.name
    else:
        ir_path = find_project_file(["traffic_O0.ll", "traffic_optimized.ll", "traffic_O2.ll", "optimized.ll"])
        ir_text = read_text_file(ir_path)
        ir_name = ir_path.name if ir_path else ""

    if not ir_text:
        st.info("No LLVM IR file was found. Generate one in Ubuntu with: clang -O0 -S -emit-llvm traffic_analytics.c -o traffic_O0.ll")
    else:
        stats = llvm_ir_stats(ir_text)
        st.caption(f"Analyzing: {ir_name}")
        a, b, c, d = st.columns(4)
        a.metric("Functions", stats["functions"])
        b.metric("Instructions", stats["instructions"])
        c.metric("Basic blocks", stats["basic_blocks"])
        d.metric("IR lines", stats["lines"])

        st.subheader("Instruction count by function")
        per_function = count_instructions_by_function(ir_text)
        if per_function:
            st.dataframe(pd.DataFrame(per_function, columns=["Function", "Instruction count"]),
                         use_container_width=True, hide_index=True)
            st.bar_chart(pd.DataFrame(per_function, columns=["Function", "Instruction count"]).set_index("Function"))
        else:
            st.warning("No function definitions were detected. Check that the uploaded file is textual LLVM IR.")

        with st.expander("View LLVM IR source"):
            st.code(ir_text, language="llvm")

        st.download_button("Download analyzed LLVM IR", ir_text, file_name=ir_name or "input.ll")


# ------------------------------------------------------------
# Performance Comparison
# ------------------------------------------------------------
elif page == "Performance Comparison":
    st.title("Before-and-After Comparison")
    st.write("Compare available LLVM IR files using structural metrics. Instruction count and file size are not the same as runtime performance.")

    uploaded_before = st.file_uploader("Optional: upload baseline LLVM IR", type=["ll", "txt"], key="before")
    uploaded_after = st.file_uploader("Optional: upload optimized LLVM IR", type=["ll", "txt"], key="after")

    before_path = find_project_file(["traffic_O0.ll", "traffic.ll"])
    after_path = find_project_file(["traffic_optimized.ll", "traffic_O2.ll"])

    before_text = uploaded_before.getvalue().decode("utf-8", errors="replace") if uploaded_before else read_text_file(before_path)
    after_text = uploaded_after.getvalue().decode("utf-8", errors="replace") if uploaded_after else read_text_file(after_path)
    before_name = uploaded_before.name if uploaded_before else (before_path.name if before_path else "Baseline IR")
    after_name = uploaded_after.name if uploaded_after else (after_path.name if after_path else "Optimized IR")

    if before_text and after_text:
        before_stats = llvm_ir_stats(before_text)
        after_stats = llvm_ir_stats(after_text)
        comparison = pd.DataFrame(
            [
                ["Functions", before_stats["functions"], after_stats["functions"]],
                ["Instructions", before_stats["instructions"], after_stats["instructions"]],
                ["Basic blocks", before_stats["basic_blocks"], after_stats["basic_blocks"]],
                ["Text lines", before_stats["lines"], after_stats["lines"]],
                ["File size (bytes)", len(before_text.encode("utf-8")), len(after_text.encode("utf-8"))],
            ],
            columns=["Metric", "Before", "After"],
        )
        st.caption(f"Before: {before_name}  |  After: {after_name}")
        st.dataframe(comparison, use_container_width=True, hide_index=True)
        delta = before_stats["instructions"] - after_stats["instructions"]
        st.metric("Instruction-count difference (Before − After)", delta)
        if delta > 0:
            st.success(f"The optimized file contains {delta} fewer counted instructions.")
        elif delta < 0:
            st.info(f"The optimized file contains {abs(delta)} more counted instructions.")
        else:
            st.info("The counted instruction totals are equal.")
        st.caption("This is a static IR comparison only. It does not prove that execution is faster.")
        with st.expander("View unified text difference"):
            import difflib
            diff_text = "".join(
                difflib.unified_diff(
                    before_text.splitlines(keepends=True),
                    after_text.splitlines(keepends=True),
                    fromfile=before_name,
                    tofile=after_name,
                )
            )
            st.code(diff_text or "No text differences detected.", language="diff")
    else:
        st.warning("Both baseline and optimized LLVM IR files are needed. Generate them using Clang and opt, or upload both files here.")
        st.code(
            "clang -O0 -S -emit-llvm traffic_analytics.c -o traffic_O0.ll\n"
            "opt -passes=\"default<O2>\" traffic_O0.ll -S -o traffic_optimized.ll",
            language="bash",
        )


# ------------------------------------------------------------
# Reports Dashboard
# ------------------------------------------------------------
elif page == "Reports Dashboard":
    st.title("Reports Dashboard")
    st.write("Create a small downloadable summary of the files and analysis outputs currently available.")

    c_file = find_project_file(["traffic_analytics.c", "traffic.c"])
    o0_path = find_project_file(["traffic_O0.ll"])
    o2_path = find_project_file(["traffic_O2.ll", "traffic_optimized.ll"])
    mlir_path = find_project_file(["traffic_sample.mlir", "traffic.mlir"])
    mlir_out_path = find_project_file(["traffic_optimized.mlir"])
    pass_path = find_project_file(["instruction_pass.cpp", "mypass.cpp"])

    report_rows = [
        ["C source", c_file.name if c_file else "Not found", "Available" if c_file else "Missing"],
        ["Baseline LLVM IR", o0_path.name if o0_path else "Not found", "Available" if o0_path else "Missing"],
        ["Optimized LLVM IR", o2_path.name if o2_path else "Not found", "Available" if o2_path else "Missing"],
        ["MLIR input", mlir_path.name if mlir_path else "Not found", "Available" if mlir_path else "Missing"],
        ["MLIR output", mlir_out_path.name if mlir_out_path else "Not found", "Available" if mlir_out_path else "Missing"],
        ["Custom pass source", pass_path.name if pass_path else "Not found", "Available" if pass_path else "Missing"],
        ["Clang", find_tool("clang") or "Not found", "Available" if find_tool("clang") else "Missing"],
        ["LLVM opt", find_tool("opt") or "Not found", "Available" if find_tool("opt") else "Missing"],
        ["MLIR optimizer", find_tool("mlir-opt") or "Not found", "Available" if find_tool("mlir-opt") else "Missing"],
    ]
    report_df = pd.DataFrame(report_rows, columns=["Component", "Detected item", "Status"])
    st.dataframe(report_df, use_container_width=True, hide_index=True)

    report_text = (
        f"{PROJECT_TITLE}\n"
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        "This report lists files and compiler tools detected by the dashboard.\n"
        "A detected file does not by itself prove that its command completed successfully.\n\n"
        + report_df.to_string(index=False)
        + "\n\nNote: instruction counts and IR file sizes are static measures; they do not prove runtime speed improvement.\n"
    )
    st.download_button(
        "Download project status report",
        report_text,
        file_name="llvm_mlir_project_status_report.txt",
        mime="text/plain",
        type="primary",
    )
    st.download_button(
        "Download component status CSV",
        report_df.to_csv(index=False).encode("utf-8"),
        file_name="project_component_status.csv",
        mime="text/csv",
    )


# ------------------------------------------------------------
# About Project
# ------------------------------------------------------------
elif page == "About Project":
    st.title("About the Project")
    st.markdown(
        """
        **Project title:** LLVM and MLIR-Based Traffic Code Optimization and Analysis

        **Purpose:** Demonstrate how a small C traffic-calculation program can be compiled
        into LLVM Intermediate Representation, optimized using LLVM tools, and examined
        using a custom instruction-counting analysis pass. A separate MLIR example
        demonstrates MLIR processing.

        **Main technologies**
        - C: sample traffic calculation.
        - Clang: generates LLVM IR from C source.
        - LLVM `opt`: runs standard LLVM optimization passes.
        - C++: implements the custom LLVM analysis plugin.
        - MLIR `mlir-opt`: verifies and runs MLIR transformations.
        - Python and Streamlit: provide the supporting dashboard.

        **Important scope note:** The dashboard is a presentation and analysis layer.
        The actual compiler transformations are performed by LLVM and MLIR tools.
        The custom instruction-counting pass reports counts; it does not modify IR.
        The traffic congestion percentage is an illustrative calculation, not a
        validated traffic-engineering prediction.
        """
    )

st.sidebar.divider()
st.sidebar.caption("Educational demonstration • Use actual tool outputs in the final report.")
