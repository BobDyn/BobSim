from __future__ import annotations

from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import importlib.util
import multiprocessing
import os
from pathlib import Path
import sys
import threading
import time
from typing import Literal
import webbrowser


APP_TITLE = "BobSim"
HOST = "127.0.0.1"
PYTHON_STDIO_ENCODING = "utf-8:replace"
bobsim_app = None


def _configure_stdio() -> None:
    os.environ["PYTHONUTF8"] = "1"
    os.environ["PYTHONIOENCODING"] = PYTHON_STDIO_ENCODING
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            try:
                reconfigure(errors="replace")
            except (OSError, ValueError):
                pass


def _bobsim_app():
    global bobsim_app
    if bobsim_app is None:
        from app.server import app as imported_app

        bobsim_app = imported_app
    return bobsim_app


def _normalize_module_args(argv: list[str]) -> list[str]:
    if "--run-module" in argv[1:]:
        return argv
    if len(argv) >= 3 and argv[1] == "-m":
        return [argv[0], "--run-module", argv[2], *argv[3:]]
    return argv


@contextmanager
def _running_server():
    # Finish imports and runtime seeding before the native window can navigate.
    with ThreadingHTTPServer((HOST, 0), _bobsim_app().BobSimHandler) as server:
        url = f"http://{HOST}:{server.server_port}"
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            yield url, server_thread
        finally:
            server.shutdown()
            server_thread.join()


def _has_module(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


def _has_qt_webengine() -> bool:
    return _has_module("PyQt6.QtWebEngineCore") and _has_module("PyQt6.QtWebEngineWidgets")


def _can_start_embedded_window() -> bool:
    if sys.platform.startswith("linux"):
        return _has_module("gi") or _has_qt_webengine()
    return True


def _preferred_webview_gui() -> Literal["qt"] | None:
    if sys.platform.startswith("linux") and _has_qt_webengine():
        return "qt"
    return None


def _path_list_value(value: str) -> list[str]:
    return [part for part in value.split(os.pathsep) if part.strip()]


def _path_is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _strip_env_paths_under(value: str, root: Path) -> str:
    parts = [part for part in _path_list_value(value) if not _path_is_within(Path(part), root)]
    return os.pathsep.join(parts)


def _sanitize_frozen_external_env(env: dict[str, str]) -> None:
    bundle_root_raw = str(getattr(sys, "_MEIPASS", "") or "").strip()
    if not bundle_root_raw:
        return
    bundle_root = Path(bundle_root_raw)

    for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        original = env.get(f"{key}_ORIG")
        if original is not None:
            restored = _strip_env_paths_under(original, bundle_root)
            if restored:
                env[key] = restored
            else:
                env.pop(key, None)
            continue
        if env.get(key):
            cleaned = _strip_env_paths_under(env[key], bundle_root)
            if cleaned:
                env[key] = cleaned
            else:
                env.pop(key, None)

    if env.get("PATH"):
        cleaned_path = _strip_env_paths_under(env["PATH"], bundle_root)
        if cleaned_path:
            env["PATH"] = cleaned_path
        else:
            env.pop("PATH", None)


@contextmanager
def _sanitized_frozen_external_environment():
    original_env = os.environ.copy()
    sanitized_env = original_env.copy()
    _sanitize_frozen_external_env(sanitized_env)
    try:
        os.environ.clear()
        os.environ.update(sanitized_env)
        yield
    finally:
        os.environ.clear()
        os.environ.update(original_env)


def _open_external_browser(url: str) -> None:
    with _sanitized_frozen_external_environment():
        webbrowser.open(url)


def _start_embedded_webview(webview_module, preferred_gui: Literal["qt"] | None) -> None:
    # QtWebEngine starts system helper processes for PDFs. Keep PyInstaller libraries out of them.
    with _sanitized_frozen_external_environment():
        if preferred_gui:
            webview_module.start(gui=preferred_gui)
        else:
            webview_module.start()


def _open_browser_and_wait(url: str, server_thread: threading.Thread) -> None:
    print(f"Opening BobSim in your browser: {url}", flush=True)
    _open_external_browser(url)
    try:
        while server_thread.is_alive():
            time.sleep(3600)
    except KeyboardInterrupt:
        return


def _run_worker(script: Path) -> None:
    """Resolve solver subprocesses against the packaged, read-only worker set."""
    import runpy
    from bobsim.vehicle.vehicle_io import repo_root

    bundle = Path(getattr(sys, "_MEIPASS")).resolve()
    # Worker locations follow the bundled library, including the pre-split pin.
    lite = "external/BobLib/Tools/lite"
    native = "external/BobLib/Tools/native"
    older = "external/BobLib/Tests"
    allowed = {
        "bobsim/interfaces/equations": {"section_worker", "ray_retry", "verify_fmu"},
        "external/BobLib/Tools": {"build_lite", "export_dae_system"},
        older: {"benchmark_native_ggv_batches"},
    }
    yaw_dir = native if (bundle / native / "native_ymd.py").is_file() else older
    allowed.setdefault(yaw_dir, set()).add("native_ymd")
    lite_dir = lite if (bundle / lite / "build_lite_dae_trial.py").is_file() else older
    allowed.setdefault(lite_dir, set()).update({
        "build_lite_dae_trial", "optimize_lite_dae_trial",
        "add_lite_electrical_slice", "build_lite_corner_context_trial", "add_lite_mechanical_slice",
        "add_lite_driveline_projection", "add_lite_chassis_projection", "build_lite_direct_rhs",
        "build_lite_electrical_bracket", "build_lite_direct_bridge_optimized", "build_lite_direct_driveline3",
    })
    script = script.resolve()
    if script.name == "export_dae_system.py" and script.parent.name == "Tools":
        # The reference assembly uses a source snapshot with its own package root.
        original = bundle / "external/BobLib/Tools" / script.name
        if original.read_bytes() == script.read_bytes():
            sys.argv = [str(script), *sys.argv[2:]]
            runpy.run_path(str(script), run_name="__main__")
            return
    for folder, names in allowed.items():
        if (script.stem in names and script.suffix == ".py"
                and script.parent in {bundle / folder, repo_root() / folder}):
            source = bundle / folder / script.name
            sys.argv = [str(source), *sys.argv[2:]]
            # The packaged model imports native.dae_system from Tools.
            sys.path[:0] = [str(source.parent), str(bundle / "external/BobLib/Tools")]
            runpy.run_path(str(source), run_name="__main__")
            return
    raise SystemExit("Unknown compiled study worker")


def main() -> None:
    _configure_stdio()
    multiprocessing.freeze_support()

    if getattr(sys, "frozen", False) and len(sys.argv) > 1 and sys.argv[1].endswith(".py"):
        _run_worker(Path(sys.argv[1]))
        return
    sys.argv = _normalize_module_args(sys.argv)
    if "--run-module" in sys.argv[1:]:
        _bobsim_app().main()
        return

    with _running_server() as (url, server_thread):
        os.environ.setdefault("QT_API", "pyqt6")

        if not _can_start_embedded_window():
            _open_browser_and_wait(url, server_thread)
            return

        try:
            import webview
        except Exception as exc:
            print(f"Embedded BobSim window unavailable: {exc}", flush=True)
            _open_browser_and_wait(url, server_thread)
            return

        try:
            webview.create_window(APP_TITLE, url, width=1440, height=960, min_size=(1100, 700))
            _start_embedded_webview(webview, _preferred_webview_gui())
        except Exception as exc:
            print(f"Embedded BobSim window failed to start: {exc}", flush=True)
            _open_browser_and_wait(url, server_thread)


if __name__ == "__main__":
    main()
