/* Normalize execution adapters into the shared Study simulation contract. */
(() => {
  'use strict';
  const nativeId = 'native-ymd';
  // Preserve the recorded engine identifiers for qualification and import.
  function displayModel(model, workflow) {
    if (!model) return model;
    if (model.engine === 'BobLib.LiteDirect') {
      if (workflow === 'lap-qss') return {...model, engine:'QSS lap', fidelity:'Linked GGV'};
      return {...model, engine:'BobLib', fidelity:'Lite'};
    }
    if (model.engine === 'BobLib' && model.fidelity === 'MBD') {
      return {...model, fidelity:workflow === 'four-post' ? 'Axle rigs' : 'Full MBD'};
    }
    return model;
  }
  const configured = study => Boolean(study.operating_points && study.operating_points.enabled !== false
    && Array.isArray(study.operating_points.speeds));
  function present(study, sources = []) {
    const cases = study.run_plan?.cases || [];
    const analyses = study.analyses.map(analysis => {
      const assigned = cases.filter(item => item.analysis_id === analysis.id);
      const vehicles = assigned.map(item => study.vehicles.find(vehicle => vehicle.id === item.vehicle_id)).filter(Boolean);
      const invalid = assigned.some(item => !study.vehicles.some(vehicle => vehicle.id === item.vehicle_id))
        || cases.some(item => !study.analyses.some(entry => entry.id === item.analysis_id));
      const model = displayModel(analysis.model, analysis.workflow_id);
      const specification = analysis.model?.engine === 'BobLib.LiteDirect'
        ? analysis.specification?.filter(([label]) => label !== 'Engine') : analysis.specification;
      return {...analysis, model, specification, vehicles, case_count: assigned.length,
        requires: [analysis.ggv_source_id, analysis.racing_line_source_id].filter(Boolean),
        error: study.run_plan?.error || study.run_plan?.issues?.[analysis.id] || (invalid ? 'The run plan references an unavailable vehicle or simulation.' : '')};
    });
    if (configured(study)) {
      const settings = study.operating_points;
      const source = sources.find(item => item.id === settings.source_id);
      analyses.push({id: nativeId, name: 'YMD (registered vehicle)', workflow_id: 'ymd', model: {fidelity: 'Registered calibration'},
        vehicles: [], scope: `${source?.label || 'Compiled vehicle unavailable'} · Study variants not applied`,
        specification: [['Velocities', `${settings.speeds.join(', ')} m/s`]],
        case_count: settings.speeds.length,
        error: source && settings.speeds.length ? '' : 'Select an available compiled vehicle in YMD settings.'});
    }
    return {name: study.name, analyses};
  }
  function selectedCases(study, selection) {
    return (study.run_plan?.cases || []).filter(item => selection.analyses.includes(item.analysis_id));
  }
  globalThis.BobSimStudyPlan = Object.freeze({nativeId, displayModel, configured, present, selectedCases});
})();
