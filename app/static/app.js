const savedRotationSensitivity = Number(localStorage.getItem("bobsim-rotation-sensitivity"));
const savedSetupPaneWidth = Number(localStorage.getItem("bobsim-setup-pane-width"));
const savedGeometryShowFront = localStorage.getItem("bobsim-geometry-show-front");
const savedGeometryShowRear = localStorage.getItem("bobsim-geometry-show-rear");
const savedGeometryPlotSelections = (() => {
  try {
    const parsed = JSON.parse(localStorage.getItem("bobsim-geometry-plots") || "[]");
    if (!Array.isArray(parsed)) return [];
    const keyFor = (item) => {
      if (typeof item === "string") {
        return `${item.startsWith("roll_") ? "roll_deg" : "jounce_mm"}:${item}`;
      }
      if (!item || typeof item !== "object") return "";
      const y = String(item.y || item.id || "");
      const x = String(item.x || (y.startsWith("roll_") ? "roll_deg" : "jounce_mm"));
      return `${x}:${y}`;
    };
    const keys = parsed.map(keyFor).filter(Boolean);
    const oldDefaults = [
      ["jounce_mm:bump_camber_deg", "jounce_mm:bump_toe_deg", "jounce_mm:bump_rc_z_mm"],
      ["jounce_mm:bump_camber_deg", "jounce_mm:bump_toe_deg", "roll_deg:roll_camber_deg"],
    ];
    if (oldDefaults.some((defaults) => (
      defaults.length === keys.length && defaults.every((key, index) => key === keys[index])
    ))) {
      return [];
    }
    return parsed;
  } catch {
    return [];
  }
})();
const DEFAULT_VEHICLE_YAW = Math.PI / 4;
const DEFAULT_VEHICLE_PITCH = Math.atan(1 / Math.sqrt(2));
const DEFAULT_TIRE_SURFACE_YAW = -0.72;
const DEFAULT_TIRE_SURFACE_PITCH = 0.68;
const MIN_TIRE_SURFACE_ZOOM = 0.62;
const MAX_TIRE_SURFACE_ZOOM = 7.5;
const DEFAULT_SETUP_PANE_WIDTH = 320;
const MIN_SETUP_PANE_WIDTH = 260;
const MAX_SETUP_PANE_WIDTH = 620;
const MIN_VISUAL_PANE_WIDTH = 520;
const MIN_PREVIEW_ZOOM = 0.55;
const MAX_PREVIEW_ZOOM = 3.5;
const MAX_UNDO_STEPS = 80;
const TIRE_LIVE_WHEEL_FIELDS = new Set(["camber_deg", "toe_deg", "radius_m"]);

const state = {
  status: null,
  vehiclePayload: null,
  vehicleLibrary: null,
  vehicleTemplates: null,
  tirePayload: null,
  tireTemplates: null,
  activeTir: null,
  activeTirCleanText: "",
  tireSaving: false,
  tirePayloadUpdating: false,
  tireStatusMessage: "",
  kinematicsPayload: null,
  kinematicsStatus: "idle",
  kinematicsInFlight: null,
  kinematicsPending: null,
  kinematicsLoadedKey: null,
  kinematicsRefreshTimer: null,
  tirePayloadRequestId: 0,
  tirePayloadRefreshTimer: null,
  view: "architecture",
  selectedVehicleSource: "active",
  selectedWorkflowId: null,
  simulationWorkspace: null,
  collapsedSimulations: new Set(),
  selectedVisualizationId: null,
  selectedSimulationId: null,
  simulationCatalogOpen: false,
  simulationOverview: null,
  simulationNavigating: false,
  selectedStudyWorkflowId: null,
  selectedJobId: null,
  toolchainModalOpen: false,
  toolchainSaving: false,
  toolchainInputsDirty: false,
  toolchainStatusMessage: "",
  simModalOpen: false,
  activeStudyTab: "saved",
  simConfigPayload: null,
  dirtySimConfig: false,
  cleanSimConfigSignature: "",
  loadingSimConfigFor: null,
  savedResultsPayload: null,
  selectedResultId: null,
  resultSourcesPayload: null,
  selectedResultSourcePath: null,
  resultSourceDetail: null,
  resultSelectedSignals: [],
  resultXAxis: "__index__",
  simulationGgvEditor: false,
  resultColorSignal: "",
  resultViewKey: "",
  resultCompareBaseline: false,
  resultHoverIndex: null,
  resultSignalSearch: "",
  resultPlotPayload: null,
  resultBaselinePayload: null,
  resultComparison: null,
  resultComparisonMessage: "",
  resultPlotStatus: "idle",
  resultPlotMessage: "",
  savingResults: false,
  deletingResultId: null,
  resultsStatusMessage: "",
  processingPayload: null,
  selectedProcessingWorkflowId: null,
  processingStatusMessage: "",
  studyConfigPayload: null,
  studyConfigLibrary: null,
  selectedStudyConfigSource: "",
  dirtyStudyConfig: false,
  cleanStudyConfigSignature: "",
  loadingStudyConfigFor: null,
  activeParamGroup: null,
  vehicleStartOpen: true,
  vehicleStartError: "",
  vehicleStartLoading: true,
  vehicleStartLoadFailed: false,
  dirtyVehicle: false,
  vehicleSaving: false,
  saveStatusMessage: "",
  vehicleDefinitionState: "pending",
  vehiclePreviewView: "iso",
  vehiclePreviewYaw: DEFAULT_VEHICLE_YAW,
  vehiclePreviewPitch: DEFAULT_VEHICLE_PITCH,
  vehiclePreviewZoom: 1,
  vehiclePreviewFit: null,
  vehiclePreviewPanX: 0,
  vehiclePreviewPanY: 0,
  tireSurfaceYaw: DEFAULT_TIRE_SURFACE_YAW,
  tireSurfacePitch: DEFAULT_TIRE_SURFACE_PITCH,
  tireSurfaceZoom: 1,
  tireSurfacePanX: 0,
  tireSurfacePanY: 0,
  tireSurfaceDrag: null,
  tireSurfaceScene: null,
  tireSurfaceHover: null,
  activeTireTab: "setup",
  tireFitSlip: "pure",
  tireFitDirection: "longitudinal",
  tireCombinedFzN: null,
  tireLoadCamberDeg: null,
  activePowertrainSubsystem: "pBattery",
  rotationSensitivity: Number.isFinite(savedRotationSensitivity) && savedRotationSensitivity > 0
    ? savedRotationSensitivity
    : 1,
  setupPaneWidth: Number.isFinite(savedSetupPaneWidth) && savedSetupPaneWidth > 0
    ? savedSetupPaneWidth
    : DEFAULT_SETUP_PANE_WIDTH,
  activeGeometryTab: "setup",
  vehicleDrag: null,
  geometryScene: null,
  geometryHoverPointId: null,
  geometrySelectedPointId: null,
  geometryDrag: null,
  geometryAxis: "x",
  geometryShowFront: savedGeometryShowFront === null ? true : savedGeometryShowFront === "true",
  geometryShowRear: savedGeometryShowRear === null ? true : savedGeometryShowRear === "true",
  geometryPlotSelections: savedGeometryPlotSelections,
  geometryPlotDraftX: "jounce_mm",
  geometryPlotDraftY: "",
  geometryPlotForceShares: {},
  geometryPlotScene: null,
  geometryPlotHover: null,
  massScene: null,
  massHoverPointId: null,
  massSelectedPointId: null,
  suspensionAxle: "front",
  suspensionComponent: "spring",
  suspensionPlotScene: null,
  suspensionPlotHover: null,
  suspensionPlotModalKey: null,
  suspensionPlotModalScene: null,
  suspensionPlotModalHover: null,
  architectureScene: null,
  architectureHoverId: null,
  architectureSelectedId: null,
  architectureSelectedOrderIndex: 0,
  architectureModalOpen: false,
  architectureModalAxle: null,
  architectureModalScene: null,
  architectureModalHoverId: null,
  architectureDrag: null,
  setupResize: null,
  undoStack: [],
  redoStack: [],
  pendingUndoSnapshot: null,
  cleanVehicleSignature: "",
  suppressUndo: false,
  referenceOpen: false,
  busyAction: null,
  dark: globalThis.BobSimTheme?.dark ?? true,
};

document.body.classList.toggle("dark", state.dark);

const PARAMETER_AREAS = [
  { id: "vehicle", label: "Architecture", visual: "overview", always: true },
  { id: "hardpoints", label: "Geometry", visual: "hardpoints", always: true },
  { id: "mass", label: "Mass", visual: "mass", always: true },
  { id: "suspension", label: "Suspension", visual: "suspension", always: true },
  { id: "compliances", label: "Compliance", visual: "compliances" },
  { id: "tires", label: "Tires", visual: "tires", always: true },
  { id: "aero", label: "Aero", visual: "aero", always: true },
  { id: "powertrain", label: "Powertrain", visual: "powertrain", always: true },
];

const TIRE_TABS = [
  { id: "setup", label: "Setup" },
  { id: "load-maps", label: "Tire curves" },
];

const POWERTRAIN_SUBSYSTEMS = [
  { id: "pBattery", label: "Battery", component: "Battery" },
  { id: "pVCU", label: "VCU", component: "VCU" },
  { id: "pInverter", label: "Inverter", component: "Inverter" },
  { id: "pMotor", label: "Motor", component: "Motor" },
  { id: "pDriveline", label: "Driveline", component: "Differential" },
];

const POWERTRAIN_MAIN_LOOP = ["pBattery", "pInverter", "pMotor", "pDriveline"];

const POWERTRAIN_OBJECT_LABELS = {
  pBattery: "Battery",
  pVCU: "VCU",
  pInverter: "Inverter",
  pMotor: "Motor",
  pDriveline: "Driveline",
};

const KNOWN_TIR_PARAMETERS = [
  ["FNOMIN", "Nominal load", "N"],
  ["FZMIN", "Minimum load", "N"],
  ["FZMAX", "Maximum load", "N"],
  ["IP_NOM", "Nominal pressure", "Pa"],
  ["UNLOADED_RADIUS", "Unloaded radius", "m"],
  ["WIDTH", "Section width", "m"],
  ["LONGVL", "Reference speed", "m/s"],
  ["LFZO", "Load scale", ""],
  ["LCX", "Fx shape scale", ""],
  ["LMUX", "Fx friction scale", ""],
  ["LEX", "Fx curvature scale", ""],
  ["LKX", "Fx stiffness scale", ""],
  ["LHX", "Fx horizontal shift scale", ""],
  ["LVX", "Fx vertical shift scale", ""],
  ["LGAX", "Fx camber scale", ""],
  ["PCX1", "Fx shape factor", ""],
  ["PDX1", "Fx friction coefficient 1", ""],
  ["PDX2", "Fx friction coefficient 2", ""],
  ["PDX3", "Fx camber friction coefficient", ""],
  ["PEX1", "Fx curvature coefficient 1", ""],
  ["PEX2", "Fx curvature coefficient 2", ""],
  ["PEX3", "Fx curvature coefficient 3", ""],
  ["PEX4", "Fx curvature sign coefficient", ""],
  ["PKX1", "Fx stiffness coefficient 1", ""],
  ["PKX2", "Fx stiffness coefficient 2", ""],
  ["PKX3", "Fx stiffness coefficient 3", ""],
  ["PHX1", "Fx horizontal shift 1", ""],
  ["PHX2", "Fx horizontal shift 2", ""],
  ["PVX1", "Fx vertical shift 1", ""],
  ["PVX2", "Fx vertical shift 2", ""],
  ["LCY", "Fy shape scale", ""],
  ["LMUY", "Fy friction scale", ""],
  ["LEY", "Fy curvature scale", ""],
  ["LKY", "Fy stiffness scale", ""],
  ["LHY", "Fy horizontal shift scale", ""],
  ["LVY", "Fy vertical shift scale", ""],
  ["LGAY", "Fy camber scale", ""],
  ["PCY1", "Fy shape factor", ""],
  ["PDY1", "Fy friction coefficient 1", ""],
  ["PDY2", "Fy friction coefficient 2", ""],
  ["PDY3", "Fy camber friction coefficient", ""],
  ["PEY1", "Fy curvature coefficient 1", ""],
  ["PEY2", "Fy curvature coefficient 2", ""],
  ["PEY3", "Fy curvature coefficient 3", ""],
  ["PEY4", "Fy camber curvature coefficient", ""],
  ["PKY1", "Fy stiffness coefficient 1", ""],
  ["PKY2", "Fy stiffness coefficient 2", ""],
  ["PKY3", "Fy camber stiffness coefficient", ""],
  ["PHY1", "Fy horizontal shift 1", ""],
  ["PHY2", "Fy horizontal shift 2", ""],
  ["PHY3", "Fy camber horizontal shift", ""],
  ["PVY1", "Fy vertical shift 1", ""],
  ["PVY2", "Fy vertical shift 2", ""],
  ["PVY3", "Fy camber vertical shift 1", ""],
  ["PVY4", "Fy camber vertical shift 2", ""],
  ["LXAL", "Fx combined-slip scale", ""],
  ["RCX1", "Fx combined shape", ""],
  ["RBX1", "Fx combined stiffness 1", ""],
  ["RBX2", "Fx combined stiffness 2", ""],
  ["REX1", "Fx combined curvature 1", ""],
  ["REX2", "Fx combined curvature 2", ""],
  ["RHX1", "Fx combined horizontal shift", ""],
  ["LYKA", "Fy combined-slip scale", ""],
  ["LVYKA", "Fy combined vertical scale", ""],
  ["RCY1", "Fy combined shape", ""],
  ["RBY1", "Fy combined stiffness 1", ""],
  ["RBY2", "Fy combined stiffness 2", ""],
  ["RBY3", "Fy combined stiffness offset", ""],
  ["REY1", "Fy combined curvature 1", ""],
  ["REY2", "Fy combined curvature 2", ""],
  ["RHY1", "Fy combined horizontal shift 1", ""],
  ["RHY2", "Fy combined horizontal shift 2", ""],
  ["RVY1", "Fy combined vertical shift 1", ""],
  ["RVY2", "Fy combined vertical shift 2", ""],
  ["RVY3", "Fy combined camber vertical shift", ""],
  ["RVY4", "Fy combined vertical alpha scale", ""],
  ["RVY5", "Fy combined vertical kappa scale", ""],
  ["RVY6", "Fy combined vertical kappa shape", ""],
  ["KPUMIN", "Minimum kappa", ""],
  ["KPUMAX", "Maximum kappa", ""],
  ["ALPMIN", "Minimum alpha", "rad"],
  ["ALPMAX", "Maximum alpha", "rad"],
];

const STUDY_GROUPS = [
  { id: "envelope", label: "Envelope", accent: "blue" },
  { id: "report", label: "Review", accent: "green" },
  { id: "opt", label: "Optimization", accent: "amber" },
];

// Every setup area and registered workflow has an explicit documentation topic.
const SETUP_DOC_TOPICS = {
  vehicle: "architecture", hardpoints: "geometry", mass: "mass", suspension: "suspension",
  compliances: "compliances", tires: "tires", aero: "aero", powertrain: "powertrain-and-brakes",
};
const WORKFLOW_DOC_TOPICS = {
  "four-post": "kinematics-and-four-post", "ramp-steer": "vehicle-response",
  "steady-state": "vehicle-response", transient: "vehicle-response",
  "mbd-step-steer": "vehicle-response", "mbd-maneuver": "vehicle-response",
  maneuver: "vehicle-response", "reduced-ramp-steer": "vehicle-response",
  "reduced-step-steer": "vehicle-response", ggv: "ggv", ymd: "yaw-moment-diagram",
  "racing-line": "track-and-racing-line", "lap-qss": "qss-lap", "lap-transient": "transient-lap",
  "vehicle-review": "studies-and-vehicle-review", "standard-sens": "studies-and-vehicle-review",
  "envelope-sens": "studies-and-vehicle-review",
};
function documentationUrl(url) {
  const preview = localStorage.getItem("bobsim-docs-origin") || "";
  // A local preview override never redirects unrelated links or permits script URLs.
  if (/^https?:\/\/(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?$/.test(preview)
      && url.startsWith("https://bobdyn.org/")) {
    return preview + url.slice("https://bobdyn.org".length);
  }
  return url;
}
function configureDocumentationLinks() {
  document.querySelectorAll('a[href^="https://bobdyn.org/"]').forEach(link => {
    link.href = documentationUrl(link.href);
  });
}

function sectionDocsUrl(topic) {
  return documentationUrl(`https://bobdyn.org/bobsim/section-reference#${topic}`);
}
function docsLink(url, label = "Read in BobDocs ↗") {
  return `<a class="info-docs-link" href="${escapeHtml(documentationUrl(url))}" target="_blank" rel="noopener noreferrer">${escapeHtml(label)}</a>`;
}
function workflowDocsUrl(id) {
  return sectionDocsUrl(WORKFLOW_DOC_TOPICS[id] || "numerics-and-execution");
}
function configGroupDocsUrl(group) {
  if (/report|plot/i.test(group)) return sectionDocsUrl("report");
  if (/force-based/i.test(group)) return sectionDocsUrl("force-based");
  if (/numeric|execution|closed loop|fit/i.test(group)) return sectionDocsUrl("numerics-and-execution");
  const workflow = state.view === "studies" ? selectedStudyWorkflow() : selectedWorkflow();
  return workflowDocsUrl(workflow?.id);
}

const SETUP_GUIDE = {
  vehicle: {
    title: "Architecture",
    focus: "Topology, templates, powertrain.",
    purpose: "Define model topology.",
    figure: "Assembly path.",
    check: "Template matches the car.",
  },
  hardpoints: {
    title: "Geometry",
    focus: "Hardpoints and link layout.",
    purpose: "Place the kinematic skeleton.",
    figure: "Hardpoints and links.",
    check: "Coordinates form a real suspension.",
  },
  mass: {
    title: "Mass",
    focus: "Mass, CG, inertia.",
    purpose: "Set body motion properties.",
    figure: "Mass and gyration.",
    check: "CG and inertia are plausible.",
  },
  suspension: {
    title: "Suspension",
    focus: "Rates and actuation.",
    purpose: "Convert wheel motion into force.",
    figure: "Suspension characteristics.",
    check: "Tables and linkage order make sense.",
  },
  compliances: {
    title: "Compliances",
    focus: "Chassis and elastic effects.",
    purpose: "Model non-rigid structure.",
    figure: "Torsional stiffness.",
    check: "Stiffness magnitude is plausible.",
  },
  tires: {
    title: "Tires",
    focus: ".tir files and MF curves.",
    purpose: "Define tire force generation.",
    figure: "Pure and combined slip.",
    check: "Force peaks are reasonable.",
  },
  aero: {
    title: "Aero",
    focus: "Ride-height load maps.",
    purpose: "Map attitude to aero loads.",
    figure: "Aero.",
    check: "Map signs and magnitudes are sane.",
  },
  powertrain: {
    title: "Powertrain",
    focus: "Drivetrain chain.",
    purpose: "Convert demand to wheel force.",
    figure: "Power flow.",
    check: "Implemented family matches the car.",
  },
};

const DEFAULT_KINEMATIC_CURVES = [
  { id: "bump_camber_deg", label: "Bump Camber", unit: "deg", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "Camber" },
  { id: "bump_toe_deg", label: "Bump Toe", unit: "deg", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "Toe" },
  { id: "bump_caster_deg", label: "Bump Caster", unit: "deg", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "Caster" },
  { id: "bump_kpi_deg", label: "Bump KPI", unit: "deg", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "Kingpin inclination" },
  { id: "bump_mech_trail_mm", label: "Bump Mechanical Trail", unit: "mm", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "Mechanical Trail" },
  { id: "bump_scrub_mm", label: "Bump Scrub Radius", unit: "mm", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "Scrub Radius" },
  { id: "bump_rc_y_mm", label: "Bump RC y-Position", unit: "mm", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "RC y-position" },
  { id: "bump_rc_z_mm", label: "Bump RC z-Position", unit: "mm", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "RC z-position" },
  { id: "roll_camber_deg", label: "Roll Camber", unit: "deg", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "Camber" },
  { id: "roll_toe_deg", label: "Roll Toe", unit: "deg", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "Toe" },
  { id: "roll_caster_deg", label: "Roll Caster", unit: "deg", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "Caster" },
  { id: "roll_kpi_deg", label: "Roll KPI", unit: "deg", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "Kingpin inclination" },
  { id: "roll_mech_trail_mm", label: "Roll Mechanical Trail", unit: "mm", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "Mechanical Trail" },
  { id: "roll_scrub_mm", label: "Roll Scrub Radius", unit: "mm", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "Scrub Radius" },
  { id: "roll_rc_y_mm", label: "Roll RC y-Position", unit: "mm", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "RC y-position" },
  { id: "roll_rc_z_mm", label: "Roll RC z-Position", unit: "mm", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "RC z-position" },
  { id: "bump_front_ic_y_mm", label: "Bump Front-View IC y", unit: "mm", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "Front-View IC y" },
  { id: "bump_front_ic_z_mm", label: "Bump Front-View IC z", unit: "mm", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "Front-View IC z" },
  { id: "bump_front_swing_arm_mm", label: "Bump Front-View Swing Arm", unit: "mm", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "Swing Arm Length" },
  { id: "bump_rc_height_mm", label: "Bump RC Height", unit: "mm", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "RC Height above Contact Patch" },
  { id: "bump_rc_migration_mm", label: "Bump RC Migration", unit: "mm", x_id: "jounce_mm", x_label: "Jounce", x_unit: "mm", y_label: "RC Migration" },
  { id: "roll_front_ic_y_mm", label: "Roll Front-View IC y", unit: "mm", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "Front-View IC y" },
  { id: "roll_front_ic_z_mm", label: "Roll Front-View IC z", unit: "mm", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "Front-View IC z" },
  { id: "roll_front_swing_arm_mm", label: "Roll Front-View Swing Arm", unit: "mm", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "Swing Arm Length" },
  { id: "roll_rc_height_mm", label: "Roll RC Height", unit: "mm", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "RC Height above Contact Patch" },
  { id: "roll_rc_migration_mm", label: "Roll RC Migration", unit: "mm", x_id: "roll_deg", x_label: "Roll", x_unit: "deg", y_label: "RC Migration" },
  { id: "steer_camber_deg", label: "Steer Camber", unit: "deg", x_id: "rack_mm", x_label: "Rack displacement", x_unit: "mm", y_label: "Camber" },
  { id: "steer_scrub_mm", label: "Steer Scrub Radius", unit: "mm", x_id: "rack_mm", x_label: "Rack displacement", x_unit: "mm", y_label: "Scrub Radius" },
  { id: "steer_mech_trail_mm", label: "Steer Mechanical Trail", unit: "mm", x_id: "rack_mm", x_label: "Rack displacement", x_unit: "mm", y_label: "Mechanical Trail" },
  { id: "steer_rc_y_mm", label: "Steer RC y-Position", unit: "mm", x_id: "rack_mm", x_label: "Rack displacement", x_unit: "mm", y_label: "RC y-position" },
  { id: "steer_rc_z_mm", label: "Steer RC z-Position", unit: "mm", x_id: "rack_mm", x_label: "Rack displacement", x_unit: "mm", y_label: "RC z-position" },
  { id: "steer_kpi_deg", label: "Steer KPI", unit: "deg", x_id: "rack_mm", x_label: "Rack displacement", x_unit: "mm", y_label: "Kingpin inclination" },
  { id: "steer_caster_deg", label: "Steer Caster", unit: "deg", x_id: "rack_mm", x_label: "Rack displacement", x_unit: "mm", y_label: "Caster" },
  { id: "steer_toe_deg", label: "Steer Toe", unit: "deg", x_id: "rack_mm", x_label: "Rack displacement", x_unit: "mm", y_label: "Toe" },
  { id: "steer_rc_height_mm", label: "Steer RC Height", unit: "mm", x_id: "rack_mm", x_label: "Rack displacement", x_unit: "mm", y_label: "RC Height above Contact Patch" },
];

async function api(path, options = {}) {
  const {activity = !/^\/api\/(status(?:\?|$)|jobs\/)/.test(path), ...fetchOptions} = options;
  const finish = activity && window.BobSimActivity
    ? window.BobSimActivity.begin(typeof activity === "string" ? activity : window.BobSimActivity.requestLabel(path, fetchOptions))
    : () => {};
  try {
    const response = await fetch(path, fetchOptions);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || response.statusText);
    return data;
  } finally { finish(); }
}

let tirePayloadGeneration = 0;

async function refreshTirePayload(vehicle = null, { showBusy = false } = {}) {
  const generation = ++tirePayloadGeneration;
  if (showBusy) {
    state.tirePayloadUpdating = true;
    renderTirActionState();
  }
  try {
    const payload = vehicle
      ? await api("/api/tires/eval", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ vehicle }),
      })
      : await api("/api/tires/eval");
    if (generation !== tirePayloadGeneration) return false;
    state.tirePayload = payload;
    syncTireCombinedFzFromPayload();
    syncTireLoadCamberFromPayload();
    return true;
  } catch (error) {
    if (generation !== tirePayloadGeneration) return false;
    if (!state.tirePayload) {
      state.tirePayload = { model: error.message, sides: [] };
      state.tireCombinedFzN = null;
    } else {
      state.tirePayload = { ...state.tirePayload, model: error.message };
    }
    return false;
  } finally {
    if (showBusy && generation === tirePayloadGeneration) {
      state.tirePayloadUpdating = false;
      renderTirActionState();
    }
  }
}

function queueTirePayloadRefresh() {
  ++tirePayloadGeneration;
  const requestId = state.tirePayloadRequestId + 1;
  state.tirePayloadRequestId = requestId;
  state.tirePayloadUpdating = true;
  renderTirActionState();
  window.clearTimeout(state.tirePayloadRefreshTimer);
  state.tirePayloadRefreshTimer = window.setTimeout(async () => {
    const vehicle = currentVehicleFormData();
    if (!vehicle) {
      if (requestId === state.tirePayloadRequestId) {
        state.tirePayloadUpdating = false;
        renderTirActionState();
      }
      return;
    }
    await refreshTirePayload(vehicle);
    if (requestId !== state.tirePayloadRequestId) return;
    state.tirePayloadUpdating = false;
    renderTirActionState();
    drawVehicleFromForm();
  }, 180);
}

async function refreshKinematicsPayload(vehicle = state.vehiclePayload?.data || {}) {
  const key = JSON.stringify(vehicle);
  if (!state.kinematicsInFlight && key === state.kinematicsLoadedKey
      && state.kinematicsPayload?.available && !state.kinematicsPayload.warnings?.length) {
    state.kinematicsStatus = "ready";
    return;
  }
  state.kinematicsPending = { key, vehicle: JSON.parse(key) };
  if (state.kinematicsInFlight) return state.kinematicsInFlight;
  state.kinematicsInFlight = (async () => {
    while (state.kinematicsPending) {
      const request = state.kinematicsPending;
      state.kinematicsPending = null;
      if (request.key === state.kinematicsLoadedKey && state.kinematicsPayload?.available && !state.kinematicsPayload.warnings?.length) continue;
      state.kinematicsStatus = state.kinematicsPayload ? "refreshing" : "loading";
      const status = document.getElementById("geometry-plot-status");
      if (status) status.textContent = " · Updating…";
      try {
        const payload = await api("/api/kinematics/curves", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ vehicle: request.vehicle }),
        });
        if (state.kinematicsPending && state.kinematicsPending.key !== request.key) continue;
        state.kinematicsPayload = payload;
        state.kinematicsLoadedKey = request.key;
        state.kinematicsStatus = "ready";
      } catch (error) {
        if (state.kinematicsPending && state.kinematicsPending.key !== request.key) continue;
        state.kinematicsPayload = { model: error.message, available: false, sweep_m: [], axles: {}, warnings: [error.message] };
        state.kinematicsStatus = "error";
      }
      if (status) status.textContent = state.kinematicsPayload?.warnings?.length
        ? ` · ${state.kinematicsPayload.warnings.join("; ")}` : " · Ready";
      // Paint as soon as KnC finishes, independently of slower tire diagnostics.
      if (isKinematicPlotArea()) {
        renderGeometryPlotControls();
        drawGeometryPlotPanel();
      }
    }
  })();
  try { await state.kinematicsInFlight; }
  finally { state.kinematicsInFlight = null; }
}

function queueKinematicsRefresh({ force = false } = {}) {
  window.clearTimeout(state.kinematicsRefreshTimer);
  if (!force && !isKinematicPlotArea()) return;
  state.kinematicsStatus = state.kinematicsPayload ? "refreshing" : "loading";
  state.kinematicsRefreshTimer = window.setTimeout(() => {
    refreshKinematicsPayload(currentVehicleFormData()).then(() => {
      if (isKinematicPlotArea()) {
        drawVehicleFromForm();
        renderGeometryPlotControls();
      }
    });
  }, 220);
}

async function refreshVehicleDiagnostics(vehicle = state.vehiclePayload?.data || {}) {
  ++tirePayloadGeneration;
  state.tirePayload = null;
  state.tirePayloadUpdating = false;
  window.clearTimeout(state.tirePayloadRefreshTimer);
  // Invalidate diagnostics after a vehicle change, but only calculate visible plots.
  await Promise.all([
    isTirePreviewArea() ? refreshTirePayload(vehicle) : Promise.resolve(),
    isKinematicPlotArea() ? refreshKinematicsPayload(vehicle) : Promise.resolve(),
  ]);
}

async function refreshTireTemplates() {
  try {
    state.tireTemplates = await api("/api/tires/templates");
  } catch (error) {
    state.tireTemplates = { templates: [], error: error.message };
  }
}

async function savedSimulationWorkspace(activity = true) {
  let workspace;
  let savedSettings;
  do {
    savedSettings = resultSettingsSave;
    await savedSettings;
    const studyId=window.BobSimStudies?.simulationScope();
    workspace = studyId ? await api("/api/simulations", {activity,method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"list",study_id:studyId})}) : await api("/api/simulations", {activity});
  } while (savedSettings !== resultSettingsSave);
  return workspace;
}

async function refreshSavedResults({activity = true} = {}) {
  const [workspace, resultsPayload] = await Promise.all([
    savedSimulationWorkspace(activity),
    api("/api/results", {activity}).catch(error => ({results: [], error: error.message})),
  ]);
  if (state.simulationWorkspace?.vehicle_key !== workspace.vehicle_key) {
    state.selectedSimulationId = null;
    state.simulationOverview = null;
    state.simModalOpen = false;
    state.simulationCatalogOpen = false;
    state.simConfigPayload = null;
    state.selectedVisualizationId = null;
    state.simulationGgvEditor = false;
    delete document.getElementById("replay-view").dataset.capture;
  }
  state.simulationWorkspace = workspace;
  state.savedResultsPayload = resultsPayload;
  const results = savedResults();
  if (!state.selectedVisualizationId && !results.some((result) => result.id === state.selectedResultId)) {
    state.selectedResultId = results[0]?.id || null;
  }
  const child = selectedSimulation()?.visualizations?.find(item => item.id === state.selectedVisualizationId);
  if (child) {
    const current = child.kind === "replay" ? document.getElementById("replay-view").dataset.capture : state.selectedResultId;
    const next = child.kind === "replay" ? child.run_id || `pending:${state.selectedSimulationId}` : child.run_id;
    if (current !== next) openSimulationVisualization(child);
  }
}

async function refreshResultSources() {
  try {
    const query = activeVehicleKey() ? `?vehicle_key=${encodeURIComponent(activeVehicleKey())}` : "";
    state.resultSourcesPayload = await api(`/api/results/sources${query}`);
  } catch (error) {
    state.resultSourcesPayload = { sources: [], error: error.message };
  }
  const sources = resultSources();
  if (!sources.some((source) => source.path === state.selectedResultSourcePath)) {
    state.selectedResultSourcePath = sources[0]?.path || null;
    state.resultSourceDetail = null;
    state.resultSelectedSignals = [];
    state.resultPlotPayload = null;
    state.resultBaselinePayload = null;
    state.resultComparison = null;
    state.resultComparisonMessage = "";
  }
}

async function refreshProcessingWorkflows() {
  try {
    const query = activeVehicleKey() ? `?vehicle_key=${encodeURIComponent(activeVehicleKey())}` : "";
    state.processingPayload = await api(`/api/processing/workflows${query}`);
  } catch (error) {
    state.processingPayload = { workflows: [], error: error.message };
  }
  const workflows = processingWorkflows();
  if (!workflows.some((workflow) => workflow.id === state.selectedProcessingWorkflowId)) {
    state.selectedProcessingWorkflowId = workflows[0]?.id || null;
  }
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmtBytes(value) {
  if (!Number.isFinite(value)) return "";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function standardWorkflows() {
  return (state.status?.workflows || []).filter((workflow) => ["standard", "response", "envelope", "lap", "track"].includes(workflow.group));
}

function activeVehicleWorkspace() {
  const current = state.vehiclePayload?.vehicle_workspace;
  const inspected = state.status?.vehicle_workspace;
  return current && (state.vehicleReadinessPending || current.key !== inspected?.key)
    ? current : inspected || current || {};
}

function activeVehicleKey() {
  return activeVehicleWorkspace().key || "";
}

function activeVehicleConfigReady() {
  const workspace = activeVehicleWorkspace();
  return Boolean(workspace.key && workspace.config?.exists);
}

function vehicleWorkspaceStatusLabel() {
  const workspace = activeVehicleWorkspace();
  if (!workspace.key) return "No vehicle config selected";
  return `Config ${workspace.key}`;
}

function studyWorkflows() {
  const studyGroups = new Set(STUDY_GROUPS.map((group) => group.id));
  return (state.status?.workflows || []).filter((workflow) => studyGroups.has(workflow.group));
}

function selectedWorkflow() {
  const workflows = standardWorkflows();
  return workflows.find((workflow) => workflow.id === state.selectedWorkflowId) || workflows[0] || null;
}

function savedResults() {
  return (state.savedResultsPayload?.results || []).filter(result => result.vehicle_key === activeVehicleKey());
}

function selectedSavedResult() {
  const results = savedResults();
  return results.find((result) => result.id === state.selectedResultId) || (state.selectedVisualizationId ? null : results[0]) || null;
}

function resultSources() {
  return state.resultSourcesPayload?.sources || [];
}

function processingWorkflows() {
  return state.processingPayload?.workflows || [];
}

function selectedProcessingWorkflow() {
  const workflows = processingWorkflows();
  return workflows.find((workflow) => workflow.id === state.selectedProcessingWorkflowId) || workflows[0] || null;
}

function selectedResultSource() {
  const child = selectedSimulation()?.visualizations?.find(item => item.id === state.selectedVisualizationId);
  if (["signals", "lap"].includes(child?.kind)) {
    return (selectedSavedResult()?.files || []).find(file => file.path === state.selectedResultSourcePath) || null;
  }
  const sources = resultSources();
  return sources.find((source) => source.path === state.selectedResultSourcePath) || sources[0] || null;
}

function boblibInitialized() {
  return Boolean(state.status?.repo?.boblib_package?.exists);
}

function externalToolchainAvailable() {
  return Boolean(state.status?.external_toolchain?.available);
}

function workflowAvailable(workflow) {
  return !state.vehicleReadinessPending && Boolean(workflow) && workflow.available !== false;
}

function workflowUnavailableMessage(workflow) {
  if (state.vehicleReadinessPending) return "Checking this vehicle’s simulation readiness…";
  return workflow?.unavailable_reason
    || state.status?.external_toolchain?.reason
    || "Simulation runner unavailable.";
}

function canRunStandardWorkflow(workflow = selectedWorkflow()) {
  if (!workflow || !activeVehicleConfigReady() || state.dirtyVehicle) return false;
  if (workflow.id === "lap-qss" && selectedSimulation() &&
      [selectedSimulation().ggv_input, selectedSimulation().racing_line_input].some(input => input?.status !== "Ready")) return false;
  return workflowAvailable(workflow);
}

function canSaveActiveResults() {
  const workflow = selectedWorkflow();
  return activeVehicleConfigReady() && Boolean(workflow?.outputs?.some((output) => output.exists)) && !state.savingResults;
}

function saveActiveResultsDisabledReason() {
  if (state.savingResults) return "Saving active simulation results";
  if (!activeVehicleConfigReady()) return "Save this vehicle config before storing results";
  const workflow = selectedWorkflow();
  if (!workflow) return "Select a simulation first";
  if (!workflow.outputs?.some((output) => output.exists)) return "Run a simulation before saving active results";
  return "Save active simulation results";
}

function selectedStudyWorkflow() {
  const workflows = studyWorkflows();
  const workflow = workflows.find((item) => item.id === state.selectedStudyWorkflowId) || workflows[0] || null;
  if (workflow && !state.selectedStudyWorkflowId) state.selectedStudyWorkflowId = workflow.id;
  return workflow;
}

function selectedWorkflowConfigId(workflow = selectedWorkflow()) {
  return workflow?.config_id || workflow?.id || "";
}

async function refreshSelectedSimConfig() {
  const workflow = selectedWorkflow();
  if (!workflow?.config_id) {
    state.simConfigPayload = null;
    state.cleanSimConfigSignature = "";
    state.dirtySimConfig = false;
    return;
  }
  state.loadingSimConfigFor = workflow.id;
  const payload = await api(`/api/configs/${encodeURIComponent(workflow.config_id)}`);
  state.simConfigPayload = payload;
  acceptCleanSimConfigPayload();
  state.loadingSimConfigFor = null;
}

function ensureSelectedSimConfigLoaded() {
  const workflow = selectedWorkflow();
  if (!workflow?.config_id || state.loadingSimConfigFor === workflow.id) return;
  if (state.simConfigPayload?.id === workflow.config_id) return;
  refreshSelectedSimConfig()
    .then(renderStandard)
    .catch((error) => {
      state.loadingSimConfigFor = null;
      state.simConfigPayload = null;
      renderStandard();
    });
}

async function refreshSelectedStudyConfig() {
  const workflow = selectedStudyWorkflow();
  if (!workflow?.config_id) {
    state.studyConfigPayload = null;
    state.studyConfigLibrary = null;
    state.cleanStudyConfigSignature = "";
    state.dirtyStudyConfig = false;
    return;
  }
  state.loadingStudyConfigFor = workflow.id;
  const [payload, library] = await Promise.all([
    api(`/api/configs/${encodeURIComponent(workflow.config_id)}`),
    api(`/api/sim-configs?workflow_id=${encodeURIComponent(workflow.id)}`),
  ]);
  state.studyConfigPayload = payload;
  state.studyConfigLibrary = library;
  state.selectedStudyConfigSource = library.sources?.[0]?.id || "";
  acceptCleanStudyConfigPayload();
  state.loadingStudyConfigFor = null;
}

function ensureSelectedStudyConfigLoaded() {
  const workflow = selectedStudyWorkflow();
  if (!workflow?.config_id || state.loadingStudyConfigFor === workflow.id) return;
  if (state.studyConfigPayload?.id === workflow.config_id) return;
  refreshSelectedStudyConfig()
    .then(renderStudies)
    .catch((error) => {
      state.loadingStudyConfigFor = null;
      state.studyConfigPayload = null;
      state.studyConfigLibrary = { sources: [], error: error.message };
      renderStudies();
    });
}

function configDataSignature(data) {
  return JSON.stringify(data ?? {});
}

function acceptCleanSimConfigPayload() {
  state.cleanSimConfigSignature = configDataSignature(state.simConfigPayload?.data || {});
  state.dirtySimConfig = false;
}

function acceptCleanStudyConfigPayload() {
  state.cleanStudyConfigSignature = configDataSignature(state.studyConfigPayload?.data || {});
  state.dirtyStudyConfig = false;
}

function activeVehicleName() {
  return state.vehiclePayload?.data?.vehicle?.name || "Active vehicle";
}

function setSaveStatus(message) {
  state.saveStatusMessage = message || "";
  const saveStatus = document.getElementById("save-status");
  if (saveStatus) {
    saveStatus.textContent = state.saveStatusMessage || (state.dirtyVehicle ? "Unsaved changes" : activeVehicleConfigReady() ? "Saved" : "Save to library");
  }
}

function activeArchitecture() {
  const architecture = state.vehiclePayload?.data?.architecture || {};
  return `${architecture.front || "front"} / ${architecture.rear || "rear"}`;
}

async function refresh() {
  const [status, library, templates, vehicle] = await Promise.all([
    api("/api/status"), api("/api/vehicles"), api("/api/vehicle-templates"), api("/api/configs/vehicle"),
  ]);
  state.status = status;
  state.vehicleReadinessPending = false;
  state.vehicleLibrary = library;
  state.vehicleTemplates = templates;
  state.vehiclePayload = vehicle;
  acceptCleanVehiclePayload();
  await Promise.all([refreshTireTemplates(), refreshSavedResults()]);
  if (!state.activeTir && state.tireTemplates?.templates?.length) {
    await loadTirTemplate(defaultTirTemplateName());
  }
  if (!state.selectedWorkflowId) {
    state.selectedWorkflowId = standardWorkflows()[0]?.id || null;
  }
  if (!state.selectedStudyWorkflowId) {
    state.selectedStudyWorkflowId = studyWorkflows()[0]?.id || null;
  }
  await refreshSelectedSimConfig();
  render();
  if (isTirePreviewArea() && !state.tirePayloadUpdating) queueTirePayloadRefresh();
}

let statusRefreshVersion = 0;
async function refreshStatus() {
  const version = ++statusRefreshVersion;
  const payload = await api("/api/status");
  if (version === statusRefreshVersion) {
    state.status = payload;
    state.vehicleReadinessPending = false;
  }
}

function render() {
  renderTopbar();
  renderThemeButton();
  renderVehicleControls();
  applySetupPaneWidth();
  renderMode();
  renderSetup();
  renderStandard();
  renderToolchainModal();
  renderStudies();
  renderRailActions();
  renderVehicleStartModal();
  renderArchitectureConnectionModal();
}

function modelicaDefinitionTitle(stack) {
  if (state.dirtyVehicle || state.vehicleDefinitionState === "invalid") {
    return "Save the vehicle before writing the vehicle definition to MBD";
  }
  if (stack.state === "error") return stack.error || "Vehicle definition status unavailable";
  if (state.vehicleDefinitionState === "pending") {
    return ["Vehicle definition is saved and ready to write to MBD", ...(stack.warnings || [])].join("\n");
  }
  if (stack.warnings?.length) return stack.warnings.join("\n");
  if (state.vehicleDefinitionState === "current") return "Vehicle definition is current in MBD";
  return "Save the vehicle before writing to MBD";
}

function modelicaDefinitionTone(stack) {
  if (!state.vehiclePayload) return "disabled";
  if (state.dirtyVehicle || state.vehicleDefinitionState === "invalid") return "error";
  if (stack.state === "error") return "error";
  if (stack.warnings?.length) return "warn";
  if (state.vehicleDefinitionState === "current") return "ok";
  return "warn";
}

function renderTopbar() {
  renderRunLog();
  const toolchainButton = document.getElementById("toolchain-settings-btn");
  if (toolchainButton) {
    const toolchain = openmodelicaToolchain();
    const stack = state.status?.modelica;
    const detail = stack && (stack.state === "error" || stack.warnings?.length)
      ? modelicaDefinitionTitle(stack) : "";
    toolchainButton.title = [toolchain.reason || "OpenModelica toolchain", detail].filter(Boolean).join("\n");
    toolchainButton.dataset.definition = stack ? modelicaDefinitionTone(stack) : "disabled";
  }
  renderRailActions();
}

function renderThemeButton() {
  const button = document.getElementById("theme-toggle-btn");
  button.textContent = state.dark ? "Switch to light theme" : "Switch to dark theme";
  button.title = `Current theme: ${state.dark ? "dark" : "light"}`;
}

function actionBusy(actionKey) {
  return Boolean(actionKey && state.busyAction === actionKey);
}

function startActionBusy() {
  return ["start-load", "start-create", "start-import"].includes(state.busyAction);
}

function actionButtonContent(label, busy) {
  return `${busy ? `<span class="action-spinner" aria-hidden="true"></span>` : ""}<span>${escapeHtml(label)}</span>`;
}

function setActionButton(button, { label, busy = false, busyLabel = label, disabled = false, title = "" }) {
  if (!button) return;
  button.innerHTML = actionButtonContent(busy ? busyLabel : label, busy);
  button.disabled = Boolean(disabled || busy);
  button.classList.toggle("is-loading", busy);
  button.setAttribute("aria-busy", busy ? "true" : "false");
  button.title = busy ? `${busyLabel} in progress.` : title;
}

function renderVehicleMenuActions() {
  const saveButton = document.getElementById("save-vehicle-btn");
  setActionButton(saveButton, {
    label: "Save As",
    busy: state.vehicleSaving && actionBusy("menu-save-vehicle"),
    busyLabel: "Saving",
    disabled: state.vehicleSaving || !state.vehiclePayload,
    title: state.vehicleSaving ? "Vehicle save in progress." : !state.vehiclePayload ? "No vehicle is loaded." : "",
  });
}

function renderBusyActionSurfaces() {
  renderRailActions();
  renderVehicleMenuActions();
  renderVehicleStartModal();
}

function renderVehicleControls() {
  const sensitivity = document.getElementById("rotation-sensitivity");
  const label = document.getElementById("rotation-sensitivity-value");
  if (!sensitivity || !label) return;
  sensitivity.value = String(state.rotationSensitivity);
  label.textContent = `${state.rotationSensitivity.toFixed(2).replace(/\.?0+$/, "")}x`;
}

function renderVehicleStartModal() {
  const modal = document.getElementById("vehicle-start-modal");
  if (!modal) return;
  const wasOpen = !modal.hidden;
  modal.hidden = !state.vehicleStartOpen;
  document.querySelector(".app-shell").inert = state.vehicleStartOpen;
  document.body.classList.toggle("vehicle-start-open", state.vehicleStartOpen);
  if (!state.vehicleStartOpen) {
    if (wasOpen) document.querySelector(".rail-item.active")?.focus();
    return;
  }
  modal.setAttribute("aria-busy", String(state.vehicleStartLoading));
  document.getElementById("start-loading").hidden = !state.vehicleStartLoading;
  const content = document.getElementById("start-content");
  content.hidden = state.vehicleStartLoading || state.vehicleStartLoadFailed;
  content.inert = content.hidden;
  const status = document.getElementById("start-status");
  status.textContent = state.vehicleStartError;
  status.hidden = !state.vehicleStartError;
  document.getElementById("start-retry-btn").hidden = !state.vehicleStartLoadFailed || state.vehicleStartLoading;
  document.getElementById("start-current-name").textContent = state.vehiclePayload
    ? activeVehicleName() : state.vehicleStartError ? "Vehicle unavailable" : "Loading vehicle…";

  const loadPicker = document.getElementById("start-load-picker");
  const templatePicker = document.getElementById("start-template-picker");
  const loadButton = document.getElementById("start-load-btn");
  const createButton = document.getElementById("start-create-btn");
  const importButton = document.getElementById("start-import-btn");
  const activeButton = document.getElementById("start-active-btn");
  const startBusy = startActionBusy();
  const loadSources = savedVehicleSources();
  if (loadPicker) {
    loadPicker.innerHTML = loadSources.length
      ? loadSources.map((vehicle) => `<option value="${escapeHtml(vehicle.id)}">Saved: ${escapeHtml(vehicle.label)}</option>`).join("")
      : `<option value="">No saved vehicles yet</option>`;
    loadPicker.disabled = startBusy;
  }
  setActionButton(loadButton, {
    label: "Load Vehicle",
    busy: actionBusy("start-load"),
    busyLabel: "Loading",
    disabled: !loadSources.length || startBusy,
    title: startBusy ? "A vehicle is being opened or imported." : !loadSources.length ? "No saved vehicles are available." : "",
  });

  const templates = state.vehicleTemplates?.templates || [];
  if (templatePicker) {
    templatePicker.innerHTML = templates.map((template) => `
      <option value="${escapeHtml(template.id)}">${escapeHtml(templateArchitectureLabel(template))}</option>
    `).join("");
    templatePicker.disabled = startBusy;
  }
  setActionButton(createButton, {
    label: "Create Vehicle",
    busy: actionBusy("start-create"),
    busyLabel: "Creating",
    disabled: !templates.length || startBusy,
    title: startBusy ? "A vehicle is being opened or imported." : !templates.length ? "No vehicle templates are available." : "",
  });
  const nameInput = document.getElementById("start-vehicle-name");
  if (nameInput && !nameInput.value) nameInput.value = nextVehicleName();
  if (nameInput) nameInput.disabled = startBusy;
  setActionButton(importButton, {
    label: "Import vehicle YAML",
    busy: actionBusy("start-import"),
    busyLabel: "Importing",
    disabled: startBusy,
    title: startBusy ? "A vehicle is being opened or imported." : "",
  });
  setActionButton(activeButton, {
    label: "Open vehicle",
    disabled: startBusy || !state.vehiclePayload,
    title: startBusy ? "A vehicle is being opened or imported." : !state.vehiclePayload ? "No vehicle is loaded." : "",
  });
}

function vehicleLoadSources() {
  return (state.vehicleLibrary?.vehicles || []).filter((vehicle) => vehicle.type !== "template");
}

function savedVehicleSources() {
  return (state.vehicleLibrary?.vehicles || []).filter((vehicle) => vehicle.type === "saved");
}

function nextVehicleName() {
  const count = (state.vehicleLibrary?.vehicles || []).filter((vehicle) => vehicle.type === "saved").length;
  return count ? `Vehicle ${count + 1}` : "New Vehicle";
}

function clamp(value, min, max) {
  if (max < min) return min;
  return Math.min(max, Math.max(min, value));
}

function finiteRange(values, { positive = false } = {}) {
  let min = Infinity;
  let max = -Infinity;
  let count = 0;
  (values || []).forEach((value) => {
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return;
    if (positive && numeric <= 0) return;
    min = Math.min(min, numeric);
    max = Math.max(max, numeric);
    count += 1;
  });
  return count ? { min, max, count } : null;
}

function finiteMax(values, fallback = 0) {
  const range = finiteRange(values);
  return range ? range.max : fallback;
}

function setupPaneBounds() {
  const workspace = document.querySelector(".setup-workspace");
  const width = workspace?.getBoundingClientRect().width || 0;
  const maxByViewport = width > 0 ? width - MIN_VISUAL_PANE_WIDTH : MAX_SETUP_PANE_WIDTH;
  const max = Math.max(
    MIN_SETUP_PANE_WIDTH,
    Math.min(MAX_SETUP_PANE_WIDTH, maxByViewport),
  );
  return { min: MIN_SETUP_PANE_WIDTH, max };
}

function setSetupPaneWidth(width, { persist = false, redraw = true } = {}) {
  const { min, max } = setupPaneBounds();
  const clamped = clamp(Number(width) || DEFAULT_SETUP_PANE_WIDTH, min, max);
  state.setupPaneWidth = clamped;
  applySetupPaneWidth(clamped, min, max);
  if (persist) localStorage.setItem("bobsim-setup-pane-width", String(Math.round(clamped)));
  if (redraw) requestAnimationFrame(drawVehicleFromForm);
}

function applySetupPaneWidth(width = state.setupPaneWidth, min, max) {
  const workspace = document.querySelector(".setup-workspace");
  if (!workspace) return;
  const bounds = min === undefined || max === undefined ? setupPaneBounds() : { min, max };
  const clamped = clamp(Number(width) || DEFAULT_SETUP_PANE_WIDTH, bounds.min, bounds.max);
  workspace.style.setProperty("--setup-pane-width", `${Math.round(clamped)}px`);
  const splitter = document.getElementById("setup-splitter");
  if (splitter) {
    splitter.setAttribute("aria-valuemin", String(Math.round(bounds.min)));
    splitter.setAttribute("aria-valuemax", String(Math.round(bounds.max)));
    splitter.setAttribute("aria-valuenow", String(Math.round(clamped)));
  }
}

function standardWorkflowLockedMessage(workflow = selectedWorkflow()) {
  if (!activeVehicleConfigReady()) return "Save this vehicle to your library first.";
  if (state.dirtyVehicle) return "Save your vehicle changes first.";
  if (workflow?.id === "lap-qss" && selectedSimulation()) {
    const blocked = [selectedSimulation().ggv_input, selectedSimulation().racing_line_input].find(input => input?.status !== "Ready");
    if (blocked) return blocked.message;
    if (!selectedSimulation().ggv_input || !selectedSimulation().racing_line_input) return "Connect GGV and racing-line results.";
  }
  if (!workflowAvailable(workflow)) return workflowUnavailableMessage(workflow);
  return "";
}

function renderMode() {
  document.getElementById("setup-view").classList.toggle("architecture-view", state.view === "architecture");
  renderSimulationWorkspace();
  document.querySelectorAll(".rail-item").forEach((button) => {
    const active = window.BobSimStudies?.docked() ? button.dataset.view === "study" : button.dataset.view === state.view || (button.dataset.view === "study" && ["standard", "replay", "studies"].includes(state.view));
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  document.querySelectorAll(".screen").forEach((screen) => {
    screen.classList.toggle("active", screen.id === `${state.view}-view` || (screen.id === "study-view" && window.BobSimStudies?.docked()) || (screen.id === "setup-view" && state.view === "architecture") || (screen.id === "standard-view" && ["replay", "studies"].includes(state.view)));
  });
  document.dispatchEvent(new Event("bobsim-view-change"));
}

function renderRailActions() {
  const primary = document.getElementById("rail-primary-btn");
  const secondary = document.getElementById("rail-secondary-btn");
  if (["architecture", "setup"].includes(state.view)) {
    secondary.classList.add("ghost-button");
    secondary.classList.remove("run-button");
    const needsVehicleConfig = !activeVehicleConfigReady();
    const canSaveVehicle = Boolean(state.vehiclePayload) && (state.dirtyVehicle || needsVehicleConfig);
    setActionButton(primary, {
      label: window.BobSimStudies?.editingVehicle() ? "Save study vehicle" : "Save Vehicle",
      busy: state.vehicleSaving && actionBusy("rail-save-vehicle"),
      busyLabel: "Saving",
      disabled: !canSaveVehicle || state.vehicleSaving,
      title: state.vehicleSaving ? "Vehicle save in progress."
        : !state.vehiclePayload ? "No vehicle is loaded."
        : state.dirtyVehicle
        ? "Save active vehicle edits and update the saved config"
        : needsVehicleConfig
        ? "Save this vehicle config"
        : "Vehicle has no unsaved edits",
    });
    setActionButton(secondary, {
      label: "Simulation binaries",
      busy: false,
      disabled: !state.vehiclePayload,
      title: "Select an architecture and build or reuse its native binaries",
    });
    return;
  }
  secondary.classList.add("ghost-button");
  secondary.classList.remove("run-button");
  if (state.view === "studies") {
    setActionButton(primary, {
      label: "Refresh Archive",
      busy: false,
      disabled: false,
      title: "Refresh local simulation archive",
    });
  } else {
    const workflow = selectedWorkflow();
    setActionButton(primary, {
      label: "Configure Simulation",
      disabled: !canRunStandardWorkflow(workflow),
      title: canRunStandardWorkflow(workflow) ? "" : standardWorkflowLockedMessage(workflow),
    });
  }
  setActionButton(secondary, {
    label: "Back to Vehicle",
  });
}

function renderSetup() {
  const studyReturn=document.getElementById("study-setup-return");
  const studyVehicle=window.BobSimStudies?.editingVehicle();
  studyReturn.hidden=!studyVehicle;
  studyReturn.title=studyVehicle ? `Editing study vehicle: ${studyVehicle.name}` : '';
  studyReturn.onclick=async()=>{
    if(!await saveVehicleEdits({successMessage:'Study vehicle saved'}))return;
    window.BobSimStudies.clearVehicle();setView('study');
  };
  renderVehicleLibrary();
  renderVehicleEditor();
  renderRailActions();
  renderVehiclePreview(state.vehiclePayload?.data || {});
  if (state.view === "setup" && isKinematicPlotArea()) queueKinematicsRefresh();
}

function renderVehicleLibrary() {
  const picker = document.getElementById("vehicle-library-picker");
  const vehicles = vehicleLoadSources();
  if (!vehicles.some((vehicle) => vehicle.id === state.selectedVehicleSource)) {
    state.selectedVehicleSource = "active";
  }
  picker.innerHTML = vehicles.map((vehicle) => {
    const selected = vehicle.id === state.selectedVehicleSource ? " selected" : "";
    const prefix = vehicle.type === "saved" ? "Saved" : "Active";
    return `<option value="${escapeHtml(vehicle.id)}"${selected}>${prefix}: ${escapeHtml(vehicle.label)}</option>`;
  }).join("");
  const saveName = document.getElementById("save-vehicle-name");
  if (saveName && !saveName.value) saveName.value = activeVehicleName();
  syncVehicleLibraryActions();
  renderVehicleMenuActions();
}

function openVehicleStartModal() {
  state.vehicleStartOpen = true;
  state.vehicleStartError = "";
  document.querySelectorAll(".model-menu[open]").forEach((menu) => { menu.open = false; });
  renderVehicleStartModal();
  document.getElementById("start-active-btn").focus();
}

function selectedVehicleLibraryItem() {
  const picker = document.getElementById("vehicle-library-picker");
  const sourceId = picker?.value || state.selectedVehicleSource;
  return (state.vehicleLibrary?.vehicles || []).find((vehicle) => vehicle.id === sourceId) || null;
}

function syncVehicleLibraryActions() {
  const picker = document.getElementById("vehicle-library-picker");
  if (picker) state.selectedVehicleSource = picker.value || state.selectedVehicleSource;
  const selected = selectedVehicleLibraryItem();
  const deleteButton = document.getElementById("delete-vehicle-btn");
  if (!deleteButton) return;
  const canDelete = selected?.type === "saved";
  deleteButton.hidden = !canDelete;
  deleteButton.disabled = !canDelete;
  deleteButton.title = canDelete
    ? "Delete this saved vehicle config"
    : "Only saved vehicle configs can be deleted";
  renderVehicleMenuActions();
}

function renderVehicleEditor() {
  if (!state.vehiclePayload) return;
  document.getElementById("config-path").textContent = state.vehiclePayload.path;
  document.getElementById("config-text").value = state.vehiclePayload.raw;
  setSaveStatus(state.saveStatusMessage);

  const form = document.getElementById("config-form");
  const areas = buildParameterAreas(state.vehiclePayload.fields || []);
  const areaIds = areas.map((area) => area.id);
  if (!areaIds.includes(state.activeParamGroup)) state.activeParamGroup = areaIds[0] || null;
  renderSetupFocus();
  if (state.view === "architecture") state.activeParamGroup = "vehicle";
  else if (state.activeParamGroup === "vehicle") state.activeParamGroup = "hardpoints";
  renderParameterTabs(areas.filter((area) => state.view === "architecture" ? area.id === "vehicle" : area.id !== "vehicle"));
  form.innerHTML = areas.map((area) => `
    <section class="config-section ${area.id === state.activeParamGroup ? "active" : ""}" data-param-group="${escapeHtml(area.id)}">
      ${parameterAreaFields(area)}
    </section>
  `).join("");
  form.onpointerdown = (event) => cacheUndoBaseline(event.target);
  form.onkeydown = (event) => {
    if (!event.repeat && ["Enter", " "].includes(event.key)) cacheUndoBaseline(event.target);
  };
  form.oninput = (event) => {
    if (!event.target.closest("[data-tir-tools], [data-tire-load-controls], [data-setup-filter]")) {
      commitUndoBaseline("input");
      markVehicleDirty(event.target);
    }
  };
  form.onchange = (event) => {
    if (!event.target.closest("[data-tir-tools], [data-tire-load-controls], [data-setup-filter]")) {
      if (!event.target.matches?.("input[type='text'], input[type='number'], textarea")) {
        commitUndoBaseline("change");
      }
      markVehicleDirty(event.target);
    }
  };
  form.onclick = handleArrayEditorClick;
  wireArchitectureTools();
  wireTireTabs();
  wireSuspensionSelection();
  wireTireAssignments();
  wireTireLoadControls();
  wirePowertrainSubsystems();
  wireAeroControls();
  wireTireTools();
  wireTirParameterFields();
  wireFieldSubsections();
  wireVehicleComponentEditors();
  applyArchitectureVisibility();
  syncArchitectureDependentControls();
  renderParameterTabCanvases();
}

function wireFieldSubsections() {
  document.querySelectorAll(".field-subsection").forEach((section) => {
    section.classList.add("expanded");
  });
}

function setupGuide(areaId = state.activeParamGroup) {
  const area = PARAMETER_AREAS.find((item) => item.id === areaId) || PARAMETER_AREAS[0];
  const config = SETUP_GUIDE[area.id] || {};
  return {
    id: area.id,
    step: PARAMETER_AREAS.findIndex((item) => item.id === area.id) + 1,
    total: PARAMETER_AREAS.length,
    title: config.title || area.label,
    focus: config.focus || "",
    purpose: config.purpose || "",
    figure: config.figure || "",
    check: config.check || "",
  };
}

function renderSetupFocus() {
  const guide = setupGuide();
  document.getElementById("setup-focus").textContent = state.view === "architecture" ? "Vehicle architecture" : "Vehicle setup";
  const nameInput = document.getElementById("vehicle-name-input");
  const studyVehicle=window.BobSimStudies?.editingVehicle();
  if(nameInput){
    nameInput.readOnly=Boolean(studyVehicle);
    nameInput.setAttribute('aria-label',studyVehicle?'Study vehicle':'Vehicle name');
    if(document.activeElement!==nameInput)nameInput.value=studyVehicle?.name||activeVehicleName();
  }
  if(studyVehicle)document.getElementById("setup-focus").textContent='Study snapshot · Changes save to '+studyVehicle.name;
  document.getElementById("vehicle-preview-title").textContent = guide.figure.replace(/\.$/, "");
  document.getElementById("editor-title").textContent = guide.title;
  renderWorkflowGuide(guide);
}

function setupAreas() {
  const areas = state.vehiclePayload?.fields ? buildParameterAreas(state.vehiclePayload.fields) : PARAMETER_AREAS;
  return areas.filter((area) => state.view === "architecture" ? area.id === "vehicle" : area.id !== "vehicle");
}

function activeParameterIndex(areas = setupAreas()) {
  const index = areas.findIndex((area) => area.id === state.activeParamGroup);
  return index >= 0 ? index : 0;
}

function navigateParameterStep(delta) {
  const areas = setupAreas();
  const index = activeParameterIndex(areas);
  const target = areas[index + delta];
  if (target) activateParameterGroup(target.id);
}

function handleSetupStageKeys(event) {
  if (state.view !== "setup") return;
  if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  if (isTextEntryTarget(event.target) || event.target?.closest?.("#setup-splitter")) return;
  if (state.architectureModalOpen || state.vehicleStartOpen || document.querySelector(".model-menu[open]")) return;
  event.preventDefault();
  navigateParameterStep(event.key === "ArrowRight" ? 1 : -1);
}

function renderWorkflowGuide(guide = setupGuide()) {
  const panel = document.getElementById("workflow-guide");
  if (!panel) return;
  panel.innerHTML = `
    <div class="guide-row"><span>Why</span><strong>${escapeHtml(guide.purpose || guide.focus)}</strong></div>
    <div class="guide-row"><span>View</span><strong>${escapeHtml(guide.figure || "")}</strong></div>
    <div class="guide-row"><span>Check</span><strong>${escapeHtml(guide.check || "")}</strong></div>
    ${docsLink(sectionDocsUrl(SETUP_DOC_TOPICS[guide.id] || "architecture"))}
  `;
  panel.hidden = !state.referenceOpen;
  const button = document.getElementById("reference-toggle-btn");
  if (button) {
    button.innerHTML = infoIcon();
    button.setAttribute("aria-label", "Section information");
    button.setAttribute("aria-expanded", String(state.referenceOpen));
    button.classList.toggle("active", state.referenceOpen);
  }
}

function cloneData(data) {
  if (data === undefined) return undefined;
  return JSON.parse(JSON.stringify(data));
}

function vehicleDataSignature(data) {
  return JSON.stringify(data ?? {});
}

function acceptCleanVehiclePayload({ resetUndo = true, definitionState = "pending" } = {}) {
  state.cleanVehicleSignature = vehicleDataSignature(state.vehiclePayload?.data || {});
  state.dirtyVehicle = false;
  state.vehicleDefinitionState = definitionState;
  state.pendingUndoSnapshot = null;
  if (resetUndo) {
    state.undoStack = [];
    state.redoStack = [];
  }
}

function snapshotVehicleState(label = "") {
  if (!state.vehiclePayload) return null;
  const data = currentVehicleFormData();
  if (!data) return null;
  return {
    activeParamGroup: state.activeParamGroup,
    geometrySelectedPointId: state.geometrySelectedPointId,
    geometryAxis: state.geometryAxis,
    label,
    data: cloneData(data),
  };
}

function pushUndoSnapshot(snapshot = snapshotVehicleState()) {
  if (state.suppressUndo || !snapshot?.data) return;
  const signature = vehicleDataSignature(snapshot.data);
  const last = state.undoStack[state.undoStack.length - 1];
  if (last && vehicleDataSignature(last.data) === signature) return;
  state.undoStack.push(snapshot);
  if (state.undoStack.length > MAX_UNDO_STEPS) state.undoStack.shift();
}

function cacheUndoBaseline(target) {
  if (state.suppressUndo || !isUndoableVehicleTarget(target)) return;
  state.pendingUndoSnapshot = snapshotVehicleState("edit");
}

function commitUndoBaseline(label = "edit") {
  if (state.suppressUndo) return;
  pushUndoSnapshot(state.pendingUndoSnapshot || snapshotVehicleState(label));
  state.pendingUndoSnapshot = snapshotVehicleState(label);
}

function isUndoableVehicleTarget(target) {
  return Boolean(target?.closest?.("#config-form [data-config-path], #config-form [data-array-path]"));
}

function shouldUseNativeUndo(event) {
  const editable = event.target?.closest?.("textarea, input:not([type='checkbox']), [contenteditable='true']");
  return Boolean(editable && !editable.closest("#config-form, #geometry-point-editor, #vehicle-name-input"));
}

function updateDirtyState() {
  const data = currentVehicleFormData();
  const signature = data ? vehicleDataSignature(data) : "";
  if (!state.suppressUndo && signature !== vehicleDataSignature(state.vehiclePayload?.data)) state.redoStack = [];
  state.dirtyVehicle = Boolean(signature && signature !== state.cleanVehicleSignature);
  if (state.dirtyVehicle) state.vehicleDefinitionState = "invalid";
  else if (state.vehicleDefinitionState === "invalid") state.vehicleDefinitionState = "pending";
  state.saveStatusMessage = "";
  setSaveStatus("");
  renderMode();
  renderRailActions();
  renderRailActions();
}

function applyVehicleDataToPayload(data) {
  if (!state.vehiclePayload) return;
  const nextData = cloneData(data);
  state.vehiclePayload = {
    ...state.vehiclePayload,
    data: nextData,
    fields: (state.vehiclePayload.fields || []).map((field) => {
      const value = nestedValue(nextData, field.path || []);
      return {
        ...field,
        value: cloneData(value),
        array_shape: Array.isArray(value) ? valueArrayShape(value) : field.array_shape,
      };
    }),
  };
}

function valueArrayShape(value) {
  if (!Array.isArray(value)) return [];
  if (!value.length || !Array.isArray(value[0])) return [value.length];
  return [value.length, Math.max(0, ...value.map((row) => Array.isArray(row) ? row.length : 0))];
}

function restoreVehicleEdit(source, destination) {
  const current = snapshotVehicleState();
  if (!current) return false;
  let snapshot = source.pop();
  while (snapshot && vehicleDataSignature(snapshot.data) === vehicleDataSignature(current.data)) snapshot = source.pop();
  if (!snapshot) return false;
  destination.push(current);
  state.suppressUndo = true;
  applyVehicleDataToPayload(snapshot.data);
  state.activeParamGroup = snapshot.activeParamGroup || state.activeParamGroup;
  state.geometrySelectedPointId = snapshot.geometrySelectedPointId || null;
  state.geometryAxis = snapshot.geometryAxis || state.geometryAxis;
  state.pendingUndoSnapshot = null;
  state.dirtyVehicle = vehicleDataSignature(snapshot.data) !== state.cleanVehicleSignature;
  if (state.dirtyVehicle) state.vehicleDefinitionState = "invalid";
  else if (state.vehicleDefinitionState === "invalid") state.vehicleDefinitionState = "pending";
  renderSetup();
  state.suppressUndo = false;
  if (isTirePreviewArea()) queueTirePayloadRefresh();
  queueKinematicsRefresh();
  return true;
}

function undoVehicleEdit() {
  return restoreVehicleEdit(state.undoStack, state.redoStack);
}

function redoVehicleEdit() {
  return restoreVehicleEdit(state.redoStack, state.undoStack);
}

function handleUndoShortcut(event) {
  if (!(event.ctrlKey || event.metaKey) || event.altKey || event.key.toLowerCase() !== "z") return;
  if (shouldUseNativeUndo(event)) return;
  if (!["architecture", "setup"].includes(state.view) || document.querySelector('[role="dialog"]:not([hidden]), dialog[open]')) return;
  event.preventDefault();
  if (event.shiftKey) redoVehicleEdit();
  else undoVehicleEdit();
}

function markVehicleDirty(target = null) {
  updateDirtyState();
  const data = currentVehicleFormData();
  if (data) applyVehicleDataToPayload(data);
  applyArchitectureVisibility();
  syncArchitectureDependentControls();
  renderArchitectureConnectionModal();
  drawVehicleFromForm();
  renderParameterTabCanvases();
  if (!isTireSetupFieldTarget(target)) queueKinematicsRefresh();
  if (isTirePayloadRefreshTarget(target)) queueTirePayloadRefresh();
}

function configPathFromTarget(target) {
  if (!target?.dataset?.configPath) return null;
  try {
    const path = JSON.parse(target.dataset.configPath);
    return Array.isArray(path) ? path : null;
  } catch {
    return null;
  }
}

function isTireSetupFieldTarget(target) {
  const path = configPathFromTarget(target);
  if (!path) return false;
  return ["front", "rear"].includes(path[0]) && (
    path[1] === "tire"
    || isTireAlignmentFieldTarget(target)
  );
}

function isTireAlignmentFieldTarget(target) {
  const path = configPathFromTarget(target);
  return Boolean(
    path
    && ["front", "rear"].includes(path[0])
    && path[1] === "wheel"
    && TIRE_LIVE_WHEEL_FIELDS.has(path[2]),
  );
}

function isTirePayloadRefreshTarget(target) {
  const path = configPathFromTarget(target);
  return Boolean(path && ["front", "rear"].includes(path[0]) && (
    path[1] === "tire"
    || isTireAlignmentFieldTarget(target)
  ));
}

function buildParameterAreas(fields) {
  const buckets = Object.fromEntries(PARAMETER_AREAS.map((area) => [area.id, []]));
  fields.filter((field) => !field.disabled).forEach((field) => {
    buckets[parameterAreaForField(field)].push(field);
  });
  return PARAMETER_AREAS
    .map((area) => ({ ...area, fields: buckets[area.id] || [] }))
    .filter((area) => area.always || area.fields.length);
}

function parameterAreaForField(field) {
  const path = fieldPathString(field);
  const group = String(field.group || "").toLowerCase();
  const label = String(field.label || "").toLowerCase();
  if (path.includes(".wheel_compliance.")) return "suspension";
  if (path.startsWith("native.")) return "powertrain";
  if (path.startsWith("architecture.")) return "vehicle";
  if (path.startsWith("aero.")) return "aero";
  if (path === "body.torsional_stiff_n_m_per_rad") return "suspension";
  if (/^(front|rear)\.tire\.vertical_(stiffness_n_per_m|damping_n_s_per_m)$/.test(path)) return "suspension";
  if (path.startsWith("brake.")) return "powertrain";
  if (fieldMatchesPowertrain(path, group, label)) return "powertrain";
  if (
    path.includes(".wheel.")
    || path.includes(".tire.")
    || group.includes("wheel")
    || label.includes("tire")
  ) {
    return "tires";
  }
  if (fieldMatchesCompliance(path, group, label)) return "compliances";
  if (path.includes("mass") || path.includes("inertia")) return "mass";
  if (fieldMatchesArchitectureSetup(path)) return "vehicle";
  if (fieldMatchesGeometry(path, field)) return "hardpoints";
  if (fieldMatchesSuspensionSetup(path, label)) return "suspension";
  if (
    path.includes(".suspension.")
    || path.includes(".steering.")
    || group.includes("hardpoint")
  ) {
    return "hardpoints";
  }
  return "vehicle";
}

function fieldPathString(field) {
  return (field.path || []).join(".").toLowerCase();
}

function fieldMatchesPowertrain(path, group, label) {
  const combined = `${path} ${group} ${label}`;
  return [
    "powertrain",
    "drivetrain",
    "motor",
    "battery",
    "inverter",
    "differential",
    "drive_distribution",
    "brake_distribution",
    "drive_power",
    "drive_force",
    "brake_force",
  ].some((token) => combined.includes(token));
}

function fieldMatchesGeometry(path, field) {
  const isVector = Array.isArray(field.array_shape) && field.array_shape.length === 1 && field.array_shape[0] === 3;
  if (!isVector) return false;
  return path.includes(".suspension.")
    || path.includes(".steering.")
    || (
      path.includes(".actuation.")
      && (path.endsWith("_m") || path.includes("pickups_m") || path.endsWith(".axis"))
    );
}

function fieldMatchesArchitectureSetup(path) {
  return path.endsWith(".actuation.rod_to")
    || path.endsWith(".actuation.bellcrank.order");
}

function fieldMatchesSuspensionSetup(path, label) {
  return path.endsWith(".actuation.shock.damper_model")
    || path.endsWith(".actuation.shock.dyno_reference")
    || path.endsWith(".actuation.shock.spring_table.table")
    || path.endsWith(".actuation.shock.free_length_m")
    || path.endsWith(".actuation.shock.damper_table.table")
    || path.endsWith(".actuation.stabar.rate_n_m_per_rad")
    || label.includes("spring")
    || label.includes("damper");
}

function fieldMatchesCompliance(path, group, label) {
  return path.startsWith("body.")
    || path.includes(".compliance")
    || path.includes("torsional_stiff")
    || group.includes("compliance")
    || label.includes("compliance")
    || label.includes("torsional stiffness");
}

function parameterAreaFields(area) {
  if (area.id === "vehicle") {
    const identity = area.fields.filter((field) => fieldPathString(field) === "vehicle.name");
    const details = area.fields.filter((field) => fieldPathString(field) === "vehicle.version");
    const fields = area.fields.filter((field) => !isArchitectureField(field) && !isArchitectureVisualOnlyField(field) && !isArchitectureRodTarget(field) && !fieldPathString(field).startsWith("vehicle."));
    return `${identity.map((field) => `<div hidden>${fieldControl(field)}</div>`).join("")}${architectureToolsHtml(area.fields)}${fieldGroupSections(fields, area.id)}${details.map(fieldControl).join("")}`;
  }
  if (["hardpoints", "mass"].includes(area.id)) return vehicleComponentEditorHtml(area);
  if (area.id === "suspension") {
    const chassis = area.fields.filter((field) => field.path?.[0] === "body");
    const suspension = area.fields.filter(field => !chassis.includes(field));
    return fieldGroupSections(suspension, area.id)
      + (chassis.length ? `<section class="setup-rates"><h3>Chassis torsion</h3>${chassis.map(fieldControl).join("")}</section>` : "");
  }
  if (area.id === "tires") return tireSectionHtml(area);
  if (area.id === "powertrain") return fieldGroupSections(area.fields.filter((field) => field.path?.[0] === "native"), area.id) + powertrainSectionHtml(area);
  if (area.id === "aero") return aeroSectionHtml(area);
  const extra = area.id === "tires"
    ? tireToolsHtml()
    : area.id === "vehicle"
      ? architectureToolsHtml(area.fields)
      : area.id === "powertrain"
        ? powertrainToolsHtml()
        : "";
  const fields = area.id === "vehicle"
    ? area.fields.filter((field) => !isArchitectureField(field) && !isArchitectureVisualOnlyField(field) && !isArchitectureRodTarget(field))
    : area.fields;
  if (!fields.length) {
    return `${extra}<div class="area-empty">${escapeHtml(emptyAreaCopy(area.id))}</div>`;
  }
  return `${extra}${fieldGroupSections(fields, area.id)}`;
}

function vehicleFieldComponent(field, areaId) {
  const path = field.path || [];
  if (areaId === "mass") {
    if (path[0] === "sprung_mass" || path[0] === "body") return { key: "body", group: "Vehicle", label: "Body" };
    if (path[0] === "driver_mass") return { key: "driver", group: "Vehicle", label: "Driver" };
    return { key: path.slice(0, 3).join("."), group: `${humanizeToken(path[0])} suspension`, label: humanizeToken(path[2] || path[0]) };
  }
  let component = path[1];
  if (component === "suspension") {
    component = path[2]?.startsWith("upper_") ? "Upper wishbone"
      : path[2]?.startsWith("lower_") ? "Lower wishbone"
        : path[2]?.startsWith("tie_") ? "Steering" : "Wheel center";
  } else if (component === "actuation") {
    component = path[2] === "rod_mount_m" ? "Rod" : humanizeToken(path[2]);
  } else if (component === "wheel") component = "Alignment";
  else component = humanizeToken(component || "Geometry");
  return { key: `${path[0]}.${component}`, group: humanizeToken(path[0]), label: component };
}

function vehicleComponentEditorHtml(area) {
  const components = new Map();
  area.fields.forEach((field) => {
    const component = vehicleFieldComponent(field, area.id);
    if (!components.has(component.key)) components.set(component.key, { ...component, fields: [] });
    components.get(component.key).fields.push(field);
  });
  const entries = [...components.values()];
  if (area.id === "mass") entries.sort((a, b) => {
    const order = (key) => key === "body" ? 0 : key === "driver" ? 1 : 2;
    return order(a.key) - order(b.key);
  });
  state.vehicleComponentSelection ||= {};
  const selected = entries.find((entry) => entry.key === state.vehicleComponentSelection[area.id]) || entries[0];
  state.vehicleComponentSelection[area.id] = selected?.key;
  const groups = [...new Set(entries.map((entry) => entry.group))];
  return `<div class="vehicle-component-editor" data-component-editor="${area.id}">
    ${area.id === "mass" ? '<div class="vehicle-mass-summary" data-mass-summary></div>' : ""}
    <div class="component-editor-selectors${area.id === "mass" ? " mass-component-selector" : ""}" data-setup-filter>
      ${area.id === "mass" ? "" : `<div class="form-field"><div class="field-heading"><label for="${area.id}-assembly">${area.id === "mass" ? "Assembly" : "Axle"}</label></div><select id="${area.id}-assembly" data-component-group aria-label="${area.id === "mass" ? "Mass assembly" : "Geometry axle"}">
        ${groups.map((group) => `<option${group === selected?.group ? " selected" : ""}>${escapeHtml(group)}</option>`).join("")}
      </select></div>`}
      <div class="form-field"><div class="field-heading"><label for="${area.id}-component">Component</label>${area.id === "hardpoints" ? infoHint("Geometry controls and coordinates", [["Move point", "Drag along the highlighted axis"], ["Change axis", "Tab"], ["Deselect", "Esc or click empty space"], ["Rotate / pan", "Drag empty space / Ctrl-drag"], ["Undo / redo", "Ctrl/Cmd+Z / Ctrl/Cmd+Shift+Z"], ["Coordinates", "+X forward, +Y left, +Z up"], ["Mirroring", "Left-side points define the right side"]], sectionDocsUrl("geometry")) : ""}</div><select id="${area.id}-component" data-component-select aria-label="${area.id === "mass" ? "Mass component" : "Geometry component"}">
        ${entries.map((entry) => `<option value="${escapeHtml(entry.key)}" data-component-group-name="${escapeHtml(entry.group)}"${entry.key === selected?.key ? " selected" : ""}>${escapeHtml(area.id === "mass" && entry.group !== "Vehicle" ? `${entry.group.replace(" suspension", "")} ${entry.label.toLowerCase()}` : entry.label)}</option>`).join("")}
      </select></div>
    </div>
    ${entries.map((entry) => {
      const inertia = entry.fields.filter((field) => fieldPathString(field).includes("inertia"));
      const regular = entry.fields.filter((field) => !inertia.includes(field));
      return `<section data-component-panel="${escapeHtml(entry.key)}"${entry.key === selected?.key ? "" : " hidden"}>
        <div class="field-grid">${regular.map(fieldControl).join("")}</div>
        ${inertia.length ? `<div class="component-inertia">${inertia.map(fieldControl).join("")}</div>` : ""}
      </section>`;
    }).join("")}
  </div>`;
}

function wireVehicleComponentEditors() {
  document.querySelectorAll("[data-component-editor]").forEach((editor) => {
    const group = editor.querySelector("[data-component-group]");
    const select = editor.querySelector("[data-component-select]");
    if (group) group.onchange = () => {
      const option = [...select.options].find((item) => item.dataset.componentGroupName === group.value);
      if (option) select.value = option.value;
      syncVehicleComponentEditor(editor);
    };
    select.onchange = () => {
      syncVehicleComponentEditor(editor);
      if (editor.dataset.componentEditor === "mass") {
        state.massSelectedPointId = null;
        drawVehicleFromForm();
      }
    };
    syncVehicleComponentEditor(editor);
  });
  updateVehicleMassSummary(state.vehiclePayload?.data);
}

function syncVehicleComponentEditor(editor) {
  const group = editor.querySelector("[data-component-group]");
  const select = editor.querySelector("[data-component-select]");
  [...select.options].forEach((option) => {
    option.hidden = Boolean(group && option.dataset.componentGroupName !== group.value);
    option.disabled = option.hidden;
  });
  editor.querySelectorAll("[data-component-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.componentPanel !== select.value;
  });
  state.vehicleComponentSelection[editor.dataset.componentEditor] = select.value;
}

function revealVehicleComponentField(container) {
  const panel = container?.closest("[data-component-panel]");
  const editor = panel?.closest("[data-component-editor]");
  if (!editor) return;
  const select = editor.querySelector("[data-component-select]");
  select.value = panel.dataset.componentPanel;
  const group = editor.querySelector("[data-component-group]");
  if (group) group.value = select.selectedOptions[0].dataset.componentGroupName;
  syncVehicleComponentEditor(editor);
}

function updateVehicleMassSummary(data) {
  const summary = document.querySelector("[data-mass-summary]");
  if (!summary || !data) return;
  const point = buildVehicleGeometry(data).points.find((item) => item.aggregate);
  const frontX = Number(data.front?.suspension?.wheel_center_m?.[0]);
  const rearX = Number(data.rear?.suspension?.wheel_center_m?.[0]);
  const frontShare = point && frontX !== rearX ? 100 * (point.x - rearX) / (frontX - rearX) : NaN;
  summary.innerHTML = point ? `<div><span>Total mass</span><strong>${escapeHtml(formatMassValue(point.massKg))}</strong></div>
    ${Number.isFinite(frontShare) ? `<div><span>Static front / rear</span><strong>${frontShare.toFixed(1)} / ${(100 - frontShare).toFixed(1)}%</strong></div>` : ""}
    <div><span>Combined CG (mm)</span><strong>${escapeHtml(formatVector([point.x * 1000, point.y * 1000, point.z * 1000], ""))}</strong></div>` : "";
}

function tireSectionHtml(area) {
  if (!TIRE_TABS.some((tab) => tab.id === state.activeTireTab)) state.activeTireTab = "setup";
  const tabs = `
    <div class="tire-subtabs view-tabs" role="group" aria-label="Tire setup views">
      ${TIRE_TABS.map((tab) => `
        <button class="tire-subtab ${state.activeTireTab === tab.id ? "active" : ""}" data-tire-tab="${escapeHtml(tab.id)}" aria-pressed="${state.activeTireTab === tab.id}" type="button">
          ${escapeHtml(tab.label)}
        </button>
      `).join("")}
    </div>
  `;
  if (state.activeTireTab === "load-maps") {
    return `${tabs}${axleSelectorHtml(state.activeTireAxle || "front", "data-tire-axle")}${tireFitSelectorsHtml()}<section class="tire-preview-conditions"><div class="inspector-label">Preview conditions ${infoHint("Preview conditions", "These controls change the plots only. Vehicle properties are unchanged.", sectionDocsUrl("tires"))}</div>${tireLoadMapControlsHtml()}</section><details class="tire-model-editor"><summary>Edit tire model</summary>${tireParameterToolsHtml()}${tirParameterPanelHtml()}</details>`;
  }
  return `${tabs}${axleSelectorHtml(state.activeTireAxle || "front", "data-tire-axle")}${["front", "rear"].map((side) => `<section data-tire-axle-panel="${side}"${side === (state.activeTireAxle || "front") ? "" : " hidden"}>
      ${tireAssignmentHtml(side)}${tireSetupFieldsHtml(area.fields.filter((field) => field.path?.[0] === side).map((field) => ({ ...field, label: field.label.replace(/^(Front|Rear) /, "").replace(/^./, (letter) => letter.toUpperCase()) })))}
    </section>`).join("")}`;
}

function axleSelectorHtml(selected, attribute) {
  return `<label class="form-field"><span>Axle</span><select ${attribute}>
    ${["front", "rear"].map((axle) => `<option value="${axle}"${axle === selected ? " selected" : ""}>${humanizeToken(axle)}</option>`).join("")}
  </select></label>`;
}

function tireFitSelectorsHtml() {
  return `<div class="field-grid">${[
    ["tireFitSlip", "Slip", ["pure", "combined"]],
    ["tireFitDirection", "Output", ["longitudinal", "lateral", "mx", "my", "mz"]],
  ].map(([key, label, options]) => `<label class="form-field"><span>${label}</span>
    <select data-tire-fit="${key}">${options.map((value) => `<option value="${value}"${value === (state[key] || options[0]) ? " selected" : ""}>${({longitudinal: "Fx · Longitudinal", lateral: "Fy · Lateral", mx: "Mx · Overturning", my: "My · Rolling", mz: "Mz · Aligning"})[value] || humanizeToken(value)}</option>`).join("")}</select>
  </label>`).join("")}</div>`;
}

function tireSetupFieldsHtml(fields) {
  const setupFields = (fields || []).filter((field) => {
    const path = fieldPathString(field);
    return path !== "front.tire.template" && path !== "rear.tire.template";
  });
  if (!setupFields.length) return "";
  const drawing = setupFields.filter((field) => fieldPathString(field).includes(".rim_"));
  const physical = setupFields.filter((field) => !drawing.includes(field));
  return `<h4>Wheel and tire properties</h4><div class="field-grid">${physical.map(fieldControl).join("")}</div>
    ${drawing.length ? `<details class="tire-model-editor"><summary>Drawing settings</summary>${fieldGroupSections(drawing, "tires")}</details>` : ""}`;
}

function tireAssignmentHtml(axle) {
  const templates = state.tireTemplates?.templates || [];
  const options = (selected) => templates.length
    ? templates.map((template) => `
      <option value="${escapeHtml(template.id)}"${template.id === selected ? " selected" : ""}>${escapeHtml(template.label)}</option>
    `).join("")
    : `<option value="">No tire templates</option>`;
  const data = currentVehicleFormData() || state.vehiclePayload?.data || {};
  const selected = data?.[axle]?.tire?.template || "";
  return `<label class="form-field"><span>Tire model</span>
    <input type="hidden" data-config-path="${escapeHtml(JSON.stringify([axle, "tire", "template"]))}" data-kind="string" value="${escapeHtml(selected)}">
    <select class="config-picker" data-tire-assignment="${axle}" aria-label="${humanizeToken(axle)} tire model">${options(selected)}</select>
  </label>`;
}

function tireLoadMapControlsHtml() {
  const range = tireCombinedFzRange();
  const value = currentTireCombinedFz();
  const disabled = !(Number.isFinite(range.min) && Number.isFinite(range.max) && range.max > range.min);
  const step = Math.max(1, Math.round((range.max - range.min) / 120));
  const camberRange = tireLoadCamberRange();
  const camberValue = currentTireLoadCamberDeg();
  const camberDisabled = !(Number.isFinite(camberRange.min) && Number.isFinite(camberRange.max) && camberRange.max > camberRange.min);
  const camberStep = Math.max(0.1, Math.round(((camberRange.max - camberRange.min) / 96) * 100) / 100);
  const sides = state.tirePayload?.sides || [];
  const baseLoads = sides.length
    ? sides.map((side) => `${humanizeToken(side.side)} ${formatNumber(side.fz_n)} N`).join(" / ")
    : "No active tire loads";
  const camberSource = sides.length
    ? sides.map((side) => `${humanizeToken(side.side)} ${formatSignedNumber(side.camber_deg)} deg`).join(" / ")
    : "No active camber";
  return `
    <div class="tire-load-controls" data-tire-load-controls>
      <div class="tire-load-row" data-tire-fit-load${state.tireFitSlip === "combined" ? "" : " hidden"}>
        <div class="tire-load-head">
          <span>Normal load (N)</span>
          <strong id="tire-combined-fz-value">${formatNumber(value)} N</strong>
        </div>
        <input
          id="tire-combined-fz-slider"
          type="range"
          min="${escapeHtml(range.min)}"
          max="${escapeHtml(range.max)}"
          step="${escapeHtml(step)}"
          value="${escapeHtml(value)}"
          ${disabled ? "disabled" : ""}
        >
        <div class="tire-load-meta">
          <span>${formatNumber(range.min)} N</span>
          <span>${escapeHtml(baseLoads)}</span>
          <span>${formatNumber(range.max)} N</span>
        </div>
      </div>
      <div class="tire-load-row">
        <div class="tire-load-head">
          <span>Camber</span>
          <strong id="tire-load-camber-value">${formatSignedNumber(camberValue)} deg</strong>
        </div>
        <input
          id="tire-load-camber-slider"
          type="range"
          min="${escapeHtml(camberRange.min)}"
          max="${escapeHtml(camberRange.max)}"
          step="${escapeHtml(camberStep)}"
          value="${escapeHtml(camberValue)}"
          ${camberDisabled ? "disabled" : ""}
        >
        <div class="tire-load-meta">
          <span>${formatSignedNumber(camberRange.min)} deg</span>
          <span>${escapeHtml(camberSource)}</span>
          <span>${formatSignedNumber(camberRange.max)} deg</span>
        </div>
      </div>
    </div>
  `;
}

function tireParameterToolsHtml() {
  return `
    <div class="tir-tools compact-tir-tools" data-tir-tools>
      <div class="tir-tools-head">
        <select id="tir-template-picker" class="config-picker"></select>
        <button id="save-tir-btn" class="ghost-button" type="button">Save .tir + Update Plot</button>
      </div>
      <div class="tir-status-row">
        <span id="tir-editor-meta"></span>
        <span class="tir-update-state">
          <span id="tir-update-spinner" class="tir-spinner" hidden aria-hidden="true"></span>
          <span id="tir-update-status"></span>
        </span>
      </div>
    </div>
  `;
}

function tireCombinedFzRange() {
  const sideRanges = (state.tirePayload?.sides || []).map((side) => {
    const metadata = side.metadata || {};
    const combined = side.curves?.combined || {};
    const samples = [
      side.fz_n,
      metadata.fzmin_n,
      metadata.fzmax_n,
      metadata.fznom_n,
      ...(combined.fx_surfaces_by_fz || []).map((surface) => surface.fz_n),
      ...(combined.fy_surfaces_by_fz || []).map((surface) => surface.fz_n),
    ].map(Number).filter((value) => Number.isFinite(value) && value > 0);
    const range = finiteRange(samples);
    return range ? { min: range.min, max: range.max, samples } : null;
  }).filter(Boolean);
  const samples = sideRanges.flatMap((range) => range.samples);
  if (!samples.length) return { min: 1, max: 1 };
  const sampleRange = finiteRange(samples, { positive: true });
  let min = sideRanges.length ? finiteMax(sideRanges.map((range) => range.min), sampleRange?.min || 1) : sampleRange.min;
  let max = sideRanges.length
    ? (finiteRange(sideRanges.map((range) => range.max))?.min ?? sampleRange.max)
    : sampleRange.max;
  if (max <= min) {
    min = sampleRange.min;
    max = sampleRange.max;
  }
  if (max <= min) {
    min = Math.max(1, min * 0.5);
    max = Math.max(min + 1, max * 1.5);
  }
  return { min, max };
}

function defaultTireCombinedFz() {
  const sideLoads = (state.tirePayload?.sides || [])
    .map((side) => Number(side.fz_n))
    .filter((value) => Number.isFinite(value) && value > 0);
  if (sideLoads.length) {
    return sideLoads.reduce((total, value) => total + value, 0) / sideLoads.length;
  }
  const nominalLoads = (state.tirePayload?.sides || [])
    .map((side) => Number(side.metadata?.fznom_n))
    .filter((value) => Number.isFinite(value) && value > 0);
  return nominalLoads[0] || 1;
}

function currentTireCombinedFz() {
  const range = tireCombinedFzRange();
  const fallback = defaultTireCombinedFz();
  return clamp(Number(state.tireCombinedFzN) || fallback, range.min, range.max);
}

function syncTireCombinedFzFromPayload() {
  const range = tireCombinedFzRange();
  if (!(Number.isFinite(range.min) && Number.isFinite(range.max) && range.max >= range.min)) {
    state.tireCombinedFzN = null;
    return;
  }
  state.tireCombinedFzN = currentTireCombinedFz();
}

function tireLoadCamberRange() {
  const samples = (state.tirePayload?.sides || []).flatMap((side) => {
    const combined = side.curves?.combined || {};
    const pure = side.curves?.pure || {};
    return [
      side.camber_deg,
      ...(pure.longitudinal_by_gamma || []).map((surface) => surface.gamma_deg),
      ...(pure.lateral_by_gamma || []).map((surface) => surface.gamma_deg),
      ...(combined.force_maps_by_gamma || []).map((surface) => surface.gamma_deg),
      ...(combined.force_maps_by_gamma_fz || []).map((surface) => surface.gamma_deg),
    ];
  }).map(Number).filter(Number.isFinite);
  if (!samples.length) return { min: 0, max: 0 };
  const range = finiteRange(samples);
  return { min: range.min, max: range.max };
}

function defaultTireLoadCamberDeg() {
  const cambers = (state.tirePayload?.sides || [])
    .map((side) => Number(side.camber_deg))
    .filter(Number.isFinite);
  if (cambers.length) return cambers.reduce((total, value) => total + value, 0) / cambers.length;
  return 0;
}

function currentTireLoadCamberDeg() {
  const range = tireLoadCamberRange();
  const fallback = defaultTireLoadCamberDeg();
  return clamp(Number(state.tireLoadCamberDeg ?? fallback), range.min, range.max);
}

function syncTireLoadCamberFromPayload() {
  const range = tireLoadCamberRange();
  if (!(Number.isFinite(range.min) && Number.isFinite(range.max) && range.max >= range.min)) {
    state.tireLoadCamberDeg = null;
    return;
  }
  state.tireLoadCamberDeg = currentTireLoadCamberDeg();
}

function fieldGroupSections(fields, areaId = "") {
  const grouped = groupFields(["sim-config", "study-config"].includes(areaId)
    ? fields.map(field => ({...field, coordinate: false, docsUrl: configGroupDocsUrl(field.group)})) : fields);
  if (areaId === "suspension") {
    return suspensionFieldSections(grouped);
  }
  const buckets = { front: [], rear: [], shared: [] };
  Object.entries(grouped).forEach(([group, groupFields]) => {
    buckets[fieldGroupAxle(group, groupFields)].push([group, groupFields]);
  });
  const sections = [];
  if (buckets.front.length) sections.push(axleFieldBlock("front", buckets.front));
  if (buckets.rear.length) sections.push(axleFieldBlock("rear", buckets.rear));
  sections.push(...buckets.shared.map(([group, groupFields]) => fieldSubsectionHtml(group, groupFields)));
  return sections.join("");
}

function suspensionComponentForField(field) {
  const path = fieldPathString(field);
  if (path.includes(".tire.vertical_")) return "bearing-common";
  if (path.includes(".wheel_compliance.")) return path.includes(".rotation_tables.") ? "bearing-rotation" : "bearing-translation";
  if (path.includes("stabar")) return "stabar";
  if (path.includes("damper") || path.includes("dyno_reference")) return "damper";
  return "spring";
}

function suspensionFieldSections(grouped) {
  const fields = Object.values(grouped).flat();
  const components = [["spring", "Spring"], ["damper", "Damper"], ["stabar", "Anti-roll bar"], ["bearing-translation", "Wheel translation"], ["bearing-rotation", "Wheel rotation"]];
  const data = currentVehicleFormData() || state.vehiclePayload?.data || {};
  if (!suspensionComponentAvailable(state.suspensionAxle, state.suspensionComponent, data)) {
    state.suspensionComponent = components.find(([key]) => suspensionComponentAvailable(state.suspensionAxle, key, data))?.[0] || "spring";
  }
  return `${axleSelectorHtml(state.suspensionAxle, "data-suspension-axle")}
    <div class="inspector-label">Component</div><div class="tire-subtabs suspension-component-tabs" role="group" aria-label="Suspension component">${components.map(([key, label]) =>
      `<button type="button" class="tire-subtab" data-suspension-component="${key}"${suspensionComponentAvailable(state.suspensionAxle, key, data) ? "" : " hidden"}>${label}</button>`).join("")}</div>
    ${["front", "rear"].map((axle) => components.map(([key, label]) => {
      const selected = fields.filter((field) => fieldPathString(field).startsWith(`${axle}.`) && suspensionComponentForField(field) === key && !fieldPathString(field).endsWith("wheel_compliance.enabled"));
      return `<div data-suspension-panel="${axle}-${key}">${selected.length ? fieldSubsectionHtml(label, selected) : '<p class="area-empty">No properties for this component.</p>'}</div>`;
    }).join("")).join("")}
    ${["front", "rear"].map(axle => `<section class="bearing-settings" data-bearing-settings="${axle}">${fields.filter(f=>fieldPathString(f)===`${axle}.wheel_compliance.enabled`).map(fieldControl).join("")}<h4>Vertical tire spring & damper</h4>${fields.filter(f=>fieldPathString(f).startsWith(`${axle}.tire.vertical_`)).map(fieldControl).join("")}</section>`).join("")}`;
}

function suspensionComponentAvailable(axle, component, data) {
  if (component.startsWith("bearing-")) return Boolean(data[axle]?.wheel_compliance);
  if (component === "stabar") return String(data.architecture?.[axle] || "").includes("stabar")
    && data[axle]?.actuation?.stabar?.rate_n_m_per_rad != null;
  return Array.isArray(data[axle]?.actuation?.shock?.[`${component}_table`]?.table);
}

function syncSuspensionSelection(data = currentVehicleFormData() || state.vehiclePayload?.data || {}) {
  if (!suspensionComponentAvailable(state.suspensionAxle, state.suspensionComponent, data)) {
    state.suspensionComponent = ["spring", "damper", "stabar"].find(key => suspensionComponentAvailable(state.suspensionAxle, key, data)) || "spring";
  }
  document.querySelectorAll("[data-suspension-axle]").forEach((select) => {
    select.value = state.suspensionAxle;
  });
  document.querySelectorAll("[data-suspension-component]").forEach((button) => {
    const selected = button.dataset.suspensionComponent === state.suspensionComponent;
    button.classList.toggle("active", selected);
    button.setAttribute("aria-pressed", String(selected));
    button.hidden = !suspensionComponentAvailable(state.suspensionAxle, button.dataset.suspensionComponent, data);
  });
  document.querySelectorAll("[data-bearing-settings]").forEach(panel => {panel.hidden = panel.dataset.bearingSettings !== state.suspensionAxle || !state.suspensionComponent.startsWith("bearing-");});
  document.querySelectorAll("[data-suspension-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.suspensionPanel !== `${state.suspensionAxle}-${state.suspensionComponent}`;
  });
}

function wireSuspensionSelection() {
  document.querySelectorAll("[data-suspension-axle]").forEach((select) => {
    select.addEventListener("change", () => {
      state.suspensionAxle = select.value;
      syncSuspensionSelection();
      drawVehicleFromForm();
    });
  });
  document.querySelectorAll("[data-suspension-component]").forEach((button) => {
    button.addEventListener("click", () => {
      if (button.dataset.suspensionComponent) state.suspensionComponent = button.dataset.suspensionComponent;
      syncSuspensionSelection();
      drawVehicleFromForm();
    });
  });
  syncSuspensionSelection();
}

function axleFieldBlock(axle, grouped) {
  return `
    <section class="axle-field-block field-group-${axle}" data-axle-block="${escapeHtml(axle)}">
      <div class="axle-field-title">
        <span>${humanizeToken(axle)} axle</span>
      </div>
      <div class="axle-field-groups">
        ${grouped.map(([group, fields]) => fieldSubsectionHtml(group, fields, { nested: true })).join("")}
      </div>
    </section>
  `;
}

function fieldSubsectionHtml(group, fields, { nested = false } = {}) {
  return BobSimForms.section(humanizeToken(group), fields, {
    renderField: fieldControl,
    className: `${fieldGroupClass(group)}${nested ? " nested-subsection" : ""}`,
    help: infoHint(`${humanizeToken(group)} information`, "Inputs, outputs, assumptions and design considerations for this section.", fields[0]?.docsUrl || sectionDocsUrl(SETUP_DOC_TOPICS[state.activeParamGroup] || "architecture")),
  });
}

function updateReportPageCounts(form) {
  form.querySelectorAll(".report-page-picker").forEach(picker => {
    const count = picker.querySelectorAll('input[type="checkbox"]:checked').length;
    picker.querySelector("[data-report-page-count]").textContent = `${count} selected`;
  });
}

function fieldGroupAxle(group, fields) {
  const groupName = String(group || "").toLowerCase();
  const samplePath = fieldPathString(fields[0] || {});
  if (groupName.includes("front") || samplePath.startsWith("front.")) return "front";
  if (groupName.includes("rear") || samplePath.startsWith("rear.")) return "rear";
  return "shared";
}

function fieldGroupClass(group) {
  const name = String(group || "").toLowerCase();
  if (name.includes("actuation") || name.includes("shock") || name.includes("stabar") || name.includes("spring") || name.includes("damper")) return "field-group-actuation";
  if (name.includes("hardpoint")) return "field-group-hardpoints";
  if (name.includes("compliance") || name.includes("body")) return "field-group-compliance";
  if (name.includes("front")) return "field-group-front";
  if (name.includes("rear")) return "field-group-rear";
  if (name.includes("mass") || name.includes("body") || name.includes("driver")) return "field-group-mass";
  return "field-group-general";
}

function isArchitectureField(field) {
  return fieldPathString(field).startsWith("architecture.");
}

function isArchitectureRodTarget(field) {
  return fieldPathString(field).endsWith(".actuation.rod_to");
}

function isArchitectureVisualOnlyField(field) {
  return fieldPathString(field).endsWith(".actuation.bellcrank.order");
}

function architectureToolsHtml(fields) {
  const frontField = fields.find((field) => fieldPathString(field) === "architecture.front");
  const rearField = fields.find((field) => fieldPathString(field) === "architecture.rear");
  const powertrains = availablePowertrains();
  const activePowertrain = powertrainProfile(state.vehiclePayload?.data || {}).id;
  const hiddenOrderFields = fields
    .filter(isArchitectureVisualOnlyField)
    .map((field) => `<div hidden>${fieldControl(field)}</div>`)
    .join("");
  return `
    <div class="architecture-tools" data-architecture-tools>
      <div class="architecture-control-grid">
        <div class="architecture-component-controls">
          ${architectureSelectHtml(frontField, "architecture-front-select", "Front")}
          <div class="architecture-component-details">
            ${fields.filter((field) => fieldPathString(field) === "front.actuation.rod_to").map((field) => fieldControl({ ...field, label: "Rod target" })).join("")}
            ${fields.filter((field) => fieldPathString(field) === "architecture.front_brakes").map((field) => fieldControl({ ...field, label: "Brake placement" })).join("")}
            <label class="form-field compact-field">
              <span>Drive configuration</span>
              <select aria-label="Front drive configuration" disabled>
                <option selected>Undriven</option>
              </select>
            </label>
          </div>
        </div>
        <div class="architecture-component-controls">
          ${architectureSelectHtml(rearField, "architecture-rear-select", "Rear")}
          <div class="architecture-component-details">
            ${fields.filter((field) => fieldPathString(field) === "rear.actuation.rod_to").map((field) => fieldControl({ ...field, label: "Rod target" })).join("")}
            ${fields.filter((field) => fieldPathString(field) === "architecture.rear_brakes").map((field) => fieldControl({ ...field, label: "Brake placement" })).join("")}
            <div class="architecture-component-controls">
              <label class="form-field compact-field">
                <span>Drive configuration</span>
                <select id="architecture-powertrain-select" aria-label="Rear drive configuration" data-config-path="${escapeHtml(JSON.stringify(["powertrain", "implementation"]))}" data-kind="select">
                  ${powertrains.map((item) => `
                    <option value="${escapeHtml(item.id)}"${item.id === activePowertrain ? " selected" : ""}>${escapeHtml(item.label)}</option>
                  `).join("")}
                </select>
              </label>
              <div class="architecture-component-details">
                ${fields.filter((field) => fieldPathString(field) === "architecture.differential").map(fieldControl).join("")}
              </div>
            </div>
          </div>
        </div>
        ${fields.filter((field) => isArchitectureField(field) && !["architecture.front", "architecture.rear", "architecture.front_brakes", "architecture.rear_brakes", "architecture.differential"].includes(fieldPathString(field))).map(fieldControl).join("")}

      </div>

    </div>
    ${hiddenOrderFields}
  `;
}

function architectureSelectHtml(field, id, label) {
  if (!field) return "";
  const choices = field.choices?.length ? field.choices : ["direct", "bellcrank", "bellcrank_stabar"];
  return `
    <label class="form-field compact-field">
      <span>${escapeHtml(label)}</span>
      <select id="${escapeHtml(id)}" data-config-path="${escapeHtml(field.key)}" data-kind="${escapeHtml(field.kind)}">
        ${choices.map((choice) => `
          <option value="${escapeHtml(choice)}"${choice === field.value ? " selected" : ""}>${escapeHtml(({direct: "Direct acting", bellcrank: "Bellcrank", bellcrank_stabar: "Bellcrank + anti-roll bar"})[choice] || humanizeToken(choice))}</option>
        `).join("")}
      </select>
    </label>
  `;
}

const AERO_MAPS = [
  { key: "downforce_table_n", label: "Downforce", unit: "N", color: "green" },
  { key: "drag_table_n", label: "Drag", unit: "N", color: "red" },
  { key: "mx_table_nm", label: "Roll moment", unit: "N·m", color: "blue" },
  { key: "my_table_nm", label: "Pitch moment", unit: "N·m", color: "amber" },
  { key: "mz_table_nm", label: "Yaw moment", unit: "N·m", color: "magenta" },
];

function aeroSectionHtml(area) {
  if (!AERO_MAPS.some((map) => map.key === state.activeAeroMap)) state.activeAeroMap = AERO_MAPS[0].key;
  const data = state.vehiclePayload?.data || {};
  const maps = new Set(AERO_MAPS.map((map) => map.key));
  const fields = area.fields.filter((field) => !maps.has(field.path?.[1]));
  const grids = fields.filter((field) => field.path?.[1]?.includes("_grid_m"));
  const references = fields.filter((field) => field.path?.[1]?.endsWith("_ref_m"));
  const fallback = fields.find((field) => field.path?.[1] === "tire_template");
  const settings = fields.filter((field) => !grids.includes(field) && !references.includes(field) && field !== fallback);
  return `
    <div class="aero-config-panel">
      <div class="field-grid">${settings.map(fieldControl).join("")}</div>
      ${fallback ? `<details class="component-details"${data.front?.tire?.template && data.rear?.tire?.template ? " hidden" : ""}><summary>Legacy tire fallback</summary>${fieldControl(fallback)}</details>` : ""}
      <div class="tire-subtabs view-tabs" role="group" aria-label="Aero view" data-setup-filter>
        <button type="button" class="tire-subtab ${!state.aeroReferenceView ? "active" : ""}" data-aero-view="maps" aria-pressed="${!state.aeroReferenceView}">Maps</button>
        <button type="button" class="tire-subtab ${state.aeroReferenceView ? "active" : ""}" data-aero-view="references" aria-pressed="${state.aeroReferenceView}">Reference points</button>
      </div>
      <div data-aero-map-editor${state.aeroReferenceView ? " hidden" : ""}>
      <div class="aero-view-controls" data-setup-filter>
        <label class="form-field"><span>Map</span>
          <select data-aero-map aria-label="Aero map">
            ${AERO_MAPS.map((map) => `<option value="${map.key}"${map.key === state.activeAeroMap ? " selected" : ""}>${map.label} (${map.unit})</option>`).join("")}
          </select>
        </label>
      </div>
      <section class="setup-rates"><h3>Map table</h3>${aeroTableControl(area.fields)}</section>
      </div><section data-aero-reference-editor${state.aeroReferenceView ? "" : " hidden"}>
        ${infoHint("Aero coordinates and controls", [["Coordinates", "+X forward, +Y left, +Z up"], ["Origin", "Average of the front contact patches"], ["Input", "Left-side points. Right side mirrors Y"], ["Rotate", "Drag"], ["Zoom", "Scroll"], ["Pan", "Ctrl-drag"], ["Reset", "Double-click"]], sectionDocsUrl("aero"))}
        <div class="field-grid">${references.map(fieldControl).join("")}</div>
      </section>
    </div>
  `;
}

function aeroTableControl(fields) {
  const front = fields.find((field) => field.path?.[1] === "front_ride_height_grid_m");
  const rear = fields.find((field) => field.path?.[1] === "rear_ride_height_grid_m");
  const maps = AERO_MAPS.map((map) => ({ ...map, field: fields.find((field) => field.path?.[1] === map.key) }))
    .filter((map) => map.field);
  if (!front || !rear) return '<p class="area-empty">No ride-height grid.</p>';
  const rows = Math.max(rear.value.length, ...maps.map((map) => map.field.value.length));
  const cols = Math.max(front.value.length, ...maps.flatMap((map) => map.field.value.map((row) => row.length)));
  return `<div class="aero-table-scroll form-field">
    <table class="aero-map-table">
      <caption>Ride-height headers (mm)</caption>
      <thead><tr><th scope="col">Rear / Front</th>${Array.from({ length: cols }, (_, col) => `<th scope="col">${col < front.value.length ? aeroCellControl(front, [col], front.value[col], `Front ride height ${col + 1} (mm)`) : ""}</th>`).join("")}</tr></thead>
      <tbody>${Array.from({ length: rows }, (_, row) => `<tr>
        <th scope="row">${row < rear.value.length ? aeroCellControl(rear, [row], rear.value[row], `Rear ride height ${row + 1} (mm)`) : ""}</th>
        ${Array.from({ length: cols }, (_, col) => `<td>${maps.map((map) => `<span data-aero-map-panel="${map.key}"${map.key === state.activeAeroMap ? "" : " hidden"}>${col < (map.field.value[row]?.length || 0) ? aeroCellControl(map.field, [row, col], map.field.value[row][col], `${map.label} (${map.unit}), row ${row + 1}, column ${col + 1}`) : ""}</span>`).join("")}</td>`).join("")}
      </tr>`).join("")}</tbody>
    </table>
  </div>`;
}

function aeroCellControl(field, indices, value, label) {
  const path = JSON.stringify([...field.path, ...indices]);
  return `<input data-config-path="${escapeHtml(path)}" data-kind="number" type="number" step="any" required style="min-width: ${Math.max(12, String(numericDisplayValue(value, field.display_scale)).length + 4)}ch" aria-label="${escapeHtml(label)}" ${numericDisplayAttrs(value, field.display_scale)} value="${escapeHtml(numericDisplayValue(value, field.display_scale))}"${field.disabled ? " disabled" : ""}>`;
}

function wireAeroControls() {
  const panel = document.querySelector(".aero-config-panel");
  if (!panel) return;
  panel.querySelector("[data-aero-map]").addEventListener("change", (event) => {
    state.activeAeroMap = event.target.value;
    panel.querySelectorAll("[data-aero-map-panel]").forEach((section) => {
      section.hidden = section.dataset.aeroMapPanel !== state.activeAeroMap;
    });
    drawVehicleFromForm();
  });
  panel.querySelectorAll("[data-aero-view]").forEach((button) => {
    button.addEventListener("click", () => {
      state.aeroReferenceView = button.dataset.aeroView === "references";
      panel.querySelectorAll("[data-aero-view]").forEach((item) => {
        const active = (item.dataset.aeroView === "references") === state.aeroReferenceView;
        item.setAttribute("aria-pressed", String(active));
        item.classList.toggle("active", active);
      });
      panel.querySelector("[data-aero-map-editor]").hidden = state.aeroReferenceView;
      panel.querySelector("[data-aero-reference-editor]").hidden = !state.aeroReferenceView;
      drawVehicleFromForm();
    });
  });
}

function powertrainToolsHtml() {
  const profile = powertrainProfile(state.vehiclePayload?.data || {});
  return `
    <div class="powertrain-tools" data-setup-filter>
      <div>
        <span class="tool-label">Implementation</span>
        <strong>${escapeHtml(profile.label)}</strong>
      </div>
      <span class="mini-pill ok">${escapeHtml(humanizeToken(profile.status))}</span>
    </div>
  `;
}

function powertrainSectionHtml(area) {
  const data = currentVehicleFormData() || state.vehiclePayload?.data || {};
  const profile = powertrainProfile(data);
  const subsystems = powertrainSubsystems(profile, area.fields);
  if (!subsystems.some((subsystem) => subsystem.id === state.activePowertrainSubsystem)) {
    state.activePowertrainSubsystem = subsystems[0]?.id || "pBattery";
  }
  const implementationField = area.fields.find((field) => fieldPathString(field) === "powertrain.implementation");
  return `
    <div class="powertrain-config-panel">
      ${powertrainImplementationHtml(profile, implementationField)}
      <div class="powertrain-subsystem-tabs" role="tablist" aria-label="Powertrain subsystems">
        ${subsystems.map((subsystem) => `
          <button
            class="powertrain-subsystem-tab ${state.activePowertrainSubsystem === subsystem.id ? "active" : ""}"
            data-powertrain-subsystem="${escapeHtml(subsystem.id)}"
            aria-selected="${state.activePowertrainSubsystem === subsystem.id ? "true" : "false"}"
            role="tab"
            type="button"
          >
            <span>${escapeHtml(subsystem.label)}</span>
          </button>
        `).join("")}
      </div>
      <div class="powertrain-subsystem-panels">
        ${subsystems.map((subsystem) => `
          <section class="powertrain-subsystem-panel" data-powertrain-panel="${escapeHtml(subsystem.id)}"${state.activePowertrainSubsystem === subsystem.id ? "" : " hidden"}>
            ${subsystem.fields.length
              ? powertrainSubsystemFieldsHtml(subsystem)
              : `<div class="area-empty">No ${escapeHtml(subsystem.label.toLowerCase())} specs are exposed for this architecture.</div>`}
          </section>
        `).join("")}
      </div>
    </div>
  `;
}

function powertrainSubsystemFieldsHtml(subsystem) {
  if (subsystem.id === "pMotor") {
    const groups = [
      ["Torque and power", ["T_peak", "T_cont", "rpm_max_peak", "P_mech_peak", "P_cont_low", "P_cont_high", "peakTime"]],
      ["Electrical", ["Vdc_max", "I_peak_2min", "I_cont", "Kt_Nm_per_A", "eta_mot", "eta_reg"]],
      ["Inertia", ["rotorJ"]],
    ];
    const grouped = new Set(groups.flatMap(([, names]) => names));
    const numerical = subsystem.fields.filter((field) => !grouped.has(field.path?.[2]));
    return groups.map(([label, names], index) => `<details class="component-details"${index === 0 ? " open" : ""}><summary>${label}</summary><div class="field-grid">${subsystem.fields.filter((field) => names.includes(field.path?.[2])).map(fieldControl).join("")}</div></details>`).join("")
      + (numerical.length ? `<details class="component-details"><summary>Numerical settings</summary>${numerical.map(fieldControl).join("")}</details>` : "");
  }
  const primary = {
    pBattery: ["Ns", "Np", "SOC_start"],
    pVCU: ["tau_max", "P_max_mot", "regenTorqueLimit"],
    pInverter: ["P_max_mot", "P_max_reg", "V_dc_max"],
    pMotor: ["T_peak", "T_cont", "rpm_max_peak", "P_mech_peak", "P_cont_low", "P_cont_high"],
    pDriveline: ["finalDriveRatio", "diff_use_lsd", "diff_T_preload", "diff_lockFractionAccel", "diff_lockFractionDecel", "diff_driveTorqueBiasRatio", "diff_coastTorqueBiasRatio"],
  }[subsystem.id] || [];
  const basics = subsystem.fields.filter((field) => primary.includes(field.path?.[2]));
  const halfshafts = subsystem.fields.filter((field) => field.path?.[2]?.startsWith("halfshaft"));
  const brakes = subsystem.fields.filter((field) => field.path?.[0] === "brake");
  const advanced = subsystem.fields.filter((field) => !basics.includes(field) && !halfshafts.includes(field) && !brakes.includes(field));
  return `<div class="field-grid">${basics.map(fieldControl).join("")}</div>
    ${brakes.length ? `<section class="powertrain-brakes"><h3>Brakes</h3><div class="field-grid">${brakes.map(fieldControl).join("")}</div></section>` : ""}
    ${halfshafts.length ? `<section class="setup-rates"><h3>Halfshafts</h3><div class="field-grid">${halfshafts.map(fieldControl).join("")}</div></section>` : ""}
    ${advanced.length ? `<details class="component-details"><summary>Advanced properties</summary><div class="field-grid">${advanced.map(fieldControl).join("")}</div></details>` : ""}`;
}

function powertrainImplementationHtml(profile, field) {
  const choices = availablePowertrains();
  if (choices.length === 1) return `<div class="powertrain-model-label">${escapeHtml(profile.label)}</div>`;
  const key = field?.key || JSON.stringify(["powertrain", "implementation"]);
  return `
    <label class="powertrain-implementation-card">
      <span class="tool-label">Powertrain model</span>
      <select class="config-picker" data-config-path="${escapeHtml(key)}" data-kind="select" data-powertrain-implementation>
        ${choices.map((item) => `
          <option value="${escapeHtml(item.id)}"${item.id === profile.id ? " selected" : ""}>${escapeHtml(item.label)}</option>
        `).join("")}
      </select>
    </label>
  `;
}

function powertrainSubsystems(profile, fields) {
  const components = new Set((profile.components || []).map((item) => String(item).toLowerCase()));
  const specs = fields.filter((field) => {
    const path = fieldPathString(field);
    return (path.startsWith("powertrain.") && path !== "powertrain.implementation") || path.startsWith("brake.");
  });
  return POWERTRAIN_SUBSYSTEMS
    .filter((subsystem) => subsystem.always || components.has(String(subsystem.component).toLowerCase()))
    .map((subsystem) => ({
      ...subsystem,
      fields: specs.filter((field) => powertrainFieldSubsystem(field) === subsystem.id),
    }));
}

function powertrainFieldSubsystem(field) {
  if (field.path?.[0] === "brake") return "pDriveline";
  return String(field.path?.[1] || "pVCU");
}

function availablePowertrains() {
  return state.vehicleTemplates?.powertrains?.length
    ? state.vehicleTemplates.powertrains
    : [{ id: "EVBatInvMotDiff", label: "SingleMotorTransmission", status: "implemented", components: ["Battery", "VCU", "Inverter", "Motor", "Differential"] }];
}

function wireArchitectureTools() {
  const tools = document.querySelector("[data-architecture-tools]");
  if (!tools) return;
  tools.querySelectorAll("select").forEach((select) => {
    select.addEventListener("change", () => {
      if (select.id === "architecture-powertrain-select") syncPowertrainImplementationInputs(select.value);
    });
  });
}

function syncPowertrainImplementationInputs(value) {
  const key = JSON.stringify(["powertrain", "implementation"]);
  Array.from(document.querySelectorAll("#config-form [data-config-path]"))
    .filter((input) => input.dataset.configPath === key)
    .forEach((input) => {
      input.value = value;
    });
}

function wirePowertrainSubsystems() {
  const panel = document.querySelector(".powertrain-config-panel");
  if (!panel) return;
  panel.querySelectorAll("[data-powertrain-subsystem]").forEach((button) => {
    button.addEventListener("click", () => {
      state.activePowertrainSubsystem = button.dataset.powertrainSubsystem || "pBattery";
      panel.querySelectorAll("[data-powertrain-subsystem]").forEach((item) => {
        item.classList.toggle("active", item === button);
        item.setAttribute("aria-selected", item === button ? "true" : "false");
      });
      panel.querySelectorAll("[data-powertrain-panel]").forEach((section) => {
        section.hidden = section.dataset.powertrainPanel !== state.activePowertrainSubsystem;
      });
      drawVehicleFromForm();
    });
  });
}

function templateArchitectureLabel(template) {
  return `${humanizeToken(template.front)} front / ${humanizeToken(template.rear)} rear`;
}

function tireToolsHtml() {
  return `
    <div class="tir-tools" data-tir-tools>
      <div class="tir-tools-head">
        <select id="tir-template-picker" class="config-picker"></select>
        <label class="file-import">
          <input id="tir-import-input" type="file" accept=".tir">
          <span>Import .tir</span>
        </label>
        <button id="save-tir-btn" class="ghost-button" type="button">Save .tir + Update Plot</button>
      </div>
      <div class="tir-status-row">
        <span id="tir-editor-meta"></span>
        <span class="tir-update-state">
          <span id="tir-update-spinner" class="tir-spinner" hidden aria-hidden="true"></span>
          <span id="tir-update-status"></span>
        </span>
      </div>
      <textarea id="tir-editor" class="tir-editor" spellcheck="false"></textarea>
    </div>
  `;
}

function parseTirParameterText(text) {
  const params = new Map();
  const lines = String(text || "").split(/\r?\n/);
  let section = "";
  lines.forEach((line, index) => {
    const heading = line.match(/^\s*\[([^\]]+)\]/);
    if (heading) section = heading[1].toUpperCase();
    const match = line.match(/^\s*([A-Za-z][A-Za-z0-9_]*)\s*=\s*([^$!#;]+)/);
    if (!match) return;
    const key = match[1].toUpperCase();
    const value = match[2].trim();
    if (!params.has(key)) params.set(key, { key, value, lineIndex: index, section, description: line.split("$").slice(1).join("$").trim() });
  });
  return { params, lines };
}

function tirParameterGroup(param, label = "") {
  const sections = { LONGITUDINAL_COEFFICIENTS: "Fx", LATERAL_COEFFICIENTS: "Fy",
    OVERTURNING_COEFFICIENTS: "Mx", ROLLING_COEFFICIENTS: "My", ALIGNING_COEFFICIENTS: "Mz" };
  if (sections[param.section]) return sections[param.section];
  if (/^(QSX|LMX|LVMX)/.test(param.key)) return "Mx";
  if (/^(QSY|LMY)/.test(param.key)) return "My";
  if (/^(Q[BCDEHZ]Z|SSZ|LTR|LRES|LS|LGAZ)/.test(param.key)) return "Mz";
  return /^(Fx|Fy)\b/.exec(label)?.[1] || "Reference";
}

function tirParameterPanelHtml() {
  const parsed = parseTirParameterText(state.activeTir?.text || "");
  const metadata = new Map(KNOWN_TIR_PARAMETERS.map(([key, label, unit]) => [key, { label, unit }]));
  const groups = { Reference: [], Fx: [], Fy: [], Mx: [], My: [], Mz: [] };
  parsed.params.forEach((param) => {
    const known = metadata.get(param.key);
    const label = known?.label || param.description || "No description in this file";
    const group = tirParameterGroup(param, known?.label);
    const editable = Boolean(known) || group !== "Reference";
    groups[group].push(`<label class="tir-param-row">
      <span class="tir-param-key">${escapeHtml(param.key)}</span>
      <span class="tir-param-label">${escapeHtml(label)}</span>
      <input class="tir-param-input" ${editable ? `data-tir-param="${escapeHtml(param.key)}"` : "readonly"} value="${escapeHtml(param.value)}">
      <span class="tir-param-unit">${escapeHtml(known?.unit || "")}</span>
    </label>`);
  });
  return `<div class="tir-param-panel" data-tir-param-panel>${Object.entries(groups).filter(([, rows]) => rows.length)
    .map(([group, rows]) => `<details><summary>${group}</summary><div class="tir-param-grid">${rows.join("")}</div></details>`).join("")}</div>`;
}

function emptyAreaCopy(areaId) {
  return {
    powertrain: "No powertrain block is present in vehicle.yml yet.",
    aero: "No aero block is present in vehicle.yml yet.",
    suspension: "No spring, damper, or suspension actuation fields are present in this vehicle config.",
    compliances: "No compliance fields are present in this vehicle config yet.",
  }[areaId] || "No fields are available in this setup area.";
}

function applyArchitectureVisibility() {
  const data = currentVehicleFormData() || state.vehiclePayload?.data || {};
  document.querySelectorAll("[data-field-wrapper]").forEach((wrapper) => {
    wrapper.hidden = !fieldVisibleForArchitecture(wrapper.dataset.fieldPath, data);
  });
  document.querySelectorAll(".field-subsection").forEach((section) => {
    const wrappers = Array.from(section.querySelectorAll("[data-field-wrapper]"));
    section.hidden = wrappers.length > 0 && wrappers.every((wrapper) => wrapper.hidden);
  });
  applyAxleInputVisibility();
  syncSuspensionSelection(data);
}

function fieldVisibleForArchitecture(path, data) {
  const parts = String(path || "").split(".");
  const axle = parts[0];
  if (!["front", "rear"].includes(axle)) return true;
  const architecture = String(data.architecture?.[axle] || "");
  if (path.includes(".actuation.bellcrank.")) return architecture.includes("bellcrank");
  if (path.includes(".actuation.stabar.")) return architecture.includes("stabar");
  return true;
}

function applyAxleInputVisibility(area = activeParameterArea()) {
  const visible = new Set(area.id === "hardpoints" ? visibleGeometryAxles() : ["front", "rear"]);
  document.querySelectorAll("[data-axle-block]").forEach((block) => {
    block.hidden = !visible.has(block.dataset.axleBlock);
  });
}

function syncArchitectureDependentControls(data = currentVehicleFormData() || state.vehiclePayload?.data || {}) {
  document.querySelectorAll("[data-array-path]").forEach((container) => {
    const path = JSON.parse(container.dataset.arrayPath || "[]");
    const choices = bellcrankOrderChoicesForPath(path, data);
    if (choices) syncChoiceArray(container, choices);
  });
}

function bellcrankOrderChoicesForPath(path, data) {
  if (
    path.length !== 4
    || !["front", "rear"].includes(path[0])
    || path.slice(1).join(".") !== "actuation.bellcrank.order"
  ) {
    return null;
  }
  const architecture = String(data.architecture?.[path[0]] || "");
  return architecture.includes("stabar") ? ["rod", "shock", "stabar"] : ["rod", "shock"];
}

function syncChoiceArray(container, choices) {
  const cells = container.querySelector(".array-inline-cells");
  if (!cells) return;
  while (cells.children.length < choices.length) {
    const index = cells.children.length;
    cells.insertAdjacentHTML("beforeend", `
      <label class="array-list-row array-cell">
        <span>${escapeHtml(vectorAxisLabel(index, 0))}</span>
        ${arrayCellInputHtml("string", { index }, choices[index], choices)}
      </label>
    `);
  }
  while (cells.children.length > choices.length) {
    cells.lastElementChild?.remove();
  }
  Array.from(cells.children).forEach((cell, index) => {
    const label = cell.querySelector("span");
    const select = cell.querySelector("[data-array-cell]");
    if (label) label.textContent = vectorAxisLabel(index, 0);
    if (!select) return;
    const current = choices.includes(select.value) ? select.value : choices[index] || choices[0];
    select.dataset.index = String(index);
    delete select.dataset.row;
    delete select.dataset.col;
    select.innerHTML = choices
      .map((choice) => `<option value="${escapeHtml(choice)}"${choice === current ? " selected" : ""}>${escapeHtml(choice)}</option>`)
      .join("");
  });
}

function groupFields(fields) {
  return fields.reduce((groups, field) => {
    const group = fieldDisplayGroup(field);
    groups[group] ||= [];
    groups[group].push(field);
    return groups;
  }, {});
}

function fieldDisplayGroup(field) {
  const path = fieldPathString(field);
  const axle = field.path?.[0] === "front" ? "Front" : field.path?.[0] === "rear" ? "Rear" : "";
  if (axle && path.includes(".actuation.shock.spring_table.")) return `${axle} spring`;
  if (axle && path.includes(".actuation.shock.damper_table.")) return `${axle} damper`;
  return field.group || field.path?.[0] || "Vehicle";
}

function renderParameterTabs(areas) {
  const tabs = document.getElementById("parameter-tabs");
  tabs.hidden = state.view === "architecture";
  tabs.innerHTML = areas.map((area) => `
    <button class="parameter-tab ${area.id === state.activeParamGroup ? "active" : ""}" data-param-group="${escapeHtml(area.id)}" type="button" title="${escapeHtml(setupGuide(area.id).focus)}">
      <span class="step-name">${escapeHtml(setupGuide(area.id).title)}</span>
    </button>
  `).join("");
  tabs.querySelectorAll("[data-param-group]").forEach((button) => {
    button.addEventListener("click", () => activateParameterGroup(button.dataset.paramGroup));
  });
}

function activateParameterGroup(group) {
  state.referenceOpen = false;
  state.activeParamGroup = group;
  renderSetupFocus();
  document.querySelectorAll(".parameter-tab").forEach((button) => {
    button.classList.toggle("active", button.dataset.paramGroup === group);
  });
  document.querySelectorAll(".config-section").forEach((section) => {
    section.classList.toggle("active", section.dataset.paramGroup === group);
  });
  if (isKinematicPlotArea()) queueKinematicsRefresh({ force: true });
  if (isTirePreviewArea() && !state.tirePayload && !state.tirePayloadUpdating) queueTirePayloadRefresh();
  drawVehicleFromForm();
}

function toggleReferencePanel() {
  state.referenceOpen = !state.referenceOpen;
  renderWorkflowGuide();
}

function renderParameterTabCanvases() {
  const data = currentVehicleFormData();
  requestAnimationFrame(() => {
    document.querySelectorAll(".section-preview").forEach((canvas) => {
      drawMiniVehiclePreview(canvas, data, canvas.dataset.paramPreview);
    });
  });
}

function numericDisplayValue(value, scale = 1) {
  return BobSimForms.displayValue(value, scale);
}

function numericDisplayAttrs(value, scale = 1) {
  return BobSimForms.displayAttributes(value, scale);
}

function setNumericInputValue(input, value) {
  input.value = String(numericDisplayValue(value, Number(input.dataset.displayScale || 1)));
  input.dataset.originalValue = String(value);
  input.dataset.originalDisplay = input.value;
}

function fieldControl(field) {
  if (isArrayField(field)) return arrayFieldControl(field, fieldLabelHtml(field));
  const differential = field.path?.join(".") === "architecture.differential";
  return BobSimForms.field({
    ...field,
    choice_labels: differential ? {Open: "Open", ClutchLSD: "Plate LSD", TorqueBiasing: "Helical / torque-biasing", Locked: "Locked"} : field.choice_labels,
  }, {
    label: id => fieldLabelHtml(field, id),
    wrapperAttributes: fieldWrapperAttrs(field),
  });
}

function fieldLabelHtml(field, controlId = null) {
  const displayUnit = /\.(spring|damper)_table\.table$/.test(fieldPathString(field)) ? "" : field.display_unit || field.unit;
  const unit = displayUnit ? `<span>(${escapeHtml(displayUnit)})</span>` : "";
  const planned = field.disabled ? `<span class="field-status-pill">Planned</span>` : "";
  const meta = unit || planned ? `<span class="field-label-meta">${unit}${planned}</span>` : "";
  const objectLabel = fieldObjectLabel(field);
  const object = objectLabel ? `<span class="field-object-label">${escapeHtml(objectLabel)}</span>` : "";
  const name = controlId
    ? `<label class="field-heading-name" for="${escapeHtml(controlId)}">${escapeHtml(fieldPropertyLabel(field))}</label>`
    : `<span class="field-heading-name">${escapeHtml(fieldPropertyLabel(field))}</span>`;
  return `${object}<div class="field-heading">${name}${fieldHelpHtml(field)}${meta}</div>`;
}

function infoIcon() {
  return '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 11v5"/><circle cx="12" cy="7.5" r=".8" fill="currentColor" stroke="none"/></svg>';
}

let infoHintId = 0;

function infoHint(label, text, docsUrl = "https://bobdyn.org/bobsim/section-reference#setup") {
  const id = `info-popup-${++infoHintId}`;
  const rows = Array.isArray(text) ? text : null;
  const plain = rows ? rows.map(([key, value]) => `${key}: ${value}`).join(". ") : text;
  const content = rows ? `<dl>${rows.map(([key, value]) => `<dt>${escapeHtml(key)}</dt><dd>${escapeHtml(value)}</dd>`).join("")}</dl>` : `<p>${escapeHtml(text)}</p>`;
  return `<span class="info-hint"><button type="button" class="info-button" data-info-popup="${id}" aria-controls="${id}" aria-haspopup="dialog" aria-label="${escapeHtml(label)}" title="${escapeHtml(plain)}">${infoIcon()}</button></span><dialog id="${id}" class="info-popup" aria-label="${escapeHtml(label)}"><button type="button" class="info-close" aria-label="Close help">×</button>${content}<a class="info-docs-link" href="${escapeHtml(documentationUrl(docsUrl))}" target="_blank" rel="noopener noreferrer">Read in BobDocs ↗</a></dialog>`;
}

function handleInfoPopupClick(event) {
  const button = event.target.closest("[data-info-popup]");
  if (button) {
    const popup = document.getElementById(button.dataset.infoPopup);
    popup.showModal();
    positionInfoPopup(popup);
  }
  const popup = event.target.closest(".info-popup");
  if (popup && (event.target === popup || event.target.closest(".info-close"))) popup.close();
}

function positionInfoPopup(popup) {
  const button = document.querySelector(`[data-info-popup="${popup.id}"]`);
  if (!button) return;
  const anchor = button.getBoundingClientRect();
  const box = popup.getBoundingClientRect();
  popup.style.left = `${Math.max(8, Math.min(anchor.left, window.innerWidth - box.width - 8))}px`;
  const top = anchor.bottom + 6 + box.height <= window.innerHeight - 8
    ? anchor.bottom + 6 : anchor.top - box.height - 6;
  popup.style.top = `${Math.max(8, top)}px`;
}

const PLOT_DOC_ANCHORS = {
  camber_heave: "camber", camber_roll: "camber",
  toe_heave: "toe", toe_roll: "toe",
  caster_heave: "caster", caster_roll: "caster",
  kpi_heave: "kingpin-inclination", kpi_roll: "kingpin-inclination",
  trail_heave: "mechanical-trail", trail_roll: "mechanical-trail",
  scrub_heave: "scrub-radius", scrub_roll: "scrub-radius",
  motion_ratio: "spring-and-damper-motion-ratio",
  stabar_motion_ratio: "anti-roll-bar-motion-ratio",
  jacking_heave: "braking-and-acceleration",
  jacking_roll: "force-based-anti-roll", fbrc_roll: "force-based-equivalent-rc-height",
  lltd_roll: "lateral-load-transfer-distribution",
  geometric_rc_height_roll: "geometric-rc-height",
  geometric_rc_lateral_roll: "geometric-rc-lateral-position",
  jacking_ratio_roll: "jacking-per-applied-force",
  moment_ratio_roll: "moment-per-applied-force",
  geometric_anti_roll: "geometric-anti-roll",
};

function fieldDocsUrl(field) {
  const path = field.path || [];
  const key = path.join(".").toLowerCase();
  const dynamics = documentationUrl("https://bobdyn.org/reference/vehicle-dynamics");
  if (path[0] === "force_based") {
    return `${dynamics}#${path[1] === "front_brake_share" ? "front-anti-dive" : "choosing-the-lateral-force-split"}`;
  }
  if (path[0] === "plots" && PLOT_DOC_ANCHORS[path[1]]) {
    return `${dynamics}#${PLOT_DOC_ANCHORS[path[1]]}`;
  }
  if (field.docsUrl) return field.docsUrl;
  if (/powertrain|^brake/.test(key)) return sectionDocsUrl("powertrain-and-brakes");
  if (/damp/.test(key)) return `${dynamics}#damping`;
  if (/tire/.test(key)) return `${dynamics}#tires`;
  if (/aero/.test(key)) return `${dynamics}#aero`;
  if (/mass|brake.*bias/.test(key)) return `${dynamics}#load-transfer`;
  if (/stabar/.test(key)) return `${dynamics}#anti-roll-bar-motion-ratio`;
  if (/spring|shock/.test(key)) return `${dynamics}#spring-and-damper-motion-ratio`;
  if (/suspension/.test(key)) return sectionDocsUrl("geometry");
  return sectionDocsUrl(SETUP_DOC_TOPICS[state.activeParamGroup] || "settings-and-files");
}

function fieldHelpHtml(field) {
  const help = field.disabled ? field.placeholder : fieldHelpText(field);
  return help
    ? infoHint(`${field.label} information`, help, fieldDocsUrl(field))
    : "";
}

function fieldHelpText(field) {
  return field.help;
}

function fieldObjectLabel(field) {
  const path = field.path || [];
  if (path[0] === "sprung_mass") return "Sprung mass";
  if (path[0] === "driver_mass") return "Driver mass";
  if ((path[0] === "front" || path[0] === "rear") && path[1] === "masses" && path[2]) {
    return `${humanizeToken(path[0])} ${humanizeToken(path[2])}`;
  }
  if (path[0] === "powertrain" && path[1]) return POWERTRAIN_OBJECT_LABELS[path[1]] || humanizeToken(path[1]);
  return "";
}

function fieldPropertyLabel(field) {
  const path = field.path || [];
  const pathString = fieldPathString(field);
  if (pathString.includes(".actuation.shock.spring_table.table")) return "Spring force curve";
  if (pathString.includes(".actuation.shock.damper_table.table")) return "Damper force curve";
  if (fieldObjectLabel(field)) {
    return {
      mass_kg: "Mass",
      cg_m: "CG",
      inertia_kg_m2: "Inertia",
      implementation: "Architecture",
    }[path[path.length - 1]] || field.label;
  }
  return field.label;
}

function fieldWrapperAttrs(field) {
  return `data-field-wrapper data-field-path="${escapeHtml(fieldPathString(field))}"${field.disabled ? ` data-field-disabled="true"` : ""}`;
}

function isArrayField(field) {
  return Array.isArray(field.value)
    && Array.isArray(field.array_shape)
    && field.array_shape.length > 0
    && field.array_element_kind !== "mixed";
}

function arrayFieldControl(field, label) {
  if (field.array_shape.length === 1 && isNumericArrayKind(field.array_element_kind)
      && vectorSupportsQueueControls(field, field.coordinate !== false && field.value.length === 3)) {
    return BobSimForms.listField({...field, coordinate: false}, {
      label: id => fieldLabelHtml(field, id), wrapperAttributes: fieldWrapperAttrs(field),
    });
  }
  const rank = field.array_shape.length;
  const elementKind = field.array_element_kind || "string";
  const choices = JSON.stringify(Array.isArray(field.choices) ? field.choices : []);
  const attrs = `data-array-path="${escapeHtml(field.key)}" data-array-rank="${rank}" data-display-scale="${field.display_scale || 1}" data-array-element-kind="${escapeHtml(elementKind)}" data-array-choices="${escapeHtml(choices)}"${field.disabled ? ` data-field-disabled="true"` : ""}`;
  const control = rank === 2 ? matrixControl(field) : vectorControl(field);
  return `<div class="form-field array-field ${field.disabled ? "disabled-field" : ""}" ${fieldWrapperAttrs(field)} ${attrs}>${label}${control}</div>`;
}

function vectorControl(field) {
  const values = Array.isArray(field.value) ? field.value : [];
  const coordinate = field.coordinate !== false && isNumericArrayKind(field.array_element_kind) && values.length === 3;
  const displayValues = values.length ? values : Array.from({ length: isNumericArrayKind(field.array_element_kind) ? 3 : 0 }, () => "");
  const cells = displayValues.map((value, index) => vectorCell(field, value, index, coordinate)).join("");
  const variableQueue = vectorSupportsQueueControls(field, coordinate);
  return `
    <div class="array-literal ${coordinate ? "coordinate-input" : "array-list-input"} ${variableQueue ? "array-queue-input" : ""}" data-array-list>
      <span class="array-bracket">[</span>
      <div class="array-inline-cells">
        ${cells}
      </div>
      <span class="array-bracket">]</span>
      ${variableQueue ? `
        <div class="array-queue-actions" aria-label="List controls">
          <button class="array-icon-button" type="button" data-array-action="add-item" aria-label="Add item" title="Add item">+</button>
          <button class="array-icon-button" type="button" data-array-action="remove-item" aria-label="Remove last item" title="${displayValues.length <= 1 ? "At least one item is required." : "Remove last item"}"${displayValues.length <= 1 ? " disabled" : ""}>-</button>
        </div>
      ` : ""}
    </div>
  `;
}

function vectorCell(field, value, index, coordinate) {
  const axisLabel = vectorAxisLabel(index, coordinate ? 3 : 0);
  return `
    <label class="${coordinate ? "coordinate-cell" : "array-list-row"} array-cell">
      <span>${escapeHtml(axisLabel)}</span>
      ${arrayScalarControl(field, value, { index })}
    </label>
  `;
}

function vectorSupportsQueueControls(field, coordinate) {
  if (coordinate || field.disabled) return false;
  if (field.array_shape?.length !== 1) return false;
  const path = fieldPathString(field);
  if (path.includes(".actuation.bellcrank.order")) return false;
  return true;
}

function matrixControl(field) {
  const rows = Array.isArray(field.value) ? field.value : [];
  const cols = Math.max(1, ...rows.map((row) => Array.isArray(row) ? row.length : 0));
  const curve = /\.(spring|damper)_table\.table$/.test(fieldPathString(field)) || fieldPathString(field).includes(".wheel_compliance.");
  const fixed = matrixHasFixedShape(field);
  return `<div class="matrix-scroll${curve ? " curve-table" : ""}">
    <div class="matrix-input${fieldPathString(field).endsWith("inertia_kg_m2") ? " inertia-matrix" : ""}" data-matrix-cols="${cols}" style="--matrix-cols: ${cols}">
      <div class="matrix-heading"><span class="matrix-row-label"></span><div class="matrix-array-cells">${Array.from({length: cols}, (_, index) => `<span>${escapeHtml(matrixColumnLabel(field, index))}</span>`).join("")}</div><span></span></div>
      <div class="matrix-array-body">${rows.map((row, index) => matrixRowControl(field, row, index, cols, fixed)).join("")}</div>
    </div>
  </div>${fixed ? "" : `<button class="array-action" type="button" data-array-action="add-row">${curve ? "Add point" : "Add row"}</button>`}`;
}

function matrixRowControl(field, row, rowIndex, cols, fixed) {
  const cells = Array.from({ length: cols }, (_, colIndex) => {
    const value = Array.isArray(row) ? row[colIndex] : "";
    return `
      <label class="matrix-array-cell array-cell">
        <span>${escapeHtml(matrixColumnLabel(field, colIndex))}</span>
        ${arrayScalarControl(field, value, { row: rowIndex, col: colIndex })}
      </label>
    `;
  }).join("");
  return `
    <div class="matrix-array-row" data-matrix-row>
      <span class="matrix-row-label">${escapeHtml(matrixRowLabel(field, rowIndex))}</span>
      <span class="array-bracket">[</span>
      <div class="matrix-array-cells">${cells}</div>
      <span class="array-bracket">]</span>
      ${fixed ? "" : `<button class="array-icon-button" type="button" data-array-action="remove-row" aria-label="Remove row">-</button>`}
    </div>
  `;
}

function vectorAxisLabel(index, length) {
  if (length === 3) return ["x", "y", "z"][index] || String(index + 1);
  return `#${index + 1}`;
}

function matrixHasFixedShape(field) {
  const path = fieldPathString(field);
  return path.startsWith("aero.")
    || path.endsWith("inertia_kg_m2")
    || path.includes("drag_table")
    || path.includes("downforce_table")
    || path.includes("_table_nm");
}

function matrixColumnLabel(field, index) {
  const path = fieldPathString(field);
  if (path.includes(".translation_tables.")) return ["Deflection (mm)", "Force (N)"][index];
  if (path.includes(".rotation_tables.")) return ["Angle (deg)", "Moment (N·m)"][index];
  if (path.includes("spring_table")) return ["Deflection (m)", "Force (N)"][index] || `C${index + 1}`;
  if (path.includes("damper_table")) return ["Shaft velocity (m/s)", "Force (N)"][index] || `C${index + 1}`;
  if (path.endsWith("inertia_kg_m2")) return ["X", "Y", "Z"][index] || `C${index + 1}`;
  return `C${index + 1}`;
}

function matrixRowLabel(field, index) {
  return fieldPathString(field).endsWith("inertia_kg_m2") ? ["X", "Y", "Z"][index] || `R${index + 1}` : `R${index + 1}`;
}

function isNumericArrayKind(kind) {
  return kind === "number" || kind === "integer";
}

function bearingCellScale(path, column, fallback = 1) {
  if(column !== 0)return fallback || 1;
  if(path.includes("translation_tables"))return 1000;
  if(path.includes("rotation_tables"))return 180 / Math.PI;
  return fallback || 1;
}

function arrayScalarControl(field, value, position) {
  return arrayCellInputHtml(field.array_element_kind, position, value, Array.isArray(field.choices) ? field.choices : [], bearingCellScale(fieldPathString(field), position.col, field.display_scale), fieldPathString(field).endsWith("inertia_kg_m2") || fieldPathString(field).includes(".wheel_compliance."));
}

function arrayCellInputHtml(kind, position, value = "", choices = [], displayScale = 1, compact = false) {
  const positionAttrs = position.col === undefined
    ? `data-index="${position.index}"`
    : `data-row="${position.row}" data-col="${position.col}"`;
  const attrs = `data-array-cell ${positionAttrs}`;
  if (choices.length) {
    const options = (choices.includes(value) ? choices : [value, ...choices].filter(Boolean))
      .map((choice) => `<option value="${escapeHtml(choice)}"${choice === value ? " selected" : ""}>${escapeHtml(choice)}</option>`)
      .join("");
    return `<select ${attrs}>${options}</select>`;
  }
  if (kind === "boolean") {
    return `<input ${attrs} type="checkbox"${value ? " checked" : ""}>`;
  }
  if (kind === "number" || kind === "integer") {
    const step = kind === "integer" ? "1" : "any";
    return `<input ${attrs} type="number" step="${step}" required ${compact ? "" : `style="min-width: ${Math.max(12, String(numericDisplayValue(value, displayScale)).length + 4)}ch"`} ${numericDisplayAttrs(value, displayScale)} value="${escapeHtml(numericDisplayValue(value, displayScale))}">`;
  }
  return `<input ${attrs} type="text" value="${escapeHtml(value ?? "")}">`;
}

function defaultArrayValue(kind) {
  if (kind === "boolean") return false;
  if (kind === "number" || kind === "integer") return "";
  return "";
}

function handleArrayEditorClick(event) {
  const button = event.target.closest("[data-array-action]");
  if (!button) return;
  const container = button.closest("[data-array-path]");
  if (!container) return;
  event.preventDefault();
  const action = button.dataset.arrayAction;
  const vehicleForm = container.closest("#config-form");
  if (vehicleForm) pushUndoSnapshot(snapshotVehicleState(`array-${action}`));
  if (container.hasAttribute("data-ui-list")) BobSimForms.editList(event);
  else if (action === "add-item") addArrayItem(container);
  else if (action === "remove-item") removeArrayItem(button, container);
  else if (action === "add-row") addMatrixRow(container);
  else if (action === "remove-row") removeMatrixRow(button, container);
  renumberArrayEditor(container);
  if (vehicleForm) markVehicleDirty();
  else if (container.closest("#sim-config-form")) markSimConfigDirty();
  else if (container.closest("#study-config-form")) markStudyConfigDirty();
}

function addArrayItem(container) {
  const list = container.querySelector("[data-array-list]");
  if (!list) return;
  const kind = container.dataset.arrayElementKind || "number";
  const choices = arrayChoicesFromContainer(container);
  const cells = list.querySelector(".array-inline-cells");
  if (!cells) return;
  const index = cells.querySelectorAll(".array-list-row").length;
  cells.insertAdjacentHTML("beforeend", `
    <label class="array-list-row array-cell">
      <span>#${index + 1}</span>
      ${arrayCellInputHtml(kind, { index }, choices[0] ?? defaultArrayValue(kind), choices, Number(container.dataset.displayScale || 1))}
    </label>
  `);
}

function arrayChoicesFromContainer(container) {
  try {
    const parsed = JSON.parse(container.dataset.arrayChoices || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function removeArrayItem(button, container) {
  const rows = Array.from(container.querySelectorAll(".array-list-row"));
  if (rows.length <= 1) return;
  const row = button.closest(".array-list-row") || rows[rows.length - 1];
  row?.remove();
}

function addMatrixRow(container) {
  const body = container.querySelector(".matrix-array-body");
  if (!body) return;
  const table = container.querySelector(".matrix-input");
  const kind = container.dataset.arrayElementKind || "number";
  const cols = Math.max(1, Number(table?.dataset.matrixCols || matrixColumnCount(container) || 2));
  const rowIndex = body.querySelectorAll("[data-matrix-row]").length;
  const labels = matrixColumnLabelsFromDom(container, cols);
  const cells = Array.from({ length: cols }, (_, col) => `
    <label class="matrix-array-cell array-cell">
      <span>${escapeHtml(labels[col])}</span>
      ${arrayCellInputHtml(kind, { row: rowIndex, col }, defaultArrayValue(kind), [], bearingCellScale(container.dataset.arrayPath || "", col), (container.dataset.arrayPath || "").includes("wheel_compliance"))}
    </label>
  `).join("");
  body.insertAdjacentHTML("beforeend", `
    <div class="matrix-array-row" data-matrix-row>
      <span class="matrix-row-label">R${rowIndex + 1}</span>
      <span class="array-bracket">[</span>
      <div class="matrix-array-cells">
      ${cells}
      </div>
      <span class="array-bracket">]</span>
      <button class="array-icon-button" type="button" data-array-action="remove-row" aria-label="Remove row">-</button>
    </div>
  `);
}

function removeMatrixRow(button, container) {
  const rows = Array.from(container.querySelectorAll("[data-matrix-row]"));
  if (rows.length <= 1) return;
  button.closest("[data-matrix-row]")?.remove();
}

function matrixColumnCount(container) {
  const row = container.querySelector("[data-matrix-row]");
  if (!row) return 0;
  return row.querySelectorAll("[data-array-cell]").length;
}

function matrixColumnLabelsFromDom(container, cols) {
  const labels = Array.from(container.querySelectorAll(".matrix-array-row:first-child .matrix-array-cell > span"))
    .map((label) => label.textContent.trim())
    .filter(Boolean);
  return Array.from({ length: cols }, (_, index) => labels[index] || `C${index + 1}`);
}

function renumberArrayEditor(container) {
  const vectorRows = Array.from(container.querySelectorAll(".array-list-row"));
  vectorRows.forEach((row, index) => {
    const label = row.querySelector("span");
    if (label) label.textContent = `#${index + 1}`;
    const input = row.querySelector("[data-array-cell]");
    if (input) {
      input.dataset.index = String(index);
      delete input.dataset.row;
      delete input.dataset.col;
    }
  });
  vectorRows.forEach((row) => {
    const removeButton = row.querySelector('[data-array-action="remove-item"]');
    if (removeButton) {
      removeButton.disabled = vectorRows.length <= 1;
      removeButton.title = removeButton.disabled ? "At least one item is required." : "Remove last item";
    }
  });

  const matrixRows = Array.from(container.querySelectorAll("[data-matrix-row]"));
  matrixRows.forEach((row, rowIndex) => {
    row.dataset.matrixRow = String(rowIndex);
    const label = row.querySelector(".matrix-row-label");
    if (label && /^R\s*\d+$/i.test(label.textContent.trim())) label.textContent = `R${rowIndex + 1}`;
    row.querySelectorAll("[data-array-cell]").forEach((input, colIndex) => {
      input.dataset.row = String(rowIndex);
      input.dataset.col = String(colIndex);
      delete input.dataset.index;
    });
  });
  matrixRows.forEach((row) => {
    const removeButton = row.querySelector('[data-array-action="remove-row"]');
    if (removeButton) {
      removeButton.disabled = matrixRows.length <= 1;
      removeButton.title = removeButton.disabled ? "At least one row is required." : "Remove last row";
    }
  });
}

function collectVehicleValues({ reportInvalid = false, skipInvalid = false } = {}) {
  return collectConfigValues("#config-form", { reportInvalid, skipInvalid });
}

function collectSimConfigValues({ reportInvalid = false } = {}) {
  return collectConfigValues("#sim-config-form", { reportInvalid });
}

function collectStudyConfigValues({ reportInvalid = false } = {}) {
  return collectConfigValues("#study-config-form", { reportInvalid });
}

function currentStudyConfigData() {
  if (!state.studyConfigPayload) return {};
  try {
    const data = JSON.parse(JSON.stringify(state.studyConfigPayload.data || {}));
    const values = collectStudyConfigValues();
    Object.entries(values).forEach(([key, value]) => setNestedValue(data, JSON.parse(key), value));
    return data;
  } catch {
    return state.studyConfigPayload.data || {};
  }
}

function collectConfigValues(rootSelector, options = {}) {
  return BobSimForms.values(document.querySelector(rootSelector), options);
}

function collectArrayValue(container, reportInvalid) {
  return BobSimForms.arrayValue(container, reportInvalid);
}

function collectPrimitiveValue(input, reportInvalid) {
  return BobSimForms.primitiveValue(input, reportInvalid);
}

function collectScalarValue(input, kind, reportInvalid) {
  return BobSimForms.scalarValue(input, kind, reportInvalid);
}

async function saveVehicleEdits({ successMessage = "Vehicle saved" } = {}) {
  let values;
  try {
    values = collectVehicleValues({ reportInvalid: true });
  } catch (error) {
    setSaveStatus(error.message);
    return null;
  }
  setSaveStatus("Saving vehicle...");
  try {
    const payload = window.BobSimStudies?.editingVehicle()
      ? await window.BobSimStudies.saveVehicle({values})
      : await api("/api/configs/vehicle", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "patch", values }),
      });
    state.vehiclePayload = payload;
    acceptCleanVehiclePayload({ definitionState: "pending" });
    await refreshStatus();
    state.vehicleLibrary = await api("/api/vehicles");
    await refreshVehicleDiagnostics(state.vehiclePayload?.data || {});
    renderSetup();
    setSaveStatus(successMessage);
    return payload;
  } catch (error) {
    setSaveStatus(error.message || "Could not save vehicle");
    renderRailActions();
    return null;
  }
}

async function saveVehicleAs({ useNameInput = true, actionKey = "rail-save-vehicle" } = {}) {
  if (state.vehicleSaving) return null;
  state.vehicleSaving = true;
  state.busyAction = actionKey;
  renderBusyActionSurfaces();
  try {
    const payload = await saveVehicleEdits({ successMessage: "Vehicle edits saved" });
    if (!payload) return null;
    if(window.BobSimStudies?.editingVehicle()){setSaveStatus("Study vehicle saved");return payload;}
    const nameInput = document.getElementById("save-vehicle-name");
    const name = useNameInput && nameInput?.value.trim() ? nameInput.value.trim() : activeVehicleName();
    setSaveStatus(`Saving ${name}...`);
    try {
      state.vehicleLibrary = await api("/api/vehicles/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      state.selectedVehicleSource = state.vehicleLibrary.saved?.id || "active";
      await refreshStatus();
      await refreshSavedResults();
      await refreshResultSources();
      await refreshProcessingWorkflows();
      renderSetup();
      setSaveStatus(`Saved ${name}`);
      return state.vehicleLibrary;
    } catch (error) {
      setSaveStatus(error.message || "Could not save vehicle config");
      renderRailActions();
      return null;
    }
  } finally {
    state.vehicleSaving = false;
    if (state.busyAction === actionKey) state.busyAction = null;
    renderBusyActionSurfaces();
  }
}

async function saveRawVehicle() {
  setSaveStatus("Saving raw vehicle...");
  try {
    const raw=document.getElementById("config-text").value;
    const payload = window.BobSimStudies?.editingVehicle()
      ? await window.BobSimStudies.saveVehicle({raw})
      : await api("/api/configs/vehicle", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "raw", text: raw }),
      });
    state.vehiclePayload = payload;
    acceptCleanVehiclePayload({ definitionState: "pending" });
    await refreshStatus();
    state.vehicleLibrary = await api("/api/vehicles");
    await refreshSavedResults();
    await refreshResultSources();
    await refreshProcessingWorkflows();
    await refreshVehicleDiagnostics(state.vehiclePayload?.data || {});
    renderSetup();
    setSaveStatus("Saved raw vehicle");
  } catch (error) {
    setSaveStatus(error.message || "Could not save raw vehicle");
    renderRailActions();
  }
}

async function loadVehicleSource() {
  const sourceId = document.getElementById("vehicle-library-picker").value;
  await loadVehicleSourceById(sourceId);
}

async function loadVehicleSourceById(sourceId) {
  window.BobSimStudies?.clearVehicle();
  state.vehiclePayload = await api("/api/vehicles/load", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source_id: sourceId }),
  });
  acceptCleanVehiclePayload();
  state.vehiclePreviewFit = null;
  await refreshStatus();
  state.vehicleLibrary = await api("/api/vehicles");
  await refreshSavedResults();
  await refreshResultSources();
  await refreshProcessingWorkflows();
  await refreshVehicleDiagnostics(state.vehiclePayload?.data || {});
  state.selectedVehicleSource = "active";
  renderSetup();
}

async function loadVehicleFromStart() {
  const sourceId = document.getElementById("start-load-picker")?.value;
  if (!sourceId || startActionBusy()) return;
  state.busyAction = "start-load";
  state.vehicleStartError = "";
  renderVehicleStartModal();
  try {
    await loadVehicleSourceById(sourceId);
    state.vehicleStartOpen = false;
    render();
  } catch (error) {
    state.vehicleStartError = error.message || "Could not load vehicle";
    setSaveStatus(state.vehicleStartError);
    renderVehicleStartModal();
  } finally {
    if (state.busyAction === "start-load") state.busyAction = null;
    renderBusyActionSurfaces();
  }
}

async function createVehicleFromStart() {
  window.BobSimStudies?.clearVehicle();
  const templateId = document.getElementById("start-template-picker")?.value;
  const name = document.getElementById("start-vehicle-name")?.value.trim() || nextVehicleName();
  if (!templateId || startActionBusy()) return;
  state.busyAction = "start-create";
  state.vehicleStartError = "";
  renderVehicleStartModal();
  try {
    state.vehiclePayload = await api("/api/vehicle-template", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ template_id: templateId }),
    });
    state.vehiclePayload = await api("/api/configs/vehicle", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: "patch",
        values: { [JSON.stringify(["vehicle", "name"])]: name },
      }),
    });
    acceptCleanVehiclePayload();
    state.vehiclePreviewFit = null;
    await refreshStatus();
    state.vehicleLibrary = await api("/api/vehicles/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    await refreshStatus();
    await refreshSavedResults();
    await refreshResultSources();
    await refreshProcessingWorkflows();
    await refreshVehicleDiagnostics(state.vehiclePayload?.data || {});
    await refreshTireTemplates();
    if (state.tireTemplates?.templates?.length) {
      await loadTirTemplate(defaultTirTemplateName());
    }
    state.selectedVehicleSource = state.vehicleLibrary.saved?.id || "active";
    state.vehicleStartOpen = false;
    const saveName = document.getElementById("save-vehicle-name");
    if (saveName) saveName.value = name;
    render();
  } catch (error) {
    state.vehicleStartError = error.message || "Could not create vehicle";
    setSaveStatus(state.vehicleStartError);
    renderVehicleStartModal();
  } finally {
    if (state.busyAction === "start-create") state.busyAction = null;
    renderBusyActionSurfaces();
  }
}

async function importVehicleFile(file, { actionKey = "start-import" } = {}) {
  window.BobSimStudies?.clearVehicle();
  if (!file || startActionBusy()) return;
  state.busyAction = actionKey;
  state.vehicleStartError = "";
  renderVehicleStartModal();
  try {
    const text = await file.text();
    state.vehiclePayload = await api("/api/configs/vehicle", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "raw", text }),
    });
    acceptCleanVehiclePayload();
    await refreshStatus();
    state.vehicleLibrary = await api("/api/vehicles");
    state.vehicleTemplates = await api("/api/vehicle-templates");
    await refreshSavedResults();
    await refreshResultSources();
    await refreshProcessingWorkflows();
    await refreshVehicleDiagnostics(state.vehiclePayload?.data || {});
    await refreshTireTemplates();
    if (state.tireTemplates?.templates?.length) {
      await loadTirTemplate(defaultTirTemplateName());
    }
    state.selectedVehicleSource = "active";
    state.vehicleStartOpen = false;
    document.getElementById("save-vehicle-name").value = file.name.replace(/\.(ya?ml)$/i, "");
    render();
  } catch (error) {
    state.vehicleStartError = error.message || "Could not import vehicle";
    setSaveStatus(state.vehicleStartError);
    renderVehicleStartModal();
  } finally {
    if (state.busyAction === actionKey) state.busyAction = null;
    renderBusyActionSurfaces();
  }
}

async function deleteSelectedVehicleConfig() {
  const selected = selectedVehicleLibraryItem();
  if (selected?.type !== "saved") return;
  const confirmed = window.confirm(`Delete saved vehicle config "${selected.label}"?`);
  if (!confirmed) return;
  state.vehicleLibrary = await api("/api/vehicles/delete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source_id: selected.id }),
  });
  state.selectedVehicleSource = "active";
  renderSetup();
}

async function applySimConfigEdits() {
  if (!state.simConfigPayload) return null;
  let values;
  try {
    values = collectSimConfigValues({ reportInvalid: true });
  } catch (error) {
    const status = document.getElementById("sim-config-status");
    if (status) status.textContent = error.message;
    return null;
  }
  const payload = await api(`/api/configs/${encodeURIComponent(state.simConfigPayload.id)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode: "patch", values }),
  });
  state.simConfigPayload = payload;
  if (state.selectedSimulationId) await simulationRequest("save", {id: state.selectedSimulationId});
  acceptCleanSimConfigPayload();
  state.status = await api("/api/status");
  renderSimSetup(selectedWorkflow());
  renderWorkflows();
  renderSimulationModal();
  return payload;
}

async function applyStudyConfigEdits() {
  if (!state.studyConfigPayload) return null;
  let values;
  try {
    values = collectStudyConfigValues({ reportInvalid: true });
  } catch (error) {
    const status = document.getElementById("study-config-status");
    if (status) status.textContent = error.message;
    return null;
  }
  const payload = await api(`/api/configs/${encodeURIComponent(state.studyConfigPayload.id)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode: "patch", values }),
  });
  state.studyConfigPayload = payload;
  acceptCleanStudyConfigPayload();
  renderStudySetup(selectedStudyWorkflow());
  renderStudyDiagnostic(selectedStudyWorkflow());
  return payload;
}

async function saveStudyConfigAs() {
  const workflow = selectedStudyWorkflow();
  if (!workflow) return;
  const applied = await applyStudyConfigEdits();
  if (!applied) return;
  const name = document.getElementById("save-study-config-name")?.value || `${workflow.label} study`;
  const payload = await api("/api/sim-configs/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ workflow_id: workflow.id, name }),
  });
  state.studyConfigLibrary = payload.library;
  state.selectedStudyConfigSource = payload.saved?.id || state.selectedStudyConfigSource;
  renderStudySetup(workflow);
}

async function loadSelectedStudyConfig() {
  const sourceId = document.getElementById("study-config-picker")?.value || state.selectedStudyConfigSource;
  if (!sourceId) return;
  const payload = await api("/api/sim-configs/load", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source_id: sourceId }),
  });
  state.studyConfigPayload = payload.config;
  state.studyConfigLibrary = payload.library;
  state.selectedStudyConfigSource = payload.source?.id || sourceId;
  acceptCleanStudyConfigPayload();
  renderStudies();
}

async function deleteSelectedStudyConfig() {
  const selected = (state.studyConfigLibrary?.sources || []).find((source) => source.id === state.selectedStudyConfigSource);
  if (selected?.type !== "saved") return;
  const confirmed = window.confirm(`Delete saved study config "${selected.label}"?`);
  if (!confirmed) return;
  state.studyConfigLibrary = await api("/api/sim-configs/delete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source_id: selected.id }),
  });
  state.selectedStudyConfigSource = state.studyConfigLibrary.sources?.[0]?.id || "";
  renderStudySetup(selectedStudyWorkflow());
}

async function saveActiveResults() {
  if (!canSaveActiveResults()) {
    state.resultsStatusMessage = saveActiveResultsDisabledReason();
    renderStudies();
    return null;
  }
  const workflow = selectedWorkflow();
  const nameInput = document.getElementById("save-results-name");
  state.savingResults = true;
  state.resultsStatusMessage = "Saving active outputs";
  renderRailActions();
  renderResultSaveControls();
  try {
    const payload = await api("/api/results/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        workflow_id: workflow.id,
        name: nameInput?.value || "",
      }),
    });
    state.savedResultsPayload = { results: payload.results || [] };
    state.selectedResultId = payload.saved?.id || state.savedResultsPayload.results[0]?.id || null;
    state.status = await api("/api/status");
    state.resultsStatusMessage = "Saved active results";
    if (nameInput) nameInput.value = "";
    renderStudies();
    return payload.saved || null;
  } catch (error) {
    state.resultsStatusMessage = error.message;
    renderStudies();
    return null;
  } finally {
    state.savingResults = false;
    renderRailActions();
    renderResultSaveControls();
  }
}

async function deleteSavedResult(resultId) {
  const result = savedResults().find((item) => item.id === resultId);
  if (!result || state.deletingResultId) return;
  const label = result.label || result.workflow?.label || "archived run";
  if (!window.confirm(`Delete archived run "${label}"?`)) return;
  state.deletingResultId = resultId;
  state.resultsStatusMessage = "Deleting archived run";
  renderStudies();
  try {
    const payload = await api("/api/results/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ result_id: resultId }),
    });
    state.savedResultsPayload = { results: payload.results || [] };
    if (state.selectedResultId === resultId) {
      state.selectedResultId = state.savedResultsPayload.results[0]?.id || null;
    }
    state.status = await api("/api/status");
    await refreshResultSources();
    state.resultsStatusMessage = "Deleted archived run";
  } catch (error) {
    state.resultsStatusMessage = error.message;
  } finally {
    state.deletingResultId = null;
    renderRailActions();
    renderStudies();
  }
}

function defaultTirTemplateName() {
  const activeTemplate = state.vehiclePayload?.data?.front?.tire?.template
    || state.vehiclePayload?.data?.rear?.tire?.template;
  if (activeTemplate) return activeTemplate;
  return state.tireTemplates?.templates?.[0]?.id || "";
}

function setActiveTir(payload, { status = "" } = {}) {
  state.activeTir = payload;
  state.activeTirCleanText = payload?.text || "";
  state.tireStatusMessage = status;
}

function currentTirEditorText() {
  const editor = document.getElementById("tir-editor");
  return editor ? editor.value : state.activeTir?.text || "";
}

function activeTirDirty() {
  return Boolean(state.activeTir) && currentTirEditorText() !== (state.activeTirCleanText || "");
}

function renderTirActionState() {
  const saveButton = document.getElementById("save-tir-btn");
  const status = document.getElementById("tir-update-status");
  const spinner = document.getElementById("tir-update-spinner");
  const dirty = activeTirDirty();
  const busy = state.tireSaving || state.tirePayloadUpdating;

  if (saveButton) {
    saveButton.textContent = state.tireSaving
      ? "Saving..."
      : state.tirePayloadUpdating
      ? "Updating plot..."
      : "Save .tir + Update Plot";
    saveButton.disabled = !state.activeTir || !dirty || busy;
    saveButton.title = busy ? "Tire save or plot update in progress."
      : !state.activeTir ? "No tire file is loaded."
      : !dirty ? "The tire has no unsaved changes." : "";
  }
  if (spinner) spinner.hidden = !busy;
  if (status) {
    status.textContent = state.tireSaving
      ? "Saving .tir"
      : state.tirePayloadUpdating
      ? "Updating plot"
      : state.tireStatusMessage
        || (dirty ? "Unsaved tire edits" : state.activeTir ? "Saved" : "No .tir loaded");
  }
}

async function loadTirTemplate(name) {
  const template = name || defaultTirTemplateName();
  if (!template) return;
  setActiveTir(await api(`/api/tires/template?name=${encodeURIComponent(template)}`));
  renderTirEditorContent();
}

async function saveActiveTirTemplate() {
  if (!state.activeTir || !activeTirDirty() || state.tireSaving || state.tirePayloadUpdating) return;
  const name = document.getElementById("tir-template-picker")?.value || state.activeTir?.id || defaultTirTemplateName();
  const text = document.getElementById("tir-editor")?.value ?? state.activeTir?.text ?? "";
  state.tireSaving = true;
  state.tireStatusMessage = "";
  renderTirActionState();
  try {
    setActiveTir(await api("/api/tires/template", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, text }),
    }));
    await refreshTireTemplates();
    await refreshTirePayload(currentVehicleFormData(), { showBusy: true });
    state.tireStatusMessage = "Saved and updated plot";
    renderTirEditorContent();
    drawVehicleFromForm();
  } catch (error) {
    state.tireStatusMessage = error.message;
    renderTirActionState();
  } finally {
    state.tireSaving = false;
    renderTirActionState();
  }
}

async function importTirFile(file) {
  if (!file) return;
  const text = await file.text();
  state.tireSaving = true;
  state.tireStatusMessage = "";
  renderTirActionState();
  try {
    setActiveTir(await api("/api/tires/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: file.name, text }),
    }), { status: "Imported and updated plot" });
    await refreshTireTemplates();
    await refreshTirePayload(currentVehicleFormData(), { showBusy: true });
    renderTirEditorContent();
    drawVehicleFromForm();
  } catch (error) {
    state.tireStatusMessage = error.message;
    renderTirActionState();
  } finally {
    state.tireSaving = false;
    renderTirActionState();
  }
}

function syncActiveTirText(value) {
  if (!state.activeTir) return;
  state.activeTir = { ...state.activeTir, text: value };
  state.tireStatusMessage = "";
  renderTirActionState();
}

function renderTirEditorContent() {
  const picker = document.getElementById("tir-template-picker");
  const editor = document.getElementById("tir-editor");
  const meta = document.getElementById("tir-editor-meta");
  if (!picker || !meta) return;
  const templates = state.tireTemplates?.templates || [];
  picker.innerHTML = templates.map((template) => `
    <option value="${escapeHtml(template.id)}"${template.id === state.activeTir?.id ? " selected" : ""}>${escapeHtml(template.label)}</option>
  `).join("");
  if (state.activeTir && !templates.some((template) => template.id === state.activeTir.id)) {
    picker.innerHTML = `<option value="${escapeHtml(state.activeTir.id)}" selected>${escapeHtml(state.activeTir.label)}</option>${picker.innerHTML}`;
  }
  if (editor) editor.value = state.activeTir?.text || "";
  const data = currentVehicleFormData() || state.vehiclePayload?.data || {};
  const users = ["front", "rear"].filter((side) => data[side]?.tire?.template === state.activeTir?.id).map(humanizeToken);
  meta.textContent = state.activeTir
    ? `Editing ${state.activeTir.label || state.activeTir.id}. ${users.length ? `Used by ${users.join(" and ")}. Saving updates this shared tire file.` : "Not assigned to this vehicle."}`
    : "No .tir template loaded";
  renderTirActionState();
}

function wireTireTabs() {
  document.querySelectorAll("[data-tire-fit]").forEach((select) => {
    select.addEventListener("change", () => {
      state[select.dataset.tireFit] = select.value;
      const loadRow = document.querySelector("[data-tire-fit-load]");
      if (loadRow) loadRow.hidden = state.tireFitSlip !== "combined";
      drawVehicleFromForm();
    });
  });
  document.querySelectorAll("[data-tire-axle]").forEach((select) => {
    select.addEventListener("change", () => {
      state.activeTireAxle = select.value;
      document.querySelectorAll("[data-tire-axle-panel]").forEach((panel) => {
        panel.hidden = panel.dataset.tireAxlePanel !== state.activeTireAxle;
      });
      drawVehicleFromForm();
    });
  });
  document.querySelectorAll("[data-tire-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      state.activeTireTab = button.dataset.tireTab || "setup";
      renderVehicleEditor();
      drawVehicleFromForm();
    });
  });
}

function wireTireAssignments() {
  document.querySelectorAll("[data-tire-assignment]").forEach((select) => {
    select.addEventListener("change", () => {
      applyTirTemplateToSide(select.dataset.tireAssignment, select.value);
    });
  });
}

function wireTireLoadControls() {
  const fzSlider = document.getElementById("tire-combined-fz-slider");
  const fzValue = document.getElementById("tire-combined-fz-value");
  fzSlider?.addEventListener("input", () => {
    state.tireCombinedFzN = Number(fzSlider.value);
    if (fzValue) fzValue.textContent = `${formatNumber(currentTireCombinedFz())} N`;
    drawVehicleFromForm();
  });
  const camberSlider = document.getElementById("tire-load-camber-slider");
  const camberValue = document.getElementById("tire-load-camber-value");
  camberSlider?.addEventListener("input", () => {
    state.tireLoadCamberDeg = Number(camberSlider.value);
    if (camberValue) camberValue.textContent = `${formatSignedNumber(currentTireLoadCamberDeg())} deg`;
    drawVehicleFromForm();
  });
}

function applyTirTemplateToSide(side, name) {
  if (!["front", "rear"].includes(side) || !name) return;
  pushUndoSnapshot(snapshotVehicleState("tire-template"));
  let updated = false;
  document.querySelectorAll("#config-form [data-config-path]").forEach((input) => {
    const path = JSON.parse(input.dataset.configPath);
    if (path.join(".") === `${side}.tire.template`) {
      input.value = name;
      updated = true;
    }
  });
  if (!updated && state.vehiclePayload?.data) {
    state.vehiclePayload.data[side] ||= {};
    state.vehiclePayload.data[side].tire ||= {};
    state.vehiclePayload.data[side].tire.template = name;
  }
  loadTirTemplate(name);
  markVehicleDirty();
  queueTirePayloadRefresh();
  renderVehicleEditor();
}

function wireTireTools() {
  const tools = document.querySelector("[data-tir-tools]");
  if (!tools) return;
  renderTirEditorContent();
  document.getElementById("tir-template-picker")?.addEventListener("change", (event) => {
    loadTirTemplate(event.target.value);
  });
  document.getElementById("tir-import-input")?.addEventListener("change", (event) => {
    importTirFile(event.target.files?.[0]);
    event.target.value = "";
  });
  document.getElementById("save-tir-btn")?.addEventListener("click", saveActiveTirTemplate);
  document.getElementById("tir-editor")?.addEventListener("input", (event) => {
    syncActiveTirText(event.target.value);
  });
}

function wireTirParameterFields() {
  document.querySelectorAll("[data-tir-param]").forEach((input) => {
    input.addEventListener("input", () => {
      updateActiveTirParameter(input.dataset.tirParam, input.value);
    });
  });
}

function updateActiveTirParameter(key, value) {
  if (!state.activeTir || !key) return;
  const parsed = parseTirParameterText(state.activeTir.text || "");
  const param = parsed.params.get(String(key).toUpperCase());
  if (!param) return;
  const line = parsed.lines[param.lineIndex] || "";
  parsed.lines[param.lineIndex] = line.replace(
    /^(\s*[A-Za-z][A-Za-z0-9_]*\s*=\s*)([^$!#;]*)(.*)$/,
    (_match, prefix, _oldValue, suffix) => `${prefix}${value}${suffix}`,
  );
  state.activeTir = { ...state.activeTir, text: parsed.lines.join("\n") };
  const editor = document.getElementById("tir-editor");
  if (editor) editor.value = state.activeTir.text;
  state.tireStatusMessage = "";
  renderTirActionState();
}

function openModelicaToolchain() {
  state.toolchainModalOpen = true;
  state.toolchainInputsDirty = false;
  state.toolchainStatusMessage = "";
  renderToolchainModal();
}

function closeModelicaToolchain() {
  state.toolchainModalOpen = false;
  state.toolchainStatusMessage = "";
  renderToolchainModal();
}

function openmodelicaToolchain() {
  return state.status?.external_toolchain || {};
}

function toolchainSourceLabel(source) {
  if (!source) return "auto";
  if (source === "PATH") return "PATH";
  if (source === "saved") return "saved";
  if (source === "default") return "default";
  if (source === "omc") return "inferred";
  if (source === "omc-default") return "omc default";
  if (source.startsWith("env:")) return source.slice(4);
  return source.replaceAll("-", " ");
}

function toolchainPathLabel(path, source, fallback) {
  if (!path) return fallback;
  return `${path} (${toolchainSourceLabel(source)})`;
}

function existingToolchainCandidates(items = [], current = "") {
  const seen = new Set();
  return items
    .filter((item) => item?.exists && item.path && item.path !== current)
    .filter((item) => {
      if (seen.has(item.path)) return false;
      seen.add(item.path);
      return true;
    })
    .slice(0, 6);
}

function fillToolchainInputsFromStatus() {
  const toolchain = openmodelicaToolchain();
  const settings = toolchain.settings || {};
  const omcInput = document.getElementById("toolchain-omc-input");
  const libraryInput = document.getElementById("toolchain-library-input");
  if (omcInput) {
    omcInput.value = settings.omc_path || "";
    omcInput.placeholder = toolchain.omc || "Auto-detect omc";
  }
  if (libraryInput) {
    libraryInput.value = settings.library_path || "";
    libraryInput.placeholder = toolchain.openmodelica_library || "Use omc defaults";
  }
}

function renderToolchainCandidates(toolchain) {
  const container = document.getElementById("toolchain-candidates");
  if (!container) return;
  const omcCandidates = existingToolchainCandidates(toolchain.omc_candidates, toolchain.settings?.omc_path || toolchain.omc);
  const libraryCandidates = existingToolchainCandidates(
    toolchain.library_candidates,
    toolchain.settings?.library_path || toolchain.openmodelica_library,
  );
  const buttons = [
    ...omcCandidates.map((item) => ({ field: "toolchain-omc-input", label: `omc: ${item.path}`, path: item.path })),
    ...libraryCandidates.map((item) => ({ field: "toolchain-library-input", label: `lib: ${item.path}`, path: item.path })),
  ];
  container.innerHTML = buttons.map((button) => `
    <button class="ghost-button" type="button" data-toolchain-field="${escapeHtml(button.field)}" data-toolchain-path="${escapeHtml(button.path)}" title="${escapeHtml(button.path)}">${escapeHtml(button.label)}</button>
  `).join("");
  container.querySelectorAll("[data-toolchain-field]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.toolchainField);
      if (!input) return;
      input.value = button.dataset.toolchainPath || "";
      state.toolchainInputsDirty = true;
    });
  });
}

function renderToolchainModal() {
  const modal = document.getElementById("toolchain-modal");
  if (!modal) return;
  modal.hidden = !state.toolchainModalOpen;
  if (!state.toolchainModalOpen) return;

  const toolchain = openmodelicaToolchain();
  const subtitle = document.getElementById("toolchain-modal-subtitle");
  const activeOmc = document.getElementById("toolchain-active-omc");
  const activeLibrary = document.getElementById("toolchain-active-library");
  const saveButton = document.getElementById("toolchain-save-btn");
  const resetButton = document.getElementById("toolchain-reset-btn");
  const status = document.getElementById("toolchain-status");

  if (subtitle) subtitle.textContent = toolchain.reason || "";
  if (activeOmc) {
    activeOmc.textContent = toolchainPathLabel(toolchain.omc, toolchain.omc_source, "Not found");
  }
  if (activeLibrary) {
    activeLibrary.textContent = toolchainPathLabel(
      toolchain.openmodelica_library,
      toolchain.openmodelica_library_source,
      "omc default",
    );
  }
  if (!state.toolchainInputsDirty) fillToolchainInputsFromStatus();
  renderToolchainCandidates(toolchain);
  for (const button of [saveButton, resetButton]) {
    if (!button) continue;
    button.disabled = state.toolchainSaving;
    button.title = state.toolchainSaving ? "Toolchain settings are being saved." : "";
  }
  if (status) status.textContent = state.toolchainSaving ? "Saving." : state.toolchainStatusMessage;
}

async function saveOpenModelicaToolchain() {
  const payload = {
    omc_path: document.getElementById("toolchain-omc-input")?.value || "",
    library_path: document.getElementById("toolchain-library-input")?.value || "",
  };
  state.toolchainSaving = true;
  state.toolchainStatusMessage = "";
  renderToolchainModal();
  try {
    state.status.external_toolchain = await api("/api/toolchain/openmodelica", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.toolchainInputsDirty = false;
    state.toolchainStatusMessage = "Saved.";
    await refreshStatus();
  } catch (error) {
    state.toolchainStatusMessage = error.message;
  } finally {
    state.toolchainSaving = false;
    render();
  }
}

async function resetOpenModelicaToolchain() {
  state.toolchainSaving = true;
  state.toolchainStatusMessage = "";
  renderToolchainModal();
  try {
    state.status.external_toolchain = await api("/api/toolchain/openmodelica", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reset: true }),
    });
    state.toolchainInputsDirty = false;
    state.toolchainStatusMessage = "Auto detection restored.";
    await refreshStatus();
  } catch (error) {
    state.toolchainStatusMessage = error.message;
  } finally {
    state.toolchainSaving = false;
    render();
  }
}

function selectedSimulation() {
  return state.simulationWorkspace?.simulations?.find(item => item.id === state.selectedSimulationId) || null;
}

async function simulationRequest(action, values = {}) {
  const vehicleKey = activeVehicleKey();
  const savedSettings = resultSettingsSave;
  await savedSettings;
  const payload = await api("/api/simulations", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({action, vehicle_key: vehicleKey, study_id:window.BobSimStudies?.simulationScope(), ...values})});
  if (savedSettings !== resultSettingsSave) {
    Object.assign(payload, await savedSimulationWorkspace());
    if (payload.simulation) payload.simulation = payload.simulations.find(item => item.id === payload.simulation.id) || payload.simulation;
  }
  if (activeVehicleKey() !== vehicleKey) throw new Error("The active vehicle changed. Reopen the simulation.");
  state.simulationWorkspace = payload;
  await window.BobSimStudies?.refreshOutline();
  return payload;
}

async function saveSimulationEdits() {
  if (!state.selectedSimulationId) return;
  if (state.dirtySimConfig && !await applySimConfigEdits()) throw new Error("Check the simulation inputs.");
}

async function openSimulationHome() {
  await saveSimulationEdits();
  state.selectedSimulationId = null;
  state.selectedVisualizationId = null;
  state.simulationOverview = null;
  state.simModalOpen = false;
  state.simulationGgvEditor = false;
  setView("standard");
}

async function openSimulationOverview(id) {
  await saveSimulationEdits();
  const simulation = state.simulationWorkspace?.simulations?.find(item => item.id === id);
  if (!simulation) throw new Error("Simulation no longer available.");
  state.selectedSimulationId = id;
  state.selectedVisualizationId = null;
  state.simulationOverview = {id};
  state.simModalOpen = false;
  state.simulationGgvEditor = false;
  setView("standard");
}

function renderSimulationOverview() {
  const panel = document.getElementById("simulation-overview");
  const selection = state.simulationOverview;
  const simulation = selectedSimulation();
  const visible = state.view === "standard" && !state.simModalOpen
    && !state.simulationGgvEditor && (selection?.id && simulation?.id === selection.id);
  panel.hidden = !visible;
  if (!visible) return false;
  const workflow = state.status?.workflows?.find(item => item.id === simulation.workflow_id) || {id: simulation.workflow_id};
  const meta = simWorkflowMeta(workflow);
  if (document.activeElement?.id === "simulation-instance-name" && document.activeElement.dataset.simulationId === simulation.id) return true;
  const busy = (state.status?.jobs || []).some(job => ["queued", "running"].includes(job.status));
  const methodOpen = panel.querySelector(".simulation-method-disclosure")?.open;
  panel.innerHTML = `<header><h2><input id="simulation-instance-name" data-simulation-id="${escapeHtml(simulation.id)}" aria-label="Simulation name" maxlength="120" value="${escapeHtml(simulation.name)}"${busy ? ' disabled title="Simulation names are locked while a job runs."' : ''}></h2><p>${escapeHtml(meta.summary)}</p></header>
    ${window.BobSimStudyInsights?.outputsHtml(workflow.id) || ""}
    ${simulationDependencyHtml(simulation, workflow)}
    <details class="simulation-method-disclosure"${methodOpen ? " open" : ""}><summary>Method</summary>${simulationMethodHtml(workflow)}</details>`;
  panel.querySelectorAll("[data-overview-input]").forEach(button => {
    button.onclick = () => workspaceAction(() => showSimulationInputPicker(simulation.id, button.dataset.overviewInput));
  });
  panel.querySelectorAll("[data-overview-source]").forEach(button => {
    button.onclick = () => workspaceAction(() => openSimulationOverview(button.dataset.overviewSource));
  });
  panel.querySelector("[data-overview-setup]").onclick = () => workspaceAction(() => openSimulation(simulation.id));
  const vehicleButton = panel.querySelector("[data-overview-vehicle]");
  if (vehicleButton) vehicleButton.onclick = () => setView("setup");
  panel.querySelector("[data-overview-run]").hidden = Boolean(window.BobSimStudies?.simulationScope());
  panel.querySelector("[data-overview-run]").onclick = () => workspaceAction(async () => {
    await openSimulation(simulation.id);
    await startSelectedWorkflow();
    state.simModalOpen = false;
    state.simulationOverview = {id: simulation.id};
    renderStandard();
  });
  panel.querySelector("[data-overview-results]").onclick = () => workspaceAction(async () => {
    await saveSimulationEdits();
    state.selectedResultId = panel.querySelector("[data-overview-results]").dataset.overviewResults;
    state.selectedVisualizationId = null;
    state.simModalOpen = false;
    setView("studies");
  });
  const name = document.getElementById("simulation-instance-name");
  name.onchange = () => {
    name.value = name.value.trim() || simulation.name;
    workspaceAction(() => renameSimulation(simulation.id, name.value));
  };
  name.onkeydown = event => {
    if (event.key === "Escape") { name.value = simulation.name; name.blur(); }
    if (event.key === "Enter") name.blur();
  };
  return true;
}

function simulationDependencyHtml(simulation, workflow) {
  const busy = (state.status?.jobs || []).find(job => ["queued", "running"].includes(job.status));
  const ready = !busy && canRunStandardWorkflow(workflow);
  const reason = busy ? `${busy.label} is ${busy.status}.` : standardWorkflowLockedMessage(workflow);
  const result = savedResults().find(run => run.vehicle_key === activeVehicleKey() && run.simulation?.id === simulation.id);
  const linked = workflow.id === "lap-qss";
  const inputs = linked ? [["ggv", "GGV", simulation.ggv_source_id, simulation.ggv_input],
    ["racing-line", "Racing line", simulation.racing_line_source_id, simulation.racing_line_input]].map(([kind, label, source, input]) => {
      const status = source ? input?.status || "Unavailable" : "Not linked";
      const detail = input?.status === "Ready" && kind === "ggv" ? `Ready · ${input.model_dof} DOF · ${formatPlotTick(input.power_limit_w / 1000)} kW` : status;
      return `<div class="simulation-input-tile ${source ? "" : "missing"} ${source && status !== "Ready" ? "needs-update" : ""}">
        <button type="button" ${source ? `data-overview-source="${escapeHtml(source)}"` : `data-overview-input="${kind}"`} title="${escapeHtml(input?.message || `Connect a ${label} analysis`)}"><span class="context-label">${label}</span><strong>${escapeHtml(source ? input?.name || label : `+ ${label}`)}</strong><small>${escapeHtml(detail)}</small></button>
        ${source ? `<button type="button" class="simulation-input-change" data-overview-input="${kind}" aria-label="Change ${label} connection" title="Change connection">${simulationTreeIcon("link")}</button>` : ""}
      </div>`;
    }).join("") : `<div class="simulation-input-tile"><button type="button" data-overview-vehicle><span class="context-label">Vehicle</span><strong>${escapeHtml(activeVehicleName())}</strong><small>${state.dirtyVehicle ? "Unsaved changes" : "Setup"}</small></button></div>`;
  const context = linked ? (simulation.ggv_input?.status === "Ready" ? `${simulation.ggv_input.model_dof} DOF · linked GGV` : "Model from linked GGV")
    : workflow.id === "racing-line" ? "Track boundaries · vehicle clearance"
    : workflow.id === "lap-transient" ? "Generated QSS reference · feedback driver"
    : simulation.model ? `${simulation.model.engine} · ${simulation.model.fidelity}` : workflowModelLabel(workflow);
  return `<div class="simulation-dependencies" aria-label="Simulation inputs and results">
    <div class="simulation-dependency-inputs ${linked ? "paired" : ""}">${inputs}</div>
    <div class="simulation-dependency-analysis"><span class="context-label">${escapeHtml(simWorkflowMeta(workflow).title)}</span><strong>${escapeHtml(context)}</strong>
      <div class="simulation-overview-actions"><button type="button" class="ghost-button" data-overview-setup>Setup</button><button type="button" class="run-button" data-overview-run${ready ? "" : " disabled"} title="${escapeHtml(reason)}">${busy?.simulation?.id === simulation.id ? "Running" : "Run"}</button></div>
      ${!ready && reason ? `<small class="simulation-dependency-status">${escapeHtml(reason)}</small>` : ""}
    </div>
    <button type="button" class="simulation-dependency-results" data-overview-results="${escapeHtml(result?.id || "")}"${result ? "" : ' disabled title="Available after a successful run"'}>${simulationTreeIcon("report")}<strong>Results</strong><small>${result ? (linked && [simulation.ggv_input, simulation.racing_line_input].some(input => input?.status !== "Ready") ? "Saved run · inputs need update" : "Latest saved run") : "Not run"}</small></button>
  </div>`;
}

async function showSimulationInputPicker(id, kind) {
  await saveSimulationEdits();
  const label = kind === "ggv" ? "GGV" : "Racing line";
  const simulation = state.simulationWorkspace.simulations.find(item => item.id === id);
  const sourceId = kind === "ggv" ? simulation.ggv_source_id : simulation.racing_line_source_id;
  const candidates = state.simulationWorkspace.simulations.filter(item => item.workflow_id === kind);
  const dialog = document.createElement("dialog");
  dialog.className = "simulation-picker simulation-input-picker";
  dialog.setAttribute("aria-label", `${label} connection`);
  dialog.innerHTML = `<header class="simulation-picker-header"><h2>${label}</h2><button type="button" class="ghost-button" data-close aria-label="Close">×</button></header>
    <div class="simulation-input-options">${candidates.map(item => {
      const hasRun = savedResults().some(run => run.vehicle_key === activeVehicleKey() && run.simulation?.id === item.id);
      return `<button type="button" data-connect="${escapeHtml(item.id)}" aria-pressed="${item.id === sourceId}"><strong>${escapeHtml(item.name)}</strong><small>${item.id === sourceId ? "Connected" : hasRun ? "Saved result" : "Not run"}</small></button>`;
    }).join("")}<button type="button" data-create>+ New ${label}</button></div>
    ${sourceId ? '<button type="button" class="ghost-button" data-disconnect>Disconnect</button>' : ""}<p role="status"></p>`;
  document.body.append(dialog);
  dialog.onclose = () => dialog.remove();
  dialog.querySelector("[data-close]").onclick = () => dialog.close();
  const action = kind === "ggv" ? "set-ggv" : "set-racing-line";
  const perform = async callback => {
    dialog.querySelectorAll("button").forEach(button => { button.disabled = true; });
    try { await callback(); dialog.close(); }
    catch (error) { dialog.querySelector('[role="status"]').textContent = error.message; dialog.querySelectorAll("button").forEach(button => { button.disabled = false; }); }
  };
  dialog.querySelectorAll("[data-connect]").forEach(button => {
    button.onclick = () => perform(async () => {
      await simulationRequest(action, {id, source_id: button.dataset.connect});
      await (window.BobSimStudies?.simulationScope() ? openSimulation(id) : openSimulationOverview(id));
    });
  });
  dialog.querySelector("[data-disconnect]")?.addEventListener("click", () => perform(async () => {
    await simulationRequest(action, {id, source_id: null});
    await (window.BobSimStudies?.simulationScope() ? openSimulation(id) : openSimulationOverview(id));
  }));
  dialog.querySelector("[data-create]").onclick = () => perform(async () => {
    const created = await configureSimulationWorkflow(kind);
    await simulationRequest(action, {id, source_id: created});
    await (window.BobSimStudies?.simulationScope() ? openSimulation(created) : openSimulationOverview(created));
  });
  dialog.showModal();
}

async function renameSimulation(id, name) {
  const simulation = state.simulationWorkspace?.simulations?.find(item => item.id === id);
  try {
    if (name.trim() && name.trim() !== simulation?.name) await simulationRequest("rename", {id, name: name.trim()});
  } finally {
    renderSimulationWorkspace();
  }
}

async function renameSignalExplorer(id, childId, name) {
  const child = state.simulationWorkspace?.simulations?.find(item => item.id === id)?.visualizations?.find(item => item.id === childId);
  try {
    if (name.trim() && name.trim() !== child?.name) {
      await simulationRequest("rename-visualization", {id, child_id: childId, name: name.trim()});
    }
  } finally {
    renderSimulationWorkspace();
    renderSignalExplorerName();
  }
}

function renderSignalExplorerName() {
  const name = document.getElementById("signal-explorer-name");
  if (!name) return;
  const child = resultVisualization();
  if (document.activeElement !== name) name.value = child?.name || "Signal Explorer";
  name.readOnly = child?.kind !== "signals";
  name.disabled = (state.status?.jobs || []).some(job => ["queued", "running"].includes(job.status));
  name.title = name.disabled ? "Names are locked while a job runs." : "";
  name.onchange = () => {
    if (child?.kind !== "signals") return;
    name.value = name.value.trim() || child.name;
    workspaceAction(() => renameSignalExplorer(state.selectedSimulationId, child.id, name.value));
  };
  name.onkeydown = event => {
    if (child?.kind !== "signals") return;
    if (event.key === "Escape") { name.value = child.name; name.blur(); }
    if (event.key === "Enter") name.blur();
  };
}

let simulationSetupPending = null;

function openSimulation(id) {
  if (simulationSetupPending) return simulationSetupPending;
  const loading = document.getElementById("simulation-setup-loading");
  const detail = document.getElementById("simulation-detail");
  const simulation = state.simulationWorkspace?.simulations?.find(item => item.id === id);
  if (loading) {
    loading.querySelector("[data-setup-loading-label]").textContent = `Opening ${simulation?.name || "simulation"} setup…`;
    loading.hidden = false;
  }
  detail?.setAttribute("aria-busy", "true");
  simulationSetupPending = loadSimulationSetup(id).finally(() => {
    if (loading) loading.hidden = true;
    detail?.removeAttribute("aria-busy");
    simulationSetupPending = null;
  });
  return simulationSetupPending;
}

let simulationReadinessPending = null;
function refreshSimulationReadiness(id) {
  // Loading an editor does not change the vehicle or native binaries. Refresh
  // readiness without blocking navigation or rebuilding a form being edited.
  if (!simulationReadinessPending) {
    simulationReadinessPending = refreshStatus().finally(() => {simulationReadinessPending=null;});
  }
  simulationReadinessPending.then(() => {
    if (state.selectedSimulationId === id) renderTopbar();
  }).catch(error => console.warn('Could not refresh simulation readiness', error));
}

async function loadSimulationSetup(id) {
  state.simulationOverview = null;
  const running = (await api("/api/jobs")).jobs.find(job =>
    job.simulation?.id === id && ["queued", "running"].includes(job.status));
  if (running) {
    await saveSimulationEdits();
    state.selectedSimulationId = id;
    state.selectedVisualizationId = null;
    state.simulationGgvEditor = false;
    state.selectedWorkflowId = running.workflow_id;
    state.selectedJobId = running.id;
    document.getElementById("run-log-menu").open = true;
    state.simulationCatalogOpen = false;
    state.simModalOpen = true;
    await refreshSelectedSimConfig();
    setView("standard");
    refreshSimulationReadiness(id);
    return;
  }
  state.selectedVisualizationId = null;
  state.simulationGgvEditor = false;
  await saveSimulationEdits();
  const payload = await simulationRequest("load", {id});
  document.getElementById("run-log-menu").open = false;
  state.selectedSimulationId = id;
  state.selectedWorkflowId = payload.simulation.workflow_id;
  state.simConfigPayload = payload.config;
  acceptCleanSimConfigPayload();
  state.simulationCatalogOpen = false;
  state.simModalOpen = true;
  setView("standard");
  refreshSimulationReadiness(id);
}

async function showSimulationCatalog(group = activeSimulationGroup) {
  await saveSimulationEdits();
  state.simulationCatalogOpen = true;
  activeSimulationGroup = group;
  document.getElementById("simulation-catalog-status").textContent = "";
  renderWorkflows();
  renderSimulationCatalog();
}

function renderSimulationCatalog() {
  const dialog = document.getElementById("simulation-catalog");
  if (state.simulationCatalogOpen && !dialog.open) dialog.showModal();
  else if (!state.simulationCatalogOpen && dialog.open) dialog.close();
}

function closeSimulationCatalog() {
  state.simulationCatalogOpen = false;
  renderSimulationCatalog();
}

function wireSimulationCatalog() {
  const dialog = document.getElementById("simulation-catalog");
  // The picker is shared by Study and the standalone simulation workspace.
  document.body.append(dialog);
  document.querySelector("[data-close-simulation-catalog]").onclick = closeSimulationCatalog;
  dialog.onclose = () => { state.simulationCatalogOpen = false; renderSimulationWorkspace(); };
}

function workspaceAction(action) {
  if (state.simulationNavigating) return;
  state.simulationNavigating = true;
  const finish = window.BobSimActivity?.begin("Opening selection…") || (() => {});
  document.getElementById("simulation-workspace-status").textContent = "";
  Promise.resolve().then(action).catch(error => {
    document.getElementById("simulation-workspace-status").textContent = error.message;
  }).finally(() => { state.simulationNavigating = false; finish(); });
}

function openSimulationVisualization(child) {
  const key = JSON.stringify([activeVehicleKey(), state.selectedSimulationId, child.id, child.run_id]);
  if (state.resultViewKey !== key) {
    state.resultViewKey = key;
    state.resultSignalSearch = "";
    state.resultPlotStatus = "idle";
    state.selectedResultSourcePath = null;
    state.resultSourceDetail = null;
    state.resultPlotPayload = null;
    state.resultBaselinePayload = null;
    state.resultComparison = null;
    state.resultComparisonMessage = "";
  }
  state.selectedVisualizationId = child.id;
  state.simModalOpen = false;
  state.simulationGgvEditor = false;
  if (child.kind === "replay") {
    if (child.error && !child.run_id) { window.alert(child.error); return; }
    document.getElementById("replay-view").dataset.capture = child.run_id || `pending:${state.selectedSimulationId}`;
    setView("replay");
  } else {
    state.selectedResultId = child.run_id;
    setView("studies");
  }
}

async function openSimulationGgv(id) {
  await openSimulation(id);
}

function drawSimulationGgvConnections() {
  const tree = document.getElementById("simulation-tree");
  const svg = document.getElementById("simulation-ggv-connections");
  if (!tree || !svg) return;
  const bounds = tree.getBoundingClientRect();
  const visible = node => node?.getClientRects().length > 0;
  const sources = [...tree.querySelectorAll("[data-ggv-source]")];
  const titles = [...tree.querySelectorAll("[data-simulation-id]")];
  svg.setAttribute("viewBox", `0 0 ${bounds.width} ${bounds.height}`);
  svg.innerHTML = [...tree.querySelectorAll("[data-ggv-linked]")].map(input => {
    const sourceId = input.dataset.ggvLinked;
    const source = sources.find(node => node.dataset.ggvSource === sourceId && visible(node))
      || titles.find(node => node.dataset.simulationId === sourceId && visible(node));
    const target = visible(input) ? input : titles.find(node => node.dataset.simulationId === input.dataset.simulationGgv && visible(node));
    if (!source || !target) return "";
    const a = source.getBoundingClientRect(), b = target.getBoundingClientRect();
    const sx = a.right - bounds.left, sy = a.top + a.height / 2 - bounds.top;
    const tx = b.right - bounds.left, ty = b.top + b.height / 2 - bounds.top;
    const lane = bounds.width - 8;
    return `<path d="M${sx} ${sy}H${lane}V${ty}H${tx}"/><circle cx="${sx}" cy="${sy}" r="2.5"/><path d="m${tx + 4} ${ty - 3}-4 3 4 3"/>`;
  }).join("");
}

function wireSimulationGgvDrag() {
  const tree = document.getElementById("simulation-tree");
  let sourceId = null;
  const clear = () => tree.querySelectorAll(".ggv-drop-target").forEach(node => node.classList.remove("ggv-drop-target"));
  const targetFor = event => {
    const branch = event.target.closest("[data-simulation-branch]");
    const input = event.target.closest("[data-input-kind]");
    const source = state.simulationWorkspace?.simulations?.find(item => item.id === sourceId);
    if (input && input.dataset.inputKind !== source?.workflow_id) return null;
    return sourceId && state.simulationWorkspace?.simulations?.some(item =>
      item.id === branch?.dataset.simulationBranch && item.workflow_id === "lap-qss") ? branch : null;
  };
  const connect = id => {
    const source = state.simulationWorkspace.simulations.find(item => item.id === sourceId);
    sourceId = null;
    clear();
    return workspaceAction(async () => {
      await saveSimulationEdits();
      await simulationRequest(source.workflow_id === "racing-line" ? "set-racing-line" : "set-ggv", {id, source_id: source.id});
      await openSimulationGgv(id);
    });
  };
  tree.addEventListener("keydown", event => {
    if (event.key === "Escape") { sourceId = null; clear(); return; }
    const source = event.target.closest("[data-ggv-source]");
    if (event.key === " " && source) {
      event.preventDefault();
      clear();
      sourceId = source.dataset.ggvSource;
      const kind = state.simulationWorkspace.simulations.find(item => item.id === sourceId)?.workflow_id;
      tree.querySelectorAll(`[data-input-kind="${kind}"]`).forEach(node => node.classList.add("ggv-drop-target"));
    } else if (event.key === "Enter" && event.target.closest("[data-input-kind]") && targetFor(event)) {
      event.preventDefault();
      connect(targetFor(event).dataset.simulationBranch);
    }
  });
  tree.addEventListener("dragstart", event => {
    sourceId = event.target.closest("[data-ggv-source]")?.dataset.ggvSource || null;
    if (!sourceId) return;
    event.dataTransfer.setData("text/plain", sourceId);
    event.dataTransfer.effectAllowed = "link";
  });
  tree.addEventListener("dragover", event => {
    clear();
    const target = targetFor(event);
    if (!target) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "link";
    target.classList.add("ggv-drop-target");
  });
  tree.addEventListener("dragleave", event => {
    if (!tree.contains(event.relatedTarget)) clear();
  });
  tree.addEventListener("dragend", () => { sourceId = null; clear(); });
  tree.addEventListener("drop", event => {
    const target = targetFor(event);
    if (!target) return;
    event.preventDefault();
    connect(target.dataset.simulationBranch);
  });
}

function wireSimulationSplitter() {
  const splitter = document.getElementById("simulation-splitter");
  const workspace = document.querySelector(".simulation-workspace");
  let width = Number(localStorage.getItem("bobsim-simulation-pane-width")) || 230;
  let pointer = null;
  const apply = value => {
    if (!workspace.clientWidth) return;
    const maximum = Math.max(180, Math.min(560, workspace.clientWidth - 360));
    width = clamp(value, 180, maximum);
    workspace.style.setProperty("--simulation-pane-width", `${width}px`);
    splitter.setAttribute("aria-valuenow", String(Math.round(width)));
    splitter.setAttribute("aria-valuemax", String(Math.round(maximum)));
  };
  const finish = event => {
    if (event.pointerId !== pointer) return;
    pointer = null;
    splitter.classList.remove("active");
    document.body.classList.remove("resizing-panes");
    localStorage.setItem("bobsim-simulation-pane-width", String(width));
  };
  splitter.addEventListener("pointerdown", event => {
    if (event.button !== 0) return;
    pointer = event.pointerId;
    splitter.setPointerCapture(pointer);
    splitter.classList.add("active");
    document.body.classList.add("resizing-panes");
    event.preventDefault();
  });
  splitter.addEventListener("pointermove", event => {
    if (event.pointerId === pointer) apply(event.clientX - workspace.getBoundingClientRect().left);
  });
  for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) splitter.addEventListener(name, finish);
  splitter.addEventListener("keydown", event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const step = event.shiftKey ? 48 : 16;
    apply(event.key === "Home" ? 180 : event.key === "End" ? 560 : width + (event.key === "ArrowLeft" ? -step : step));
    localStorage.setItem("bobsim-simulation-pane-width", String(width));
  });
  new ResizeObserver(() => apply(width)).observe(workspace);
}

function orderedSimulationGroups() {
  const ids = [...new Set([...(state.simulationWorkspace?.group_order || []), ...SIMULATION_GROUPS.map(group => group.id)])];
  return ids.map(id => SIMULATION_GROUPS.find(group => group.id === id)).filter(Boolean);
}

function simulationSiblingIds(id, scope) {
  if (scope === "group") return orderedSimulationGroups().map(group => group.id);
  const items = state.simulationWorkspace?.simulations || [];
  const item = items.find(item => item.id === id);
  return item ? items.filter(other => simulationAnalysisGroup({id: other.workflow_id})
    === simulationAnalysisGroup({id: item.workflow_id})).map(other => other.id) : [];
}

async function moveWorkspaceItem(id, scope, placement) {
  const pane = document.querySelector(".simulation-tree-pane");
  const scrollTop = pane.scrollTop;
  await simulationRequest("move", {id, scope, ...placement});
  renderSimulationWorkspace();
  pane.scrollTop = scrollTop;
  const attribute = scope === "group" ? "data-analysis-menu" : "data-simulation-menu";
  [...document.querySelectorAll(`[${attribute}]`)].find(node => node.getAttribute(attribute) === id)?.focus({preventScroll: true});
}

function wireSimulationReorder() {
  const tree = document.getElementById("simulation-tree");
  const pane = document.querySelector(".simulation-tree-pane");
  let source = null;
  let insertion = null;
  const clear = () => {
    tree.querySelectorAll(".reorder-before, .reorder-after").forEach(node => node.classList.remove("reorder-before", "reorder-after"));
    insertion = null;
  };
  tree.addEventListener("dragstart", event => {
    const handle = event.target.closest("[data-reorder-id]");
    if (!handle || state.simulationNavigating) return;
    source = {id: handle.dataset.reorderId, scope: handle.dataset.reorderScope};
    event.dataTransfer.setData("application/x-bobsim-order", JSON.stringify(source));
    event.dataTransfer.effectAllowed = "move";
    document.getElementById("simulation-context-menu").hidden = true;
  });
  tree.addEventListener("dragover", event => {
    if (!source) return;
    clear();
    const bounds = pane.getBoundingClientRect();
    if (event.clientY < bounds.top + 32) pane.scrollTop -= 16;
    else if (event.clientY > bounds.bottom - 32) pane.scrollTop += 16;
    const selector = source.scope === "group" ? "[data-analysis-group]" : "[data-simulation-branch]";
    const target = event.target.closest(selector);
    const id = source.scope === "group" ? target?.dataset.analysisGroup : target?.dataset.simulationBranch;
    if (!id || id === source.id || !simulationSiblingIds(source.id, source.scope).includes(id)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    const box = target.getBoundingClientRect();
    const position = event.clientY < box.top + box.height / 2 ? "before" : "after";
    target.classList.add(`reorder-${position}`);
    insertion = {target_id: id, position};
  });
  tree.addEventListener("dragleave", event => { if (!tree.contains(event.relatedTarget)) clear(); });
  tree.addEventListener("drop", event => {
    if (!source || !insertion) return;
    event.preventDefault();
    const item = source, placement = insertion;
    source = null;
    clear();
    workspaceAction(() => moveWorkspaceItem(item.id, item.scope, placement));
  });
  tree.addEventListener("dragend", () => { source = null; clear(); });
  tree.addEventListener("keydown", event => { if (event.key === "Escape") { source = null; clear(); } });
}

function wireSimulationContextMenu() {
  const tree = document.getElementById("simulation-tree");
  const menu = document.getElementById("simulation-context-menu");
  const pane = document.querySelector(".simulation-tree-pane");
  let menuScrollTop = 0;
  let target = null;
  let targetScope = "simulation";
  let trigger = null;
  const close = (restoreFocus = false) => {
    menu.hidden = true;
    trigger?.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger?.focus();
  };
  const open = (id, x, y, element, scope = "simulation") => {
    target = id;
    targetScope = scope;
    menuScrollTop = pane.scrollTop;
    trigger?.setAttribute("aria-expanded", "false");
    trigger = element;
    const simulation = state.simulationWorkspace?.simulations?.find(item => item.id === id);
    const modelica = Boolean(simulation?.supports_animation);
    for (const button of menu.querySelectorAll("button")) {
      const actions = scope === "group" ? ["add", "move-up", "move-down"] : scope === "results" ? ["replay", "signals"] : ["rename", "move-up", "move-down", "duplicate", "delete"];
      button.hidden = !actions.includes(button.dataset.action) || (button.dataset.action === "replay" && !modelica);
      const hasAnimation = Boolean(simulation?.visualizations?.some(child => child.kind === "replay"));
      button.disabled = button.dataset.action === "replay" && (!modelica || hasAnimation);
      button.title = button.disabled ? hasAnimation ? "This simulation already has an animation."
        : "Animation is available for Modelica simulations." : "";
    }
    const siblings = simulationSiblingIds(id, scope);
    const index = siblings.indexOf(id);
    for (const [action, blocked] of [["move-up", index <= 0], ["move-down", index < 0 || index === siblings.length - 1]]) {
      const button = menu.querySelector(`[data-action="${action}"]`);
      button.disabled = blocked;
      button.title = blocked ? "Already at the end of this group." : "";
    }
    menu.hidden = false;
    menu.style.left = `${clamp(x, 8, window.innerWidth - menu.offsetWidth - 8)}px`;
    menu.style.top = `${clamp(y, 8, window.innerHeight - menu.offsetHeight - 8)}px`;
    trigger?.setAttribute("aria-expanded", "true");
    menu.querySelector("button:not([hidden]):not([disabled])").focus({preventScroll: true});
  };
  tree.addEventListener("contextmenu", event => {
    const results = event.target.closest("[data-simulation-results]");
    if (results) {
      event.preventDefault();
      open(results.dataset.simulationResults, event.clientX, event.clientY, results.querySelector("[data-simulation-run]"), "results");
      return;
    }
    if (event.target.closest(".simulation-tree-runs")) {
      event.preventDefault();
      close();
      return;
    }
    const branch = event.target.closest("[data-simulation-branch]");
    const group = event.target.closest("[data-analysis-group]");
    if (!branch && !group) return;
    event.preventDefault();
    if (branch) open(branch.dataset.simulationBranch, event.clientX, event.clientY, branch.querySelector("[data-simulation-menu]"));
    else open(group.dataset.analysisGroup, event.clientX, event.clientY, group.querySelector("[data-analysis-menu]"), "group");
  });
  tree.addEventListener("click", event => {
    const button = event.target.closest("[data-simulation-menu], [data-analysis-menu]");
    if (!button) return;
    const rect = button.getBoundingClientRect();
    open(button.dataset.simulationMenu || button.dataset.analysisMenu, rect.left, rect.bottom, button, button.dataset.analysisMenu ? "group" : "simulation");
  });
  menu.addEventListener("click", event => {
    const button = event.target.closest("[data-action]");
    const action = button?.dataset.action;
    if (!action || button.disabled) return;
    const id = target, scope = targetScope;
    close();
    if (action === "rename") {
      workspaceAction(async () => {
        await openSimulationOverview(id);
        const input = document.getElementById("simulation-instance-name");
        input?.focus(); input?.select();
      });
      return;
    }
    if (action.startsWith("move-")) {
      workspaceAction(() => moveWorkspaceItem(id, scope, {direction: action.slice(5)}));
      return;
    }
    workspaceAction(() => action === "duplicate" ? duplicateSimulation(id)
      : action === "add" ? showSimulationCatalog(id) : action === "delete" ? removeSimulation(id) : addSimulationVisualization(id, action));
  });
  menu.addEventListener("keydown", event => {
    if (event.key === "Escape") { event.preventDefault(); close(true); }
    if (event.key === "Tab") close();
    if (["ArrowDown", "ArrowUp"].includes(event.key)) {
      event.preventDefault();
      const buttons = [...menu.querySelectorAll("button")].filter(button => !button.hidden && !button.disabled);
      const index = buttons.indexOf(document.activeElement);
      buttons[(index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length].focus({preventScroll: true});
    }
  });
  document.addEventListener("pointerdown", event => {
    if (!menu.contains(event.target) && !event.target.closest("[data-simulation-menu], [data-analysis-menu]")) close();
  });
  window.addEventListener("resize", () => close());
  pane.addEventListener("scroll", () => {
    if (pane.scrollTop !== menuScrollTop) close();
  });
}

async function addSimulationVisualization(id, kind) {
  await saveSimulationEdits();
  const payload = await simulationRequest("add-visualization", {
    id, kind,
  });
  state.selectedSimulationId = id;
  state.simulationCatalogOpen = false;
  state.collapsedSimulations.delete(id);
  state.collapsedSimulations.delete(`results:${id}`);
  openSimulationVisualization(payload.visualization);
}

function mountSimulationWorkspace() {
  document.getElementById("simulation-empty").addEventListener("click", event => {
    const button = event.target.closest("[data-analysis-guide]");
    if (button) workspaceAction(() => showSimulationCatalog(button.dataset.analysisGuide));
  });
  wireSimulationCatalog();
  wireSimulationSplitter();
  wireSimulationGgvDrag();
  wireSimulationReorder();
  new ResizeObserver(drawSimulationGgvConnections).observe(document.getElementById("simulation-tree"));
  wireSimulationContextMenu();
  new ResizeObserver(renderResultPlotCanvas).observe(document.getElementById("result-plot-canvas"));
  const detail = document.getElementById("simulation-detail");
  const config = document.getElementById("simulation-config-modal");
  config.classList.add("simulation-inline-config");
  config.removeAttribute("role");
  config.removeAttribute("aria-modal");
  for (const id of ["simulation-config-modal", "studies-view", "replay-view"]) detail.appendChild(document.getElementById(id));
  document.getElementById("simulation-saved-runs").addEventListener("click", () => workspaceAction(async () => {
    await saveSimulationEdits(); state.selectedVisualizationId = null; state.selectedSimulationId = null; state.simModalOpen = false; setView("studies");
  }));
  document.getElementById("simulation-captures").addEventListener("click", () => workspaceAction(async () => {
    await saveSimulationEdits(); state.selectedVisualizationId = null; state.simModalOpen = false; delete document.getElementById("replay-view").dataset.capture; setView("replay");
  }));
  document.getElementById("simulation-tree").addEventListener("click", event => {
    if (event.detail > 1) return; // A double-click is the same selection, never a rename or second toggle.
    if (event.target.closest("[data-simulation-home]")) { workspaceAction(openSimulationHome); return; }
    const ggv = event.target.closest("[data-simulation-ggv]");
    if (ggv) { workspaceAction(() => openSimulationGgv(ggv.dataset.simulationGgv, ggv.dataset.inputKind || "ggv")); return; }
    const group = event.target.closest("[data-simulation-add-group]");
    if (group) {
      workspaceAction(() => showSimulationCatalog(group.dataset.simulationAddGroup));
      return;
    }
    const remove = event.target.closest("[data-remove-visualization]");
    if (remove) {
      workspaceAction(async () => {
        await simulationRequest("delete-visualization", {id: remove.dataset.owner, child_id: remove.dataset.removeVisualization});
        if (state.selectedVisualizationId === remove.dataset.removeVisualization) {
          state.selectedVisualizationId = null;
          const result = savedResults().find(run => run.vehicle_key === activeVehicleKey() && run.simulation?.id === remove.dataset.owner);
          state.selectedSimulationId = remove.dataset.owner;
          if (result) {
            state.selectedResultId = result.id;
            state.simModalOpen = false;
            setView("studies");
          } else await openSimulationOverview(remove.dataset.owner);
        }
        renderSimulationWorkspace();
      });
      return;
    }
    const child = event.target.closest("[data-simulation-visualization]");
    if (child) {
      workspaceAction(async () => {
        await saveSimulationEdits();
        const parent = state.simulationWorkspace.simulations.find(item => item.id === child.dataset.owner);
        const visualization = parent?.visualizations?.find(item => item.id === child.dataset.simulationVisualization);
        if (!visualization) throw new Error("Visualization no longer available.");
        state.selectedSimulationId = parent.id;
        openSimulationVisualization(visualization);
      });
      return;
    }
    const toggle = event.target.closest("[data-simulation-toggle]");
    if (toggle) {
      const id = toggle.dataset.simulationToggle;
      if (state.collapsedSimulations.has(id)) state.collapsedSimulations.delete(id);
      else state.collapsedSimulations.add(id);
      renderSimulationWorkspace();
      document.querySelector(`[data-simulation-toggle="${id}"]`)?.focus();
      return;
    }
    const simulation = event.target.closest("[data-simulation-id]");
    const run = event.target.closest("[data-simulation-run]");
    if (run) workspaceAction(async () => {
      await saveSimulationEdits();
      state.selectedVisualizationId = null;
      state.simulationGgvEditor = false;
      state.selectedResultId = run.dataset.simulationRun;
      state.selectedSimulationId = run.dataset.owner;
      state.simModalOpen = false;
      setView("studies");
    });
    else if (simulation?.dataset.simulationOverview) {
        workspaceAction(() => openSimulationOverview(simulation.dataset.simulationId));
    } else if (simulation) workspaceAction(() => openSimulation(simulation.dataset.simulationId));
  });
}

function simulationTreeIcon(kind) {
  const paths = {
    overview: '<path d="M2 2h5v5H2Z M10 2h4v5h-4Z M2 10h5v4H2Z M10 10h4v4h-4Z"/>',
    vehicle: '<path d="m3 6 5-3 5 3v5l-5 3-5-3Z M3 6l5 3 5-3 M8 9v5"/>',
    response: '<path d="M2 13V3 M2 13h12 M4 10h3V5h6"/>',
    envelope: '<path d="M8 2v12 M2 8h12"/><ellipse cx="8" cy="8" rx="5" ry="4"/>',
    lap: '<path d="M5 3C1 3 1 12 5 13c4 2 5-4 7-4s3-6 0-6Z"/>',
    report: '<path d="M4 2h6l3 3v9H4Z M10 2v4h3 M6 9h5 M6 11h4"/>',
    scene: '<path d="m6 4 6 4-6 4Z"/>',
    grip: '<path d="M6 4h0 M10 4h0 M6 8h0 M10 8h0 M6 12h0 M10 12h0" stroke-width="2.4"/>',
    link: '<path d="m6 10 4-4 M5 9l-1 1a2.1 2.1 0 0 0 3 3l2-2 M7 5l2-2a2.1 2.1 0 0 1 3 3l-1 1"/>',
    chevron: '<path d="m6 4 4 4-4 4"/>',
  };
  return `<svg class="simulation-tree-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[kind]}</svg>`;
}

function renderSimulationWorkspace() {
  const tree = document.getElementById("simulation-tree");
  if (!tree || document.activeElement?.classList?.contains("simulation-tree-name")) return;
  const simulations = state.simulationWorkspace?.vehicle_key === activeVehicleKey()
    ? state.simulationWorkspace.simulations : [];
  tree.innerHTML = `<button type="button" class="simulation-tree-root simulation-tree-item ${state.view === "standard" && !state.selectedSimulationId ? "active" : ""}" data-simulation-home title="Simulation workspace">${simulationTreeIcon("vehicle")}<strong title="${escapeHtml(activeVehicleName())}">${escapeHtml(activeVehicleName())}</strong></button><div class="simulation-tree-children">` + orderedSimulationGroups().map(group => {
    const groupId = `group:${group.id}`;
    const expanded = !state.collapsedSimulations.has(groupId);
    return `<section class="simulation-analysis-group" data-analysis-group="${group.id}">
      <div class="simulation-tree-row">
        <button type="button" class="simulation-tree-toggle" data-simulation-toggle="${groupId}" aria-expanded="${expanded}" aria-label="${expanded ? "Collapse" : "Expand"} ${group.label}">${simulationTreeIcon("chevron")}</button>
        <span class="simulation-tree-item simulation-analysis-label" draggable="true" data-reorder-id="${group.id}" data-reorder-scope="group" title="Drag to reorder analysis groups">${group.label}</span>
        <button type="button" class="simulation-tree-add" data-simulation-add-group="${group.id}" aria-label="Add ${group.label.toLowerCase()} simulation" title="Add simulation">+</button>
        <button type="button" class="simulation-tree-more" data-analysis-menu="${group.id}" aria-label="Actions for ${group.label}" aria-haspopup="menu" title="Analysis actions">⋮</button>
      </div>
      <div class="simulation-tree-children"${expanded ? "" : " hidden"}>${(simulations || []).filter(item => simulationAnalysisGroup({id: item.workflow_id}) === group.id).map(item => {
    const runs = savedResults().filter(run => run.vehicle_key === activeVehicleKey() && run.simulation?.id === item.id).slice(0, 1);
    const expanded = !state.collapsedSimulations.has(item.id);
    const children = (item.visualizations || []).filter(child => child.kind !== "report");
    const selected = state.view === "standard" && state.simModalOpen && item.id === state.selectedSimulationId;
    const workflow = state.status?.workflows?.find(w => w.id === item.workflow_id);
    const model = item.model ? `${item.model.engine} · ${item.model.fidelity}` : workflow?.label || item.workflow_id;
    const icon = workflow?.group === "lap" ? "lap" : workflow?.group === "envelope" ? "envelope" : "response";
    return `<div class="simulation-tree-branch" data-simulation-branch="${escapeHtml(item.id)}">
      <div class="simulation-tree-row">
        <button type="button" class="simulation-tree-toggle" data-simulation-toggle="${escapeHtml(item.id)}" aria-expanded="${expanded}" aria-label="${expanded ? "Collapse" : "Expand"} ${escapeHtml(item.name)}">${simulationTreeIcon("chevron")}</button>
        <button type="button" data-simulation-id="${escapeHtml(item.id)}" data-simulation-overview="${escapeHtml(item.id)}" draggable="true" data-reorder-id="${escapeHtml(item.id)}" data-reorder-scope="simulation" class="simulation-tree-item ${state.view === "standard" && state.simulationOverview?.id === item.id ? "active" : ""}" title="${escapeHtml(item.name)} · ${escapeHtml(model)}">
          ${simulationTreeIcon(icon)}<span class="simulation-tree-label">${escapeHtml(item.name)}</span><span class="simulation-tree-model">${escapeHtml(item.model?.model_dofs?.length ? item.model.model_dofs.join("/") + " DOF" : item.model?.fidelity || "")}</span>
        </button>
        <button type="button" class="simulation-tree-more" data-simulation-menu="${escapeHtml(item.id)}" aria-label="Actions for ${escapeHtml(item.name)}" aria-haspopup="menu" aria-expanded="false" title="Simulation actions">⋮</button>
      </div>
      <div class="simulation-tree-runs"${expanded ? "" : " hidden"}>
        <button type="button" class="simulation-tree-run ${selected && !state.simulationGgvEditor ? "active" : ""}" data-simulation-id="${escapeHtml(item.id)}">${simulationTreeIcon("response")}<span>Setup</span></button>
        ${item.workflow_id === "lap-qss" ? [["ggv", "GGV", item.ggv_source_id, item.ggv_input], ["racing-line", "Racing line", item.racing_line_source_id, item.racing_line_input]].map(([kind, label, source, input]) => `<button type="button" class="simulation-tree-run ${source ? "ggv-link-supplied" : "ggv-link-empty"}" data-simulation-ggv="${escapeHtml(item.id)}" data-input-kind="${kind}"${source ? ` data-ggv-linked="${escapeHtml(source)}"` : ""} title="${escapeHtml(input?.message || `Drag a ${label.toLowerCase()} Results here to link them.`)}">${simulationTreeIcon("link")}<span class="simulation-tree-label">${source ? `${label} → ${escapeHtml(input?.name || "Unavailable")}` : `Link ${label}`}</span><span class="simulation-tree-model">${escapeHtml(input?.status || "Unavailable")}</span></button>`).join("") : ""}
        <div class="simulation-tree-row simulation-results-row" data-simulation-results="${escapeHtml(item.id)}">
          ${children.length ? `<button type="button" class="simulation-tree-toggle" data-simulation-toggle="results:${escapeHtml(item.id)}" aria-expanded="${!state.collapsedSimulations.has(`results:${item.id}`)}" aria-label="Toggle results for ${escapeHtml(item.name)}">${simulationTreeIcon("chevron")}</button>` : ""}
          <button type="button" class="simulation-tree-run ${state.view === "studies" && !state.selectedVisualizationId && state.selectedSimulationId === item.id ? "active" : ""}" data-simulation-run="${escapeHtml(runs[0]?.id || "")}" data-owner="${escapeHtml(item.id)}" aria-haspopup="menu"${runs.length ? (["ggv", "racing-line"].includes(item.workflow_id) ? ` draggable="true" data-ggv-source="${escapeHtml(item.id)}"` : "") : " disabled"} title="${runs.length ? (["ggv", "racing-line"].includes(item.workflow_id) ? "Drag onto QSS Lap to connect, or press Space here and Enter on its input. Escape cancels." : "Plots and report from the latest successful run.") : "Results are available after a successful run."}">${simulationTreeIcon("report")}<span class="simulation-tree-label">Results</span>${runs.length && ["ggv", "racing-line"].includes(item.workflow_id) ? `<span class="simulation-drag-grip">${simulationTreeIcon("grip")}</span>` : ""}</button>
        </div>
        <div class="simulation-tree-children simulation-result-children"${state.collapsedSimulations.has(`results:${item.id}`) ? " hidden" : ""}>
          ${children.map(child => `<div class="simulation-tree-row"><button type="button" class="simulation-tree-run ${["studies", "replay"].includes(state.view) && child.id === state.selectedVisualizationId ? "active" : ""}" data-simulation-visualization="${escapeHtml(child.id)}" data-owner="${escapeHtml(item.id)}"${runs.length ? "" : " disabled"} title="${runs.length ? escapeHtml(child.name) : "Results are available after a successful run."}">${simulationTreeIcon(child.kind === "replay" ? "scene" : "envelope")}<span class="simulation-tree-label">${escapeHtml(child.name)}</span></button><button type="button" class="simulation-tree-remove" data-remove-visualization="${escapeHtml(child.id)}" data-owner="${escapeHtml(item.id)}" aria-label="Remove ${escapeHtml(child.name)}">×</button></div>`).join("")}
        </div>
      </div>
    </div>`;
      }).join("")}</div></section>`;
  }).join("") + '</div><svg id="simulation-ggv-connections" aria-hidden="true"></svg>';
  drawSimulationGgvConnections();
  for (const [id, label, icon, selected] of [
    ["simulation-saved-runs", "Saved runs", "report", state.view === "studies" && !state.selectedSimulationId],
    ["simulation-captures", "Captured scenes", "scene", state.view === "replay" && !state.selectedVisualizationId],
  ]) {
    const button = document.getElementById(id);
    button.innerHTML = simulationTreeIcon(icon) + `<span>${label}</span>`;
    button.classList.toggle("active", selected);
    button.setAttribute("aria-pressed", String(selected));
  }
  const overviewVisible = renderSimulationOverview();
  document.getElementById("simulation-empty").hidden = state.view !== "standard" || state.simModalOpen || overviewVisible || state.simulationGgvEditor;
  renderSimulationCatalog();
  document.getElementById("simulation-detail").classList.toggle("scoped-run", Boolean(state.selectedSimulationId));
  const config = document.getElementById("simulation-config-modal");
  config.hidden = state.view !== "standard" || !state.simModalOpen;
}

function renderStandard() {
  if (state.simModalOpen && state.selectedSimulationId && canRunStandardWorkflow()) ensureSelectedSimConfigLoaded();
  const workflow = selectedWorkflow();
  document.getElementById("standard-context").textContent =
    activeVehicleName();
  const notice = document.getElementById("simulation-notice");
  notice.hidden = activeVehicleConfigReady() && !state.dirtyVehicle;
  notice.textContent = notice.hidden ? "" : "Vehicle changes must be saved before simulation.";
  const nextStep = document.getElementById("simulation-next-btn");
  nextStep.hidden = notice.hidden;
  nextStep.textContent = "Go to setup";
  renderWorkflows();
  renderSimSetup(workflow);
  renderJobs();
  renderSimulationModal(workflow);
  renderSimulationWorkspace();
}

const RESPONSE_MODEL_VARIANTS = {
  "maneuver": ["maneuver", "mbd-maneuver"],
  "ramp-steer": ["reduced-ramp-steer", "ramp-steer"],
  "step-steer": ["reduced-step-steer", "mbd-step-steer"],
};

function responseFamily(workflow) {
  return Object.keys(RESPONSE_MODEL_VARIANTS).find((family) => RESPONSE_MODEL_VARIANTS[family].includes(workflow.id));
}

function simulationCards() {
  return standardWorkflows().filter(workflow => ![
    "maneuver", "reduced-ramp-steer", "reduced-step-steer",
    "ramp-steer", "mbd-step-steer", "transient", "steady-state",
  ].includes(workflow.id));
}

function responseModelPicker(workflow) {
  return `<span class="model-label">${escapeHtml(workflow.model?.engine === "BobLib" ? "Modelica" : workflowModelLabel(workflow))}</span>`;
}

let activeSimulationGroup = "transient";
const SIMULATION_GROUPS = [
  {id: "kinematic", label: "Kinematics", description: "Suspension motion and loads."},
  {id: "steady-state", label: "Performance envelopes", description: "Acceleration limits and yaw balance."},
  {id: "transient", label: "Vehicle response", description: "Response to steering maneuvers."},
  {id: "track", label: "Track", description: "Track boundaries and reusable racing lines."},
  {id: "lap", label: "Laptime", description: "Speed profiles and driver-controlled laps."},
];

function simulationAnalysisGroup(workflow) {
  if (workflow.id === "racing-line") return "track";
  if (workflow.id === "four-post") return "kinematic";
  if (["ggv", "ymd"].includes(workflow.id)) return "steady-state";
  if (["lap-qss", "lap-transient"].includes(workflow.id)) return "lap";
  return "transient";
}

function renderWorkflows() {
  const order = ["racing-line", "four-post", "maneuver", "ramp-steer", "steady-state", "step-steer", "transient", "ggv", "ymd", "lap-qss", "lap-transient"];
  const rank = (workflow) => {
    const index = order.indexOf(responseFamily(workflow) || workflow.id);
    return index < 0 ? order.length : index;
  };
  const workflows = simulationCards().sort((a, b) => rank(a) - rank(b));
  document.querySelector("#simulation-catalog .model-guide").hidden = !["steady-state", "lap"].includes(activeSimulationGroup);
  const grid = document.getElementById("workflow-grid");
  const expanded = new Set(Array.from(grid.querySelectorAll(".simulation-details[open]"),
    (details) => details.closest("[data-workflow]").dataset.workflow));
  document.getElementById("simulation-catalog-group").textContent = SIMULATION_GROUPS.find(group => group.id === activeSimulationGroup)?.label || "";
  grid.classList.toggle("workflow-list-compact", activeSimulationGroup === "all");
  grid.innerHTML = workflows.filter(workflow => activeSimulationGroup === "all" || simulationAnalysisGroup(workflow) === activeSimulationGroup).map(workflowCard).join("");
  grid.querySelectorAll("[data-workflow]").forEach((card) => {
    const details = card.querySelector(".simulation-details");
    if (details) details.open = expanded.has(card.dataset.workflow);
  });
  grid.querySelectorAll("[data-configure-workflow]").forEach(button => {
    button.addEventListener("click", event => {
      event.stopPropagation();
      workspaceAction(async () => {
        button.disabled = true;
        button.title = "Simulation creation in progress.";
        try {
          await configureSimulationWorkflow(button.dataset.configureWorkflow);
        } catch (error) {
          document.getElementById("simulation-catalog-status").textContent = error.message;
          button.disabled = false;
          button.title = "";
        }
      });
    });
  });
}

async function selectStandardWorkflow(workflowId) {
  if (!workflowId || workflowId === state.selectedWorkflowId) return;
  state.selectedWorkflowId = workflowId;
  state.simConfigPayload = null;
  renderStandard();
  await refreshSelectedSimConfig();
  renderStandard();
}

async function configureSimulationWorkflow(workflowId) {
  if (!workflowId) return;
  await saveSimulationEdits();
  if(workflowId === 'ymd' && window.BobSimStudies?.simulationScope()) return window.BobSimStudies.addNativeYmd();
  const workflow = standardWorkflows().find(item => item.id === workflowId);
  if (!workflow) return;
  const count = (state.simulationWorkspace?.simulations || []).filter(item => item.workflow_id === workflowId).length;
  const payload = await simulationRequest("create", {workflow_id: workflowId,
    name: `${simWorkflowMeta(workflow).title || workflow.label}${count ? ` ${count + 1}` : ""}`});
  state.collapsedSimulations.delete(`group:${simulationAnalysisGroup(workflow)}`);
  closeSimulationCatalog();
  if (window.BobSimStudies?.simulationScope()) await window.BobSimStudies.configureSimulation(payload.simulation.id);
  else await openSimulationOverview(payload.simulation.id);
  return payload.simulation.id;
}

async function removeSimulation(id = state.selectedSimulationId) {
  const simulation = state.simulationWorkspace?.simulations?.find(item => item.id === id);
  if (!simulation || !window.confirm(`Delete "${simulation.name}"? Saved runs will be kept.`)) return;
  await simulationRequest("delete", {id: simulation.id});
  state.collapsedSimulations.delete(id);
  if (state.selectedSimulationId === id) {
    state.selectedSimulationId = null;
    state.selectedVisualizationId = null;
    state.simulationGgvEditor = false;
    state.simModalOpen = false;
    state.dirtySimConfig = false;
    setView("standard");
  } else renderSimulationWorkspace();
}


function firstExistingWorkflowOutput(workflow) {
  return workflow?.outputs?.find((output) => output.exists) || null;
}

function savedReviewForWorkflow(workflowId) {
  const key = activeVehicleKey();
  if (!key || state.dirtyVehicle) return null;
  return savedResults().find((result) => result.workflow?.id === workflowId && result.vehicle_key === key) || null;
}

function workflowReviewAvailable(workflow) {
  return Boolean(savedReviewForWorkflow(workflow?.id));
}

async function reviewSimulationWorkflow(workflowId) {
  const workflow = standardWorkflows().find((item) => item.id === workflowId);
  if (!workflow) return;
  state.selectedWorkflowId = workflow.id;
  await refreshSavedResults();
  const review = savedReviewForWorkflow(workflow.id);
  if (review) {
    state.selectedResultId = review.id;
    state.selectedSimulationId = review.simulation?.id || null;
    state.simModalOpen = false;
    state.view = "studies";
    render();
    return;
  }
}

function renderSimulationModal(workflow = selectedWorkflow()) {
  const modal = document.getElementById("simulation-config-modal");
  if (!modal) return;
  modal.hidden = !state.simModalOpen || state.view !== "standard";
  const title = document.getElementById("simulation-modal-title");
  const subtitle = document.getElementById("simulation-modal-subtitle");
  const meta = simWorkflowMeta(workflow);
  if (title) title.textContent = `${selectedSimulation()?.name || meta.title || workflow?.label || "Simulation"} · Setup`;
  if (subtitle) subtitle.textContent = workflowModelLabel(workflow);
  if (state.simModalOpen && workflow?.config_id && state.simConfigPayload?.id !== workflow.config_id) {
    ensureSelectedSimConfigLoaded();
  }
}

function workflowCard(workflow) {
  const meta = workflow.id === 'ymd' && window.BobSimStudies?.simulationScope()
    ? {title:'YMD', summary:'Yaw moment and lateral acceleration across sideslip, steering and velocity · MBD'}
    : simWorkflowMeta(workflow);
  const canConfigure = Boolean(workflow.config_id);
  if (activeSimulationGroup === "all") return `<article class="simulation-choice" data-workflow="${escapeHtml(workflow.id)}">
    <div><h3>${escapeHtml(meta.title || workflow.label)}</h3><p>${escapeHtml(meta.summary)}</p></div>
    <button type="button" data-configure-workflow="${escapeHtml(workflow.id)}" aria-label="Add ${escapeHtml(meta.title || workflow.label)}" ${canConfigure ? "" : "disabled"}>Add</button></article>`;
  return `
    <article class="simulation-card" data-workflow="${escapeHtml(workflow.id)}">
      <div class="simulation-card-body">
        <div class="simulation-card-heading">
          <h3>${escapeHtml(meta.title || workflow.label)}</h3>${infoHint("Simulation information", meta.summary || "Method, inputs, outputs and assumptions.", workflowDocsUrl(workflow.id))}
          ${responseModelPicker(workflow)}
        </div>
        <p class="card-meta">${escapeHtml(meta.summary)}</p>
        ${simulationVisualHtml(workflow)}
        <details class="simulation-details">
          <summary>Run details</summary>
          <div class="simulation-detail-grid">
            ${simDetailBlock("Procedure", meta.sequence)}
            ${simDetailBlock("Parameters", meta.parameters)}
            ${simDetailBlock("Outputs", meta.outputs)}
          </div>
        </details>
      </div>
      <div class="card-actions">
        <button class="run-button" type="button" data-configure-workflow="${escapeHtml(workflow.id)}"${canConfigure ? "" : " disabled"} title="${canConfigure ? "Add simulation" : "This workflow has no configurable simulation setup."}">Add simulation</button>
      </div>
    </article>
  `;
}

function simulationVisualHtml(workflow) {
  const id = workflow.id;
  const stroke = 'fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"';
  const text = (x, y, value, size = 12) => `<text x="${x}" y="${y}" fill="currentColor" font-size="${size}">${value}</text>`;
  const axes = `<path d="M26 14V100H234" ${stroke} opacity=".3"/>${text(223, 116, 't')}${text(10, 20, 'δ')}`;
  let drawing;
  let caption;
  if (["maneuver", "mbd-maneuver"].includes(id)) {
    drawing = `<path d="M28 35H70L130 13H230M28 70H105V48H230M28 100H70C90 65 110 135 130 100S170 65 190 100S215 135 230 100" ${stroke}/>`;
    caption = "Ramp, step and sinusoidal steering inputs.";
  } else if (id.includes('ramp-steer') || id.includes('step-steer')) {
    const ramp = id.includes('ramp-steer');
    const continuous = id === 'ramp-steer';
    drawing = `${axes}<path d="${ramp ? (continuous ? 'M27 94H65L224 24' : 'M27 94H65L165 24H224') : 'M27 94H91L105 26H224'}" ${stroke} stroke-width="2.5"/>`;
    caption = ramp ? (continuous ? 'Steering ramps until the run ends.' : 'Steering ramps to a target and holds.') : 'Steering rises to a new value and holds.';
  } else if (id === 'steady-state' || id === 'transient') {
    const steady = id === 'steady-state';
    drawing = '<text x="48" y="43" text-anchor="middle" fill="currentColor" font-size="23">x</text>'
      + '<circle cx="48" cy="22" r="1.6" fill="currentColor"/>'
      + text(58, 43, steady ? ' = f(x, u)' : ' = f(x, u, t)', 23)
      + `<g opacity=".6"><text x="130" y="83" text-anchor="middle" fill="currentColor" font-size="${steady ? 16 : 20}">${steady ? 'Settled handling response' : 'g(x, u, t) = 0'}</text>`
      + `<text x="130" y="105" text-anchor="middle" fill="currentColor" font-size="11">${steady ? 'Position and heading continue to evolve' : 'Constraints, if present'}</text></g>`;
    caption = steady ? 'Solve a steady operating point.' : 'Evolve the state while satisfying the model constraints.';
  } else if (id === 'four-post') {
    drawing = `<path d="M49 104L91 72L211 83L169 115Z" ${stroke} opacity=".2"/>`
      + [[91, 76, 24], [211, 87, 31], [49, 108, 48], [169, 119, 53]].map(([x, base, top]) =>
        `<path d="M${x-16.2} ${base-1.9}l8.4 -6.4l24 2.2l-8.4 6.4Z" ${stroke}/>`
        + `<path d="M${x-6} ${base-4}V${top+19}h12V${base-4}Z" fill="var(--surface)" stroke="currentColor" stroke-width="1.7"/>`
        + `<path d="M${x-3} ${top+19}V${top+4}h6v15" ${stroke}/>`
        + `<path d="M${x-19} ${top}v5a19 6 0 0 0 38 0v-5" fill="var(--surface)" stroke="currentColor" stroke-width="1.7"/>`
        + `<ellipse cx="${x}" cy="${top}" rx="19" ry="6" fill="var(--surface)" stroke="currentColor" stroke-width="1.7"/>`
      ).join('');
    caption = 'Chassis heave and roll with fixed contact heights.';
  } else if (id === 'ggv') {
    drawing = `<path d="M127 112V7M127 105L34 119M127 105L225 119" ${stroke} opacity=".35"/>`
      + [[92, 30, 9], [70, 42, 12], [45, 58, 16], [20, 76, 20]].map(([y,rx,ry]) => `<ellipse cx="127" cy="${y}" rx="${rx}" ry="${ry}" ${stroke}/>`).join('')
      + text(136, 12, 'v') + text(17, 116, 'aₓ') + text(230, 116, 'aᵧ');
    caption = 'Acceleration envelopes at successive speeds.';
  } else if (id === 'ymd') {
    drawing = `<path d="M17 62H234M126 8V112" ${stroke} opacity=".3"/>${text(234, 77, 'aᵧ')}${text(132, 12, 'Mz')}`;
    // A normalized saturating axle-force model gives the two families of isolines.
    const curve = (fixed, steerFamily) => Array.from({length: 65}, (_, i) => {
      const swept = -1.8 + 3.6 * i / 64;
      const steer = steerFamily ? fixed : swept;
      const beta = steerFamily ? swept : fixed;
      const front = Math.tanh(steer - beta);
      const rear = Math.tanh(-beta);
      return `${i ? 'L' : 'M'}${(126 + 52 * (front + rear)).toFixed(2)} ${(62 - 30 * (front - rear)).toFixed(2)}`;
    }).join(' ');
    for (const fixed of [-1.8, -1.2, -.6, 0, .6, 1.2, 1.8]) {
      drawing += `<path d="${curve(fixed, true)}" ${stroke}/><path d="${curve(fixed, false)}" ${stroke} opacity=".5"/>`;
    }
    caption = 'Constant-steer and constant-sideslip curves in yaw moment versus lateral acceleration.';
  } else {
    const track = 'M54 30C84 2 131 12 153 32C169 47 199 28 216 48C244 83 200 112 173 91C151 74 125 80 97 97C58 120 17 90 30 62Z';
    drawing = `<path d="${track}" fill="none" stroke="currentColor" stroke-width="19" opacity=".15"/>`
      + `<path d="${track}" fill="none" stroke="currentColor" stroke-width="21" opacity=".25"/><path d="${track}" fill="none" stroke="var(--surface)" stroke-width="17"/>`;
    if (id === 'lap-transient') {
      drawing += '<g transform="translate(105 20) rotate(7)"><rect x="-12" y="-7" width="24" height="14" rx="4" fill="currentColor"/><path d="M-4-5H4V5H-4ZM-8-9V-6M8-9V-6M-8 6V9M8 6V9" fill="none" stroke="var(--surface)" stroke-width="2"/></g>';
      caption = 'Driver inputs move the vehicle around the track.';
    } else {
      // Minimum-curvature line solved inside this schematic's 17-unit-wide track.
      drawing += '<path d="M51.5 27.8L55.4 25.5L59.4 23.5L63.5 21.8L67.8 20.5L72.2 19.4L76.6 18.6L81.0 18.0L85.5 17.7L90.0 17.7L94.5 17.8L99.0 18.1L103.4 18.6L107.9 19.2L112.3 19.9L116.7 20.8L121.1 21.7L125.5 22.7L129.8 23.8L134.2 24.8L138.5 25.9L142.9 26.9L147.3 27.9L151.7 28.9L156.1 29.8L160.5 30.5L164.9 31.2L169.4 31.7L173.8 32.0L178.3 32.4L182.8 32.7L187.3 33.1L191.7 33.5L196.2 34.2L200.5 35.1L204.9 36.3L209.1 37.9L213.1 39.8L216.9 42.2L220.4 45.0L223.6 48.2L226.2 51.8L228.3 55.8L229.8 60.0L230.6 64.4L230.7 68.9L230.1 73.3L228.7 77.6L226.6 81.5L224.0 85.1L220.8 88.3L217.2 90.9L213.2 93.0L209.0 94.6L204.6 95.7L200.2 96.3L195.7 96.4L191.2 96.3L186.8 95.8L182.4 95.0L178.0 94.1L173.6 93.0L169.3 91.9L164.9 90.8L160.6 89.7L156.2 88.8L151.8 88.0L147.3 87.5L142.8 87.3L138.3 87.4L133.9 87.8L129.4 88.5L125.0 89.3L120.7 90.3L116.3 91.5L112.0 92.7L107.7 94.0L103.4 95.3L99.1 96.5L94.8 97.7L90.4 98.8L86.0 99.8L81.6 100.5L77.2 101.0L72.7 101.2L68.2 101.2L63.7 100.7L59.3 99.9L55.0 98.6L50.9 96.9L46.9 94.8L43.3 92.2L39.9 89.2L37.0 85.8L34.5 82.0L32.6 78.0L31.1 73.8L30.2 69.4L29.9 64.9L30.1 60.4L30.8 56.0L32.1 51.7L33.8 47.6L35.9 43.6L38.4 39.9L41.3 36.4L44.4 33.2L47.8 30.3Z" fill="none" stroke="currentColor" stroke-width="2"/>';
      caption = id === 'racing-line' ? 'A fixed path generated from paired track boundaries.' : 'A speed profile along the linked racing line.';
    }
  }
  return `<figure class="simulation-visual">
    <svg viewBox="0 0 260 125" role="img" aria-label="${escapeHtml(caption)}"><title>${escapeHtml(caption)}</title>${drawing}</svg>
  </figure>`;
}

function workflowDescription(workflow) {
  return simWorkflowMeta(workflow).summary || workflow?.config?.path || "";
}

function simDetailBlock(title, items = []) {
  return `
    <div class="simulation-detail-block">
      <h4>${escapeHtml(title)}</h4>
      <ul>
        ${items.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}
      </ul>
    </div>
  `;
}

function simulationMethodGuide(workflowId) {
  return {
  "four-post": {
    "method": [
      "OpenModelica evaluates the BobLib multibody suspension with chassis heave/roll actuators and fixed-height contact-patch fixtures.",
      "The built-in schedule sweeps heave, then roll, with contact-patch force pulses and the selected steering offset.",
      "Static contact loads are compared with the vehicle weight distribution. Spring free lengths are adjusted within the configured iteration limit.",
      "The recorded sweep supplies suspension geometry, force-transfer curves and setup metrics."
    ],
    "inputs": [
      "Heave and roll amplitudes, handwheel angle and applied contact-patch force. The handwheel input drives the rack pinion through the vehicle C-factor.",
      "Vehicle hardpoints, masses, springs, anti-roll bars and tire vertical properties.",
      "Spring and anti-roll-bar properties come from Setup. The runner handles static balancing and contact-load validation.",
      "Force-based settings specify front brake-force share and independent front/rear left lateral-force shares; these are not vertical load-transfer fractions."
    ],
    "outputs": [
      "Camber, toe, caster, kingpin inclination, trail and scrub through heave and roll.",
      "Motion ratios, wheel and roll stiffness, static loads and suspension frequency estimates.",
      "Anti-dive at the selected brake-force share, RWD anti-squat, force-based anti-roll, load-transfer distribution and equivalent roll-center height.",
      "PDF report and metrics CSV."
    ],
    "limits": [
      "Heave and roll are chassis actuator coordinates. Wheel travel is solved from the suspension and contact constraints. The imposed roll axis is global x through the world origin, distinct from the reported force-based roll center.",
      "The sweep schedule is built into the Modelica rig. Front and rear share heave and roll commands, so there is no independent pitch input.",
      "Contact loss can invalidate roll-force metrics and is rejected when contact validation is enabled.",
      "This rig sets world gravity to zero and uses configured spring preload and applied test forces. It is not a free-running vehicle simulation. Saved calibration is applied to the cached architecture binaries at runtime."
    ],
    "sources": [
      "simulations/response/native/four_post.py",
      "simulations/response/mbd/four_post/four_post_eval_sim.py",
      "engines/boblib/BobLib/Experiments/Standards/BaseClasses/PartialKnC.mo",
      "engines/boblib/BobLib/Utilities/Mechanics/MultiBody/Actuators/ChassisActuator.mo",
      "engines/boblib/BobLib/Utilities/Mechanics/MultiBody/Actuators/ContactPatchFixture.mo"
    ]
  },
  "steady-state": {
    "method": [
      "Each requested speed and lateral-acceleration target defines a case.",
      "The BobLib multibody model advances through time while the controller regulates speed and lateral acceleration.",
      "Settling checks cover speed and acceleration errors, plus rates of lateral acceleration, yaw rate, sideslip, roll and handwheel angle.",
      "Accepted cases form steering, roll and sideslip curves against achieved lateral acceleration."
    ],
    "inputs": [
      "Test speeds and lateral-acceleration targets, including optional limits by speed.",
      "Steering-controller settings, settling tolerances and simulation timeout.",
      "Compiled BobLib vehicle, tires and powertrain."
    ],
    "outputs": [
      "Steering angle, steering excess, roll, sideslip and handwheel torque against lateral acceleration.",
      "Yaw rate, speed, individual tire loads and settling diagnostics.",
      "Handling gradients, report and metrics CSV."
    ],
    "limits": [
      "This workflow settles a time-domain Modelica simulation. It does not directly solve a zero-derivative algebraic system.",
      "Targets outside available grip or controller authority may fail to settle.",
      "Failed or unsettled cases are excluded from the accepted steady-state curves.",
      "Fitted gradients depend on the sampled acceleration range and fit settings."
    ],
    "sources": [
      "simulations/response/mbd/steady_state/steady_state_eval_sim.py",
      "engines/boblib/BobLib/Experiments/Standards/BaseClasses/PartialVehicleSim.mo",
      "engines/boblib/BobLib/Drivers/StandardDriver.mo"
    ]
  },
  "ramp-steer": {
    "method": [
      "Each requested speed defines a BobLib multibody case with closed-loop speed control.",
      "Handwheel angle increases at a constant rate after the steering start time.",
      "The recorded response follows achieved lateral acceleration as the ramp progresses.",
      "Local fits give steering, sideslip and roll gradients."
    ],
    "inputs": [
      "Test speeds, handwheel ramp rate and steering start time.",
      "Lateral-acceleration target, maximum duration and configured termination thresholds.",
      "Vehicle model, tires, speed-controller settings and report fit range."
    ],
    "outputs": [
      "Roadwheel and handwheel angle, steering excess, roll, sideslip and handwheel torque against lateral acceleration.",
      "Understeer, steering, roll and sideslip gradients, including values near the reached limit.",
      "PDF report and metrics CSV."
    ],
    "limits": [
      "These curves describe a changing steering maneuver rather than fully settled equilibrium at every sample.",
      "The current case generator runs one positive steering direction per speed. It does not measure left-right asymmetry.",
      "Gain-loss or tire-load termination can stop a run before its requested duration or acceleration target.",
      "The MBD input is handwheel rate. The DynPy ramp input is nominal mean roadwheel rate."
    ],
    "sources": [
      "simulations/response/mbd/ramp_steer/ramp_steer_eval_sim.py",
      "engines/boblib/BobLib/Experiments/Standards/BaseClasses/PartialVehicleSim.mo",
      "engines/boblib/BobLib/Drivers/StandardDriver.mo"
    ]
  },
  "mbd-step-steer": {
    "method": [
      "BobLib cases cover the selected speeds, steering amplitudes and turn directions.",
      "A finite-rise steering step excites the vehicle while its controller regulates speed.",
      "The integrated response includes steering, lateral acceleration, yaw, roll and sideslip histories.",
      "Each history supplies final response, gain, peak, overshoot and timing metrics."
    ],
    "inputs": [
      "Test speeds, handwheel step amplitudes and turn directions.",
      "Steering start time and step rise duration.",
      "Compiled BobLib vehicle and tire models."
    ],
    "outputs": [
      "Steering, lateral acceleration, yaw rate, roll and sideslip time histories.",
      "Step-response gains, peaks, overshoot and timing metrics.",
      "PDF response report and summary metrics."
    ],
    "limits": [
      "The input has a finite rise duration rather than an instantaneous discontinuity.",
      "Reported rise time runs from 50% of the input to 90% of the final response.",
      "Final response is estimated from the last 20 samples, so a case that has not settled can distort its metrics.",
      "The steering command is at the handwheel. DynPy uses nominal mean front roadwheel angle."
    ],
    "sources": [
      "simulations/response/mbd/transient/transient_eval_sim.py",
      "simulations/response/mbd/transient/step_steer_config.yml",
      "engines/boblib/BobLib/Drivers/StandardDriver.mo"
    ]
  },
  "transient": {
    "method": [
      "BobLib steering cases span the selected speeds, amplitudes, directions and sine frequencies.",
      "Finite-rise step and sustained-sine cases use closed-loop speed control.",
      "Step histories supply response gain, peak, overshoot and timing.",
      "Sine, cosine and offset fits over selected cycles give lateral-acceleration and yaw-rate gain and phase."
    ],
    "inputs": [
      "Test speeds, steering amplitudes, directions and steering start time.",
      "Step rise duration, sine frequencies, cycle count and cycles to skip before analysis.",
      "Compiled vehicle, tire and powertrain models."
    ],
    "outputs": [
      "Step and sustained-sine response histories.",
      "Lateral-acceleration and yaw-rate frequency-response gain, phase and fit error.",
      "Step-response metrics and PDF report."
    ],
    "limits": [
      "This workflow runs predefined steering maneuvers rather than an arbitrary driver input trace. The current case generator requires step cases to remain enabled to include sine cases.",
      "Frequency-response fits use at most two analysis cycles after the configured skipped cycles.",
      "At large inputs, fitted gain and phase describe that maneuver amplitude rather than a universal linear response.",
      "A short or unsettled step history can distort final-response and overshoot metrics."
    ],
    "sources": [
      "simulations/response/mbd/transient/transient_eval_sim.py",
      "engines/boblib/BobLib/Drivers/StandardDriver.mo"
    ]
  },
  "reduced-ramp-steer": {
    "method": [
      "The vehicle and independent front/rear tire definitions supply the selected DynPy model.",
      "Straight-line trim initializes vehicle attitude, wheel loading and drive demand.",
      "Nominal mean front roadwheel steer increases at the selected rate, then remains fixed after ramp end.",
      "The vehicle and PI speed controller advance through time, with corner steering and suspension geometry supplied by KinPy.",
      "The saved run contains sampled signals, a summary and a response report."
    ],
    "inputs": [
      "DynPy fidelity: 3, 6, 10 or 14 DOF, vehicle definition and independent front/rear tire models.",
      "Target speed, simulation duration and output sample interval.",
      "Roadwheel steering rate, ramp start and ramp end.",
      "KinPy corner lookups generated automatically from the vehicle geometry."
    ],
    "outputs": [
      "Steering input, actual and target speed, lateral acceleration, yaw rate, sideslip and available body motion.",
      "Per-corner tire forces, moments, loads, slip and suspension signals supported by the selected model.",
      "Signals CSV, summary JSON, PDF report and saved-state 3D replay."
    ],
    "limits": [
      "3 DOF has planar body motion, 6 adds heave/roll/pitch, 10 adds wheel rotation and 14 adds unsprung vertical motion. Outputs reflect that choice.",
      "Speed control can deviate from its target when drive force or power limits are reached.",
      "Corner lookups interpolate KinPy poses using rack displacement and suspension travel. Their resolution and valid geometry range limit interpolation accuracy.",
      "The output sample interval controls saved points. The integrator takes its own adaptive steps."
    ],
    "sources": [
      "simulations/response/reduced/reduced_order_eval_sim.py",
      "engines/dynpy/transient.py",
      "engines/dynpy/models.py",
      "app/python_simulations.py"
    ]
  },
  "reduced-step-steer": {
    "method": [
      "The vehicle and independent front/rear tire definitions supply the selected DynPy model.",
      "Straight-line trim initializes vehicle attitude, wheel loading and drive demand.",
      "Nominal mean front roadwheel steer reaches the selected angle over the rise duration, then remains fixed.",
      "The vehicle and PI speed controller advance through time, with corner steering and suspension geometry supplied by KinPy.",
      "The saved run contains sampled signals, a summary and a response report."
    ],
    "inputs": [
      "DynPy fidelity: 3, 6, 10 or 14 DOF, vehicle definition and independent front/rear tire models.",
      "Target speed, simulation duration and output sample interval.",
      "Roadwheel step angle, step time and rise duration.",
      "KinPy corner lookups generated automatically from the vehicle geometry."
    ],
    "outputs": [
      "Steering input, actual and target speed, lateral acceleration, yaw rate, sideslip and available body motion.",
      "Per-corner tire forces, moments, loads, slip and suspension signals supported by the selected model.",
      "Signals CSV, summary JSON, PDF report and saved-state 3D replay."
    ],
    "limits": [
      "3 DOF has planar body motion, 6 adds heave/roll/pitch, 10 adds wheel rotation and 14 adds unsprung vertical motion. Outputs reflect that choice.",
      "Speed control can deviate from its target when drive force or power limits are reached.",
      "Corner lookups interpolate KinPy poses using rack displacement and suspension travel. Their resolution and valid geometry range limit interpolation accuracy.",
      "The output sample interval controls saved points. The integrator takes its own adaptive steps."
    ],
    "sources": [
      "simulations/response/reduced/reduced_order_eval_sim.py",
      "engines/dynpy/transient.py",
      "engines/dynpy/models.py",
      "app/python_simulations.py"
    ]
  },
  "ggv": {
    "method": [
      "The selected DynPy model supplies algebraic vehicle equations across the vehicle speed range. Feasible solutions define longitudinal and lateral acceleration states.",
      "A constrained search identifies the lateral endpoint and the acceleration and braking boundaries at lower lateral demands. Constraints cover vehicle balance, tires, steering, torque and power.",
      "Neighboring solutions provide initial guesses. Independent tire inversion verifies force and torque closure at the solved wheel loads. Near tire peaks, a bracketed trim search can return a conservative endpoint.",
      "Accepted points have valid drive and brake boundaries. Both branches close at the lateral endpoint. When both turn directions are enabled, DynPy solves them independently."
    ],
    "inputs": [
      "Vehicle geometry, mass, front and rear tire curves, suspension, aero and powertrain limits.",
      "DynPy 3, 6, 10 or 14 DOF. This workflow runs in Python and uses quasi-steady constraints, not time integration.",
      "The vehicle speed limit determines nine speed slices. Sampling and boundary searches are automatic.",
      "DynPy uses four tire contact patches. 3 DOF covers planar body motion, 6 adds heave, roll and pitch, 10 adds wheel rotation, and 14 adds unsprung vertical motion."
    ],
    "outputs": [
      "The feasible boundary in longitudinal acceleration, lateral acceleration and speed (ax, ay, v), saved as CSV. Each speed slice is an acceleration and braking envelope.",
      "Envelope plots, capability metrics and a PDF report.",
      "Optional configured track-profile proxy metrics and velocity profiles. The envelope CSV can supply a QSS lap."
    ],
    "limits": [
      "Each point holds sideslip constant and uses heading rate equal to path-normal acceleration divided by speed. The retained body angular accelerations are constrained to zero. Wheel acceleration preserves local tire slip. This local QSS approximation does not predict corner-entry transients, roll buildup or wheel hop.",
      "Left and right cornering branches are solved independently when both directions are enabled. Disabling that option produces only the positive lateral branch.",
      "This is a local constrained search, not a proof of the global boundary or dynamic stability. Search bounds, sampling, tire fits and convergence limit the recovered envelope. A missing point does not prove every nearby state is impossible.",
      "GGV track-profile scores describe the configured maneuver proxy. QSS Lap provides a boundary-defined racing line and lap-time estimate."
    ],
    "sources": [
      "simulations/envelope/ggv/ggv_generation.py",
      "engines/dynpy/qss.py",
      "engines/dynpy/models.py",
      "engines/dynpy/tire.py"
    ]
  },
  "ymd": {
    "method": [
      "A sideslip and nominal roadwheel-angle grid defines operating points at nine automatic speeds up to the vehicle drivetrain speed limit and prescribed yaw rate. KinPy converts the steering command to rack displacement and individual wheel poses.",
      "Longitudinal and vertical equilibrium are solved at each point. Lateral acceleration and yaw moment remain outputs.",
      "Successful neighboring solutions provide initial guesses. Each point retains its convergence status.",
      "Interpolated zero-yaw-moment crossings form a continuous trim branch. Every run computes the full speed sweep and sampled outer yaw-moment limits."
    ],
    "inputs": [
      "Vehicle definition and the DynPy 14DOF equilibrium model, evaluated in Python.",
      "Automatic vehicle-speed coverage, sideslip and roadwheel-angle ranges, grid resolution and prescribed yaw rate.",
      "Solver iteration and tolerance settings, tire-load extrapolation tags, and automatic full-speed coverage.",
      "DynPy uses four tire contact patches. 3 DOF covers planar body motion, 6 adds heave, roll and pitch, 10 adds wheel rotation, and 14 adds unsprung vertical motion."
    ],
    "outputs": [
      "Lateral acceleration and yaw moment for each sideslip and steering pair, with convergence flags.",
      "Zero-yaw-moment trim curve, lateral and yaw-authority metrics, plots and a PDF report.",
      "Speed-dependent maps, sampled limit surfaces, and zero-yaw-moment trim metrics."
    ],
    "limits": [
      "Most map points intentionally have nonzero yaw moment. They are not all steady cornering equilibria.",
      "Yaw rate is prescribed rather than solved as a free response. This map does not show time-domain stability or the path a driver would follow.",
      "The trim curve is interpolated from the sampled grid. Its coverage and accuracy depend on converged neighboring points and the chosen ranges.",
      "The selected DOFs are equilibrated for this calculation. Choosing more DOFs does not turn the diagram into a transient simulation."
    ],
    "sources": [
      "simulations/envelope/ymd/ymd_generation.py",
      "engines/dynpy/qss.py",
      "engines/dynpy/models.py"
    ]
  },
  "lap-qss": {
    "method": [
      "The linked GGV supplies the acceleration envelope, model fidelity and available vehicle power.",
      "The Track analysis supplies a saved racing line with vehicle width and edge clearance already applied at its gates.",
      "The lap uses the saved line samples without re-optimizing the path.",
      "At each candidate speed, curvature sets lateral demand. GGV interpolation at that speed and demand supplies the remaining acceleration and braking capacity.",
      "The lateral boundary limits corner speed. Alternating forward acceleration and backward braking passes produce a converged closed-lap speed profile. Segment travel times give the lap time."
    ],
    "inputs": [
      "A generated racing-line result from the Track analysis.",
      "A GGV result generated for the current vehicle.",
      "Model fidelity and power limits are inherited from the linked GGV. Changed vehicle inputs require regenerated results before the lap can run."
    ],
    "outputs": [
      "Track position, station, curvature, speed, longitudinal and lateral acceleration, and segment travel time.",
      "Lap time, speed-profile convergence status and linked-input provenance.",
      "A static lap map that can be colored by a saved signal, plus plots and the lap report."
    ],
    "limits": [
      "This is a spatial speed-profile calculation. It does not integrate suspension, wheel or body states around the lap, even when its envelope comes from 14 DOF.",
      "The planar track has no elevation or banking. Signed lateral demand selects the corresponding left or right GGV branch.",
      "Speed is capped by the linked GGV range. Envelope and saved-line resolution affect the result.",
      "The saved path is fixed. This workflow does not optimize the racing line or solve for minimum lap time over alternative paths."
    ],
    "sources": [
      "simulations/lap/lap_time_eval_sim.py",
      "simulations/lap/core/track.py",
      "simulations/lap/core/racing_line.py",
      "simulations/lap/core/qss.py",
      "simulations/lap/core/io.py",
      "app/data_services.py"
    ]
  },
  "lap-transient": {
    "method": [
      "The QSS racing line and speed profile use the selected model’s envelope.",
      "A steady trim initializes the vehicle. Progressively lower initial speeds are tried if the first target cannot be trimmed.",
      "Sparse steady cornering trims supply steering feedforward along the line. Preview, heading error and cross-track error provide feedback.",
      "QSS acceleration feedforward and proportional speed feedback determine acceleration demand. Wheel torque allocation respects drive and brake distributions and drive limits.",
      "DynPy integrates with RK45 for 3 DOF or Radau for 6, 10 and 14 DOF. Track progress identifies the first completed-lap crossing, with interpolation for lap time."
    ],
    "inputs": [
      "Track boundaries, edge clearance, centerline or minimum-curvature mode, and an event power cap for the generated reference envelope.",
      "DynPy 3, 6, 10 or 14 DOF, running in Python. Added DOFs release body heave, roll and pitch, then wheel rotation, then unsprung vertical motion.",
      "Output sample period and driver preview distance. Steering feedforward trim spacing comes from the run configuration."
    ],
    "outputs": [
      "Time histories of position, speed, steering, yaw rate, acceleration and target speed.",
      "Track progress, lateral error, heading error, lap completion and lap-time difference from the QSS reference.",
      "Full model signal CSV for plots and the existing 3D vehicle replay, with motion appropriate to the selected DOFs."
    ],
    "limits": [
      "This follows a precomputed QSS reference with a fixed feedback driver. It does not optimize the driver's time-domain inputs for the fastest transient lap.",
      "A failed steering feedforward trim falls back to wheelbase and curvature geometry. Tracking quality depends on the driver settings and available tire force.",
      "The driver uses fixed steering and acceleration command bounds. Track departure is measured as error, not prevented by a corridor constraint during integration.",
      "The simulation uses a finite time horizon and may not complete the lap. Reported lap time is unavailable if completion is not reached."
    ],
    "sources": [
      "simulations/lap/lap_time_eval_sim.py",
      "simulations/lap/core/transient.py",
      "simulations/lap/core/io.py",
      "engines/dynpy/transient.py",
      "engines/dynpy/models.py",
      "app/visual.py"
    ]
  }
}[workflowId];
}

function simulationMathHtml(id) {
  const tex = String.raw;
  const ode = {title: "Time integration", equation: tex`\dot{\mathbf{x}} = \mathbf{f}(\mathbf{x},\mathbf{u},t), \qquad \mathbf{x}(0)=\mathbf{x}_0`, text: "The integrator advances from the initial state using the forces evaluated at each solver step.", symbols: [[tex`\mathbf{x}`, "Vehicle positions and velocities"], [tex`\mathbf{u}`, "Steering, wheel torque and road inputs"]]};
  const dae = {title: "Multibody equations and joint constraints", equation: tex`\begin{aligned} \mathbf{M}\ddot{\mathbf{q}}+\mathbf{h} &= \mathbf{Q}+\mathbf{J}^{T}\boldsymbol{\lambda} \\ \boldsymbol{\Phi}(\mathbf{q},t)&=\mathbf{0} \end{aligned}`, text: "OpenModelica integrates the multibody vehicle while keeping connected links and joints compatible.", symbols: [[tex`\mathbf{q}`, "Body and linkage coordinates"], [tex`\mathbf{M},\mathbf{h}`, "Mass matrix and inertial terms"], [tex`\mathbf{Q}`, "Applied forces and moments"], [tex`\boldsymbol{\Phi},\mathbf{J},\boldsymbol{\lambda}`, "Joint constraints, their Jacobian and reaction forces"]]};
  const step = {title: "Steering step", equation: tex`\delta(t)=\delta_{\mathrm{step}}\,\operatorname{clip}\!\left(\frac{t-t_0}{\tau},0,1\right)`, text: "Steering increases over the rise time, then remains fixed.", symbols: [[tex`\delta_{\mathrm{step}}`, "Final steering angle"], [tex`t_0,\tau`, "Start time and rise time"]]};
  const speed = {title: "Speed control", equation: tex`\begin{aligned} e_v &= v_{\mathrm{target}}-v \\ F_{\mathrm{request}} &= F_{\mathrm{trim}}+m\left(K_p e_v+K_i\int e_v\,dt\right) \end{aligned}`, text: "PI feedback adds drive or braking demand to the initial trim. Drive force and power limits can prevent the target speed being maintained.", symbols: [[tex`e_v`, "Speed error"], [tex`F_{\mathrm{trim}}`, "Force needed at the initial steady speed"], [tex`K_p,K_i`, "Proportional and integral gains"]]};
  let intro, sections;
  if (id === "ggv") {
    intro = "The vehicle equations define an acceleration boundary at each speed. Path-frame accelerations allow the result to supply a QSS lap.";
    sections = [
      {title: "1. Cornering condition", equation: tex`V=V_i,\qquad a_n=a_{n,j},\qquad \dot\beta=0,\qquad \dot\psi=\frac{a_n}{V}`, text: "Speed and path-normal acceleration define each operating condition. Sideslip is locally constant. Nonzero heading rate changes velocity and slip at each tire.", symbols: [[tex`V`, "Speed along the path"], [tex`a_n`, "Path-normal acceleration, positive to the left"], [tex`\beta,\dot\psi`, "Body sideslip and heading rate"]]},
      {title: "2. Force and moment balance", equation: tex`\begin{aligned} \mathbf{R}\left(\dot{\mathbf{v}}^{B}+\boldsymbol\omega\times\mathbf{v}^{B}\right) &= a_t\mathbf{t}+a_n\mathbf{n} \\ \mathbf{I}\dot{\boldsymbol\omega} &= \mathbf{M}-\boldsymbol\omega\times(\mathbf{I}\boldsymbol\omega) \end{aligned}`, text: "The unknowns include sideslip, rack travel, wheel torque and the model's suspension and wheel states. The shared transient equations have zero yaw acceleration in 3 DOF and zero body angular acceleration in higher fidelities. This does not set yaw rate to zero. In the full inertia model, the gyroscopic term can require a nonzero net moment.", symbols: [[tex`F_{x,i},F_{y,i}`, "Tire force components resolved in body axes, at corner i"], [tex`a_t,\mathbf{t},\mathbf{n}`, "Tangential acceleration and horizontal path unit vectors"], [tex`\mathbf{R},\mathbf{v}^{B}`, "Body-to-world rotation and body-frame velocity"], [tex`\mathbf{I},\boldsymbol\omega,\mathbf{M}`, "Body-frame inertia, angular velocity and net moment"]]},
      {title: "3. Feasible acceleration boundary", equation: tex`a_t^{\mathrm{upper}}=\max_{\text{feasible states}}a_t,\qquad a_t^{\mathrm{lower}}=\min_{\text{feasible states}}a_t`, text: "Boundary optimization respects tire-fit, steering, sideslip, torque and power limits. Neighboring solutions provide initial guesses. The lateral endpoint maximizes normal acceleration with tangential acceleration free. Even the upper boundary can be negative when the vehicle cannot maintain speed.", symbols: []}
    ];
  } else if (id === "racing-line") {
    intro = "A periodic path passes through one movable point on each paired track gate. Minimum-curvature generation chooses those points without a tire model or speed profile.";
    sections = [
      {title: "1. Parameterized gates", equation: tex`\begin{aligned}\mathbf c_i&=\tfrac12(\mathbf b_{1,i}+\mathbf b_{2,i})\\w_i&=\|\mathbf b_{1,i}-\mathbf b_{2,i}\|,\qquad \mathbf e_i=\frac{\mathbf b_{1,i}-\mathbf b_{2,i}}{w_i}\\\mathbf p_i(d_i)&=\mathbf c_i+d_i\mathbf e_i\end{aligned}`, text: "CSV points define the boundary splines. Original row pairs preserve correspondence between the boundaries. Gates are sampled at equal arc-length intervals along their midpoint reference, targeting the nominal wheelbase. Spacing adjusts down to divide the closed circuit evenly. Each gate has one signed path offset in metres. Gate directions need not be normal to the path.", symbols: [[tex`\mathbf b_{1,i},\mathbf b_{2,i}`, "Resampled boundary points at gate i"], [tex`\mathbf c_i,w_i,\mathbf e_i`, "Gate midpoint, width and unit direction"], [tex`d_i,\mathbf p_i`, "Optimized offset and resulting path point"]]},
      {title: "2. Vehicle clearance", equation: tex`|d_i|\le\frac{w_i-W}{2}-m`, text: "Nominal vehicle width is the larger axle span between the outside tire edges with the wheels straight ahead. Wheel-center positions and tire section widths come from Setup. Gates with no remaining space are rejected.", symbols: [[tex`W`, "Derived vehicle width (m)"], [tex`m`, "Additional edge clearance on each side (m)"]]},
      {title: "3. Periodic path and curvature", equation: tex`\kappa(u)=\frac{x'(u)y''(u)-y'(u)x''(u)}{\left(x'(u)^2+y'(u)^2\right)^{3/2}}`, text: "A periodic cubic spline interpolates every path point and closes smoothly at the finish. Its parameter is fixed cumulative chord distance between the gate centers. Analytic spline derivatives give curvature. Saved output is sampled at approximately equal arc-length intervals.", symbols: [[tex`x(u),y(u)`, "Plan-view path coordinates"], [tex`\kappa`, "Signed path curvature (1/m)"]]},
      {title: "4. Minimum-curvature objective", equation: tex`\begin{aligned}\min_{\{d_i\}}\quad &\int\kappa(u)^2\,\|\mathbf p'(u)\|\,du+\lambda\sum_i(d_{i+2}-2d_{i+1}+d_i)^2\\\text{subject to}\quad &|d_i|\le\frac{w_i-W}{2}-m\end{aligned}`, text: "The first term is integrated squared curvature. The second discourages abrupt changes in successive gate offsets, with cyclic indexing and weight 0.001 for metre-valued inputs. L-BFGS-B starts at zero offsets and uses an analytic gradient with sparse spline solves. Eight-point Gauss quadrature integrates each segment. A global optimum is not guaranteed. Centerline mode keeps all offsets at zero without optimization.", symbols: [[tex`u,\mathbf p(u)`, "Spline parameter and path position"], [tex`i,\lambda`, "Gate index and offset-smoothing weight"]]}
    ];
  } else if (id === "lap-qss") {
    intro = "The racing line and path-frame GGV determine a speed profile. Curvature sets normal acceleration. The envelope supplies the remaining tangential acceleration and braking capacity.";
    sections = [
      {title: "1. Curvature and lateral demand", equation: tex`a_y=v^2\kappa`, text: "A tighter corner or higher speed needs more lateral acceleration. At each candidate speed, this demand selects a slice of the GGV with the remaining acceleration and braking capacity.", symbols: [[tex`v`, "Speed along the racing line"], [tex`\kappa`, "Racing-line curvature (1/m)"]]},
      {title: "2. Forward and backward speed passes", equation: tex`\begin{aligned} v_{i+1}^{2} &\le v_i^{2}+2a_{\mathrm{drive}}\,\Delta s_i \\ v_i^{2} &\le v_{i+1}^{2}+2b_{\mathrm{brake}}\,\Delta s_i \end{aligned}`, text: "The forward pass limits exit speed. The backward pass lowers entry speed enough to brake for the next corner. Repeated passes preserve the corner-speed limits around the lap.", symbols: [[tex`\Delta s_i`, "Distance between neighboring line samples"], [tex`a_{\mathrm{drive}}`, "Upper GGV acceleration at segment entry, which can be negative"], [tex`b_{\mathrm{brake}}\ge0`, "Braking magnitude from the GGV at the segment exit"]]},
      {title: "3. Segment travel times", equation: tex`T=\sum_i\frac{2\Delta s_i}{v_i+v_{i+1}}`, text: "Each segment’s travel time is its length divided by its average endpoint speed. The sum gives the closed-lap time.", symbols: [[tex`T`, "Predicted QSS lap time"]]}
    ];
  } else if (id === "ymd") {
    intro = "A steering and body-sideslip grid maps each combination to lateral acceleration and yaw moment.";
    sections = [
      {title: "1. Steering and sideslip grid", equation: tex`\delta=\delta_i,\qquad\beta=\beta_j`, text: "Each pair has the selected speed and yaw rate, with longitudinal, vertical and wheel balance enforced.", symbols: [[tex`\delta`, "Nominal mean front roadwheel angle"], [tex`\beta`, "Body sideslip angle"]]},
      {title: "2. Lateral response and yaw moment", equation: tex`a_y^{\mathrm{map}}=\dot v_y^{B}+r\,v_x^{B}-p\,v_z^{B},\qquad M_z=\left(\sum\mathbf{M}\right)_z`, text: "The map reports body-axis lateral acceleration using the full angular-velocity transport term, paired with body-axis yaw moment. These are outputs, so most points do not have zero yaw moment.", symbols: [[tex`v_x^B,v_y^B,v_z^B`, "Body-frame velocity components"], [tex`p,r`, "Body roll and yaw rates"], [tex`M_z`, "Net external yaw moment about body z"]]},
      {title: "3. Zero-moment curve", equation: tex`M_z(\beta,\delta)=0`, text: "Crossings are interpolated between converged samples. This identifies balanced yaw conditions within the map. It is not a time-domain stability test.", symbols: []}
    ];
  } else if (id === "steady-state") {
    intro = "The multibody vehicle settles at a target speed and lateral acceleration. Its settled response supplies steering, roll and sideslip.";
    sections = [dae,
      {title: "Target condition", equation: tex`e_v=v_{\mathrm{target}}-v,\qquad e_a=a_{y,\mathrm{target}}-a_y`, text: "The vehicle controller adjusts torque and steering to reduce these errors.", symbols: [[tex`e_v,e_a`, "Speed and lateral-acceleration errors"], [tex`\mathbf u`, "Steering and torque commands"]]},
      {title: "Settling criteria", equation: tex`|e_v|<\varepsilon_v,\qquad |e_a|<\varepsilon_a,\qquad |\dot y_j|<\varepsilon_j`, text: "Acceptance depends on errors and the rates of the monitored handling signals. Position and heading still change as the vehicle travels around a corner.", symbols: [[tex`y_j`, "Monitored acceleration, yaw rate, sideslip, roll or steering"], [tex`\varepsilon`, "Configured settling tolerance"]]}
    ];
  } else if (id === "four-post") {
    intro = "The chassis moves in heave and roll while the contact patches remain at their reference heights. The suspension determines the resulting wheel travel.";
    sections = [
      {title: "1. Global-x roll and local-z heave", equation: tex`\begin{aligned}\mathbf R &= \mathbf R_x(\phi) \\ \mathbf r_A^{\mathrm{world}} &= \mathbf R_x(\phi)\left(\mathbf r_{A,0}+h\,\mathbf e_z\right)\end{aligned}`, text: "The actuator starts at the world origin. Its revolute joint rolls about global x. The axle reference offset follows that rotation, then the prismatic joint translates the chassis along the rotated local z axis. Positive heave therefore follows local z, not global vertical when roll is nonzero. Front and rear receive the same commands.", symbols: [[tex`\phi`, "Commanded roll about global x (forward)"], [tex`h`, "Commanded heave along the actuator's local z axis"], [tex`\mathbf r_{A,0}`, "Nominal axle reference: wheel-center x and z, with y = 0"], [tex`\mathbf R_x,\mathbf e_z`, "Local-to-world roll rotation and local z unit vector"]]},
      {title: "2. Contact-patch constraints", equation: tex`z_{\mathrm{CP},i}=z_{\mathrm{ground},i}=z_{\mathrm{CP},i}^{\mathrm{initial}}`, text: "Each contact patch stays on the ground at its initial global z. Global x and y translation and all contact-frame rotations remain free. These constraints allow the contact patch to migrate and the wheel to change orientation as the suspension moves. The rig also applies scheduled longitudinal and lateral test forces.", symbols: [[tex`i`, "One of the four contact patches"], [tex`z_{\mathrm{ground},i}`, "Ground height taken from the initial global contact-patch z"]]},
      {title: "3. Suspension closure and reactions", equation: tex`\boldsymbol\Phi(\mathbf q;h,\phi)=\mathbf0`, text: "The multibody equations include the imposed chassis pose and contact constraints. Wheel travel, camber, toe, spring motion and reaction loads follow from the linkage geometry. Heave is an actuator displacement, not a prescribed wheel-travel value. The built-in schedule sweeps heave first, then roll.", symbols: [[tex`\mathbf q`, "Suspension coordinates solved by the model"], [tex`\boldsymbol\Phi`, "Joint, chassis-pose and contact-fixture constraints"]]}
    ];
  } else if (id === "lap-transient") {
    intro = "A feedback driver follows a QSS reference line and speed profile while the vehicle states evolve through time.";
    sections = [
      {title: "Reference lap", equation: tex`a_y^{\mathrm{ref}}(s)=v_{\mathrm{ref}}(s)^2\kappa(s)`, text: "The QSS calculation supplies the reference line and speed. The driver uses this as a target, not a prescribed vehicle trajectory.", symbols: [[tex`s`, "Distance along the reference line"]]},
      {title: "Driver feedback", equation: tex`\begin{aligned}\delta_{\mathrm{cmd}}&=\operatorname{clip}\!\left(\delta_{\mathrm{ff}}+k_\psi e_\psi-\operatorname{atan2}(k_e e_y,v)\right)\\ a_{\mathrm{cmd}}&=\operatorname{clip}\!\left(a_x^{\mathrm{ref}}+k_v(v_{\mathrm{ref}}-v)\right)\end{aligned}`, text: "Feedback corrects the reference steering and acceleration within command limits. Preview selects the reference steering and target speed.", symbols: [[tex`\delta_{\mathrm{ff}}`, "Feedforward steering from cornering trims"], [tex`e_\psi,e_y`, "Heading and cross-track errors"], [tex`k_\psi,k_e,k_v`, "Driver feedback gains"]]}, ode
    ];
  } else {
    const maneuver = ["maneuver", "mbd-maneuver"].includes(id);
    const reduced = ["maneuver", "reduced-ramp-steer", "reduced-step-steer"].includes(id);
    const isStep = ["reduced-step-steer", "mbd-step-steer"].includes(id);
    const isRamp = ["reduced-ramp-steer", "ramp-steer"].includes(id);
    if (!maneuver && !reduced && !isStep && !isRamp && id !== "transient") return "";
    intro = reduced ? "The selected DynPy model starts from straight-line trim and responds to steering with closed-loop speed control." : "The multibody vehicle responds to steering with closed-loop speed control.";
    const ramp = {title: "Steering ramp", equation: reduced ? tex`\delta(t)=\dot\delta_{\mathrm{cmd}}\,\operatorname{clip}(t-t_0,0,t_{\mathrm{end}}-t_0)` : tex`\delta(t)=\dot\delta_{\mathrm{cmd}}\max(t-t_0,0)`, text: reduced ? "Steering increases at a constant rate, then remains fixed after ramp end. Simulation end is separate." : "Handwheel angle increases at a constant rate until the run stops or a termination condition is reached.", symbols: [[tex`\dot\delta_{\mathrm{cmd}}`, "Commanded steering rate"], [tex`t_0`, "Steering start time"], ...(reduced ? [[tex`t_{\mathrm{end}}`, "Ramp end time"]] : [])]};
    const sine = {title: "Step and sine inputs", equation: tex`\delta_{\mathrm{sine}}(t)=A\sin(2\pi f(t-t_0))`, text: "The cases cover finite-rise steps and sustained sine inputs. Step metrics describe timing and overshoot. Sine fits give response gain and phase at each test frequency.", symbols: [[tex`A,f`, "Steering amplitude and frequency"], [tex`t_0`, "Steering start time"]]};
    const waveform = {title: "Steering waveform", equation: tex`\delta(t)=A\,s(\max(0,t-t_0)),\qquad s(\tau)=\begin{cases}\min(1,\tau/T)&\text{ramp or finite-rise step}\\\sin(2\pi f\tau)&\text{sine}\end{cases}`, text: "Ramp and step inputs hold their final magnitude. A sine continues until simulation end. One sine run gives a response at one frequency, not a frequency sweep.", symbols: [[tex`A`, "Steering magnitude"], [tex`t_0`, "Input start time"], [tex`T`, "Ramp duration or step rise time"], [tex`f`, "Sine frequency"]]};
    sections = [maneuver ? waveform : isStep ? step : isRamp ? ramp : sine, reduced ? ode : dae];
    if (reduced) sections.push(speed);
    if (maneuver) sections.push({title: "Model evaluation", text: reduced
      ? "Straight-line trim initializes the released states. KinPy corner lookups are generated automatically and evaluated using rack displacement and suspension travel. RK45 integrates 3 and 6 DOF. Radau integrates 10 and 14 DOF. The output sample period controls saved signals, not the adaptive solver steps."
      : "OpenModelica integrates the compiled BobLib vehicle and its joint constraints. The selected waveform drives the handwheel while the vehicle controller regulates speed. Vehicle edits must be included in the compiled model. A single sine run describes one frequency and amplitude, not a frequency sweep.", equation: "", symbols: []});
    intro += reduced ? " Steering is nominal mean front roadwheel angle." : " Steering is handwheel angle.";
  }
  const math = (value, displayMode = false) => katex.renderToString(value, {displayMode, throwOnError: true, trust: false});
  return `<div class="simulation-math"><p class="simulation-math-intro">${escapeHtml(intro)}</p>${simulationDiagramHtml(id)}${sections.map(section => `<section><h3>${escapeHtml(section.title)}</h3><p>${escapeHtml(section.text)}</p>${section.equation ? `<div class="simulation-equation">${math(section.equation, true)}</div>` : ""}${section.symbols.length ? `<dl class="simulation-symbols">${section.symbols.map(([symbol,meaning]) => `<dt>${math(symbol)}</dt><dd>${escapeHtml(meaning)}</dd>`).join("")}</dl>` : ""}</section>`).join("")}</div>`;
}

function simulationMethodHtml(workflow) {
  return `${docsLink(workflowDocsUrl(workflow.id), "Method and interpretation in BobDocs ↗")}${simulationMethodContentHtml(workflow)}`;
}

function simulationMethodContentHtml(workflow) {
  if (["maneuver", "mbd-maneuver"].includes(workflow?.id)) return simulationMathHtml(workflow.id);
  if (workflow.id === "racing-line") return `${simulationMathHtml(workflow.id)}<div class="simulation-math">
    <section><h3>Track format</h3><pre>x1,y1,x2,y2</pre><p>CSV coordinates are in metres. Each row pairs two points across the track. Rows follow the circuit in order, with each boundary on a consistent side. The circuit closes automatically. The boundaries interpolate every cone. Spline refinement prevents artificial narrowing or widening beyond the neighboring cone geometry, within 10 mm. Measured changes in width remain.</p></section>
    <section><h3>Scope and limitations</h3><ul><li>Clearance is enforced at the resampled gates only. Spline segments between gates are not checked for boundary crossing or swept-body clearance.</li><li>The objective does not minimize lap time. Tire grip, speed and GGV fidelity do not enter the line solve.</li><li>A linked QSS lap reuses the saved line samples and solves the speed profile separately.</li></ul></section>
    <details class="simulation-method-sources"><summary>Implementation sources</summary><ul>${["simulations/lap/core/track.py", "simulations/lap/core/racing_line.py"].map(path => `<li><a href="/files/${path}" target="_blank" rel="noopener">${path}</a></li>`).join("")}</ul></details></div>`;
  const guide = simulationMethodGuide(workflow.id);
  if (!guide) return "";
  const dynpy = guide.sources.includes("engines/dynpy/models.py");
  const sections = [["method", "Formulation"], ["inputs", "Inputs"], ["outputs", "Outputs"], ["limits", "Assumptions and limits"]];
  return `${simulationMathHtml(workflow.id)}<details class="simulation-method-notes"><summary>Method notes, inputs and limitations</summary><div class="simulation-method-guide">${dynpy ? `<section class="simulation-method-model"><h3>Vehicle model</h3><p>DynPy evaluates four contact patches separately, including at 3 DOF. KinPy supplies corner geometry from suspension travel and rack position. Front and rear MF5.2 tire fits provide forces and moments with load, camber and combined-slip dependence. Aero uses ride-height maps.</p><p>3 DOF describes planar body motion with algebraic load transfer. 6 adds heave, roll and pitch. 10 adds wheel rotation. 14 adds unsprung vertical motion. A quasi-steady solve balances these equations at a condition. A transient run integrates the released states over time.</p></section>` : ""}${sections.map(([key, title]) => {
    const tag = key === "method" ? "ol" : "ul";
    return `<section class="simulation-method-${key}"><h3>${title}</h3><${tag}>${guide[key].map(text => `<li>${escapeHtml(text)}</li>`).join("")}</${tag}></section>`;
  }).join("")}<details class="simulation-method-sources"><summary>Implementation sources</summary>
    <p>These files define the current method. A completed run retains its vehicle, configuration and available provenance in the saved archive. The method alone does not establish correlation with a real vehicle.</p>
    <ul>${guide.sources.map(path => `<li><a href="/files/${path.split("/").map(encodeURIComponent).join("/")}" target="_blank" rel="noopener">${escapeHtml(path)}</a></li>`).join("")}</ul></details></div></details>`;
}

function simWorkflowMeta(workflow) {
  if (["maneuver", "mbd-maneuver"].includes(workflow?.id)) return {
    title: "Maneuver", summary: "Vehicle response to ramp, step or sinusoidal steering.",
    sequence: [workflow.id === "maneuver" ? "Initial straight-line trim" : "MBD initialization", "Steering input and speed control", "Time integration"],
    parameters: ["Speed, steering waveform and timing"], outputs: ["Report and response signals"]};
  if (workflow?.id === "mbd-step-steer") return {
    title: "Step steer", summary: "Step-steer response of the multibody vehicle.",
    sequence: ["MBD initialization", "Finite-rise steering step", "Vehicle response"],
    parameters: ["Speed, steering step and rise time"], outputs: ["Response PDF and metrics CSV"],
  };
  if (workflow?.id === "reduced-ramp-steer") return {
    title: "Ramp steer", summary: "Constant-rate roadwheel steering from straight-line trim.",
    sequence: ["Initial straight-line trim", "PI speed control", "Steering ramp and hold"],
    parameters: ["Model DOF, target speed and steering rate", "Ramp start, ramp end and simulation end"],
    outputs: ["Response PDF, signal CSV and run summary"],
  };
  const fallback = {
    title: workflow?.label || "Simulation",
    summary: "The active vehicle and run settings define the simulation. Results include logs and registered outputs.",
    sequence: ["Vehicle definition", "Run configuration", "Workflow execution"],
    parameters: ["Solver and stop time", "Case-specific sweep values", "Report output paths"],
    outputs: ["Job log", "Registered reports and CSV files"],
  };
  return {
    "ggv": {
      title: "GGV",
      summary: "Longitudinal and lateral acceleration limits across speed.",
      sequence: ["Quasi-steady trim points"],
      parameters: ["Model fidelity. Speed coverage and acceleration searches are automatic"],
      outputs: ["Envelope CSV and PDF report"],
    },
    "ymd": {
      title: "Yaw moment diagram",
      summary: "Yaw moment and lateral acceleration across sideslip and steering.",
      sequence: ["Sideslip and steering grid"],
      parameters: ["Resolution. 14DOF model and full vehicle speed range"],
      outputs: ["Yaw moment CSV and PDF report"],
    },
    "reduced-step-steer": {
      title: "Step steer",
      summary: "Time response to a roadwheel steering step.",
      sequence: ["Initial trim", "Steering step with PI speed control"],
      parameters: ["DOF, speed, steer step and timing"],
      outputs: ["PDF report, signals CSV and summary"],
    },
    "racing-line": {title: "Racing line", summary: "A reusable path from track boundaries and vehicle clearance."},
    "lap-qss": {
      title: "QSS lap",
      summary: "A speed profile along a saved racing line using the linked GGV.",
      sequence: ["Linked-input validation and speed profile"],
      parameters: ["Linked GGV and racing-line results"],
      outputs: ["PDF report, lap CSV and summary"],
    },
    "lap-transient": {
      title: "Transient lap",
      summary: "Driver-controlled lap following a QSS reference line and speed profile.",
      sequence: ["QSS reference and driver-controlled response"],
      parameters: ["DOF, track, racing line, power cap and driver lookahead"],
      outputs: ["PDF report, QSS and transient lap CSVs and summary"],
    },
    "ramp-steer": {
      title: "Ramp Steer",
      summary: "Steering ramp across a range of speeds.",
      sequence: ["VehicleSim build", "Vehicle initialization", "Speed cases", "Steering ramp", "Report metrics"],
      parameters: ["Velocity isolines", "Handwheel ramp timing and amplitude", "Nonlinearity cutoff", "Solver tolerance and stop time"],
      outputs: ["Ramp steer PDF report", "Metrics CSV", "Job log with build and run output"],
    },
    "steady-state": {
      title: "Steady State",
      summary: "Settled cornering across lateral-acceleration targets.",
      sequence: ["VehicleSim build", "Target initialization", "Closed-loop control", "Settling checks", "Metrics export"],
      parameters: ["Target lateral-acceleration grid", "Velocity-specific Ay caps", "Convergence criteria", "Report and solver controls"],
      outputs: ["Steady-state PDF report", "Metrics CSV", "Settled-point job log"],
    },
    transient: {
      title: "Transient",
      summary: "Response to step and sine steering inputs.",
      sequence: ["VehicleSim build", "Input schedule", "Time integration", "Response channels", "Run summary"],
      parameters: ["Input type and amplitude", "Input timing/frequency", "Initial speed", "Stop time, step size, and solver"],
      outputs: ["Transient PDF report", "Metrics CSV", "Time-response job log"],
    },
    "four-post": {
      title: "Four Post",
      summary: "Suspension response to heave, roll, and corner loads.",
      sequence: ["Cached front/rear KnC binaries", "Fixed contact heights", "Chassis heave and roll", "Contact-patch test forces", "Suspension metrics"],
      parameters: ["Chassis heave and roll amplitudes", "Contact-patch test forces", "Handwheel angle", "Report settings"],
      outputs: ["Four-post PDF report", "Metrics CSV", "Curves and binary provenance"],
    },
  }[workflow?.id] || fallback;
}

function studyGroupMeta(groupId) {
  return STUDY_GROUPS.find((group) => group.id === groupId) || { id: groupId, label: humanizeToken(groupId || "Study") };
}

function studyDescription(workflow) {
  return {
    ggv: "Acceleration envelope and track-profile grip proxies.",
    ymd: "Beta and steer sweeps for yaw moment authority.",
    "vehicle-review": "Report-ready vehicle, envelope, and rubric coverage.",
    "standard-sens": "Modelica DOE around the standard simulation model.",
    "envelope-sens": "Legacy capacity-model sensitivity sweep for envelope metrics.",
  }[workflow?.id] || workflow?.config?.path || "";
}

function studyWorkflowGuide(workflow) {
  return {
    ggv: {
      title: "GGV Envelope",
      copy: "The speed grid and search bounds define the acceleration envelope calculation.",

    },
    ymd: {
      title: "Yaw Moment Diagram",
      copy: "Sideslip, steering and speed grids define the lateral-acceleration and yaw-moment map.",

    },
    "vehicle-review": {
      title: "Vehicle Review",
      copy: "Report settings cover labels and envelope regeneration before assembly.",

    },
    "standard-sens": {
      title: "Standard Sensitivity",
      copy: "The DOE sampler defines a sensitivity study using the Modelica vehicle.",

    },
    "envelope-sens": {
      title: "Envelope Sensitivity",
      copy: "This study uses the legacy tire-capacity and yaw models, not DynPy or its selected DOF.",

    },
  }[workflow?.id] || {
    title: workflow?.label || "Study",
    copy: "Study settings define the analysis of the selected vehicle.",

  };
}

function configValue(data, path, fallback = null) {
  if (!data || !path) return fallback;
  const parts = path.split(".");
  let current = data;
  for (const part of parts) {
    if (current == null || typeof current !== "object" || !(part in current)) return fallback;
    current = current[part];
  }
  return current;
}

function arrayRangeLabel(values, unit = "") {
  if (!Array.isArray(values) || !values.length) return "Not set";
  const numbers = values
    .filter((value) => value !== null && value !== undefined && value !== "")
    .map(Number)
    .filter(Number.isFinite);
  if (!numbers.length) return `${values.length} items`;
  const suffix = unit ? ` ${unit}` : "";
  if (numbers.length === 1) return `${formatNumber(numbers[0])}${suffix}`;
  const range = finiteRange(numbers);
  return `${formatNumber(range.min)} to ${formatNumber(range.max)}${suffix}`;
}

function scalarLabel(value, unit = "") {
  const numeric = Number(value);
  if (Number.isFinite(numeric)) return `${formatNumber(numeric)}${unit ? ` ${unit}` : ""}`;
  if (value === true) return "On";
  if (value === false) return "Off";
  return value == null || value === "" ? "Not set" : String(value);
}

function studyVariables(data) {
  return Array.isArray(data?.variables) ? data.variables : [];
}

function studyMetric(label, value) {
  return `
    <div class="study-metric">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
    </div>
  `;
}

function studyMetrics(workflow, data) {
  if (workflow?.id === "ggv") {
    return [
      studyMetric("Model", scalarLabel(configValue(data, "generation.model_dof"), "DOF")),
      studyMetric("Speed range", "Vehicle limit"),
    ];
  }
  if (workflow?.id === "ymd") {
    return [
      studyMetric("Model", "14 DOF"),
      studyMetric("Speed range", "Vehicle limit"),
      studyMetric("Resolution", scalarLabel(configValue(data, "generation.resolution") || "standard")),
    ];
  }
  if (workflow?.id === "vehicle-review") {
    return [
      studyMetric("Report", scalarLabel(configValue(data, "report.brand"))),
      studyMetric("GGV", scalarLabel(configValue(data, "generation.regenerate_ggv"))),
      studyMetric("YMD", scalarLabel(configValue(data, "generation.regenerate_ymd"))),
    ];
  }
  if (workflow?.group === "opt") {
    const variables = studyVariables(data);
    return [
      studyMetric("Variables", scalarLabel(variables.length)),
      studyMetric("Sampler", scalarLabel(configValue(data, "sampling.method"))),
      studyMetric("Intervals", scalarLabel(configValue(data, "sampling.intervals"))),
    ];
  }
  return [
    studyMetric("Config", workflow?.config?.exists ? "Ready" : "Missing"),
    studyMetric("Outputs", `${workflow?.outputs?.filter((output) => output.exists).length || 0}`),
    studyMetric("Action", workflow?.actions?.[0]?.label || "Run"),
  ];
}

function workflowModelLabel(workflow) {
  const model = workflow?.model;
  if (!model) return "";
  let dofs = model.model_dofs || [];
  if (workflow.id === "maneuver" && state.simModalOpen && state.simConfigPayload?.id === "maneuver") {
    dofs = [Number(state.simConfigPayload.data.model_dof)];
  }
  if (state.simModalOpen && workflow.id === state.selectedWorkflowId
      && state.simConfigPayload?.id === workflow.config_id) {
    const dofInput = Array.from(document.querySelectorAll("#sim-config-form [data-config-path]"))
      .find((input) => JSON.parse(input.dataset.configPath).at(-1) === "model_dof");
    if (dofInput) dofs = [Number(dofInput.value)];
  }
  const fidelity = dofs.length ? `${dofs.join("/")} DOF` : model.fidelity;
  const method = dofs.length ? model.method : "";
  return [model.engine, fidelity, method, model.runtime].filter(Boolean).join(" · ");
}

function studyDiagnosticHtml(workflow, data) {
  if (!workflow) return `<div class="empty-state">Select a study to inspect its setup.</div>`;
  const group = studyGroupMeta(workflow.group);
  return `
    <div class="study-diagnostic-summary">
      <div>
        <span class="context-label">${escapeHtml(group.label)}</span>
        <h3>${escapeHtml(workflow.label)}</h3>${infoHint("Study information", "Method, inputs, outputs and assumptions.", workflowDocsUrl(workflow.id))}
        <p>${escapeHtml(workflowModelLabel(workflow))}</p>
        <p>${escapeHtml(studyDescription(workflow))}</p>
      </div>
      <div class="study-metrics">
        ${studyMetrics(workflow, data).join("")}
      </div>
    </div>
    <div class="study-figure-shell">
      ${studyFigureHtml(workflow, data)}
    </div>
  `;
}

function studyFigureHtml(workflow, data) {
  if (workflow?.id === "ggv") return ggvFigureHtml();
  if (workflow?.id === "ymd") return ymdFigureHtml(data);
  if (workflow?.id === "vehicle-review") return reviewFigureHtml(data);
  if (workflow?.group === "opt") return optFigureHtml(data);
  return `<div class="study-figure-empty">Study diagnostic</div>`;
}

function ggvFigureHtml() {
  return `
    <div class="study-figure ggv-figure">
      <div class="ggv-axis ggv-axis-x"></div>
      <div class="ggv-axis ggv-axis-y"></div>
      <div class="ggv-envelope"></div>
      <span class="ggv-label top">Lateral</span>
      <span class="ggv-label left">Braking</span>
      <span class="ggv-label right">Acceleration</span>
    </div>
  `;
}

function ymdFigureHtml(data) {
  const cells = Array.from({ length: 54 }, (_, index) => {
    const heat = Math.abs((index % 9) - 4) + Math.abs(Math.floor(index / 9) - 2);
    return `<span class="heat-${Math.max(0, Math.min(4, heat))}"></span>`;
  }).join("");
  return `
    <div class="study-figure ymd-figure">
      <div class="ymd-grid">${cells}</div>
      <div class="ymd-zero-line"></div>
      <span class="ymd-label beta">Beta ${escapeHtml(arrayRangeLabel([configValue(data, "generation.beta_min_deg"), configValue(data, "generation.beta_max_deg")], "deg"))}</span>
      <span class="ymd-label steer">Roadwheel ${escapeHtml(arrayRangeLabel([configValue(data, "generation.hwa_min_deg"), configValue(data, "generation.hwa_max_deg")], "deg"))}</span>
    </div>
  `;
}

function reviewFigureHtml(data) {
  const items = [
    ["GGV", configValue(data, "generation.regenerate_ggv")],
    ["YMD", configValue(data, "generation.regenerate_ymd")],
    ["PDF", configValue(data, "output.pdf_filename")],
    ["Metrics", configValue(data, "output.metrics_csv_filename")],
  ];
  return `
    <div class="study-figure review-figure">
      ${items.map(([label, value]) => `
        <div class="review-row">
          <span>${escapeHtml(label)}</span>
          <strong>${escapeHtml(scalarLabel(value))}</strong>
        </div>
      `).join("")}
    </div>
  `;
}

function optFigureHtml(data) {
  const variables = studyVariables(data).slice(0, 6);
  if (!variables.length) {
    return `<div class="study-figure-empty">No variables listed in this study config.</div>`;
  }
  return `
    <div class="study-figure opt-figure">
      ${variables.map((variable, index) => {
        const range = Array.isArray(variable.range) ? variable.range : variable.values;
        return `
          <div class="opt-range-row">
            <span>${escapeHtml(variable.label || variable.path || `Variable ${index + 1}`)}</span>
            <div class="opt-range-track"><i style="width: ${Math.max(18, 96 - index * 8)}%"></i></div>
            <strong>${escapeHtml(arrayRangeLabel(range))}</strong>
          </div>
        `;
      }).join("")}
    </div>
  `;
}

async function duplicateSimulation(id) {
  await saveSimulationEdits();
  const payload = await simulationRequest("duplicate", {id});
  await openSimulation(payload.simulation.id);
}

async function setSimulationBaseline(id, runId) {
  await saveSimulationEdits();
  await simulationRequest("set-baseline", {id, run_id: runId || null});
  state.resultComparison = null;
  state.resultBaselinePayload = null;
  renderSimulationWorkspace();
  if (state.view === "studies") await refreshResultPlot();
}

function renderResultComparisonControls() {
  const panel = document.getElementById("result-comparison");
  if (!panel) return;
  const simulation = selectedSimulation();
  panel.hidden = !simulation;
  if (!simulation) return;
  const select = document.getElementById("result-baseline-source");
  const runs = savedResults().filter(run => run.vehicle_key === activeVehicleKey() && run.workflow?.id === simulation.workflow_id);
  select.innerHTML = '<option value="">None</option>' + runs.map(run => `<option value="${escapeHtml(run.id)}"${run.id === simulation.baseline_run_id ? " selected" : ""}>${escapeHtml(run.simulation?.name || run.name || "Run")} · ${escapeHtml(run.created_label)}</option>`).join("");
  if (simulation.baseline_run_id && !runs.some(run => run.id === simulation.baseline_run_id)) {
    select.insertAdjacentHTML("beforeend", `<option value="${escapeHtml(simulation.baseline_run_id)}" selected>Unavailable baseline</option>`);
  }
  select.onchange = event => workspaceAction(() => setSimulationBaseline(simulation.id, event.target.value));
  const toggle = document.getElementById("result-compare-baseline");
  toggle.checked = state.resultCompareBaseline;
  const ymdCarpet = Boolean(state.resultSourceDetail?.ymd && state.resultXAxis === "ay_g"
    && state.resultSelectedSignals.length === 1 && state.resultSelectedSignals[0] === "mz_nm"
    && !state.resultColorSignal);
  toggle.disabled = !simulation.baseline_run_id || ymdCarpet;
  if (ymdCarpet) toggle.checked = false;
  toggle.title = ymdCarpet ? "Baseline overlay is unavailable for the YMD speed-slice view."
    : toggle.disabled ? "No baseline run is selected." : "";
  toggle.onchange = async () => {
    state.resultCompareBaseline = toggle.checked;
    saveResultSettings();
    await refreshResultPlot();
  };
  const comparison = state.resultComparison;
  document.getElementById("result-comparison-status").textContent = state.resultComparisonMessage;
  const changes = document.getElementById("result-input-changes");
  changes.hidden = !comparison?.available;
  const list = document.getElementById("result-input-changes-list");
  const value = input => input === null ? "None" : typeof input === "object" ? JSON.stringify(input) : String(input);
  list.innerHTML = comparison?.changes?.length ? comparison.changes.map(change => `<div class="result-input-change"><strong>${escapeHtml(change.path.replaceAll("_", " ").replaceAll(".", " › "))}</strong><span>${escapeHtml(value(change.before))}</span><span aria-hidden="true">→</span><span>${escapeHtml(value(change.after))}</span></div>`).join("") : '<p class="muted">No vehicle or analysis setting changes.</p>';
}

async function refreshResultBaseline() {
  state.resultBaselinePayload = null;
  state.resultComparison = null;
  state.resultComparisonMessage = "";
  const simulation = selectedSimulation();
  if (!simulation?.baseline_run_id || !state.resultPlotPayload) {
    renderResultComparisonControls();
    return;
  }
  const context = () => JSON.stringify([resultRequestContext(), selectedSimulation()?.baseline_run_id,
    state.selectedResultSourcePath, state.resultXAxis, state.resultSelectedSignals, state.resultColorSignal, state.resultCompareBaseline]);
  const requestContext = context();
  const runId = selectedSavedResult()?.id;
  try {
    const query = new URLSearchParams({vehicle_key: activeVehicleKey(), id: simulation.id});
    if (runId) query.set("run_id", runId);
    const response = await api(`/api/simulations/comparison?${query}`);
    if (context() !== requestContext) return;
    const comparison = response.comparison;
    state.resultComparison = comparison;
    state.resultComparisonMessage = comparison.message || (comparison.baseline?.id === runId ? "This run is the baseline." : `${comparison.changes.length} setting changes`);
    if (comparison.available && state.resultCompareBaseline && comparison.baseline.id !== runId) {
      const label = selectedResultSource()?.label;
      const file = comparison.baseline.files.find(file => file.kind === "csv" && file.label === label);
      if (!file) throw new Error("The baseline has no matching signal file.");
      const detail = await api(`/api/results/source?path=${encodeURIComponent(file.path)}`);
      if (context() !== requestContext) return;
      if (state.resultXAxis !== "__index__" && !detail.numeric_columns.includes(state.resultXAxis)) throw new Error("The baseline does not contain this X signal.");
      const signals = state.resultSelectedSignals.filter(signal => detail.numeric_columns.includes(signal));
      if (!signals.length) throw new Error("The baseline has none of the selected signals.");
      const color = state.resultColorSignal;
      if (color && !detail.numeric_columns.includes(color)) throw new Error("The baseline does not contain this color signal.");
      const payload = await api("/api/results/series", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({path: file.path, x_axis: state.resultXAxis, signals, color_signal: color, max_points: 2200})});
      if (context() !== requestContext) return;
      state.resultBaselinePayload = payload;
      if (signals.length !== state.resultSelectedSignals.length) state.resultComparisonMessage += ". Some signals are absent from the baseline.";
    }
  } catch (error) {
    if (context() !== requestContext) return;
    state.resultComparisonMessage = error.message;
  }
  renderResultComparisonControls();
  renderResultPlotCanvas();
}

function renderStudies() {
  renderSignalExplorerName();
  state.activeStudyTab = "saved";
  renderResultSaveControls();
  renderSavedResultCatalog();
  renderSavedResultSummary();
  renderSavedResultOutputs();
  const signals = ["signals", "lap"].includes(selectedSimulation()?.visualizations?.find(child => child.id === state.selectedVisualizationId)?.kind);
  const explorer = document.getElementById("signal-explorer");
  if (!explorer) return;
  explorer.hidden = !signals;
  document.querySelector("#studies-view .archive-workspace").hidden = signals;
  if (signals) {
    const files = (selectedSavedResult()?.files || []).filter(file => file.kind === "csv");
    if (!files.some(file => file.path === state.selectedResultSourcePath)) {
      state.selectedResultSourcePath = (files.find(file => file.label === resultVisualization()?.settings?.source_label) || files.find(file => file.label === (selectedSimulation()?.workflow_id === "ymd" ? "Raw CSV" : "Signals")) || files[0])?.path || null;
      state.resultSourceDetail = null;
      state.resultPlotPayload = null;
      state.resultBaselinePayload = null;
      state.resultComparison = null;
      state.resultComparisonMessage = "";
      state.resultPlotStatus = "idle";
    }
    renderResultExplorer();
  }
}

function renderResultSaveControls() {
  const context = document.getElementById("studies-context");
  if (context) {
    const status = state.resultsStatusMessage ? ` | ${state.resultsStatusMessage}` : "";
    const count = savedResults().length;
    const packageLabel = count === 1 ? "1 local run" : `${count} local runs`;
    context.textContent = state.selectedSimulationId
      ? `${selectedSimulation()?.name || "Simulation"} · Results${status}`
      : `Local simulation archive | ${packageLabel}${status}`;
  }
  const saveButton = document.getElementById("run-study-btn");
  if (saveButton) {
    saveButton.textContent = state.savingResults ? "Saving..." : "Save Review Package";
    saveButton.disabled = !canSaveActiveResults();
    saveButton.title = saveActiveResultsDisabledReason();
  }
  const nameInput = document.getElementById("save-results-name");
  const workflow = selectedWorkflow();
  if (nameInput && workflow) {
    nameInput.placeholder = `Save ${workflow.label} results as`;
  }
}

function renderResultSourceCatalog() {
  const grid = document.getElementById("result-source-grid");
  if (!grid) return;
  const sources = resultSources();
  if (!activeVehicleConfigReady()) {
    grid.innerHTML = `<div class="empty-state">Save this vehicle config before viewing result sources.</div>`;
    return;
  }
  if (!sources.length) {
    grid.innerHTML = `<div class="empty-state">No CSV result sources saved for this vehicle config.</div>`;
    return;
  }
  grid.innerHTML = sources.map(resultSourceCard).join("");
  grid.querySelectorAll("[data-result-source]").forEach((card) => {
    card.addEventListener("click", async () => {
      await selectResultSource(card.dataset.resultSource);
    });
  });
}

function resultSourceCard(source) {
  const active = source.path === state.selectedResultSourcePath;
  return `
    <article class="workflow-card result-source-card ${active ? "active" : ""}" data-result-source="${escapeHtml(source.path)}">
      <div class="card-head">
        <div class="card-title">${escapeHtml(source.label || source.path)}</div>
        <span class="mini-pill">${escapeHtml(source.group || "Results")}</span>
      </div>
      <div class="card-meta">${escapeHtml(source.path)}</div>
      <div class="signal-row">
        <span class="mini-pill ok">${formatNumber(source.row_count || 0)} rows</span>
        <span class="mini-pill">${(source.numeric_columns || []).length}/${(source.columns || []).length} numeric</span>
      </div>
    </article>
  `;
}

function resultVisualization() {
  return selectedSimulation()?.visualizations?.find(child => child.id === state.selectedVisualizationId);
}

function resultRequestContext() {
  return JSON.stringify([activeVehicleKey(), state.selectedSimulationId, state.selectedVisualizationId, state.selectedResultId]);
}

let resultSettingsSave = Promise.resolve();
function saveResultSettings() {
  const child = resultVisualization();
  if (!child || !["signals", "lap"].includes(child.kind) || !state.resultSourceDetail) return;
  const settings = {
    x_axis: state.resultXAxis, signals: [...state.resultSelectedSignals],
    color_signal: state.resultColorSignal, source_label: selectedResultSource()?.label || "",
    compare_baseline: state.resultCompareBaseline,
  };
  child.settings = settings;
  const context = resultRequestContext();
  const body = JSON.stringify({action: "update-visualization", vehicle_key: activeVehicleKey(),
    id: state.selectedSimulationId, child_id: child.id, settings});
  // Keep rapid selections ordered without letting an old response replace the current workspace.
  resultSettingsSave = resultSettingsSave.then(() => api("/api/simulations/visualization-settings", {
    method: "POST", headers: {"Content-Type": "application/json"}, body,
  })).catch(error => {
    if (resultRequestContext() !== context) return;
    state.resultPlotMessage = `Could not save plot settings: ${error.message}`;
    renderResultPlotCanvas();
  });
  return resultSettingsSave;
}

function restoreResultSettings(detail, settings = resultVisualization()?.settings || {}) {
  const numeric = detail.numeric_columns || [];
  const lap = isLapMap();
  state.resultXAxis = lap ? "x_m" : settings.x_axis === "__index__" || numeric.includes(settings.x_axis)
    ? settings.x_axis : defaultResultXAxis(detail);
  state.resultSelectedSignals = lap ? ["y_m"] : (settings.signals || [])
    .filter(signal => numeric.includes(signal) && signal !== state.resultXAxis);
  if (!state.resultSelectedSignals.length && (!Array.isArray(settings.signals) || settings.signals.length)) {
    state.resultSelectedSignals = defaultResultSignals(detail);
  }
  const color = settings.color_signal ?? (lap ? "speed_mps" : "");
  state.resultColorSignal = numeric.includes(color) ? color : "";
  state.resultCompareBaseline = settings.compare_baseline === true;
}

async function selectResultSource(path) {
  if (!path) return;
  state.selectedResultSourcePath = path;
  state.resultSourceDetail = null;
  state.resultPlotPayload = null;
  state.resultBaselinePayload = null;
  state.resultComparison = null;
  state.resultComparisonMessage = "";
  state.resultPlotStatus = "loading";
  state.resultPlotMessage = "";
  state.resultSelectedSignals = [];
  renderStudies();
  await loadResultSource(path, true);
}

async function loadResultSource(path = state.selectedResultSourcePath, saveSettings = false) {
  if (!path) return;
  const context = resultRequestContext();
  state.resultPlotStatus = "loading";
  renderResultExplorer();
  try {
    const detail = await api(`/api/results/source?path=${encodeURIComponent(path)}`);
    if (state.selectedResultSourcePath !== path || resultRequestContext() !== context) return;
    state.resultSourceDetail = detail;
    restoreResultSettings(detail);
    if (saveSettings) saveResultSettings();
    state.resultHoverIndex = null;
    state.resultPlotStatus = "idle";
    renderStudies();
    await refreshResultPlot();
  } catch (error) {
    if (state.selectedResultSourcePath !== path || resultRequestContext() !== context) return;
    state.resultPlotStatus = "error";
    state.resultPlotMessage = error.message;
    renderResultExplorer();
  }
}

function defaultResultXAxis(detail) {
  if (detail?.ymd) return "ay_g";
  const candidates = detail?.x_candidates || [];
  return candidates[0] || "__index__";
}

function defaultResultSignals(detail) {
  if (detail?.ymd) return ["mz_nm"];
  const xAxis = state.resultXAxis || defaultResultXAxis(detail);
  const preferred = ["value", "accY", "ay_mps2", "ax_accel_mps2", "roll", "yawVel", "speed_mps"];
  const numeric = (detail?.numeric_columns || []).filter((column) => column !== xAxis);
  const ordered = [
    ...preferred.filter((column) => numeric.includes(column)),
    ...numeric.filter((column) => !preferred.includes(column)),
  ];
  return ordered.slice(0, Math.min(3, ordered.length));
}

function renderResultExplorer() {
  const source = selectedResultSource();
  if (!source) {
    document.getElementById("ymd-speed-control").hidden = true;
    renderResultSourceDiagnostic(null);
    renderResultControls(null);
    renderResultPlotCanvas();
    return;
  }
  const detail = state.resultSourceDetail?.path === source.path ? state.resultSourceDetail : null;
  if (!detail && state.resultPlotStatus !== "loading") {
    loadResultSource(source.path);
  }
  renderResultSourceDiagnostic(detail || source);
  renderResultControls(detail);
  showYmdSpeedSlice();
  renderResultPlotCanvas();
}

function renderResultSourceDiagnostic(source) {
  const target = document.getElementById("result-source-diagnostic");
  if (!target) return;
  if (!source) {
    target.innerHTML = `<div class="empty-state">No result source selected.</div>`;
    return;
  }
  target.innerHTML = `
    <div class="study-diagnostic-summary">
      <div>
        <span class="context-label">${escapeHtml(source.group || "Results")}</span>
        <h3>${escapeHtml(source.label || source.path)}</h3>
        <p>${escapeHtml(source.path || "")}</p>
      </div>
      <div class="study-metrics">
        ${studyMetric("Rows", formatNumber(source.row_count || 0))}
        ${studyMetric("Signals", String((source.numeric_columns || []).length))}
        ${studyMetric("Size", fmtBytes(source.size || 0))}
      </div>
    </div>
    <div class="study-figure-shell">
      <div class="study-figure result-figure">
        ${(source.numeric_columns || []).slice(0, 10).map((column) => `
          <div class="review-row">
            <span>${escapeHtml(column)}</span>
            <strong>${column === state.resultXAxis ? "x axis" : state.resultSelectedSignals.includes(column) ? "selected" : "available"}</strong>
          </div>
        `).join("") || `<div class="study-figure-empty">No numeric signals found.</div>`}
      </div>
    </div>
  `;
}

function isLapMap() {
  return selectedSimulation()?.visualizations?.find(child => child.id === state.selectedVisualizationId)?.kind === "lap";
}

function resultSignalColor(value, domain) {
  const fraction = domain[1] === domain[0] ? .5 : clamp((value - domain[0]) / (domain[1] - domain[0]), 0, 1);
  return `hsl(${240 - 220 * fraction}, 80%, 58%)`;
}

function renderResultControls(detail) {
  const xSelect = document.getElementById("result-x-axis");
  const search = document.getElementById("result-signal-search");
  const list = document.getElementById("result-signal-list");
  const selected = document.getElementById("result-selected-signals");
  if (!xSelect || !search || !list || !selected) return;
  if (!detail) {
    xSelect.innerHTML = `<option value="__index__">Row index</option>`;
    search.value = state.resultSignalSearch || "";
    list.innerHTML = `<div class="empty-state">Loading signals.</div>`;
    selected.innerHTML = "";
    return;
  }
  renderResultComparisonControls();
  const numeric = detail.numeric_columns || [];
  const colorSelect = document.getElementById("result-color-signal");
  if (colorSelect) {
    if (!numeric.includes(state.resultColorSignal)) state.resultColorSignal = "";
    colorSelect.innerHTML = '<option value="">None</option>' + numeric.map(column =>
      `<option value="${escapeHtml(column)}"${column === state.resultColorSignal ? " selected" : ""}>${escapeHtml(column)}</option>`).join("");
    colorSelect.onchange = async event => { state.resultColorSignal = event.target.value; saveResultSettings(); await refreshResultPlot(); };
    const lap = isLapMap();
    xSelect.parentElement.hidden = lap;
    search.parentElement.hidden = lap;
    list.hidden = lap;
  }
  if (state.resultXAxis !== "__index__" && !numeric.includes(state.resultXAxis)) {
    state.resultXAxis = defaultResultXAxis(detail);
  }
  state.resultSelectedSignals = state.resultSelectedSignals.filter((signal) => numeric.includes(signal) && signal !== state.resultXAxis);
  xSelect.innerHTML = [
    `<option value="__index__"${state.resultXAxis === "__index__" ? " selected" : ""}>Row index</option>`,
    ...numeric.map((column) => `<option value="${escapeHtml(column)}"${column === state.resultXAxis ? " selected" : ""}>${escapeHtml(column)}</option>`),
  ].join("");
  xSelect.onchange = async (event) => {
    state.resultXAxis = event.target.value;
    state.resultSelectedSignals = state.resultSelectedSignals.filter((signal) => signal !== state.resultXAxis);
    if (!state.resultSelectedSignals.length) state.resultSelectedSignals = defaultResultSignals(detail);
    renderResultControls(detail);
    renderResultSourceDiagnostic(detail);
    saveResultSettings();
    await refreshResultPlot();
  };
  search.value = state.resultSignalSearch || "";
  search.oninput = (event) => {
    state.resultSignalSearch = event.target.value;
    renderResultControls(detail);
  };
  const needle = state.resultSignalSearch.trim().toLowerCase();
  const signals = numeric
    .filter((column) => column !== state.resultXAxis)
    .filter((column) => !needle || column.toLowerCase().includes(needle));
  list.innerHTML = signals.length
    ? signals.map((column) => `
      <label class="result-signal-option">
        <input type="checkbox" value="${escapeHtml(column)}"${state.resultSelectedSignals.includes(column) ? " checked" : ""}>
        <span>${escapeHtml(column)}</span>
      </label>
    `).join("")
    : `<div class="empty-state">No matching signals.</div>`;
  list.querySelectorAll("input[type='checkbox']").forEach((input) => {
    input.addEventListener("change", async () => {
      const signal = input.value;
      if (input.checked) state.resultSelectedSignals = [...new Set([...state.resultSelectedSignals, signal])];
      else state.resultSelectedSignals = state.resultSelectedSignals.filter((item) => item !== signal);
      renderResultControls(detail);
      renderResultSourceDiagnostic(detail);
      saveResultSettings();
      await refreshResultPlot();
    });
  });
  selected.innerHTML = state.resultSelectedSignals.length
    ? state.resultSelectedSignals.map((signal) => `<span class="mini-pill ok">${escapeHtml(signal)}</span>`).join("")
    : `<span class="mini-pill missing">No signals</span>`;
}

const ymdSpeedSelections = new Map();

function showYmdSpeedSlice() {
  const detail = state.resultSourceDetail;
  const control = document.getElementById("ymd-speed-control");
  const active = Boolean(detail?.ymd?.slices.length && !state.resultColorSignal && state.resultXAxis === "ay_g"
    && state.resultSelectedSignals.length === 1 && state.resultSelectedSignals[0] === "mz_nm");
  control.hidden = !active;
  if (!active) return false;
  const slices = detail.ymd.slices;
  const slider = document.getElementById("ymd-speed-slider");
  const index = Math.min(slices.length - 1, ymdSpeedSelections.get(detail.path)
    ?? slices.reduce((best, slice, i) => Math.abs(slice.speed - 15) < Math.abs(slices[best].speed - 15) ? i : best, 0));
  slider.max = String(slices.length - 1);
  slider.value = String(index);
  slider.disabled = slices.length === 1;
  const show = () => {
    const selected = Number(slider.value);
    ymdSpeedSelections.set(detail.path, selected);
    const slice = slices[selected];
    document.getElementById("ymd-speed-value").textContent = `${formatNumber(slice.speed)} m/s${slices.length === 1 ? " · only recorded speed" : ""}`;
    const loadInfo = document.getElementById("ymd-load-info");
    if (loadInfo) {
      const info = slice.load_info;
      loadInfo.textContent = info?.extrapolated_points
        ? `${info.extrapolated_points} of ${info.shown_points} displayed states outside the tire load-fit range · extrapolated`
        : "";
      loadInfo.title = info ? `Sampled loads: ${formatNumber(info.minimum_load_n)}–${formatNumber(info.maximum_load_n)} N. Tire fit: ${formatNumber(info.fit_minimum_load_n)}–${formatNumber(info.fit_maximum_load_n)} N.` : "";
    }
    state.resultPlotPayload = {...slice, ymd: true, x_extent: detail.ymd.x_extent, y_extent: detail.ymd.y_extent};
    state.resultBaselinePayload = null;
    state.resultHoverIndex = null;
    state.resultPlotStatus = "ready";
    renderResultPlotCanvas();
  };
  slider.oninput = show;
  show();
  return true;
}

async function refreshResultPlot() {
  if (showYmdSpeedSlice()) return;
  const detail = state.resultSourceDetail;
  const context = resultRequestContext();
  const selection = JSON.stringify([state.resultXAxis, state.resultColorSignal, state.resultSelectedSignals]);
  if (!detail?.path || !state.resultSelectedSignals.length) {
    state.resultPlotPayload = null;
    state.resultBaselinePayload = null;
    state.resultComparison = null;
    state.resultComparisonMessage = "";
    renderResultPlotCanvas();
    return;
  }
  state.resultPlotStatus = "loading";
  state.resultPlotMessage = "";
  renderResultPlotCanvas();
  try {
    const path = detail.path;
    const xAxis = state.resultXAxis;
    const colorSignal = state.resultColorSignal;
    const selected = state.resultSelectedSignals.join("\n");
    const payload = await api("/api/results/series", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        path: detail.path,
        x_axis: state.resultXAxis,
        color_signal: colorSignal,
        signals: state.resultSelectedSignals,
        max_points: 2200,
      }),
    });
    if (resultRequestContext() !== context || state.selectedResultSourcePath !== path || state.resultXAxis !== xAxis || state.resultColorSignal !== colorSignal || state.resultSelectedSignals.join("\n") !== selected) return;
    state.resultPlotPayload = payload;
    state.resultPlotStatus = "ready";
    await refreshResultBaseline();
  } catch (error) {
    if (resultRequestContext() !== context || state.resultSourceDetail !== detail
        || JSON.stringify([state.resultXAxis, state.resultColorSignal, state.resultSelectedSignals]) !== selection) return;
    state.resultPlotStatus = "error";
    state.resultPlotMessage = error.message;
    state.resultPlotPayload = null;
    state.resultBaselinePayload = null;
    state.resultComparison = null;
    state.resultComparisonMessage = "";
  }
  renderResultPlotCanvas();
}

const resultCursors = new Map();

function readResultCursor(runId) {
  return runId ? resultCursors.get(runId) || null : null;
}

function setResultCursor(runId, cursor) {
  if (!runId) return;
  resultCursors.set(runId, cursor);
}

function resultCursorIndex(payload, runId, path) {
  const cursor = readResultCursor(runId);
  if (!cursor) return null;
  for (const key of ["time", "station_m", "row"]) {
    const values = key === "row" ? (cursor.path === path ? payload.row_indices : null) : payload.coordinates?.[key];
    if (!values || !Number.isFinite(cursor[key])) continue;
    let nearest = null;
    values.forEach((value, index) => {
      if (value !== null && Number.isFinite(value) && (nearest === null || Math.abs(value - cursor[key]) < Math.abs(values[nearest] - cursor[key]))) nearest = index;
    });
    if (nearest !== null) return nearest;
  }
  return null;
}

function selectResultSample(payload, index) {
  if (!Number.isInteger(index)) return;
  setResultCursor(state.selectedResultId, {
    time: payload.coordinates?.time?.[index],
    station_m: payload.coordinates?.station_m?.[index],
    row: payload.row_indices?.[index],
    path: state.selectedResultSourcePath,
  });
}

function renderResultPlotCanvas() {
  requestAnimationFrame(drawResultPlotCanvas);
}

function resultUnitGroups(payload) {
  const groups = new Map();
  for (const series of payload?.series || []) {
    const key = series.unit || `unknown:${series.signal}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(series);
  }
  return [...groups.values()];
}

function drawResultPlotCanvas() {
  const canvas = document.getElementById("result-plot-canvas");
  if (!canvas) return;
  const payload = state.resultPlotPayload;
  const groups = isLapMap() ? [payload?.series || []] : resultUnitGroups(payload);
  if (!groups.length) groups.push([]);
  const shell = canvas.parentElement;
  shell.classList.toggle("multiple-unit-plots", groups.length > 1);
  const legend = document.getElementById("result-selected-signals");
  if (legend) legend.innerHTML = "";
  const canvases = [canvas, ...shell.querySelectorAll(".result-unit-canvas")];
  while (canvases.length > groups.length) canvases.pop().remove();
  while (canvases.length < groups.length) {
    const extra = canvas.cloneNode(false);
    extra.removeAttribute("id");
    extra.className = "result-unit-canvas";
    shell.append(extra);
    canvases.push(extra);
  }
  groups.forEach((series, index) => {
    const baseline = state.resultBaselinePayload;
    drawResultPlotPanel(canvases[index], payload ? {...payload, series} : null,
      baseline ? {...baseline, series: baseline.series.filter(item => series.some(current => current.signal === item.signal))} : null);
  });
}

function drawResultPlotPanel(canvas, payload, baseline) {
  canvas.onclick = canvas.onpointermove = canvas.onpointerleave = canvas.onkeydown = null;
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(360, Math.floor(rect.width || 760));
  const height = Math.max(260, Math.floor(rect.height || 420));
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * dpr);
  canvas.height = Math.floor(height * dpr);
  const ctx = canvas.getContext("2d");
  const palette = canvasPalette();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = palette.surface;
  ctx.fillRect(0, 0, width, height);
  const title = document.getElementById("result-plot-title");
  const subtitle = document.getElementById("result-plot-subtitle");
  const legend = document.getElementById("result-selected-signals");
  if (title) title.textContent = payload?.ymd ? `Yaw moment diagram · ${formatNumber(payload.speed)} m/s` : isLapMap() ? "Lap map" : "Signals";
  if (subtitle) {
    const detail = state.resultSourceDetail || selectedResultSource();
    subtitle.textContent = detail ? `X: ${state.resultXAxis === "__index__" ? "row index" : state.resultXAxis}` : "";
  }
  if (state.resultPlotStatus === "loading") {
    drawCanvasText(ctx, "Loading result data", width / 2, height / 2, { align: "center", color: palette.muted, weight: 760 });
    return;
  }
  if (state.resultPlotStatus === "error") {
    drawCanvasText(ctx, state.resultPlotMessage || "Could not load result data", width / 2, height / 2, {
      align: "center",
      color: palette.red,
      weight: 760,
    });
    return;
  }
  if (!payload?.x?.length || !payload.series?.length) {
    drawCanvasText(ctx, "Select a result source and signals to plot", width / 2, height / 2, {
      align: "center",
      color: palette.muted,
      weight: 760,
    });
    return;
  }
  const plot = { x: 58, y: 28, width: width - 78, height: height - 76 };
  let xDomain = plotDomain(payload.x_extent || [...payload.x, ...(baseline?.x || [])], { padFraction: 0.02 });
  const yValues = [...payload.series, ...(baseline?.series || [])].flatMap((series) => series.values).filter((value) => value !== null && value !== undefined);
  let yDomain = plotDomain(payload.y_extent || yValues, { padFraction: 0.1 });
  if (isLapMap()) {
    const scale = Math.max((xDomain[1] - xDomain[0]) / plot.width, (yDomain[1] - yDomain[0]) / plot.height);
    const xc = (xDomain[0] + xDomain[1]) / 2, yc = (yDomain[0] + yDomain[1]) / 2;
    xDomain = [xc - scale * plot.width / 2, xc + scale * plot.width / 2];
    yDomain = [yc - scale * plot.height / 2, yc + scale * plot.height / 2];
  }
  const colorValues = payload.color?.values;
  const finiteColors = [...(colorValues || []), ...(baseline?.color?.values || [])].filter(value => value !== null && Number.isFinite(value));
  const colorDomain = finiteColors.length ? [Math.min(...finiteColors), Math.max(...finiteColors)] : null;
  drawPlotGrid(ctx, { plot, xDomain, yDomain });
  drawCanvasText(ctx, payload.series.map(series => series.signal).join(", ") + ` (${payload.series[0].unit || "unit unknown"})`,
    plot.x, 16, {size: 11, color: palette.muted});
  const toX = (value) => plot.x + ((value - xDomain[0]) / Math.max(1e-9, xDomain[1] - xDomain[0])) * plot.width;
  const toY = (value) => plot.y + plot.height - ((value - yDomain[0]) / Math.max(1e-9, yDomain[1] - yDomain[0])) * plot.height;
  const colors = [palette.blue, palette.green, palette.amber, palette.red, palette.tireFront, palette.tireRear, "#7c3aed", "#0f766e"];
  const seriesColor = signal => colors[Math.max(0, payload.series.findIndex(series => series.signal === signal)) % colors.length];
  for (const [data, isBaseline] of [[payload, false], [baseline, true]]) {
    if (!data) continue;
    const lineColors = data.color?.values;
    data.series.forEach((series, seriesIndex) => {
      ctx.save();
      if (isBaseline) ctx.setLineDash([6, 4]);
      ctx.strokeStyle = seriesColor(series.signal);
      ctx.lineWidth = isLapMap() ? 3 : seriesIndex === 0 ? 2.1 : 1.7;
      ctx.lineCap = "round";
      ctx.beginPath();
      let drawing = false;
      let distance = 0;
      series.values.forEach((value, index) => {
        const x = Number(data.x[index]);
        const y = Number(value);
        if (data.x[index] === null || value === null || value === undefined || !Number.isFinite(x) || !Number.isFinite(y)
            || (lineColors && (lineColors[index] === null || !Number.isFinite(lineColors[index])))) {
          drawing = false;
          distance = 0;
          return;
        }
        if (!drawing) {
          ctx.moveTo(toX(x), toY(y));
          drawing = true;
        } else {
          if (colorDomain && lineColors) {
            if (isBaseline) ctx.lineDashOffset = -distance;
            distance += Math.hypot(toX(x) - toX(data.x[index - 1]), toY(y) - toY(series.values[index - 1]));
            ctx.strokeStyle = resultSignalColor((lineColors[index - 1] + lineColors[index]) / 2, colorDomain);
            ctx.beginPath();
            ctx.moveTo(toX(data.x[index - 1]), toY(series.values[index - 1]));
            ctx.lineTo(toX(x), toY(y));
            ctx.stroke();
          } else ctx.lineTo(toX(x), toY(y));
        }
      });
      if (!colorDomain || !lineColors) ctx.stroke();
      ctx.restore();
    });
  }
  legend.innerHTML += payload.series.map((series, index) =>
    `<span class="result-series-key">${colorDomain ? "" : `<i style="background:${colors[index % colors.length]}"></i>`}${escapeHtml(series.signal)} (${escapeHtml(series.unit || "unit unknown")})</span>`
  ).join("");
  if (baseline) legend.innerHTML += baseline.series.map(series =>
    `<span class="result-series-key"><i style="background:${seriesColor(series.signal)}"></i>Baseline: ${escapeHtml(series.signal)} (${escapeHtml(series.unit || "unit unknown")})</span>`
  ).join("");
  if (isLapMap()) legend.innerHTML = baseline ? "Baseline: dashed" : "";
  if (colorDomain) legend.innerHTML += `<span class="result-color-key">${escapeHtml(payload.color?.signal || baseline?.color?.signal)}
    <span>${formatNumber(colorDomain[0])}</span><i style="background:linear-gradient(to right,${[0,.25,.5,.75,1].map(t => resultSignalColor(t,[0,1])).join(',')})"></i><span>${formatNumber(colorDomain[1])}</span></span>`;
  const points = payload.x.map((x, index) => ({index, x: toX(x), y: toY(payload.series[0].values[index])}))
    .filter(point => payload.x[point.index] !== null && payload.series[0].values[point.index] !== null && Number.isFinite(point.x + point.y));
  const nearestPoint = event => {
    const bounds = canvas.getBoundingClientRect();
    const x = (event.clientX - bounds.left) * width / bounds.width, y = (event.clientY - bounds.top) * height / bounds.height;
    return points.reduce((best, point) => !best || Math.hypot(point.x-x,point.y-y) < Math.hypot(best.x-x,best.y-y) ? point : best, null)?.index;
  };
  canvas.onpointermove = event => {
    state.resultHoverIndex = nearestPoint(event);
    renderResultPlotCanvas();
  };
  canvas.onclick = event => {
    selectResultSample(payload, nearestPoint(event));
    canvas.focus();
    renderResultPlotCanvas();
  };
  canvas.onpointerleave = () => { state.resultHoverIndex = null; renderResultPlotCanvas(); };
  canvas.onkeydown = event => {
    if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    const index = clamp((resultCursorIndex(payload, state.selectedResultId, state.selectedResultSourcePath) ?? state.resultHoverIndex ?? 0) + (event.key === "ArrowRight" ? 1 : -1), 0, payload.x.length - 1);
    selectResultSample(payload, index);
    state.resultHoverIndex = null;
    renderResultPlotCanvas();
  };
  if (isLapMap() && points.length) {
    const start = points[0];
    ctx.beginPath(); ctx.arc(start.x, start.y, 4, 0, Math.PI*2); ctx.fillStyle = palette.surface; ctx.fill();
    ctx.strokeStyle = palette.amber; ctx.lineWidth = 2; ctx.stroke();
    drawCanvasText(ctx, "Start", start.x + 9, start.y - 9, {color: palette.muted, size: 11});
  }
  const selectedIndex = resultCursorIndex(payload, state.selectedResultId, state.selectedResultSourcePath);
  const hovered = points.find(point => point.index === (state.resultHoverIndex ?? selectedIndex));
  if (hovered) {
    ctx.beginPath(); ctx.arc(hovered.x, hovered.y, 5, 0, Math.PI*2); ctx.fillStyle = palette.amber; ctx.fill();
    if (subtitle) subtitle.textContent = `${state.resultXAxis}: ${formatNumber(payload.x[hovered.index])} | `
      + payload.series.map(series => `${series.signal}: ${series.values[hovered.index] === null ? "—" : formatNumber(series.values[hovered.index])}`).join(" | ")
      + (colorValues ? ` | ${payload.color.signal}: ${colorValues[hovered.index] === null ? "missing" : formatNumber(colorValues[hovered.index])}` : "");
  }
  drawCanvasText(ctx, payload.x_label ? `${payload.x_label} (${payload.x_unit})` : state.resultXAxis === "__index__" ? "row index" : `${state.resultXAxis} (${payload.x_unit || "unit unknown"})`, plot.x + plot.width / 2, height - 18, {
    align: "center",
    size: 11,
    weight: 760,
    color: palette.muted,
  });
}

function renderSavedResultCatalog() {
  const grid = document.getElementById("saved-result-list");
  if (!grid) return;
  const results = savedResults();
  document.querySelector(".archive-workspace").classList.toggle("is-empty", !results.length);
  if (!results.length) {
    grid.innerHTML = `<div class="archive-empty-state">
      <h3>No saved runs yet</h3>
      <p>Completed simulation reports and data appear here.</p>
      <button class="ghost-button" type="button" data-browse-simulations>Browse simulations</button>
    </div>`;
    grid.querySelector("[data-browse-simulations]").addEventListener("click", () => setView("standard"));
    return;
  }
  grid.innerHTML = results.map(resultArchiveCard).join("");
  grid.querySelectorAll("[data-result-id]").forEach((card) => {
    card.addEventListener("click", () => {
      state.selectedResultId = card.dataset.resultId;
      state.activeStudyTab = "saved";
      renderStudies();
    });
  });
  grid.querySelectorAll("[data-delete-result]").forEach((button) => {
    button.addEventListener("click", async (event) => {
      event.stopPropagation();
      await deleteSavedResult(button.dataset.deleteResult);
    });
  });
}

function resultArchiveCard(result) {
  const workflow = result.workflow?.label || "Simulation";
  const runCount = Number(result.analysis?.run_count || result.run_count || 0);
  return `
    <article class="workflow-card study-card result-card ${result.id === state.selectedResultId ? "active" : ""}" data-result-id="${escapeHtml(result.id)}">
      <div class="card-head">
        <div class="card-title">${escapeHtml(result.label || workflow)}</div>
        <div class="archive-card-actions">
          <span class="mini-pill">${escapeHtml(workflow)}</span>
        </div>
      </div>
      <div class="card-meta">${escapeHtml(result.created_label || "")}</div>
      <div class="signal-row">
        <span class="mini-pill">${escapeHtml(workflowModelLabel(result) || "Model not recorded")}</span>
        ${runCount ? `<span class="mini-pill ok">${runCount} runs</span>` : ""}
        <span class="mini-pill">${escapeHtml(result.vehicle_name || activeVehicleName())}</span>
      </div>
    </article>
  `;
}

function renderSavedResultSummary() {
  const panel = document.getElementById("result-summary-panel");
  const result = selectedSavedResult();
  if (!panel) return;
  if (!result) {
    panel.innerHTML = `<div class="empty-state">Run a simulation, then return here to download the report, metrics, and per-run signal archive.</div>`;
    return;
  }
  const architecture = result.architecture || {};
  const runCount = Number(result.analysis?.run_count || result.run_count || 0);
  const deleting = state.deletingResultId === result.id;
  panel.innerHTML = `
    <div class="result-summary-grid">
      ${resultSummaryItem("Workflow", result.workflow?.label || "Simulation")}
      ${resultSummaryItem("Engine", workflowModelLabel(result) || "Not recorded")}
      ${Object.entries(result.action_wall_time_s || {}).map(([action, seconds]) =>
        resultSummaryItem(`${action} wall time`, `${Number(seconds).toFixed(2)} s`)).join("")}
      ${resultSummaryItem("Vehicle", result.vehicle_name || "Active vehicle")}
      ${resultSummaryItem("Architecture", `${architecture.front || "front"} / ${architecture.rear || "rear"}`)}
      ${runCount ? resultSummaryItem("Runs", String(runCount)) : ""}
      ${resultSummaryItem("Saved", result.created_label || "")}
      ${result.vehicle_snapshot ? resultSummaryLink("Vehicle YAML", result.vehicle_snapshot) : ""}
      ${result.config_snapshot ? resultSummaryLink("Run Config", result.config_snapshot) : ""}
    </div>
    <div class="result-summary-actions">
      <button class="ghost-button danger-button" type="button" data-delete-selected-result="${escapeHtml(result.id)}"${deleting ? ' disabled title="Archived run deletion in progress."' : ""}>${deleting ? "Deleting Archived Run" : "Delete Archived Run"}</button>
    </div>
  `;
  panel.querySelector("[data-delete-selected-result]")?.addEventListener("click", () => {
    deleteSavedResult(result.id);
  });
}

function resultSummaryItem(label, value) {
  return `
    <div class="result-summary-item">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
    </div>
  `;
}

function resultSummaryLink(label, path) {
  return `
    <a class="result-summary-item result-summary-link" href="/files/${encodeURIComponent(path)}" target="_blank" rel="noreferrer">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(path)}</strong>
    </a>
  `;
}

function renderSavedResultOutputs() {
  const title = document.getElementById("study-selected-title");
  const list = document.getElementById("study-output-list");
  const preview = document.getElementById("study-preview");
  const result = selectedSavedResult();
  if (!title || !list || !preview) return;
  title.textContent = result?.label ? result.label : "Results";
  if (!result?.files?.length) {
    preview.collapsePdf?.();
    list.innerHTML = `<div class="empty-state">No archived files yet.</div>`;
    preview.innerHTML = `<div class="empty-state">Run a simulation to create downloadable archive files.</div>`;
    return;
  }
  list.innerHTML = result.files.map(outputItem).join("");
  list.querySelectorAll("[data-file-path]").forEach((button) => {
    button.addEventListener("click", () => previewFile(button.dataset.filePath, button.dataset.fileKind, "study-preview"));
  });
  if (window.openReportViewer && !["signals", "lap"].includes(resultVisualization()?.kind)) {
    // Do not start a hidden legacy PDF viewer before entering the report canvas.
    if (state.view === "studies") window.openReportViewer(result);
    return;
  }
  const first = result.files.find((file) => file.exists && file.path === preview.dataset.filePath)
    || result.files.find((file) => file.exists && file.kind === "pdf")
    || result.files.find((file) => file.exists && isPreviewableFile(file.kind));
  if (first) previewFile(first.path, first.kind, "study-preview");
  else preview.innerHTML = `<div class="empty-state">Download the archive files from the list.</div>`;
}

function renderProcessingWorkflows() {
  const list = document.getElementById("processing-workflow-list");
  const summary = document.getElementById("processing-summary-panel");
  if (!list || !summary) return;
  const workflows = processingWorkflows();
  if (!workflows.length) {
    list.innerHTML = `<div class="empty-state">No processing workflows yet.</div>`;
  } else {
    list.innerHTML = workflows.map(processingWorkflowCard).join("");
    list.querySelectorAll("[data-processing-workflow]").forEach((card) => {
      card.addEventListener("click", () => {
        state.selectedProcessingWorkflowId = card.dataset.processingWorkflow;
        renderProcessingWorkflows();
        renderProcessingForm();
      });
    });
  }
  const selected = selectedProcessingWorkflow();
  if (!selected) {
    summary.innerHTML = `
      <div class="result-summary-grid">
        ${resultSummaryItem("Vehicle Config", activeVehicleKey() || "Unsaved")}
        ${resultSummaryItem("Workspace", activeVehicleWorkspace().workspace?.path || "No workspace")}
        ${resultSummaryItem("Processing", "0 workflows")}
      </div>
    `;
    return;
  }
  summary.innerHTML = `
    <div class="result-summary-grid">
      ${resultSummaryItem("Workflow", selected.label)}
      ${resultSummaryItem("Source", selected.source_path || "No source")}
      ${resultSummaryItem("Signals", selected.signals?.length ? selected.signals.join(", ") : "All numeric")}
      ${resultSummaryItem("Output", selected.output_name || "Not set")}
      ${resultSummaryItem("Created", selected.created_label || "")}
      ${resultSummaryItem("Vehicle Config", selected.vehicle_key || activeVehicleKey())}
    </div>
  `;
}

function processingWorkflowCard(workflow) {
  const active = workflow.id === state.selectedProcessingWorkflowId;
  const signalCount = workflow.signals?.length || 0;
  return `
    <article class="workflow-card result-source-card ${active ? "active" : ""}" data-processing-workflow="${escapeHtml(workflow.id)}">
      <div class="card-head">
        <div class="card-title">${escapeHtml(workflow.label)}</div>
        <span class="mini-pill">Processing</span>
      </div>
      <div class="card-meta">${escapeHtml(workflow.source_path || "No source selected")}</div>
      <div class="signal-row">
        <span class="mini-pill ${workflow.source?.exists ? "ok" : "missing"}">${workflow.source?.exists ? "Source" : "Missing"}</span>
        <span class="mini-pill">${signalCount ? `${signalCount} signals` : "All numeric"}</span>
      </div>
    </article>
  `;
}

function renderProcessingForm() {
  const sourcePicker = document.getElementById("processing-source-picker");
  const addButton = document.getElementById("add-processing-btn");
  const removeButton = document.getElementById("remove-processing-btn");
  const status = document.getElementById("processing-status");
  if (!sourcePicker || !addButton || !removeButton || !status) return;
  const sources = resultSources();
  sourcePicker.innerHTML = sources.length
    ? sources.map((source) => `<option value="${escapeHtml(source.path)}">${escapeHtml(source.label || source.path)}</option>`).join("")
    : `<option value="">No result CSV sources</option>`;
  addButton.disabled = !activeVehicleConfigReady() || !sources.length;
  addButton.title = !activeVehicleConfigReady()
    ? "Save this vehicle config before adding processing"
    : !sources.length
    ? "Save result CSVs before adding processing"
    : "";
  removeButton.disabled = !selectedProcessingWorkflow();
  removeButton.title = removeButton.disabled ? "No processing workflow is selected." : "";
  status.textContent = state.processingStatusMessage || `${processingWorkflows().length} workflow${processingWorkflows().length === 1 ? "" : "s"} for ${activeVehicleKey() || "this vehicle"}.`;
}

async function addProcessingWorkflow() {
  const sourcePath = document.getElementById("processing-source-picker")?.value || "";
  const name = document.getElementById("processing-name")?.value.trim() || "Processing workflow";
  const signals = (document.getElementById("processing-signals")?.value || "")
    .split(",")
    .map((signal) => signal.trim())
    .filter(Boolean);
  const outputName = document.getElementById("processing-output-name")?.value.trim() || "";
  const notes = document.getElementById("processing-notes")?.value.trim() || "";
  if (!activeVehicleConfigReady()) {
    state.processingStatusMessage = "Save this vehicle config before adding processing.";
    renderProcessingForm();
    return;
  }
  if (!sourcePath) {
    state.processingStatusMessage = "Select a result CSV before adding processing.";
    renderProcessingForm();
    return;
  }
  try {
    const payload = await api("/api/processing/workflows", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        vehicle_key: activeVehicleKey(),
        label: name,
        source_path: sourcePath,
        signals,
        output_name: outputName,
        notes,
      }),
    });
    state.processingPayload = { workflows: payload.workflows || [] };
    state.selectedProcessingWorkflowId = payload.saved?.id || state.selectedProcessingWorkflowId;
    state.processingStatusMessage = "Added processing workflow.";
    state.status = await api("/api/status");
    ["processing-name", "processing-signals", "processing-output-name", "processing-notes"].forEach((id) => {
      const input = document.getElementById(id);
      if (input) input.value = "";
    });
  } catch (error) {
    state.processingStatusMessage = error.message;
  }
  renderStudies();
}

async function removeSelectedProcessingWorkflow() {
  const selected = selectedProcessingWorkflow();
  if (!selected) return;
  const confirmed = window.confirm(`Remove processing workflow "${selected.label}"?`);
  if (!confirmed) return;
  try {
    const payload = await api("/api/processing/workflows/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ vehicle_key: activeVehicleKey(), workflow_id: selected.id }),
    });
    state.processingPayload = { workflows: payload.workflows || [] };
    state.selectedProcessingWorkflowId = state.processingPayload.workflows[0]?.id || null;
    state.processingStatusMessage = "Removed processing workflow.";
    state.status = await api("/api/status");
  } catch (error) {
    state.processingStatusMessage = error.message;
  }
  renderStudies();
}

function syncStudyTabs() {
  document.querySelectorAll(".study-tab").forEach((item) => {
    item.classList.toggle("active", item.dataset.studyTab === state.activeStudyTab);
  });
  document.querySelectorAll(".study-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `study-${state.activeStudyTab}-panel`);
  });
}

function renderStudyCatalog() {
  const grid = document.getElementById("study-catalog-grid");
  if (!grid) return;
  const workflows = studyWorkflows();
  if (!workflows.length) {
    grid.innerHTML = `<div class="empty-state">No studies are registered.</div>`;
    return;
  }
  grid.innerHTML = STUDY_GROUPS
    .map((group) => {
      const groupWorkflows = workflows.filter((workflow) => workflow.group === group.id);
      if (!groupWorkflows.length) return "";
      return `
        <section class="study-group study-group-${escapeHtml(group.accent)}">
          <div class="study-group-title">
            <span>${escapeHtml(group.label)}</span>
            <small>${groupWorkflows.length}</small>
          </div>
          <div class="workflow-grid">
            ${groupWorkflows.map(studyWorkflowCard).join("")}
          </div>
        </section>
      `;
    })
    .join("");
  grid.querySelectorAll("[data-study-workflow]").forEach((card) => {
    card.addEventListener("click", async () => {
      await selectStudyWorkflow(card.dataset.studyWorkflow);
    });
  });
}

function studyWorkflowCard(workflow) {
  const group = studyGroupMeta(workflow.group);
  const canRun = workflowAvailable(workflow);
  return `
    <article class="workflow-card study-card ${workflow.id === state.selectedStudyWorkflowId ? "active" : ""} ${canRun ? "" : "disabled"}" data-study-workflow="${workflow.id}">
      <div class="card-head">
        <div class="card-title">${escapeHtml(workflow.label)}</div>
        <span class="mini-pill">${escapeHtml(group.label)}</span>
      </div>
      <div class="card-meta">${escapeHtml(studyDescription(workflow))}</div>
      <div class="signal-row">
        <span class="mini-pill ${workflow.config?.exists ? "ok" : "missing"}">Config</span>
        ${canRun ? "" : `<span class="mini-pill missing">Unavailable</span>`}
      </div>
    </article>
  `;
}

async function selectStudyWorkflow(workflowId) {
  if (!workflowId || workflowId === state.selectedStudyWorkflowId) return;
  state.selectedStudyWorkflowId = workflowId;
  state.activeStudyTab = "setup";
  state.studyConfigPayload = null;
  state.studyConfigLibrary = null;
  state.selectedStudyConfigSource = "";
  const saveName = document.getElementById("save-study-config-name");
  if (saveName) saveName.value = "";
  renderStudies();
  await refreshSelectedStudyConfig();
  renderStudies();
}

function renderStudyDiagnostic(workflow = selectedStudyWorkflow()) {
  const target = document.getElementById("study-diagnostic");
  if (!target) return;
  target.innerHTML = studyDiagnosticHtml(workflow, currentStudyConfigData());
}

function renderStudySetup(workflow) {
  const guide = studyWorkflowGuide(workflow);
  const title = document.getElementById("study-setup-title");
  const copy = document.getElementById("study-setup-copy");
  if (title) title.textContent = guide.title;
  if (copy) copy.textContent = guide.copy;
  renderStudyConfigLibrary();
  renderStudyConfigForm();
}

function renderStudyConfigLibrary() {
  const picker = document.getElementById("study-config-picker");
  const sources = state.studyConfigLibrary?.sources || [];
  if (picker) {
    if (!sources.some((source) => source.id === state.selectedStudyConfigSource)) {
      state.selectedStudyConfigSource = sources[0]?.id || "";
    }
    picker.innerHTML = sources.length
      ? sources.map((source) => `
        <option value="${escapeHtml(source.id)}"${source.id === state.selectedStudyConfigSource ? " selected" : ""}>
          ${escapeHtml(source.type === "default" ? "Default" : `Saved: ${source.label}`)}
        </option>
      `).join("")
      : `<option value="">No study configs</option>`;
  }
  const selected = sources.find((source) => source.id === state.selectedStudyConfigSource);
  const deleteButton = document.getElementById("delete-study-config-btn");
  if (deleteButton) {
    const canDelete = selected?.type === "saved";
    deleteButton.hidden = !canDelete;
    deleteButton.disabled = !canDelete;
    deleteButton.title = canDelete ? "" : "Only saved presets can be deleted.";
  }
  const workflow = selectedStudyWorkflow();
  const saveName = document.getElementById("save-study-config-name");
  if (saveName && !saveName.value && workflow) saveName.value = `${workflow.label} study`;
  updateStudyConfigStatus();
}

function renderStudyConfigForm() {
  const form = document.getElementById("study-config-form");
  if (!form) return;
  if (!state.studyConfigPayload) {
    form.innerHTML = `<div class="empty-state">Select a study to configure its inputs.</div>`;
    return;
  }
  const fields = state.studyConfigPayload.fields || [];
  form.innerHTML = fields.length
    ? fieldGroupSections(fields, "study-config")
    : `<div class="empty-state">This study has no editable fields yet. Its YAML can still be wired into the backend.</div>`;
  form.oninput = () => {
    markStudyConfigDirty();
    updateReportPageCounts(form);
    renderStudyDiagnostic(selectedStudyWorkflow());
  };
  form.onchange = () => {
    markStudyConfigDirty();
    updateReportPageCounts(form);
    renderStudyDiagnostic(selectedStudyWorkflow());
  };
  form.onclick = handleArrayEditorClick;
}

function markStudyConfigDirty() {
  state.dirtyStudyConfig = true;
  updateStudyConfigStatus();
}

function updateStudyConfigStatus() {
  const status = document.getElementById("study-config-status");
  if (!status) return;
  const workflow = selectedStudyWorkflow();
  if (!workflow) {
    status.textContent = "No study selected.";
    return;
  }
  if (!state.studyConfigPayload) {
    status.textContent = "Loading study configuration.";
    return;
  }
  status.textContent = state.dirtyStudyConfig
    ? "Study config has unapplied edits."
    : `Editing ${state.studyConfigPayload.label || workflow.label} config.`;
}

function renderStudyOutputs(workflow) {
  const title = document.getElementById("study-selected-title");
  const list = document.getElementById("study-output-list");
  const preview = document.getElementById("study-preview");
  if (!list || !preview) return;
  if (title) title.textContent = workflow?.label ? `${workflow.label} Outputs` : "Study Outputs";
  if (!workflow?.outputs.length) {
    list.innerHTML = `<div class="empty-state">This study does not register static outputs yet.</div>`;
    preview.innerHTML = `<div class="empty-state">Run logs will still show execution details.</div>`;
    return;
  }
  list.innerHTML = workflow.outputs.map(outputItem).join("");
  list.querySelectorAll("[data-file-path]").forEach((button) => {
    button.addEventListener("click", () => previewFile(button.dataset.filePath, button.dataset.fileKind, "study-preview"));
  });
  const first = workflow.outputs.find((output) => output.exists);
  if (first) previewFile(first.path, first.kind, "study-preview");
  else preview.innerHTML = `<div class="empty-state">No output file yet.</div>`;
}

function renderStudyJobs() {
  const jobs = state.status?.jobs || [];
  const list = document.getElementById("study-job-list");
  const runButton = document.getElementById("run-study-btn");
  const workflow = selectedStudyWorkflow();
  if (runButton) {
    const canRun = workflowAvailable(workflow);
    runButton.disabled = !canRun;
    const runVerb = workflow?.actions.length > 1 ? "Build + Run" : "Run";
    runButton.textContent = canRun
      ? `${state.dirtyStudyConfig ? "Apply + " : ""}${runVerb} ${workflow.label}`
      : "Study locked";
    runButton.title = canRun ? "" : workflowUnavailableMessage(workflow);
  }
  if (!list) return;
  if (!jobs.length) {
    list.innerHTML = `<div class="empty-state">No jobs yet.</div>`;
    const log = document.getElementById("study-job-log");
    if (log) log.textContent = "";
    return;
  }
  if (!jobs.some(job => job.id === state.selectedJobId)) state.selectedJobId = jobs[0].id;
  list.innerHTML = jobs.map(jobItem).join("");
  list.querySelectorAll("[data-job]").forEach((item) => {
    item.addEventListener("click", async () => {
      state.selectedJobId = item.dataset.job;
      await loadJobLog("study-job-log");
      renderStudyJobs();
    });
  });
  loadJobLog("study-job-log");
}

function renderSimSetup() {
  renderSimConfigForm();
  updateSimConfigStatus();
}

function renderSimConfigForm() {
  const form = document.getElementById("sim-config-form");
  if (!form) return;
  const instance = `${state.selectedSimulationId || ""}:${state.simConfigPayload?.id || ""}`;
  if (state.dirtySimConfig && form.dataset.instance === instance) return;
  form.dataset.instance = instance;
  form.classList.toggle("maneuver-form", ["maneuver", "mbd-maneuver"].includes(selectedWorkflow()?.id));
  if (!state.simConfigPayload) {
    form.innerHTML = `<div class="empty-state">Select a workflow to configure its simulation inputs.</div>`;
    return;
  }
  const busy = (state.status?.jobs || []).some(job => ["queued", "running"].includes(job.status));
  const fields = (state.simConfigPayload.fields || []).filter(field => {
    if (["maneuver", "mbd-maneuver"].includes(selectedWorkflow()?.id) && field.path?.[0] === "model_dof") return false;
    if (selectedWorkflow()?.id === "lap-qss") return false;
    if (["racing-line", "lap-transient"].includes(selectedWorkflow()?.id) && field.path?.join(".") === "track.boundary_csv") return false;
    return !(selectedSimulation()?.ggv_source_id && (field.group === "Envelope" || field.path?.[0] === "model_dof"));
  });
  form.classList.add("analysis-setup");
  const setupContext=globalThis.BobSimStudies?.setupContext()||[];
  form.innerHTML = `${setupContext.length?BobSimForms.context(setupContext):''}${BobSimForms.analysis(fields, {
    disabled: busy,
    renderField: field => fieldControl({...field, coordinate: false, docsUrl: configGroupDocsUrl(field.group)}),
  })}<details class="analysis-reference"><summary>Documentation</summary>${docsLink(workflowDocsUrl(selectedWorkflow()?.id), "Setup reference ↗")}</details>`;
  if (selectedWorkflow()?.id === "lap-qss") {
    const simulation = selectedSimulation();
    form.innerHTML = `${docsLink(workflowDocsUrl(selectedWorkflow()?.id), "Setup reference ↗")}<div class="simulation-inputs-summary">${[["GGV", "ggv", simulation?.ggv_source_id, simulation?.ggv_input], ["Racing line", "racing-line", simulation?.racing_line_source_id, simulation?.racing_line_input]].map(([label, kind, source, input]) => `<section><h3>${label} <small>${escapeHtml(input?.status || "Unavailable")}</small></h3>${source ? `<button type="button" class="ghost-button" data-input-source="${escapeHtml(source)}">${escapeHtml(input?.name || label)}</button><button type="button" class="ghost-button" data-unlink-input="${kind}" aria-label="Unlink ${label}">×</button>` : ""}<button type="button" class="ghost-button" data-connect-input="${kind}">${source ? "Change connection" : "Connect"}</button><p class="muted">${escapeHtml(source ? input?.message || "Linked result unavailable." : `Connect a ${label} simulation or create one.`)}</p>${kind === "ggv" && input?.status === "Ready" ? `<p class="muted">${input.model_dof} DOF · ${formatPlotTick(input.power_limit_w / 1000)} kW. Vehicle, tires and power limit come from the GGV.</p>` : ""}</section>`).join("")}</div>`;
    form.querySelectorAll("[data-input-source]").forEach(button => {
      button.onclick = () => workspaceAction(() => openSimulation(button.dataset.inputSource));
    });
    form.querySelectorAll("[data-connect-input]").forEach(button => {
      button.disabled = busy;
      button.onclick = () => workspaceAction(() => showSimulationInputPicker(simulation.id, button.dataset.connectInput));
    });
    form.querySelectorAll("[data-unlink-input]").forEach(button => {
      button.disabled = busy;
      button.onclick = () => workspaceAction(async () => {
        await simulationRequest(button.dataset.unlinkInput === "ggv" ? "set-ggv" : "set-racing-line", {id: simulation.id, source_id: null});
        await openSimulation(simulation.id);
      });
    });
  }
  if (["racing-line", "lap-transient"].includes(selectedWorkflow()?.id)) renderTrackImport(form, busy);
  if (busy) form.querySelectorAll("button, input, select, textarea").forEach(control => {
    control.title = "Simulation settings are locked while a run is active.";
  });
  form.oninput = () => { markSimConfigDirty(); updateReportPageCounts(form); updateManeuverPreview(form); };
  form.onchange = () => { markSimConfigDirty(); updateReportPageCounts(form); updateManeuverPreview(form); };
  if (["maneuver", "mbd-maneuver"].includes(selectedWorkflow()?.id)) renderManeuverSetup(form, busy);
  form.onclick = handleArrayEditorClick;
}

function maneuverSteering(time, data) {
  const elapsed = Math.max(0, time - data.start_time_s);
  return data.amplitude_deg * (data.maneuver === "sine"
    ? Math.sin(2 * Math.PI * data.frequency_hz * elapsed)
    : Math.min(1, elapsed / (data.maneuver === "ramp" ? data.ramp_duration_s : data.rise_time_s)));
}

function updateManeuverPreview(form) {
  const preview = form.querySelector(".maneuver-preview");
  if (!preview) return;
  const data = {...state.simConfigPayload.data};
  form.querySelectorAll("[data-config-path]").forEach(input => {
    const key = JSON.parse(input.dataset.configPath)[0];
    data[key] = key === "maneuver" ? input.value : Number(input.value);
  });
  const controls = {ramp_duration_s: "ramp", rise_time_s: "step", frequency_hz: "sine"};
  form.querySelectorAll("[data-config-path]").forEach(input => {
    const kind = controls[JSON.parse(input.dataset.configPath)[0]];
    if (kind) input.closest(".form-field").hidden = data.maneuver !== kind;
  });
  if (!(data.stop_time_s > 0) || !Number.isFinite(data.amplitude_deg)) { preview.innerHTML = ""; return; }
  const amplitude = Math.max(Math.abs(data.amplitude_deg), 1), end = data.stop_time_s;
  const count = Math.max(600, Math.min(6000, Math.ceil(end * (data.frequency_hz || 1) * 40)));
  const points = Array.from({length:count+1}, (_,i) => {const t = end*i/count;
    return `${60+680*t/end},${140-90*maneuverSteering(t,data)/amplitude}`;}).join(" ");
  const unit = selectedWorkflow().id === "mbd-maneuver" ? "Handwheel angle (deg)" : "Roadwheel angle (deg)";
  preview.innerHTML = `<svg viewBox="0 0 800 285" role="img" aria-label="${unit} over time">
    <text x="60" y="25">${unit}</text><path d="M60 45V240H740M60 140H740" class="maneuver-axis"/>
    <text x="48" y="55" text-anchor="end">${amplitude.toFixed(1)}</text><text x="48" y="145" text-anchor="end">0</text><text x="48" y="235" text-anchor="end">${(-amplitude).toFixed(1)}</text>
    <polyline points="${points}"/><text x="60" y="260">0</text><text x="740" y="260" text-anchor="end">${end.toFixed(2)}</text><text x="400" y="278" text-anchor="middle">Time (s)</text></svg>`;
}

function renderManeuverSetup(form, busy) {
  const section = document.createElement("section");
  section.className = "maneuver-setup";
  section.innerHTML = '<div class="maneuver-preview"></div>';
  form.prepend(section);
  form.querySelectorAll('select[data-config-path] option').forEach(option => {
    if (["ramp","step","sine"].includes(option.value)) option.textContent = {ramp:"Ramp and hold",step:"Step",sine:"Sine"}[option.value];
  });
  updateManeuverPreview(form);
}

function trackPreviewSvg(payload) {
  const points = [...payload.left, ...payload.right];
  const xs = points.map(p => p[0]), ys = points.map(p => -p[1]);
  const x = Math.min(...xs), y = Math.min(...ys);
  const width = Math.max(...xs) - x, height = Math.max(...ys) - y;
  const pad = Math.max(width, height) * .06 || 1;
  const boundary = points => [...points, points[0]].map(([x, y]) => `${x},${-y}`).join(" ");
  return `<svg class="track-preview" viewBox="${x-pad} ${y-pad} ${width+2*pad} ${height+2*pad}" role="img" aria-label="Track boundaries">
    <polyline points="${boundary(payload.left)}"/><polyline points="${boundary(payload.right)}"/>
    </svg>`;
}

function renderTrackImport(form, busy) {
  const workflowId = selectedWorkflow().id;
  const path = state.simConfigPayload.data.track.boundary_csv;
  const section = document.createElement("section");
  section.className = "track-import";
  section.innerHTML = `<div class="track-import-bar"><button type="button" class="ghost-button"${busy ? " disabled" : ""}>Import track</button><input type="file" accept=".csv" aria-label="Import track CSV" hidden><span class="track-name">${escapeHtml(path.split("/").pop())}</span></div><div class="track-preview-area"></div><p class="track-status" role="status"></p>`;
  form.prepend(section);
  section.querySelector("button").onclick = () => section.querySelector("input").click();
  const modePath = workflowId === "racing-line" ? '["mode"]' : '["racing_line","mode"]';
  form.querySelectorAll(`select[data-config-path='${modePath}'] option`).forEach(option => {
    option.textContent = {minimum_curvature: "Minimum curvature", centerline: "Centerline"}[option.value] || option.value;
  });
  const preview = payload => {
    if (!section.isConnected) return;
    section.querySelector(".track-preview-area").innerHTML = trackPreviewSvg(payload);
    const clearance = form.querySelector(`[data-config-path='["track","safety_margin_m"]']`);
    const updateStatus = () => {
      const required = payload.vehicle_width_m + 2 * Number(clearance?.value || 0);
      section.querySelector(".track-status").textContent = payload.minimum_gate_width_m <= required
        ? `Track too narrow: ${payload.minimum_gate_width_m.toFixed(3)} m available, ${required.toFixed(3)} m required including edge clearance.`
        : `Vehicle width: ${payload.vehicle_width_m.toFixed(3)} m (from Setup)`;
    };
    if (clearance) clearance.oninput = updateStatus;
    updateStatus();
  };
  api("/api/tracks/preview", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({path})})
    .then(preview).catch(error => { section.querySelector(".track-status").textContent = error.message; });
  section.querySelector("input").oninput = event => event.stopPropagation();
  section.querySelector("input").onchange = async event => {
    event.stopPropagation();
    const file = event.target.files[0];
    if (!file) return;
    workspaceAction(async () => {
      await saveSimulationEdits();
      const payload = await api("/api/tracks/import", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({name:file.name,text:await file.text()})});
      state.simConfigPayload = await api(`/api/configs/${workflowId}`, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({values:{'["track","boundary_csv"]':payload.path}})});
      await simulationRequest("save", {id: state.selectedSimulationId});
      acceptCleanSimConfigPayload();
      renderSimSetup();
    });
  };
}

function markSimConfigDirty() {
  state.dirtySimConfig = true;
  updateSimConfigStatus();
  renderSimulationModal();
  renderJobs();
}

function updateSimConfigStatus() {
  const status = document.getElementById("sim-config-status");
  if (!status) return;
  const workflow = selectedWorkflow();
  if (!workflow) {
    status.textContent = "No simulation workflow selected.";
    return;
  }
  if (!state.simConfigPayload) {
    status.textContent = "Loading run configuration.";
    return;
  }
  status.textContent = state.dirtySimConfig ? "Unsaved changes · saved when leaving setup" : "Saved";
  document.getElementById("apply-sim-config-btn").hidden = !state.dirtySimConfig;
}

function renderOutputs(workflow) {
  const title = document.getElementById("selected-title");
  const list = document.getElementById("output-list");
  const preview = document.getElementById("preview");
  if (!title || !list || !preview) return;
  title.textContent = workflow?.label || "Outputs";
  if (!workflow?.outputs.length) {
    list.innerHTML = `<div class="empty-state">No registered outputs.</div>`;
    preview.innerHTML = `<div class="empty-state"></div>`;
    return;
  }
  list.innerHTML = workflow.outputs.map(outputItem).join("");
  list.querySelectorAll("[data-file-path]").forEach((button) => {
    button.addEventListener("click", () => previewFile(button.dataset.filePath, button.dataset.fileKind));
  });
  const first = workflow.outputs.find((output) => output.exists);
  if (first) previewFile(first.path, first.kind);
  else preview.innerHTML = `<div class="empty-state">No output file yet.</div>`;
}

function fileDownloadUrl(path) {
  return `/files/${encodeURIComponent(path)}`;
}

function isPreviewableFile(kind) {
  return ["pdf", "csv", "text", "json"].includes(String(kind || "").toLowerCase());
}

function pdfPreviewHtml(path) {
  const url = fileDownloadUrl(path);
  return `
    <div class="pdf-preview-shell" role="region" aria-label="PDF report">
      <div class="pdf-preview-actions">
        <button class="file-button" type="button" data-expand-pdf aria-expanded="false">Expand report</button>
        <a class="file-button" href="${url}" target="_blank" rel="noreferrer">Open PDF</a>
        <a class="file-button" href="${url}" download>Download</a>
      </div>
      <iframe class="pdf-preview-frame" title="Simulation report" src="${url}#view=FitH&navpanes=0"></iframe>
    </div>
  `;
}

function wirePdfPreview(preview) {
  const shell = preview.querySelector(".pdf-preview-shell");
  const button = shell.querySelector("[data-expand-pdf]");
  let disabled = [];
  const collapse = () => {
    shell.classList.remove("is-expanded");
    shell.setAttribute("role", "region");
    shell.removeAttribute("aria-modal");
    button.setAttribute("aria-expanded", "false");
    button.textContent = "Expand report";
    disabled.forEach((element) => { element.inert = false; });
    disabled = [];
    document.removeEventListener("keydown", onKey);
  };
  const onKey = (event) => {
    if (event.key === "Escape") { collapse(); button.focus(); }
  };
  preview.collapsePdf = collapse;
  button.addEventListener("click", () => {
    if (shell.classList.contains("is-expanded")) { collapse(); return; }
    shell.classList.add("is-expanded");
    shell.setAttribute("role", "dialog");
    shell.setAttribute("aria-modal", "true");
    button.setAttribute("aria-expanded", "true");
    button.textContent = "Close expanded view";
    // Keep the iframe in place so expanding does not reset its page or zoom.
    for (let node = shell; node.parentElement; node = node.parentElement) {
      for (const sibling of node.parentElement.children) {
        if (sibling !== node && !sibling.inert) { sibling.inert = true; disabled.push(sibling); }
      }
    }
    document.addEventListener("keydown", onKey);
    button.focus();
  });
}

function outputItem(output) {
  const meta = output.exists ? `${escapeHtml(output.modified_label)} | ${fmtBytes(output.size)}` : "missing";
  const previewButton = output.exists && isPreviewableFile(output.kind)
    ? `<button class="file-button" type="button" data-file-path="${escapeHtml(output.path)}" data-file-kind="${escapeHtml(output.kind)}">Preview</button>`
    : `<button class="file-button" type="button" disabled title="No preview file is available.">Preview</button>`;
  const downloadButton = output.exists
    ? `<a class="file-button" href="${fileDownloadUrl(output.path)}" download>Download</a>`
    : `<button class="file-button" type="button" disabled title="No output file is available.">Download</button>`;
  return `
    <div class="output-item">
      <div>
        <div class="output-name">${escapeHtml(output.label)}</div>
        <div class="output-meta">${meta}</div>
      </div>
      <div class="output-actions">${previewButton}${output.exists && output.kind === "pdf"
        ? `<a class="file-button" href="${fileDownloadUrl(output.path)}" target="_blank" rel="noreferrer">Open PDF</a>` : ""}${downloadButton}</div>
    </div>
  `;
}

async function previewFile(path, kind, targetId = "preview") {
  const preview = document.getElementById(targetId);
  if (!preview) return;
  if (kind === "pdf" && preview.dataset.filePath === path && preview.querySelector(".pdf-preview-frame")) return;
  preview.collapsePdf?.();
  preview.dataset.filePath = path;
  if (kind === "pdf") {
    if (targetId === "study-preview") {
      preview.innerHTML = `<iframe class="pdf-preview-frame" title="Simulation report" src="${fileDownloadUrl(path)}#view=FitH&navpanes=0"></iframe>`;
    } else {
      preview.innerHTML = pdfPreviewHtml(path);
      wirePdfPreview(preview);
    }
    return;
  }
  if (kind === "csv") {
    const data = await api(`/api/csv?path=${encodeURIComponent(path)}`);
    preview.innerHTML = csvTable(data);
    return;
  }
  if (kind === "text" || kind === "json") {
    const finish = window.BobSimActivity?.begin("Loading file…") || (() => {});
    try {
      const response = await fetch(`/files/${encodeURIComponent(path)}`);
      if (!response.ok) throw new Error(response.statusText);
      const text = await response.text();
      preview.innerHTML = `<pre class="log-view">${escapeHtml(text)}</pre>`;
    } finally { finish(); }
    return;
  }
  if (kind === "zip") {
    preview.innerHTML = `<div class="empty-state"><a class="file-button" href="${fileDownloadUrl(path)}" download>Download Signal Archive</a></div>`;
    return;
  }
  preview.innerHTML = `<iframe src="/files/${encodeURIComponent(path)}"></iframe>`;
}

function csvTable(data) {
  if (!data.headers.length) return `<div class="empty-state">No rows.</div>`;
  const head = data.headers.map((header) => `<th>${escapeHtml(header)}</th>`).join("");
  const body = data.rows.map((row) => {
    const cells = data.headers.map((header) => `<td>${escapeHtml(row[header] ?? "")}</td>`).join("");
    return `<tr>${cells}</tr>`;
  }).join("");
  return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

function renderJobs() {
  const runButton = document.getElementById("run-workflow-btn");
  const workflow = selectedWorkflow();
  const busy = (state.status?.jobs || []).find(job => ["queued", "running"].includes(job.status));
  const canRun = !busy && Boolean(state.selectedSimulationId) && canRunStandardWorkflow(workflow);
  runButton.disabled = !canRun;
  const runVerb = "Run";
  runButton.textContent = busy?.simulation?.id === state.selectedSimulationId ? "Running" : runVerb;
  runButton.title = busy ? "A simulation is running." : !state.selectedSimulationId ? "No simulation is selected." : canRun ? "" : standardWorkflowLockedMessage(workflow);
  const readiness = document.getElementById("sim-readiness");
  readiness.hidden = workflow?.id === "lap-qss" && !busy;
  readiness.textContent = busy ? `${busy.label}. Settings are locked while it runs.` : canRun ? "" : standardWorkflowLockedMessage(workflow);
  renderRunLog();
}

function renderRunLog() {
  const jobs = state.status?.jobs || [];
  const menu = document.getElementById("run-log-menu");
  const status = document.getElementById("run-status");
  const busy = jobs.find(job => ["queued", "running"].includes(job.status));
  status.textContent = busy ? `${busy.label} · ${busy.status}` : "";
  status.classList.toggle("running", Boolean(busy));
  if (!menu.open || state.view === "setup") return;
  const list = document.getElementById("job-list");
  const cancel = document.getElementById("cancel-run");
  const selected = jobs.find(job => job.id === state.selectedJobId) || busy || jobs[0];
  cancel.hidden = !selected || !["queued", "running"].includes(selected.status);
  cancel.disabled = Boolean(selected?.cancel_requested) || selected?.cancellable === false;
  cancel.title = selected?.cancel_requested ? "Cancellation requested" : selected?.cancellable === false
    ? "This run is saving its results" : `Cancel ${selected?.label || "selected run"}`;
  cancel.setAttribute("aria-label", cancel.title);
  cancel.onclick = async () => {
    cancel.disabled = true;
    try {
      await api(`/api/jobs/${selected.id}/cancel`, {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
      state.status = await api("/api/status");
      renderRunLog();
    } catch (error) {
      cancel.disabled = false;
      document.getElementById("job-log").textContent = error.message;
    }
  };
  if (!jobs.length) {
    list.innerHTML = `<div class="empty-state">No jobs yet.</div>`;
    document.getElementById("job-log").textContent = "";
    return;
  }
  if (!jobs.some(job => job.id === state.selectedJobId)) state.selectedJobId = busy?.id || jobs[0].id;
  list.innerHTML = jobs.map(jobItem).join("");
  list.querySelectorAll("[data-job]").forEach((item) => {
    item.addEventListener("click", event => {
      event.stopPropagation();
      state.selectedJobId = item.dataset.job;
      document.getElementById("job-log").textContent = "";
      renderRunLog();
    });
  });
  loadJobLog();
}

function jobItem(job) {
  return `
    <button type="button" class="job-item ${job.id === state.selectedJobId ? "active" : ""}" data-job="${escapeHtml(job.id)}" aria-pressed="${job.id === state.selectedJobId}">
      <div class="job-line">
        <strong>${escapeHtml(job.label)}</strong>
        <span class="job-status ${escapeHtml(job.status)}">${job.cancel_requested && job.status === "running" ? "cancelling" : escapeHtml(job.status)}</span>
      </div>
      <div class="output-meta">${escapeHtml(job.simulation?.name || job.argv.join(" → "))}</div>
    </button>
  `;
}

async function loadJobLog(targetId = "job-log") {
  const id = state.selectedJobId;
  if (!id) return;
  const log = document.getElementById(targetId);
  if (!log) return;
  try {
    const job = await api(`/api/jobs/${id}`);
    if (id !== state.selectedJobId) return;
    const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 24;
    log.textContent = job.log || "";
    if (atEnd) log.scrollTop = log.scrollHeight;
  } catch (error) {
    if (id === state.selectedJobId) log.textContent = error.message;
  }
}

async function startSelectedWorkflow() {
  const workflow = selectedWorkflow();
  if (!workflow || !state.selectedSimulationId) return;
  if (!canRunStandardWorkflow(workflow)) {
    state.view = "setup";
    render();
    return;
  }
  if (state.dirtySimConfig) {
    const applied = await applySimConfigEdits();
    if (!applied) return;
  }
  try {
    await saveSimulationEdits();
    const job = await api(`/api/workflows/${workflow.id}/run`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({simulation_id: state.selectedSimulationId, vehicle_key: activeVehicleKey()}),
    });
    state.status = await api("/api/status");
    state.selectedJobId = job.id;
    document.getElementById("job-log").textContent = "";
    document.getElementById("job-log").scrollTop = 0;
    document.getElementById("run-log-menu").open = true;
    state.simModalOpen = true;
    renderStandard();
  } catch (error) {
    document.getElementById("run-log-menu").open = true;
    state.simModalOpen = true;
    state.status = await api("/api/status").catch(() => state.status);
    renderStandard();
    const log = document.getElementById("job-log");
    if (log) log.textContent = error.message;
  }
}

async function startSelectedStudyWorkflow() {
  const workflow = selectedStudyWorkflow();
  if (!workflow) return;
  if (!workflowAvailable(workflow)) {
    const log = document.getElementById("study-job-log");
    if (log) log.textContent = workflowUnavailableMessage(workflow);
    return;
  }
  if (state.dirtyStudyConfig) {
    const applied = await applyStudyConfigEdits();
    if (!applied) return;
  }
  try {
    const job = await api(`/api/workflows/${workflow.id}/run`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
    state.selectedJobId = job.id;
    state.activeStudyTab = "jobs";
    state.status = await api("/api/status");
    renderStudies();
  } catch (error) {
    state.activeStudyTab = "jobs";
    state.status = await api("/api/status").catch(() => state.status);
    renderStudies();
    const log = document.getElementById("study-job-log");
    if (log) log.textContent = error.message;
  }
}

function setView(view) {
  const studyWorkspace=window.BobSimStudies;
  if(studyWorkspace?.docked() && !studyWorkspace.switchingEditor() && !['study','standard','setup','replay','studies'].includes(view)){
    studyWorkspace.leaveWorkspace(view);return;
  }
  if(view==='study' && studyWorkspace?.simulationScope() && !studyWorkspace.switchingEditor()){
    studyWorkspace.returnFromLibrary().catch(error=>setSaveStatus(error.message));return;
  }
  if (state.view === "study" && view !== "study" && !window.BobSimStudies?.safeToLeave()) return;
  const edited = currentVehicleFormData();
  if (edited) applyVehicleDataToPayload(edited);
  state.view = view;
  if (view === "architecture") state.activeParamGroup = "vehicle";
  if (view === "setup" && (!state.activeParamGroup || state.activeParamGroup === "vehicle")) state.activeParamGroup = "hardpoints";
  renderMode();
  renderRailActions();
  if (view === "standard") renderStandard();
  if (view === "study" && !studyWorkspace?.switchingEditor()) window.BobSimStudies?.open().catch(error => {
    document.getElementById("study-message").textContent = error.message;
  });
  if (view === "studies") renderStudies();
  if (["architecture", "setup"].includes(view)) renderSetup();
}

function toggleTheme() {
  state.dark = !state.dark;
  window.BobSimTheme.apply(state.dark);
  renderThemeButton();
  drawVehicleFromForm();
  drawSuspensionPlotModal();
  drawGeometryPlotPanel();
  drawArchitectureConnectionCanvas();
  drawResultPlotCanvas();
  document.dispatchEvent(new CustomEvent("bobsim-theme-change", {detail: {dark: state.dark}}));
}

function renderVehiclePreview(data) {
  requestAnimationFrame(() => drawVehiclePreview(data));
}

function currentVehicleFormData() {
  if (!state.vehiclePayload) return;
  try {
    const data = JSON.parse(JSON.stringify(state.vehiclePayload.data || {}));
    const values = collectVehicleValues({ skipInvalid: true });
    Object.entries(values).forEach(([key, value]) => setNestedValue(data, JSON.parse(key), value));
    return data;
  } catch {
    return state.vehiclePayload.data || {};
  }
}

function travelEnabled() {
  return Boolean(state.travelActive && activeParameterArea().id === "hardpoints");
}

function travelStatus(message, failed = false) {
  const element = document.getElementById("travel-status");
  if (element) {
    element.textContent = message;
    element.classList.toggle("travel-error", failed);
  }
}

function queueTravelPose(event = null) {
  if (!travelEnabled()) return;
  const vehicle = currentVehicleFormData();
  if (!vehicle) return;
  const pose = Object.fromEntries(["heave_mm", "roll_deg", "steer_deg"].map(name => {
    const value = Number(document.getElementById(`travel-${name}`).value);
    document.getElementById(`travel-${name}-value`).textContent = `${value.toFixed(name === "roll_deg" ? 2 : 1)}${name === "heave_mm" ? " mm" : "°"}`;
    return [name, value];
  }));
  const key = JSON.stringify({ vehicle, pose });
  state.travelDesiredKey = key;
  state.travelPending = { key, vehicle, pose, generation: state.travelGeneration || 0 };
  const axis = event?.target?.id?.replace("travel-", "");
  if (["heave_mm", "roll_deg", "steer_deg"].includes(axis)) {
    state.travelAxis = axis;
    state.travelDragging = true;
    const path = state.travelPaths?.get(travelPathKey(vehicle, pose, axis));
    if (path) {
      if (state.travelAnimationFrame) cancelAnimationFrame(state.travelAnimationFrame);
      state.travelAnimationFrame = null;
      state.travelDisplayPoints = sampleTravelPath(path, pose[axis]);
      state.travelVehicleKey = JSON.stringify(vehicle);
      state.travelPreviewKey = key;
      clearTimeout(state.travelTimer);
      state.travelTimer = null;
      travelStatus("Live preview · interpolated native samples");
      drawVehicleFromForm();
      return;
    }
    prepareTravelPaths(vehicle, pose, [axis]);
  }
  travelStatus(state.travelResult ? "Updating… last solved pose shown" : "Solving travel… setup geometry shown");
  // Throttle requests while dragging; debouncing would wait for dragging to stop.
  if (!state.travelTimer) state.travelTimer = setTimeout(() => {
    state.travelTimer = null;
    refreshTravelPose();
  }, 80);
}

async function refreshTravelPose() {
  if (state.travelInFlight) return state.travelInFlight;
  state.travelInFlight = (async () => {
    while (state.travelPending && state.travelActive
        && !(state.travelDragging && state.travelPreviewKey === state.travelDesiredKey)) {
      const request = state.travelPending;
      state.travelPending = null;
      try {
        const payload = await api("/api/kinematics/travel", {
          activity: false,
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ vehicle: request.vehicle, pose: request.pose }),
        });
        if ((request.generation || 0) !== (state.travelGeneration || 0)
            || !state.travelActive || !state.travelDesiredKey
            || JSON.stringify(JSON.parse(state.travelDesiredKey).vehicle) !== JSON.stringify(request.vehicle)) continue;
        if (state.travelDragging && state.travelPreviewKey === state.travelDesiredKey) continue;
        if (state.travelPreviewKey === request.key) {
          // A live preview only needs its small exact correction on release.
          stopTravelAnimation();
          state.travelDisplayPoints = payload.points;
        } else animateTravelPose(payload.points);
        state.travelResult = payload;
        state.travelVehicleKey = JSON.stringify(request.vehicle);
        const p = payload.pose;
        travelStatus(state.travelDesiredKey !== request.key ? "Following slider… interpolated preview"
          : `Solved: ${p.heave_mm} mm heave · ${p.roll_deg}° roll · ${p.steer_deg}° pinion`);
        if (state.travelDesiredKey === request.key && !state.travelDragging) prepareTravelPaths(request.vehicle, p);
      } catch (error) {
        if ((request.generation || 0) !== (state.travelGeneration || 0)
            || !state.travelActive || state.travelDesiredKey !== request.key) continue;
        stopTravelAnimation();
        state.travelResult = null;
        travelStatus(`Travel unavailable: ${error.message}`, true);
      }
      drawVehicleFromForm();
    }
  })();
  try { await state.travelInFlight; } finally { state.travelInFlight = null; }
}

function travelPathKey(vehicle, pose, axis) {
  return JSON.stringify([vehicle, axis, Object.fromEntries(
    ["heave_mm", "roll_deg", "steer_deg"].filter(name => name !== axis).map(name => [name, pose[name]])
  )]);
}

async function prepareTravelPaths(vehicle, pose, axes = ["heave_mm", "roll_deg", "steer_deg"]) {
  if (!state.travelPaths) state.travelPaths = new Map();
  if (!state.travelPathQueue) state.travelPathQueue = new Map();
  for (const axis of axes) {
    const key = travelPathKey(vehicle, pose, axis);
    if (!state.travelPaths.has(key) && state.travelPathRequest !== key) {
      state.travelPathQueue.set(key, {vehicle, pose, axis, generation: state.travelGeneration || 0});
    }
  }
  if (state.travelPathWorker) return state.travelPathWorker;
  // One background trajectory at a time leaves capacity for the exact pose.
  state.travelPathWorker = (async () => {
    while (state.travelPathQueue.size) {
      const entries = [...state.travelPathQueue];
      const [key, request] = entries.find(([, item]) => item.axis === state.travelAxis) || entries[0];
      state.travelPathQueue.delete(key);
      const {vehicle, pose, axis, generation} = request;
      if (!travelEnabled() || !state.travelDesiredKey || generation !== (state.travelGeneration || 0)) continue;
      const desired = JSON.parse(state.travelDesiredKey);
      if (travelPathKey(desired.vehicle, desired.pose, axis) !== key) continue;
      state.travelPathRequest = key;
      try {
        const path = await api("/api/kinematics/travel", {
          activity: false,
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ vehicle, pose, axis }),
        });
        state.travelPaths.set(key, path);
        if (state.travelPaths.size > 24) state.travelPaths.delete(state.travelPaths.keys().next().value);
        // A stationary thumb still needs a repaint when its preview becomes ready.
        if (travelEnabled() && state.travelDragging && state.travelAxis === axis
            && generation === (state.travelGeneration || 0) && state.travelDesiredKey) {
          const current = JSON.parse(state.travelDesiredKey);
          if (travelPathKey(current.vehicle, current.pose, axis) === key) {
            queueTravelPose({target: {id: `travel-${axis}`}});
          }
        }
      } catch (error) {
        // Exact native poses remain available if a full travel range is infeasible.
        console.debug("Travel sampling unavailable", axis, error.message);
      } finally { state.travelPathRequest = null; }
    }
  })();
  try { await state.travelPathWorker; } finally { state.travelPathWorker = null; }
}

function sampleTravelPath(path, value) {
  const positions = {};
  for (const samples of Object.values(path.axles)) {
    let upper = samples.findIndex(sample => sample.value >= value);
    if (upper < 0) upper = samples.length - 1;
    const lower = Math.max(0, upper - 1);
    const a = samples[lower], b = samples[upper];
    const fraction = a.value === b.value ? 0 : Math.max(0, Math.min(1, (value - a.value) / (b.value - a.value)));
    Object.assign(positions, interpolateTravelPoints(a.points, b.points, fraction));
  }
  return positions;
}

function stopTravelAnimation() {
  if (state.travelAnimationFrame) cancelAnimationFrame(state.travelAnimationFrame);
  state.travelAnimationFrame = null;
  state.travelDisplayPoints = null;
}

function animateTravelPose(target) {
  if (state.travelAnimationFrame) cancelAnimationFrame(state.travelAnimationFrame);
  const origin = state.travelDisplayPoints || state.travelResult?.points;
  if (!origin) {
    state.travelDisplayPoints = target;
    return;
  }
  const start = performance.now();
  const duration = 350;
  const frame = now => {
    if (!travelEnabled()) { stopTravelAnimation(); return; }
    const progress = Math.min(1, Math.max(0, (now - start) / duration));
    // Interpolation is display-only; setup and plot values stay native results.
    const fraction = progress * progress * (3 - 2 * progress);
    state.travelDisplayPoints = interpolateTravelPoints(origin, target, fraction);
    drawVehicleFromForm();
    state.travelAnimationFrame = progress < 1 ? requestAnimationFrame(frame) : null;
  };
  state.travelAnimationFrame = requestAnimationFrame(frame);
}

function interpolateTravelPoints(origin, target, fraction) {
  return Object.fromEntries(Object.entries(target).map(([key, point]) => [key,
    point.map((value, index) => {
      const from = origin[key]?.[index] ?? value;
      return from + (value - from) * fraction;
    }),
  ]));
}

function posedVehicleGeometry(model, data) {
  if (!travelEnabled()) return model;
  if (state.travelVehicleKey !== JSON.stringify(data)) {
    stopTravelAnimation();
    state.travelResult = null;
    if (state.travelVehicleKey !== JSON.stringify(data) && state.travelDesiredKey
        && JSON.stringify(JSON.parse(state.travelDesiredKey).vehicle) !== JSON.stringify(data)) queueTravelPose();
    return model;
  }
  const positions = state.travelDisplayPoints || state.travelResult?.points;
  if (!positions) return model;
  // Keep native connector roles explicit; posed points never become calibration.
  const points = model.points.filter(point => positions[point.id]).map(point => {
    const [x, y, z] = positions[point.id];
    return { ...point, x, y, z, sourcePath: null };
  });
  const ids = new Set(points.map(point => point.id));
  const links = model.links.filter(link => ids.has(link.from) && ids.has(link.to)).map(link => {
    if (link.role === "pushrod" && link.to.includes("bellcrank-")) return { ...link, to: link.to.replace(/bellcrank-.*/, "bellcrank-rod") };
    if (link.role === "shock" && link.to.includes("bellcrank-")) return { ...link, to: link.to.replace(/bellcrank-.*/, "bellcrank-shock") };
    if (link.role === "stabar" && link.to.includes("bellcrank-")) return { ...link, to: link.to.replace(/bellcrank-.*/, "bellcrank-stabar") };
    return link;
  });
  return { ...model, points, links };
}

function wireTravelControls() {
  document.getElementById("travel-toggle").addEventListener("click", () => {
    state.travelGeneration = (state.travelGeneration || 0) + 1;
    state.travelPathQueue?.clear();
    state.travelAxis = null;
    state.travelDragging = false;
    state.travelPreviewKey = null;
    state.travelActive = !state.travelActive;
    stopTravelAnimation();
    state.travelResult = null;
    state.travelDesiredKey = null;
    state.travelPending = null;
    state.geometrySelectedPointId = null;
    state.geometryHoverPointId = null;
    if (state.travelActive) queueTravelPose();
    drawVehicleFromForm();
  });
  for (const name of ["heave_mm", "roll_deg", "steer_deg"]) {
    const slider = document.getElementById(`travel-${name}`);
    slider.addEventListener("input", queueTravelPose);
    slider.addEventListener("change", () => {
      state.travelDragging = false;
      clearTimeout(state.travelTimer);
      state.travelTimer = null;
      refreshTravelPose();
    });
  }
  document.getElementById("travel-reset").addEventListener("click", () => {
    state.travelDragging = false;
    state.travelPreviewKey = null;
    state.travelAxis = null;
    for (const name of ["heave_mm", "roll_deg", "steer_deg"]) document.getElementById(`travel-${name}`).value = 0;
    queueTravelPose();
  });
}

function drawVehicleFromForm() {
  const data = currentVehicleFormData();
  if (data) {
    updateVehicleMassSummary(data);
    drawVehiclePreview(data);
  }
}

function setNestedValue(data, path, value) {
  if (!Array.isArray(path) || !path.length) return;
  let current = data;
  for (let idx = 0; idx < path.length - 1; idx += 1) {
    const key = path[idx];
    const nextKey = path[idx + 1];
    if (!current[key] || typeof current[key] !== "object") {
      current[key] = Number.isInteger(nextKey) ? [] : {};
    }
    current = current[key];
  }
  current[path[path.length - 1]] = value;
}

function drawVehiclePreview(data) {
  const canvas = document.getElementById("vehicle-canvas");
  const area = activeParameterArea();
  syncPreviewModeControls(area);
  if (!isKinematicPlotArea(area) && area.visual !== "suspension") clearSuspensionPlotInteractionScene();
  const width = Math.max(1, canvas.clientWidth);
  const height = Math.max(1, canvas.clientHeight);
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * dpr);
  canvas.height = Math.floor(height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  if (area.visual === "overview") {
    clearMassInteractionScene();
    clearGeometryInteractionScene();
    drawArchitecturePreview(ctx, width, height, data);
    return;
  }
  if (area.visual === "aero") {
    clearMassInteractionScene();
    clearArchitectureInteractionScene();
    clearGeometryInteractionScene();
    drawAeroMapPreview(ctx, width, height, data);
    return;
  }
  if (area.visual === "powertrain") {
    clearMassInteractionScene();
    clearArchitectureInteractionScene();
    clearGeometryInteractionScene();
    drawPowertrainPreview(ctx, width, height, data);
    return;
  }
  if (area.visual === "suspension") {
    clearMassInteractionScene();
    clearArchitectureInteractionScene();
    clearGeometryInteractionScene();
    drawSuspensionPreview(ctx, width, height, data);
    return;
  }
  if (area.visual === "compliances") {
    clearMassInteractionScene();
    clearArchitectureInteractionScene();
    clearGeometryInteractionScene();
    drawCompliancePreview(ctx, width, height, data);
    return;
  }
  if (area.visual === "tires") {
    clearMassInteractionScene();
    clearArchitectureInteractionScene();
    clearGeometryInteractionScene();
    try {
      drawTirePreview(ctx, width, height, data);
    } catch (error) {
      console.error("Tire preview draw failed", error?.stack || error);
      drawTirePreviewError(ctx, width, height, error, data);
    }
    return;
  }
  if (area.visual === "mass") {
    clearArchitectureInteractionScene();
    clearGeometryInteractionScene();
    drawMassPreview(ctx, width, height, data);
    return;
  }

  clearArchitectureInteractionScene();
  clearMassInteractionScene();
  const fullModel = posedVehicleGeometry(buildVehicleGeometry(data), data);
  let model = filterVehicleModel(fullModel, sectionFocus(area.id));
  if (area.id === "hardpoints") model = filterGeometryAxles(model);
  if (!model.points.length) {
    clearGeometryInteractionScene();
    return;
  }
  const scene = projectVehicleModel(model, width, height, state.vehiclePreviewView);
  const { map, scale } = scene;
  state.geometryScene = {
    width,
    height,
    scale,
    points: [...map.values()],
  };

  drawPreviewGrid(ctx, width, height);
  [...model.links]
    .sort((a, b) => ((map.get(a.from)?.depth || 0) + (map.get(a.to)?.depth || 0))
      - ((map.get(b.from)?.depth || 0) + (map.get(b.to)?.depth || 0)))
    .forEach((link) => drawCylinder(ctx, map.get(link.from), map.get(link.to), link));
  [...map.values()]
    .filter((point) => point.shellRadiusM)
    .sort((a, b) => a.depth - b.depth)
    .forEach((point) => drawGyrationShell(ctx, point, scale, state.vehiclePreviewView));
  [...map.values()]
    .sort((a, b) => a.depth - b.depth)
    .forEach((point) => drawSphere(ctx, point));
  drawGeometryInteractionOverlay(ctx);
  syncGeometryPointEditor();
  renderGeometryPlotControls();
  drawGeometryPlotPanel();
}

function clearGeometryInteractionScene() {
  state.geometryScene = null;
  state.geometryHoverPointId = null;
  state.geometryDrag = null;
  document.getElementById("vehicle-canvas")?.classList.remove("geometry-hot", "geometry-dragging");
  syncGeometryPointEditor();
}

function clearGeometryPlotScene() {
  state.geometryPlotScene = null;
  state.geometryPlotHover = null;
}

function clearArchitectureInteractionScene() {
  state.architectureScene = null;
  state.architectureHoverId = null;
  state.architectureDrag = null;
  state.architectureModalOpen = false;
  state.architectureModalAxle = null;
  state.architectureModalScene = null;
  state.architectureModalHoverId = null;
  document.getElementById("vehicle-canvas")?.classList.remove("architecture-hot");
  document.getElementById("architecture-connection-canvas")?.classList.remove("hot", "dragging");
  renderArchitectureConnectionModal();
}

function clearMassInteractionScene() {
  state.massScene = null;
  state.massHoverPointId = null;
  state.massSelectedPointId = null;
  document.getElementById("vehicle-canvas")?.classList.remove("mass-hot");
}

function clearSuspensionPlotInteractionScene() {
  state.suspensionPlotScene = null;
  state.suspensionPlotHover = null;
  closeSuspensionPlotModal({ redraw: false });
  document.getElementById("vehicle-canvas")?.classList.remove("kinematic-hot");
}

function isArchitecturePreviewArea(area = activeParameterArea()) {
  return area.visual === "overview";
}

function isKinematicPlotArea(area = activeParameterArea()) {
  return area.id === "hardpoints";
}

function selectedArchitectureHotspot() {
  if (!state.architectureScene) return null;
  return state.architectureScene.hotspots.find((hotspot) => hotspot.id === state.architectureSelectedId) || null;
}

function hitTestArchitectureHotspot(event) {
  if (!isArchitecturePreviewArea() || !state.architectureScene) return null;
  const point = pointerCanvasPoint(event);
  if (!point) return null;
  return [...state.architectureScene.hotspots]
    .reverse()
    .find((hotspot) => architectureHotspotContainsPoint(hotspot, point)) || null;
}

function architectureHotspotContainsPoint(hotspot, point) {
  if (!hotspot || !point) return false;
  if (
    hotspot.type === "bellcrank-pickup"
    && Number.isFinite(hotspot.cx)
    && Number.isFinite(hotspot.cy)
  ) {
    return Math.hypot(point.x - hotspot.cx, point.y - hotspot.cy) <= (hotspot.radius || 24);
  }
  if (!hotspot.rect) return false;
  return point.x >= hotspot.rect.x
    && point.x <= hotspot.rect.x + hotspot.rect.width
    && point.y >= hotspot.rect.y
    && point.y <= hotspot.rect.y + hotspot.rect.height;
}

function updateArchitectureHover(event) {
  const hotspot = hitTestArchitectureHotspot(event);
  const next = hotspot?.id || null;
  if (next !== state.architectureHoverId) {
    state.architectureHoverId = next;
    drawVehicleFromForm();
  }
  const canvas = document.getElementById("vehicle-canvas");
  canvas?.classList.toggle("architecture-hot", Boolean(hotspot));
}

function selectArchitectureHotspot(hotspot) {
  if (!hotspot) return;
  state.architectureSelectedId = hotspot.id;
  if (hotspot.type === "bellcrank-pickup") {
    state.architectureSelectedOrderIndex = Number(hotspot.index) || 0;
  }
  if (hotspot.type === "axle" || hotspot.type === "bellcrank-pickup") {
    openArchitectureConnectionModal(hotspot.axle);
  } else {
    state.architectureModalOpen = false;
    state.architectureModalAxle = null;
    renderArchitectureConnectionModal();
  }
  drawVehicleFromForm();
}

function hitTestArchitectureModalHotspot(event) {
  const canvas = document.getElementById("architecture-connection-canvas");
  const point = pointerCanvasPointFor(event, canvas);
  if (!point || !state.architectureModalScene) return null;
  return [...state.architectureModalScene.hotspots]
    .reverse()
    .find((hotspot) => architectureHotspotContainsPoint(hotspot, point)) || null;
}

function updateArchitectureModalHover(event) {
  if (state.architectureDrag) return;
  const hotspot = hitTestArchitectureModalHotspot(event);
  const next = hotspot?.id || null;
  if (next !== state.architectureModalHoverId) {
    state.architectureModalHoverId = next;
    drawArchitectureConnectionCanvas();
  }
  document.getElementById("architecture-connection-canvas")?.classList.toggle("hot", hotspot?.type === "bellcrank-pickup");
}

function startArchitecturePickupDrag(event, hotspot) {
  const canvas = document.getElementById("architecture-connection-canvas");
  const point = pointerCanvasPointFor(event, canvas);
  if (!canvas || !point || event.button !== 0 || hotspot?.type !== "bellcrank-pickup") return false;
  state.architectureSelectedOrderIndex = Number(hotspot.index) || 0;
  state.architectureSelectedId = `architecture-${hotspot.axle}-pickup-${state.architectureSelectedOrderIndex}`;
  state.architectureModalHoverId = hotspot.id;
  state.architectureDrag = {
    pointerId: event.pointerId,
    axle: hotspot.axle,
    side: hotspot.side || "",
    index: Number(hotspot.index) || 0,
    role: hotspot.role || "",
    startX: point.x,
    startY: point.y,
    x: point.x,
    y: point.y,
    originX: hotspot.cx,
    originY: hotspot.cy,
    active: false,
    targetIndex: null,
  };
  canvas.classList.add("dragging");
  canvas.setPointerCapture(event.pointerId);
  drawArchitectureConnectionCanvas();
  return true;
}

function updateArchitecturePickupDrag(event) {
  const drag = state.architectureDrag;
  if (!drag || drag.pointerId !== event.pointerId) return false;
  const canvas = document.getElementById("architecture-connection-canvas");
  const point = pointerCanvasPointFor(event, canvas);
  if (!point) return false;
  drag.x = point.x;
  drag.y = point.y;
  drag.active = drag.active || Math.hypot(point.x - drag.startX, point.y - drag.startY) > 6;
  const target = drag.active ? closestArchitecturePickupDropTarget(drag, point) : null;
  drag.targetIndex = Number.isFinite(target?.index) ? target.index : null;
  drawArchitectureConnectionCanvas();
  return true;
}

function closestArchitecturePickupDropTarget(drag, point) {
  const candidates = (state.architectureModalScene?.hotspots || [])
    .filter((hotspot) => (
      hotspot.type === "bellcrank-pickup"
      && hotspot.axle === drag.axle
      && hotspot.side === drag.side
      && Number(hotspot.index) !== Number(drag.index)
      && Number.isFinite(hotspot.cx)
      && Number.isFinite(hotspot.cy)
    ))
    .map((hotspot) => ({
      ...hotspot,
      distance: Math.hypot(point.x - hotspot.cx, point.y - hotspot.cy),
    }))
    .filter((hotspot) => hotspot.distance <= Math.max(34, (hotspot.radius || 24) + 16))
    .sort((a, b) => a.distance - b.distance);
  return candidates[0] || null;
}

function finishArchitecturePickupDrag(pointerId) {
  const drag = state.architectureDrag;
  if (!drag || drag.pointerId !== pointerId) return false;
  state.architectureDrag = null;
  const canvas = document.getElementById("architecture-connection-canvas");
  canvas?.classList.remove("dragging");
  if (canvas?.hasPointerCapture?.(pointerId)) canvas.releasePointerCapture(pointerId);
  if (drag.active && Number.isFinite(drag.targetIndex)) {
    swapArchitectureOrderPickups(drag.axle, drag.index, drag.targetIndex);
  } else if (!drag.active) {
    selectArchitectureOrderPickup(drag.axle, drag.index);
  } else {
    drawArchitectureConnectionCanvas();
  }
  return true;
}

function cancelArchitecturePickupDrag(pointerId) {
  const drag = state.architectureDrag;
  if (!drag || drag.pointerId !== pointerId) return false;
  state.architectureDrag = null;
  const canvas = document.getElementById("architecture-connection-canvas");
  canvas?.classList.remove("dragging");
  if (canvas?.hasPointerCapture?.(pointerId)) canvas.releasePointerCapture(pointerId);
  drawArchitectureConnectionCanvas();
  return true;
}

function openArchitectureConnectionModal(axle) {
  if (!["front", "rear"].includes(axle)) return;
  state.architectureModalOpen = true;
  state.architectureModalAxle = axle;
  if (!state.architectureSelectedId?.startsWith(`architecture-${axle}`)) {
    state.architectureSelectedId = `architecture-${axle}`;
  }
  renderArchitectureConnectionModal();
}

function closeArchitectureConnectionModal() {
  state.architectureModalOpen = false;
  state.architectureModalAxle = null;
  state.architectureModalScene = null;
  state.architectureModalHoverId = null;
  state.architectureDrag = null;
  document.getElementById("architecture-connection-canvas")?.classList.remove("hot", "dragging");
  renderArchitectureConnectionModal();
}

function renderArchitectureConnectionModal(data = currentVehicleFormData() || state.vehiclePayload?.data || {}) {
  const modal = document.getElementById("architecture-connection-modal");
  if (!modal) return;
  const axle = state.architectureModalAxle;
  const active = state.architectureModalOpen && isArchitecturePreviewArea() && ["front", "rear"].includes(axle);
  modal.hidden = !active;
  if (!active) {
    state.architectureModalScene = null;
    state.architectureModalHoverId = null;
    return;
  }

  const architecture = String(data.architecture?.[axle] || "");
  const title = document.getElementById("architecture-connection-title");
  const subtitle = document.getElementById("architecture-connection-subtitle");
  const body = document.getElementById("architecture-connection-body");
  if (title) title.textContent = `${humanizeToken(axle)} Connections`;
  if (subtitle) subtitle.textContent = architecture.includes("bellcrank")
    ? "Drag a colored pickup onto another to swap connections."
    : "This suspension has no bellcrank pickups.";
  if (body) {
    body.innerHTML = architecture.includes("bellcrank")
      ? architectureConnectionEditorHtml(axle, data)
      : architectureConnectionEmptyHtml(architecture);
  }
  if (architecture.includes("bellcrank")) requestAnimationFrame(() => drawArchitectureConnectionCanvas());
  else state.architectureModalScene = null;
}

function architectureConnectionEmptyHtml(architecture) {
  return `
    <div class="connection-empty">
      <span>${escapeHtml(humanizeToken(architecture || "direct"))}</span>
      <strong>No bellcrank connection map</strong>
    </div>
  `;
}

function architectureConnectionEditorHtml(axle, data) {
  const roles = bellcrankOrderChoicesForPath([axle, "actuation", "bellcrank", "order"], data) || ["rod", "shock"];
  const values = architectureOrderValuesForData(axle, data);
  const selectedIndex = clamp(state.architectureSelectedOrderIndex, 0, Math.max(0, values.length - 1));
  return `
    <section class="connection-map-panel">
      <canvas id="architecture-connection-canvas" class="connection-canvas" aria-label="${escapeHtml(humanizeToken(axle))} bellcrank front view"></canvas>
    </section>
    <section class="connection-assignment-panel">
      <div class="connection-assignment-list">
        ${roles.map((role) => `
          <button
            class="connection-assignment-row ${values.indexOf(role) === selectedIndex ? "active" : ""}"
            data-architecture-pickup="${escapeHtml(axle)}"
            aria-label="${escapeHtml(humanizeToken(role))}. Use arrow keys to swap pickups."
            data-order-index="${values.indexOf(role)}"
            style="--role-color: ${bellcrankRoleColor(role)}"
            type="button"
          >
            <strong>${escapeHtml(humanizeToken(role))}</strong>
            <span aria-hidden="true"></span>
          </button>
        `).join("")}
      </div>
    </section>
  `;
}

function drawArchitectureConnectionCanvas(data = currentVehicleFormData() || state.vehiclePayload?.data || {}) {
  const canvas = document.getElementById("architecture-connection-canvas");
  const axle = state.architectureModalAxle;
  if (!canvas || !["front", "rear"].includes(axle)) return;
  const side = architectureModalSide();
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(420, Math.floor(rect.width || 620));
  const height = Math.max(320, Math.floor(rect.height || 440));
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * dpr);
  canvas.height = Math.floor(height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const architecture = String(data.architecture?.[axle] || "");
  const fullModel = buildVehicleGeometry(data);
  const geometryModel = filterVehicleModel(fullModel, sectionFocus("geometry"));
  const model = architectureConnectionModalModel(geometryModel, axle, side);
  const viewport = {
    id: `${axle}-modal-front`,
    axle,
    side,
    label: "Front",
    view: "front",
    x: 12,
    y: 12,
    width: width - 24,
    height: height - 24,
  };
  const hotspots = [];

  drawPreviewGrid(ctx, width, height);
  if (!model.points.length) {
    state.architectureModalScene = { hotspots, width, height };
    drawCanvasText(ctx, "No bellcrank geometry is available.", width / 2, height / 2, {
      align: "center",
      color: canvasPalette().muted,
    });
    return;
  }

  const scene = projectArchitectureScene(model, viewport);
  drawArchitectureViewport(ctx, viewport);
  drawArchitectureAssemblyScene(ctx, scene, model);
  drawArchitectureModalConnections(ctx, scene, axle, side, architecture, data, hotspots);
  state.architectureModalScene = { hotspots, width, height };
}

function architectureModalSide() {
  return "left";
}

function architectureConnectionModalModel(model, axle, side) {
  const pointRoles = new Set(["actuation", "bellcrank", "stabar"]);
  const points = model.points.filter((point) => (
    point.axle === axle
    && point.side === side
    && pointRoles.has(point.role)
  ));
  const pointIds = new Set(points.map((point) => point.id));
  return {
    points,
    links: model.links.filter((link) => (
      link.axle === axle
      && link.role === "bellcrank"
      && pointIds.has(link.from)
      && pointIds.has(link.to)
    )),
  };
}

function drawArchitectureModalConnections(ctx, scene, axle, side, architecture, data, hotspots) {
  if (!architecture.includes("bellcrank")) return;
  const path = [axle, "actuation", "bellcrank", "order"];
  const choices = bellcrankOrderChoicesForPath(path, data) || ["rod", "shock"];
  const values = architectureOrderValuesForData(axle, data);
  const prefix = `${axle}-${side}`;
  const drag = state.architectureDrag;
  const sockets = choices.map((socketRole, index) => {
    const point = scene.map.get(`${prefix}-bellcrank-${socketRole}`);
    if (!point) return null;
    return {
      index,
      socketRole,
      role: values[index] || socketRole,
      point,
    };
  }).filter(Boolean);
  sockets.forEach((socket) => {
    const draggingThis = drag
      && drag.axle === axle
      && drag.side === side
      && Number(drag.index) === Number(socket.index);
    const end = draggingThis && drag.active
      ? { ...socket.point, x2: drag.x, y2: drag.y }
      : socket.point;
    drawArchitectureModalLink(ctx, scene, prefix, socket.role, end, draggingThis);
  });
  sockets.forEach((socket) => {
    drawArchitectureModalSocket(ctx, socket, drag, axle, side);
  });
  sockets.forEach((socket) => {
    const draggingThis = drag
      && drag.axle === axle
      && drag.side === side
      && Number(drag.index) === Number(socket.index);
    const point = draggingThis && drag.active
      ? { ...socket.point, x2: drag.x, y2: drag.y }
      : socket.point;
    drawArchitectureModalHandle(ctx, socket, point, draggingThis);
    hotspots.push({
      id: `architecture-${axle}-pickup-${socket.index}`,
      type: "bellcrank-pickup",
      axle,
      side,
      index: socket.index,
      role: socket.role,
      cx: socket.point.x2,
      cy: socket.point.y2,
      radius: 26,
      rect: { x: socket.point.x2 - 26, y: socket.point.y2 - 26, width: 52, height: 52 },
      view: "front",
    });
  });
}

function drawArchitectureModalLink(ctx, scene, prefix, role, end, draggingThis = false) {
  const source = scene.map.get(architectureConnectionSourceId(prefix, role));
  if (!source || !end) return;
  const linkRole = architectureConnectionLinkRole(role);
  drawCylinder(ctx, source, end, {
    role: linkRole,
    color: linkColor(linkRole),
    width: draggingThis ? 6 : 5,
    opacity: draggingThis ? 0.9 : 0.76,
  });
}

function drawArchitectureModalSocket(ctx, socket, drag, axle, side) {
  const palette = canvasPalette();
  const draggingThis = drag
    && drag.axle === axle
    && drag.side === side
    && Number(drag.index) === Number(socket.index);
  const targetThis = drag?.active
    && drag.axle === axle
    && drag.side === side
    && Number(drag.targetIndex) === Number(socket.index);
  ctx.save();
  ctx.fillStyle = draggingThis || targetThis
    ? colorWithAlpha(palette.muted, state.dark ? 0.2 : 0.14)
    : colorWithAlpha(palette.amber, state.dark ? 0.14 : 0.1);
  ctx.strokeStyle = draggingThis || targetThis
    ? colorWithAlpha(palette.muted, 0.82)
    : colorWithAlpha(palette.amber, 0.82);
  if (draggingThis || targetThis) ctx.setLineDash([5, 4]);
  ctx.lineWidth = targetThis ? 3 : 2;
  ctx.beginPath();
  ctx.arc(socket.point.x2, socket.point.y2, targetThis ? 16 : 13, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function drawArchitectureModalHandle(ctx, socket, point, draggingThis = false) {
  const palette = canvasPalette();
  const selected = socket.index === state.architectureSelectedOrderIndex;
  const hovered = `architecture-${state.architectureModalAxle}-pickup-${socket.index}` === state.architectureModalHoverId;
  const color = bellcrankRoleColor(socket.role);
  const radius = draggingThis ? 16 : selected ? 15 : hovered ? 14 : 13;
  ctx.save();
  if (draggingThis) {
    ctx.shadowColor = state.dark ? "rgba(0,0,0,0.48)" : "rgba(25,38,52,0.24)";
    ctx.shadowBlur = 18;
    ctx.shadowOffsetY = 8;
  }
  ctx.fillStyle = colorWithAlpha(color, draggingThis ? 0.9 : selected ? 0.78 : 0.66);
  ctx.strokeStyle = selected ? palette.amber : hovered ? palette.blue : color;
  ctx.lineWidth = selected || hovered || draggingThis ? 3 : 2;
  ctx.beginPath();
  ctx.arc(point.x2, point.y2, radius, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.shadowColor = "transparent";
  ctx.restore();
}

function architectureConnectionSourceId(prefix, role) {
  return {
    rod: `${prefix}-rod`,
    shock: `${prefix}-shock-mount`,
    stabar: `${prefix}-stabar-arm`,
  }[role] || `${prefix}-${role}`;
}

function architectureConnectionLinkRole(role) {
  return role === "rod" ? "pushrod" : role;
}

function architectureOrderValues(axle) {
  const container = architectureOrderContainer(axle);
  if (!container) return [];
  return Array.from(container.querySelectorAll("[data-array-cell]")).map((input) => input.value);
}

function architectureOrderValuesForData(axle, data = currentVehicleFormData() || state.vehiclePayload?.data || {}) {
  const path = [axle, "actuation", "bellcrank", "order"];
  const choices = bellcrankOrderChoicesForPath(path, data) || ["rod", "shock"];
  const domValues = architectureOrderValues(axle);
  const rawValues = domValues.length ? domValues : nestedValue(data, path);
  return normalizeBellcrankOrder(rawValues, choices);
}

function normalizeBellcrankOrder(values, choices) {
  const seen = new Set();
  const normalized = [];
  (Array.isArray(values) ? values : []).forEach((value) => {
    if (!choices.includes(value) || seen.has(value)) return;
    seen.add(value);
    normalized.push(value);
  });
  choices.forEach((choice) => {
    if (seen.has(choice)) return;
    seen.add(choice);
    normalized.push(choice);
  });
  return normalized.slice(0, choices.length);
}

function bellcrankPickupLayout(count) {
  if (count <= 2) {
    return [
      { x: 50, y: 22 },
      { x: 30, y: 72 },
    ];
  }
  return [
    { x: 50, y: 18 },
    { x: 28, y: 74 },
    { x: 72, y: 74 },
  ];
}

function bellcrankRoleColor(role) {
  const palette = canvasPalette();
  return {
    rod: state.dark ? "#92bea6" : "#5e987c",
    shock: palette.red,
    stabar: state.dark ? "#b3a6d8" : "#8b7ab8",
  }[role] || palette.amber;
}

function architectureOrderContainer(axle) {
  const key = JSON.stringify([axle, "actuation", "bellcrank", "order"]);
  return Array.from(document.querySelectorAll("#config-form [data-array-path]"))
    .find((container) => container.dataset.arrayPath === key) || null;
}

function setArchitectureOrderValues(axle, values) {
  const container = architectureOrderContainer(axle);
  if (!container) return;
  values.forEach((value, index) => {
    const input = container.querySelector(`[data-array-cell][data-index="${index}"]`);
    if (input) input.value = value;
  });
}

function selectArchitectureOrderPickup(axle, index) {
  state.architectureSelectedOrderIndex = Number(index) || 0;
  state.architectureSelectedId = `architecture-${axle}-pickup-${state.architectureSelectedOrderIndex}`;
  if (state.architectureModalOpen) state.architectureModalAxle = axle;
  renderArchitectureConnectionModal();
  drawVehicleFromForm();
}

function swapArchitectureOrderPickups(axle, fromIndex, toIndex) {
  const data = currentVehicleFormData() || state.vehiclePayload?.data || {};
  const path = [axle, "actuation", "bellcrank", "order"];
  const choices = bellcrankOrderChoicesForPath(path, data) || ["rod", "shock"];
  const values = architectureOrderValuesForData(axle, data);
  const from = clamp(Number(fromIndex) || 0, 0, Math.max(0, values.length - 1));
  const to = clamp(Number(toIndex) || 0, 0, Math.max(0, values.length - 1));
  if (from === to || !values[from] || !values[to]) {
    drawVehicleFromForm();
    return;
  }
  const nextValues = [...values];
  [nextValues[from], nextValues[to]] = [nextValues[to], nextValues[from]];
  state.architectureSelectedOrderIndex = to;
  state.architectureSelectedId = `architecture-${axle}-pickup-${to}`;
  if (state.architectureModalOpen) state.architectureModalAxle = axle;
  pushUndoSnapshot(snapshotVehicleState("architecture-order-drag"));
  setArchitectureOrderValues(axle, normalizeBellcrankOrder(nextValues, choices));
  markVehicleDirty();
}

function setPrimitiveConfigValue(path, value) {
  const key = JSON.stringify(path);
  const input = Array.from(document.querySelectorAll("#config-form [data-config-path]"))
    .find((item) => item.dataset.configPath === key);
  if (!input) return;
  pushUndoSnapshot(snapshotVehicleState("primitive"));
  if (["number", "integer"].includes(input.dataset.kind)) setNumericInputValue(input, value);
  else input.value = value;
  markVehicleDirty();
}

function editableGeometryPoint(point) {
  if (travelEnabled()) return false;
  return Array.isArray(point?.sourcePath) && point.sourcePath.length > 0;
}

function geometryPathKey(path) {
  return JSON.stringify(path);
}

function selectedGeometryPoint() {
  if (!state.geometryScene) return null;
  return state.geometryScene.points.find((point) => point.id === state.geometrySelectedPointId) || null;
}

function geometryPointById(id) {
  return state.geometryScene?.points.find((point) => point.id === id) || null;
}

function geometrySourceContainer(point) {
  if (!editableGeometryPoint(point)) return null;
  const key = geometryPathKey(point.sourcePath);
  return Array.from(document.querySelectorAll("#config-form [data-array-path]"))
    .find((container) => container.dataset.arrayPath === key) || null;
}

function geometrySourceValues(point) {
  const container = geometrySourceContainer(point);
  if (!container) return null;
  const values = collectArrayValue(container, false);
  return values.every(Number.isFinite) ? values : null;
}

function setGeometrySourceValues(point, values, { syncEditor = true, renderMini = true, pushUndo = true } = {}) {
  const container = geometrySourceContainer(point);
  if (!container || !Array.isArray(values)) return;
  if (pushUndo) pushUndoSnapshot(snapshotVehicleState("geometry"));
  [0, 1, 2].forEach((index) => {
    const input = container.querySelector(`[data-array-cell][data-index="${index}"]`);
    if (input && Number.isFinite(Number(values[index]))) {
      setNumericInputValue(input, Number(values[index]));
    }
  });
  markGeometryDirty({ renderMini });
  if (syncEditor) syncGeometryPointEditor();
}

function markGeometryDirty({ renderMini = true } = {}) {
  updateDirtyState();
  const data = currentVehicleFormData();
  if (data) applyVehicleDataToPayload(data);
  drawVehicleFromForm();
  if (renderMini) renderParameterTabCanvases();
  queueKinematicsRefresh();
}

function syncGeometryPointEditor() {
  const editor = document.getElementById("geometry-point-editor");
  if (!editor) return;
  document.querySelectorAll(".geometry-source-active").forEach((item) => item.classList.remove("geometry-source-active"));
  const point = selectedGeometryPoint();
  if (!isSpatialPreviewArea() || !editableGeometryPoint(point)) {
    editor.hidden = true;
    return;
  }
  const values = geometrySourceValues(point);
  if (!values) {
    editor.hidden = true;
    return;
  }
  editor.hidden = false;
  document.getElementById("geometry-point-name").textContent = point.sourceLabel || humanizeToken(point.id);
  document.querySelectorAll("[data-geometry-axis]").forEach((button) => {
    button.classList.toggle("active", button.dataset.geometryAxis === state.geometryAxis);
  });
  document.querySelectorAll("[data-geometry-coordinate]").forEach((input) => {
    const index = axisIndex(input.dataset.geometryCoordinate);
    if (index >= 0 && document.activeElement !== input) {
      input.dataset.displayScale = "1000";
      setNumericInputValue(input, values[index]);
    }
  });
  geometrySourceContainer(point)?.closest("[data-field-wrapper]")?.classList.add("geometry-source-active");
}

function selectGeometryPoint(point, { scroll = false } = {}) {
  if (!editableGeometryPoint(point)) return;
  state.geometrySelectedPointId = point.id;
  revealVehicleComponentField(geometrySourceContainer(point));
  syncGeometryPointEditor();
  if (scroll) {
    geometrySourceContainer(point)?.closest("[data-field-wrapper]")?.scrollIntoView({
      behavior: "smooth",
      block: "nearest",
    });
  }
  drawVehicleFromForm();
}

function clearGeometrySelection() {
  if (!state.geometrySelectedPointId) return false;
  if (state.geometryDrag) finishGeometryDrag(state.geometryDrag.pointerId);
  state.geometrySelectedPointId = null;
  syncGeometryPointEditor();
  drawVehicleFromForm();
  return true;
}

function setGeometryAxis(axis, { redraw = true } = {}) {
  if (!["x", "y", "z"].includes(axis)) return;
  state.geometryAxis = axis;
  if (state.geometryDrag) resetGeometryDragReference();
  syncGeometryPointEditor();
  if (redraw) drawVehicleFromForm();
}

function cycleGeometryAxis() {
  const axes = ["x", "y", "z"];
  setGeometryAxis(axes[(axes.indexOf(state.geometryAxis) + 1) % axes.length]);
}

function canUseGeometryAxisShortcut() {
  return state.view === "setup" && activeParameterArea().visual === "hardpoints"
    && editableGeometryPoint(selectedGeometryPoint())
    && !document.querySelector('[role="dialog"]:not([hidden]), dialog[open]');
}

function handleGeometryAxisShortcut(event) {
  if (event.key !== "Tab" || !canUseGeometryAxisShortcut()) return false;
  event.preventDefault();
  event.stopPropagation();
  if (!event.repeat) cycleGeometryAxis();
  return true;
}

function axisIndex(axis) {
  return { x: 0, y: 1, z: 2 }[axis] ?? -1;
}

function hitTestGeometryPoint(event) {
  if (!isSpatialPreviewArea() || !state.geometryScene) return null;
  const canvasPoint = pointerCanvasPoint(event);
  if (!canvasPoint) return null;
  const hits = state.geometryScene.points
    .filter(editableGeometryPoint)
    .map((point) => {
      const dx = point.x2 - canvasPoint.x;
      const dy = point.y2 - canvasPoint.y;
      return { point, distance: Math.hypot(dx, dy) };
    })
    .filter((hit) => hit.distance <= Math.max(12, (hit.point.radius || 5) + 8))
    .sort((a, b) => a.distance - b.distance || b.point.depth - a.point.depth);
  return hits[0]?.point || null;
}

function isMassPreviewArea(area = activeParameterArea()) {
  return area.visual === "mass";
}

function isTirePreviewArea(area = activeParameterArea()) {
  return area.visual === "tires";
}

function isSurfaceMapPreviewArea(area = activeParameterArea()) {
  return (area.visual === "aero" && !state.aeroReferenceView) || (area.visual === "tires" && state.activeTireTab === "load-maps");
}

function hitTestMassPoint(event) {
  if (!isMassPreviewArea() || !state.massScene) return null;
  const canvasPoint = pointerCanvasPoint(event);
  if (!canvasPoint) return null;
  const hits = state.massScene.points
    .map((point) => {
      const dx = point.x2 - canvasPoint.x;
      const dy = point.y2 - canvasPoint.y;
      return { point, distance: Math.hypot(dx, dy) };
    })
    .filter((hit) => hit.distance <= Math.max(18, (hit.point.radius || 5) + 10))
    .sort((a, b) => a.distance - b.distance || b.point.depth - a.point.depth);
  return hits[0]?.point || null;
}

function updateMassHover(event) {
  const point = hitTestMassPoint(event);
  const next = point?.id || null;
  if (next !== state.massHoverPointId) {
    state.massHoverPointId = next;
    drawVehicleFromForm();
  }
  document.getElementById("vehicle-canvas")?.classList.toggle("mass-hot", Boolean(point));
}

function selectMassPoint(point) {
  if (point?.sourcePath) {
    const key = JSON.stringify([...point.sourcePath, "mass_kg"]);
    const input = [...document.querySelectorAll("[data-config-path]")].find((item) => item.dataset.configPath === key);
    revealVehicleComponentField(input);
  }
  state.massSelectedPointId = point?.id || null;
  drawVehicleFromForm();
}

function formatMassValue(value) {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? `${formatNumber(numeric)} kg` : "Not set";
}

function formatVector(values, unit = "") {
  if (!Array.isArray(values)) return "";
  const formatted = values.slice(0, 3).map((value) => formatNumber(value)).join(", ");
  return unit ? `[${formatted}] ${unit}` : `[${formatted}]`;
}

function pointerCanvasPoint(event) {
  const canvas = document.getElementById("vehicle-canvas");
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  return {
    x: event.clientX - rect.left - canvas.clientLeft,
    y: event.clientY - rect.top - canvas.clientTop,
  };
}

function drawGeometryInteractionOverlay(ctx) {
  const point = selectedGeometryPoint();
  if (!editableGeometryPoint(point)) return;
  const vector = geometryAxisScreenVector(point, state.geometryAxis);
  const length = Math.hypot(vector.x, vector.y);
  if (length < 0.001) return;
  const ux = vector.x / length;
  const uy = vector.y / length;
  const palette = canvasPalette();
  ctx.save();
  ctx.strokeStyle = palette.amber;
  ctx.lineWidth = 3;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(point.x2 - ux * 58, point.y2 - uy * 58);
  ctx.lineTo(point.x2 + ux * 58, point.y2 + uy * 58);
  ctx.stroke();
  ctx.fillStyle = palette.amber;
  ctx.beginPath();
  ctx.arc(point.x2 + ux * 66, point.y2 + uy * 66, 12, 0, Math.PI * 2);
  ctx.fill();
  drawCanvasText(ctx, state.geometryAxis.toUpperCase(), point.x2 + ux * 66, point.y2 + uy * 66, {
    align: "center",
    color: "#ffffff",
    size: 11,
    weight: 820,
  });
  ctx.restore();
}

function geometryAxisScreenVector(point, axis) {
  const index = axisIndex(axis);
  if (index < 0 || !state.geometryScene) return { x: 1, y: 0 };
  const sign = point.sourceSign?.[index] ?? 1;
  const shifted = { ...point };
  if (axis === "x") shifted.x += sign;
  if (axis === "y") shifted.y += sign;
  if (axis === "z") shifted.z += sign;
  const projected = projectPoint(shifted, state.vehiclePreviewView);
  return {
    x: (projected.u - point.u) * state.geometryScene.scale,
    y: -(projected.v - point.v) * state.geometryScene.scale,
  };
}

function startGeometryDrag(event, point) {
  if (travelEnabled()) return;
  const canvas = document.getElementById("vehicle-canvas");
  const values = geometrySourceValues(point);
  if (!canvas || !values) return;
  pushUndoSnapshot(snapshotVehicleState("geometry-drag"));
  state.geometryDrag = {
    pointerId: event.pointerId,
    pointId: point.id,
    startX: event.clientX,
    startY: event.clientY,
    lastX: event.clientX,
    lastY: event.clientY,
    startValues: [...values],
    axis: state.geometryAxis,
    vector: geometryAxisScreenVector(point, state.geometryAxis),
  };
  canvas.classList.add("geometry-dragging");
  canvas.setPointerCapture(event.pointerId);
}

function updateGeometryDrag(event) {
  const drag = state.geometryDrag;
  if (!drag || drag.pointerId !== event.pointerId) return;
  const point = geometryPointById(drag.pointId);
  if (!point) return;
  drag.lastX = event.clientX;
  drag.lastY = event.clientY;
  const axis = drag.axis;
  const index = axisIndex(axis);
  const vector = drag.vector;
  const denom = vector.x * vector.x + vector.y * vector.y;
  if (index < 0 || denom < 0.001) return;
  const dx = event.clientX - drag.startX;
  const dy = event.clientY - drag.startY;
  const delta = (dx * vector.x + dy * vector.y) / denom;
  const values = [...drag.startValues];
  values[index] = drag.startValues[index] + delta;
  setGeometrySourceValues(point, values, { syncEditor: true, renderMini: false, pushUndo: false });
}

function resetGeometryDragReference() {
  const drag = state.geometryDrag;
  if (!drag) return;
  const point = geometryPointById(drag.pointId);
  const values = point ? geometrySourceValues(point) : null;
  if (!point || !values) return;
  drag.axis = state.geometryAxis;
  drag.startX = drag.lastX;
  drag.startY = drag.lastY;
  drag.startValues = [...values];
  drag.vector = geometryAxisScreenVector(point, state.geometryAxis);
}

function finishGeometryDrag(pointerId) {
  const drag = state.geometryDrag;
  if (!drag || drag.pointerId !== pointerId) return false;
  state.geometryDrag = null;
  document.getElementById("vehicle-canvas")?.classList.remove("geometry-dragging");
  renderParameterTabCanvases();
  return true;
}

function isMiddleClick(event) {
  return event?.button === 1;
}

function isPanClick(event) {
  return Boolean(event?.ctrlKey || isMiddleClick(event));
}

function dragPointerId(event) {
  return event?.pointerId ?? "mouse";
}

function captureDragPointer(canvas, event) {
  if (event?.pointerId === undefined || typeof canvas?.setPointerCapture !== "function") return;
  canvas.setPointerCapture(event.pointerId);
}

function isCanvasAuxActionArea() {
  return isSpatialPreviewArea() || isSurfaceMapPreviewArea();
}

function suppressMiddleCanvasAuxAction(event) {
  if (!isMiddleClick(event) || !isCanvasAuxActionArea()) return false;
  event.preventDefault();
  return true;
}

function startMiddleCanvasPan(event) {
  if (!suppressMiddleCanvasAuxAction(event)) return false;
  if (state.vehicleDrag || state.tireSurfaceDrag) return true;
  if (isSurfaceMapPreviewArea()) return startTireSurfaceDrag(event);
  if (isSpatialPreviewArea()) {
    startPreviewDrag(event, "pan");
    return true;
  }
  return false;
}

function startPreviewDrag(event, mode = "rotate") {
  const canvas = document.getElementById("vehicle-canvas");
  if (!canvas || (event.button !== 0 && !(mode === "pan" && isMiddleClick(event)))) return;
  const width = state.geometryScene?.width || canvas.getBoundingClientRect().width || 800;
  const height = state.geometryScene?.height || canvas.getBoundingClientRect().height || 600;
  captureDragPointer(canvas, event);
  state.vehicleDrag = {
    pointerId: dragPointerId(event),
    mode,
    x: event.clientX,
    y: event.clientY,
    yaw: state.vehiclePreviewYaw,
    pitch: state.vehiclePreviewPitch,
    panX: state.vehiclePreviewPanX,
    panY: state.vehiclePreviewPanY,
    width,
    height,
  };
  canvas.classList.toggle("preview-panning", mode === "pan");
  event.preventDefault();
}

function updatePreviewDrag(event) {
  const drag = state.vehicleDrag;
  if (!drag || drag.pointerId !== dragPointerId(event) || !isSpatialPreviewArea()) return false;
  const dx = event.clientX - drag.x;
  const dy = event.clientY - drag.y;
  if (drag.mode === "pan") {
    setPreviewPan(drag.panX + dx, drag.panY + dy);
  } else {
    state.vehiclePreviewView = "iso";
    const sensitivity = 0.01 * state.rotationSensitivity;
    state.vehiclePreviewYaw = drag.yaw + dx * sensitivity;
    state.vehiclePreviewPitch = Math.max(-1.1, Math.min(1.1, drag.pitch + dy * sensitivity));
  }
  drawVehicleFromForm();
  return true;
}

function finishPreviewDrag(pointerId) {
  const drag = state.vehicleDrag;
  if (!drag || drag.pointerId !== pointerId) return false;
  state.vehicleDrag = null;
  document.getElementById("vehicle-canvas")?.classList.remove("preview-panning");
  return true;
}

function startTireSurfaceDrag(event) {
  const canvas = document.getElementById("vehicle-canvas");
  if (!canvas || (event.button !== 0 && !isMiddleClick(event))) return;
  const hit = hitTestTireSurfacePanel(event);
  if (!hit) return false;
  captureDragPointer(canvas, event);
  state.tireSurfaceDrag = {
    pointerId: dragPointerId(event),
    mode: isPanClick(event) ? "pan" : "rotate",
    x: event.clientX,
    y: event.clientY,
    yaw: state.tireSurfaceYaw,
    pitch: state.tireSurfacePitch,
    panX: state.tireSurfacePanX,
    panY: state.tireSurfacePanY,
  };
  canvas.classList.add("tire-surface-dragging");
  event.preventDefault();
  return true;
}

function updateTireSurfaceDrag(event) {
  const drag = state.tireSurfaceDrag;
  if (!drag || drag.pointerId !== dragPointerId(event) || !isSurfaceMapPreviewArea()) return false;
  const dx = event.clientX - drag.x;
  const dy = event.clientY - drag.y;
  if (drag.mode === "pan") {
    setTireSurfacePan(drag.panX + dx, drag.panY + dy);
    drawVehicleFromForm();
    return true;
  }
  const sensitivity = 0.01 * state.rotationSensitivity;
  state.tireSurfaceYaw = drag.yaw - dx * sensitivity;
  state.tireSurfacePitch = drag.pitch - dy * sensitivity;
  drawVehicleFromForm();
  return true;
}

function finishTireSurfaceDrag(pointerId) {
  const drag = state.tireSurfaceDrag;
  if (!drag || drag.pointerId !== pointerId) return false;
  state.tireSurfaceDrag = null;
  document.getElementById("vehicle-canvas")?.classList.remove("tire-surface-dragging");
  return true;
}

function resetTireSurfaceView() {
  state.tireSurfaceYaw = DEFAULT_TIRE_SURFACE_YAW;
  state.tireSurfacePitch = DEFAULT_TIRE_SURFACE_PITCH;
  state.tireSurfaceZoom = 1;
  state.tireSurfacePanX = 0;
  state.tireSurfacePanY = 0;
  drawVehicleFromForm();
}

function tireSurfacePanLimit(plot = null) {
  const source = plot
    || state.tireSurfaceScene?.panels?.[0]?.plot
    || state.tireSurfaceScene?.panels?.[0]?.bounds
    || {};
  const width = Math.max(1, Number(source.width) || 360);
  const height = Math.max(1, Number(source.height) || 220);
  const zoom = Math.max(1, Number(state.tireSurfaceZoom) || 1);
  const zoomTravel = Math.max(0, zoom - 1);
  return {
    x: width * (0.28 + zoomTravel * 0.42),
    y: height * (0.24 + zoomTravel * 0.38),
  };
}

function setTireSurfacePan(x, y) {
  const limit = tireSurfacePanLimit();
  state.tireSurfacePanX = clamp(Number(x) || 0, -limit.x, limit.x);
  state.tireSurfacePanY = clamp(Number(y) || 0, -limit.y, limit.y);
}

function setTireSurfaceZoom(zoom) {
  state.tireSurfaceZoom = clamp(Number(zoom) || 1, MIN_TIRE_SURFACE_ZOOM, MAX_TIRE_SURFACE_ZOOM);
  setTireSurfacePan(state.tireSurfacePanX, state.tireSurfacePanY);
}

function hitTestTireSurfacePanel(event) {
  const point = pointerCanvasPoint(event);
  if (!point || !state.tireSurfaceScene?.panels?.length || !isSurfaceMapPreviewArea()) return null;
  return state.tireSurfaceScene.panels.find((panel) => pointInRect(point, panel.bounds, 0)) || null;
}

function updateTireSurfaceHover(event) {
  const canvas = document.getElementById("vehicle-canvas");
  if (!isSurfaceMapPreviewArea() || state.tireSurfaceDrag) {
    state.tireSurfaceHover = null;
    canvas?.classList.remove("tire-surface-hot");
    return;
  }
  const hit = hitTestTireSurfacePanel(event);
  state.tireSurfaceHover = hit;
  canvas?.classList.toggle("tire-surface-hot", Boolean(hit));
}

function handlePreviewWheel(event) {
  if (isSurfaceMapPreviewArea() && hitTestTireSurfacePanel(event)) {
    event.preventDefault();
    const factor = Math.exp(-event.deltaY * 0.0012);
    setTireSurfaceZoom(state.tireSurfaceZoom * factor);
    drawVehicleFromForm();
    return;
  }
  if (!isSpatialPreviewArea()) return;
  event.preventDefault();
  const anchor = pointerCanvasPoint(event);
  const factor = Math.exp(-event.deltaY * 0.0012);
  setPreviewZoom(state.vehiclePreviewZoom * factor, anchor);
  drawVehicleFromForm();
}

function updateGeometryHover(event) {
  if (state.geometryDrag || state.vehicleDrag) return;
  const point = hitTestGeometryPoint(event);
  const next = point?.id || null;
  if (next !== state.geometryHoverPointId) {
    state.geometryHoverPointId = next;
    drawVehicleFromForm();
  }
  document.getElementById("vehicle-canvas")?.classList.toggle("geometry-hot", Boolean(point));
}

function updateSuspensionPlotHover(event) {
  const canvas = document.getElementById("vehicle-canvas");
  if (activeParameterArea().visual !== "suspension" || !state.suspensionPlotScene) {
    if (state.suspensionPlotHover) {
      state.suspensionPlotHover = null;
      canvas?.classList.remove("kinematic-hot");
      drawVehicleFromForm();
    } else {
      canvas?.classList.remove("kinematic-hot");
    }
    return;
  }
  const hover = hitTestSuspensionPlot(event);
  const nextId = hover?.id || null;
  const previous = state.suspensionPlotHover;
  const moved = hover && previous && (
    Math.abs(hover.pointerX - previous.pointerX) > 4
    || Math.abs(hover.pointerY - previous.pointerY) > 4
  );
  if ((previous?.id || null) !== nextId || moved) {
    state.suspensionPlotHover = hover;
    drawVehicleFromForm();
  } else if (hover) {
    state.suspensionPlotHover = hover;
  }
  canvas?.classList.toggle("kinematic-hot", Boolean(hover));
}

function hitTestSuspensionPlot(event) {
  const point = pointerCanvasPoint(event);
  if (!point || !state.suspensionPlotScene) return null;
  const chart = state.suspensionPlotScene.charts.find((item) => pointInRect(point, item.plot, 3));
  if (!chart) return null;
  const sample = nearestPlotSample(chart, point);
  if (!sample) return null;
  return {
    id: `${chart.key}:${sample.sampleKey}`,
    chartKey: chart.key,
    sampleKey: sample.sampleKey,
    pointerX: point.x,
    pointerY: point.y,
  };
}

function handleSuspensionPlotClick(event) {
  void event;
  return false;
}

function clearSuspensionPlotFocus() {
  if (state.suspensionPlotModalKey) {
    closeSuspensionPlotModal();
    return true;
  }
  if (!state.suspensionPlotHover) return false;
  state.suspensionPlotHover = null;
  document.getElementById("vehicle-canvas")?.classList.remove("kinematic-hot");
  drawVehicleFromForm();
  return true;
}

function nearestPlotSample(chart, point) {
  return chart.samples.reduce((best, sample) => {
    const distance = Math.abs(sample.canvasX - point.x);
    return !best || distance < best.distance ? { ...sample, distance } : best;
  }, null);
}

function pointInRect(point, rect, pad = 0) {
  return point.x >= rect.x - pad
    && point.x <= rect.x + rect.width + pad
    && point.y >= rect.y - pad
    && point.y <= rect.y + rect.height + pad;
}

function openSuspensionPlotModal(key) {
  state.suspensionPlotModalKey = key;
  state.suspensionPlotModalHover = null;
  renderSuspensionPlotModal();
}

function closeSuspensionPlotModal({ redraw = true } = {}) {
  state.suspensionPlotModalKey = null;
  state.suspensionPlotModalScene = null;
  state.suspensionPlotModalHover = null;
  const modal = document.getElementById("kinematic-plot-modal");
  if (modal) modal.hidden = true;
  if (redraw) drawVehicleFromForm();
}

function renderSuspensionPlotModal() {
  const modal = document.getElementById("kinematic-plot-modal");
  if (!modal) return;
  const descriptor = suspensionPlotModalDescriptor();
  modal.hidden = !descriptor;
  if (!descriptor) {
    state.suspensionPlotModalScene = null;
    return;
  }
  document.getElementById("kinematic-plot-title").textContent = descriptor.label || humanizeKinematicCurve(descriptor.id);
  document.getElementById("kinematic-plot-subtitle").textContent = [
    `${descriptor.x_label || "Jounce"}${descriptor.x_unit ? ` (${descriptor.x_unit})` : ""}`,
    `${descriptor.y_label || descriptor.label}${descriptor.y_unit || descriptor.unit ? ` (${descriptor.y_unit || descriptor.unit})` : ""}`,
  ].join(" vs ");
  requestAnimationFrame(drawSuspensionPlotModal);
}

function suspensionPlotModalDescriptor() {
  const key = state.suspensionPlotModalKey;
  if (!key) return null;
  return [
    ...geometryPlotDescriptors(),
    ...kinematicCurveDescriptors(state.kinematicsPayload),
  ].find((item) => item.id === key) || null;
}

function drawSuspensionPlotModal() {
  const modal = document.getElementById("kinematic-plot-modal");
  const canvas = document.getElementById("kinematic-plot-modal-canvas");
  const descriptor = suspensionPlotModalDescriptor();
  if (!modal || modal.hidden || !canvas || !descriptor || !state.kinematicsPayload?.available) return;
  const poseControl = document.getElementById("kinematic-plot-pose");
  const poseMarkup = geometryPlotPoseControl(descriptor);
  if (poseControl._plotMarkup !== poseMarkup) {
    poseControl.innerHTML = poseMarkup;
    poseControl._plotMarkup = poseMarkup;
  }
  poseControl.hidden = !poseMarkup;
  syncGeometryPlotPoses(poseControl);
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(460, Math.floor(rect.width));
  const height = Math.max(320, Math.floor(rect.height));
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * dpr);
  canvas.height = Math.floor(height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const chart = drawKinematicChart(
    ctx,
    16,
    16,
    width - 32,
    height - 32,
    state.kinematicsPayload,
    descriptor,
    { focused: true, hover: state.suspensionPlotModalHover, axles: visibleGeometryAxles() },
  );
  state.suspensionPlotModalScene = chart ? { charts: [chart] } : null;
}

function updateSuspensionPlotModalHover(event) {
  const hover = hitTestSuspensionPlotScene(
    event,
    state.suspensionPlotModalScene,
    document.getElementById("kinematic-plot-modal-canvas"),
  );
  const previous = state.suspensionPlotModalHover;
  const moved = hover && previous && (
    Math.abs(hover.pointerX - previous.pointerX) > 4
    || Math.abs(hover.pointerY - previous.pointerY) > 4
  );
  if ((previous?.id || null) !== (hover?.id || null) || moved) {
    state.suspensionPlotModalHover = hover;
    drawSuspensionPlotModal();
  } else if (hover) {
    state.suspensionPlotModalHover = hover;
  }
}

function hitTestSuspensionPlotScene(event, scene, canvas) {
  const point = pointerCanvasPointFor(event, canvas);
  if (!point || !scene) return null;
  const chart = scene.charts.find((item) => pointInRect(point, item.plot, 3));
  if (!chart) return null;
  const sample = nearestPlotSample(chart, point);
  if (!sample) return null;
  return {
    id: `${chart.key}:${sample.sampleKey}`,
    chartKey: chart.key,
    sampleKey: sample.sampleKey,
    pointerX: point.x,
    pointerY: point.y,
  };
}

function pointerCanvasPointFor(event, canvas) {
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  return {
    x: event.clientX - rect.left - canvas.clientLeft,
    y: event.clientY - rect.top - canvas.clientTop,
  };
}

function geometryPlotDescriptorMap() {
  if (!state.kinematicsPayload?.curve_meta?.length) return new Map();
  const descriptors = new Map(kinematicCurveDescriptors(state.kinematicsPayload).map((item) => [item.id, item]));
  if (state.kinematicsPayload?.model === "BobLib native KnC") return descriptors;
  return new Map([...descriptors].filter(([id]) =>
    /^(bump|roll|steer)_(camber_deg|toe_deg|caster_deg|kpi_deg|mech_trail_mm|scrub_mm|rc_height_mm)$/.test(id)));
}

function descriptorXAxisId(descriptor) {
  if (descriptor?.x_id) return descriptor.x_id;
  return String(descriptor?.id || "").startsWith("roll_") ? "roll_deg" : "jounce_mm";
}

function geometryXAxisOptions(payload = state.kinematicsPayload) {
  if (!payload?.curve_meta?.length) return [];
  const axes = new Map();
  kinematicCurveDescriptors(payload).forEach((item) => {
    const id = descriptorXAxisId(item);
    axes.set(id, { id, label: item.x_label || humanizeToken(id), unit: item.x_unit ?? "" });
  });
  return [...axes.values()]
    .sort((left, right) => (left.id === "jounce_mm" ? -1 : right.id === "jounce_mm" ? 1 : left.label.localeCompare(right.label)));
}

function geometryXAxisOption(id) {
  return geometryXAxisOptions().find((item) => item.id === id) || { id, label: humanizeToken(id), unit: "" };
}

function geometryPlotKey(plot) {
  return `${plot.x}:${plot.y}`;
}

function normalizeGeometryPlotSelection(selection, descriptorMap) {
  if (typeof selection === "string") {
    const descriptor = descriptorMap.get(selection);
    return descriptor ? { x: descriptorXAxisId(descriptor), y: selection } : null;
  }
  if (!selection || typeof selection !== "object") return null;
  const oldY = String(selection.y || selection.id || "");
  const y = ({split_brake_anti_pct: "bump_anti_dive_pct", split_drive_anti_pct: "bump_anti_squat_pct",
    split_force_rc_height_mm: "roll_force_rc_height_mm"})[oldY] || oldY;
  const descriptor = descriptorMap.get(y);
  if (!descriptor) return null;
  const descriptorX = descriptorXAxisId(descriptor);
  const x = String(selection.x || descriptorX);
  if (descriptorX !== x) return { x: descriptorX, y };
  return { x, y };
}

function cleanGeometryPlotSelections() {
  const descriptorMap = geometryPlotDescriptorMap();
  if (!descriptorMap.size) return descriptorMap; // Preserve saved choices while metadata loads.
  const seen = new Set();
  const selected = [];
  state.geometryPlotSelections.forEach((selection) => {
    const plot = normalizeGeometryPlotSelection(selection, descriptorMap);
    if (!plot) return;
    const key = geometryPlotKey(plot);
    if (seen.has(key)) return;
    seen.add(key);
    selected.push(plot);
  });
  state.geometryPlotSelections = selected;
  return descriptorMap;
}

function geometryPlotDescriptors() {
  const descriptorMap = cleanGeometryPlotSelections();
  return state.geometryPlotSelections
    .map((plot) => {
      const yDescriptor = descriptorMap.get(plot.y);
      if (!yDescriptor) return null;
      const xAxis = geometryXAxisOption(plot.x);
      const yLabel = yDescriptor.y_label || yDescriptor.label || humanizeKinematicCurve(yDescriptor.id);
      return {
        id: geometryPlotKey(plot),
        x_id: xAxis.id,
        x_label: xAxis.label,
        x_unit: xAxis.unit,
        y_id: yDescriptor.id,
        y_label: yLabel,
        y_unit: yDescriptor.unit || inferCurveUnit(yDescriptor.id),
        label: `${yLabel} vs ${xAxis.label}`,
        source_plot: yDescriptor.source_plot,
      };
    })
    .filter(Boolean);
}

function renderGeometryPlotControls() {
  const panel = document.getElementById("geometry-plot-panel");
  if (!panel || panel.hidden) return;
  const descriptorMap = cleanGeometryPlotSelections();
  const descriptors = [...descriptorMap.values()];
  const selected = new Set(state.geometryPlotSelections.map(geometryPlotKey));
  const xSelect = document.getElementById("geometry-plot-x-axis");
  const ySelect = document.getElementById("geometry-plot-y-axis");
  const addButton = document.getElementById("geometry-add-plot-btn");
  const xChoices = geometryXAxisOptions();
  if (!xChoices.some((item) => item.id === state.geometryPlotDraftX)) {
    state.geometryPlotDraftX = xChoices[0]?.id || "jounce_mm";
  }
  const yChoices = descriptors.filter((item) => descriptorXAxisId(item) === state.geometryPlotDraftX);
  if (!yChoices.some((item) => item.id === state.geometryPlotDraftY)) {
    state.geometryPlotDraftY = yChoices[0]?.id || "";
  }
  const draftKey = geometryPlotKey({ x: state.geometryPlotDraftX, y: state.geometryPlotDraftY });
  const draftAlreadySelected = selected.has(draftKey);
  if (xSelect) {
    xSelect.innerHTML = xChoices.map((item) => (
      `<option value="${escapeHtml(item.id)}">${escapeHtml(item.label)}${item.unit ? ` (${escapeHtml(item.unit)})` : ""}</option>`
    )).join("");
    if (!xChoices.length) xSelect.innerHTML = '<option value="">Loading native axes…</option>';
    else xSelect.value = state.geometryPlotDraftX;
    xSelect.disabled = !xChoices.length;
  }
  if (ySelect) {
    ySelect.innerHTML = yChoices.length
      ? yChoices.map((item) => (
        `<option value="${escapeHtml(item.id)}">${escapeHtml(item.label || humanizeKinematicCurve(item.id))}</option>`
      )).join("")
      : '<option value="">No compatible signals</option>';
    ySelect.value = state.geometryPlotDraftY;
    ySelect.disabled = false;
  }
  if (addButton) {
    addButton.disabled = !yChoices.length || draftAlreadySelected;
    addButton.title = !yChoices.length
      ? "No compatible signals for this x-axis"
      : draftAlreadySelected
        ? "This plot is already in the tray"
        : "Add selected plot";
  }
}

function persistGeometryPlotSelections() {
  localStorage.setItem("bobsim-geometry-plots", JSON.stringify(state.geometryPlotSelections));
}

function addGeometryPlotSelection() {
  const x = document.getElementById("geometry-plot-x-axis")?.value || state.geometryPlotDraftX;
  const y = document.getElementById("geometry-plot-y-axis")?.value || state.geometryPlotDraftY;
  if (!x || !y) return;
  const plot = { x, y };
  const key = geometryPlotKey(plot);
  if (state.geometryPlotSelections.some((item) => geometryPlotKey(item) === key)) return;
  state.geometryPlotSelections.push(plot);
  persistGeometryPlotSelections();
  renderGeometryPlotControls();
  drawGeometryPlotPanel();
}

function removeGeometryPlotSelection(key) {
  const next = state.geometryPlotSelections.filter((item) => geometryPlotKey(item) !== key);
  if (next.length === state.geometryPlotSelections.length) return;
  state.geometryPlotSelections = next;
  persistGeometryPlotSelections();
  renderGeometryPlotControls();
  drawGeometryPlotPanel();
}

function drawGeometryPlotPanel() {
  const panel = document.getElementById("geometry-plot-panel");
  const canvas = document.getElementById("geometry-plot-canvas");
  if (!panel || panel.hidden || !canvas) {
    clearGeometryPlotScene();
    return;
  }
  const descriptors = geometryPlotDescriptors();
  const columns = 1;
  let totalHeight = 0;
  const offsets = descriptors.map((item) => {
    const offset = totalHeight;
    totalHeight += Boolean(forceSplitControl(item.y_id || item.id)) ? 285 : 230;
    return offset;
  });
  canvas.style.height = `${Math.max(230, totalHeight)}px`;
  const closeButtons = document.getElementById("geometry-plot-close-buttons");
  const closeMarkup = descriptors.map((item, index) => `
    <button type="button" class="geometry-plot-close" data-geometry-plot-remove="${escapeHtml(item.id)}"
      style="right:calc(${100 * (columns - 1 - index % columns) / columns}% + 14px);top:${offsets[index] + 12}px"
      aria-label="Close ${escapeHtml(item.label)}" title="Close plot">×</button>
    ${geometryPlotPoseControl(item, offsets[index] + 230)}
  `).join("");
  if (closeButtons._plotMarkup !== closeMarkup) {
    closeButtons.innerHTML = closeMarkup;
    closeButtons._plotMarkup = closeMarkup;
  }
  syncGeometryPlotPoses(closeButtons);
  const width = Math.max(1, canvas.clientWidth);
  const height = Math.max(1, canvas.clientHeight);
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * dpr);
  canvas.height = Math.floor(height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const palette = canvasPalette();
  if (!descriptors.length) {
    drawCanvasText(ctx, "Plots can be added above", width / 2, height / 2, {
      align: "center",
      color: palette.muted,
    });
    clearGeometryPlotScene();
    return;
  }
  if (!state.kinematicsPayload) {
    drawCanvasText(ctx, "Solving current hardpoints...", width / 2, height / 2, {
      align: "center",
      color: palette.muted,
    });
    clearGeometryPlotScene();
    return;
  }
  if (!state.kinematicsPayload.available) {
    drawCanvasText(ctx, state.kinematicsPayload.warnings?.[0] || "Kinematics unavailable", width / 2, height / 2, {
      align: "center",
      color: palette.amber,
    });
    clearGeometryPlotScene();
    return;
  }
  const gap = 10;
  const chartWidth = (width - gap * (columns + 1)) / columns;
  const chartHeight = 230 - gap;
  const charts = [];
  descriptors.forEach((descriptor, index) => {
    const col = index % columns;
    const chart = drawKinematicChart(
      ctx,
      gap + col * (chartWidth + gap),
      gap + offsets[index],
      chartWidth,
      chartHeight,
      state.kinematicsPayload,
      descriptor,
      { hover: state.geometryPlotHover, axles: visibleGeometryAxles() },
    );
    if (chart) charts.push(chart);
  });
  state.geometryPlotScene = charts.length ? { charts } : null;
}

function updateGeometryPlotHover(event) {
  const hover = hitTestSuspensionPlotScene(
    event,
    state.geometryPlotScene,
    document.getElementById("geometry-plot-canvas"),
  );
  const previous = state.geometryPlotHover;
  const moved = hover && previous && (
    Math.abs(hover.pointerX - previous.pointerX) > 4
    || Math.abs(hover.pointerY - previous.pointerY) > 4
  );
  if ((previous?.id || null) !== (hover?.id || null) || moved) {
    state.geometryPlotHover = hover;
    drawGeometryPlotPanel();
  } else if (hover) {
    state.geometryPlotHover = hover;
  }
}

function handleGeometryPlotClick(event) {
  const hover = hitTestSuspensionPlotScene(
    event,
    state.geometryPlotScene,
    document.getElementById("geometry-plot-canvas"),
  );
  if (!hover) return;
  state.geometryPlotHover = hover;
  openSuspensionPlotModal(hover.chartKey);
  drawGeometryPlotPanel();
}

function toggleGeometryExpanded() {
  const workspace = document.querySelector(".setup-workspace");
  workspace.classList.toggle("geometry-expanded");
  drawVehicleFromForm();
  drawGeometryPlotPanel();
}

function syncPreviewModeControls(area = activeParameterArea()) {
  const travelButton = document.getElementById("travel-toggle");
  if (travelButton) {
    travelButton.hidden = area.id !== "hardpoints";
    travelButton.setAttribute("aria-expanded", String(Boolean(state.travelActive)));
    travelButton.textContent = state.travelActive ? "Exit travel" : "Travel";
    document.getElementById("travel-controls").hidden = !travelEnabled();
  }
  const controls = document.querySelector(".preview-controls");
  const geometryToggles = document.getElementById("geometry-axle-toggles");
  const geometryPlotPanel = document.getElementById("geometry-plot-panel");
  const geometryTabs = document.getElementById("geometry-tabs");
  const canvas = document.getElementById("vehicle-canvas");
  const usesSpatialView = isSpatialPreviewArea(area);
  const workspace = document.querySelector(".setup-workspace");
  if (area.id !== "hardpoints") workspace.classList.remove("geometry-expanded");
  const expanded = workspace.classList.contains("geometry-expanded");
  const expandButton = document.getElementById("geometry-expand-btn");
  expandButton.hidden = area.id !== "hardpoints";
  expandButton.setAttribute("aria-expanded", String(expanded));
  expandButton.setAttribute("aria-label", expanded ? "Restore geometry layout" : "Expand geometry");
  expandButton.title = expanded ? "Restore geometry layout" : "Expand geometry";
  expandButton.querySelector("path").setAttribute("d", expanded
    ? "M3 9h6V3m6 0v6h6M9 21v-6H3m18 0h-6v6"
    : "M9 3H3v6m12-6h6v6M3 15v6h6m12-6v6h-6");
  const usesGeometryPlots = area.id === "hardpoints" && (expanded || state.activeGeometryTab === "kinematics");
  geometryTabs.hidden = area.id !== "hardpoints";
  document.getElementById("config-form").hidden = usesGeometryPlots;
  geometryTabs.querySelectorAll("[data-geometry-tab]").forEach((button) => {
    const active = button.dataset.geometryTab === state.activeGeometryTab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  const usesTireSurface = isSurfaceMapPreviewArea(area);
  document.getElementById("camera-home-btn").hidden = !(usesSpatialView || usesTireSurface);
  if (controls) {
    controls.hidden = true;
    controls.style.display = "none";
  }
  if (geometryToggles) {
    geometryToggles.hidden = area.id !== "hardpoints";
    syncGeometryAxleToggles();
  }
  if (geometryPlotPanel) {
    geometryPlotPanel.hidden = !usesGeometryPlots;
    if (usesGeometryPlots) renderGeometryPlotControls();
    else clearGeometryPlotScene();
  }
  if (canvas) {
    canvas.classList.toggle("diagnostic-canvas", !usesSpatialView);
    canvas.classList.toggle("tire-surface-canvas", usesTireSurface);
    if (!usesTireSurface) canvas.classList.remove("tire-surface-hot", "tire-surface-dragging");
    canvas.style.height = "";
  }
}

function isSpatialPreviewArea(area = activeParameterArea()) {
  return area.visual === "hardpoints" || area.visual === "mass" || (area.visual === "aero" && state.aeroReferenceView);
}

function visibleGeometryAxles() {
  if (!state.geometryShowFront && !state.geometryShowRear) {
    state.geometryShowFront = true;
    state.geometryShowRear = true;
  }
  const axles = [];
  if (state.geometryShowFront) axles.push("front");
  if (state.geometryShowRear) axles.push("rear");
  return axles;
}

function filterGeometryAxles(model) {
  const visible = new Set(visibleGeometryAxles());
  const points = model.points.filter((point) => !point.axle || visible.has(point.axle));
  const pointIds = new Set(points.map((point) => point.id));
  return {
    points,
    links: model.links.filter((link) => pointIds.has(link.from) && pointIds.has(link.to)),
  };
}

function syncGeometryAxleToggles() {
  const front = document.getElementById("geometry-show-front");
  const rear = document.getElementById("geometry-show-rear");
  if (!front || !rear) return;
  visibleGeometryAxles();
  front.checked = state.geometryShowFront;
  rear.checked = state.geometryShowRear;
  front.disabled = state.geometryShowFront && !state.geometryShowRear;
  rear.disabled = state.geometryShowRear && !state.geometryShowFront;
  front.title = front.disabled ? "At least one axle must remain visible." : "";
  rear.title = rear.disabled ? "At least one axle must remain visible." : "";
}

function updateGeometryAxleVisibility(axle, visible) {
  if (axle === "front") state.geometryShowFront = visible;
  if (axle === "rear") state.geometryShowRear = visible;
  visibleGeometryAxles();
  localStorage.setItem("bobsim-geometry-show-front", String(state.geometryShowFront));
  localStorage.setItem("bobsim-geometry-show-rear", String(state.geometryShowRear));
  syncGeometryAxleToggles();
  applyAxleInputVisibility();
  drawVehicleFromForm();
  drawSuspensionPlotModal();
}

function activeParameterArea() {
  return PARAMETER_AREAS.find((area) => area.id === state.activeParamGroup) || PARAMETER_AREAS[0];
}

function canvasPalette() {
  return {
    bg: state.dark ? "#181e2a" : "#f1f3f6",
    surface: state.dark ? "#131720" : "#ffffff",
    ink: state.dark ? "#dfdfd6" : "#26262c",
    muted: state.dark ? "#98989f" : "#67676c",
    line: state.dark ? "#2e3340" : "#e2e2e3",
    blue: state.dark ? "#4ea1ff" : "#2563eb",
    green: state.dark ? "#3dd68c" : "#18794e",
    amber: state.dark ? "#f9b44e" : "#915930",
    red: state.dark ? "#f66f81" : "#b8272c",
    magenta: state.dark ? "#e879a8" : "#a8386e",
    tireFront: state.dark ? "#8ec7ff" : "#1d4ed8",
    tireRear: state.dark ? "#eba0c3" : "#b44f89",
  };
}

function drawPanel(ctx, x, y, width, height, fill) {
  ctx.save();
  ctx.fillStyle = fill;
  ctx.strokeStyle = canvasPalette().line;
  ctx.lineWidth = 1;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(x, y, width, height, 8);
  else ctx.rect(x, y, width, height);
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function drawCanvasText(ctx, text, x, y, options = {}) {
  const palette = canvasPalette();
  ctx.save();
  ctx.fillStyle = options.color || palette.ink;
  ctx.font = `${options.weight || 700} ${options.size || 13}px Inter, sans-serif`;
  ctx.textAlign = options.align || "left";
  ctx.textBaseline = "middle";
  ctx.fillText(String(text), x, y);
  ctx.restore();
}

function fitCanvasText(ctx, text, maxWidth, options = {}) {
  const raw = String(text ?? "");
  if (!raw) return "";
  ctx.save();
  ctx.font = `${options.weight || 700} ${options.size || 13}px Inter, sans-serif`;
  if (ctx.measureText(raw).width <= maxWidth) {
    ctx.restore();
    return raw;
  }
  const suffix = "...";
  let trimmed = raw;
  while (trimmed.length > 0 && ctx.measureText(`${trimmed}${suffix}`).width > maxWidth) {
    trimmed = trimmed.slice(0, -1);
  }
  ctx.restore();
  return trimmed ? `${trimmed}${suffix}` : suffix;
}

function drawArchitecturePreview(ctx, width, height, data) {
  const palette = canvasPalette();
  const architecture = data.architecture || {};
  const hoverId = state.architectureHoverId;
  const selectedId = state.architectureModalOpen && state.architectureModalAxle
    ? `architecture-${state.architectureModalAxle}`
    : state.architectureSelectedId;
  const hotspots = [];
  drawPreviewGrid(ctx, width, height);
  const fullModel = buildVehicleGeometry(data);
  const geometryModel = filterVehicleModel(fullModel, sectionFocus("geometry"));
  const referencePoints = fullModel.points.filter((point) => point.id === "vehicle-mass");
  const model = {
    points: [...geometryModel.points, ...referencePoints],
    links: geometryModel.links,
  };
  if (!model.points.length) {
    drawCanvasText(ctx, "No vehicle geometry is available.", width / 2, height / 2, {
      align: "center",
      color: palette.muted,
    });
    state.architectureScene = { hotspots };
    return;
  }

  const panelEntries = architectureAxlePanels(width, height)
    .map((panel) => ({ panel, panelModel: architectureViewportModel(model, panel) }))
    .filter(({ panelModel }) => panelModel.points.length);
  const sharedFrames = architectureSharedProjectionFrames(panelEntries);
  panelEntries.forEach(({ panel, panelModel }) => {
    if (!panelModel.points.length) return;
    drawArchitectureAxlePanel(ctx, panel, architecture[panel.axle] || "direct", hotspots, hoverId, selectedId);
    panel.views.forEach((viewport) => {
      const scene = projectArchitectureScene(panelModel, viewport, sharedFrames[viewport.view]);
      drawArchitectureViewport(ctx, viewport);
      drawArchitectureAssemblyScene(ctx, scene, panelModel);
      drawArchitectureAxle3d(ctx, scene.points, viewport.axle, architecture[viewport.axle] || "direct", data, null, null, null, viewport);
    });
  });
  drawArchitectureLegend(ctx, width, height, data);

  state.architectureScene = { hotspots };
}

function architectureAxlePanels(width, height) {
  const top = 8;
  const margin = 8;
  const gap = 8;
  const availableHeight = Math.max(1, height - top - 32);
  const panelHeight = (availableHeight - gap) / 2;
  return ["front", "rear"].map((axle, index) => (
    architectureAxlePanel(axle, margin, top + index * (panelHeight + gap), width - margin * 2, panelHeight)
  ));
}

function architectureAxlePanel(axle, x, y, width, height) {
  const inset = 4;
  const headerHeight = 28;
  const viewHeight = Math.max(1, height - headerHeight - inset * 2);
  const viewWidth = width - inset * 2;
  const viewX = x + inset;
  const topY = y + headerHeight + inset;
  return {
    id: `architecture-${axle}`,
    axle,
    x,
    y,
    width,
    height,
    views: [
      { id: `${axle}-front`, axle, label: "Front", view: "front", x: viewX, y: topY, width: viewWidth, height: viewHeight },
    ],
  };
}

function drawArchitectureAxlePanel(ctx, panel, architecture, hotspots, hoverId, selectedId) {
  const palette = canvasPalette();
  const rect = { x: panel.x, y: panel.y, width: panel.width, height: panel.height };
  hotspots.push({ id: panel.id, type: "axle", axle: panel.axle, rect });
  drawArchitecture3dHotspotFrame(ctx, rect, panel.id, hoverId, selectedId);
  drawCanvasText(ctx, `${humanizeToken(panel.axle)} axle`, panel.x + 14, panel.y + 18, {
    size: 12,
    weight: 820,
    color: palette.ink,
  });
  drawCanvasText(ctx, humanizeToken(architecture), panel.x + panel.width - 14, panel.y + 18, {
    align: "right",
    size: 10,
    weight: 760,
    color: palette.muted,
  });
}

function architectureViewportModel(model, viewport) {
  const points = model.points.filter((point) => point.axle === viewport.axle);
  const pointIds = new Set(points.map((point) => point.id));
  return {
    points,
    links: model.links.filter((link) => pointIds.has(link.from) && pointIds.has(link.to)),
  };
}

function architectureSharedProjectionFrames(panelEntries) {
  const views = new Set(panelEntries.flatMap(({ panel }) => panel.views.map((viewport) => viewport.view)));
  return Object.fromEntries([...views].map((view) => [
    view,
    architectureProjectionFrame(panelEntries.flatMap(({ panelModel }) => panelModel.points), view),
  ]));
}

function architectureProjectionFrame(points, view) {
  if (!points.length) return { centerU: 0, centerV: 0, spanU: 1, spanV: 1 };
  const bounds = points
    .map((point) => projectAssemblyPoint(point, view))
    .reduce(
      (acc, point) => ({
        minU: Math.min(acc.minU, point.u),
        maxU: Math.max(acc.maxU, point.u),
        minV: Math.min(acc.minV, point.v),
        maxV: Math.max(acc.maxV, point.v),
      }),
      { minU: Infinity, maxU: -Infinity, minV: Infinity, maxV: -Infinity },
    );
  return {
    centerU: (bounds.minU + bounds.maxU) / 2,
    centerV: (bounds.minV + bounds.maxV) / 2,
    spanU: Math.max(0.1, bounds.maxU - bounds.minU),
    spanV: Math.max(0.1, bounds.maxV - bounds.minV),
  };
}

function projectArchitectureScene(model, viewport, sharedFrame = null) {
  const projected = model.points.map((point) => ({
    ...point,
    ...projectAssemblyPoint(point, viewport.view),
  }));
  const localFrame = architectureProjectionFrame(model.points, viewport.view);
  const scaleFrame = sharedFrame || localFrame;
  const scale = Math.min(
    Math.max(20, viewport.width - 52) / scaleFrame.spanU,
    Math.max(20, viewport.height - 32) / scaleFrame.spanV,
  );
  const map = new Map(projected.map((point) => [
    point.id,
    {
      ...point,
      x2: (point.u - localFrame.centerU) * scale + viewport.x + viewport.width / 2,
      y2: viewport.y + viewport.height / 2 - (point.v - localFrame.centerV) * scale + 10,
      architectureView: viewport.view,
    },
  ]));
  return { map, points: [...map.values()], scale, viewport };
}

function projectAssemblyPoint(point, view) {
  const { x, y, z } = point;
  if (view === "front") return { u: y, v: z, depth: -x };
  return { u: y, v: x, depth: z };
}

function drawArchitectureViewport(ctx, viewport) {
  const palette = canvasPalette();
  drawCanvasText(ctx, viewport.label, viewport.x + 4, viewport.y + 11, {
    size: 10,
    weight: 820,
    color: palette.muted,
  });
  const axis = viewport.view === "front" ? "Y / Z" : "Y / X";
  drawCanvasText(ctx, axis, viewport.x + viewport.width - 4, viewport.y + 11, {
    align: "right",
    size: 10,
    weight: 760,
    color: palette.muted,
  });
}

function drawArchitectureAssemblyScene(ctx, scene, model) {
  const { viewport } = scene;
  ctx.save();
  ctx.beginPath();
  ctx.rect(viewport.x + 1, viewport.y + 1, viewport.width - 2, viewport.height - 2);
  ctx.clip();
  drawArchitectureReferencePlane(ctx, scene.points, viewport);
  const sortedLinks = [...model.links].sort((a, b) => ((scene.map.get(a.from)?.depth || 0) + (scene.map.get(a.to)?.depth || 0))
    - ((scene.map.get(b.from)?.depth || 0) + (scene.map.get(b.to)?.depth || 0)));
  sortedLinks
    .filter((link) => link.role !== "pushrod")
    .forEach((link) => drawCylinder(ctx, scene.map.get(link.from), scene.map.get(link.to), {
      ...link,
      width: Math.max(2, link.width * 0.78),
      opacity: Math.min(link.opacity ?? 1, link.detail ? 0.8 : 0.9),
    }));
  sortedLinks
    .filter((link) => link.role === "pushrod")
    .forEach((link) => drawCylinder(ctx, scene.map.get(link.from), scene.map.get(link.to), link));
  [...scene.points]
    .filter((point) => point.role !== "mass" && point.role !== "effective-mass")
    .sort((a, b) => a.depth - b.depth)
    .forEach((point) => drawSphere(ctx, { ...point, radius: Math.max(4, (point.radius || 5) * 0.78) }));
  ctx.restore();
}

function drawArchitectureReferencePlane(ctx, points, viewport) {
  const bounds = screenBounds(points.filter((point) => point.role !== "effective-mass" && point.role !== "mass"));
  if (!bounds) return;
  const palette = canvasPalette();
  const rect = expandedRect(bounds, 22);
  ctx.save();
  ctx.fillStyle = state.dark ? "rgba(78,161,255,0.045)" : "rgba(37,103,179,0.035)";
  ctx.strokeStyle = colorWithAlpha(palette.line, 0.72);
  ctx.lineWidth = 1;
  ctx.beginPath();
  if (viewport.view === "front") {
    if (ctx.roundRect) ctx.roundRect(rect.x, rect.y, rect.width, rect.height, 8);
    else ctx.rect(rect.x, rect.y, rect.width, rect.height);
  } else {
    ctx.ellipse(
      rect.x + rect.width / 2,
      rect.y + rect.height / 2,
      rect.width * 0.54,
      Math.max(30, rect.height * 0.34),
      0,
      0,
      Math.PI * 2,
    );
  }
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function drawArchitectureAxle3d(ctx, points, axle, architecture, data, hotspots, hoverId, selectedId, viewport) {
  if (architecture.includes("bellcrank")) {
    drawArchitecturePickupReferences(ctx, points, axle, data, hotspots, hoverId, selectedId, viewport);
  }
}

function drawArchitecturePowertrain3d(ctx, points, profile, hotspots, hoverId, selectedId, viewport) {
  const mass = points.find((point) => point.id === "vehicle-mass");
  const fallback = screenBounds(points);
  if (!mass && !fallback) return;
  const cx = mass?.x2 || fallback.x + fallback.width / 2;
  const cy = mass?.y2 || fallback.y + fallback.height / 2;
  const rect = constrainRectToViewport({ x: cx - 78, y: cy - 34, width: 156, height: 68 }, viewport, 9, 31);
  const id = "architecture-powertrain";
  hotspots.push({ id, type: "powertrain", view: viewport.view, rect });
  drawArchitecture3dHotspotFrame(ctx, rect, id, hoverId, selectedId);
  drawArchitecturePowertrainBlock(ctx, rect.x + rect.width / 2, rect.y + rect.height / 2 + 4, 78, 34);
  drawArchitectureBadge(ctx, rect.x + 12, rect.y + 17, "Powertrain", profile.id, canvasPalette().green);
}

function drawArchitecturePickupReferences(ctx, points, axle, data, hotspots, hoverId, selectedId, viewport) {
  const path = [axle, "actuation", "bellcrank", "order"];
  const choices = bellcrankOrderChoicesForPath(path, data) || ["rod", "shock"];
  const values = architectureOrderValuesForData(axle, data);
  const palette = canvasPalette();
  const drag = state.architectureDrag;
  choices.forEach((socketRole, index) => {
    const role = values[index] || socketRole;
    ["left", "right"].forEach((side) => {
      const point = points.find((item) => item.id === `${axle}-${side}-bellcrank-${socketRole}`);
      if (!point) return;
      const id = `architecture-${axle}-pickup-${index}`;
      const hotspot = {
        id,
        type: "bellcrank-pickup",
        axle,
        side,
        index,
        role,
        cx: point.x2,
        cy: point.y2,
        radius: 24,
        rect: { x: point.x2 - 24, y: point.y2 - 24, width: 48, height: 48 },
        view: viewport.view,
      };
      if (hotspots) hotspots.push(hotspot);
      const draggingThis = drag
        && drag.axle === axle
        && drag.side === side
        && Number(drag.index) === Number(index);
      const targetThis = drag?.active
        && drag.axle === axle
        && drag.side === side
        && Number(drag.targetIndex) === Number(index);
      const active = id === selectedId || id === hoverId;
      const radius = active ? 12 : 10;
      const color = bellcrankRoleColor(role);
      ctx.save();
      if (draggingThis || targetThis) {
        ctx.globalAlpha = draggingThis ? 0.45 : 0.38;
        ctx.fillStyle = colorWithAlpha(palette.muted, state.dark ? 0.18 : 0.14);
        ctx.strokeStyle = colorWithAlpha(palette.muted, 0.82);
        ctx.setLineDash([5, 4]);
      } else {
        ctx.fillStyle = colorWithAlpha(color, id === selectedId ? 0.36 : 0.24);
        ctx.strokeStyle = id === selectedId ? palette.amber : id === hoverId ? palette.blue : color;
      }
      ctx.lineWidth = id === selectedId ? 3 : 2;
      ctx.beginPath();
      ctx.arc(point.x2, point.y2, radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      drawCanvasText(ctx, humanizeToken(role), point.x2 + 14, point.y2 - 13, {
        size: 9,
        weight: 760,
        color: draggingThis || targetThis ? palette.muted : palette.ink,
      });
      ctx.restore();
    });
  });
}

function drawArchitecture3dHotspotFrame(ctx, rect, id, hoverId, selectedId) {
  const palette = canvasPalette();
  const selected = id === selectedId;
  const active = selected || id === hoverId;
  ctx.save();
  ctx.fillStyle = active
    ? colorWithAlpha(selected ? palette.amber : palette.blue, state.dark ? 0.12 : 0.08)
    : colorWithAlpha(palette.surface, state.dark ? 0.06 : 0.14);
  ctx.strokeStyle = selected ? palette.amber : active ? palette.blue : colorWithAlpha(palette.line, 0.76);
  ctx.lineWidth = selected ? 2.5 : 1.25;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(rect.x, rect.y, rect.width, rect.height, 8);
  else ctx.rect(rect.x, rect.y, rect.width, rect.height);
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function drawArchitectureBadge(ctx, x, y, title, value, color) {
  const palette = canvasPalette();
  ctx.save();
  ctx.fillStyle = colorWithAlpha(color, state.dark ? 0.18 : 0.12);
  ctx.strokeStyle = colorWithAlpha(color, 0.48);
  ctx.lineWidth = 1;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(x - 7, y - 11, 118, 38, 7);
  else ctx.rect(x - 7, y - 11, 118, 38);
  ctx.fill();
  ctx.stroke();
  ctx.restore();
  drawCanvasText(ctx, title, x, y - 1, { size: 11, weight: 820, color: palette.ink });
  drawCanvasText(ctx, value, x, y + 16, { size: 10, weight: 700, color: palette.muted });
}

function drawArchitecturePowertrainBlock(ctx, cx, cy, width, height) {
  const palette = canvasPalette();
  const depth = 14;
  ctx.save();
  ctx.fillStyle = state.dark ? "#1d2b23" : "#e8f5ee";
  ctx.strokeStyle = palette.green;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.rect(cx - width / 2, cy - height / 2, width, height);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = state.dark ? "rgba(120,208,168,0.16)" : "rgba(33,131,91,0.14)";
  ctx.beginPath();
  ctx.moveTo(cx - width / 2, cy - height / 2);
  ctx.lineTo(cx - width / 2 + depth, cy - height / 2 - depth);
  ctx.lineTo(cx + width / 2 + depth, cy - height / 2 - depth);
  ctx.lineTo(cx + width / 2, cy - height / 2);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(cx + width / 2, cy - height / 2);
  ctx.lineTo(cx + width / 2 + depth, cy - height / 2 - depth);
  ctx.lineTo(cx + width / 2 + depth, cy + height / 2 - depth);
  ctx.lineTo(cx + width / 2, cy + height / 2);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function screenBounds(points) {
  if (!points.length) return null;
  const bounds = points.reduce(
    (acc, point) => ({
      x: Math.min(acc.x, point.x2),
      y: Math.min(acc.y, point.y2),
      right: Math.max(acc.right, point.x2),
      bottom: Math.max(acc.bottom, point.y2),
    }),
    { x: Infinity, y: Infinity, right: -Infinity, bottom: -Infinity },
  );
  return {
    ...bounds,
    width: bounds.right - bounds.x,
    height: bounds.bottom - bounds.y,
  };
}

function expandedRect(bounds, padding) {
  return {
    x: bounds.x - padding,
    y: bounds.y - padding,
    width: bounds.right - bounds.x + padding * 2,
    height: bounds.bottom - bounds.y + padding * 2,
  };
}

function constrainRect(rect, width, height, margin = 18, topMargin = margin) {
  const maxX = Math.max(margin, width - rect.width - margin);
  const maxY = Math.max(topMargin, height - rect.height - margin);
  return {
    ...rect,
    x: clamp(rect.x, margin, maxX),
    y: clamp(rect.y, topMargin, maxY),
  };
}

function constrainRectToViewport(rect, viewport, margin = 8, topMargin = margin) {
  const minX = viewport.x + margin;
  const minY = viewport.y + topMargin;
  const maxX = Math.max(minX, viewport.x + viewport.width - rect.width - margin);
  const maxY = Math.max(minY, viewport.y + viewport.height - rect.height - margin);
  return {
    ...rect,
    x: clamp(rect.x, minX, maxX),
    y: clamp(rect.y, minY, maxY),
  };
}

function drawArchitectureAxle(ctx, cx, y, halfTrack, axle, architecture, data, hotspots, hoverId, selectedId) {
  const palette = canvasPalette();
  const id = `architecture-${axle}`;
  const rect = {
    x: cx - halfTrack - 68,
    y: y - 62,
    width: halfTrack * 2 + 136,
    height: 124,
  };
  hotspots.push({ id, type: "axle", axle, rect });
  drawArchitectureHotspotFrame(ctx, rect, id, hoverId, selectedId);
  ctx.strokeStyle = palette.blue;
  ctx.lineWidth = 4;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(cx - halfTrack, y);
  ctx.lineTo(cx + halfTrack, y);
  ctx.stroke();
  drawWheelGlyph(ctx, cx - halfTrack, y, 28, 0, palette.muted);
  drawWheelGlyph(ctx, cx + halfTrack, y, 28, 0, palette.muted);
  drawCanvasText(ctx, `${humanizeToken(axle)} axle`, rect.x + 14, rect.y + 20, { size: 12, weight: 820 });
  drawCanvasText(ctx, humanizeToken(architecture), rect.x + 14, rect.y + 40, {
    size: 11,
    weight: 680,
    color: palette.muted,
  });
  if (architecture.includes("bellcrank")) {
    drawBellcrankGlyph(ctx, cx - halfTrack * 0.45, y, axle);
    drawBellcrankGlyph(ctx, cx + halfTrack * 0.45, y, axle);
    drawArchitectureOrderPreview(ctx, rect.x + rect.width - 146, rect.y + 16, 124, 82, axle, data, hotspots, hoverId, selectedId);
  }
  if (architecture.includes("stabar")) {
    ctx.strokeStyle = "#7c5cc4";
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(cx - halfTrack * 0.65, y + 32);
    ctx.lineTo(cx + halfTrack * 0.65, y + 32);
    ctx.stroke();
    drawCanvasText(ctx, "Stabar", cx, y + 50, { align: "center", size: 10, weight: 720, color: palette.muted });
  }
}

function drawArchitecturePowertrain(ctx, cx, cy, profile, hotspots, hoverId, selectedId) {
  const palette = canvasPalette();
  const id = "architecture-powertrain";
  const rect = { x: cx - 86, y: cy - 44, width: 172, height: 88 };
  hotspots.push({ id, type: "powertrain", rect });
  drawArchitectureHotspotFrame(ctx, rect, id, hoverId, selectedId);
  drawPanel(ctx, rect.x + 12, rect.y + 16, rect.width - 24, rect.height - 32, state.dark ? "#161b25" : "#f7f9fb");
  drawCanvasText(ctx, "Powertrain", cx, cy - 8, { align: "center", size: 12, weight: 820 });
  drawCanvasText(ctx, profile.id, cx, cy + 12, { align: "center", size: 11, weight: 680, color: palette.muted });
}

function drawArchitectureHotspotFrame(ctx, rect, id, hoverId, selectedId) {
  const palette = canvasPalette();
  const active = id === hoverId || id === selectedId;
  ctx.save();
  ctx.strokeStyle = id === selectedId ? palette.amber : active ? palette.blue : palette.line;
  ctx.fillStyle = active
    ? colorWithAlpha(id === selectedId ? palette.amber : palette.blue, state.dark ? 0.14 : 0.1)
    : colorWithAlpha(palette.surface, state.dark ? 0.16 : 0.42);
  ctx.lineWidth = id === selectedId ? 3 : 1.5;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(rect.x, rect.y, rect.width, rect.height, 8);
  else ctx.rect(rect.x, rect.y, rect.width, rect.height);
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function drawBellcrankGlyph(ctx, x, y, axle) {
  const palette = canvasPalette();
  ctx.save();
  ctx.strokeStyle = palette.amber;
  ctx.fillStyle = state.dark ? "rgba(225, 170, 92, 0.18)" : "rgba(168, 102, 18, 0.14)";
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(x, y - 24);
  ctx.lineTo(x - 22, y + 16);
  ctx.lineTo(x + 22, y + 16);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
  drawCanvasText(ctx, axle === "front" ? "BC" : "BC", x, y + 3, { align: "center", size: 10, weight: 820, color: palette.amber });
  ctx.restore();
}

function drawArchitectureOrderPreview(ctx, x, y, width, height, axle, data, hotspots, hoverId, selectedId) {
  const values = architectureOrderValuesForData(axle, data);
  if (!values.length) return;
  const palette = canvasPalette();
  const layout = bellcrankPickupLayout(values.length);
  const points = layout.map((item) => ({
    x: x + (item.x / 100) * width,
    y: y + (item.y / 100) * height,
  }));
  drawCanvasText(ctx, "Pickups", x, y - 2, { size: 10, weight: 820, color: palette.muted });
  ctx.save();
  ctx.strokeStyle = state.dark ? "rgba(225,170,92,0.55)" : "rgba(168,102,18,0.5)";
  ctx.fillStyle = state.dark ? "rgba(225,170,92,0.08)" : "rgba(168,102,18,0.08)";
  ctx.lineWidth = 2;
  ctx.beginPath();
  points.forEach((point, index) => {
    if (index === 0) ctx.moveTo(point.x, point.y);
    else ctx.lineTo(point.x, point.y);
  });
  if (points.length > 2) ctx.closePath();
  ctx.fill();
  ctx.stroke();
  ctx.restore();

  points.forEach((point, index) => {
    const value = values[index];
    const id = `architecture-${axle}-pickup-${index}`;
    const radius = id === selectedId ? 17 : id === hoverId ? 16 : 15;
    hotspots.push({
      id,
      type: "bellcrank-pickup",
      axle,
      index,
      rect: { x: point.x - 22, y: point.y - 22, width: 44, height: 44 },
    });
    ctx.save();
    ctx.fillStyle = colorWithAlpha(bellcrankRoleColor(value), id === selectedId ? 0.28 : 0.18);
    ctx.strokeStyle = id === selectedId ? palette.amber : id === hoverId ? palette.blue : bellcrankRoleColor(value);
    ctx.lineWidth = id === selectedId ? 3 : 2;
    ctx.beginPath();
    ctx.arc(point.x, point.y, radius, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    drawCanvasText(ctx, String(index + 1), point.x, point.y - 3, { align: "center", size: 10, weight: 860 });
    drawCanvasText(ctx, humanizeToken(value), point.x, point.y + 18, {
      align: "center",
      size: 9,
      weight: 760,
      color: palette.ink,
    });
    ctx.restore();
  });
}

function drawArchitectureLegend(ctx, width, height, data) {
  const checks = mbdReadinessChecks(data);
  const ready = checks.filter((check) => check.ok).length;
  drawCanvasText(ctx, `${ready}/${checks.length} setup checks ready`, width - 28, height - 26, {
    align: "right",
    size: 12,
    weight: 760,
    color: ready === checks.length ? canvasPalette().green : canvasPalette().amber,
  });
}

function colorWithAlpha(color, alpha) {
  if (!String(color).startsWith("#") || String(color).length !== 7) return color;
  const r = Number.parseInt(color.slice(1, 3), 16);
  const g = Number.parseInt(color.slice(3, 5), 16);
  const b = Number.parseInt(color.slice(5, 7), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function drawMbdReadinessPreview(ctx, width, height, data) {
  const palette = canvasPalette();
  drawPreviewGrid(ctx, width, height);
  const profile = powertrainProfile(data);
  const checks = mbdReadinessChecks(data);
  const byLabel = Object.fromEntries(checks.map((check) => [check.label, check]));
  drawCanvasText(ctx, "Vehicle Model", 28, 30, { size: 18, weight: 780 });
  drawCanvasText(ctx, `${architectureLabel(data)} | ${profile.label}`, 28, 52, {
    size: 12,
    weight: 650,
    color: palette.muted,
  });

  const top = 86;
  const gap = 14;
  const panelW = (width - 56 - gap * 2) / 3;
  const panelH = Math.min(250, height - top - 46);
  drawOverviewPanel(ctx, 28, top, panelW, panelH, "Assembly", [
    activeVehicleName(),
    architectureLabel(data),
    profile.id,
  ]);
  drawSimpleAssemblyFigure(ctx, 42, top + 98, panelW - 28, Math.max(90, panelH - 118), profile);

  drawOverviewPanel(ctx, 28 + panelW + gap, top, panelW, panelH, "Physics", []);
  drawSubsystemChecklist(ctx, 44 + panelW + gap, top + 56, panelW - 32, [
    byLabel.Geometry,
    byLabel.Mass,
    byLabel.Suspension,
    byLabel.Tires,
    byLabel.Aero,
    byLabel.Powertrain,
  ]);

  drawOverviewPanel(ctx, 28 + (panelW + gap) * 2, top, panelW, panelH, "Run", []);
  drawRunSummary(ctx, 44 + (panelW + gap) * 2, top + 58, panelW - 32, [
    byLabel.Backend,
    byLabel.Executable,
    byLabel.Architecture,
  ]);
}

function drawOverviewPanel(ctx, x, y, width, height, title, lines) {
  const palette = canvasPalette();
  drawPanel(ctx, x, y, width, height, palette.surface);
  drawCanvasText(ctx, title, x + 16, y + 22, { size: 13, weight: 820 });
  lines.slice(0, 3).forEach((line, index) => {
    drawCanvasText(ctx, line, x + 16, y + 52 + index * 20, {
      size: index === 0 ? 13 : 11,
      weight: index === 0 ? 760 : 680,
      color: index === 0 ? palette.ink : palette.muted,
    });
  });
}

function drawSimpleAssemblyFigure(ctx, x, y, width, height, profile) {
  const palette = canvasPalette();
  const nodes = [
    ["YAML", palette.blue],
    ["BobLib", palette.green],
    [profile.id, palette.amber],
    ["Sim", palette.magenta],
  ];
  const centerY = y + height / 2;
  const step = width / Math.max(1, nodes.length - 1);
  ctx.lineCap = "round";
  nodes.forEach(([label, color], index) => {
    const cx = x + index * step;
    if (index > 0) {
      ctx.strokeStyle = state.dark ? "#2e3340" : "#cfd8e0";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(x + (index - 1) * step + 20, centerY);
      ctx.lineTo(cx - 20, centerY);
      ctx.stroke();
    }
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(cx, centerY, 16, 0, Math.PI * 2);
    ctx.fill();
    drawCanvasText(ctx, label, cx, centerY + 34, { align: "center", size: 10, weight: 740, color: palette.muted });
  });
}

function drawSubsystemChecklist(ctx, x, y, width, checks) {
  checks.filter(Boolean).forEach((check, index) => {
    const rowY = y + index * 28;
    drawStatusDot(ctx, x, rowY, check.ok);
    drawCanvasText(ctx, check.label, x + 18, rowY, { size: 12, weight: 760 });
    drawCanvasText(ctx, check.value, x + width, rowY, {
      size: 11,
      weight: 680,
      align: "right",
      color: canvasPalette().muted,
    });
  });
}

function drawRunSummary(ctx, x, y, width, checks) {
  checks.filter(Boolean).forEach((check, index) => {
    const rowY = y + index * 46;
    drawStatusDot(ctx, x, rowY, check.ok);
    drawCanvasText(ctx, check.label, x + 18, rowY, { size: 12, weight: 780 });
    drawCanvasText(ctx, check.value, x + 18, rowY + 18, { size: 11, weight: 680, color: canvasPalette().muted });
  });
  const okCount = checks.filter((check) => check?.ok).length;
  drawCanvasText(ctx, `${okCount}/${checks.filter(Boolean).length} ready`, x + width, y + 140, {
    align: "right",
    size: 13,
    weight: 780,
    color: okCount === checks.filter(Boolean).length ? canvasPalette().green : canvasPalette().amber,
  });
}

function drawStatusDot(ctx, x, y, ok) {
  const palette = canvasPalette();
  const color = ok ? palette.green : palette.amber;
  ctx.fillStyle = colorWithAlpha(color, state.dark ? 0.72 : 0.86);
  ctx.strokeStyle = colorWithAlpha(color, state.dark ? 0.55 : 0.7);
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.arc(x + 5, y, 5, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
}

function drawAssemblyPipeline(ctx, x, y, width, profile) {
  const palette = canvasPalette();
  const nodes = [
    ["YAML", "Vehicle"],
    ["BobLib", "Modelica"],
    [profile.id, "Powertrain"],
    ["StandardSim", "Run"],
  ];
  const step = width / Math.max(1, nodes.length - 1);
  nodes.forEach(([label, meta], index) => {
    const cx = x + index * step;
    if (index > 0) {
      ctx.strokeStyle = palette.blue;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(x + (index - 1) * step + 34, y);
      ctx.lineTo(cx - 34, y);
      ctx.stroke();
    }
    ctx.fillStyle = state.dark ? "#161b25" : "#f7f9fb";
    ctx.strokeStyle = palette.line;
    ctx.lineWidth = 1;
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(cx - 34, y - 24, 68, 48, 8);
    else ctx.rect(cx - 34, y - 24, 68, 48);
    ctx.fill();
    ctx.stroke();
    drawCanvasText(ctx, label, cx, y - 5, { align: "center", size: 11, weight: 780 });
    drawCanvasText(ctx, meta, cx, y + 12, { align: "center", size: 9, weight: 650, color: palette.muted });
  });
}

function drawReadinessCard(ctx, x, y, width, height, check) {
  const palette = canvasPalette();
  const color = check.ok ? palette.green : palette.amber;
  drawPanel(ctx, x, y, width, height, palette.surface);
  ctx.fillStyle = colorWithAlpha(color, state.dark ? 0.72 : 0.86);
  ctx.beginPath();
  ctx.arc(x + 18, y + 22, 6, 0, Math.PI * 2);
  ctx.fill();
  drawCanvasText(ctx, check.label, x + 32, y + 22, { size: 12, weight: 780 });
  drawCanvasText(ctx, check.value, x + 12, y + 50, { size: 13, weight: 760 });
  drawCanvasText(ctx, check.detail, x + 12, y + 68, { size: 10, weight: 650, color: palette.muted });
}

function resolvedDamperTable(data, axle) {
  const shock = nestedValue(data, [axle, "actuation", "shock"]) || {};
  if (!shock.damper) return shock.damper_table?.table;
  const resolved = state.vehiclePayload?.resolved_dampers?.[axle];
  // Never display a curve for stale, unsaved adjuster settings.
  if (JSON.stringify(resolved?.configuration) !== JSON.stringify(shock.damper)) return undefined;
  return resolved?.table;
}

function mbdReadinessChecks(data) {
  const repo = state.status?.repo || {};
  const model = buildVehicleGeometry(data);
  const hardpointCount = model.points.filter((point) => point.role === "hardpoint" || point.role === "steering").length;
  const massBlocks = massPropertyBlocks(data);
  const suspensionTables = [
    nestedValue(data, ["front", "actuation", "shock", "spring_table", "table"]),
    resolvedDamperTable(data, "front"),
    nestedValue(data, ["rear", "actuation", "shock", "spring_table", "table"]),
    resolvedDamperTable(data, "rear"),
  ];
  const aero = data.aero || {};
  const aeroMapCount = [
    aero.downforce_table_n,
    aero.drag_table_n,
    aero.my_table_nm,
    aero.mz_table_nm,
  ].filter((table) => Array.isArray(table) && table.length).length;
  const tireSides = state.tirePayload?.sides || [];
  const templates = state.vehicleTemplates?.templates || [];
  const profile = powertrainProfile(data);
  return [
    {
      label: "Backend",
      ok: Boolean(repo.boblib_package?.exists),
      value: repo.boblib_package?.exists ? "BobLib package found" : "BobLib package missing",
      detail: repo.boblib_package?.path || "engines/boblib",
    },
    {
      label: "Executable",
      ok: Boolean(repo.vehicle_exe?.exists),
      value: repo.vehicle_exe?.exists ? "VehicleSim build ready" : "VehicleSim build pending",
      detail: repo.vehicle_exe?.path || "simulations/mbd/BuildBobLib",
    },
    {
      label: "Architecture",
      ok: Boolean(data.architecture?.front && data.architecture?.rear && templates.length),
      value: architectureLabel(data),
      detail: `${templates.length} vehicle templates available`,
    },
    {
      label: "Geometry",
      ok: hardpointCount >= 18,
      value: `${hardpointCount} hardpoints`,
      detail: "suspension, steering, and actuation references",
    },
    {
      label: "Mass",
      ok: massBlocks >= 4,
      value: `${massBlocks} mass blocks`,
      detail: "mass, CG, and inertia source blocks",
    },
    {
      label: "Suspension",
      ok: suspensionTables.every((table) => hasTableRows(table, 2)),
      value: `${suspensionTables.filter((table) => hasTableRows(table, 2)).length}/4 rate tables`,
      detail: "front/rear spring and damper tables",
    },
    {
      label: "Tires",
      ok: tireSides.length >= 2,
      value: `${tireSides.length} MF52 evaluations`,
      detail: state.tirePayload?.model || "active .tir templates",
    },
    {
      label: "Aero",
      ok: aeroMapCount >= 2,
      value: `${aeroMapCount}/4 maps`,
      detail: "downforce, drag, pitch, and yaw maps",
    },
    {
      label: "Powertrain",
      ok: profile.status === "implemented",
      value: profile.id,
      detail: profile.components.join(" / "),
    },
  ];
}

function architectureLabel(data) {
  const architecture = data.architecture || {};
  return `${architecture.front || "front"} / ${architecture.rear || "rear"}`;
}

function hasTableRows(table, minRows = 2) {
  return Array.isArray(table) && table.filter((row) => Array.isArray(row) && row.length >= 2).length >= minRows;
}

function massPropertyBlocks(data) {
  const blocks = [data.sprung_mass, data.driver_mass];
  ["front", "rear"].forEach((axle) => {
    const masses = data[axle]?.masses || {};
    if (masses && typeof masses === "object" && !Array.isArray(masses)) blocks.push(...Object.values(masses));
  });
  return blocks.filter((block) => (
    block
    && Number.isFinite(Number(block.mass_kg))
    && Array.isArray(block.cg_m)
    && Array.isArray(block.inertia_kg_m2)
  )).length;
}

function drawAeroMapPreview(ctx, width, height, data) {
  if (state.aeroReferenceView) return drawAeroReferencePreview(ctx, width, height, data);
  const palette = canvasPalette();
  const aero = data.aero || {};
  const map = AERO_MAPS.find((entry) => entry.key === state.activeAeroMap) || AERO_MAPS[0];
  drawPreviewGrid(ctx, width, height);
  drawCanvasText(ctx, `${map.label} at ${formatNumber(aero.reference_speed_m_per_s)} m/s`, 28, 28, { size: 18, weight: 780 });
  const rows = aeroSurfaceRowsFromTable(aero[map.key], aero.front_ride_height_grid_m, aero.rear_ride_height_grid_m, "value");
  const panel = drawTireSurfacePanel(ctx, 24, 52, width - 48, height - 76, map.label, [{
    label: map.label,
    shortLabel: map.label,
    color: palette[map.color],
    rows,
    xKey: "front_ride_height_mm",
    yKey: "rear_ride_height_mm",
    zKey: "value",
  }], "Front ride height (mm)", "Rear ride height (mm)", `${map.label} (${map.unit})`, { emptyMessage: "No aero map data" });
  state.tireSurfaceScene = { panels: panel ? [panel] : [] };
}

function aeroRideHeightReferences(aero = {}) {
  return ["front", "rear"].flatMap((axle) => {
    const point = toPoint(aero[`${axle}_left_ride_height_ref_m`]);
    if (!point) return [];
    return [
      { id: `${axle}-aero-left`, label: axle === "front" ? "FL" : "RL", axle, point, mirrored: false },
      { id: `${axle}-aero-right`, label: axle === "front" ? "FR" : "RR", axle, point: [point[0], -point[1], point[2]], mirrored: true },
    ];
  });
}

function drawAeroReferencePreview(ctx, width, height, data) {
  state.tireSurfaceScene = null;
  const palette = canvasPalette();
  drawPreviewGrid(ctx, width, height);
  drawCanvasText(ctx, "Aero reference points", 28, 28, { size: 18, weight: 780 });
  const model = filterVehicleModel(buildVehicleGeometry(data), sectionFocus("geometry"));
  const refs = [
    { id: "origin", label: "Origin", point: [0, 0, 0], color: palette.muted },
    { id: "wrench", label: "Wrench reference", point: data.aero?.aero_ref_m, color: palette.magenta },
    ...aeroRideHeightReferences(data.aero).map((ref) => ({
      ...ref, color: ref.axle === "front" ? palette.green : palette.amber,
    })),
  ].filter((ref) => toPoint(ref.point)).map((ref) => ({ ...ref, x: ref.point[0], y: ref.point[1], z: ref.point[2], radius: ref.mirrored ? 5 : 7 }));
  model.points.push(...refs);
  const { map } = projectVehicleModelInRect(model, { x: 12, y: 48, width: width - 24, height: height - 60 }, "iso");
  ctx.save();
  ctx.globalAlpha = 0.35;
  model.links.forEach((link) => drawCylinder(ctx, map.get(link.from), map.get(link.to), link));
  ctx.restore();
  refs.forEach((ref) => {
    const point = map.get(ref.id);
    ctx.save();
    ctx.globalAlpha = ref.mirrored ? 0.5 : 1;
    drawSphere(ctx, point);
    drawCanvasText(ctx, ref.label, clamp(point.x2 + 12, 12, width - 130), clamp(point.y2 - 12, 44, height - 16), { color: ref.color, size: 12, weight: 700 });
    ctx.restore();
  });
}

function aeroSurfaceRowsFromTable(table, xGrid, yGrid, zKey) {
  if (!Array.isArray(table) || !table.length) return [];
  const xValues = Array.isArray(xGrid) ? xGrid : [];
  const yValues = Array.isArray(yGrid) ? yGrid : [];
  return table
    .map((row, rowIndex) => {
      if (!Array.isArray(row)) return null;
      const rearRideHeight = Number(yValues[rowIndex] ?? rowIndex) * 1000;
      const points = row
        .map((value, colIndex) => {
          const frontRideHeight = Number(xValues[colIndex] ?? colIndex) * 1000;
          const z = Number(value);
          if (!Number.isFinite(frontRideHeight) || !Number.isFinite(rearRideHeight) || !Number.isFinite(z)) return null;
          return {
            front_ride_height_mm: frontRideHeight,
            rear_ride_height_mm: rearRideHeight,
            [zKey]: z,
          };
        })
        .filter(Boolean);
      return points.length
        ? {
            rear_ride_height_mm: rearRideHeight,
            points,
          }
        : null;
    })
    .filter(Boolean);
}

function drawHeatmapPanel(ctx, x, y, width, height, title, table, xGrid, yGrid, unit) {
  const palette = canvasPalette();
  drawPanel(ctx, x, y, width, height, state.dark ? "rgba(19,23,32,0.92)" : "rgba(255,255,255,0.94)");
  drawCanvasText(ctx, title, x + 12, y + 17, { size: 13, weight: 780 });
  if (!Array.isArray(table) || !table.length) {
    drawCanvasText(ctx, "No map", x + width / 2, y + height / 2, { align: "center", color: palette.muted });
    return;
  }
  const range = finiteRange(table.flat());
  const min = range?.min ?? 0;
  const max = range?.max ?? 0;
  drawCanvasText(ctx, `${formatNumber(min)} to ${formatNumber(max)} ${unit}`, x + width - 12, y + 17, {
    size: 11,
    weight: 650,
    align: "right",
    color: palette.muted,
  });
  const rows = table.length;
  const cols = finiteMax(table.map((row) => Array.isArray(row) ? row.length : 0), 0);
  const chartX = x + 34;
  const chartY = y + 42;
  const chartW = width - 52;
  const chartH = height - 68;
  const cellW = chartW / Math.max(1, cols);
  const cellH = chartH / Math.max(1, rows);
  table.forEach((row, rowIndex) => {
    if (!Array.isArray(row)) return;
    row.forEach((value, colIndex) => {
      const numeric = Number(value);
      const t = max === min ? 0.5 : (numeric - min) / (max - min);
      ctx.fillStyle = heatColor(t);
      ctx.fillRect(chartX + colIndex * cellW, chartY + rowIndex * cellH, Math.ceil(cellW), Math.ceil(cellH));
    });
  });
  ctx.strokeStyle = palette.line;
  ctx.lineWidth = 1;
  ctx.strokeRect(chartX, chartY, chartW, chartH);
  drawCanvasText(ctx, "FRH", chartX + chartW / 2, y + height - 14, { size: 10, weight: 700, align: "center", color: palette.muted });
  drawCanvasText(ctx, "RRH", x + 14, chartY + chartH / 2, { size: 10, weight: 700, align: "center", color: palette.muted });
  drawCanvasText(ctx, formatNumber(Array.isArray(xGrid) ? xGrid[0] : ""), chartX, y + height - 14, { size: 9, weight: 650, color: palette.muted });
  drawCanvasText(ctx, formatNumber(Array.isArray(xGrid) ? xGrid[xGrid.length - 1] : ""), chartX + chartW, y + height - 14, {
    size: 9,
    weight: 650,
    align: "right",
    color: palette.muted,
  });
  drawCanvasText(ctx, formatNumber(Array.isArray(yGrid) ? yGrid[0] : ""), x + 12, chartY + chartH, {
    size: 9,
    weight: 650,
    align: "center",
    color: palette.muted,
  });
  drawCanvasText(ctx, formatNumber(Array.isArray(yGrid) ? yGrid[yGrid.length - 1] : ""), x + 12, chartY, {
    size: 9,
    weight: 650,
    align: "center",
    color: palette.muted,
  });
}

function heatColor(t) {
  const hue = 212 - Math.max(0, Math.min(1, t)) * 202;
  const saturation = state.dark ? 38 : 46;
  const light = state.dark ? 56 : 66;
  return `hsl(${hue}, ${saturation}%, ${light}%)`;
}

function drawPowertrainPreview(ctx, width, height, data) {
  drawPowertrainArchitecture(ctx, 16, 16, width - 32, height - 32, data, activePowertrainSubsystemId());
}

function activePowertrainSubsystemId() {
  return POWERTRAIN_SUBSYSTEMS.some((subsystem) => subsystem.id === state.activePowertrainSubsystem)
    ? state.activePowertrainSubsystem
    : "pBattery";
}

function powertrainSubsystemLabel(id) {
  return POWERTRAIN_OBJECT_LABELS[id] || humanizeToken(id);
}

function drawPowertrainArchitecture(ctx, x, y, width, height, data, activeSubsystem) {
  const palette = canvasPalette();
  const nodes = powertrainMainLoopNodes(data);
  const vertical = width < 620;
  const pathWidth = width - 100;
  const nodeWidth = vertical ? 110 : clamp((pathWidth - 28 - 20 * (nodes.length - 1)) / nodes.length, 64, 136);
  const nodeHeight = vertical ? 76 : 92;
  const gap = Math.max(12, (pathWidth - 28 - nodeWidth * nodes.length) / Math.max(1, nodes.length - 1));
  const totalWidth = nodeWidth * nodes.length + gap * (nodes.length - 1);
  const centerY = y + height * 0.64;
  const startX = x + pathWidth / 2 - totalWidth / 2 + nodeWidth / 2;
  nodes.forEach((node, index) => {
    node.cx = vertical ? x + 65 : startX + index * (nodeWidth + gap);
    node.cy = vertical ? y + 48 + index * ((height - 116) / 3) : centerY;
    node.width = nodeWidth;
    node.height = nodeHeight;
  });

  const vcu = {
    id: "pVCU",
    label: "VCU",
    meta: powertrainNodeMetric(data, "pVCU"),
    color: palette.amber,
    cx: vertical ? x + width - 62 : (nodes[1].cx + nodes[2].cx) / 2,
    cy: vertical ? (nodes[1].cy + nodes[2].cy) / 2 : y + Math.max(50, height * 0.25),
    width: clamp(nodeWidth * 0.95, 76, 116),
    height: 84,
  };

  nodes.forEach((node, index) => {
    if (index > 0) {
      const previous = nodes[index - 1];
      drawPowertrainConnection(
        ctx,
        vertical ? previous.cx : previous.cx + previous.width / 2,
        vertical ? previous.cy + previous.height / 2 : previous.cy,
        vertical ? node.cx : node.cx - node.width / 2,
        vertical ? node.cy - node.height / 2 : node.cy,
        palette.blue,
      );
    }
  });

  const driveline = nodes[nodes.length - 1];
  const splitX = vertical
    ? driveline.cx + driveline.width / 2 + 24
    : Math.min(x + width - 64, driveline.cx + driveline.width / 2 + Math.max(38, gap * 0.72));
  const wheelX = Math.min(x + width - 24, splitX + 36);
  const wheelOffset = vertical ? 22 : Math.min(48, height * 0.18);
  drawPowertrainConnection(ctx, driveline.cx + driveline.width / 2, driveline.cy, splitX, driveline.cy, palette.green, {
    arrow: false,
  });
  [driveline.cy - wheelOffset, driveline.cy + wheelOffset].forEach((yPos) => {
    drawPowertrainConnection(ctx, splitX, driveline.cy, wheelX - 20, yPos, palette.green, { arrow: false });
    drawWheelGlyph(ctx, wheelX, yPos, 20, 0, palette.green);
  });

  const signalTargets = [nodes[1], nodes[2], nodes[3]];
  signalTargets.forEach((node) => {
    drawPowertrainConnection(
      ctx,
      vertical ? vcu.cx - vcu.width / 2 : vcu.cx,
      vertical ? vcu.cy : vcu.cy + vcu.height / 2,
      vertical ? node.cx + node.width / 2 : node.cx,
      vertical ? node.cy : node.cy - node.height / 2,
      palette.amber,
      { dashed: true, arrow: false, width: 1.6 },
    );
  });

  nodes.forEach((node) => drawPowertrainNode(ctx, node, activeSubsystem === node.id));
  drawPowertrainNode(ctx, vcu, activeSubsystem === "pVCU");
}

function powertrainMainLoopNodes(data) {
  return POWERTRAIN_MAIN_LOOP.map((id) => ({
    id,
    label: powertrainSubsystemLabel(id),
    meta: powertrainNodeMetric(data, id),
    color: powertrainSubsystemColor(id),
  }));
}

function powertrainSubsystemColor(id) {
  const palette = canvasPalette();
  return {
    pBattery: palette.green,
    pVCU: palette.amber,
    pInverter: palette.blue,
    pMotor: palette.magenta,
    pDriveline: palette.tireRear,
  }[id] || palette.blue;
}

function powertrainNodeMetric(data, id) {
  const block = powertrainSubsystemBlock(data, id);
  if (id === "pBattery") {
    const ns = Number(block.Ns);
    const np = Number(block.Np);
    return Number.isFinite(ns) && Number.isFinite(np) ? `${ns}s x ${np}p` : "Pack";
  }
  if (id === "pVCU") return powertrainTorqueText(block.tau_max, "tau");
  if (id === "pInverter") return powertrainPowerText(block.P_max_mot);
  if (id === "pMotor") return powertrainTorqueText(block.T_peak, "peak");
  if (id === "pDriveline") {
    const ratio = Number(block.finalDriveRatio);
    return Number.isFinite(ratio) ? `${formatNumber(ratio)}:1` : "Final drive";
  }
  return "";
}

function powertrainSubsystemBlock(data, id) {
  const powertrain = explicitPowertrainData(data);
  const block = powertrain[id];
  return block && typeof block === "object" && !Array.isArray(block) ? block : {};
}

function powertrainPowerText(value) {
  const watts = Number(value);
  if (!Number.isFinite(watts)) return "Power";
  return Math.abs(watts) >= 1000 ? `${formatNumber(watts / 1000)} kW` : `${formatNumber(watts)} W`;
}

function powertrainTorqueText(value, prefix) {
  const torque = Number(value);
  return Number.isFinite(torque) ? `${prefix} ${formatNumber(torque)} N m` : "Torque";
}

function drawPowertrainConnection(ctx, x1, y1, x2, y2, color, options = {}) {
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = options.width || 3;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.setLineDash(options.dashed ? [5, 5] : []);
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
  ctx.setLineDash([]);
  if (options.arrow !== false) drawPowertrainArrowHead(ctx, x1, y1, x2, y2, color);
  ctx.restore();
}

function drawPowertrainArrowHead(ctx, x1, y1, x2, y2, color) {
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const size = 8;
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - Math.cos(angle - 0.52) * size, y2 - Math.sin(angle - 0.52) * size);
  ctx.lineTo(x2 - Math.cos(angle + 0.52) * size, y2 - Math.sin(angle + 0.52) * size);
  ctx.closePath();
  ctx.fill();
}

function drawPowertrainNode(ctx, node, active) {
  const palette = canvasPalette();
  const x = node.cx - node.width / 2;
  const y = node.cy - node.height / 2;
  ctx.save();
  ctx.fillStyle = active
    ? colorWithAlpha(node.color, state.dark ? 0.18 : 0.12)
    : (state.dark ? "#121722" : "#f8fafc");
  ctx.strokeStyle = active ? node.color : colorWithAlpha(palette.line, state.dark ? 0.82 : 0.9);
  ctx.lineWidth = active ? 2 : 1;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(x, y, node.width, node.height, 7);
  else ctx.rect(x, y, node.width, node.height);
  ctx.fill();
  ctx.stroke();
  ctx.restore();

  const iconSize = Math.min(34, node.height * 0.4, node.width * 0.38);
  drawPowertrainIcon(ctx, node.id, node.cx, y + 26, iconSize, node.color);
  drawCanvasText(ctx, node.label, node.cx, y + node.height - 28, {
    align: "center",
    size: node.width < 80 ? 10 : 12,
    weight: 820,
  });
  drawCanvasText(ctx, node.meta, node.cx, y + node.height - 12, {
    align: "center",
    size: node.width < 80 ? 8 : 9,
    weight: 700,
    color: palette.muted,
  });
}

function drawPowertrainIcon(ctx, id, cx, cy, size, color) {
  if (id === "pBattery") drawPowertrainBatteryIcon(ctx, cx, cy, size, color);
  else if (id === "pInverter") drawPowertrainInverterIcon(ctx, cx, cy, size, color);
  else if (id === "pMotor") drawPowertrainMotorIcon(ctx, cx, cy, size, color);
  else if (id === "pDriveline") drawPowertrainDifferentialIcon(ctx, cx, cy, size, color);
  else drawPowertrainVcuIcon(ctx, cx, cy, size, color);
}

function drawPowertrainBatteryIcon(ctx, cx, cy, size, color) {
  const palette = canvasPalette();
  const w = size * 1.72;
  const h = size * 0.86;
  ctx.save();
  ctx.strokeStyle = palette.ink;
  ctx.fillStyle = state.dark ? "#182821" : "#ebf5ef";
  ctx.lineWidth = 1.4;
  ctx.fillRect(cx - w / 2, cy - h / 2, w, h);
  ctx.strokeRect(cx - w / 2, cy - h / 2, w, h);
  ctx.strokeRect(cx + w / 2, cy - h * 0.22, size * 0.16, h * 0.44);
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  ctx.moveTo(cx - size * 0.45, cy);
  ctx.lineTo(cx - size * 0.17, cy);
  ctx.moveTo(cx - size * 0.31, cy - size * 0.16);
  ctx.lineTo(cx - size * 0.31, cy + size * 0.16);
  ctx.moveTo(cx + size * 0.14, cy);
  ctx.lineTo(cx + size * 0.48, cy);
  ctx.stroke();
  ctx.restore();
}

function drawPowertrainInverterIcon(ctx, cx, cy, size, color) {
  const palette = canvasPalette();
  ctx.save();
  ctx.fillStyle = state.dark ? "#132031" : "#f0f3f8";
  ctx.strokeStyle = palette.ink;
  ctx.lineWidth = 1.4;
  ctx.fillRect(cx - size * 0.58, cy - size * 0.58, size * 1.16, size * 1.16);
  ctx.strokeRect(cx - size * 0.58, cy - size * 0.58, size * 1.16, size * 1.16);
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  ctx.moveTo(cx - size * 0.42, cy + size * 0.18);
  ctx.lineTo(cx - size * 0.14, cy - size * 0.2);
  ctx.lineTo(cx + size * 0.14, cy + size * 0.18);
  ctx.lineTo(cx + size * 0.42, cy - size * 0.2);
  ctx.stroke();
  drawCanvasText(ctx, "DC/AC", cx, cy + size * 0.45, {
    align: "center",
    size: Math.max(6, size * 0.22),
    weight: 800,
    color: palette.muted,
  });
  ctx.restore();
}

function drawPowertrainMotorIcon(ctx, cx, cy, size, color) {
  const palette = canvasPalette();
  ctx.save();
  ctx.fillStyle = state.dark ? "#271b26" : "#fbf0f6";
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(cx, cy, size * 0.56, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  drawCanvasText(ctx, "M", cx, cy + 1, {
    align: "center",
    size: Math.max(12, size * 0.58),
    weight: 860,
    color: palette.ink,
  });
  ctx.restore();
}

function drawPowertrainDifferentialIcon(ctx, cx, cy, size, color) {
  const palette = canvasPalette();
  ctx.save();
  ctx.fillStyle = state.dark ? "#241d28" : "#f4edf3";
  ctx.strokeStyle = palette.ink;
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.ellipse(cx, cy, size * 0.58, size * 0.44, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = state.dark ? "#242a35" : "#d2d7dc";
  ctx.beginPath();
  ctx.arc(cx, cy, size * 0.2, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  ctx.moveTo(cx - size * 0.42, cy);
  ctx.lineTo(cx + size * 0.42, cy);
  ctx.moveTo(cx, cy - size * 0.34);
  ctx.lineTo(cx, cy + size * 0.34);
  ctx.stroke();
  ctx.restore();
}

function drawPowertrainVcuIcon(ctx, cx, cy, size, color) {
  const palette = canvasPalette();
  const w = size * 1.34;
  const h = size * 0.92;
  ctx.save();
  ctx.fillStyle = state.dark ? "#2b2415" : "#fff7e8";
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.7;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(cx - w / 2, cy - h / 2, w, h, 5);
  else ctx.rect(cx - w / 2, cy - h / 2, w, h);
  ctx.fill();
  ctx.stroke();
  ctx.strokeStyle = colorWithAlpha(color, 0.78);
  ctx.lineWidth = 1.2;
  [-0.36, 0, 0.36].forEach((offset) => {
    ctx.beginPath();
    ctx.moveTo(cx - w / 2 - size * 0.12, cy + offset * h);
    ctx.lineTo(cx - w / 2, cy + offset * h);
    ctx.moveTo(cx + w / 2, cy + offset * h);
    ctx.lineTo(cx + w / 2 + size * 0.12, cy + offset * h);
    ctx.stroke();
  });
  drawCanvasText(ctx, "VCU", cx, cy + 1, {
    align: "center",
    size: Math.max(8, size * 0.28),
    weight: 860,
    color: palette.ink,
  });
  ctx.restore();
}

function powertrainTokens(data) {
  return powertrainProfile(data).components;
}

function powertrainProfile(data) {
  const implementations = availablePowertrains();
  const explicit = explicitPowertrainData(data);
  const rawName = String(data.vehicle?.name || "");
  const namePrefix = rawName.split("_", 1)[0];
  const explicitId = typeof explicit.implementation === "string" ? explicit.implementation : "";
  const id = explicitId || namePrefix || implementations[0]?.id || "EVBatInvMotDiff";
  const matched = implementations.find((item) => item.id === id) || implementations[0] || {};
  const components = Array.isArray(matched.components) && matched.components.length
    ? matched.components
    : ["Battery", "VCU", "Inverter", "Motor", "Differential"];
  return {
    id: matched.id || id,
    label: matched.label || humanizeToken(id),
    status: matched.status || "available",
    components,
  };
}

function explicitPowertrainData(data) {
  const powertrain = data.powertrain || data.drivetrain || {};
  return typeof powertrain === "object" && !Array.isArray(powertrain) && powertrain ? powertrain : {};
}

function drawTirePreview(ctx, width, height, data) {
  const palette = canvasPalette();
  state.tireSurfaceScene = null;
  drawPreviewGrid(ctx, width, height);
  if (state.tirePayload?.sides?.length && state.activeTireTab !== "load-maps") {
    drawTireSetupPreview(ctx, width, height, data);
    return;
  }
  if (!state.tirePayload?.sides?.length) {
    drawCanvasText(ctx, state.tirePayloadUpdating ? "Loading tire plots..." : "Tire plots unavailable. Check the selected tire files.", width / 2, height / 2, {
      align: "center", size: 16, color: palette.muted,
    });
    return;
  }

  const sides = state.tirePayload.sides.filter((side) => side.side === (state.activeTireAxle || "front"));
  const combined = state.tireFitSlip === "combined";
  const output = state.tireFitDirection;
  const moment = ["mx", "my", "mz"].includes(output);
  const lateral = output === "lateral" || output === "mx" || output === "mz";
  const surfaces = moment ? tireMomentSurfaces(sides, output, combined, palette)
    : combined
      ? (lateral ? combinedFySurfaces : combinedFxSurfaces)(sides, palette)
      : (lateral ? pureLateralLoadSurfaces : pureLongitudinalLoadSurfaces)(sides, palette);
  const symbol = moment ? `M${output[1]}` : lateral ? "Fy" : "Fx";
  const speed = moment ? ` · ${formatNumber(sides[0]?.curves?.moment_speed_mps)} m/s` : "";
  const title = `${humanizeToken(state.activeTireAxle || "front")} · ${combined ? "Combined" : "Pure"} ${symbol}${speed}`;
  const panel = drawTireSurfacePanel(
    ctx, 16, 16, width - 32, height - 32, title, surfaces,
    lateral ? "Slip angle (deg)" : "Slip ratio",
    combined ? (lateral ? "Slip ratio" : "Slip angle (deg)") : "Normal load (N)",
    `${symbol} (${moment ? "N m" : "N"})`,
    { emptyMessage: moment && sides[0]?.curves?.moment_error
      ? "Moment coefficients are missing or invalid in this tire file." : "No surface data" },
  );
  state.tireSurfaceScene = { panels: panel ? [panel] : [] };
}

function tireMomentSurfaces(sides, output, combined, palette) {
  const zKey = `${output}_nm`;
  const lateral = output !== "my";
  return sides.map((side) => {
    let gammaSurfaces = side.curves?.moments?.[output] || [];
    if (combined) {
      gammaSurfaces = (side.curves?.combined?.force_maps_by_gamma_fz || []).map((surface) => ({
        gamma_deg: surface.gamma_deg,
        rows: interpolateTireSurfaceRowsByFz(surface.maps, currentTireCombinedFz(), zKey) || [],
      }));
    }
    let rows = interpolateTireSurfaceRowsByGamma(gammaSurfaces, currentTireLoadCamberDeg(), zKey) || [];
    if (combined && lateral && rows.length) {
      rows = rows[0].points.map((point, index) => ({
        kappa: point.kappa, points: rows.map((row) => row.points[index]),
      }));
    }
    return {
      label: tireSurfaceLayerLabel(side.side), shortLabel: humanizeToken(side.side),
      color: tireSurfaceLayerColor(side.side, palette), dash: tireSurfaceLayerDash(side.side),
      rows, xKey: lateral ? "alpha_deg" : "kappa",
      yKey: combined ? (lateral ? "kappa" : "alpha_deg") : "fz_n", zKey,
    };
  });
}

function drawTirePreviewError(ctx, width, height, error, data) {
  const palette = canvasPalette();
  state.tireSurfaceScene = null;
  drawPreviewGrid(ctx, width, height);
  drawCanvasText(ctx, "Tires", 28, 30, { size: 18, weight: 780 });
  drawCanvasText(ctx, `${data.front?.tire?.template || "front tire"} / ${data.rear?.tire?.template || "rear tire"}`, 28, 52, {
    size: 12,
    weight: 650,
    color: palette.muted,
  });
  const panelW = Math.min(520, width - 56);
  const panelH = 118;
  const panelX = (width - panelW) / 2;
  const panelY = (height - panelH) / 2;
  drawPanel(ctx, panelX, panelY, panelW, panelH, colorWithAlpha(palette.amber, state.dark ? 0.14 : 0.1));
  drawCanvasText(ctx, "Tire preview did not redraw", panelX + 18, panelY + 30, {
    size: 15,
    weight: 780,
    color: palette.ink,
  });
  drawCanvasText(ctx, String(error?.message || error || "Unknown tire preview error"), panelX + 18, panelY + 58, {
    size: 11,
    weight: 650,
    color: palette.muted,
  });
  drawCanvasText(ctx, "The current form values are still preserved.", panelX + 18, panelY + 84, {
    size: 11,
    weight: 650,
    color: palette.muted,
  });
}

function drawTireSetupPreview(ctx, width, height, data) {
  drawTireStancePanel(ctx, 16, 16, width - 32, height - 32, data);
}

function pureLongitudinalLoadSurfaces(sides, palette) {
  return sides.map((side) => ({
    label: tireSurfaceLayerLabel(side.side),
    shortLabel: humanizeToken(side.side),
    color: tireSurfaceLayerColor(side.side, palette),
    dash: tireSurfaceLayerDash(side.side),
    rows: tirePureSurfaceRowsAtCamber(
      side,
      "longitudinal_by_gamma",
      "longitudinal_by_fz",
      side.curves?.pure?.longitudinal || side.curves?.longitudinal,
      "kappa",
      "fz_n",
      "fx_n",
      side.fz_n,
    ),
    zDomainValues: tireGammaSurfaceZDomainValues(side.curves?.pure?.longitudinal_by_gamma, "fx_n"),
    xKey: "kappa",
    yKey: "fz_n",
    zKey: "fx_n",
  }));
}

function pureLateralLoadSurfaces(sides, palette) {
  return sides.map((side) => ({
    label: tireSurfaceLayerLabel(side.side),
    shortLabel: humanizeToken(side.side),
    color: tireSurfaceLayerColor(side.side, palette),
    dash: tireSurfaceLayerDash(side.side),
    rows: tirePureSurfaceRowsAtCamber(
      side,
      "lateral_by_gamma",
      "lateral_by_fz",
      side.curves?.pure?.lateral || side.curves?.lateral,
      "alpha_deg",
      "fz_n",
      "fy_n",
      side.fz_n,
    ),
    zDomainValues: tireGammaSurfaceZDomainValues(side.curves?.pure?.lateral_by_gamma, "fy_n"),
    xKey: "alpha_deg",
    yKey: "fz_n",
    zKey: "fy_n",
  }));
}

function combinedFxSurfaces(sides, palette) {
  return sides.map((side) => ({
    label: tireSurfaceLayerLabel(side.side),
    shortLabel: humanizeToken(side.side),
    color: tireSurfaceLayerColor(side.side, palette),
    dash: tireSurfaceLayerDash(side.side),
    rows: tireCombinedSurfaceRowsAtFz(
      side,
      "fx_surfaces_by_fz",
      "fx_surface",
      "fx_by_alpha",
      "kappa",
      "alpha_deg",
      "fx_n",
    ),
    zDomainValues: [
      ...tireCombinedForceMapZDomainValues(side.curves?.combined?.force_maps_by_gamma_fz, "fx_n"),
      ...tireCombinedSurfaceZDomainValues(side.curves?.combined?.fx_surfaces_by_fz, "fx_n"),
    ],
    xKey: "kappa",
    yKey: "alpha_deg",
    zKey: "fx_n",
  }));
}

function combinedFySurfaces(sides, palette) {
  return sides.map((side) => ({
    label: tireSurfaceLayerLabel(side.side),
    shortLabel: humanizeToken(side.side),
    color: tireSurfaceLayerColor(side.side, palette),
    dash: tireSurfaceLayerDash(side.side),
    rows: tireCombinedSurfaceRowsAtFz(
      side,
      "fy_surfaces_by_fz",
      "fy_surface",
      "fy_by_kappa",
      "alpha_deg",
      "kappa",
      "fy_n",
    ),
    zDomainValues: [
      ...tireCombinedForceMapZDomainValues(side.curves?.combined?.force_maps_by_gamma_fz, "fy_n"),
      ...tireCombinedSurfaceZDomainValues(side.curves?.combined?.fy_surfaces_by_fz, "fy_n"),
    ],
    xKey: "alpha_deg",
    yKey: "kappa",
    zKey: "fy_n",
  }));
}

function tireSurfaceLayerLabel(side) {
  return `${humanizeToken(side)} tire`;
}

function tireSurfaceLayerColor(side, palette) {
  if (side === "front") return palette.tireFront;
  if (side === "rear") return palette.tireRear;
  return palette.amber;
}

function tireSurfaceLayerDash(side) {
  return side === "rear" ? [5, 4] : [];
}

function tireCombinedSurfaceRowsAtFz(side, loadSurfaceKey, baseSurfaceKey, fallbackRowsKey, xKey, yKey, zKey) {
  const combined = side.curves?.combined || {};
  const forceRows = tireCombinedForceMapRowsAtFzAndCamber(side);
  if (forceRows.length) {
    return zKey === "fy_n"
      ? fySurfaceRowsFromForceMapRows(forceRows)
      : fxSurfaceRowsFromForceMapRows(forceRows);
  }
  const rows = interpolateTireSurfaceRowsByFz(combined[loadSurfaceKey], currentTireCombinedFz(), zKey);
  if (rows) return rows;
  return surfaceRowsFromCombinedSurface(combined[baseSurfaceKey], combined[fallbackRowsKey], xKey, yKey, zKey);
}

function tirePureSurfaceRowsAtCamber(side, gammaKey, loadKey, fallbackPoints, xKey, yKey, zKey, fallbackLoad) {
  const pure = side.curves?.pure || {};
  const camberRows = interpolateTireSurfaceRowsByGamma(pure[gammaKey], currentTireLoadCamberDeg(), zKey);
  if (camberRows) return camberRows;
  return surfaceRowsFromLoadCurves(pure[loadKey], fallbackPoints, xKey, yKey, zKey, fallbackLoad);
}

function interpolateTireSurfaceRowsByGamma(gammaSurfaces, gammaDeg, zKey) {
  const surfaces = (gammaSurfaces || [])
    .map((surface) => ({
      gammaDeg: Number(surface.gamma_deg),
      rows: Array.isArray(surface.rows) ? surface.rows : [],
    }))
    .filter((surface) => Number.isFinite(surface.gammaDeg) && surface.rows.length)
    .sort((left, right) => left.gammaDeg - right.gammaDeg);
  if (!surfaces.length) return null;
  const gamma = Number(gammaDeg) || 0;
  if (gamma <= surfaces[0].gammaDeg) return cloneTireSurfaceRows(surfaces[0].rows, zKey);
  const last = surfaces[surfaces.length - 1];
  if (gamma >= last.gammaDeg) return cloneTireSurfaceRows(last.rows, zKey);
  const upperIndex = surfaces.findIndex((surface) => surface.gammaDeg >= gamma);
  const lower = surfaces[Math.max(0, upperIndex - 1)];
  const upper = surfaces[upperIndex];
  const span = upper.gammaDeg - lower.gammaDeg;
  if (Math.abs(span) <= 1e-9) return cloneTireSurfaceRows(lower.rows, zKey);
  return interpolateTireSurfaceRows(lower.rows, upper.rows, (gamma - lower.gammaDeg) / span, zKey);
}

function tireCombinedForceMapRowsAtFzAndCamber(side) {
  const gammaMaps = (side.curves?.combined?.force_maps_by_gamma_fz || [])
    .map((surface) => ({
      gammaDeg: Number(surface.gamma_deg),
      rows: tireForceMapRowsAtFz(surface.maps, currentTireCombinedFz()),
    }))
    .filter((surface) => Number.isFinite(surface.gammaDeg) && surface.rows.length)
    .sort((left, right) => left.gammaDeg - right.gammaDeg);
  if (!gammaMaps.length) return [];
  const gamma = currentTireLoadCamberDeg();
  if (gamma <= gammaMaps[0].gammaDeg) return cloneTireForceMapRows(gammaMaps[0].rows);
  const last = gammaMaps[gammaMaps.length - 1];
  if (gamma >= last.gammaDeg) return cloneTireForceMapRows(last.rows);
  const upperIndex = gammaMaps.findIndex((surface) => surface.gammaDeg >= gamma);
  const lower = gammaMaps[Math.max(0, upperIndex - 1)];
  const upper = gammaMaps[upperIndex];
  const span = upper.gammaDeg - lower.gammaDeg;
  if (Math.abs(span) <= 1e-9) return cloneTireForceMapRows(lower.rows);
  return interpolateTireForceMapRows(lower.rows, upper.rows, (gamma - lower.gammaDeg) / span);
}

function tireForceMapRowsAtFz(forceMaps, fz) {
  const maps = (forceMaps || [])
    .map((map) => ({
      fzN: Number(map.fz_n),
      rows: normalizeTireForceMapRows(map.rows, Number(map.fz_n) || fz),
    }))
    .filter((map) => Number.isFinite(map.fzN) && map.rows.length)
    .sort((left, right) => left.fzN - right.fzN);
  if (!maps.length) return [];
  const load = Number(fz) || maps[0].fzN;
  if (load <= maps[0].fzN) return cloneTireForceMapRows(maps[0].rows);
  const last = maps[maps.length - 1];
  if (load >= last.fzN) return cloneTireForceMapRows(last.rows);
  const upperIndex = maps.findIndex((map) => map.fzN >= load);
  const lower = maps[Math.max(0, upperIndex - 1)];
  const upper = maps[upperIndex];
  const span = upper.fzN - lower.fzN;
  if (Math.abs(span) <= 1e-9) return cloneTireForceMapRows(lower.rows);
  return interpolateTireForceMapRows(lower.rows, upper.rows, (load - lower.fzN) / span);
}

function fxSurfaceRowsFromForceMapRows(rows) {
  return rows.map((row) => ({
    alpha_deg: row.alphaDeg,
    points: (row.points || []).map((point) => ({
      alpha_deg: point.alphaDeg,
      kappa: point.kappa,
      fz_n: point.fzN,
      fx_n: point.fxN,
    })),
  }));
}

function fySurfaceRowsFromForceMapRows(rows) {
  const columnCount = finiteMax(rows.map((row) => row.points?.length || 0), 0);
  return Array.from({ length: columnCount }, (_item, columnIndex) => {
    const points = rows
      .map((row) => row.points?.[columnIndex])
      .filter(Boolean)
      .map((point) => ({
        alpha_deg: point.alphaDeg,
        kappa: point.kappa,
        fz_n: point.fzN,
        fy_n: point.fyN,
      }));
    return {
      kappa: points[0]?.kappa,
      points,
    };
  }).filter((row) => row.points.length);
}

function interpolateTireSurfaceRowsByFz(loadSurfaces, fz, zKey) {
  const surfaces = (loadSurfaces || [])
    .map((surface) => ({
      fz: Number(surface.fz_n),
      rows: Array.isArray(surface.rows) ? surface.rows : [],
    }))
    .filter((surface) => Number.isFinite(surface.fz) && surface.rows.length)
    .sort((left, right) => left.fz - right.fz);
  if (!surfaces.length) return null;
  if (fz <= surfaces[0].fz) return cloneTireSurfaceRows(surfaces[0].rows, zKey, surfaces[0].fz);
  const last = surfaces[surfaces.length - 1];
  if (fz >= last.fz) return cloneTireSurfaceRows(last.rows, zKey, last.fz);
  const upperIndex = surfaces.findIndex((surface) => surface.fz >= fz);
  const lower = surfaces[Math.max(0, upperIndex - 1)];
  const upper = surfaces[upperIndex];
  const span = upper.fz - lower.fz;
  if (Math.abs(span) <= 1e-9) return cloneTireSurfaceRows(lower.rows, zKey, lower.fz);
  const t = (fz - lower.fz) / span;
  return lower.rows.map((row, rowIndex) => {
    const upperRow = upper.rows[rowIndex] || row;
    const lowerPoints = Array.isArray(row.points) ? row.points : [];
    const upperPoints = Array.isArray(upperRow.points) ? upperRow.points : [];
    return {
      ...row,
      fz_n: fz,
      points: lowerPoints.map((point, pointIndex) => {
        const upperPoint = upperPoints[pointIndex] || point;
        const z0 = Number(point[zKey]);
        const z1 = Number(upperPoint[zKey]);
        return {
          ...point,
          fz_n: fz,
          [zKey]: Number.isFinite(z0) && Number.isFinite(z1) ? z0 + (z1 - z0) * t : point[zKey],
        };
      }),
    };
  });
}

function interpolateTireSurfaceRows(lowerRows, upperRows, t, zKey) {
  return lowerRows.map((row, rowIndex) => {
    const upperRow = upperRows[rowIndex] || row;
    const lowerPoints = Array.isArray(row.points) ? row.points : [];
    const upperPoints = Array.isArray(upperRow.points) ? upperRow.points : [];
    const rowFz = Number(row.fz_n ?? upperRow.fz_n);
    return {
      ...row,
      fz_n: rowFz,
      points: lowerPoints.map((point, pointIndex) => {
        const upperPoint = upperPoints[pointIndex] || point;
        const z0 = Number(point[zKey]);
        const z1 = Number(upperPoint[zKey]);
        return {
          ...point,
          fz_n: Number(point.fz_n ?? rowFz),
          [zKey]: Number.isFinite(z0) && Number.isFinite(z1) ? z0 + (z1 - z0) * t : point[zKey],
        };
      }),
    };
  });
}

function cloneTireSurfaceRows(rows, zKey, fz = null) {
  return rows.map((row) => ({
    ...row,
    fz_n: Number.isFinite(Number(fz)) ? Number(fz) : row.fz_n,
    points: (row.points || []).map((point) => ({
      ...point,
      fz_n: Number.isFinite(Number(fz)) ? Number(fz) : point.fz_n,
      [zKey]: point[zKey],
    })),
  }));
}

function tireCombinedSurfaceZDomainValues(loadSurfaces, zKey) {
  return (loadSurfaces || [])
    .flatMap((surface) => surface.rows || [])
    .flatMap((row) => row.points || [])
    .map((point) => Number(point[zKey]))
    .filter(Number.isFinite);
}

function tireCombinedForceMapZDomainValues(gammaSurfaces, zKey) {
  return (gammaSurfaces || [])
    .flatMap((surface) => surface.maps || [])
    .flatMap((map) => map.rows || [])
    .flatMap((row) => row.points || [])
    .map((point) => Number(point[zKey]))
    .filter(Number.isFinite);
}

function tireGammaSurfaceZDomainValues(gammaSurfaces, zKey) {
  return (gammaSurfaces || [])
    .flatMap((surface) => surface.rows || [])
    .flatMap((row) => row.points || [])
    .map((point) => Number(point[zKey]))
    .filter(Number.isFinite);
}

function surfaceRowsFromLoadCurves(rows, fallbackPoints, xKey, yKey, zKey, fallbackLoad) {
  if (Array.isArray(rows) && rows.length) return rows;
  const points = Array.isArray(fallbackPoints) ? fallbackPoints : [];
  const load = Number(fallbackLoad);
  if (!points.length || !Number.isFinite(load)) return [];
  return [{
    [yKey]: load,
    points: points.map((point) => ({ ...point, [yKey]: load, [zKey]: Number(point[zKey]) })),
  }];
}

function surfaceRowsFromCombinedSurface(surface, fallbackRows, xKey, yKey, zKey) {
  if (Array.isArray(surface?.rows) && surface.rows.length) return surface.rows;
  if (!Array.isArray(fallbackRows)) return [];
  return fallbackRows.map((row) => ({
    ...row,
    points: (row.points || []).map((point) => ({
      ...point,
      [yKey]: Number(point[yKey] ?? row[yKey]),
      [xKey]: Number(point[xKey]),
      [zKey]: Number(point[zKey]),
    })),
  }));
}

function drawTireSurfacePanel(ctx, x, y, width, height, title, surfaces, xLabel, yLabel, zLabel, options = {}) {
  const palette = canvasPalette();
  const panel = { title, bounds: { x, y, width, height } };
  drawPanel(ctx, x, y, width, height, palette.surface);
  drawCanvasText(ctx, fitCanvasText(ctx, title, Math.max(80, width - 58), { size: 13, weight: 780 }), x + 12, y + 17, { size: 13, weight: 780 });
  drawTireSurfaceDragIndicator(ctx, x + width - 24, y + 18);
  const usableSurfaces = (surfaces || [])
    .map((surface) => ({
      ...surface,
      rows: normalizeSurfaceRows(surface.rows, surface.xKey, surface.yKey, surface.zKey),
    }))
    .filter((surface) => surface.rows.length);
  if (!usableSurfaces.length) {
    drawCanvasText(ctx, options.emptyMessage || "No surface data", x + width / 2, y + height / 2, {
      align: "center",
      color: palette.muted,
    });
    return null;
  }
  drawTireSurfaceLegend(ctx, usableSurfaces, x + 12, y + 36, Math.max(80, width - 64));

  const xValues = [];
  const yValues = [];
  const zValues = [];
  usableSurfaces.forEach((surface) => {
    surface.rows.forEach((row) => {
      row.points.forEach((point) => {
        xValues.push(point.x);
        yValues.push(point.y);
        zValues.push(point.z);
      });
    });
    if (Array.isArray(surface.zDomainValues)) {
      surface.zDomainValues.forEach((value) => zValues.push(value));
    }
  });
  const xDomain = plotDomain(xValues, { padFraction: 0.02 });
  const yDomain = plotDomain(yValues, { padFraction: 0.02 });
  const zDomain = plotDomain(zValues, { includeZero: true, padFraction: 0.08 });
  const plot = {
    x: x + 42,
    y: y + 50,
    width: Math.max(84, width - 62),
    height: Math.max(72, height - 84),
  };
  panel.plot = plot;
  const project = tireSurfaceProjector(plot, xDomain, yDomain, zDomain);

  ctx.save();
  clipTireSurfacePlot(ctx, plot);
  usableSurfaces.forEach((surface, surfaceIndex) => {
    drawTireSurfaceWireframe(ctx, surface, project, surfaceIndex);
  });
  drawTireSurfaceAxes(ctx, project, xDomain, yDomain, zDomain, { x: xLabel, y: yLabel, z: zLabel });
  ctx.restore();
  drawTireSurfacePlotFrame(ctx, plot);
  drawCanvasText(ctx, `${formatNumber(zDomain[0])} to ${formatNumber(zDomain[1])}`, x + width - 12, y + height - 30, {
    size: 10,
    weight: 650,
    align: "right",
    color: palette.muted,
  });
  return panel;
}

function drawTireSurfaceLegend(ctx, surfaces, x, y, maxWidth) {
  const palette = canvasPalette();
  const items = surfaces.slice(0, 4);
  if (!items.length) return;
  ctx.save();
  ctx.font = "760 10px Inter, sans-serif";
  const swatchW = 18;
  const labelGap = 6;
  const itemGap = 16;
  const itemWidth = (surface, useShortLabel = false) => {
    const label = String((useShortLabel && surface.shortLabel) || surface.label || "");
    return swatchW + labelGap + ctx.measureText(label).width;
  };
  const fullWidth = items.reduce((total, surface, index) => (
    total + itemWidth(surface) + (index ? itemGap : 0)
  ), 0);
  const useShortLabels = fullWidth > maxWidth;
  let cursorX = x;
  items.forEach((surface, index) => {
    const label = String((useShortLabels && surface.shortLabel) || surface.label || `Layer ${index + 1}`);
    const width = swatchW + labelGap + ctx.measureText(label).width;
    if (cursorX + width > x + maxWidth && cursorX > x) return;
    ctx.strokeStyle = surface.color || palette.blue;
    ctx.lineWidth = 3.4;
    ctx.lineCap = "round";
    ctx.setLineDash(surface.dash || []);
    ctx.beginPath();
    ctx.moveTo(cursorX, y);
    ctx.lineTo(cursorX + swatchW, y);
    ctx.stroke();
    ctx.setLineDash([]);
    drawCanvasText(ctx, label, cursorX + swatchW + labelGap, y, {
      size: 10,
      weight: 760,
      color: palette.ink,
    });
    cursorX += width + itemGap;
  });
  ctx.restore();
}

function normalizeSurfaceRows(rows, xKey, yKey, zKey) {
  if (!Array.isArray(rows)) return [];
  return rows
    .map((row) => ({
      points: (row.points || [])
        .map((point) => ({
          x: Number(point[xKey]),
          y: Number(point[yKey] ?? row[yKey]),
          z: Number(point[zKey]),
        }))
        .filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y) && Number.isFinite(point.z)),
    }))
    .filter((row) => row.points.length);
}

function tireSurfaceProjector(plot, xDomain, yDomain, zDomain) {
  const panLimit = tireSurfacePanLimit(plot);
  const center = {
    x: plot.x + plot.width * 0.5 + clamp(state.tireSurfacePanX, -panLimit.x, panLimit.x),
    y: plot.y + plot.height * 0.64 + clamp(state.tireSurfacePanY, -panLimit.y, panLimit.y),
  };
  const scale = Math.min(plot.width * 0.58, plot.height * 0.62) * state.tireSurfaceZoom;
  const yawCos = Math.cos(state.tireSurfaceYaw);
  const yawSin = Math.sin(state.tireSurfaceYaw);
  const pitchCos = Math.cos(state.tireSurfacePitch);
  const pitchSin = Math.sin(state.tireSurfacePitch);
  const xSpan = Math.max(1e-9, xDomain[1] - xDomain[0]);
  const ySpan = Math.max(1e-9, yDomain[1] - yDomain[0]);
  const zSpan = Math.max(1e-9, zDomain[1] - zDomain[0]);
  return (point) => {
    const nx = (point.x - xDomain[0]) / xSpan;
    const ny = (point.y - yDomain[0]) / ySpan;
    const nz = (point.z - zDomain[0]) / zSpan;
    const localX = (nx - 0.5) * 1.18;
    const localY = (ny - 0.5) * 0.96;
    const localZ = nz * 0.9;
    const yawX = localX * yawCos - localY * yawSin;
    const yawY = localX * yawSin + localY * yawCos;
    const pitchY = yawY * pitchCos - localZ * pitchSin;
    return {
      x: center.x + yawX * scale,
      y: center.y + pitchY * scale,
    };
  };
}

function clipTireSurfacePlot(ctx, plot) {
  ctx.beginPath();
  ctx.rect(plot.x, plot.y, plot.width, plot.height);
  ctx.clip();
}

function drawTireSurfacePlotFrame(ctx, plot) {
  const palette = canvasPalette();
  ctx.save();
  ctx.strokeStyle = colorWithAlpha(palette.line, state.dark ? 0.38 : 0.5);
  ctx.lineWidth = 1;
  ctx.strokeRect(plot.x + 0.5, plot.y + 0.5, plot.width - 1, plot.height - 1);
  ctx.restore();
}

function drawTireSurfaceAxes(ctx, project, xDomain, yDomain, zDomain, labels) {
  const palette = canvasPalette();
  const origin = {
    x: surfaceOriginValue(xDomain),
    y: surfaceOriginValue(yDomain),
    z: surfaceOriginValue(zDomain),
  };
  const planeCorners = [
    project({ x: xDomain[0], y: yDomain[0], z: origin.z }),
    project({ x: xDomain[1], y: yDomain[0], z: origin.z }),
    project({ x: xDomain[1], y: yDomain[1], z: origin.z }),
    project({ x: xDomain[0], y: yDomain[1], z: origin.z }),
  ];
  ctx.strokeStyle = colorWithAlpha(palette.line, state.dark ? 0.24 : 0.36);
  ctx.lineWidth = 1;
  ctx.beginPath();
  planeCorners.forEach((corner, index) => {
    if (index === 0) ctx.moveTo(corner.x, corner.y);
    else ctx.lineTo(corner.x, corner.y);
  });
  ctx.closePath();
  ctx.stroke();
  for (let index = 1; index < 4; index += 1) {
    const t = index / 4;
    const xGrid = xDomain[0] + (xDomain[1] - xDomain[0]) * t;
    const yGrid = yDomain[0] + (yDomain[1] - yDomain[0]) * t;
    const xa = project({ x: xGrid, y: yDomain[0], z: origin.z });
    const xb = project({ x: xGrid, y: yDomain[1], z: origin.z });
    const ya = project({ x: xDomain[0], y: yGrid, z: origin.z });
    const yb = project({ x: xDomain[1], y: yGrid, z: origin.z });
    ctx.strokeStyle = colorWithAlpha(palette.line, state.dark ? 0.24 : 0.42);
    ctx.beginPath();
    ctx.moveTo(xa.x, xa.y);
    ctx.lineTo(xb.x, xb.y);
    ctx.moveTo(ya.x, ya.y);
    ctx.lineTo(yb.x, yb.y);
    ctx.stroke();
  }
  const x0 = project({ x: xDomain[0], y: origin.y, z: origin.z });
  const x1 = project({ x: xDomain[1], y: origin.y, z: origin.z });
  const y0 = project({ x: origin.x, y: yDomain[0], z: origin.z });
  const y1 = project({ x: origin.x, y: yDomain[1], z: origin.z });
  const z0 = project({ x: origin.x, y: origin.y, z: zDomain[0] });
  const z1 = project({ x: origin.x, y: origin.y, z: zDomain[1] });
  ctx.strokeStyle = colorWithAlpha(palette.muted, state.dark ? 0.72 : 0.78);
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.moveTo(x0.x, x0.y);
  ctx.lineTo(x1.x, x1.y);
  ctx.moveTo(y0.x, y0.y);
  ctx.lineTo(y1.x, y1.y);
  ctx.moveTo(z0.x, z0.y);
  ctx.lineTo(z1.x, z1.y);
  ctx.stroke();

  drawSurfaceAxisLabel(ctx, labels.x, x1, axisLabelOffset(x0, x1, 13));
  drawSurfaceAxisLabel(ctx, labels.y, y1, axisLabelOffset(y0, y1, -13));
  drawSurfaceAxisLabel(ctx, labels.z, z1, { dx: 0, dy: -12 }, "center");
}

function surfaceOriginValue(domain) {
  if (domain[0] <= 0 && domain[1] >= 0) return 0;
  return Math.abs(domain[0]) < Math.abs(domain[1]) ? domain[0] : domain[1];
}

function axisLabelOffset(start, end, distance) {
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  const length = Math.max(1e-9, Math.hypot(dx, dy));
  return {
    dx: (-dy / length) * distance,
    dy: (dx / length) * distance,
  };
}

function drawSurfaceAxisLabel(ctx, label, point, { dx = 0, dy = 0 } = {}, align = "left") {
  const palette = canvasPalette();
  const text = String(label || "");
  if (!text) return;
  ctx.save();
  ctx.font = "760 9px Inter, sans-serif";
  const textWidth = ctx.measureText(text).width;
  const padX = 5;
  const boxW = textWidth + padX * 2;
  const boxH = 16;
  const x = align === "center"
    ? point.x + dx - boxW / 2
    : align === "right"
      ? point.x + dx - boxW
      : point.x + dx;
  const y = point.y + dy - boxH / 2;
  ctx.fillStyle = colorWithAlpha(palette.surface, state.dark ? 0.88 : 0.92);
  ctx.strokeStyle = colorWithAlpha(palette.line, state.dark ? 0.62 : 0.72);
  ctx.lineWidth = 1;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(x, y, boxW, boxH, 4);
  else ctx.rect(x, y, boxW, boxH);
  ctx.fill();
  ctx.stroke();
  ctx.restore();
  drawCanvasText(ctx, text, x + padX, y + boxH / 2, {
    size: 9,
    weight: 760,
    color: palette.muted,
  });
}

function drawTireSurfaceDragIndicator(ctx, x, y) {
  const palette = canvasPalette();
  ctx.save();
  ctx.strokeStyle = colorWithAlpha(palette.muted, state.dark ? 0.72 : 0.82);
  ctx.fillStyle = colorWithAlpha(palette.muted, state.dark ? 0.72 : 0.82);
  ctx.lineWidth = 1.4;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.arc(x, y, 8, -0.25 * Math.PI, 1.25 * Math.PI);
  ctx.stroke();
  const arrow = projectArrowHead(x - 5.7, y + 5.7, -0.2);
  ctx.beginPath();
  ctx.moveTo(arrow.tip.x, arrow.tip.y);
  ctx.lineTo(arrow.left.x, arrow.left.y);
  ctx.moveTo(arrow.tip.x, arrow.tip.y);
  ctx.lineTo(arrow.right.x, arrow.right.y);
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(x, y, 2.1, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

function projectArrowHead(x, y, angle) {
  const size = 4;
  return {
    tip: { x, y },
    left: { x: x + Math.cos(angle + 2.4) * size, y: y + Math.sin(angle + 2.4) * size },
    right: { x: x + Math.cos(angle - 2.4) * size, y: y + Math.sin(angle - 2.4) * size },
  };
}

function drawTireSurfaceWireframe(ctx, surface, project, surfaceIndex) {
  const color = surface.color || canvasPalette().blue;
  const rows = (surface.rows || []).filter((row) => Array.isArray(row.points) && row.points.length);
  if (!rows.length) return;
  const rowStep = Math.max(1, Math.floor(rows.length / 9));
  const columnCount = finiteMax(rows.map((row) => row.points.length), 0);
  if (!Number.isFinite(columnCount) || columnCount <= 0) return;
  const columnStep = Math.max(1, Math.floor(columnCount / 9));
  ctx.save();
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.lineWidth = surfaceIndex === 0 ? 1.7 : 1.55;
  ctx.strokeStyle = colorWithAlpha(color, 0.82);
  ctx.setLineDash(surface.dash || []);
  rows.forEach((row, index) => {
    if (index % rowStep !== 0 && index !== rows.length - 1) return;
    drawProjectedPolyline(ctx, row.points.map(project));
  });
  for (let column = 0; column < columnCount; column += columnStep) {
    const projected = rows
      .map((row) => row.points[column])
      .filter(Boolean)
      .map(project);
    drawProjectedPolyline(ctx, projected);
  }
  ctx.restore();
}

function drawProjectedPolyline(ctx, points) {
  if (points.length < 2) return;
  ctx.beginPath();
  points.forEach((point, index) => {
    if (index === 0) ctx.moveTo(point.x, point.y);
    else ctx.lineTo(point.x, point.y);
  });
  ctx.stroke();
}

function drawTireStancePanel(ctx, x, y, width, height, data) {
  const palette = canvasPalette();
  const axle = state.activeTireAxle || "front";
  const corner = tireSetupCorners(data).find((item) => item.axle === axle && item.side === "left");
  const maxForce = Math.max(100, ...[corner.fxPeakN, corner.fyPeakN, corner.forceMapMaxN]
    .map(Number).filter((value) => Number.isFinite(value) && value > 0));
  drawPanel(ctx, x, y, width, height, palette.surface);
  drawCanvasText(ctx, `${humanizeToken(axle)} friction ellipse`, x + 14, y + 18, { size: 13, weight: 780 });
  drawCanvasText(ctx, `Fz ${formatNumber(corner.fzN)} (N)`, x + width - 14, y + 18, {
    size: 11, align: "right", color: palette.muted,
  });
  const radius = Math.max(1, Math.min((width - 96) / 2, (height - 120) / 2));
  drawTireFrictionEllipse(ctx, corner, x + width / 2, y + height / 2, radius, maxForce);
  drawTireForceMapLegend(ctx, x + 14, y + height - 30, corner.color);
  drawCanvasText(ctx, `Scale ${formatNumber(maxForce)} (N)`, x + width - 14, y + height - 16, {
    size: 11, align: "right", color: palette.muted,
  });
}

function tireSetupCorners(data) {
  const evalByAxle = new Map((state.tirePayload?.sides || []).map((side) => [side.side, side]));
  return [
    { id: "FL", label: "Front left", axle: "front", side: "left" },
    { id: "FR", label: "Front right", axle: "front", side: "right" },
    { id: "RL", label: "Rear left", axle: "rear", side: "left" },
    { id: "RR", label: "Rear right", axle: "rear", side: "right" },
  ].map((spec) => {
    const axle = data?.[spec.axle] || {};
    const wheel = axle.wheel || {};
    const evalSide = evalByAxle.get(spec.axle) || {};
    const toeDeg = Number(wheel.toe_deg || 0);
    const inclinationDeg = Number(wheel.camber_deg || 0);
    const alphaOffsetDeg = cornerAlphaOffsetDeg(toeDeg, spec.side);
    const recordInclinationDeg = spec.side === "right" ? -inclinationDeg : inclinationDeg;
    const forceMap = tireSetupForceMap(evalSide, recordInclinationDeg, alphaOffsetDeg);
    const camberOnlyMap = tireSetupForceMap(evalSide, recordInclinationDeg, 0);
    const fzN = forceMap.fzN;
    return {
      ...spec,
      color: spec.axle === "front" ? canvasPalette().tireFront : canvasPalette().tireRear,
      template: axle.tire?.template || evalSide.template || "unassigned",
      radiusM: Number(wheel.radius_m || evalSide.metadata?.unloaded_radius_m || 0),
      fzN,
      forceMapRows: forceMap.rows,
      forceMapMaxN: forceMap.maxForceN,
      muX: forceMap.muX,
      muY: forceMap.muY,
      fxPeakN: forceMap.fxPeakN,
      fyPeakN: forceMap.fyPeakN,
      zeroForcePoint: forceMap.zeroPoint,
      zeroFxN: forceMap.zeroFxN,
      zeroFyN: forceMap.zeroFyN,
      camberFyN: camberOnlyMap.zeroFyN,
      camberThrustEnabled: Boolean(evalSide.metadata?.camber_thrust?.enabled),
      alphaOffsetDeg,
      inclinationDeg,
      recordInclinationDeg,
    };
  });
}

function tireSetupLoad(evalSide) {
  const values = [
    evalSide?.fz_n,
    evalSide?.metadata?.fznom_n,
    evalSide?.metadata?.fzmax_n,
  ].map(Number).filter((value) => Number.isFinite(value) && value > 0);
  return values[0] || 1;
}

function positiveFiniteOr(value, fallback) {
  const numeric = Number(value);
  return Number.isFinite(numeric) && numeric > 0 ? numeric : fallback;
}

function tireSetupForceMap(evalSide, gammaDeg = 0, alphaOffsetDeg = 0) {
  const nominalLoad = positiveFiniteOr(evalSide?.metadata?.fznom_n, tireSetupLoad(evalSide));
  const combined = evalSide?.curves?.combined || {};
  const gammaRows = tireForceMapRowsForGamma(combined, gammaDeg, nominalLoad);
  if (gammaRows.length) return summarizeTireForceMap(shiftTireForceMapAlpha(gammaRows, alphaOffsetDeg), nominalLoad);

  const directMap = combined.force_map_nominal || {};
  const directRows = normalizeTireForceMapRows(directMap.rows, Number(directMap.fz_n) || nominalLoad);
  if (directRows.length) {
    return summarizeTireForceMap(
      shiftTireForceMapAlpha(directRows, alphaOffsetDeg),
      Number(directMap.fz_n) || nominalLoad,
    );
  }

  const fxRows = interpolateTireSurfaceRowsByFz(combined.fx_surfaces_by_fz, nominalLoad, "fx_n")
    || combined.fx_surface?.rows
    || [];
  const fyRows = interpolateTireSurfaceRowsByFz(combined.fy_surfaces_by_fz, nominalLoad, "fy_n")
    || combined.fy_surface?.rows
    || [];
  const combinedRows = forceMapRowsFromFxFySurfaces(fxRows, fyRows, nominalLoad);
  if (combinedRows.length) {
    return summarizeTireForceMap(shiftTireForceMapAlpha(combinedRows, alphaOffsetDeg), nominalLoad);
  }

  const fallbackRows = forceMapRowsFromPureCurves(evalSide, nominalLoad);
  return summarizeTireForceMap(shiftTireForceMapAlpha(fallbackRows, alphaOffsetDeg), nominalLoad);
}

function tireForceMapRowsForGamma(combined, gammaDeg, nominalLoad) {
  const maps = (combined.force_maps_by_gamma || [])
    .map((map) => ({
      gammaDeg: Number(map.gamma_deg),
      fzN: Number(map.fz_n) || nominalLoad,
      rows: normalizeTireForceMapRows(map.rows, Number(map.fz_n) || nominalLoad),
    }))
    .filter((map) => Number.isFinite(map.gammaDeg) && map.rows.length)
    .sort((left, right) => left.gammaDeg - right.gammaDeg);
  if (!maps.length) return [];
  const gamma = Number(gammaDeg) || 0;
  if (gamma <= maps[0].gammaDeg) return cloneTireForceMapRows(maps[0].rows);
  const last = maps[maps.length - 1];
  if (gamma >= last.gammaDeg) return cloneTireForceMapRows(last.rows);
  const upperIndex = maps.findIndex((map) => map.gammaDeg >= gamma);
  const lower = maps[Math.max(0, upperIndex - 1)];
  const upper = maps[upperIndex];
  const span = upper.gammaDeg - lower.gammaDeg;
  if (Math.abs(span) <= 1e-9) return cloneTireForceMapRows(lower.rows);
  const t = (gamma - lower.gammaDeg) / span;
  return interpolateTireForceMapRows(lower.rows, upper.rows, t);
}

function interpolateTireForceMapRows(lowerRows, upperRows, t) {
  return lowerRows.map((row, rowIndex) => {
    const upperRow = upperRows[rowIndex] || row;
    return {
      alphaDeg: row.alphaDeg,
      points: (row.points || []).map((point, pointIndex) => {
        const upperPoint = upperRow.points?.[pointIndex] || point;
        const fx0 = Number(point.fxN);
        const fx1 = Number(upperPoint.fxN);
        const fy0 = Number(point.fyN);
        const fy1 = Number(upperPoint.fyN);
        const fz0 = Number(point.fzN);
        const fz1 = Number(upperPoint.fzN);
        return {
          ...point,
          fzN: Number.isFinite(fz0) && Number.isFinite(fz1) ? fz0 + (fz1 - fz0) * t : point.fzN,
          fxN: Number.isFinite(fx0) && Number.isFinite(fx1) ? fx0 + (fx1 - fx0) * t : point.fxN,
          fyN: Number.isFinite(fy0) && Number.isFinite(fy1) ? fy0 + (fy1 - fy0) * t : point.fyN,
        };
      }),
    };
  });
}

function cloneTireForceMapRows(rows) {
  return rows.map((row) => ({
    ...row,
    points: (row.points || []).map((point) => ({ ...point })),
  }));
}

function shiftTireForceMapAlpha(rows, alphaOffsetDeg) {
  const offset = Number(alphaOffsetDeg) || 0;
  if (!rows.length || Math.abs(offset) < 1e-9) return cloneTireForceMapRows(rows);
  const sorted = cloneTireForceMapRows(rows).sort((left, right) => left.alphaDeg - right.alphaDeg);
  return sorted.map((row) => {
    const tireAlphaDeg = row.alphaDeg + offset;
    const shifted = interpolateTireForceMapAtAlpha(sorted, tireAlphaDeg);
    return {
      alphaDeg: row.alphaDeg,
      tireAlphaDeg,
      points: shifted.points.map((point) => ({
        ...point,
        alphaDeg: row.alphaDeg,
        tireAlphaDeg,
      })),
    };
  });
}

function interpolateTireForceMapAtAlpha(rows, alphaDeg) {
  if (alphaDeg <= rows[0].alphaDeg) return cloneTireForceMapRow(rows[0]);
  const last = rows[rows.length - 1];
  if (alphaDeg >= last.alphaDeg) return cloneTireForceMapRow(last);
  const upperIndex = rows.findIndex((row) => row.alphaDeg >= alphaDeg);
  const lower = rows[Math.max(0, upperIndex - 1)];
  const upper = rows[upperIndex];
  const span = upper.alphaDeg - lower.alphaDeg;
  if (Math.abs(span) <= 1e-9) return cloneTireForceMapRow(lower);
  const t = (alphaDeg - lower.alphaDeg) / span;
  return interpolateTireForceMapRows([lower], [upper], t)[0];
}

function cloneTireForceMapRow(row) {
  return {
    ...row,
    points: (row.points || []).map((point) => ({ ...point })),
  };
}

function normalizeTireForceMapRows(rows, fzN) {
  if (!Array.isArray(rows)) return [];
  return rows
    .map((row) => {
      const alphaDeg = Number(row.alpha_deg);
      return {
        alphaDeg,
        points: (row.points || [])
          .map((point) => ({
            alphaDeg: Number(point.alpha_deg ?? alphaDeg),
            kappa: Number(point.kappa),
            fzN: Number(point.fz_n ?? fzN),
            fxN: Number(point.fx_n),
            fyN: Number(point.fy_n),
          }))
          .filter((point) => (
            Number.isFinite(point.alphaDeg)
            && Number.isFinite(point.kappa)
            && Number.isFinite(point.fxN)
            && Number.isFinite(point.fyN)
          )),
      };
    })
    .filter((row) => Number.isFinite(row.alphaDeg) && row.points.length);
}

function forceMapRowsFromFxFySurfaces(fxRows, fyRows, fzN) {
  const fyBySlip = new Map();
  (fyRows || []).forEach((row) => {
    const kappa = Number(row.kappa ?? row.points?.[0]?.kappa);
    (row.points || []).forEach((point) => {
      const alphaDeg = Number(point.alpha_deg);
      const pointKappa = Number(point.kappa ?? kappa);
      const fyN = Number(point.fy_n);
      if (Number.isFinite(alphaDeg) && Number.isFinite(pointKappa) && Number.isFinite(fyN)) {
        fyBySlip.set(tireForceMapKey(alphaDeg, pointKappa), fyN);
      }
    });
  });
  return (fxRows || [])
    .map((row) => {
      const alphaDeg = Number(row.alpha_deg ?? row.points?.[0]?.alpha_deg);
      return {
        alphaDeg,
        points: (row.points || [])
          .map((point) => {
            const pointAlphaDeg = Number(point.alpha_deg ?? alphaDeg);
            const kappa = Number(point.kappa);
            const fxN = Number(point.fx_n);
            const fyN = fyBySlip.get(tireForceMapKey(pointAlphaDeg, kappa));
            return {
              alphaDeg: pointAlphaDeg,
              kappa,
              fzN,
              fxN,
              fyN,
            };
          })
          .filter((point) => (
            Number.isFinite(point.alphaDeg)
            && Number.isFinite(point.kappa)
            && Number.isFinite(point.fxN)
            && Number.isFinite(point.fyN)
          )),
      };
    })
    .filter((row) => Number.isFinite(row.alphaDeg) && row.points.length);
}

function tireForceMapKey(alphaDeg, kappa) {
  return `${Number(alphaDeg).toFixed(6)}:${Number(kappa).toFixed(6)}`;
}

function forceMapRowsFromPureCurves(evalSide, fzN) {
  const longitudinal = Array.isArray(evalSide?.curves?.longitudinal) ? evalSide.curves.longitudinal : [];
  const lateral = Array.isArray(evalSide?.curves?.lateral) ? evalSide.curves.lateral : [];
  const fyByAlpha = new Map(lateral.map((point) => [Number(point.alpha_deg).toFixed(6), Number(point.fy_n)]));
  return lateral.map((latPoint) => {
    const alphaDeg = Number(latPoint.alpha_deg);
    const fyN = Number(latPoint.fy_n);
    return {
      alphaDeg,
      points: longitudinal.map((longPoint) => ({
        alphaDeg,
        kappa: Number(longPoint.kappa),
        fzN,
        fxN: Number(longPoint.fx_n),
        fyN: Number.isFinite(fyN) ? fyN : fyByAlpha.get(alphaDeg.toFixed(6)),
      })).filter((point) => (
        Number.isFinite(point.alphaDeg)
        && Number.isFinite(point.kappa)
        && Number.isFinite(point.fxN)
        && Number.isFinite(point.fyN)
      )),
    };
  }).filter((row) => Number.isFinite(row.alphaDeg) && row.points.length);
}

function summarizeTireForceMap(rows, fzN) {
  let fxPeakN = 0;
  let fyPeakN = 0;
  (rows || []).forEach((row) => {
    (row.points || []).forEach((point) => {
      const fx = Math.abs(Number(point.fxN));
      const fy = Math.abs(Number(point.fyN));
      if (Number.isFinite(fx)) fxPeakN = Math.max(fxPeakN, fx);
      if (Number.isFinite(fy)) fyPeakN = Math.max(fyPeakN, fy);
    });
  });
  const load = positiveFiniteOr(fzN, 1);
  const zeroPoint = tireForceMapPointAt(rows, 0, 0) || { alphaDeg: 0, kappa: 0, fxN: 0, fyN: 0 };
  return {
    rows,
    fzN: load,
    fxPeakN,
    fyPeakN,
    maxForceN: Math.max(100, fxPeakN, fyPeakN),
    muX: fxPeakN / load,
    muY: fyPeakN / load,
    zeroPoint,
    zeroFxN: Number(zeroPoint.fxN) || 0,
    zeroFyN: Number(zeroPoint.fyN) || 0,
  };
}

function tireForceMapPointAt(rows, alphaDeg, kappa) {
  if (!Array.isArray(rows) || !rows.length) return null;
  const sorted = cloneTireForceMapRows(rows).sort((left, right) => left.alphaDeg - right.alphaDeg);
  const alpha = Number(alphaDeg) || 0;
  let row;
  if (alpha <= sorted[0].alphaDeg) row = sorted[0];
  else if (alpha >= sorted[sorted.length - 1].alphaDeg) row = sorted[sorted.length - 1];
  else {
    const upperIndex = sorted.findIndex((item) => item.alphaDeg >= alpha);
    const lower = sorted[Math.max(0, upperIndex - 1)];
    const upper = sorted[upperIndex];
    const span = upper.alphaDeg - lower.alphaDeg;
    const t = Math.abs(span) <= 1e-9 ? 0 : (alpha - lower.alphaDeg) / span;
    row = interpolateTireForceMapRows([lower], [upper], t)[0];
  }
  return tireForceMapPointAtKappa(row.points || [], kappa);
}

function tireForceMapPointAtKappa(points, kappa) {
  const sorted = (points || [])
    .map((point) => ({ ...point, kappa: Number(point.kappa), fxN: Number(point.fxN), fyN: Number(point.fyN) }))
    .filter((point) => Number.isFinite(point.kappa) && Number.isFinite(point.fxN) && Number.isFinite(point.fyN))
    .sort((left, right) => left.kappa - right.kappa);
  if (!sorted.length) return null;
  const slip = Number(kappa) || 0;
  if (slip <= sorted[0].kappa) return sorted[0];
  const last = sorted[sorted.length - 1];
  if (slip >= last.kappa) return last;
  const upperIndex = sorted.findIndex((point) => point.kappa >= slip);
  const lower = sorted[Math.max(0, upperIndex - 1)];
  const upper = sorted[upperIndex];
  const span = upper.kappa - lower.kappa;
  const t = Math.abs(span) <= 1e-9 ? 0 : (slip - lower.kappa) / span;
  return {
    ...lower,
    kappa: slip,
    fxN: lower.fxN + (upper.fxN - lower.fxN) * t,
    fyN: lower.fyN + (upper.fyN - lower.fyN) * t,
  };
}

function cornerAlphaOffsetDeg(toeDeg, side) {
  const numeric = Number(toeDeg) || 0;
  return side === "right" ? -numeric : numeric;
}

function drawTireFrictionEllipse(ctx, corner, cx, cy, maxRadius, maxForce) {
  const palette = canvasPalette();
  const accent = corner.color || palette.blue;
  const rows = Array.isArray(corner.forceMapRows) ? corner.forceMapRows : [];
  const project = (point) => ({
    x: cx + (Number(point.fyN) / Math.max(1e-8, maxForce)) * maxRadius,
    y: cy - (Number(point.fxN) / Math.max(1e-8, maxForce)) * maxRadius,
  });
  ctx.save();
  ctx.strokeStyle = colorWithAlpha(palette.line, state.dark ? 0.66 : 0.78);
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(cx - maxRadius - 6, cy);
  ctx.lineTo(cx + maxRadius + 6, cy);
  ctx.moveTo(cx, cy + maxRadius + 6);
  ctx.lineTo(cx, cy - maxRadius - 6);
  ctx.stroke();
  drawTireForceMapIsolines(ctx, rows, project, accent);
  ctx.restore();
  if (maxRadius >= 24) {
    drawCanvasText(ctx, "Fy", cx + maxRadius + 9, cy, {
      size: 9,
      weight: 760,
      color: palette.muted,
    });
    drawCanvasText(ctx, "Fx", cx, cy - maxRadius - 13, {
      size: 9,
      weight: 760,
      align: "center",
      color: palette.muted,
    });
  }
}

function drawTireForceMapIsolines(ctx, rows, project, color) {
  const usableRows = (rows || []).filter((row) => Array.isArray(row.points) && row.points.length);
  if (!usableRows.length) return;
  const palette = canvasPalette();
  const rowIndexes = tireForceMapIsolineIndexes(usableRows.length, 13);
  const columnCount = finiteMax(usableRows.map((row) => row.points.length), 0);
  if (!Number.isFinite(columnCount) || columnCount <= 0) return;
  const columnIndexes = tireForceMapIsolineIndexes(columnCount, 13);
  const majorRowStep = Math.max(1, Math.floor(usableRows.length / 6));
  const majorColumnStep = Math.max(1, Math.floor(columnCount / 6));
  ctx.save();
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  rowIndexes.forEach((rowIndex) => {
    const row = usableRows[rowIndex];
    const isZeroAlpha = Math.abs(Number(row.alphaDeg)) < 1e-6;
    const isMajor = rowIndex % majorRowStep === 0 || rowIndex === usableRows.length - 1;
    ctx.strokeStyle = colorWithAlpha(color, isZeroAlpha ? 0.95 : isMajor ? 0.38 : 0.18);
    ctx.lineWidth = isZeroAlpha ? 2.1 : isMajor ? 1.15 : 0.7;
    ctx.setLineDash([]);
    drawProjectedPolyline(ctx, row.points.map(project));
  });
  columnIndexes.forEach((columnIndex) => {
    const points = usableRows.map((row) => row.points[columnIndex]).filter(Boolean);
    const kappa = Number(points[0]?.kappa);
    const isZeroKappa = Math.abs(kappa) < 1e-6;
    const isMajor = columnIndex % majorColumnStep === 0 || columnIndex === columnCount - 1;
    ctx.strokeStyle = isZeroKappa
      ? colorWithAlpha(palette.ink, state.dark ? 0.76 : 0.66)
      : colorWithAlpha(palette.muted, isMajor ? (state.dark ? 0.46 : 0.42) : (state.dark ? 0.23 : 0.22));
    ctx.lineWidth = isZeroKappa ? 1.8 : isMajor ? 1 : 0.6;
    ctx.setLineDash(isZeroKappa ? [] : [3, 4]);
    drawProjectedPolyline(ctx, points.map(project));
  });
  ctx.restore();
}

function tireForceMapIsolineIndexes(count, targetCount) {
  if (!Number.isFinite(count) || count <= 0) return [];
  const target = Math.max(1, Math.min(Math.floor(targetCount) || 1, count));
  if (count <= target) return Array.from({ length: count }, (_item, index) => index);
  const indexes = new Set([0, Math.floor((count - 1) / 2), count - 1]);
  const step = (count - 1) / Math.max(1, target - 1);
  for (let index = 1; index < target - 1; index += 1) {
    indexes.add(Math.round(index * step));
  }
  return [...indexes].sort((left, right) => left - right);
}

function drawTireForceMapLegend(ctx, x, y, color) {
  const palette = canvasPalette();
  ctx.save();
  ctx.lineCap = "round";
  ctx.strokeStyle = colorWithAlpha(color, 0.72);
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.moveTo(x + 2, y + 5);
  ctx.lineTo(x + 18, y + 5);
  ctx.stroke();
  ctx.strokeStyle = colorWithAlpha(palette.muted, state.dark ? 0.58 : 0.54);
  ctx.setLineDash([3, 3]);
  ctx.beginPath();
  ctx.moveTo(x + 2, y + 18);
  ctx.lineTo(x + 18, y + 18);
  ctx.stroke();
  ctx.restore();
  drawCanvasText(ctx, "Slip angle", x + 23, y + 5, {
    size: 8,
    weight: 700,
    color: palette.muted,
  });
  drawCanvasText(ctx, "Slip ratio", x + 23, y + 18, {
    size: 8,
    weight: 700,
    color: palette.muted,
  });
}

function formatSignedNumber(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "";
  if (Math.abs(numeric) < 1e-9) return "0";
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric)}`;
}

function drawSeriesPanel(ctx, x, y, width, height, title, series, xLabel, yLabel) {
  const palette = canvasPalette();
  drawPanel(ctx, x, y, width, height, palette.surface);
  drawCanvasText(ctx, title, x + 12, y + 17, { size: 13, weight: 780 });
  const usableSeries = series.filter((item) => Array.isArray(item.points) && item.points.length);
  if (!usableSeries.length) {
    drawCanvasText(ctx, "No tire curve data", x + width / 2, y + height / 2, {
      align: "center",
      color: palette.muted,
    });
    return;
  }
  const allPoints = usableSeries.flatMap((item) => item.points.map((point) => ({
    x: Number(point[item.xKey]),
    y: Number(point[item.yKey]),
  }))).filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y));
  if (!allPoints.length) return;
  const xRange = finiteRange(allPoints.map((point) => point.x));
  const yRange = finiteRange(allPoints.map((point) => point.y));
  if (!xRange || !yRange) return;
  const minX = xRange.min;
  const maxX = xRange.max;
  const minY = yRange.min;
  const maxY = yRange.max;
  const chartX = x + 44;
  const chartY = y + 38;
  const chartW = width - 62;
  const chartH = height - 68;
  ctx.strokeStyle = palette.line;
  ctx.lineWidth = 1;
  ctx.strokeRect(chartX, chartY, chartW, chartH);
  if (minY < 0 && maxY > 0) {
    const zeroY = chartY + chartH - ((0 - minY) / (maxY - minY)) * chartH;
    ctx.strokeStyle = state.dark ? "#39404f" : "#c7d0d8";
    ctx.beginPath();
    ctx.moveTo(chartX, zeroY);
    ctx.lineTo(chartX + chartW, zeroY);
    ctx.stroke();
  }
  usableSeries.forEach((item) => {
    ctx.strokeStyle = item.color;
    ctx.lineWidth = 2.5;
    ctx.lineJoin = "round";
    ctx.beginPath();
    item.points.forEach((point, index) => {
      const rawX = Number(point[item.xKey]);
      const rawY = Number(point[item.yKey]);
      const px = chartX + ((rawX - minX) / Math.max(1e-9, maxX - minX)) * chartW;
      const py = chartY + chartH - ((rawY - minY) / Math.max(1e-9, maxY - minY)) * chartH;
      if (index === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.stroke();
  });
  usableSeries.slice(0, 4).forEach((item, index) => {
    const lx = x + width - 14 - (index % 2) * 102;
    const ly = y + 18 + Math.floor(index / 2) * 17;
    ctx.strokeStyle = item.color;
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(lx - 50, ly);
    ctx.lineTo(lx - 30, ly);
    ctx.stroke();
    drawCanvasText(ctx, item.label, lx - 26, ly, { size: 10, weight: 650, color: palette.muted });
  });
  drawCanvasText(ctx, xLabel, chartX + chartW / 2, y + height - 13, { size: 10, weight: 700, align: "center", color: palette.muted });
  drawCanvasText(ctx, yLabel, x + 18, chartY + chartH / 2, { size: 10, weight: 700, align: "center", color: palette.muted });
  drawCanvasText(ctx, `${formatNumber(minY)} to ${formatNumber(maxY)}`, x + width - 12, y + height - 13, {
    size: 10,
    weight: 650,
    align: "right",
    color: palette.muted,
  });
}

function drawWheelGlyph(ctx, x, y, radius, angle, color, aspect = 0.72) {
  const palette = canvasPalette();
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.fillStyle = state.dark ? "#0a0d13" : "#edf1f4";
  ctx.strokeStyle = color || palette.muted;
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.ellipse(0, 0, radius * aspect, radius, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.strokeStyle = palette.line;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.ellipse(0, 0, radius * aspect * 0.5, radius * 0.5, 0, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();
}

function drawSuspensionPreview(ctx, width, height, data) {
  drawPreviewGrid(ctx, width, height);
  const axle = state.suspensionAxle;
  const component = state.suspensionComponent;
  if (component.startsWith("bearing-")) {drawBearingPreview(ctx, width, height, data, axle, component);return;}
  const componentName = component === "stabar" ? "anti-roll bar" : component;
  const hasCornerDampers = component === "damper"
    && Boolean(nestedValue(data, [axle, "actuation", "shock", "damper_by_side"]));
  const title = `${humanizeToken(axle)} ${componentName}${hasCornerDampers ? " (shared fallback)" : ""}`;
  drawCanvasText(ctx, title, 28, 30, { size: 18, weight: 780 });
  let table = component === "damper"
    ? resolvedDamperTable(data, axle)
    : nestedValue(data, [axle, "actuation", "shock", `${component}_table`, "table"]);
  if (component === "stabar") {
    const rate = Number(nestedValue(data, [axle, "actuation", "stabar", "rate_n_m_per_rad"]));
    table = Number.isFinite(rate) ? [[-0.1, -0.1 * rate], [0, 0], [0.1, 0.1 * rate]] : [];
  }
  const chart = drawLinePanel(ctx, 28, 62, width - 56, height - 90, title, table,
    component === "spring" ? "Deflection" : component === "damper" ? "Compression velocity" : "Twist",
    component === "spring" ? "m" : component === "damper" ? "m/s" : "rad",
    component === "stabar" ? "Torque" : "Force", component === "stabar" ? "N·m" : "N",
    { key: `${axle}-${component}` });
  const plotCharts = chart ? [chart] : [];
  state.suspensionPlotScene = plotCharts.length ? { charts: plotCharts } : null;
}

function bearingCurve(data, axle, kind, axis) {
  const table = data[axle]?.wheel_compliance?.[`${kind}_tables`]?.[axis];
  if (!Array.isArray(table) || table.length < 2) return [];
  const scale = kind === "translation" ? 1000 : 180 / Math.PI;
  const points = table.map(row => [Number(row[0])*scale, Number(row[1])]);
  if(points.some((p,i)=>!p.every(Number.isFinite) || i && (p[0]<=points[i-1][0] || p[1]<=points[i-1][1])))return [];
  const extend=(a,b,amount)=>[a[0]+amount,a[1]+amount*(b[1]-a[1])/(b[0]-a[0])];
  const margin=(points.at(-1)[0]-points[0][0])*.15;
  return [extend(points[0],points[1],-margin), ...points, extend(points.at(-1),points.at(-2),margin)];
}

function bearingCenterRate(data, axle, kind, axis) {
  const rows=data[axle]?.wheel_compliance?.[`${kind}_tables`]?.[axis] || [];
  const index=rows.findIndex(row=>Number(row[0])===0 && Number(row[1])===0);
  if(index<0)return "—";
  const slopes=[];
  for(const i of [index-1,index])if(i>=0 && i<rows.length-1)slopes.push((rows[i+1][1]-rows[i][1])/(rows[i+1][0]-rows[i][0]));
  const value=slopes.reduce((a,b)=>a+b,0)/slopes.length;
  return `${formatPlotTick(value*(kind==="translation"?.001:1))} ${kind==="translation"?"N/mm":"N·m/rad"}`;
}

function drawBearingPreview(ctx, width, height, data, axle, component) {
  const palette = canvasPalette(), rotation = component === "bearing-rotation";
  const kind = rotation ? "rotation" : "translation";
  const enabled = Boolean(data[axle]?.wheel_compliance?.enabled);
  drawCanvasText(ctx, `${humanizeToken(axle)} wheel-bearing ${kind}`, 28, 30, {size:18, weight:780});
  drawCanvasText(ctx, enabled ? "Elastic bearing · local wheel axes" : "Rigid bearing selected · elastic-law preview", 28, 54, {size:12, color:palette.muted});
  const cx = width * 0.5, cy = 125;
  // Rigid upright and control links; only the highlighted bearing is elastic.
  ctx.save();ctx.lineWidth=4;ctx.strokeStyle=palette.muted;
  ctx.beginPath();ctx.moveTo(cx-180,cy-55);ctx.lineTo(cx-72,cy-35);ctx.lineTo(cx-72,cy+35);ctx.lineTo(cx-180,cy+55);ctx.stroke();
  ctx.beginPath();ctx.moveTo(cx-72,cy);ctx.lineTo(cx-35,cy);ctx.stroke();
  ctx.strokeStyle=palette.blue;ctx.lineWidth=3;ctx.beginPath();ctx.moveTo(cx-35,cy);
  for(let i=0;i<8;i++)ctx.lineTo(cx-28+i*8,cy+(i%2?9:-9));
  ctx.lineTo(cx+38,cy);ctx.stroke();
  drawWheelGlyph(ctx,cx+65,cy,43,0,palette.muted,1);
  drawCanvasText(ctx,"Rigid links / upright",cx-130,cy+82,{size:11,align:"center",color:palette.muted});
  drawCanvasText(ctx,"Elastic bearing",cx,cy-65,{size:12,align:"center",color:palette.blue});
  drawCanvasText(ctx,"Wheel",cx+122,cy,{size:11,color:palette.muted});
  // Parallel tire spring and damper connect the wheel to its road contact.
  const sx=cx+48, dx=cx+82, upper=cy+43, lower=cy+92;
  ctx.strokeStyle=palette.blue;ctx.lineWidth=2;
  ctx.beginPath();ctx.moveTo(sx,upper);ctx.lineTo(sx,upper+7);
  for(let i=0;i<6;i++)ctx.lineTo(sx+(i%2?6:-6),upper+11+i*5);
  ctx.lineTo(sx,lower);ctx.stroke();
  ctx.strokeStyle=palette.red;ctx.beginPath();ctx.moveTo(dx,upper);ctx.lineTo(dx,upper+20);
  ctx.moveTo(dx-8,upper+14);ctx.lineTo(dx-8,upper+34);ctx.lineTo(dx+8,upper+34);ctx.lineTo(dx+8,upper+14);
  ctx.moveTo(dx-6,upper+20);ctx.lineTo(dx+6,upper+20);
  ctx.moveTo(dx,upper+34);ctx.lineTo(dx,lower);ctx.stroke();
  ctx.strokeStyle=palette.muted;ctx.beginPath();ctx.moveTo(sx-22,lower);ctx.lineTo(dx+22,lower);ctx.stroke();
  drawCanvasText(ctx,"Vertical tire compliance",dx+32,upper+25,{size:11,color:palette.muted});
  const origin=[width-115,cy], directions=[[-65,30],[55,22],[0,-65]], colors=[palette.red,palette.blue,palette.muted];
  directions.forEach(([dx,dy],i)=>{
    ctx.strokeStyle=colors[i];ctx.fillStyle=colors[i];ctx.lineWidth=2;
    const [ox,oy]=origin, ex=ox+dx,ey=oy+dy,angle=Math.atan2(dy,dx);
    ctx.beginPath();ctx.moveTo(ox,oy);ctx.lineTo(ex,ey);ctx.stroke();
    ctx.beginPath();ctx.moveTo(ex,ey);ctx.lineTo(ex-9*Math.cos(angle-.4),ey-9*Math.sin(angle-.4));ctx.lineTo(ex-9*Math.cos(angle+.4),ey-9*Math.sin(angle+.4));ctx.closePath();ctx.fill();
    drawCanvasText(ctx,["X","Y","Z"][i],ex,ey-12,{size:12,weight:750,align:"center",color:colors[i]});
    if(rotation){ctx.beginPath();ctx.ellipse(ox+dx*.65,oy+dy*.65,10,6,angle,0,Math.PI*1.6);ctx.stroke();}
  });
  ctx.restore();
  const gap=12, top=255, rowHeight=(height-top-28-gap)/2;
  const plotWidth=(width-56-gap*2)/3;
  const charts="xyz".split("").map((axis,i)=>drawLinePanel(ctx,28+i*(plotWidth+gap),top,plotWidth,rowHeight,
    `${axis.toUpperCase()} · k₀ ${bearingCenterRate(data,axle,kind,axis)}`,bearingCurve(data,axle,kind,axis),
    rotation?"Angular deflection":"Displacement",rotation?"deg":"mm",rotation?"Moment":"Force",rotation?"N·m":"N",{key:`${axle}-${kind}-${axis}`})).filter(Boolean);
  const tire=data[axle]?.tire || {}, secondWidth=(width-56-gap)/2;
  for(const [i,law,label,xLabel,xUnit] of [[0,"spring","Vertical tire spring","Compression","mm"],[1,"damper","Vertical tire damper","Compression velocity","m/s"]]) {
    const rate=Number(tire[law==="spring"?"vertical_stiffness_n_per_m":"vertical_damping_n_s_per_m"]);
    const extent=law==="spring"?10:0.25, scale=law==="spring"?0.001:1;
    const table=Number.isFinite(rate) && rate>=0 ? Array.from({length:41},(_,n)=>{
      const x=law==="spring"?extent*n/40:extent*(n/20-1);
      return [x,rate*x*scale];
    }):[];
    const chart=drawLinePanel(ctx,28+i*(secondWidth+gap),top+rowHeight+gap,secondWidth,rowHeight,label,table,xLabel,xUnit,"Force","N",{key:`${axle}-tire-${law}`});
    if(chart)charts.push(chart);
  }
  state.suspensionPlotScene={charts};
}

function kinematicCurveDescriptors(payload) {
  const meta = Array.isArray(payload?.curve_meta) && payload.curve_meta.length
    ? payload.curve_meta
    : DEFAULT_KINEMATIC_CURVES;
  const curveKeys = new Set();
  ["front", "rear"].forEach((axle) => {
    Object.keys(payload?.axles?.[axle]?.curves || {}).forEach((key) => curveKeys.add(key));
  });
  const descriptors = [];
  const seen = new Set();
  meta.forEach((item) => {
    const id = String(item?.id || "");
    if (!id || seen.has(id)) return;
    if (payload?.model !== "BobLib native KnC" && curveKeys.size && !curveKeys.has(id)) return;
    seen.add(id);
    descriptors.push({
      id,
      label: item?.label || humanizeKinematicCurve(id),
      unit: item?.unit || inferCurveUnit(id),
      x_id: item?.x_id || "jounce_mm",
      x_label: item?.x_label || "Jounce",
      x_unit: item?.x_unit || "mm",
      y_label: item?.y_label || item?.label || humanizeKinematicCurve(id),
    });
  });
  [...curveKeys].sort().forEach((id) => {
    if (payload?.model === "BobLib native KnC") return;
    if (seen.has(id)) return;
    const rollCurve = id.startsWith("roll_");
    descriptors.push({
      id,
      label: humanizeKinematicCurve(id),
      unit: inferCurveUnit(id),
      x_id: rollCurve ? "roll_deg" : "jounce_mm",
      x_label: rollCurve ? "Roll" : "Jounce",
      x_unit: rollCurve ? "deg" : "mm",
      y_label: humanizeKinematicCurve(id),
    });
  });
  return (payload ? descriptors : DEFAULT_KINEMATIC_CURVES).map((item) => ({
    ...item,
    label: item.label.replace(/^(Bump|Roll|Steer) /, ""),
  }));
}

function humanizeKinematicCurve(id) {
  return humanizeToken(String(id).replace(/^(bump|roll|steer)_/, "").replace(/_(deg|mm|m|rad)$/i, ""));
}

function inferCurveUnit(id) {
  if (String(id).endsWith("_deg")) return "deg";
  if (String(id).endsWith("_mm")) return "mm";
  if (String(id).endsWith("_rad")) return "rad";
  return "";
}

function forceSplitControl(key) {
  return {
    bump_anti_dive_pct: {label: "Front brake-force share", default: 50},
    bump_anti_lift_pct: {label: "Front brake-force share", default: 50},
    bump_anti_squat_pct: {label: "Rear drive-force share (RWD)", default: 100, fixed: true},
    roll_force_rc_height_mm: {label: "Left (+) lateral-force share", default: 50},
    roll_jacking_ratio: {label: "Left (+) lateral-force share", default: 50},
    roll_reaction_per_fy_m: {label: "Left (+) lateral-force share", default: 50},
    roll_anti_roll_pct: {label: "Left (+) lateral-force share", default: 50},
  }[key];
}

function plotForceShare(key) {
  const control = forceSplitControl(key);
  return control?.fixed ? control.default : (state.geometryPlotForceShares[key] ?? control?.default ?? 50);
}

function kinematicPlotValues(payload, axle, key) {
  const control = forceSplitControl(key);
  if (!control) return payload.axles?.[axle]?.curves?.[key] || [];
  const response = payload.axles?.[axle]?.load_split;
  if (!response) return [];
  const share = plotForceShare(key) / 100;
  if (key === "bump_anti_dive_pct" || key === "bump_anti_lift_pct") {
    if (axle !== (key === "bump_anti_dive_pct" ? "front" : "rear")) return [];
    return (response.brake_anti_pct || []).map(value =>
      Number.isFinite(value) ? value * (axle === "front" ? share : 1 - share) : null);
  }
  if (key === "bump_anti_squat_pct") return axle === "rear" ? response.drive_anti_pct || [] : [];
  const fields = {
    roll_force_rc_height_mm: ["rc_left_mm", "rc_right_mm"],
    roll_jacking_ratio: ["jacking_left", "jacking_right"],
    roll_reaction_per_fy_m: ["moment_left", "moment_right"],
    roll_anti_roll_pct: ["anti_left", "anti_right"],
  }[key];
  const left = response[fields[0]] || [];
  const right = response[fields[1]] || [];
  return left.map((value, index) => {
    if (share === 1) return Number.isFinite(value) ? value : null;
    if (share === 0) return Number.isFinite(right[index]) ? right[index] : null;
    return Number.isFinite(value) && Number.isFinite(right[index]) ? share * value + (1 - share) * right[index] : null;
  });
}

function geometryPlotPoseControl(descriptor, top = null) {
  const key = descriptor.y_id || descriptor.id;
  const control = forceSplitControl(key);
  if (!control) return "";
  return `<label class="geometry-plot-pose" ${top == null ? "" : `style="position:absolute;top:${top}px;left:18px;right:18px"`}>
    ${control.label} <output></output>
    <input type="range" data-plot-force-share="${key}" aria-label="${escapeHtml(descriptor.label)} ${control.label}"
      min="0" max="100" step="1" value="${control.default}" ${control.fixed ? "disabled" : ""}>
  </label>`;
}

function syncGeometryPlotPoses(container) {
  container?.querySelectorAll("[data-plot-force-share]").forEach((slider) => {
    const value = plotForceShare(slider.dataset.plotForceShare);
    slider.value = value;
    slider.previousElementSibling.textContent = `${value.toFixed(0)}%`;
  });
}

function drawKinematicChart(
  ctx,
  x,
  y,
  width,
  height,
  payload,
  descriptor,
  { focused = false, hover = undefined, axles = null } = {},
) {
  const palette = canvasPalette();
  const key = descriptor.id;
  const yKey = descriptor.y_id || descriptor.id;
  const baseTitle = descriptor.label || humanizeKinematicCurve(key);
  const title = forceSplitControl(yKey)
    ? `${baseTitle} · ${plotForceShare(yKey).toFixed(0)}% ${forceSplitControl(yKey).label.toLowerCase()}`
    : baseTitle;
  const unit = descriptor.y_unit || descriptor.unit || inferCurveUnit(yKey);
  const visibleAxles = new Set(Array.isArray(axles) && axles.length ? axles : ["front", "rear"]);
  const series = [
    { axle: "front", label: "Front", shortLabel: "F", color: palette.blue, values: kinematicPlotValues(payload, "front", yKey) },
    { axle: "rear", label: "Rear", shortLabel: "R", color: palette.green, values: kinematicPlotValues(payload, "rear", yKey) },
  ].filter((item) => visibleAxles.has(item.axle)).map((item) => ({
    ...item,
    points: item.values
      .map((value, index) => ({
        index,
        sampleKey: String(index),
        xValue: kinematicChartXValues(payload, descriptor, item.axle)[index],
        yValue: value == null ? NaN : Number(value),
      }))
      .filter((point) => Number.isFinite(point.xValue) && Number.isFinite(point.yValue)),
  }));
  ctx.save();
  ctx.fillStyle = colorWithAlpha(palette.bg, state.dark ? 0.2 : 0.42);
  ctx.strokeStyle = focused ? palette.amber : palette.line;
  ctx.lineWidth = focused ? 1.5 : 1;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(x, y, width, height, 6);
  else ctx.rect(x, y, width, height);
  ctx.fill();
  ctx.stroke();
  const titleStyle = { size: focused ? 14 : 11, weight: 780 };
  drawCanvasText(ctx, fitCanvasText(ctx, title, width - (focused ? 20 : 44), titleStyle),
    x + 10, y + (focused ? 18 : 14), titleStyle);
  const chart = createPlotChart({
    key,
    title,
    x,
    y,
    width,
    height,
    xLabel: descriptor.x_label || "Jounce",
    xUnit: descriptor.x_unit || "mm",
    yLabel: descriptor.y_label || title,
    yUnit: unit,
    series,
    // Preserve the commanded sweep even where contact loss invalidates Y.
    xValues: [...visibleAxles].flatMap((axle) => kinematicChartXValues(payload, descriptor, axle)),
    includeZeroY: !(/_(anti_(dive|squat|roll|lift)_pct|rc_height_mm)$/.test(yKey) || Boolean(forceSplitControl(yKey))),
    margins: focused
      ? { left: 62, right: 18, top: 48, bottom: 44 }
      : { left: 50, right: 14, top: 36, bottom: 36 },
  });
  if (!chart) {
    drawCanvasText(ctx, "No valid samples for this curve", x + width / 2, y + height / 2, { align: "center", color: palette.muted });
    ctx.restore();
    return null;
  }
  drawPlotGrid(ctx, chart);
  chart.series.forEach((item) => drawPlotSeries(ctx, item, chart.plot));
  drawCanvasText(ctx, chart.yUnit, x + width - 10, y + 14, {
    size: 10,
    weight: 650,
    align: "right",
    color: palette.muted,
  });
  drawKinematicLegend(ctx, chart.series, x + 10, y + height - 12);
  drawPlotHover(ctx, chart, hover);
  ctx.restore();
  return chart;
}

function kinematicChartXValues(payload, descriptor, axle = null) {
  const xId = descriptor?.x_id || "jounce_mm";
  const axes = payload?.axles?.[axle]?.x_axes ?? payload?.x_axes;
  if (axes) {
    // An explicitly missing axis must not silently become a jounce sweep.
    return Array.isArray(axes[xId]) ? axes[xId].map(value => value == null ? NaN : Number(value)) : [];
  }
  if (xId === "roll_deg" && Array.isArray(payload?.roll_deg)) {
    return payload.roll_deg.map(Number);
  }
  return xId === "jounce_mm" ? (payload?.sweep_m || []).map((value) => Number(value) * 1000) : [];
}

function drawPlotSeries(ctx, item, plot) {
  if (!item.points.length) return;
  ctx.save();
  ctx.beginPath();
  ctx.rect(plot.x, plot.y, plot.width, plot.height);
  ctx.clip();
  ctx.strokeStyle = item.color;
  ctx.lineWidth = 2.4;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.beginPath();
  item.points.forEach((point, index) => {
    if (index === 0) ctx.moveTo(point.canvasX, point.canvasY);
    else ctx.lineTo(point.canvasX, point.canvasY);
  });
  ctx.stroke();
  if (item.points.length <= 18) {
    ctx.fillStyle = item.color;
    item.points.forEach((point) => {
      ctx.beginPath();
      ctx.arc(point.canvasX, point.canvasY, 2.2, 0, Math.PI * 2);
      ctx.fill();
    });
  }
  ctx.restore();
}

function drawKinematicLegend(ctx, series, x, y) {
  series.forEach((item, index) => {
    const offset = index * 30;
    ctx.fillStyle = item.color;
    ctx.beginPath();
    ctx.arc(x + offset, y, 3, 0, Math.PI * 2);
    ctx.fill();
    drawCanvasText(ctx, item.shortLabel || item.label, x + offset + 7, y, { size: 9, weight: 760, color: canvasPalette().muted });
  });
}

function createPlotChart({
  key,
  title,
  x,
  y,
  width,
  height,
  xLabel,
  xUnit,
  yLabel,
  yUnit,
  series,
  includeZeroY = false,
  xValues = null,
  allowSinglePoint = false,
  margins = { left: 52, right: 16, top: 38, bottom: 38 },
}) {
  const validSeries = series
    .map((item) => ({
      ...item,
      points: (item.points || []).filter((point) => (
        Number.isFinite(point.xValue) && Number.isFinite(point.yValue)
      )),
    }))
    .filter((item) => item.points.length);
  const allPoints = validSeries.flatMap((item) => item.points);
  if (allPoints.length < (allowSinglePoint ? 1 : 2)) return null;
  const [minX, maxX] = plotDomain(xValues || allPoints.map((point) => point.xValue), { padFraction: 0.02 });
  const [minY, maxY] = plotDomain(allPoints.map((point) => point.yValue), { includeZero: includeZeroY, padFraction: 0.12 });
  const plot = {
    x: x + margins.left,
    y: y + margins.top,
    width: Math.max(36, width - margins.left - margins.right),
    height: Math.max(24, height - margins.top - margins.bottom),
  };
  const toX = (value) => plot.x + ((value - minX) / Math.max(1e-9, maxX - minX)) * plot.width;
  const toY = (value) => plot.y + plot.height - ((value - minY) / Math.max(1e-9, maxY - minY)) * plot.height;
  const sampleMap = new Map();
  const chartSeries = validSeries.map((item) => ({
    ...item,
    points: item.points.map((point) => {
      const sampleKey = String(point.sampleKey ?? point.index);
      const canvasX = toX(point.xValue);
      const canvasY = toY(point.yValue);
      if (!sampleMap.has(sampleKey)) {
        sampleMap.set(sampleKey, {
          sampleKey,
          index: point.index,
          xValue: point.xValue,
          canvasX,
        });
      }
      return {
        ...point,
        sampleKey,
        canvasX,
        canvasY,
      };
    }),
  }));
  return {
    key,
    title,
    x,
    y,
    width,
    height,
    bounds: { x, y, width, height },
    plot,
    xDomain: [minX, maxX],
    yDomain: [minY, maxY],
    xLabel,
    xUnit,
    yLabel,
    yUnit,
    series: chartSeries,
    samples: [...sampleMap.values()].sort((left, right) => left.xValue - right.xValue),
  };
}

function plotDomain(values, { includeZero = false, padFraction = 0.08 } = {}) {
  const range = finiteRange(values);
  if (!range) return [-1, 1];
  let min = range.min;
  let max = range.max;
  if (includeZero) {
    min = Math.min(min, 0);
    max = Math.max(max, 0);
  }
  const span = max - min;
  const pad = span > 0
    ? span * padFraction
    : Math.max(Math.abs(max) * 0.12, 1e-3);
  return [min - pad, max + pad];
}

function formatPlotTick(value) {
  return Number(value.toPrecision(6)).toString();
}

function drawPlotGrid(ctx, chart) {
  const palette = canvasPalette();
  const { plot } = chart;
  const xTicks = niceTickValues(chart.xDomain[0], chart.xDomain[1], 5);
  const yTicks = niceTickValues(chart.yDomain[0], chart.yDomain[1], 5);
  const toX = (value) => plot.x + ((value - chart.xDomain[0]) / Math.max(1e-9, chart.xDomain[1] - chart.xDomain[0])) * plot.width;
  const toY = (value) => plot.y + plot.height - ((value - chart.yDomain[0]) / Math.max(1e-9, chart.yDomain[1] - chart.yDomain[0])) * plot.height;
  ctx.save();
  ctx.lineWidth = 1;
  ctx.strokeStyle = colorWithAlpha(palette.line, state.dark ? 0.42 : 0.68);
  xTicks.forEach((tick) => {
    if (tick < chart.xDomain[0] || tick > chart.xDomain[1]) return;
    const px = toX(tick);
    ctx.beginPath();
    ctx.moveTo(px, plot.y);
    ctx.lineTo(px, plot.y + plot.height);
    ctx.stroke();
    drawCanvasText(ctx, formatPlotTick(tick), px, plot.y + plot.height + 13, {
      size: 9,
      weight: 650,
      align: "center",
      color: palette.muted,
    });
  });
  yTicks.forEach((tick) => {
    if (tick < chart.yDomain[0] || tick > chart.yDomain[1]) return;
    const py = toY(tick);
    ctx.beginPath();
    ctx.moveTo(plot.x, py);
    ctx.lineTo(plot.x + plot.width, py);
    ctx.stroke();
    drawCanvasText(ctx, formatPlotTick(tick), plot.x - 7, py, {
      size: 9,
      weight: 650,
      align: "right",
      color: palette.muted,
    });
  });
  ctx.strokeStyle = palette.line;
  ctx.strokeRect(plot.x, plot.y, plot.width, plot.height);
  ctx.restore();
  drawCanvasText(ctx, `${chart.xLabel}${chart.xUnit ? ` (${chart.xUnit})` : ""}`, plot.x + plot.width / 2, chart.y + chart.height - 11, {
    size: 9,
    weight: 720,
    align: "center",
    color: palette.muted,
  });
}

function niceTickValues(min, max, targetCount = 5) {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [];
  if (min === max) return [min];
  const span = Math.abs(max - min);
  const rawStep = span / Math.max(1, targetCount - 1);
  const magnitude = 10 ** Math.floor(Math.log10(rawStep));
  const fraction = rawStep / magnitude;
  const niceFraction = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 5 ? 5 : 10;
  const step = niceFraction * magnitude;
  const start = Math.ceil(min / step) * step;
  const ticks = [];
  for (let value = start; value <= max + step * 0.5; value += step) {
    ticks.push(Math.abs(value) < step * 1e-6 ? 0 : value);
    if (ticks.length > 12) break;
  }
  return ticks.length ? ticks : [min, max];
}

function drawPlotHover(ctx, chart, hoverState = undefined) {
  const activeHover = hoverState === undefined ? state.suspensionPlotHover : hoverState;
  const hover = suspensionHoverForChart(chart, activeHover);
  if (!hover) return;
  const palette = canvasPalette();
  const { plot } = chart;
  ctx.save();
  ctx.strokeStyle = colorWithAlpha(palette.ink, state.dark ? 0.36 : 0.28);
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 4]);
  ctx.beginPath();
  ctx.moveTo(hover.sample.canvasX, plot.y);
  ctx.lineTo(hover.sample.canvasX, plot.y + plot.height);
  ctx.stroke();
  ctx.setLineDash([]);
  hover.items.forEach((item) => {
    ctx.fillStyle = item.color;
    ctx.strokeStyle = palette.surface;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(item.point.canvasX, item.point.canvasY, 4.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  });

  const lines = [
    `${chart.xLabel}: ${formatSignedNumber(hover.sample.xValue)} ${chart.xUnit}`.trim(),
    ...hover.items.map((item) => `${item.label}: ${formatNumber(item.point.yValue)} ${chart.yUnit}`.trim()),
  ];
  ctx.font = "700 11px Inter, sans-serif";
  const textWidth = Math.max(...lines.map((line) => ctx.measureText(line).width));
  const tooltipW = Math.min(chart.bounds.width - 16, textWidth + 22);
  const tooltipH = 14 + lines.length * 16;
  let tooltipX = hover.sample.canvasX + 12;
  if (tooltipX + tooltipW > chart.bounds.x + chart.bounds.width - 8) {
    tooltipX = hover.sample.canvasX - tooltipW - 12;
  }
  tooltipX = clamp(tooltipX, chart.bounds.x + 8, chart.bounds.x + chart.bounds.width - tooltipW - 8);
  const requestedY = Number.isFinite(activeHover?.pointerY)
    ? activeHover.pointerY - tooltipH - 10
    : plot.y + 8;
  const tooltipY = clamp(requestedY, plot.y + 8, plot.y + plot.height - tooltipH - 8);
  ctx.fillStyle = state.dark ? "#161b25" : "#ffffff";
  ctx.strokeStyle = palette.line;
  ctx.lineWidth = 1;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(tooltipX, tooltipY, tooltipW, tooltipH, 7);
  else ctx.rect(tooltipX, tooltipY, tooltipW, tooltipH);
  ctx.fill();
  ctx.stroke();
  lines.forEach((line, index) => {
    const item = index > 0 ? hover.items[index - 1] : null;
    ctx.fillStyle = item?.color || palette.muted;
    ctx.font = `${index === 0 ? 760 : 700} 11px Inter, sans-serif`;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(line, tooltipX + 11, tooltipY + 13 + index * 16);
  });
  ctx.restore();
}

function suspensionHoverForChart(chart, hover = state.suspensionPlotHover) {
  if (!hover || hover.chartKey !== chart.key) return null;
  const sample = chart.samples.find((item) => item.sampleKey === hover.sampleKey);
  if (!sample) return null;
  const items = chart.series
    .map((series) => {
      const point = series.points.find((item) => item.sampleKey === hover.sampleKey);
      return point ? { label: series.label, color: series.color, point } : null;
    })
    .filter(Boolean);
  if (!items.length) return null;
  return { sample, items };
}

function formatSignedNumber(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric) || numeric === 0) return formatNumber(value);
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric)}`;
}

function drawCompliancePreview(ctx, width, height, data) {
  const palette = canvasPalette();
  const torsionalStiffness = Number(nestedValue(data, ["body", "torsional_stiff_n_m_per_rad"]));
  const hasTorsionalStiffness = Number.isFinite(torsionalStiffness) && torsionalStiffness > 0;
  const channels = compliancePreviewChannels(data);
  drawPreviewGrid(ctx, width, height);
  drawCanvasText(ctx, "Compliances", 28, 30, { size: 18, weight: 780 });
  drawCanvasText(ctx, "Chassis torsion is active. Wheel compliance channels are staged for BobLib wiring.", 28, 52, {
    size: 12,
    weight: 650,
    color: palette.muted,
  });

  const top = 76;
  const gap = 14;
  const panelWidth = width - 56;
  const sketchHeight = Math.min(Math.max(176, height * 0.42), 260);
  const matrixHeight = Math.max(122, height - top - sketchHeight - gap - 28);
  drawPanel(ctx, 28, top, panelWidth, sketchHeight, palette.surface);
  drawCleanComplianceChassis(ctx, 28, top, panelWidth, sketchHeight, {
    active: hasTorsionalStiffness,
    value: torsionalStiffness,
  });
  drawComplianceChannelMatrix(ctx, 28, top + sketchHeight + gap, panelWidth, matrixHeight, channels);
}

function compliancePreviewChannels(data) {
  return [
    {
      label: "Wheel center X / Fx",
      unit: "m/N",
      front: nestedValue(data, ["front", "compliances", "wheel_center_x_per_fx_m_per_n"]),
      rear: nestedValue(data, ["rear", "compliances", "wheel_center_x_per_fx_m_per_n"]),
    },
    {
      label: "Wheel center Y / Fy",
      unit: "m/N",
      front: nestedValue(data, ["front", "compliances", "wheel_center_y_per_fy_m_per_n"]),
      rear: nestedValue(data, ["rear", "compliances", "wheel_center_y_per_fy_m_per_n"]),
    },
    {
      label: "Toe / Mz",
      unit: "rad/(N m)",
      front: nestedValue(data, ["front", "compliances", "toe_per_mz_rad_per_n_m"]),
      rear: nestedValue(data, ["rear", "compliances", "toe_per_mz_rad_per_n_m"]),
    },
    {
      label: "Camber / Fy",
      unit: "rad/N",
      front: nestedValue(data, ["front", "compliances", "camber_per_fy_rad_per_n"]),
      rear: nestedValue(data, ["rear", "compliances", "camber_per_fy_rad_per_n"]),
    },
  ];
}

function drawCleanComplianceChassis(ctx, x, y, width, height, { active, value }) {
  const palette = canvasPalette();
  const tileMinWidth = Math.min(210, Math.max(140, width * 0.36));
  const diagramWidth = Math.max(
    150,
    Math.min(width * 0.56, 560, width - 22 - 20 - tileMinWidth - 18),
  );
  const diagramX = x + 22;
  const diagramY = y + 42;
  const diagramH = height - 62;
  const centerY = diagramY + diagramH / 2;
  const bodyLeft = diagramX + 50;
  const bodyRight = diagramX + diagramWidth - 34;
  const halfTrack = Math.min(56, diagramH * 0.34);
  const axleInset = Math.max(36, (bodyRight - bodyLeft) * 0.16);
  const frontX = bodyLeft + axleInset;
  const rearX = bodyRight - axleInset;

  drawCanvasText(ctx, "Chassis torsional stiffness", x + 14, y + 20, { size: 13, weight: 780 });
  ctx.save();
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  ctx.strokeStyle = colorWithAlpha(palette.line, 0.9);
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.moveTo(bodyLeft, centerY - halfTrack);
  ctx.lineTo(bodyRight, centerY - halfTrack);
  ctx.moveTo(bodyLeft, centerY + halfTrack);
  ctx.lineTo(bodyRight, centerY + halfTrack);
  ctx.moveTo(frontX, centerY - halfTrack - 14);
  ctx.lineTo(frontX, centerY + halfTrack + 14);
  ctx.moveTo(rearX, centerY - halfTrack - 14);
  ctx.lineTo(rearX, centerY + halfTrack + 14);
  ctx.stroke();

  ctx.strokeStyle = active ? palette.magenta : palette.muted;
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(bodyLeft, centerY - halfTrack);
  ctx.lineTo(bodyRight, centerY + halfTrack);
  ctx.moveTo(bodyLeft, centerY + halfTrack);
  ctx.lineTo(bodyRight, centerY - halfTrack);
  ctx.stroke();

  [
    [frontX, centerY - halfTrack],
    [frontX, centerY + halfTrack],
    [rearX, centerY - halfTrack],
    [rearX, centerY + halfTrack],
  ].forEach(([px, py]) => {
    ctx.fillStyle = active ? palette.magenta : palette.muted;
    ctx.beginPath();
    ctx.arc(px, py, 6, 0, Math.PI * 2);
    ctx.fill();
  });

  ctx.strokeStyle = palette.blue;
  ctx.lineWidth = 3;
  drawComplianceArrow(ctx, frontX, centerY, -1);
  drawComplianceArrow(ctx, rearX, centerY, 1);
  ctx.restore();

  drawCanvasText(ctx, "front torque", frontX, centerY + halfTrack + 32, { size: 10, weight: 720, align: "center", color: palette.muted });
  drawCanvasText(ctx, "rear reaction", rearX, centerY + halfTrack + 32, { size: 10, weight: 720, align: "center", color: palette.muted });

  const tileX = diagramX + diagramWidth + 20;
  const tileW = Math.max(120, x + width - tileX - 18);
  const tileY = y + 48;
  const tileH = Math.max(96, height - 76);
  drawPanel(ctx, tileX, tileY, tileW, tileH, state.dark ? "#161b25" : "#f7f9fb");
  drawCanvasText(ctx, "Active input", tileX + 14, tileY + 20, { size: 11, weight: 760, color: palette.muted });
  drawCanvasText(ctx, active ? `${formatNumber(value)} N m/rad` : "Unset", tileX + 14, tileY + 51, {
    size: tileW < 160 ? 13 : 17,
    weight: 820,
    color: active ? palette.ink : palette.muted,
  });
  drawCanvasText(ctx, "k = torque / twist", tileX + 14, tileY + 82, { size: 11, weight: 700, color: palette.muted });
}

function drawComplianceArrow(ctx, x, y, direction) {
  const radius = 28;
  const start = direction > 0 ? -0.8 : Math.PI - 0.8;
  const end = direction > 0 ? 0.8 : Math.PI + 0.8;
  ctx.beginPath();
  ctx.arc(x, y, radius, start, end, direction < 0);
  ctx.stroke();
  const arrowX = x + Math.cos(end) * radius;
  const arrowY = y + Math.sin(end) * radius;
  ctx.beginPath();
  ctx.moveTo(arrowX, arrowY);
  ctx.lineTo(arrowX - direction * 8, arrowY - 5);
  ctx.lineTo(arrowX - direction * 4, arrowY + 8);
  ctx.stroke();
}

function drawComplianceChannelMatrix(ctx, x, y, width, height, channels) {
  const palette = canvasPalette();
  drawPanel(ctx, x, y, width, height, palette.surface);
  drawCanvasText(ctx, "Wheel compliance channels", x + 14, y + 20, { size: 13, weight: 780 });
  if (width > 560) {
    drawCanvasText(ctx, "Inputs reserved for the compliance layer.", x + width - 14, y + 20, {
      size: 11,
      weight: 650,
      align: "right",
      color: palette.muted,
    });
  }
  const tableX = x + 14;
  const tableY = y + 42;
  const tableW = width - 28;
  const rowH = Math.max(28, Math.min(38, (height - 56) / Math.max(1, channels.length + 1)));
  const labelW = Math.max(150, Math.min(260, tableW * 0.36));
  const unitW = Math.max(82, Math.min(120, tableW * 0.18));
  const cellW = (tableW - labelW - unitW) / 2;

  drawComplianceMatrixCell(ctx, tableX, tableY, labelW, rowH, "Channel", true);
  drawComplianceMatrixCell(ctx, tableX + labelW, tableY, cellW, rowH, "Front", true);
  drawComplianceMatrixCell(ctx, tableX + labelW + cellW, tableY, cellW, rowH, "Rear", true);
  drawComplianceMatrixCell(ctx, tableX + labelW + cellW * 2, tableY, unitW, rowH, "Unit", true);
  channels.forEach((channel, index) => {
    const rowY = tableY + rowH * (index + 1);
    drawComplianceMatrixCell(ctx, tableX, rowY, labelW, rowH, channel.label, false);
    drawComplianceMatrixCell(ctx, tableX + labelW, rowY, cellW, rowH, complianceCellValue(channel.front), false, true);
    drawComplianceMatrixCell(ctx, tableX + labelW + cellW, rowY, cellW, rowH, complianceCellValue(channel.rear), false, true);
    drawComplianceMatrixCell(ctx, tableX + labelW + cellW * 2, rowY, unitW, rowH, channel.unit, false);
  });
}

function drawComplianceMatrixCell(ctx, x, y, width, height, text, header = false, staged = false) {
  const palette = canvasPalette();
  ctx.save();
  ctx.fillStyle = header
    ? colorWithAlpha(palette.blue, state.dark ? 0.16 : 0.12)
    : staged
      ? colorWithAlpha(palette.muted, state.dark ? 0.08 : 0.1)
      : colorWithAlpha(palette.bg, 0.55);
  ctx.strokeStyle = palette.line;
  ctx.lineWidth = 1;
  ctx.fillRect(x, y, width, height);
  ctx.strokeRect(x, y, width, height);
  ctx.restore();
  drawCanvasText(ctx, text, x + 10, y + height / 2, {
    size: 10,
    weight: header ? 800 : staged ? 740 : 700,
    color: staged ? palette.muted : palette.ink,
  });
}

function complianceCellValue(value) {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? formatNumber(numeric) : "planned";
}

function drawLinePanel(ctx, x, y, width, height, title, table, xLabel, xUnit, yLabel, yUnit, { key = title } = {}) {
  const palette = canvasPalette();
  drawPanel(ctx, x, y, width, height, palette.surface);
  drawCanvasText(ctx, title, x + 12, y + 17, { size: 13, weight: 780 });
  if (!Array.isArray(table) || table.length < 2) {
    drawCanvasText(ctx, "No table", x + width / 2, y + height / 2, { align: "center", color: palette.muted });
    return null;
  }
  const points = table
    .map((row, index) => (Array.isArray(row)
      ? {
        index,
        sampleKey: String(index),
        xValue: Number(row[0]),
        yValue: Number(row[1]),
      }
      : null))
    .filter((point) => point && Number.isFinite(point.xValue) && Number.isFinite(point.yValue));
  const chart = createPlotChart({
    key,
    title,
    x,
    y,
    width,
    height,
    xLabel,
    xUnit,
    yLabel,
    yUnit,
    series: [{
      label: title,
      color: key.includes("damper") ? palette.red : palette.blue,
      points,
    }],
    includeZeroY: true,
    margins: { left: 54, right: 16, top: 40, bottom: 36 },
  });
  if (!chart) return null;
  drawPlotGrid(ctx, chart);
  chart.series.forEach((item) => drawPlotSeries(ctx, item, chart.plot));
  drawCanvasText(ctx, `${yLabel}${yUnit ? ` (${yUnit})` : ""}`, x + width - 12, y + 17, {
    size: 10,
    weight: 650,
    align: "right",
    color: palette.muted,
  });
  drawPlotHover(ctx, chart);
  return chart;
}

function nestedValue(data, path) {
  return path.reduce((current, part) => current?.[part], data);
}

function humanizeToken(value) {
  return String(value)
    .replaceAll("_", " ")
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function formatNumber(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "";
  if (Math.abs(numeric) >= 1000) return numeric.toFixed(0);
  if (Math.abs(numeric) >= 10) return numeric.toFixed(1).replace(/\.0$/, "");
  return numeric.toFixed(3).replace(/\.?0+$/, "");
}

function formatDisplayValue(value) {
  if (typeof value === "number") return formatNumber(value);
  if (typeof value === "boolean") return value ? "true" : "false";
  return String(value ?? "");
}

function projectPoint(point, view) {
  return projectPointWithAngles(point, view, state.vehiclePreviewYaw, state.vehiclePreviewPitch);
}

function projectPointWithAngles(point, view, yaw, pitch) {
  const { x, y, z } = point;
  if (view === "side") return { u: x, v: z, depth: -y };
  if (view === "top") return { u: x, v: y, depth: z };
  const cy = Math.cos(yaw);
  const sy = Math.sin(yaw);
  const cp = Math.cos(pitch);
  const sp = Math.sin(pitch);
  const xr = x * cy - y * sy;
  const yr = x * sy + y * cy;
  return { u: -xr, v: z * cp - yr * sp, depth: yr * cp + z * sp };
}

function projectVehicleModel(model, width, height, view) {
  clampPreviewCamera();
  return projectVehicleModelInRect(model, { x: 0, y: 0, width, height }, view);
}

function projectVehicleModelInRect(model, viewport, view) {
  const key = `${state.activeParamGroup}:${view}:${model.points.map((point) => point.id).join(",")}`;
  if (state.vehiclePreviewFit?.key !== key) {
    const frame = projectedViewFrame(model, view);
    const depth = model.points.reduce((total, point) => total + projectPoint(point, view).depth, 0) / Math.max(1, model.points.length);
    const axes = [{ x: 1, y: 0, z: 0 }, { x: 0, y: 1, z: 0 }, { x: 0, y: 0, z: 1 }];
    const center = axes.map((axis) => {
      const basis = projectPoint(axis, view);
      return frame.centerU * basis.u + frame.centerV * basis.v + depth * basis.depth;
    });
    state.vehiclePreviewFit = {
      key, center: { x: center[0], y: center[1], z: center[2] },
      scale: Math.min(Math.max(1, viewport.width - 48) / frame.spanU,
        Math.max(1, viewport.height - 48) / frame.spanV),
    };
  }
  const fit = state.vehiclePreviewFit;
  const center = projectPoint(fit.center, view);
  const scale = fit.scale * state.vehiclePreviewZoom;
  const map = new Map((model.points || []).map((point) => {
    const projected = projectPoint(point, view);
    return [point.id, {
      ...point,
      ...projected,
      x2: (projected.u - center.u) * scale + viewport.x + viewport.width / 2 + state.vehiclePreviewPanX,
      y2: viewport.y + viewport.height / 2 - (projected.v - center.v) * scale + state.vehiclePreviewPanY,
    }];
  }));
  return { map, scale };
}

function clampPreviewCamera() {
  state.vehiclePreviewZoom = clamp(Number(state.vehiclePreviewZoom) || 1, MIN_PREVIEW_ZOOM, MAX_PREVIEW_ZOOM);
  setPreviewPan(state.vehiclePreviewPanX, state.vehiclePreviewPanY);
}

function setPreviewPan(x, y) {
  state.vehiclePreviewPanX = Number.isFinite(Number(x)) ? Number(x) : 0;
  state.vehiclePreviewPanY = Number.isFinite(Number(y)) ? Number(y) : 0;
}

function setPreviewZoom(zoom, anchor = null) {
  const oldZoom = state.vehiclePreviewZoom;
  const nextZoom = clamp(Number(zoom) || 1, MIN_PREVIEW_ZOOM, MAX_PREVIEW_ZOOM);
  if (Math.abs(nextZoom - oldZoom) < 0.001) return;
  const width = state.geometryScene?.width || state.massScene?.width || 800;
  const height = state.geometryScene?.height || state.massScene?.height || 600;
  if (anchor) {
    const ratio = nextZoom / oldZoom;
    const anchorX = anchor.x - width / 2;
    const anchorY = anchor.y - height / 2;
    setPreviewPan(
      anchorX - (anchorX - state.vehiclePreviewPanX) * ratio,
      anchorY - (anchorY - state.vehiclePreviewPanY) * ratio,
    );
  }
  state.vehiclePreviewZoom = nextZoom;
  clampPreviewCamera();
}

function projectedViewFrame(model, view) {
  const projected = (model.points || []).map((point) => projectPoint(point, view));
  if (!projected.length) {
    return { centerU: 0, centerV: 0, spanU: 1, spanV: 1 };
  }
  const bounds = projected.reduce(
    (acc, point) => ({
      minU: Math.min(acc.minU, point.u),
      maxU: Math.max(acc.maxU, point.u),
      minV: Math.min(acc.minV, point.v),
      maxV: Math.max(acc.maxV, point.v),
    }),
    { minU: Infinity, maxU: -Infinity, minV: Infinity, maxV: -Infinity },
  );
  return {
    centerU: (bounds.minU + bounds.maxU) / 2,
    centerV: (bounds.minV + bounds.maxV) / 2,
    spanU: Math.max(0.35, bounds.maxU - bounds.minU),
    spanV: Math.max(0.35, bounds.maxV - bounds.minV),
  };
}

function drawMassPreview(ctx, width, height, data) {
  const fullModel = buildVehicleGeometry(data);
  const massModel = filterVehicleModel(fullModel, sectionFocus("mass"));
  massModel.points = massModel.points.filter((point) => !point.aggregate);
  if (!massModel.points.length) {
    state.massScene = null;
    drawPreviewGrid(ctx, width, height);
    drawCanvasText(ctx, "No mass properties are available.", width / 2, height / 2, {
      align: "center",
      color: canvasPalette().muted,
    });
    return;
  }
  const scenePoints = [];
  drawPreviewGrid(ctx, width, height);
  massViewPanels(width, height).forEach((panel) => {
    scenePoints.push(...drawMassViewPanel(ctx, panel, fullModel, massModel));
  });
  state.massScene = {
    width, height,
    points: scenePoints,
    uniquePoints: uniqueMassPoints(scenePoints),
  };
}

function massViewPanels(width, height) {
  const margin = 16;
  const view = state.vehiclePreviewView;
  return [{
    label: view === "top" ? "Top" : view === "side" ? "Side" : "3D",
    axis: view === "top" ? "X / Y" : view === "side" ? "X / Z" : "",
    view, x: margin, y: margin, width: width - margin * 2, height: height - margin * 2,
  }];
}

function drawMassViewPanel(ctx, panel, fullModel, massModel) {
  const palette = canvasPalette();
  drawPanel(ctx, panel.x, panel.y, panel.width, panel.height, colorWithAlpha(palette.surface, 0.72));
  drawCanvasText(ctx, panel.label, panel.x + 14, panel.y + 18, {
    size: 12,
    weight: 840,
    color: palette.ink,
  });
  drawCanvasText(ctx, panel.axis, panel.x + panel.width - 14, panel.y + 18, {
    align: "right",
    size: 10,
    weight: 760,
    color: palette.muted,
  });
  const viewport = {
    x: panel.x + 10,
    y: panel.y + 30,
    width: panel.width - 20,
    height: panel.height - 40,
  };
  const scene = projectVehicleModelInRect({
    points: [...massContextPoints(fullModel), ...massModel.points],
  }, viewport, panel.view);
  ctx.save();
  ctx.beginPath();
  ctx.rect(viewport.x, viewport.y, viewport.width, viewport.height);
  ctx.clip();
  drawMassContext(ctx, fullModel, scene);
  const map = new Map(massModel.points.map((point) => [point.id, scene.map.get(point.id)]));
  const { scale } = scene;
  const massPoints = [...map.values()].map((point) => ({
    ...point,
    massView: panel.view,
    panelLabel: panel.label,
  }));
  [...map.values()]
    .filter((point) => point.shellRadiusM)
    .sort((a, b) => a.depth - b.depth)
    .forEach((point) => drawGyrationShell(ctx, point, scale, panel.view));
  massPoints
    .sort((a, b) => a.depth - b.depth)
    .forEach((point) => drawSphere(ctx, point));
  ctx.restore();
  return massPoints;
}

function uniqueMassPoints(points) {
  const byId = new Map();
  points.forEach((point) => {
    if (!byId.has(point.id)) byId.set(point.id, point);
  });
  return [...byId.values()];
}

function isSelectedMassComponent(point) {
  if (point.group !== "mass" || !point.sourcePath) return false;
  const component = vehicleFieldComponent({ path: point.sourcePath }, "mass");
  return component.key === state.vehicleComponentSelection?.mass;
}

function drawMassContext(ctx, fullModel, scene) {
  const contextPoints = massContextPoints(fullModel);
  const pointIds = new Set(contextPoints.map((point) => point.id));
  const contextModel = {
    points: contextPoints,
    links: fullModel.links.filter((link) => pointIds.has(link.from) && pointIds.has(link.to)),
  };
  const map = new Map(contextPoints.map((point) => [point.id, scene.map.get(point.id)]));
  [...contextModel.links]
    .sort((a, b) => ((map.get(a.from)?.depth || 0) + (map.get(a.to)?.depth || 0))
      - ((map.get(b.from)?.depth || 0) + (map.get(b.to)?.depth || 0)))
    .forEach((link) => drawCylinder(ctx, map.get(link.from), map.get(link.to), {
      ...link,
      width: Math.max(1.5, Math.min(3, link.width * 0.48)),
      opacity: link.detail ? 0.12 : 0.18,
    }));
  [...map.values()]
    .filter((point) => !point.detail && ["upright", "hardpoint"].includes(point.role))
    .sort((a, b) => a.depth - b.depth)
    .forEach((point) => drawSphere(ctx, {
      ...point,
      radius: Math.max(2.5, Math.min(4, (point.radius || 5) * 0.48)),
      opacity: 0.2,
    }));
}

function massContextPoints(model) {
  return model.points.filter((point) => !["mass", "effective-mass", "wheel"].includes(point.role));
}

function sectionFocus(group) {
  const name = String(group || "").toLowerCase();
  const axle = name.includes("front") ? "front" : name.includes("rear") ? "rear" : null;
  let role = "overview";
  if (name === "hardpoints" || name === "geometry") role = "geometry";
  else if (name.includes("mass")) role = "mass";
  else if (name.includes("actuation") || name.includes("shock") || name.includes("bellcrank") || name.includes("stabar")) role = "actuation";
  else if (name.includes("hardpoint") || name.includes("suspension")) role = "hardpoints";
  else if (name.includes("wheel") || name.includes("tire")) role = "wheel";
  else if (name.includes("steering")) role = "steering";
  else if (name.includes("aero")) role = "aero";
  else if (axle) role = "axle";
  return { axle, role };
}

function filterVehicleModel(model, focus) {
  const points = model.points.filter((point) => pointVisibleForFocus(point, focus));
  const pointIds = new Set(points.map((point) => point.id));
  const links = model.links.filter((link) => (
    pointIds.has(link.from) && pointIds.has(link.to) && linkVisibleForFocus(link, focus)
  ));
  if (points.length >= 2) return { points, links };
  if (focus.role === "mass") {
    return {
      points: model.points.filter((point) => ["mass", "effective-mass"].includes(point.role)),
      links: [],
    };
  }
  return {
    points: model.points.filter((point) => (
      !point.detail
      && point.role !== "mass"
      && point.role !== "effective-mass"
    )),
    links: model.links.filter((link) => !link.detail),
  };
}

function pointVisibleForFocus(point, focus) {
  if (focus.role === "mass") return ["mass", "effective-mass"].includes(point.role);
  if (point.role === "mass" || point.role === "effective-mass") return false;
  if (focus.role === "geometry") return geometryPointRoles().includes(point.role);
  if (!focus.axle) return !point.detail;
  if (point.axle && point.axle !== focus.axle) return false;
  if (focus.role === "actuation") {
    return ["actuation", "bellcrank", "stabar", "upright", "wheel", "hardpoint"].includes(point.role);
  }
  if (focus.role === "hardpoints") {
    return ["hardpoint", "upright", "wheel", "steering"].includes(point.role);
  }
  if (focus.role === "wheel") {
    return ["wheel", "upright", "steering", "hardpoint"].includes(point.role);
  }
  if (focus.role === "steering") {
    return ["steering", "wheel", "upright", "hardpoint"].includes(point.role);
  }
  return !point.detail;
}

function linkVisibleForFocus(link, focus) {
  if (focus.role === "mass") return false;
  if (focus.role === "geometry") return geometryLinkRoles().includes(link.role);
  if (!focus.axle) return !link.detail;
  if (link.axle && link.axle !== focus.axle) return false;
  if (focus.role === "actuation") {
    return ["pushrod", "shock", "bellcrank", "stabar", "upright", "wheel"].includes(link.role);
  }
  if (focus.role === "hardpoints") {
    return ["lower", "upper", "upright", "steering", "wheel"].includes(link.role);
  }
  if (focus.role === "wheel") {
    return ["upright", "wheel", "steering", "lower", "upper"].includes(link.role);
  }
  if (focus.role === "steering") {
    return ["steering", "wheel", "upright"].includes(link.role);
  }
  return !link.detail;
}

function geometryPointRoles() {
  return ["hardpoint", "upright", "wheel", "steering", "actuation", "bellcrank", "stabar"];
}

function geometryLinkRoles() {
  return ["lower", "upper", "upright", "steering", "wheel", "pushrod", "shock", "bellcrank", "stabar"];
}

function drawMiniVehiclePreview(canvas, data, group) {
  const width = Math.max(48, Math.floor(canvas.clientWidth || 58));
  const height = Math.max(30, Math.floor(canvas.clientHeight || 36));
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * dpr);
  canvas.height = Math.floor(height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const area = PARAMETER_AREAS.find((item) => item.id === group) || PARAMETER_AREAS[0];
  if (area.visual === "aero") {
    drawMiniHeatmap(ctx, width, height, data.aero?.downforce_table_n);
    return;
  }
  if (area.visual === "powertrain") {
    drawMiniPowertrain(ctx, width, height, data);
    return;
  }
  if (area.visual === "suspension") {
    drawMiniCurves(ctx, width, height);
    return;
  }
  if (area.visual === "tires") {
    drawMiniTires(ctx, width, height);
    return;
  }

  const model = filterVehicleModel(buildVehicleGeometry(data), sectionFocus(group));
  if (!model.points.length) return;
  const projected = model.points.map((point) => ({
    ...point,
    ...projectPointWithAngles(point, "iso", DEFAULT_VEHICLE_YAW, DEFAULT_VEHICLE_PITCH),
  }));
  const bounds = projected.reduce(
    (acc, point) => ({
      minX: Math.min(acc.minX, point.u),
      maxX: Math.max(acc.maxX, point.u),
      minY: Math.min(acc.minY, point.v),
      maxY: Math.max(acc.maxY, point.v),
    }),
    { minX: Infinity, maxX: -Infinity, minY: Infinity, maxY: -Infinity },
  );
  const spanX = Math.max(0.1, bounds.maxX - bounds.minX);
  const spanY = Math.max(0.1, bounds.maxY - bounds.minY);
  const scale = Math.min((width - 10) / spanX, (height - 8) / spanY);
  const map = new Map(projected.map((point) => [
    point.id,
    {
      ...point,
      x2: (point.u - (bounds.minX + bounds.maxX) / 2) * scale + width / 2,
      y2: height / 2 - (point.v - (bounds.minY + bounds.maxY) / 2) * scale,
    },
  ]));
  ctx.save();
  ctx.lineCap = "round";
  model.links.forEach((link) => {
    const from = map.get(link.from);
    const to = map.get(link.to);
    if (!from || !to) return;
    ctx.strokeStyle = link.color;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(from.x2, from.y2);
    ctx.lineTo(to.x2, to.y2);
    ctx.stroke();
  });
  [...map.values()].sort((a, b) => a.depth - b.depth).forEach((point) => {
    const radius = ["mass", "effective-mass"].includes(point.role) ? 4 : 2.4;
    ctx.fillStyle = point.color;
    ctx.beginPath();
    ctx.arc(point.x2, point.y2, radius, 0, Math.PI * 2);
    ctx.fill();
  });
  ctx.restore();
}

function drawMiniHeatmap(ctx, width, height, table) {
  const rows = Array.isArray(table) && table.length ? table : [[0, 1], [1, 0]];
  const range = finiteRange(rows.flat());
  const min = range?.min ?? 0;
  const max = range?.max ?? 0;
  const cellW = width / Math.max(1, rows[0].length);
  const cellH = height / Math.max(1, rows.length);
  rows.forEach((row, rowIndex) => {
    row.forEach((value, colIndex) => {
      const t = max === min ? 0.5 : (Number(value) - min) / (max - min);
      ctx.fillStyle = heatColor(t);
      ctx.fillRect(colIndex * cellW, rowIndex * cellH, Math.ceil(cellW), Math.ceil(cellH));
    });
  });
}

function drawMiniPowertrain(ctx, width, height, data) {
  const palette = canvasPalette();
  const nodes = POWERTRAIN_MAIN_LOOP.length;
  const lineY = height * 0.62;
  ctx.strokeStyle = palette.blue;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(8, lineY);
  ctx.lineTo(width - 8, lineY);
  ctx.stroke();
  for (let index = 0; index < nodes; index += 1) {
    const x = 9 + index * ((width - 18) / Math.max(1, nodes - 1));
    ctx.fillStyle = palette.surface;
    ctx.strokeStyle = index === nodes - 1 ? palette.green : palette.blue;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.rect(x - 5, lineY - 7, 10, 14);
    ctx.fill();
    ctx.stroke();
  }
  const controlX = width * 0.5;
  const controlY = height * 0.24;
  ctx.setLineDash([3, 3]);
  ctx.strokeStyle = palette.amber;
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.moveTo(controlX, controlY + 6);
  ctx.lineTo(width * 0.42, lineY - 8);
  ctx.moveTo(controlX, controlY + 6);
  ctx.lineTo(width * 0.62, lineY - 8);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = state.dark ? "#2b2415" : "#fff7e8";
  ctx.strokeStyle = palette.amber;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(controlX - 9, controlY - 6, 18, 12, 3);
  else ctx.rect(controlX - 9, controlY - 6, 18, 12);
  ctx.fill();
  ctx.stroke();
}

function drawMiniCurves(ctx, width, height) {
  const palette = canvasPalette();
  [[palette.blue, 0.3], [palette.green, 0.68]].forEach(([color, phase]) => {
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.beginPath();
    for (let index = 0; index <= 28; index += 1) {
      const x = (index / 28) * width;
      const y = height * (0.52 - 0.32 * Math.sin(index / 4 + phase));
      if (index === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  });
}

function drawMiniTires(ctx, width, height) {
  const palette = canvasPalette();
  [[0.3, 0.28], [0.7, 0.28], [0.3, 0.72], [0.7, 0.72]].forEach(([xFrac, yFrac], index) => {
    ctx.fillStyle = state.dark ? "#0a0d13" : "#edf1f4";
    ctx.strokeStyle = index < 2 ? palette.blue : palette.green;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.ellipse(width * xFrac, height * yFrac, 5, 9, 0.2, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  });
}

function drawPreviewGrid(ctx, width, height) {
  ctx.save();
  ctx.strokeStyle = state.dark ? "rgba(74, 88, 102, 0.46)" : "rgba(196, 210, 222, 0.62)";
  ctx.lineWidth = 1;
  for (let x = 36; x < width; x += 72) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
    ctx.stroke();
  }
  for (let y = 36; y < height; y += 72) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
    ctx.stroke();
  }
  ctx.restore();
}

function drawGyrationShell(ctx, point, scale, view = "iso") {
  const radius = Math.max(14, Math.min(190, point.shellRadiusM * scale));
  ctx.save();
  ctx.fillStyle = state.dark ? "rgba(194, 70, 111, 0.12)" : "rgba(194, 70, 111, 0.1)";
  ctx.strokeStyle = state.dark ? "rgba(255, 157, 190, 0.42)" : "rgba(194, 70, 111, 0.36)";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(point.x2, point.y2, radius, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  if (view === "side") {
    ctx.beginPath();
    ctx.moveTo(point.x2 - radius * 0.78, point.y2);
    ctx.lineTo(point.x2 + radius * 0.78, point.y2);
    ctx.stroke();
  } else if (view !== "top") {
    ctx.beginPath();
    ctx.ellipse(point.x2, point.y2, radius, radius * 0.34, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.restore();
}

function drawCylinder(ctx, from, to, link) {
  if (!from || !to) return;
  const width = link.width || 5;
  const opacity = Number.isFinite(link.opacity) ? clamp(link.opacity, 0.08, 1) : 1;
  const shadowOpacity = (state.dark ? 0.45 : 0.2) * opacity;
  const highlightOpacity = 0.45 * opacity;
  ctx.save();
  ctx.lineCap = "round";
  ctx.strokeStyle = state.dark
    ? `rgba(0,0,0,${shadowOpacity})`
    : `rgba(16,25,34,${shadowOpacity})`;
  ctx.lineWidth = width + 3;
  ctx.beginPath();
  ctx.moveTo(from.x2, from.y2 + 1.5);
  ctx.lineTo(to.x2, to.y2 + 1.5);
  ctx.stroke();
  ctx.strokeStyle = opacity < 1 ? colorWithAlpha(link.color, opacity) : link.color;
  ctx.lineWidth = width;
  ctx.beginPath();
  ctx.moveTo(from.x2, from.y2);
  ctx.lineTo(to.x2, to.y2);
  ctx.stroke();
  ctx.strokeStyle = `rgba(255,255,255,${highlightOpacity})`;
  ctx.lineWidth = Math.max(1, width * 0.28);
  ctx.beginPath();
  ctx.moveTo(from.x2, from.y2 - width * 0.22);
  ctx.lineTo(to.x2, to.y2 - width * 0.22);
  ctx.stroke();
  ctx.restore();
}

function drawSphere(ctx, point) {
  const radius = point.radius || 5;
  if (radius <= 0) return;
  const selected = point.id === state.geometrySelectedPointId || point.id === state.massSelectedPointId
    || (isMassPreviewArea() && isSelectedMassComponent(point));
  const hovered = point.id === state.geometryHoverPointId || point.id === state.massHoverPointId;
  const opacity = Number.isFinite(point.opacity) ? clamp(point.opacity, 0.12, 1) : 1;
  const gradient = ctx.createRadialGradient(point.x2 - radius * 0.35, point.y2 - radius * 0.45, 1, point.x2, point.y2, radius);
  gradient.addColorStop(0, "#ffffff");
  gradient.addColorStop(0.28, point.color);
  gradient.addColorStop(1, state.dark ? "#090c11" : "#24313f");
  ctx.save();
  if (hovered || selected) {
    ctx.strokeStyle = selected ? canvasPalette().amber : canvasPalette().blue;
    ctx.lineWidth = selected ? 3 : 2;
    ctx.beginPath();
    ctx.arc(point.x2, point.y2, radius + (selected ? 8 : 5), 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.globalAlpha = opacity;
  ctx.fillStyle = state.dark ? "rgba(0,0,0,0.36)" : "rgba(16,25,34,0.18)";
  ctx.beginPath();
  ctx.ellipse(point.x2 + 1.5, point.y2 + 2.5, radius * 1.05, radius * 0.75, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = gradient;
  ctx.beginPath();
  ctx.arc(point.x2, point.y2, radius, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

function buildVehicleGeometry(data) {
  const points = [];
  const links = [];
  const pointById = new Set();
  const massProperties = [];
  const addPoint = (id, raw, group, radius = 5, meta = {}) => {
    const point = toPoint(raw);
    if (!point) return null;
    const mapped = {
      id,
      x: point[0],
      y: point[1],
      z: point[2],
      group,
      radius,
      color: pointColor(group),
      role: meta.role || group,
      axle: meta.axle || null,
      side: meta.side || null,
      detail: Boolean(meta.detail),
      shellRadiusM: meta.shellRadiusM || 0,
      sourcePath: meta.sourcePath || null,
      sourceSign: meta.sourceSign || [1, 1, 1],
      sourceLabel: meta.sourceLabel || "",
      massKg: Number.isFinite(meta.massKg) ? meta.massKg : null,
      inertiaKgM2: meta.inertiaKgM2 || null,
      aggregate: Boolean(meta.aggregate),
      sourceCount: Number.isFinite(meta.sourceCount) ? meta.sourceCount : null,
      opacity: Number.isFinite(meta.opacity) ? meta.opacity : 1,
    };
    points.push(mapped);
    pointById.add(id);
    return mapped;
  };
  const addLink = (from, to, group, width = 5, meta = {}) => {
    if (pointById.has(from) && pointById.has(to)) {
      links.push({
        from,
        to,
        group,
        width,
        color: linkColor(group),
        role: meta.role || group,
        axle: meta.axle || null,
        detail: Boolean(meta.detail),
        opacity: Number.isFinite(meta.opacity) ? meta.opacity : 1,
      });
    }
  };
  const addMassProperty = (rawCg, mass, inertia, meta = {}) => {
    const cg = toPoint(rawCg);
    const massValue = Number(mass);
    if (!cg || !Number.isFinite(massValue) || massValue <= 0) return;
    massProperties.push({ cg, mass: massValue, inertia });
    if (meta.id) {
      addPoint(meta.id, cg, "mass", massRadius(massValue), {
        role: "mass",
        axle: meta.axle || null,
        side: meta.side || null,
        sourceLabel: meta.label || "",
        massKg: massValue,
        inertiaKgM2: inertia,
        sourcePath: meta.sourcePath || null,
      });
    }
  };

  addMassProperty(data.sprung_mass?.cg_m, data.sprung_mass?.mass_kg, data.sprung_mass?.inertia_kg_m2, {
    id: "sprung-mass",
    label: "Sprung mass",
    sourcePath: ["sprung_mass"],
  });
  addMassProperty(data.driver_mass?.cg_m, data.driver_mass?.mass_kg, data.driver_mass?.inertia_kg_m2, {
    id: "driver-mass",
    label: "Driver mass",
    sourcePath: ["driver_mass"],
  });
  ["front", "rear"].forEach((axleName) => {
    const axle = data[axleName];
    if (!axle) return;
    const architecture = String(data.architecture?.[axleName] || "");
    ["left", "right"].forEach((sideName) => {
      addAxleSide(axleName, sideName, axle, architecture, addPoint, addLink);
      collectAxleMasses(axleName, sideName, axle, addMassProperty);
    });
    if (architecture.includes("stabar")) {
      addLink(`${axleName}-left-stabar-bar`, `${axleName}-right-stabar-bar`, "stabar", 4, {
        axle: axleName,
        role: "stabar",
        detail: true,
      });
    }
  });
  const aggregate = aggregateMassProperties(massProperties);
  if (aggregate) {
    addPoint("vehicle-mass", aggregate.cg, "mass", massRadius(aggregate.mass), {
      role: "effective-mass",
      shellRadiusM: aggregate.gyrationRadius,
      opacity: 0.3,
      sourceLabel: "Effective mass",
      massKg: aggregate.mass,
      inertiaKgM2: aggregate.inertia,
      aggregate: true,
      sourceCount: aggregate.count,
    });
  }
  return { points, links };
}

function collectAxleMasses(axleName, sideName, axle, addMassProperty) {
  const side = sideName === "right" ? -1 : 1;
  const mirror = (raw) => {
    const point = toPoint(raw);
    if (!point) return null;
    return [point[0], point[1] * side, point[2]];
  };
  Object.entries(axle.masses || {}).forEach(([name, mass]) => {
    addMassProperty(mirror(mass.cg_m), mass.mass_kg, mass.inertia_kg_m2, {
      id: `${axleName}-${sideName}-${name}-mass`,
      axle: axleName,
      side: sideName,
      label: `${humanizeToken(axleName)} ${humanizeToken(sideName)} ${humanizeToken(name)} mass`,
      sourcePath: [axleName, "masses", name],
    });
  });
}

function aggregateMassProperties(masses) {
  const validMasses = masses.filter((item) => Number.isFinite(item.mass) && item.mass > 0 && toPoint(item.cg));
  const totalMass = validMasses.reduce((sum, item) => sum + item.mass, 0);
  if (!totalMass) return null;
  const cg = [0, 1, 2].map((idx) => (
    validMasses.reduce((sum, item) => sum + item.cg[idx] * item.mass, 0) / totalMass
  ));
  const inertia = [0, 0, 0];
  validMasses.forEach((item) => {
    const diag = inertiaDiagonal(item.inertia);
    const dx = item.cg[0] - cg[0];
    const dy = item.cg[1] - cg[1];
    const dz = item.cg[2] - cg[2];
    inertia[0] += diag[0] + item.mass * (dy * dy + dz * dz);
    inertia[1] += diag[1] + item.mass * (dx * dx + dz * dz);
    inertia[2] += diag[2] + item.mass * (dx * dx + dy * dy);
  });
  const meanInertia = (inertia[0] + inertia[1] + inertia[2]) / 3;
  return {
    mass: totalMass,
    cg,
    inertia,
    gyrationRadius: Math.max(0.08, Math.min(0.95, Math.sqrt(meanInertia / totalMass))),
    count: validMasses.length,
  };
}

function inertiaDiagonal(inertia) {
  if (!Array.isArray(inertia)) return [0, 0, 0];
  if (inertia.every((value) => Number.isFinite(Number(value)))) {
    return inertia.slice(0, 3).map((value) => Math.max(0, Number(value)));
  }
  return [0, 1, 2].map((idx) => {
    const value = Number(inertia[idx]?.[idx]);
    return Number.isFinite(value) && value > 0 ? value : 0;
  });
}

function addAxleSide(axleName, sideName, axle, architecture, addPoint, addLink) {
  const side = sideName === "right" ? -1 : 1;
  const prefix = `${axleName}-${sideName}`;
  const hasBellcrank = architecture.includes("bellcrank");
  const hasStabar = architecture.includes("stabar");
  const suspension = axle.suspension || {};
  const steering = axle.steering || {};
  const actuation = axle.actuation || {};
  const shock = actuation.shock || {};
  const bellcrank = actuation.bellcrank || {};
  const pickups = bellcrank.pickups_m || {};
  const stabar = actuation.stabar || {};
  const mirror = (raw) => {
    const point = toPoint(raw);
    if (!point) return null;
    return [point[0], point[1] * side, point[2]];
  };
  const source = (...parts) => [axleName, ...parts];
  const pointMeta = (role, detail = false, sourcePath = null, label = "") => ({
    axle: axleName,
    side: sideName,
    role,
    detail,
    sourcePath,
    sourceSign: [1, side, 1],
    sourceLabel: label
      ? `${humanizeToken(axleName)} ${humanizeToken(sideName)} ${label}`
      : "",
  });
  const linkMeta = (role, detail = false, extra = {}) => ({ axle: axleName, role, detail, ...extra });
  const referenceLink = { opacity: 0.32 };

  addPoint(`${prefix}-lower-fore-i`, mirror(suspension.lower_fore_i_m), "hardpoint", 5, pointMeta("hardpoint", false, source("suspension", "lower_fore_i_m"), "lower fore inner"));
  addPoint(`${prefix}-lower-aft-i`, mirror(suspension.lower_aft_i_m), "hardpoint", 5, pointMeta("hardpoint", false, source("suspension", "lower_aft_i_m"), "lower aft inner"));
  addPoint(`${prefix}-lower-o`, mirror(suspension.lower_o_m), "upright", 6, pointMeta("upright", false, source("suspension", "lower_o_m"), "lower outer"));
  addPoint(`${prefix}-upper-fore-i`, mirror(suspension.upper_fore_i_m), "hardpoint", 5, pointMeta("hardpoint", false, source("suspension", "upper_fore_i_m"), "upper fore inner"));
  addPoint(`${prefix}-upper-aft-i`, mirror(suspension.upper_aft_i_m), "hardpoint", 5, pointMeta("hardpoint", false, source("suspension", "upper_aft_i_m"), "upper aft inner"));
  addPoint(`${prefix}-upper-o`, mirror(suspension.upper_o_m), "upright", 6, pointMeta("upright", false, source("suspension", "upper_o_m"), "upper outer"));
  addPoint(`${prefix}-tie-o`, mirror(suspension.tie_o_m), "steering", 5, pointMeta("steering", false, source("suspension", "tie_o_m"), "tie rod outer"));
  addPoint(`${prefix}-wheel-center`, mirror(suspension.wheel_center_m), "wheel", 7, pointMeta("wheel", false, source("suspension", "wheel_center_m"), "wheel center"));
  addPoint(`${prefix}-rack`, mirror(steering.rack_pickup_m), "steering", 5, pointMeta("steering", false, source("steering", "rack_pickup_m"), "rack pickup"));
  addPoint(`${prefix}-rod`, mirror(actuation.rod_mount_m), "actuation", 5, pointMeta("actuation", true, source("actuation", "rod_mount_m"), "rod mount"));
  addPoint(`${prefix}-shock-mount`, mirror(shock.mount_m), "actuation", 5, pointMeta("actuation", true, source("actuation", "shock", "mount_m"), "shock mount"));
  if (hasBellcrank) {
    addPoint(`${prefix}-bellcrank-pivot`, mirror(bellcrank.pivot_m), "bellcrank", 6, pointMeta("bellcrank", true, source("actuation", "bellcrank", "pivot_m"), "bellcrank pivot"));
    addPoint(`${prefix}-bellcrank-rod`, mirror(pickups.rod), "bellcrank", 5, pointMeta("bellcrank", true, source("actuation", "bellcrank", "pickups_m", "rod"), "bellcrank rod pickup"));
    addPoint(`${prefix}-bellcrank-shock`, mirror(pickups.shock), "bellcrank", 5, pointMeta("bellcrank", true, source("actuation", "bellcrank", "pickups_m", "shock"), "bellcrank shock pickup"));
    if (hasStabar) {
      addPoint(`${prefix}-bellcrank-stabar`, mirror(pickups.stabar), "bellcrank", 5, pointMeta("bellcrank", true, source("actuation", "bellcrank", "pickups_m", "stabar"), "bellcrank stabar pickup"));
    }
  }
  if (hasStabar) {
    addPoint(`${prefix}-stabar-arm`, mirror(stabar.arm_end_m), "stabar", 5, pointMeta("stabar", true, source("actuation", "stabar", "arm_end_m"), "stabar arm end"));
    addPoint(`${prefix}-stabar-bar`, mirror(stabar.bar_end_m), "stabar", 5, pointMeta("stabar", true, source("actuation", "stabar", "bar_end_m"), "stabar bar end"));
  }

  addLink(`${prefix}-lower-fore-i`, `${prefix}-lower-o`, "lower", 6, linkMeta("lower"));
  addLink(`${prefix}-lower-aft-i`, `${prefix}-lower-o`, "lower", 6, linkMeta("lower"));
  addLink(`${prefix}-upper-fore-i`, `${prefix}-upper-o`, "upper", 5, linkMeta("upper"));
  addLink(`${prefix}-upper-aft-i`, `${prefix}-upper-o`, "upper", 5, linkMeta("upper"));
  addLink(`${prefix}-upper-o`, `${prefix}-lower-o`, "upright", 7, linkMeta("upright"));
  addLink(`${prefix}-rack`, `${prefix}-tie-o`, "steering", 4, linkMeta("steering"));
  addLink(`${prefix}-tie-o`, `${prefix}-wheel-center`, "steering", 4, linkMeta("steering", false, referenceLink));
  addLink(`${prefix}-upper-o`, `${prefix}-wheel-center`, "wheel", 3, linkMeta("wheel", false, referenceLink));
  addLink(`${prefix}-lower-o`, `${prefix}-wheel-center`, "wheel", 3, linkMeta("wheel", false, referenceLink));
  const rodTarget = String(actuation.rod_to || "lower").includes("upper") ? "upper-o" : "lower-o";
  addLink(`${prefix}-rod`, `${prefix}-${rodTarget}`, "pushrod", 4, linkMeta("pushrod", true, referenceLink));
  const bellcrankSocketRoles = hasStabar ? ["rod", "shock", "stabar"] : ["rod", "shock"];
  const bellcrankOrder = hasBellcrank ? normalizeBellcrankOrder(bellcrank.order, bellcrankSocketRoles) : [];
  const bellcrankSocketByRole = Object.fromEntries(bellcrankOrder.map((role, index) => [role, bellcrankSocketRoles[index]]));
  const bellcrankTarget = (role) => `${prefix}-bellcrank-${bellcrankSocketByRole[role] || role}`;
  if (hasBellcrank) {
    addLink(`${prefix}-rod`, bellcrankTarget("rod"), "pushrod", 5, linkMeta("pushrod", true));
    addLink(`${prefix}-shock-mount`, bellcrankTarget("shock"), "shock", 6, linkMeta("shock", true));
  } else {
    addLink(`${prefix}-shock-mount`, `${prefix}-rod`, "shock", 6, linkMeta("shock", true));
  }
  if (hasStabar) {
    addLink(`${prefix}-stabar-arm`, `${prefix}-stabar-bar`, "stabar", 4, linkMeta("stabar", true));
    if (hasBellcrank) {
      addLink(`${prefix}-stabar-arm`, bellcrankTarget("stabar"), "stabar", 4, linkMeta("stabar", true));
    }
  }
  if (hasBellcrank) {
    const outline = ["pivot", ...bellcrankOutlineOrder(bellcrank, bellcrankSocketRoles), "pivot"];
    for (let i = 1; i < outline.length; i++) {
      addLink(`${prefix}-bellcrank-${outline[i-1]}`, `${prefix}-bellcrank-${outline[i]}`, "bellcrank", 5, linkMeta("bellcrank", true));
    }
  }

}

function bellcrankOutlineOrder(bellcrank, roles) {
  // Match modelica_generator._pickup_order on the left geometry before mirroring.
  if (!toPoint(bellcrank.pivot_m) || !toPoint(bellcrank.axis) || !Math.hypot(...bellcrank.axis)
      || roles.some(role => !toPoint(bellcrank.pickups_m?.[role]))) return roles;
  const dot = (a, b) => a.reduce((sum, value, i) => sum + value * b[i], 0);
  const normal = bellcrank.axis.map(value => value / Math.hypot(...bellcrank.axis));
  const reference = Math.abs(normal[2]) > 0.9 ? [1, 0, 0] : [0, 0, 1];
  const projected = reference.map((value, i) => value - dot(reference, normal) * normal[i]);
  const e1 = projected.map(value => value / Math.hypot(...projected));
  const e2 = [normal[1]*e1[2] - normal[2]*e1[1], normal[2]*e1[0] - normal[0]*e1[2], normal[0]*e1[1] - normal[1]*e1[0]];
  const angle = Object.fromEntries(roles.map(role => {
    const offset = bellcrank.pickups_m[role].map((value, i) => value - bellcrank.pivot_m[i]);
    return [role, Math.atan2(dot(offset, e2), dot(offset, e1))];
  }));
  const anchor = roles.reduce((a, b) => bellcrank.pickups_m[a][2] <= bellcrank.pickups_m[b][2] ? a : b);
  const sweep = role => ((angle[role] - angle[anchor]) % (2*Math.PI) + 2*Math.PI) % (2*Math.PI);
  return [...roles].sort((a, b) => sweep(a) - sweep(b));
}

function toPoint(raw) {
  if (!Array.isArray(raw) || raw.length < 3) return null;
  const point = raw.slice(0, 3).map(Number);
  return point.every(Number.isFinite) ? point : null;
}

function pointColor(group) {
  const palette = canvasPalette();
  return {
    hardpoint: palette.blue,
    upright: state.dark ? "#8794a1" : "#687683",
    steering: palette.green,
    wheel: state.dark ? "#8b96a2" : "#7e8994",
    actuation: palette.red,
    bellcrank: palette.amber,
    stabar: state.dark ? "#b3a6d8" : "#8b7ab8",
    mass: palette.magenta,
    inertia: state.dark ? "#94bdc8" : "#5c95a5",
  }[group] || palette.blue;
}

function linkColor(group) {
  const palette = canvasPalette();
  return {
    lower: state.dark ? "#7fa8c8" : "#4f7fa8",
    upper: palette.green,
    upright: state.dark ? "#8794a1" : "#687683",
    steering: palette.green,
    wheel: state.dark ? "#8995a1" : "#84909a",
    pushrod: state.dark ? "#92bea6" : "#5e987c",
    shock: palette.red,
    bellcrank: palette.amber,
    stabar: state.dark ? "#b3a6d8" : "#8b7ab8",
    inertia: state.dark ? "#94bdc8" : "#5c95a5",
  }[group] || palette.muted;
}

function massRadius(mass) {
  return Math.max(6, Math.min(30, 4 + Math.cbrt(mass) * 3.2));
}

function inertiaRodLengths(inertia, mass) {
  if (!Array.isArray(inertia) || inertia.length < 3) return [0.12, 0.12, 0.12];
  return [0, 1, 2].map((idx) => {
    const value = Number(inertia[idx]?.[idx]);
    if (!Number.isFinite(value) || value <= 0) return 0.12;
    return Math.max(0.06, Math.min(0.55, Math.sqrt(value / Math.max(1, mass)) * 0.8));
  });
}

function wireVehicleCanvas() {
  const canvas = document.getElementById("vehicle-canvas");
  canvas.addEventListener("contextmenu", (event) => event.preventDefault());
  canvas.addEventListener("pointerdown", (event) => {
    if (isArchitecturePreviewArea()) {
      const hotspot = hitTestArchitectureHotspot(event);
      if (hotspot) {
        selectArchitectureHotspot(hotspot);
        event.preventDefault();
      }
      return;
    }
    if (isMassPreviewArea()) {
      if (isPanClick(event)) {
        startPreviewDrag(event, "pan");
        return;
      }
      if (event.button !== 0) return;
      const hit = hitTestMassPoint(event);
      if (hit) {
        selectMassPoint(hit);
        event.preventDefault();
      } else {
        selectMassPoint(null);
        startPreviewDrag(event, "rotate");
      }
      return;
    }
    if (isSurfaceMapPreviewArea()) {
      if (startTireSurfaceDrag(event)) return;
      return;
    }
    if (handleSuspensionPlotClick(event)) return;
    if (!isSpatialPreviewArea()) return;
    if (isPanClick(event)) {
      startPreviewDrag(event, "pan");
      return;
    }
    const hit = hitTestGeometryPoint(event);
    if (hit) {
      selectGeometryPoint(hit, { scroll: true });
      startGeometryDrag(event, hit);
      event.preventDefault();
      return;
    }
    if (event.button === 0) clearGeometrySelection();
    startPreviewDrag(event, "rotate");
  });
  canvas.addEventListener("mousedown", startMiddleCanvasPan);
  canvas.addEventListener("auxclick", suppressMiddleCanvasAuxAction);
  canvas.addEventListener("pointermove", (event) => {
    if (isArchitecturePreviewArea()) {
      updateArchitectureHover(event);
      return;
    }
    if (isMassPreviewArea()) {
      if (updatePreviewDrag(event)) return;
      updateMassHover(event);
      return;
    }
    if (state.geometryDrag) {
      updateGeometryDrag(event);
      return;
    }
    if (updateTireSurfaceDrag(event)) return;
    if (updatePreviewDrag(event)) return;
  });
  canvas.addEventListener("pointerup", (event) => {
    if (finishGeometryDrag(event.pointerId)) return;
    if (finishTireSurfaceDrag(event.pointerId)) return;
    if (finishPreviewDrag(event.pointerId)) return;
  });
  canvas.addEventListener("pointercancel", (event) => {
    if (finishGeometryDrag(event.pointerId)) return;
    if (finishTireSurfaceDrag(event.pointerId)) return;
    if (finishPreviewDrag(event.pointerId)) return;
  });
  canvas.addEventListener("wheel", handlePreviewWheel, { passive: false });
  window.addEventListener("mousemove", (event) => {
    if (updateTireSurfaceDrag(event)) return;
    if (updatePreviewDrag(event)) return;
  });
  window.addEventListener("mouseup", (event) => {
    const pointerId = dragPointerId(event);
    if (finishTireSurfaceDrag(pointerId)) return;
    if (finishPreviewDrag(pointerId)) return;
  });
  canvas.addEventListener("pointermove", updateGeometryHover);
  canvas.addEventListener("pointermove", updateSuspensionPlotHover);
  canvas.addEventListener("pointermove", updateTireSurfaceHover);
  canvas.addEventListener("pointerleave", () => {
    state.geometryHoverPointId = null;
    state.architectureHoverId = null;
    state.massHoverPointId = null;
    state.suspensionPlotHover = null;
    state.tireSurfaceDrag = null;
    state.tireSurfaceHover = null;
    canvas.classList.remove("geometry-hot");
    canvas.classList.remove("architecture-hot");
    canvas.classList.remove("mass-hot");
    canvas.classList.remove("kinematic-hot");
    canvas.classList.remove("tire-surface-hot");
    canvas.classList.remove("preview-panning");
    canvas.classList.remove("tire-surface-dragging");
    drawVehicleFromForm();
  });
  canvas.addEventListener("dblclick", resetPreviewCamera);
}

function wireGeometryEditor() {
  document.getElementById("geometry-deselect-btn").addEventListener("click", clearGeometrySelection);
  document.querySelectorAll("[data-geometry-axis]").forEach((button) => {
    button.addEventListener("click", () => setGeometryAxis(button.dataset.geometryAxis));
  });
  document.querySelectorAll("[data-geometry-coordinate]").forEach((input) => {
    input.addEventListener("input", () => {
      const point = selectedGeometryPoint();
      if (!point) return;
      const coordinates = ["x", "y", "z"].map((axis) => document.querySelector(`[data-geometry-coordinate="${axis}"]`));
      if (coordinates.some((entry) => !entry.value.trim() || !entry.checkValidity())) return;
      const values = coordinates.map((entry) => collectScalarValue(entry, "number", false));
      if (!values.every(Number.isFinite)) return;
      setGeometrySourceValues(point, values, { syncEditor: false });
    });
  });
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && activeParameterArea().visual === "suspension" && clearSuspensionPlotFocus()) {
      event.preventDefault();
      return;
    }
    if (event.key === "Escape" && canUseGeometryAxisShortcut() && clearGeometrySelection()) {
      event.preventDefault();
      return;
    }
    handleGeometryAxisShortcut(event);
  });
}

function isTextEntryTarget(target) {
  return Boolean(target?.closest?.("input, textarea, select, [contenteditable='true']"));
}

function wireSetupSplitter() {
  const splitter = document.getElementById("setup-splitter");
  const workspace = document.querySelector(".setup-workspace");
  if (!splitter || !workspace) return;
  applySetupPaneWidth();
  splitter.addEventListener("pointerdown", (event) => {
    const rect = workspace.getBoundingClientRect();
    state.setupResize = {
      pointerId: event.pointerId,
      left: rect.left,
    };
    splitter.classList.add("active");
    document.body.classList.add("resizing-panes");
    splitter.setPointerCapture(event.pointerId);
    event.preventDefault();
  });
  splitter.addEventListener("pointermove", (event) => {
    if (!state.setupResize || state.setupResize.pointerId !== event.pointerId) return;
    setSetupPaneWidth(event.clientX - state.setupResize.left, { redraw: false });
    drawVehicleFromForm();
  });
  splitter.addEventListener("pointerup", (event) => finishSetupResize(event.pointerId));
  splitter.addEventListener("pointercancel", (event) => finishSetupResize(event.pointerId));
  splitter.addEventListener("keydown", (event) => {
    const step = event.shiftKey ? 48 : 16;
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      setSetupPaneWidth(state.setupPaneWidth - step, { persist: true });
    }
    if (event.key === "ArrowRight") {
      event.preventDefault();
      setSetupPaneWidth(state.setupPaneWidth + step, { persist: true });
    }
    if (event.key === "Home") {
      event.preventDefault();
      setSetupPaneWidth(MIN_SETUP_PANE_WIDTH, { persist: true });
    }
    if (event.key === "End") {
      event.preventDefault();
      setSetupPaneWidth(setupPaneBounds().max, { persist: true });
    }
  });
}

function finishSetupResize(pointerId) {
  const resize = state.setupResize;
  if (!resize || resize.pointerId !== pointerId) return;
  state.setupResize = null;
  document.getElementById("setup-splitter")?.classList.remove("active");
  document.body.classList.remove("resizing-panes");
  localStorage.setItem("bobsim-setup-pane-width", String(Math.round(state.setupPaneWidth)));
  drawVehicleFromForm();
}

function resetVehicleView() {
  state.vehiclePreviewFit = null;
  state.vehiclePreviewView = "iso";
  state.vehiclePreviewYaw = DEFAULT_VEHICLE_YAW;
  state.vehiclePreviewPitch = DEFAULT_VEHICLE_PITCH;
  state.vehiclePreviewZoom = 1;
  state.vehiclePreviewPanX = 0;
  state.vehiclePreviewPanY = 0;
  drawVehicleFromForm();
}

function resetPreviewCamera() {
  if (isSurfaceMapPreviewArea()) resetTireSurfaceView();
  else if (isSpatialPreviewArea()) resetVehicleView();
}

function wireEvents() {
  configureDocumentationLinks();
  mountSimulationWorkspace();
  document.addEventListener("click", handleInfoPopupClick);
  document.getElementById("config-form").addEventListener("focusin", (event) => cacheUndoBaseline(event.target));
  document.getElementById("vehicle-name-input").addEventListener("change", (event) => {
    if (!event.target.value.trim()) {
      event.target.value = activeVehicleName();
      return;
    }
    setPrimitiveConfigValue(["vehicle", "name"], event.target.value.trim());
  });
  document.getElementById("refresh-btn").addEventListener("click", refresh);
  document.getElementById("theme-toggle-btn").addEventListener("click", toggleTheme);
  document.getElementById("reference-toggle-btn").addEventListener("click", toggleReferencePanel);
  document.getElementById("open-vehicle-start-btn").addEventListener("click", openVehicleStartModal);
  document.getElementById("start-retry-btn").addEventListener("click", refreshFromStart);
  document.getElementById("start-load-btn").addEventListener("click", loadVehicleFromStart);
  document.getElementById("start-create-btn").addEventListener("click", createVehicleFromStart);
  document.getElementById("start-active-btn").addEventListener("click", () => {
    state.vehicleStartOpen = false;
    renderVehicleStartModal();
  });
  document.getElementById("start-import-btn").addEventListener("click", () => {
    document.getElementById("start-import-input").click();
  });
  document.getElementById("start-import-input").addEventListener("change", (event) => {
    importVehicleFile(event.target.files?.[0]);
    event.target.value = "";
  });
  document.getElementById("toolchain-settings-btn").addEventListener("click", openModelicaToolchain);
  document.getElementById("toolchain-close-btn").addEventListener("click", closeModelicaToolchain);
  document.getElementById("toolchain-save-btn").addEventListener("click", saveOpenModelicaToolchain);
  document.getElementById("toolchain-reset-btn").addEventListener("click", resetOpenModelicaToolchain);
  document.getElementById("toolchain-modal").addEventListener("pointerdown", (event) => {
    if (event.target.id === "toolchain-modal") closeModelicaToolchain();
  });
  ["toolchain-omc-input", "toolchain-library-input"].forEach((id) => {
    document.getElementById(id).addEventListener("input", () => {
      state.toolchainInputsDirty = true;
    });
  });
  document.getElementById("architecture-connection-close").addEventListener("click", closeArchitectureConnectionModal);
  document.getElementById("architecture-connection-modal").addEventListener("pointerdown", (event) => {
    if (event.target.id === "architecture-connection-modal") closeArchitectureConnectionModal();
  });
  const connectionBody = document.getElementById("architecture-connection-body");
  connectionBody.addEventListener("pointerdown", (event) => {
    if (!event.target.closest?.("#architecture-connection-canvas")) return;
    const hotspot = hitTestArchitectureModalHotspot(event);
    if (hotspot?.type === "bellcrank-pickup" && startArchitecturePickupDrag(event, hotspot)) {
      event.preventDefault();
    }
  });
  connectionBody.addEventListener("pointermove", (event) => {
    if (state.architectureDrag && updateArchitecturePickupDrag(event)) {
      event.preventDefault();
      return;
    }
    if (event.target.closest?.("#architecture-connection-canvas")) updateArchitectureModalHover(event);
  });
  connectionBody.addEventListener("pointerup", (event) => {
    if (finishArchitecturePickupDrag(event.pointerId)) event.preventDefault();
  });
  connectionBody.addEventListener("pointercancel", (event) => {
    if (cancelArchitecturePickupDrag(event.pointerId)) event.preventDefault();
  });
  connectionBody.addEventListener("pointerleave", () => {
    if (state.architectureDrag) return;
    state.architectureModalHoverId = null;
    document.getElementById("architecture-connection-canvas")?.classList.remove("hot");
    drawArchitectureConnectionCanvas();
  });
  connectionBody.addEventListener("keydown", (event) => {
    const pickup = event.target.closest("[data-architecture-pickup]");
    if (!pickup || !["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    const index = Number(pickup.dataset.orderIndex);
    const count = connectionBody.querySelectorAll("[data-architecture-pickup]").length;
    const direction = ["ArrowUp", "ArrowLeft"].includes(event.key) ? -1 : 1;
    const target = (index + direction + count) % count;
    swapArchitectureOrderPickups(pickup.dataset.architecturePickup, index, target);
    connectionBody.querySelector(`[data-order-index="${target}"]`)?.focus();
  });
  connectionBody.addEventListener("click", (event) => {
    const pickup = event.target.closest("[data-architecture-pickup]");
    if (pickup) {
      selectArchitectureOrderPickup(pickup.dataset.architecturePickup, pickup.dataset.orderIndex);
      return;
    }

  });
  document.getElementById("kinematic-plot-close").addEventListener("click", () => closeSuspensionPlotModal());
  document.getElementById("kinematic-plot-modal").addEventListener("pointerdown", (event) => {
    if (event.target.id === "kinematic-plot-modal") closeSuspensionPlotModal();
  });
  document.getElementById("kinematic-plot-modal-canvas").addEventListener("pointermove", updateSuspensionPlotModalHover);
  document.getElementById("kinematic-plot-modal-canvas").addEventListener("pointerleave", () => {
    if (!state.suspensionPlotModalHover) return;
    state.suspensionPlotModalHover = null;
    drawSuspensionPlotModal();
  });
  document.addEventListener("input", (event) => {
    const key = event.target.dataset?.plotForceShare;
    if (!key) return;
    const value = Number(event.target.value);
    if (!Number.isFinite(value)) return;
    state.geometryPlotForceShares[key] = value;
    drawGeometryPlotPanel();
    drawSuspensionPlotModal();
  });
  document.getElementById("geometry-add-plot-btn").addEventListener("click", addGeometryPlotSelection);
  document.getElementById("geometry-plot-x-axis").addEventListener("change", (event) => {
    state.geometryPlotDraftX = event.target.value;
    state.geometryPlotDraftY = "";
    renderGeometryPlotControls();
  });
  document.getElementById("geometry-plot-y-axis").addEventListener("change", (event) => {
    state.geometryPlotDraftY = event.target.value;
    renderGeometryPlotControls();
  });
  document.getElementById("geometry-plot-close-buttons").addEventListener("click", (event) => {
    const remove = event.target.closest("[data-geometry-plot-remove]");
    if (remove) removeGeometryPlotSelection(remove.dataset.geometryPlotRemove);
  });
  document.getElementById("geometry-plot-canvas").addEventListener("pointermove", updateGeometryPlotHover);
  document.getElementById("geometry-plot-canvas").addEventListener("pointerleave", () => {
    if (!state.geometryPlotHover) return;
    state.geometryPlotHover = null;
    drawGeometryPlotPanel();
  });
  document.getElementById("geometry-plot-canvas").addEventListener("click", handleGeometryPlotClick);
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.toolchainModalOpen) {
      closeModelicaToolchain();
      event.preventDefault();
      return;
    }

    if (event.key === "Escape" && state.suspensionPlotModalKey) {
      closeSuspensionPlotModal();
      event.preventDefault();
      return;
    }
    if (event.key === "Escape" && state.architectureModalOpen) closeArchitectureConnectionModal();
  });
  document.addEventListener("click", (event) => {
    document.querySelectorAll(".model-menu[open]").forEach((menu) => {
      if (!menu.contains(event.target)) menu.open = false;
    });
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    document.querySelectorAll(".model-menu[open]").forEach((menu) => {
      menu.open = false;
      menu.querySelector("summary").focus();
    });
  });
  window.addEventListener("keydown", handleUndoShortcut);
  window.addEventListener("keydown", handleSetupStageKeys);
  document.getElementById("vehicle-library-picker").addEventListener("change", syncVehicleLibraryActions);
  document.getElementById("load-vehicle-btn").addEventListener("click", loadVehicleSource);
  document.getElementById("delete-vehicle-btn").addEventListener("click", deleteSelectedVehicleConfig);
  document.getElementById("vehicle-import-input").addEventListener("change", (event) => {
    importVehicleFile(event.target.files?.[0]);
    event.target.value = "";
  });
  document.getElementById("save-vehicle-btn").addEventListener("click", () => saveVehicleAs({ actionKey: "menu-save-vehicle" }));
  document.getElementById("save-raw-btn").addEventListener("click", saveRawVehicle);
  document.getElementById("run-workflow-btn").addEventListener("click", startSelectedWorkflow);
  document.getElementById("simulation-next-btn").addEventListener("click", () => {
    if (activeVehicleConfigReady()) openModelicaToolchain();
    else setView("setup");
  });
  document.getElementById("run-study-btn")?.addEventListener("click", saveActiveResults);
  document.getElementById("add-processing-btn")?.addEventListener("click", addProcessingWorkflow);
  document.getElementById("remove-processing-btn")?.addEventListener("click", removeSelectedProcessingWorkflow);
  document.getElementById("apply-sim-config-btn").addEventListener("click", applySimConfigEdits);
  document.getElementById("apply-study-config-btn")?.addEventListener("click", applyStudyConfigEdits);
  document.getElementById("save-study-config-btn")?.addEventListener("click", saveStudyConfigAs);
  document.getElementById("load-study-config-btn")?.addEventListener("click", loadSelectedStudyConfig);
  document.getElementById("delete-study-config-btn")?.addEventListener("click", deleteSelectedStudyConfig);
  document.getElementById("study-config-picker")?.addEventListener("change", (event) => {
    state.selectedStudyConfigSource = event.target.value;
    renderStudyConfigLibrary();
  });
  document.getElementById("run-log-menu").addEventListener("toggle", renderRunLog);
  document.getElementById("close-run-log").onclick = () => {
    document.getElementById("run-log-menu").open = false;
    document.querySelector("#run-log-menu summary").focus();
  };
  document.getElementById("clear-study-log-btn")?.addEventListener("click", () => {
    document.getElementById("study-job-log").textContent = "";
  });
  document.getElementById("rotation-sensitivity").addEventListener("input", (event) => {
    state.rotationSensitivity = Number(event.target.value);
    localStorage.setItem("bobsim-rotation-sensitivity", String(state.rotationSensitivity));
    renderVehicleControls();
  });
  document.getElementById("geometry-show-front").addEventListener("change", (event) => {
    updateGeometryAxleVisibility("front", event.target.checked);
  });
  document.getElementById("geometry-show-rear").addEventListener("change", (event) => {
    updateGeometryAxleVisibility("rear", event.target.checked);
  });
  document.getElementById("camera-home-btn").addEventListener("click", resetPreviewCamera);
  wireTravelControls();
  document.getElementById("geometry-expand-btn").addEventListener("click", toggleGeometryExpanded);
  document.getElementById("rail-primary-btn").addEventListener("click", async () => {
    if (["architecture", "setup"].includes(state.view)) await saveVehicleAs({ useNameInput: false, actionKey: "rail-save-vehicle" });
    else if (state.view === "studies") {
      state.resultsStatusMessage = "Refreshing archive";
      renderStudies();
      await refreshSavedResults();
      state.resultsStatusMessage = "";
      renderStudies();
    }
    else if (state.selectedSimulationId) workspaceAction(() => openSimulation(state.selectedSimulationId));
    else showSimulationCatalog();
  });
  document.getElementById("rail-secondary-btn").addEventListener("click", async () => {
    if (["architecture", "setup"].includes(state.view)) setView("architecture");
    else setView("setup");
  });
  document.querySelectorAll(".rail-item").forEach((button) => {
    button.addEventListener("click", () => workspaceAction(async () => {
      await saveSimulationEdits();
      if(window.BobSimStudies?.docked() && button.dataset.view!=='study'){
        window.BobSimStudies.leaveWorkspace(button.dataset.view);return;
      }
      setView(button.dataset.view);
    }));
  });
  document.querySelectorAll(".study-tab").forEach((button) => {
    button.addEventListener("click", () => {
      state.activeStudyTab = button.dataset.studyTab;
      syncStudyTabs();
    });
  });
  wireSetupSplitter();
  document.querySelectorAll("[data-geometry-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      state.activeGeometryTab = button.dataset.geometryTab;
      if (state.activeGeometryTab === "kinematics") queueKinematicsRefresh();
      drawVehicleFromForm();
    });
  });
  wireGeometryEditor();
  wireVehicleCanvas();
  window.addEventListener("resize", () => {
    applySetupPaneWidth();
    drawVehicleFromForm();
    drawArchitectureConnectionCanvas();
    drawSuspensionPlotModal();
    drawGeometryPlotPanel();
    drawResultPlotCanvas();
  });
}

async function refreshFromStart() {
  state.vehicleStartLoading = true;
  state.vehicleStartLoadFailed = false;
  state.vehicleStartError = "";
  renderVehicleStartModal();
  try {
    await refresh();
  } catch (error) {
    state.vehicleStartError = error.message || "Could not load the vehicle";
    state.vehicleStartLoadFailed = true;
  } finally {
    state.vehicleStartLoading = false;
    renderVehicleStartModal();
  }
}

wireEvents();
refreshFromStart();
let jobPolling = false;
async function pollActiveJobs() {
  if (jobPolling || !(state.status?.jobs || []).some(job => ['running','queued'].includes(job.status))) return;
  jobPolling = true;
  try {
    const previous = state.status.jobs;
    const payload = await api('/api/jobs', {activity:false});
    state.status.jobs = payload.jobs;
    const completed = previous.some(job => ['running','queued'].includes(job.status)
      && !payload.jobs.some(next => next.id === job.id && ['running','queued'].includes(next.status)));
    if (completed) await refreshSavedResults({activity:false});
    renderTopbar();
    renderRailActions();
    if (state.view === 'studies') renderStudies();
    // Polling must not replace a form, its focus, or unsaved simulation inputs.
    if (completed && state.view === 'standard' && !state.dirtySimConfig
        && !document.getElementById('simulation-detail')?.contains(document.activeElement)) renderStandard();
  } catch (error) {
    console.warn('Could not refresh job progress; retrying on the next poll', error);
  } finally {jobPolling = false;}
}
setInterval(pollActiveJobs, 2000);
