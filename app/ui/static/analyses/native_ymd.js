/* Native YMD configuration, expressed using the common backend field contract. */
(() => {
  'use strict';
  const defaults = Object.freeze({source_id: '', speeds: Object.freeze([10, 15, 20, 25]), workers: 2});

  function fields(settings = {}, sources = []) {
    const values = {...defaults, ...settings};
    return [
      {key: '["source_id"]', path: ['source_id'], id: 'op-source',
        label: 'Compiled vehicle', group: 'Model', kind: 'select',
        value: values.source_id || sources[0]?.id || '', choices: sources.map(source => source.id),
        choice_labels: Object.fromEntries(sources.map(source => [source.id, source.label])),
        disabled: !sources.length},
      {key: '["speeds"]', path: ['speeds'], id: 'op-speeds',
        label: 'Velocities', group: 'Simulation', kind: 'list', unit: 'm/s', value: values.speeds,
        array_shape: [values.speeds.length], array_element_kind: 'number', coordinate: false},
      {key: '["workers"]', path: ['workers'], id: 'op-workers',
        label: 'Workers', group: 'Execution', kind: 'integer', min: 1, max: 4, value: values.workers},
    ];
  }

  /** Convert a common form patch to settings, retaining backend validation too. */
  function settings(patch) {
    const source_id = patch['["source_id"]'];
    const speeds = patch['["speeds"]'];
    const workers = patch['["workers"]'];
    if (!source_id) throw new Error('Select a registered compiled vehicle.');
    if (!Array.isArray(speeds) || speeds.length < 1 || speeds.length > 16
        || speeds.some(speed => typeof speed !== 'number' || !Number.isFinite(speed) || speed <= 0 || speed > 100)
        || new Set(speeds).size !== speeds.length) {
      throw new Error('Velocities must contain 1–16 distinct numbers greater than 0 and at most 100 m/s.');
    }
    if (!Number.isInteger(workers) || workers < 1 || workers > 4) {
      throw new Error('Workers must be an integer from 1 to 4.');
    }
    return {source_id, speeds, workers};
  }

  globalThis.BobSimNativeYmd = Object.freeze({fields, settings});
})();
