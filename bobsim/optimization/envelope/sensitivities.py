"""Compare vehicle variants with the compiled BobLib GGV and YMD solvers."""

from bobsim.optimization.envelope._pipeline.plot_envelope_sensitivities import (
    DEFAULT_RAW_DIR,
    DEFAULT_OUTPUT,
    METRICS,
    make_pdf,
)
from bobsim.optimization.envelope._pipeline.sensitivity import (
    BUILD_DIR,
    ENVELOPE_CONFIG,
    RESULTS_DIR,
    run_envelope_sensitivities,
)


def run() -> None:
    """Publish the sweep only after all variants pass the operating-point checks."""
    results = run_envelope_sensitivities(ENVELOPE_CONFIG, DEFAULT_RAW_DIR)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    inputs = results.drop(columns=list(METRICS))
    inputs.to_csv(BUILD_DIR / "envelope_sensitivity_inputs.csv", index=False)
    results[["variant", *METRICS]].to_csv(DEFAULT_RAW_DIR / "envelope_sensitivity_metrics.csv", index=False)
    results.to_csv(RESULTS_DIR / "envelope_sensitivity_results.csv", index=False)
    make_pdf(results, DEFAULT_OUTPUT)
    print(f"Report: {DEFAULT_OUTPUT}")


if __name__ == "__main__":
    run()
