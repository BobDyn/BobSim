/* Standalone calibrated exports share the normal job queue and offline charts. */
(() => {
  const el = name => document.getElementById('lite-' + name);
  const dialog = el('studies'), form = el('form'), plot = el('plot');
  const field = name => form.elements.namedItem(name);
  const value = name => field(name).value;
  const vehicle = () => catalog.vehicles.find(v => v.id === value('vehicle'));
  const history = el('history'), speed = el('speed');
  let catalog, jobId, generation = 0, vehicleContext = '';
  const post = body => ({method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const active = job => ['queued', 'running'].includes(job.status);
  const describe = run => run.study === 'driver' ? 'Exact repeat · 120 Hz' : run.validation === 'paired' ? 'Full MBD comparison' : 'Prior qualification';
  const report = (text, error = false) => {
    el('status').textContent = text;
    el('status').toggleAttribute('data-error', error);
  };
  const fail = error => report(error.message, true);

  function draw(Plotly, run, rows) {
    const style = getComputedStyle(dialog);
    const color = name => style.getPropertyValue('--' + name).trim();
    const series = [];
    function trace(data, x, y, name, index, showlegend = true) {
      series.push({x: data.map(row => row[x]), y: data.map(row => row[y]), name, showlegend,
        type: 'scatter', mode: 'lines+markers', marker: {size: data.length > 50 ? 1 : 4},
        line: {width: 1.7, color: color('plot-series-' + index)}});
    }
    let x = 'Lateral acceleration (m/s²)', y;
    if (run.study === 'driver') {
      x = 'Distance (m)';
      y = 'Longitudinal velocity (m/s)';
      trace(rows, 'distance_m', 'chassis.core.velocity[1]', 'Longitudinal velocity', 0, false);
    } else if (run.study === 'lap') {
      x = 'Distance (m)';
      y = 'Speed (m/s)';
      trace(rows, 'station_m', 'speed_mps', 'Speed', 0, false);
    } else if (run.study === 'ymd') {
      y = 'Yaw moment (N m)';
      const slice = rows.filter(r => r.speed === Number(speed.value));
      function family(key, order, label, index) {
        for (const v of new Set(slice.map(r => r[key]))) {
          const line = slice.filter(r => r[key] === v).sort((a,b) => a[order] - b[order]);
          trace(line, 'ay', 'yaw_moment_Nm', label + ' ' + v + '°', index, false);
        }
      }
      family('beta_deg', 'steering_deg', 'Sideslip', 0);
      family('steering_deg', 'beta_deg', 'Steer', 1);
    } else {
      y = 'Longitudinal acceleration (m/s²)';
      const slice = rows.filter(r => r.speed_mps === Number(speed.value));
      trace(slice, 'ay_mps2', 'ax_accel_mps2', 'Drive', 0);
      trace(slice, 'ay_mps2', 'ax_brake_mps2', 'Brake', 1);
    }
    const axis = text => ({title: {text}, gridcolor: color('line'), zerolinecolor: color('muted')});
    return Plotly.react(plot, series, {xaxis: axis(x), yaxis: axis(y), margin: {l: 78, b: 65, t: 16, r: 25},
      font: {color: color('ink'), family: style.fontFamily}, paper_bgcolor: color('surface'),
      plot_bgcolor: color('surface'), legend: {orientation: 'h', y: 1.15}}, {responsive: true, displaylogo: false});
  }

  async function showTable() {
    const request = ++generation;
    const run = catalog.runs.find(r => r.id === history.value);
    el('download').hidden = true;
    el('metrics').textContent = '';
    speed.parentElement.hidden = true;
    window.Plotly?.purge(plot);
    if (!run) return;
    const url = '/api/compiled-studies/table?id=' + encodeURIComponent(run.id);
    const response = await fetch(url);
    if (!response.ok) throw new Error('The saved table is unavailable.');
    const [header, ...lines] = (await response.text()).trim().split(/\r?\n/);
    const keys = run.study === 'driver' ? header.slice(1, -1).split('","') : header.split(',');
    const rows = lines.map(line => {
      const values = line.split(',');
      return Object.fromEntries(keys.map((key, i) => [key, Number(values[i])]));
    });
    const Plotly = await window.loadResultCharts();
    if (request !== generation) return;
    speed.replaceChildren(...run.speeds_mps.map(v => new Option(v, v)));
    speed.parentElement.hidden = run.study === 'lap' || speed.length < 2;
    speed.onchange = () => draw(Plotly, run, rows).catch(fail);
    el('download').href = url;
    el('download').download = run.id + '.csv';
    el('download').hidden = false;
    const details = [describe(run), run.wall_s.toFixed(2) + ' s elapsed'];
    if (run.directions) details.push(run.directions + ' directions');
    if (run.front_fit_upper_rad) details.push('Front refit to ' + run.front_fit_upper_rad.toFixed(2) + ' rad');
    if (run.width_m) details.push(run.width_m.toFixed(3) + ' m width');
    if (run.samples_per_speed) details.push(run.samples_per_speed + ' samples per speed');
    if (run.study === 'ymd') details.push('Blue · constant sideslip', 'Orange · constant steer');
    if (run.study === 'lap') details.unshift(run.track.split('/').pop(), run.lap_time_s.toFixed(3) + ' s lap');
    if (run.study === 'driver') {
      details.unshift(run.track, run.lap_time_s.toFixed(3) + ' s lap');
      details.push(run.min_gap_m.toFixed(3) + ' m minimum estimated gap');
    }
    if (run.grid_limited) details.push('Speed grid limit reached');
    el('metrics').textContent = details.join('  ·  ');
    el('metrics').title = (run.study === 'driver' ? 'Repeat run ' : 'Comparison run ') + run.evidence;
    await draw(Plotly, run, rows);
  }

  function setWidth() {
    field('width').value = vehicle()?.width_m ?? '';
  }

  function results() {
    const source = vehicle();
    el('scope').textContent = !source ? catalog.issues?.[0] || 'Select a vehicle to view its results.'
      : source.pending ? 'The first run builds Lite for this vehicle using OpenModelica.' : source.base
      ? source.changed + ' changes from the base FMU · ' + source.editable + ' editable fields · ' + source.fixed
        + ' fixed fields checked · ' + (source.variant_id ? 'Saved Study vehicle' : 'Saved Setup')
      : 'This FMU uses its own calibration. ' + (source?.setup_error || 'Setup edits apply to separate runs.');
    const matches = catalog.runs.filter(r => r.study === value('study') && r.archive_sha256 === source?.archive);
    history.replaceChildren(...matches.map(r => new Option(
      [new Date(r.created * 1000).toLocaleString(), r.study === 'driver' ? r.track : r.speeds_mps.join(', ') + ' m/s',
       r.directions && r.directions + ' directions', r.front_fit_upper_rad && 'Refit', describe(r)].filter(Boolean).join(' · '), r.id)));
    history.disabled = !matches.length;
    if (!matches.length) history.add(new Option('No saved runs', ''));
    showTable().catch(fail);
  }

  function configure() {
    const lap = value('study') === 'lap', ggv = value('study') === 'ggv';
    const fixed = ggv && value('method') === 'fixed_ay', driver = value('study') === 'driver';
    form.querySelector('.lite-pair').hidden = !fixed;
    for (const [name, visible] of Object.entries({year: driver, validation: !driver, speeds: !driver,
      track: lap, width: lap, method: ggv,
      directions: lap || (ggv && !fixed), front_fit: lap || (ggv && !fixed), ay_max: fixed, ay_points: fixed})) {
      field(name).parentElement.hidden = !visible;
      field(name).disabled = !visible;
    }
    if (driver) {
      el('validation').textContent = field('year').length
        ? 'Practice EV geometry · A calibration lap precedes the timed lap and exact repeat. Marker gaps use a fixed body and tire envelope.'
        : 'This run requires a local BobDIL native host and Michigan marker course.';
      busy(jobId);
      return;
    }
    busy(jobId);
    el('validation').textContent = {
      auto: 'New radial speeds and directions require Full MBD comparison. Covered grids use Lite alone.',
      paired: 'Both models run on the requested grid. Only passing comparisons are saved.',
      qualified: 'The run requires a matching comparison covering these conditions.'
    }[value('validation')];
  }

  function busy(id) {
    jobId = id;
    el('cancel').hidden = !id;
    el('run').disabled = !!id || !value('vehicle') || (value('study') === 'driver' && !field('year').length);
    for (const name of ['vehicle', 'study']) field(name).disabled = !!id;
  }

  async function refresh() {
    const selected = value('vehicle');
    const context = window.BobSimStudies?.compiledSelection?.();
    const query = context ? '?' + new URLSearchParams({study_id: context.study_id, variant_id: context.variant_id}) : '';
    catalog = await api('/api/compiled-studies' + query);
    field('vehicle').replaceChildren(...catalog.vehicles.map(v =>
      new Option(v.display_name || v.name, v.id)));
    const issue = catalog.vehicles.find(v => v.variant_error)?.variant_error;
    const unavailable = issue && !catalog.vehicles.some(v => v.variant_id);
    if (unavailable) field('vehicle').prepend(new Option('Select another vehicle', ''));
    if (query === vehicleContext && catalog.vehicles.some(v => v.id === selected)) {
      field('vehicle').value = selected;
    } else if (unavailable) field('vehicle').value = '';
    vehicleContext = query;
    if (selected !== value('vehicle')) setWidth();
    if (!catalog.driver_years?.length && value('study') === 'driver') field('study').value = 'ggv';
    const year = value('year');
    field('year').replaceChildren(...(catalog.driver_years || []).map(v => new Option('Michigan ' + v, v)));
    if (catalog.driver_years?.includes(year)) field('year').value = year;
    const track = value('track') || 'endurance_michigan_2019';
    field('track').replaceChildren(...catalog.tracks.map(v => new Option(v, v)));
    if (catalog.tracks.includes(track)) field('track').value = track;
    busy(jobId);
    if (unavailable && !value('vehicle')) report('Study vehicle unavailable · ' + issue, true);
    else if (!value('vehicle')) report(catalog.issues?.[0] || 'No compatible local builds found. Lite requires a Linux x86-64 host.', true);
    configure();
    results();
  }

  async function watch(job) {
    busy(job.id);
    try {
      while (active(job)) {
        report(job.label + ' · ' + job.status);
        await new Promise(resolve => setTimeout(resolve, 1000));
        job = await api('/api/jobs/' + job.id);
      }
      if (job.status === 'succeeded') {
        report('Run complete');
        await refresh();
      } else if (job.status === 'cancelled') report('Run cancelled');
      else report(job.log?.trim().split('\n').filter(line => !line.endsWith('s wall time')).pop() || 'Study failed', true);
    } finally {
      busy(null);
    }
  }

  document.getElementById('open-lite').onclick = async () => {
    dialog.showModal();
    if (jobId) return;
    if (!catalog) field('study').value = 'driver';
    report('');
    try {
      await refresh();
      const running = (await api('/api/jobs')).jobs.find(j => j.action_id?.startsWith('lite-') && active(j));
      if (running && !jobId) await watch(running);
    } catch (error) { fail(error); }
  };
  el('close').onclick = () => dialog.close();
  el('cancel').onclick = () => api('/api/jobs/' + jobId + '/cancel', post({})).catch(fail);
  history.onchange = () => showTable().catch(fail);
  field('vehicle').onchange = () => {
    report('');
    busy(jobId);
    setWidth();
    results();
  };
  field('method').onchange = field('validation').onchange = configure;
  field('study').onchange = () => {
    field('speeds').value = value('study') === 'lap' ? '5 6 10 13 14 15 30 35' : '15';
    configure();
    results();
  };
  form.onsubmit = async event => {
    event.preventDefault();
    el('run').disabled = true;
    const body = Object.fromEntries(new FormData(form));
    if (vehicle()?.variant_id && window.BobSimStudies.compiledSelection()?.dirty) {
      busy(null);
      report('The Study vehicle has unsaved changes. Save the variant and reopen advanced studies.', true);
      return;
    }
    if (vehicle()?.base && !vehicle()?.variant_id && state.dirtyVehicle) {
      busy(null);
      report('Setup has unsaved changes. Save the vehicle and reopen advanced studies.', true);
      return;
    }
    if (vehicle()?.base) {
      const {base, study_id, variant_id} = vehicle();
      Object.assign(body, {base, study_id, variant_id});
    }
    if (body.speeds !== undefined) body.speeds = body.speeds.trim().split(/[\s,]+/).map(Number);
    for (const key of ['ay_max', 'ay_points', 'directions', 'width']) {
      if (key in body) body[key] = Number(body[key]);
    }
    try { await watch(await api('/api/compiled-studies/run', post(body))); }
    catch (error) { busy(null); fail(error); }
  };
})();
