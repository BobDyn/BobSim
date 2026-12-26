"""120 Hz driver adapter for trusted local LiteDirect exports on Linux."""

import ctypes as ct
import importlib
from pathlib import Path
import sys

import numpy as np

from bobsim.build.lite_build import check_export
from bobsim.vehicle.vehicle_io import repo_root


def _driver_binding():
    """Use the pinned BobLib driver interface, including pre-extraction pins."""
    boblib = repo_root() / "external/BobLib"
    if (boblib / "Tools/lite/bobdil.py").is_file():
        source = boblib / "Tools/lite"
        binding = importlib.import_module("external.BobLib.Tools.lite.bobdil")
    else:
        source = boblib / "Tests"
        sys.path.insert(0, str(source))
        try:
            binding = importlib.import_module("check_lite_bobdil_fmu")
        finally:
            sys.path.pop(0)
    if Path(binding.__file__ or "").resolve().parent != source.resolve():
        raise ImportError("Driver binding came from outside the pinned BobLib checkout")
    return binding


class Car:
    """A single FMU instance using the same command ordering and slopes as BobDIL."""

    def __init__(self, directory: Path, plugin: Path, initial: float):
        from fmpy import read_model_description
        from zipfile import ZipFile
        from tempfile import TemporaryDirectory

        archive = check_export(directory)
        binding = _driver_binding()
        self.names = binding.OUTPUTS
        self.lib = binding.host(plugin)
        self.lib.bd_set_input_slopes.argtypes = self.lib.bd_set_real.argtypes
        model = read_model_description(str(archive))
        ref = {x.name: x.valueReference for x in model.modelVariables}

        def vr(keys):
            return np.array([ref[n] for n in keys], np.uint32)

        self.inputs = vr(binding.COMMANDS)
        self.outputs = vr(self.names)
        self.temp = TemporaryDirectory()
        path = Path(self.temp.name)
        err = ct.create_string_buffer(2048)
        with ZipFile(archive) as package:
            package.extractall(path)
        self.handle = self.lib.bd_open(
            bytes(path / "binaries/linux64/LiteDirect.so"),
            model.guid.encode(),
            ((path / "resources").as_uri() + "/").encode(),
            err,
            len(err),
        )
        try:
            if not self.handle:
                raise RuntimeError(err.value)
            self.check(self.lib.bd_set_real(self.handle, vr(["initialVel"]), np.array([initial], float), 1))
            self.last = np.zeros(3)
            self.check(self.lib.bd_set_real(self.handle, self.inputs, self.last, 3))
            self.check(self.lib.bd_initialize(self.handle, 0.0, 1e-6))
            self.raw = self.read()
            self.reference = np.zeros(3)
            refs = vr([f"chassis.chassisReferencePosition[{j}]" for j in (1, 2, 3)])
            self.check(self.lib.bd_get_real(self.handle, refs, self.reference, 3))
        except BaseException:
            self.close()
            raise

    def check(self, status):
        if status:
            raise RuntimeError(self.lib.bd_error(self.handle))

    def read(self):
        raw = np.empty(len(self.outputs))
        self.check(self.lib.bd_get_real(self.handle, self.outputs, raw, len(raw)))
        if not np.isfinite(raw).all():
            raise RuntimeError("Non-finite vehicle response")
        return raw

    def step(self, q):
        self.check(self.lib.bd_set_real(self.handle, self.inputs, self.last, 3))
        self.check(self.lib.bd_set_input_slopes(self.handle, self.inputs, (q - self.last) * 120, 3))
        self.check(self.lib.bd_step(self.handle, 1 / 120))
        self.last = q
        self.raw = self.read()
        return self.raw

    def close(self):
        if self.handle:
            self.lib.bd_close(self.handle)
            self.handle = None
        self.temp.cleanup()
