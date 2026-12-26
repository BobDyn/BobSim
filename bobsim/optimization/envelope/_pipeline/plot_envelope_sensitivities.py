"""Plot changes from the baseline for one vehicle input at a time."""
from pathlib import Path

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
import pandas as pd

from bobsim.optimization.envelope._pipeline.sensitivity import BUILD_DIR, RESULTS_DIR

DEFAULT_RAW_DIR = BUILD_DIR / "envelope_sensitivities"
DEFAULT_OUTPUT = RESULTS_DIR / "envelope_sensitivity_report.pdf"
METRICS = {
    "lateral_max_mps2": "Peak lateral acceleration (m/s²)",
    "drive_max_mps2": "Peak drive acceleration (m/s²)",
    "brake_min_mps2": "Minimum brake acceleration (m/s²)",
    "yaw_min_nm": "Minimum yaw moment (N m)",
    "yaw_max_nm": "Maximum yaw moment (N m)",
}


def make_pdf(results: pd.DataFrame, destination: Path) -> None:
    """Include the baseline on every curve so asymmetric responses stay visible."""
    with PdfPages(destination) as pdf:
        for field, variants in results.iloc[1:].groupby("active_swept_parameter", sort=False):
            field = str(field)
            values = pd.concat([results.iloc[:1], variants]).sort_values(field)
            figure = Figure(figsize=(9, 10), layout="constrained")
            figure.suptitle(f"BobLib Lite   /   {field}")
            for axis, (key, title) in zip(figure.subplots(3, 2).flat, METRICS.items()):
                axis.plot(values[field], values[key], ".-")
                axis.axvline(results.iloc[0][field], linestyle=":", color="0.4")
                axis.set_title(title, fontsize=10)
                axis.grid(alpha=.2)
            figure.axes[-1].set_visible(False)
            pdf.savefig(figure)
