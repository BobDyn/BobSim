PYTHON ?= python
RUFF_CACHE_DIR ?= /tmp/bobsim-ruff-cache
MYPY_CACHE_DIR ?= /tmp/bobsim-mypy-cache

QUALITY_DIRS := common engines/kinpy engines/dynpy visualization simulations optimization app tests
TYPECHECK_DIRS := common engines/kinpy engines/dynpy visualization simulations optimization app tests
BOBLIB_PATH := engines/boblib
BOBLIB_PACKAGE_PATH := $(BOBLIB_PATH)/BobLib
VEHICLE_SIM_CLASS := BobLib.Experiments.Standards.VehicleSim
FOUR_POST_SIM_CLASS := BobLib.Experiments.Standards.FourPostSim

VEHICLE_SIM_MODEL := $(BOBLIB_PACKAGE_PATH)/Experiments/Standards/VehicleSim.mo
FOUR_POST_SIM_MODEL := $(BOBLIB_PACKAGE_PATH)/Experiments/Standards/FourPostSim.mo

# Bring your own car and output folder. BOBSIM_VEHICLE replaces vehicle.yml for
# every workflow, and its records go into a staged BobLib copy instead of the
# submodule. BOBSIM_OUT takes everything simulations/mbd/ would hold (builds,
# results, reports). Both unset is the in-repo behaviour. Under Docker, name
# paths inside this checkout, since only it is mounted.
BOBSIM_VEHICLE ?=
BOBSIM_OUT ?=
export BOBSIM_VEHICLE BOBSIM_OUT
GENERATED_ROOT := $(if $(BOBSIM_OUT),$(BOBSIM_OUT),simulations/mbd)
BUILD_ROOT := $(GENERATED_ROOT)/BuildBobLib
STAGED_BOBLIB := $(BUILD_ROOT)/BobLib
STAGED_BOBLIB_STAMP := $(STAGED_BOBLIB).stamp
VEHICLE_SIM_EXE := $(BUILD_ROOT)/VehicleSim/$(VEHICLE_SIM_CLASS)
FOUR_POST_SIM_EXE := $(BUILD_ROOT)/FourPostSim/$(FOUR_POST_SIM_CLASS)

BUILD_VEHICLE_MOS := simulations/response/mbd/build_vehicle_sim.mos
BUILD_FOUR_POST_MOS := simulations/response/mbd/build_four_post_sim.mos

SEARCH_TOP ?= 1
TARGETS ?=
KNOBS ?=
STUDY ?=
REDUCED_DOF ?= 6
REDUCED_KINEMATICS ?= lookup
REDUCED_BOBLIB_CSV ?=
REDUCED_MBD_DIR ?=
REDUCED_SUSPENSION_METRICS ?= simulations/mbd/generated_results/four_post_eval_report_metrics.csv
LAP_CONFIG ?= simulations/lap/lap_time_eval_config.yml
LAP_SCENARIO ?= both
LAP_DOF ?=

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

FOUR_POST_METRICS := simulations/mbd/generated_results/four_post_eval_report_metrics.csv

# BobVis targets write scenes into $(VISUAL_RESULTS). The app's Replay tab draws them.
VISUAL_DIR := visualization
VISUAL_RESULTS := $(VISUAL_DIR)/results
VISUAL_DEMO_CONFIG := $(VISUAL_RESULTS)/demo_step_steer.yml
VISUAL_DEMO_DATA := $(VISUAL_RESULTS)/demo_step_steer.npz
# Evaluation for visual-capture: four_post, transient, ramp_steer or steady_state.
VISUAL_EVAL ?= four_post
VISUAL_MANEUVER ?= transient
VISUAL_CAPTURE := $(VISUAL_RESULTS)/$(VISUAL_EVAL)
VISUAL_EVAL_MODULE_four_post := four_post.four_post_eval_sim
VISUAL_EVAL_MODULE_transient := transient.transient_eval_sim
VISUAL_EVAL_MODULE_ramp_steer := ramp_steer.ramp_steer_eval_sim
VISUAL_EVAL_MODULE_steady_state := steady_state.steady_state_eval_sim
VISUAL_EVAL_BUILD := $(if $(filter four_post,$(VISUAL_EVAL)),standard-build-four-post,standard-build)

DEPLOY_MODE ?= onefile
DEPLOY_INSTALL_DEPS ?= 1
DEPLOY_SKIP_CONFLICT_CHECK ?= 0
DEPLOY_VERSION ?=
DEPLOY_UPLOAD_RELEASE ?= 0
DEPLOY_TOOL := common/deploy/deploy.py
DEPLOY_REQUIREMENTS := common/deploy/requirements.txt
DEPLOY_ASSET_DIR := common/deploy/assets
DEPLOY_BUILD_DIR := common/deploy/build
DEPLOY_DIST_DIR := common/deploy/dist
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
SHELL_STANDARD_CMD := cd simulations/response/mbd && bash
SHELL_ENVELOPE_CMD := cd simulations/envelope && bash
SHELL_OPT_CMD := cd optimization && bash
else
# cmd.exe cannot parse the POSIX probe, so Windows uses `docker compose` directly.
ifeq ($(OS),Windows_NT)
COMPOSE ?= docker compose
else
COMPOSE ?= $(shell if docker compose version >/dev/null 2>&1; then printf "docker compose"; elif command -v docker-compose >/dev/null 2>&1; then printf "docker-compose"; else printf "docker compose"; fi)
endif
COMPOSE_FILE ?= common/deploy/docker/compose.yml
COMPOSE_RUN = $(COMPOSE) -f $(COMPOSE_FILE) -p bobsim
RUN := $(COMPOSE_RUN) run --rm -T $(if $(BOBSIM_VEHICLE),-e BOBSIM_VEHICLE=$(BOBSIM_VEHICLE) )$(if $(BOBSIM_OUT),-e BOBSIM_OUT=$(BOBSIM_OUT) )bobsim
DOCKER_BUILD_CMD := $(COMPOSE_RUN) build
DOCKER_REBUILD_CMD := $(COMPOSE_RUN) build --no-cache
SHELL_BOBSIM_CMD := $(COMPOSE_RUN) run --rm bobsim bash
SHELL_STANDARD_CMD := $(COMPOSE_RUN) run --rm standard bash
SHELL_ENVELOPE_CMD := $(COMPOSE_RUN) run --rm envelope bash
SHELL_OPT_CMD := $(COMPOSE_RUN) run --rm opt bash
endif

# The app needs a network to publish its port, so it uses the app service, not
# bobsim. Recursive so that `make app RUN=` also runs the app on the host.
APP_PORT ?= 8765
APP_RUN = $(if $(RUN),$(COMPOSE_RUN) run --rm -p 127.0.0.1:$(APP_PORT):8765 app,)

WORKSPACE ?= $(if $(RUN),/workspace,$(CURDIR))
# A path as the build container sees it: absolute paths as given, others under WORKSPACE.
in_workspace = $(if $(filter /%,$(1)),$(1),$(WORKSPACE)/$(1))
CLEAN_WORKSPACE ?= $(CURDIR)
CLEAN_DOCKER_IMAGE ?= bobdyn/bobsim:latest

.DEFAULT_GOAL := help

.PHONY: help init docker-build docker-rebuild \
	visual-demo visual-capture visual-rig visual-maneuver \
	app deploy deploy-deps deploy-assets deploy-package deploy-release deploy-clean \
	lint typecheck test regression-invariants regression-baseline ci \
	shell shell-bobsim shell-standard shell-envelope shell-opt \
	sync-vehicle sync-vehicle-write standard-build standard-build-four-post standard-regression-four-post \
	standard-eval-ramp-steer standard-eval-steady-state standard-eval-transient standard-eval-four-post standard-eval-all reduced-eval reduced-fidelity-suite reduced-suspension-correlation reduced-kinematics-benchmark \
	lap-eval lap-eval-qss lap-eval-transient lap-eval-all-dof \
	lap-validation-visuals \
	envelope-ggv envelope-ymd envelope-all \
	opt-standard opt-standard-setup opt-standard-architecture \
	opt-envelope opt-refined opt-search opt-solve opt-trade opt-doe-smoke \
	clean clean-app clean-visual clean-standard clean-lap clean-reduced clean-envelope clean-opt \
	clean-frontend clean-model-cache clean-scratch clean-owned clean-all

ifeq ($(OS),Windows_NT)
help:
	@$(PYTHON) common/print_make_help.py
else
help:
	@printf '%s\n' \
	  'Engines: KinPy geometry (Python), DynPy 3/6/10/14 DOF (Python), BobLib MBD (OpenModelica).' \
	  'Fidelity: REDUCED_DOF for transients, generation.model_dof for envelopes, LAP_DOF for laps.' \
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
		'  deploy-clean              Remove deploy build outputs' \
		'' \
		'  Deploy variables:' \
		'    DEPLOY_MODE=onefile|onedir           Default: onefile' \
		'    DEPLOY_INSTALL_DEPS=1|0              Default: 1' \
		'    DEPLOY_SKIP_CONFLICT_CHECK=1|0       Default: 0' \
		'    DEPLOY_VERSION=<version>             Optional release package version' \
		'    DEPLOY_UPLOAD_RELEASE=1|0            Upload package with GitHub CLI' \
		'    output: common/deploy/dist/BobSim/$(DEPLOY_MODE)' \
		'' \
		'  shell                     Open the main BobSim shell' \
		'  shell-standard            Open a StandardSim shell' \
		'  shell-envelope            Open an EnvelopeSim shell' \
		'  shell-opt                 Open an OptSim shell' \
		'' \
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
		'  reduced-eval               Run N-DOF step steer; optionally compare BobLib CSV' \
		'    REDUCED_DOF=3|6|10|14 REDUCED_KINEMATICS=lookup|nonlinear' \
		'  reduced-fidelity-suite     Overlay 3/6/10/14DOF discriminating maneuvers' \
		'    REDUCED_MBD_DIR=<directory containing one BobLib CSV per case>' \
		'  reduced-suspension-correlation Compare instant links with BobLib FourPost metrics' \
		'  reduced-kinematics-benchmark Compare lookup grids with in-loop nonlinear kinematics' \
		'  lap-eval                   Run QSS optimization and forward-transient lap' \
		'  lap-eval-qss               Run QSS racing-line and speed optimization only' \
		'  lap-eval-transient         Run transient lap against the optimized QSS reference' \
		'  lap-eval-all-dof           Run QSS and transient laps for 3/6/10/14DOF' \
		'  lap-validation-visuals     Validate all DOFs; write QSS/transient figures under temp/' \
		'    LAP_CONFIG=<path> LAP_SCENARIO=qss|transient|both LAP_DOF=3|6|10|14' \
		'' \
		'  envelope-ggv              Generate the GGV envelope' \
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
		'  clean                     Remove local Python/tool caches. Keeps results and builds' \
		'  clean-app                 Remove generated app configs/workspaces' \
		'  clean-visual              Remove generated VisualSim artifacts' \
		'  clean-lap                 Remove generated lap results' \
		'  clean-reduced             Remove generated reduced-order results' \
		'  clean-standard            Remove generated StandardSim artifacts' \
		'  clean-envelope            Remove generated EnvelopeSim artifacts' \
		'  clean-opt                 Remove generated OptSim artifacts' \
		'  clean-frontend            Remove frontend/node_modules, the built frontend and test reports' \
		'  clean-model-cache         Remove the compiled model cache in .cache/' \
		'  clean-scratch             Remove temp/, results/ and the old simulations/optimization/' \
		'  clean-owned               Remove root-owned generated artifacts via no-network Docker' \
		'  clean-all                 Every clean target above and deploy-clean. Keeps .venv and editor settings'
endif

init:
	git submodule update --init --recursive

docker-build:
	$(DOCKER_BUILD_CMD)

docker-rebuild:
	$(DOCKER_REBUILD_CMD)

app: frontend-build
	$(if $(APP_RUN),@echo BobSim app in Docker. Open http://127.0.0.1:$(APP_PORT),)
	$(APP_RUN) $(PYTHON) -m app.app $(if $(APP_RUN),--host 0.0.0.0 --port 8765,--port $(APP_PORT))

KNC_JOBS ?= 2
.PHONY: knc-catalog knc-catalog-plan
knc-catalog:
	$(RUN) $(PYTHON) -m common.knc_catalog --build --jobs $(KNC_JOBS)

knc-catalog-plan:
	$(RUN) $(PYTHON) -m common.knc_catalog

# Normal evaluation CSVs have no geometry. This re-runs VISUAL_EVAL with the
# suspension frames and converts the result to a scene.
visual-capture: $(VISUAL_EVAL_BUILD)
	$(RUN) $(PYTHON) -m visualization.capture config $(VISUAL_CAPTURE)_capture_config.yml --eval $(VISUAL_EVAL)
	$(RUN) $(PYTHON) -m simulations.response.mbd.$(VISUAL_EVAL_MODULE_$(VISUAL_EVAL)) $(VISUAL_CAPTURE)_capture_config.yml
	$(RUN) $(PYTHON) -m visualization.capture convert $(VISUAL_CAPTURE)_capture_config.yml \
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
	$(RUN) $(PYTHON) -m visualization.demo --out-dir $(VISUAL_RESULTS)

visual-demo: $(VISUAL_DEMO_CONFIG) $(VISUAL_DEMO_DATA)
	@printf '%s\n' 'Synthetic scene written. Open it with: make app, then the Replay tab.'

deploy: frontend-build
	$(PYTHON) $(DEPLOY_TOOL) --clean
	$(PYTHON) $(DEPLOY_TOOL) --preflight-only $(DEPLOY_SKIP_CONFLICT_CHECK_ARG)
	$(PYTHON) $(DEPLOY_TOOL) --mode $(DEPLOY_MODE) $(DEPLOY_INSTALL_DEPS_ARG) $(DEPLOY_SKIP_CONFLICT_CHECK_ARG)
	@printf '%s\n' 'Deploy output: $(DEPLOY_OUTPUT_DIR)'

deploy-deps:
	$(PYTHON) -m pip install -r $(DEPLOY_REQUIREMENTS)

deploy-assets:
	$(PYTHON) $(DEPLOY_TOOL) --assets-only $(DEPLOY_INSTALL_DEPS_ARG)

deploy-package:
	$(PYTHON) $(DEPLOY_TOOL) --package-release --mode $(DEPLOY_MODE) $(DEPLOY_VERSION_ARG) $(DEPLOY_UPLOAD_RELEASE_ARG)

deploy-release:
	$(PYTHON) $(DEPLOY_TOOL) --release --mode $(DEPLOY_MODE) $(DEPLOY_INSTALL_DEPS_ARG) $(DEPLOY_SKIP_CONFLICT_CHECK_ARG) $(DEPLOY_VERSION_ARG) $(DEPLOY_UPLOAD_RELEASE_ARG)

deploy-clean:
	rm -rf $(DEPLOY_DIST_DIR) $(DEPLOY_BUILD_DIR) $(DEPLOY_ASSET_DIR)

lint:
	$(RUN) env RUFF_CACHE_DIR=$(RUFF_CACHE_DIR) $(PYTHON) -m ruff check $(QUALITY_DIRS) --exclude $(BOBLIB_PATH)

typecheck:
	$(RUN) $(PYTHON) -m mypy $(TYPECHECK_DIRS) \
		--ignore-missing-imports \
		--no-strict-optional \
		--cache-dir $(MYPY_CACHE_DIR) \
		--exclude '(^|/)($(BOBLIB_PATH)|common/deploy/(build|dist))/'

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
	$(PYTHON) -m app.modelica_generator

sync-vehicle-write:
	$(PYTHON) -m app.modelica_generator --write

# common/model_cache.py keys each build on every BobLib file, the build script,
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
	$(RUN) $(PYTHON) -m app.modelica_generator "$(BOBSIM_VEHICLE)" --stage "$(call in_workspace,$(STAGED_BOBLIB))"

$(STAGED_BOBLIB_STAMP): stage-boblib ;
else
MODEL_SOURCE := $(BOBLIB_PACKAGE_PATH)
MODEL_SOURCE_DEPS :=
endif
# The cache sets BOBSIM_NATIVE_CFLAGS for the container's architecture itself.
MODEL_CACHE_ENV := $(if $(BOBSIM_VEHICLE),BOBSIM_BOBLIB="$(call in_workspace,$(STAGED_BOBLIB))") $(if $(BOBSIM_OUT),BOBSIM_OUT="$(call in_workspace,$(BOBSIM_OUT))")
MODEL_CACHE = $(RUN) env BOBSIM_CFLAGS_PROFILE=$(BOBSIM_CFLAGS_PROFILE) $(MODEL_CACHE_ENV) $(PYTHON) -m common.model_cache build --source "$(call in_workspace,$(MODEL_SOURCE))"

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
	$(RUN) $(PYTHON) -m simulations.response.mbd.four_post.shark_overlay_report $(SHARK_ARG) $(ARGS)

standard-build: $(VEHICLE_SIM_EXE)

standard-build-four-post: $(FOUR_POST_SIM_EXE)

standard-eval-ramp-steer: standard-build
	$(RUN) $(PYTHON) -m simulations.response.mbd.ramp_steer.ramp_steer_eval_sim

standard-eval-steady-state: standard-build
	$(RUN) $(PYTHON) -m simulations.response.mbd.steady_state.steady_state_eval_sim

standard-eval-transient: standard-build
	$(RUN) $(PYTHON) -m simulations.response.mbd.transient.transient_eval_sim

standard-eval-four-post: standard-build-four-post
	$(RUN) $(PYTHON) -m simulations.response.mbd.four_post.four_post_eval_sim

standard-eval-all: standard-eval-ramp-steer standard-eval-steady-state standard-eval-transient standard-eval-four-post

reduced-eval:
	$(RUN) $(PYTHON) -m simulations.response.reduced.reduced_order_eval_sim \
		--dof $(REDUCED_DOF) \
		--kinematics-mode $(REDUCED_KINEMATICS) \
		$(if $(REDUCED_BOBLIB_CSV),--boblib-csv $(REDUCED_BOBLIB_CSV),)

reduced-fidelity-suite:
	$(RUN) $(PYTHON) -m simulations.response.reduced.fidelity_suite \
		$(if $(REDUCED_MBD_DIR),--mbd-directory $(REDUCED_MBD_DIR),)

reduced-suspension-correlation:
	$(RUN) $(PYTHON) -m simulations.response.reduced.suspension_correlation \
		--metrics $(REDUCED_SUSPENSION_METRICS)

reduced-kinematics-benchmark:
	$(RUN) $(PYTHON) -m simulations.response.reduced.kinematics_benchmark

lap-eval:
	$(RUN) $(PYTHON) -m simulations.lap.lap_time_eval_sim \
		--config $(LAP_CONFIG) --scenario $(LAP_SCENARIO) \
		$(if $(LAP_DOF),--model-dof $(LAP_DOF),)

lap-eval-qss:
	$(MAKE) lap-eval LAP_SCENARIO=qss

lap-eval-transient:
	$(MAKE) lap-eval LAP_SCENARIO=transient

lap-eval-all-dof:
	$(RUN) $(PYTHON) -m simulations.lap.lap_time_eval_sim \
		--config $(LAP_CONFIG) --scenario $(LAP_SCENARIO) --all-dof

lap-validation-visuals:
	$(RUN) $(PYTHON) -m simulations.lap.validation_visuals

standard-regression-four-post: regression-baseline

envelope-ggv:
	$(RUN) $(PYTHON) -m simulations.envelope.ggv.ggv_generation

envelope-ymd:
	$(RUN) $(PYTHON) -m simulations.envelope.ymd.ymd_generation

envelope-all: envelope-ggv envelope-ymd

# Variant generation needs FourPostEval motion ratios to hold ride height.
$(FOUR_POST_METRICS):
	$(MAKE) standard-eval-four-post

opt-doe-smoke:
	$(RUN) $(PYTHON) -m pytest tests/test_doe_pipeline.py -q

opt-standard: $(FOUR_POST_METRICS)
	$(RUN) env $(DOE_ENV) $(PYTHON) -m optimization.response.pre_screen_sensitivities

# A scope change requires 'make clean-opt'. These targets do not clean, to keep earlier results.
opt-standard-setup:
	$(MAKE) opt-standard DOE_SCOPE=setup

opt-standard-architecture:
	$(MAKE) opt-standard DOE_SCOPE=architecture

opt-envelope:
	$(RUN) $(PYTHON) -m optimization.envelope.sensitivities

opt-refined:
	$(RUN) $(PYTHON) -m optimization.response.refined_response_surfaces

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
	$(RUN) $(PYTHON) -m optimization.response.pipeline.search --metrics $(METRICS) --top $(SEARCH_TOP)

# Solves for the setup directly and simulates the result.
opt-solve: $(FOUR_POST_METRICS)
	$(RUN) $(PYTHON) -m optimization.response.solve_setup $(if $(TARGETS),--targets $(TARGETS),) $(if $(KNOBS),--knobs $(KNOBS),)

# Compiles each candidate once and runs every requested standard on it.
opt-trade: $(FOUR_POST_METRICS)
	$(RUN) $(PYTHON) -m optimization.response.trade_study $(if $(STUDY),--study $(STUDY),)

# clean removes only caches. Results can take hours to make again (an opt-standard
# sweep, saved app studies), so only clean-all and the clean-<area> targets touch them.
clean:
	bash -lc 'find $(CLEAN_WORKSPACE) -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null; \
		find $(CLEAN_WORKSPACE) -type f \( -name "*.pyc" -o -name "*.pyo" \) -delete 2>/dev/null; \
		rm -rf $(CLEAN_WORKSPACE)/.pytest_cache $(CLEAN_WORKSPACE)/.mypy_cache $(CLEAN_WORKSPACE)/.ruff_cache; \
		rm -rf $(CLEAN_WORKSPACE)/.hypothesis $(CLEAN_WORKSPACE)/.pyre $(CLEAN_WORKSPACE)/.eggs; \
		find $(CLEAN_WORKSPACE) -type d -name ".ipynb_checkpoints" -exec rm -rf {} + 2>/dev/null; \
		rm -rf $(CLEAN_WORKSPACE)/.coverage $(CLEAN_WORKSPACE)/htmlcov $(CLEAN_WORKSPACE)/build $(CLEAN_WORKSPACE)/dist; \
		find $(CLEAN_WORKSPACE) -maxdepth 2 -name "*.egg-info" -exec rm -rf {} + 2>/dev/null; \
		echo "Python/tool caches cleaned. Results and builds stay: make clean-all removes them"'

# Everything the app generates lives under app/user_data/. These are the leaf
# directories app/storage.py declares and the app recreates on launch, so
# emptying them resets app state without touching the checked-in study configs.
# Emptying config/active is what "reset every study config to the shipped one"
# means now.
APP_USER_DATA_DIRS := \
	app/user_data/cache/modelica \
	app/user_data/config/active \
	app/user_data/config/app \
	app/user_data/config/defaults \
	app/user_data/config/simulations \
	app/user_data/config/vehicles \
	app/user_data/results/saved \
	app/user_data/workspaces/vehicles

FRONTEND_GENERATED_DIRS := \
	frontend/node_modules \
	frontend/playwright-report \
	frontend/test-results \
	app/static/dist

# Every generated folder that a Docker run can write. tests/test_make_clean.py
# checks this list and clean-all against .gitignore.
OWNED_GENERATED_DIRS := \
	visualization/results \
	simulations/lap/results \
	simulations/reduced/results \
	simulations/envelope/Build \
	simulations/envelope/results \
	simulations/mbd/Build \
	simulations/mbd/BuildBobLib \
	simulations/mbd/generated_results \
	simulations/mbd/results \
	optimization/Build \
	optimization/envelope/results \
	optimization/response/results \
	optimization/population \
	optimization/population_refined \
	optimization/results \
	$(FRONTEND_GENERATED_DIRS) \
	.cache \
	temp \
	results

clean-app:
	bash -lc 'for path in $(addprefix $(CLEAN_WORKSPACE)/,$(APP_USER_DATA_DIRS)); do \
		mkdir -p "$$path"; \
		find "$$path" -mindepth 1 -maxdepth 1 ! -name ".gitkeep" -exec rm -rf {} + 2>/dev/null || true; \
		done; \
		echo "App-generated configs/workspaces cleaned"'

clean-visual:
	bash -lc 'for path in $(CLEAN_WORKSPACE)/visualization/results; do \
		mkdir -p "$$path"; \
		find "$$path" -mindepth 1 -maxdepth 1 ! -name ".gitkeep" -exec rm -rf {} + 2>/dev/null || true; \
		done; \
		rm -f $(CLEAN_WORKSPACE)/visualization/*_visual.npz; \
		echo "VisualSim artifacts cleaned (including any generated demo scene)"'

clean-standard:
	bash -lc 'for path in \
		$(CLEAN_WORKSPACE)/simulations/mbd/Build \
		$(CLEAN_WORKSPACE)/simulations/mbd/BuildBobLib \
		$(CLEAN_WORKSPACE)/simulations/mbd/generated_results \
		$(CLEAN_WORKSPACE)/simulations/mbd/results; do \
		mkdir -p "$$path"; \
		if [ -d "$$path" ]; then find "$$path" -mindepth 1 -maxdepth 1 ! -name ".gitkeep" -exec rm -rf {} + 2>/dev/null || true; fi; \
		done; echo "StandardSim artifacts cleaned"'

clean-lap:
	bash -lc 'rm -rf $(CLEAN_WORKSPACE)/simulations/lap/results'

clean-reduced:
	bash -lc 'rm -rf $(CLEAN_WORKSPACE)/simulations/reduced/results'

# make app builds the frontend into app/static/dist again. npm ci reinstalls
# node_modules from package-lock.json.
clean-frontend:
	bash -lc 'rm -rf $(addprefix $(CLEAN_WORKSPACE)/,$(FRONTEND_GENERATED_DIRS))'

# The next build compiles each model again, which takes minutes. A cache that
# BOBSIM_MODEL_CACHE moves out of .cache/ stays.
clean-model-cache:
	bash -lc 'rm -rf $(CLEAN_WORKSPACE)/.cache'

# temp/ and results/ are scratch folders at the root. simulations/optimization/
# is where OptSim wrote before it moved to optimization/.
clean-scratch:
	bash -lc 'rm -rf $(CLEAN_WORKSPACE)/temp $(CLEAN_WORKSPACE)/results $(CLEAN_WORKSPACE)/simulations/optimization'

clean-envelope:
	bash -lc 'for path in $(CLEAN_WORKSPACE)/simulations/envelope/Build $(CLEAN_WORKSPACE)/simulations/envelope/results; do \
		mkdir -p "$$path"; \
		if [ -d "$$path" ]; then find "$$path" -mindepth 1 -maxdepth 1 ! -name ".gitkeep" -exec rm -rf {} + 2>/dev/null || true; fi; \
		done; echo "EnvelopeSim artifacts cleaned"'

clean-opt:
	bash -lc 'for path in \
		$(CLEAN_WORKSPACE)/optimization/Build \
		$(CLEAN_WORKSPACE)/optimization/response/results \
		$(CLEAN_WORKSPACE)/optimization/envelope/results \
		$(CLEAN_WORKSPACE)/optimization/population \
		$(CLEAN_WORKSPACE)/optimization/population_refined \
		$(CLEAN_WORKSPACE)/optimization/results; do \
		mkdir -p "$$path"; \
		if [ -d "$$path" ]; then find "$$path" -mindepth 1 -maxdepth 1 ! -name ".gitkeep" -exec rm -rf {} + 2>/dev/null || true; fi; \
		done; echo "OptSim artifacts cleaned"'

# Docker runs as root, so on a Linux host the files it writes in these folders
# can be root-owned. clean-owned empties them from a no-network container.
# Folders that do not exist are skipped, so it does not make root-owned ones.
clean-owned:
	@if command -v docker >/dev/null 2>&1 && docker image inspect $(CLEAN_DOCKER_IMAGE) >/dev/null 2>&1; then \
		if docker run --rm --network none -v $(CLEAN_WORKSPACE):/workspace -w /workspace $(CLEAN_DOCKER_IMAGE) bash -lc 'for path in \
			$(OWNED_GENERATED_DIRS) $(APP_USER_DATA_DIRS); do \
			[ -d "$$path" ] || continue; \
			find "$$path" -mindepth 1 -maxdepth 1 ! -name ".gitkeep" -exec rm -rf {} +; \
			done; \
			rm -f visualization/*_visual.npz'; then \
			echo 'Root-owned generated artifacts cleaned'; \
		else \
			echo 'warning: root-owned generated artifact cleanup failed'; \
		fi; \
	else \
		echo 'Docker cleanup fallback skipped'; \
	fi

# clean-owned goes first: it empties root-owned folders, so the rm -rf in the
# other targets can then remove them.
clean-all: clean-owned clean clean-app clean-visual clean-standard clean-lap clean-reduced clean-envelope \
	clean-opt clean-frontend clean-model-cache clean-scratch deploy-clean

.PHONY: build-lite
build-lite:
	$(PYTHON) -m common.lite_build $(if $(LITE_OUTPUT_DIR),--output "$(LITE_OUTPUT_DIR)") $(if $(LITE_CONFIG),--config "$(LITE_CONFIG)") $(if $(filter 1,$(LITE_LOW_SPEED)),--low-speed-relaxation)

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
	$(PYTHON) -m common.binary_catalog plan --formats $(BINARY_FORMATS)
binaries-build:
	$(PYTHON) -m common.binary_catalog build $(BINARY_ARGS) --jobs $(BINARY_JOBS)
binaries-publish:
	AWS_PROFILE="$(BINARY_PROFILE)" $(PYTHON) -m common.binary_catalog publish $(BINARY_ARGS)
binaries-publish-plan:
	$(PYTHON) -m common.binary_catalog publish $(BINARY_ARGS) --dry-run
binaries-release: binaries-build
	$(MAKE) binaries-publish

# Node is a development/build dependency; packaged apps serve static assets.
.PHONY: frontend-build frontend-test
frontend/node_modules/.package-lock.json: frontend/package.json frontend/package-lock.json
	npm --prefix frontend ci --ignore-scripts --no-audit --no-fund

frontend-build: frontend/node_modules/.package-lock.json
	npm --prefix frontend run build

frontend-test: frontend-build
	npm --prefix frontend test -- --update-snapshots=none
