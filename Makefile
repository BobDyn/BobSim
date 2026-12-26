PYTHON ?= python
RUFF_CACHE_DIR ?= /tmp/bobsim-ruff-cache
MYPY_CACHE_DIR ?= /tmp/bobsim-mypy-cache

QUALITY_DIRS := bobsim app tests
TYPECHECK_DIRS := bobsim app tests
BOBLIB_PATH := external/BobLib
BOBLIB_PACKAGE_PATH := $(BOBLIB_PATH)/BobLib
VEHICLE_SIM_CLASS := BobLib.Experiments.Standards.VehicleSim
FOUR_POST_SIM_CLASS := BobLib.Experiments.Standards.FourPostSim

VEHICLE_SIM_MODEL := $(BOBLIB_PACKAGE_PATH)/Experiments/Standards/VehicleSim.mo
FOUR_POST_SIM_MODEL := $(BOBLIB_PACKAGE_PATH)/Experiments/Standards/FourPostSim.mo

# Bring your own car and output folder. BOBSIM_VEHICLE replaces vehicle.yml for
# every workflow, and its records go into a staged BobLib copy instead of the
# submodule. BOBSIM_OUT takes everything bobsim/analyses/mbd/ would hold (builds,
# results, reports), and the lap, envelope, vehicle review and optimization
# results under their repo-relative paths. Both unset is the in-repo behaviour.
# The clean-* targets clean only this checkout. Under Docker, name paths inside
# this checkout, since only it is mounted.
BOBSIM_VEHICLE ?=
BOBSIM_OUT ?=
export BOBSIM_VEHICLE BOBSIM_OUT
GENERATED_ROOT := $(if $(BOBSIM_OUT),$(BOBSIM_OUT),bobsim/analyses/mbd)
BUILD_ROOT := $(GENERATED_ROOT)/BuildBobLib
STAGED_BOBLIB := $(BUILD_ROOT)/BobLib
STAGED_BOBLIB_STAMP := $(STAGED_BOBLIB).stamp
VEHICLE_SIM_EXE := $(BUILD_ROOT)/VehicleSim/$(VEHICLE_SIM_CLASS)
FOUR_POST_SIM_EXE := $(BUILD_ROOT)/FourPostSim/$(FOUR_POST_SIM_CLASS)

BUILD_VEHICLE_MOS := bobsim/analyses/response/mbd/build_vehicle_sim.mos
BUILD_FOUR_POST_MOS := bobsim/analyses/response/mbd/build_four_post_sim.mos

SEARCH_TOP ?= 1
TARGETS ?=
KNOBS ?=
STUDY ?=
LITE_BASE ?= $(if $(BOBSIM_OUT),$(BOBSIM_OUT)/driving,Build/driving)
LITE_TARGETS := envelope-ggv envelope-ymd envelope-all lap-eval lap-eval-qss lap-eval-transient
LITE_LOW_SPEED ?= 1
LAP_SCENARIO ?= qss
ifneq ($(filter $(LITE_TARGETS),$(MAKECMDGOALS)),)
FMU ?= setup
export FMU
ifeq ($(strip $(FMU)),)
$(error FMU= requested a retired workflow. Use FMU=setup or an explicit LiteDirect archive)
endif
ifneq ($(strip $(LAP_DOF) $(LAP_CONFIG) $(REDUCED_DOF)),)
$(error Legacy settings require legacy-python-2026.12.20. Use TRACK and NATIVE_WIDTH for QSS)
endif
endif
DRIVER_YEAR ?= 2019

# DOE overrides. Empty means use configs/vehicle_architecture.yaml.
# DOE_SCOPE is setup or architecture. Empty means all.
DOE_METHOD ?=
DOE_SAMPLES ?=
DOE_INTERVALS ?=
DOE_SCOPE ?=
DOE_ENV := \
	$(if $(DOE_METHOD),BOBSIM_DOE_METHOD=$(DOE_METHOD),) \
	$(if $(DOE_SAMPLES),BOBSIM_DOE_SAMPLES=$(DOE_SAMPLES),) \
	$(if $(DOE_INTERVALS),BOBSIM_DOE_INTERVALS=$(DOE_INTERVALS),) \
	$(if $(DOE_SCOPE),BOBSIM_DOE_SCOPE=$(DOE_SCOPE),)

FOUR_POST_METRICS := $(GENERATED_ROOT)/generated_results/four_post_eval_report_metrics.csv

# BobVis targets write scenes into $(VISUAL_RESULTS). The app's Replay tab draws them.
VISUAL_DIR := bobsim/visualization
VISUAL_RESULTS := $(VISUAL_DIR)/results
VISUAL_DEMO_CONFIG := $(VISUAL_RESULTS)/demo_step_steer.yml
VISUAL_DEMO_DATA := $(VISUAL_RESULTS)/demo_step_steer.npz
# Evaluation for visual-capture: four_post, transient, ramp_steer or steady_state.
VISUAL_EVAL ?= four_post
VISUAL_MANEUVER ?= transient
VISUAL_CAPTURE := $(VISUAL_RESULTS)/$(VISUAL_EVAL)
VISUAL_EVAL_MODULE_four_post := four_post.four_post_eval_sim
VISUAL_EVAL_MODULE_transient := response.mbd.transient.transient_eval_sim
VISUAL_EVAL_MODULE_ramp_steer := response.mbd.ramp_steer.ramp_steer_eval_sim
VISUAL_EVAL_MODULE_steady_state := response.mbd.steady_state.steady_state_eval_sim
VISUAL_EVAL_BUILD := $(if $(filter four_post,$(VISUAL_EVAL)),standard-build-four-post,standard-build)

DEPLOY_MODE ?= onefile
DEPLOY_INSTALL_DEPS ?= 1
DEPLOY_SKIP_CONFLICT_CHECK ?= 0
DEPLOY_VERSION ?=
DEPLOY_UPLOAD_RELEASE ?= 0
DEPLOY_TOOL := app/desktop/deploy.py
DEPLOY_ASSET_DIR := app/desktop/assets
DEPLOY_BUILD_DIR := app/desktop/build
DEPLOY_DIST_DIR := app/desktop/dist
DEPLOY_OUTPUT_DIR := $(DEPLOY_DIST_DIR)/BobSim/$(DEPLOY_MODE)
DEPLOY_INSTALL_DEPS_ARG := $(if $(filter 1 true yes,$(DEPLOY_INSTALL_DEPS)),--install-deps,)
DEPLOY_SKIP_CONFLICT_CHECK_ARG := $(if $(filter 1 true yes,$(DEPLOY_SKIP_CONFLICT_CHECK)),--skip-conflict-check,)
DEPLOY_VERSION_ARG := $(if $(DEPLOY_VERSION),--version $(DEPLOY_VERSION),)
DEPLOY_UPLOAD_RELEASE_ARG := $(if $(filter 1 true yes,$(DEPLOY_UPLOAD_RELEASE)),--upload-release,)

# cmd.exe cannot parse this POSIX test. A Windows host is never in the container.
ifeq ($(OS),Windows_NT)
IN_CONTAINER :=
else
IN_CONTAINER := $(shell if [ -f /.dockerenv ]; then printf 1; fi)
endif

ifeq ($(IN_CONTAINER),1)
RUN :=
DOCKER_BUILD_CMD := @echo "Already inside the BobSim container."
DOCKER_REBUILD_CMD := @echo "Already inside the BobSim container."
SHELL_BOBSIM_CMD := bash
SHELL_STANDARD_CMD := cd bobsim/analyses/response/mbd && bash
SHELL_ENVELOPE_CMD := cd bobsim/analyses/envelope && bash
SHELL_OPT_CMD := cd bobsim/optimization && bash
else
# cmd.exe cannot parse the POSIX probe, so Windows uses `docker compose` directly.
ifeq ($(OS),Windows_NT)
COMPOSE ?= docker compose
else
COMPOSE ?= $(shell if docker compose version >/dev/null 2>&1; then printf "docker compose"; elif command -v docker-compose >/dev/null 2>&1; then printf "docker-compose"; else printf "docker compose"; fi)
endif
COMPOSE_FILE ?= app/desktop/docker/compose.yml
# Defer the Compose probe until a Docker target needs it. Host studies use RUN=.
COMPOSE_RUN = $(COMPOSE) -f $(COMPOSE_FILE) -p bobsim
RUN = $(COMPOSE_RUN) run --rm -T $(if $(BOBSIM_VEHICLE),-e BOBSIM_VEHICLE=$(BOBSIM_VEHICLE) )$(if $(BOBSIM_OUT),-e BOBSIM_OUT=$(BOBSIM_OUT) )bobsim
DOCKER_BUILD_CMD = $(COMPOSE_RUN) build
DOCKER_REBUILD_CMD = $(COMPOSE_RUN) build --no-cache
SHELL_BOBSIM_CMD = $(COMPOSE_RUN) run --rm bobsim bash
SHELL_STANDARD_CMD = $(COMPOSE_RUN) run --rm standard bash
SHELL_ENVELOPE_CMD = $(COMPOSE_RUN) run --rm envelope bash
SHELL_OPT_CMD = $(COMPOSE_RUN) run --rm opt bash
endif

# The app needs a network to publish its port, so it uses the app service, not
# bobsim. Recursive so that `make app RUN=` also runs the app on the host.
APP_PORT ?= 8765
APP_RUN = $(if $(RUN),$(COMPOSE_RUN) run --rm -p 127.0.0.1:$(APP_PORT):8765 app,)

WORKSPACE ?= $(if $(RUN),/workspace,$(CURDIR))
# A path as the build container sees it: absolute paths as given, others under WORKSPACE.
in_workspace = $(if $(filter /%,$(1)),$(1),$(WORKSPACE)/$(1))

.DEFAULT_GOAL := help

.PHONY: help init docker-build docker-rebuild \
	visual-demo visual-capture visual-rig visual-maneuver \
	app deploy deploy-deps deploy-assets deploy-package deploy-release deploy-linux \
	lint typecheck test regression-invariants regression-baseline ci \
	shell shell-bobsim shell-standard shell-envelope shell-opt \
	sync-vehicle sync-vehicle-write standard-build standard-build-four-post standard-regression-four-post \
	standard-eval-ramp-steer standard-eval-steady-state standard-eval-transient standard-eval-four-post standard-eval-all reduced-eval reduced-fidelity-suite reduced-suspension-correlation reduced-kinematics-benchmark \
	lap-eval lap-eval-qss lap-eval-transient lap-eval-all-dof \
	lap-validation-visuals \
	envelope-ggv envelope-ymd envelope-all native-ggv native-ymd native-lap \
	opt-standard opt-standard-setup opt-standard-architecture \
	opt-envelope opt-refined opt-search opt-solve opt-trade opt-doe-smoke \
	clean

ifeq ($(OS),Windows_NT)
help:
	@$(PYTHON) bobsim/build/print_make_help.py
else
help:
	@printf '%s\n' \
	  'Vehicle models: BobLib Full MBD and Lite.' \
	  'Full MBD supplies native response studies. Lite supplies operating points and driver-controlled laps.' \
		'BobSim targets:' \
		'' \
		'  binaries-plan             List native and DAE build configurations' \
		'  binaries-build            Build the local vehicle catalog' \
		'  binaries-publish-plan     Preview a catalog upload' \
		'  knc-catalog               Build/reuse and package all 30 axle KnC variants (KNC_JOBS=2)' \
		'  knc-catalog-plan          List KnC variants without compiling' \
		'  init                      Initialize submodules' \
		'  docker-build              Build the Docker development image' \
		'  docker-rebuild            Rebuild the Docker image from scratch' \
		'  app                       Open the BobSim browser app in Docker' 		'      APP_PORT=8765 sets the host port, RUN= runs it on the host' \
		'' \
		'  BobVis - scenes for the Replay tab. Write one, then open the app.' \
		'  visual-maneuver           Simulate a VehicleSim manoeuvre and write its scene' \
		'  visual-rig                Simulate the four-post rig and write its scene' \
		'  visual-demo               Synthetic scene, no simulation needed' \
		'  visual-capture            Simulate VISUAL_EVAL and write its scene' \
		'' \
		'  Visual variables:' \
		'    VISUAL_MANEUVER=<name>               transient (default), ramp_steer, steady_state' \
		'    VISUAL_EVAL=<name>                   four_post (default) or a manoeuvre' \
		'    example: make visual-rig && make app' \
		'' \
		'  deploy                    Build the BobSim desktop executable/app bundle' \
		'  deploy-deps               Install deploy packaging dependencies' \
		'  deploy-assets             Generate BobSim icon assets' \
		'  deploy-package            Package the current deploy artifact for release' \
		'  deploy-release            Clean, build, and package a release artifact' \
		'  deploy-linux              Build and package the Linux release in Docker' \
		'' \
		'  Deploy variables:' \
		'    DEPLOY_MODE=onefile|onedir           Default: onefile' \
		'    DEPLOY_INSTALL_DEPS=1|0              Default: 1' \
		'    DEPLOY_SKIP_CONFLICT_CHECK=1|0       Default: 0' \
		'    DEPLOY_VERSION=<version>             Optional release package version' \
		'    DEPLOY_UPLOAD_RELEASE=1|0            Upload package with GitHub CLI' \
		'    output: app/desktop/dist/BobSim/$(DEPLOY_MODE)' \
		'' \
		'  shell                     Open the main BobSim shell' \
		'  shell-standard            Open a StandardSim shell' \
		'  shell-envelope            Open an EnvelopeSim shell' \
		'  shell-opt                 Open an OptSim shell' \
		'' \
		'  example                   Package the practice EV and linked Michigan desktop studies' \
		'  build-lite-setup          Package vehicle.yml using the trusted LITE_BASE driver build' \
		'  build-lite                Build a BobDIL driver FMU on the Linux host (LITE_CONFIG, LITE_LOW_SPEED=1)' \
		'  sync-vehicle              Report whether the BobLib records match vehicle.yml' \
		'  sync-vehicle-write        Regenerate those records from vehicle.yml' \
		'' \
		'  standard-build            Build BobLib VehicleSim' \
		'  standard-build-four-post  Build BobLib FourPostSim' \
		'  shark-overlay             Overlay the imported car against Orion on the kinematic' \
		'                            curves. [SHARK=file.shk] to import first.' \
		'                            ARGS=--four-post adds the experimental force sim;' \
		'                            --actuation imported uses the variant actuation instead' \
		'                            of holding the baseline constant; --tol-deg/--tol-mm set' \
		'                            the engineering tolerances used for ranking.' \
		'' \
		'  standard-eval-ramp-steer   Run RampSteerEval' \
		'  standard-eval-steady-state Run SteadyStateEval' \
		'  standard-eval-transient    Run TransientEval' \
		'  standard-eval-four-post    Run FourPostEval' \
		'  standard-eval-all          Run all standard evaluations' \
		'    BOBSIM_VEHICLE=<car.yml> BOBSIM_OUT=<dir>  run your own car, results in <dir>' \
		'  lap-eval                   Run Lite QSS (LAP_SCENARIO=qss|transient|both)' \
		'  lap-eval-qss               Run QSS racing-line and speed optimization only' \
		'  lap-eval-transient         Run the repeat-checked Michigan driver with Lite (DRIVER_YEAR=2019|2022)' \
		'' \
		'  native-ggv                BobLib boundary map, four directions for a quick preview' \
		'    AY_MAX=14.4 AY_POINTS=321 for fixed lateral sections in m/s^2 at selected speeds' \
		'  native-ymd                BobLib restrained-yaw grid' \
		'  native-lap                QSS lap from the native GGV map' \
		'    DAE=reference or a compiled package, SPEEDS="6 10 13 14 30 35", DIRECTIONS=4, WORKERS=6' \
		'  envelope-ggv              Generate GGV (FMU selects the compiled vehicle)' \
		'  envelope-ymd              Generate the YMD envelope' \
		'  envelope-all              Generate all envelope outputs' \
		'' \
		'  opt-doe-smoke             Check DOE plumbing without OpenModelica' \
		'  opt-standard              Run StandardSens pre-screen sensitivities' \
		'  opt-standard-setup        Pre-screen over setup parameters only' \
		'  opt-standard-architecture Pre-screen over architecture parameters only' \
		'  opt-envelope              Run EnvelopeSens sensitivities' \
		'  opt-refined               Run StandardSens refined response surfaces' \
		'  opt-search                Reverse lookup: target metrics -> vehicle parameters' \
		'  opt-solve                 Solve for the setup that hits target metrics, then simulate it' \
		'  opt-trade                 Compare named vehicles across the standard sims' \
		'' \
		'  Search variables:' \
		'    METRICS="NAME=VALUE ..."             Required target metrics' \
		'    SEARCH_TOP=<n>                       Nearest variants to return. Default: 1' \
		'    TARGETS="NAME=VALUE ..."             opt-solve targets. Default: configs/solve_config.yaml' \
		'    KNOBS="path ..."                     opt-solve knobs. Default: configs/solve_config.yaml' \
		'    STUDY=<path>                         opt-trade study. Default: configs/trade_study.yaml' \
		'' \
		'  DOE sweep variables (default: configs/vehicle_architecture.yaml):' \
		'    DOE_METHOD=lhs|interval_splice       Sampling method' \
		'    DOE_SAMPLES=<n>                      LHS samples (plus baseline)' \
		'    DOE_INTERVALS=<n>                    interval_splice intervals' \
		'    DOE_SCOPE=all|setup|architecture     Swept parameter scope. Default: all' \
		'    example: make opt-standard DOE_METHOD=lhs DOE_SAMPLES=3' \
		'' \
		'  regression-invariants     Check current regression artifacts for physical consistency' \
		'  regression-baseline       Run full default StandardSim baseline simulations' \
		'  standard-regression-four-post  Alias for regression-baseline' \
		'' \
		'  ci                        Run lint, typecheck, and tests' \
		'  clean                     Remove everything BobSim generates. Keeps .venv, editor settings and app data'
endif

init:
	git submodule update --init --recursive

docker-build:
	$(DOCKER_BUILD_CMD)

docker-rebuild:
	$(DOCKER_REBUILD_CMD)

app: frontend-build
	$(if $(APP_RUN),@echo BobSim app in Docker. Open http://127.0.0.1:$(APP_PORT),)
	$(APP_RUN) $(PYTHON) -m app.server.app $(if $(APP_RUN),--host 0.0.0.0 --port 8765,--port $(APP_PORT))

KNC_JOBS ?= 2
.PHONY: knc-catalog knc-catalog-plan
knc-catalog:
	$(RUN) $(PYTHON) -m bobsim.build.knc_catalog --build --jobs $(KNC_JOBS)

knc-catalog-plan:
	$(RUN) $(PYTHON) -m bobsim.build.knc_catalog

# Normal evaluation CSVs have no geometry. This re-runs VISUAL_EVAL with the
# suspension frames and converts the result to a scene.
visual-capture: $(VISUAL_EVAL_BUILD)
	$(RUN) $(PYTHON) -m bobsim.visualization.capture config $(VISUAL_CAPTURE)_capture_config.yml --eval $(VISUAL_EVAL)
	$(RUN) $(PYTHON) -m bobsim.analyses.$(VISUAL_EVAL_MODULE_$(VISUAL_EVAL)) $(VISUAL_CAPTURE)_capture_config.yml
	$(RUN) $(PYTHON) -m bobsim.visualization.capture convert $(VISUAL_CAPTURE)_capture_config.yml \
		--npz $(VISUAL_CAPTURE)_visual.npz --template $(VISUAL_CAPTURE)_visual.yml
	@printf '%s\n' 'Scene written. Open it with: make app, then the Replay tab.'

# The four-post rig: suspension travel with the car held still.
visual-rig:
	$(MAKE) visual-capture VISUAL_EVAL=four_post

visual-maneuver:
	$(MAKE) visual-capture VISUAL_EVAL=$(VISUAL_MANEUVER)

# The demo scene is generated, never committed, so build it whenever it is
# missing. Both outputs come from one run of the generator.
$(VISUAL_DEMO_CONFIG) $(VISUAL_DEMO_DATA):
	$(RUN) $(PYTHON) -m bobsim.visualization.demo --out-dir $(VISUAL_RESULTS)

visual-demo: $(VISUAL_DEMO_CONFIG) $(VISUAL_DEMO_DATA)
	@printf '%s\n' 'Synthetic scene written. Open it with: make app, then the Replay tab.'

deploy: frontend-build
	$(PYTHON) $(DEPLOY_TOOL) --clean
	$(PYTHON) $(DEPLOY_TOOL) --preflight-only $(DEPLOY_SKIP_CONFLICT_CHECK_ARG)
	$(PYTHON) $(DEPLOY_TOOL) --mode $(DEPLOY_MODE) $(DEPLOY_INSTALL_DEPS_ARG) $(DEPLOY_SKIP_CONFLICT_CHECK_ARG)
	@printf '%s\n' 'Deploy output: $(DEPLOY_OUTPUT_DIR)'

deploy-deps:
	$(PYTHON) $(DEPLOY_TOOL) --deps-only

deploy-assets:
	$(PYTHON) $(DEPLOY_TOOL) --assets-only $(DEPLOY_INSTALL_DEPS_ARG)

deploy-package:
	$(PYTHON) $(DEPLOY_TOOL) --package-release --mode $(DEPLOY_MODE) $(DEPLOY_VERSION_ARG) $(DEPLOY_UPLOAD_RELEASE_ARG)

deploy-release:
	$(PYTHON) $(DEPLOY_TOOL) --release --mode $(DEPLOY_MODE) $(DEPLOY_INSTALL_DEPS_ARG) $(DEPLOY_SKIP_CONFLICT_CHECK_ARG) $(DEPLOY_VERSION_ARG) $(DEPLOY_UPLOAD_RELEASE_ARG)

# PyInstaller only builds for the OS it runs on. The Linux build runs in its
# own Ubuntu 22.04 image (app/desktop/docker/linux.Dockerfile), so the host
# needs only Docker. Windows and macOS builds run natively with uv.
DEPLOY_LINUX_IMAGE ?= bobdyn/bobsim-deploy-linux:latest
DEPLOY_LINUX_DOCKER = docker run --rm $(if $(filter Windows_NT,$(OS)),,--user $(shell id -u):$(shell id -g)) \
	-v "$(CURDIR):/workspace" -w /workspace -e HOME=/tmp $(DEPLOY_LINUX_IMAGE)

deploy-linux: frontend-build
	docker build -f app/desktop/docker/linux.Dockerfile -t $(DEPLOY_LINUX_IMAGE) .
	$(DEPLOY_LINUX_DOCKER) python $(DEPLOY_TOOL) --release --mode onefile $(DEPLOY_SKIP_CONFLICT_CHECK_ARG) $(DEPLOY_VERSION_ARG)
	@printf '%s\n' 'Release files: app/desktop/dist/releases'

lint:
	$(RUN) env RUFF_CACHE_DIR=$(RUFF_CACHE_DIR) $(PYTHON) -m ruff check $(QUALITY_DIRS) --exclude $(BOBLIB_PATH)

typecheck:
	$(RUN) $(PYTHON) -m mypy $(TYPECHECK_DIRS) \
		--ignore-missing-imports \
		--no-strict-optional \
		--cache-dir $(MYPY_CACHE_DIR) \
		--exclude '(^|/)(Build|$(BOBLIB_PATH)|app/desktop/(build|dist))/'

# The desktop startup test loads the built UI. CI may have already built it
# in the pinned Node container before switching to host Python.
ifneq ($(words $(wildcard app/ui/static/dist/study.js app/ui/static/dist/study.css)),2)
test: frontend-build
endif
test:
	$(RUN) $(PYTHON) -m pytest -n auto tests

regression-invariants:
	$(RUN) $(PYTHON) -m pytest tests/test_simulation_regression.py

regression-baseline:
	$(RUN) env BOBSIM_BASELINE_REGRESSION=1 $(PYTHON) -m pytest tests/test_simulation_regression.py

ci: lint typecheck test

shell: shell-bobsim

shell-bobsim:
	$(SHELL_BOBSIM_CMD)

shell-standard:
	$(SHELL_STANDARD_CMD)

shell-envelope:
	$(SHELL_ENVELOPE_CMD)

shell-opt:
	$(SHELL_OPT_CMD)

# Reporting, not writing, is the default. The Modelica entry points read the
# checked-in BobLib records, so regenerating them is a deliberate act; what was
# missing was any way to find out whether they still match vehicle.yml.
# Host-side like app and deploy-*: pure Python, no omc.
sync-vehicle:
	$(PYTHON) -m bobsim.build.modelica_generator

sync-vehicle-write:
	$(PYTHON) -m bobsim.build.modelica_generator --write

# bobsim/build/model_cache.py keys each build on every BobLib file, the build script,
# the C flags, omc and its C compiler, so a BobLib change anywhere rebuilds and a
# source state built before (another branch, a fresh clone) is restored from
# .cache/bobsim/models instead of recompiled. It runs in the container so its
# host-tuned flags match the container's architecture. FORCE because the key,
# not file mtimes, decides. BOBSIM_CFLAGS_PROFILE=portable drops -march=native
# so the build can be shared between machines.
BOBSIM_CFLAGS_PROFILE ?= native

# An outside vehicle builds against a staged BobLib copy. The stager runs every
# time but only touches the stamp when a staged file changed. The model cache
# then keys the build on the staged copy's content, so an unchanged car restores
# instead of recompiling.
ifneq ($(strip $(BOBSIM_VEHICLE)),)
MODEL_SOURCE := $(STAGED_BOBLIB)
MODEL_SOURCE_DEPS := $(STAGED_BOBLIB_STAMP)
.PHONY: stage-boblib
stage-boblib:
	$(RUN) $(PYTHON) -m bobsim.build.modelica_generator "$(BOBSIM_VEHICLE)" --stage "$(call in_workspace,$(STAGED_BOBLIB))"

$(STAGED_BOBLIB_STAMP): stage-boblib ;
else
MODEL_SOURCE := $(BOBLIB_PACKAGE_PATH)
MODEL_SOURCE_DEPS :=
endif
# The cache sets BOBSIM_NATIVE_CFLAGS for the container's architecture itself.
MODEL_CACHE_ENV := $(if $(BOBSIM_VEHICLE),BOBSIM_BOBLIB="$(call in_workspace,$(STAGED_BOBLIB))") $(if $(BOBSIM_OUT),BOBSIM_OUT="$(call in_workspace,$(BOBSIM_OUT))")
MODEL_CACHE = $(RUN) env BOBSIM_CFLAGS_PROFILE=$(BOBSIM_CFLAGS_PROFILE) $(MODEL_CACHE_ENV) $(PYTHON) -m bobsim.build.model_cache build --source "$(call in_workspace,$(MODEL_SOURCE))"

$(VEHICLE_SIM_EXE): $(MODEL_SOURCE_DEPS) FORCE
	$(MODEL_CACHE) --mos "$(call in_workspace,$(BUILD_VEHICLE_MOS))" --exe "$(call in_workspace,$(VEHICLE_SIM_EXE))"

$(FOUR_POST_SIM_EXE): $(MODEL_SOURCE_DEPS) FORCE
	$(MODEL_CACHE) --mos "$(call in_workspace,$(BUILD_FOUR_POST_MOS))" --exe "$(call in_workspace,$(FOUR_POST_SIM_EXE))"

.PHONY: FORCE
FORCE:

# SHARK is optional. Without it, the already-imported variant is overlaid.
# Runs in the container because ARGS=--four-post needs the container-built simulator.
SHARK_ARG := $(if $(SHARK),--shark $(SHARK),)
shark-overlay:
	$(RUN) $(PYTHON) -m bobsim.analyses.four_post.shark_overlay_report $(SHARK_ARG) $(ARGS)

standard-build: $(VEHICLE_SIM_EXE)

standard-build-four-post: $(FOUR_POST_SIM_EXE)

standard-eval-ramp-steer: standard-build
	$(RUN) $(PYTHON) -m bobsim.analyses.response.mbd.ramp_steer.ramp_steer_eval_sim

standard-eval-steady-state: standard-build
	$(RUN) $(PYTHON) -m bobsim.analyses.response.mbd.steady_state.steady_state_eval_sim

standard-eval-transient: standard-build
	$(RUN) $(PYTHON) -m bobsim.analyses.response.mbd.transient.transient_eval_sim

standard-eval-four-post: standard-build-four-post
	$(RUN) $(PYTHON) -m bobsim.analyses.four_post.four_post_eval_sim

standard-eval-all: standard-eval-ramp-steer standard-eval-steady-state standard-eval-transient standard-eval-four-post

reduced-eval reduced-fidelity-suite reduced-suspension-correlation reduced-kinematics-benchmark lap-eval-all-dof lap-validation-visuals:
	$(error $@ retired with DynPy. See legacy-python-2026.12.20 or use the BobLib study targets)

lap-eval:
	$(if $(filter-out qss transient both,$(LAP_SCENARIO)),$(error Use LAP_SCENARIO=qss, transient or both))
	$(if $(filter qss both,$(LAP_SCENARIO)),$(MAKE) lap-eval-qss LAP_SCENARIO=qss)
	$(if $(filter transient both,$(LAP_SCENARIO)),$(MAKE) lap-eval-transient LAP_SCENARIO=transient)

lap-eval-qss:
	$(if $(filter-out qss,$(LAP_SCENARIO)),$(error The compiled lap accepts LAP_SCENARIO=qss))
	$(if $(filter command,$(origin LAP_CONFIG)),$(error Use TRACK and NATIVE_WIDTH for a compiled lap))
	$(MAKE) native-lap

lap-eval-transient:
	$(if $(filter command,$(origin LAP_CONFIG) $(origin TRACK)),$(error Use DRIVER_YEAR for the Michigan cone course))
	$(RUN) $(PYTHON) -m bobsim.analyses.driver.compiled \
		$(if $(filter setup,$(FMU)),--base "$(LITE_BASE)",--archive "$(FMU)") \
		--out "$(LITE_CACHE)" --year "$(DRIVER_YEAR)"

standard-regression-four-post: regression-baseline

# A compiled archive carries its own calibration and matched reference.
DAE ?= reference
LITE_CACHE ?= $(if $(NATIVE_OUT),$(NATIVE_OUT),$(if $(BOBSIM_OUT),$(BOBSIM_OUT)/,)bobsim/analyses/envelope/Build/native)
ifeq ($(FMU),setup)
STUDY_ENGINE = app.server.lite_setup --base "$(LITE_BASE)" --cache "$(LITE_CACHE)" --study $(patsubst native-%,%,$@)
else
STUDY_ENGINE = bobsim.interfaces.equations $(patsubst native-%,%,$@) "$(if $(FMU),$(FMU),$(DAE))"
endif
LITE_LAP_SPEEDS := 6 10 13 14 15 30 35
SPEEDS ?= $(if $(filter native-ymd,$@),15,$(if $(and $(FMU),$(filter native-lap,$@)),$(LITE_LAP_SPEEDS),6 10 13 14 30 35))
DIRECTIONS ?= $(if $(and $(FMU),$(filter native-lap,$@)),8,4)
WORKERS ?= 6
NATIVE_WIDTH ?= $(if $(FMU),,$(if $(filter reference,$(DAE)),1.42,))
native-ggv native-ymd native-lap:
	$(if $(and $(FMU),$(filter command,$(origin DAE))),$(error Select either FMU or DAE))
	$(RUN) $(PYTHON) -m $(STUDY_ENGINE) $(if $(FMU_SOURCE),--fmu-source "$(FMU_SOURCE)") \
		--speeds $(SPEEDS) --workers $(WORKERS) --directions $(DIRECTIONS) $(if $(VALIDATION),--validation $(VALIDATION)) \
		$(if $(filter native-ggv,$@),$(if $(AY_MAX),--ay-max $(AY_MAX)) $(if $(AY_POINTS),--ay-points $(AY_POINTS))) $(if $(NATIVE_OUT),--out "$(NATIVE_OUT)") \
		$(if $(filter native-lap,$@),$(if $(NATIVE_WIDTH),--width $(NATIVE_WIDTH)) $(if $(TRACK),--track "$(TRACK)")) \
		$(if $(filter 1,$(ALLOW_INNER)),--allow-inner) $(if $(filter 1,$(REFRESH)),--refresh) $(if $(filter 1,$(WIDE_FRONT_FIT)),--wide-front-fit)

envelope-ggv: SPEEDS = 15
envelope-ggv: AY_MAX ?= $(if $(filter command,$(origin DIRECTIONS)),,14.4)
envelope-ggv: native-ggv
envelope-ymd: native-ymd

envelope-all: envelope-ggv envelope-ymd

# Variant generation needs FourPostEval motion ratios to hold ride height.
$(FOUR_POST_METRICS):
	$(MAKE) standard-eval-four-post

opt-doe-smoke:
	$(RUN) $(PYTHON) -m pytest tests/test_doe_pipeline.py -q

opt-standard: $(FOUR_POST_METRICS)
	$(RUN) env $(DOE_ENV) $(PYTHON) -m bobsim.optimization.response.pre_screen_sensitivities

# A scope change requires 'make clean'. These targets do not clean, to keep earlier results.
opt-standard-setup:
	$(MAKE) opt-standard DOE_SCOPE=setup

opt-standard-architecture:
	$(MAKE) opt-standard DOE_SCOPE=architecture

opt-envelope:
	$(RUN) $(PYTHON) -m bobsim.optimization.envelope.sensitivities

opt-refined:
	$(RUN) $(PYTHON) -m bobsim.optimization.response.refined_response_surfaces

opt-search:
	@if [ -z '$(METRICS)' ]; then \
		printf '%s\n' \
			'error: METRICS is required.' \
			'' \
			'  make opt-search METRICS="SteadyStateEval_understeer_gradient_deg_per_g=0.05"' \
			'  make opt-search METRICS="MetricA=1.0 MetricB=2.0" SEARCH_TOP=5' \
			'' \
			'Requires a populated results table; run make opt-standard first.'; \
		exit 1; \
	fi
	$(RUN) $(PYTHON) -m bobsim.optimization.response.pipeline.search --metrics $(METRICS) --top $(SEARCH_TOP)

# Solves for the setup directly and simulates the result.
opt-solve: $(FOUR_POST_METRICS)
	$(RUN) $(PYTHON) -m bobsim.optimization.response.solve_setup $(if $(TARGETS),--targets $(TARGETS),) $(if $(KNOBS),--knobs $(KNOBS),)

# Compiles each candidate once and runs every requested standard on it.
opt-trade: $(FOUR_POST_METRICS)
	$(RUN) $(PYTHON) -m bobsim.optimization.response.trade_study $(if $(STUDY),--study $(STUDY),)

# Every folder BobSim generates. tests/test_make_clean.py fails when .gitignore
# names a generated folder that is not here. Only the cache of app/user_data is
# here: the rest holds saved vehicles, presets, settings, workspaces and results.
GENERATED := \
	build dist .eggs .pytest_cache .mypy_cache .pyre .hypothesis .ruff_cache htmlcov .coverage \
	.cache temp results bobsim/visualization/results \
	bobsim/analyses/lap/results \
	bobsim/analyses/envelope/Build bobsim/analyses/envelope/results \
	bobsim/analyses/mbd/Build bobsim/analyses/mbd/BuildBobLib bobsim/analyses/mbd/generated_results bobsim/analyses/mbd/results \
	bobsim/optimization/Build bobsim/optimization/results bobsim/optimization/population \
	bobsim/optimization/population_refined bobsim/optimization/response/results bobsim/optimization/envelope/results \
	app/ui/node_modules app/ui/playwright-report app/ui/test-results app/ui/static/dist \
	$(DEPLOY_ASSET_DIR) $(DEPLOY_BUILD_DIR) $(DEPLOY_DIST_DIR) \
	app/user_data/cache

# Deletes every file in GENERATED but the tracked .gitkeep files, then the empty
# folders, then the Python caches outside external/ (BobLib has its own clean).
CLEAN_SCRIPT = for p in $(GENERATED); do \
		[ -d "$$p" ] || { rm -f "$$p"; continue; }; \
		find "$$p" ! -type d ! -name .gitkeep -delete && find "$$p" -depth -type d -empty -delete || exit 1; \
	done; \
	rm -f bobsim/visualization/*_visual.npz; \
	find . \( -name .git -o -name .venv -o -name venv -o -path ./external \) -prune -o \
		\( -name __pycache__ -o -name .ipynb_checkpoints -o -name "*.egg-info" \) -type d -prune -exec rm -rf {} +

# A Docker run on Linux leaves root-owned files the host cannot delete. Then
# clean runs again in the container, where it can.
clean:
	@bash -c '$(CLEAN_SCRIPT)' 2>/dev/null || $(RUN) bash -c '$(CLEAN_SCRIPT)'

.PHONY: build-lite build-lite-setup
build-lite-setup:
	$(PYTHON) -m app.server.lite_setup --base "$(LITE_BASE)" $(if $(LITE_OUTPUT_DIR),--output "$(LITE_OUTPUT_DIR)",--cache "$(LITE_CACHE)")

build-lite:
	$(PYTHON) -m bobsim.build.lite_build --output "$(or $(LITE_OUTPUT_DIR),$(LITE_BASE))" $(if $(LITE_CONFIG),--config "$(LITE_CONFIG)") $(if $(filter 1,$(LITE_LOW_SPEED)),--low-speed-relaxation,--no-low-speed-relaxation)

# Native catalog runs on the host: its compiler ABI and AWS credentials are used.
BINARY_JOBS ?= 2
BINARY_BUCKET ?= bobdyn-binaries-prod
BINARY_PROFILE ?= $(if $(AWS_PROFILE),$(AWS_PROFILE),default)
BINARY_PREFIX ?= native/v1
BINARY_OUTPUT ?= app/user_data/cache/binary_catalog
BINARY_FORMATS ?= native dae
BINARY_ARGS = --output "$(BINARY_OUTPUT)" --bucket "$(BINARY_BUCKET)" --prefix "$(BINARY_PREFIX)" --formats $(BINARY_FORMATS)
.PHONY: binaries-plan binaries-build binaries-publish binaries-publish-plan binaries-release
binaries-plan:
	$(PYTHON) -m bobsim.build.binary_catalog plan --formats $(BINARY_FORMATS)
binaries-build:
	$(PYTHON) -m bobsim.build.binary_catalog build $(BINARY_ARGS) --jobs $(BINARY_JOBS)
binaries-publish:
	AWS_PROFILE="$(BINARY_PROFILE)" $(PYTHON) -m bobsim.build.binary_catalog publish $(BINARY_ARGS)
binaries-publish-plan:
	$(PYTHON) -m bobsim.build.binary_catalog publish $(BINARY_ARGS) --dry-run
binaries-release: binaries-build
	$(MAKE) binaries-publish

# Node is a development/build dependency; packaged apps serve static assets.
#
# With Docker (RUN set, the default), frontend-build runs npm in a pinned Node
# container, so the host needs no Node. It builds from a copy of app/ui/, so
# a macOS or Windows host keeps its own native app/ui/node_modules. It runs as
# your user and writes only app/ui/static/dist and the npm cache in .cache/npm.
# frontend-test always uses the host's npm, because the Playwright browsers are
# installed there. To move the image, pull the tag and copy
# `docker image inspect --format '{{index .RepoDigests 0}}'`.
FRONTEND_NODE_IMAGE ?= node:22-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070

.PHONY: frontend-build frontend-test
app/ui/node_modules/.package-lock.json: app/ui/package.json app/ui/package-lock.json
	npm --prefix app/ui ci --ignore-scripts --no-audit --no-fund

# Keep host shell syntax out of the build, including on native Windows Make.
FRONTEND_DOCKER = docker run --rm $(if $(filter Windows_NT,$(OS)),,--user $(shell id -u):$(shell id -g)) \
	-v "$(CURDIR):/workspace" -e HOME=/tmp -e npm_config_cache=/workspace/.cache/npm -e npm_config_update_notifier=false
ifneq ($(RUN),)
frontend-build:
	$(FRONTEND_DOCKER) $(FRONTEND_NODE_IMAGE) sh /workspace/app/ui/build-container.sh
else
frontend-build: app/ui/node_modules/.package-lock.json
	npm --prefix app/ui run build
endif

frontend-test: app/ui/node_modules/.package-lock.json
	npm --prefix app/ui run build
	npm --prefix app/ui test -- --update-snapshots=none

.PHONY: example
EXAMPLE_OUTPUT ?= Build/distribution/BobSim-Linux-x86_64
example: frontend-build
	$(PYTHON) -c 'from app.desktop.deploy import build_pyinstaller; build_pyinstaller("onedir", False, False)'
	$(PYTHON) -m app.desktop.example "$(EXAMPLE_OUTPUT)" --prepare --desktop app/desktop/dist/BobSim/onedir/BobSim/BobSim
