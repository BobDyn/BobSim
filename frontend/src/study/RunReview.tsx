import { Button, Checkbox } from '../ui/controls';
import type { RunReviewProps } from './types';

/** Pure view: the caller owns persistence, navigation, execution and cancellation. */
export function RunReview({ study, selection, sources = [], active, submitting, onChange }: RunReviewProps) {
  const cases = study.run_plan?.cases ?? [];
  const native = study.operating_points;
  const source = sources.find(item => item.id === native?.source_id);
  const ids = new Set(study.vehicles.map(vehicle => vehicle.id));
  const analysisIds = new Set(study.analyses.map(analysis => analysis.id));
  const invalidCase = cases.some(item => !ids.has(item.vehicle_id) || !analysisIds.has(item.analysis_id));
  const error = study.run_plan?.error || (invalidCase ? 'The run plan references an unavailable vehicle or simulation.' : '');
  const validNative = Boolean(source && native?.speeds.length);
  const count = selection.vehicles ? cases.length : 0;
  const slices = selection.native ? native?.speeds.length ?? 0 : 0;
  const blocked = Boolean(selection.vehicles && error || selection.native && !validNative);
  const busy = active || submitting;
  const summary = [count ? `${count} vehicle cases` : '', slices ? `${slices} YMD speed slices` : ''].filter(Boolean).join(' · ');
  const readiness = submitting ? 'Starting simulations…' : active ? 'Study running · progress above'
    : blocked ? 'Resolve the setup items above.' : summary ? 'Ready to run' : 'Select a configured simulation.';

  return <section className="bs-ui study-run-review" aria-labelledby="run-review-title">
    <header className="bs-section-heading">
      <div><h2 id="run-review-title">Run study</h2><p>{study.name}</p></div>
      <Button data-study-tab="results">View results</Button>
    </header>
    <section className="bs-run-section" aria-label="Vehicle simulations">
      <header>
        <Checkbox label="Vehicle simulations" data-run-scope="vehicles" checked={selection.vehicles}
          disabled={busy || !cases.length}
          onChange={event => onChange({ ...selection, vehicles: event.currentTarget.checked })} />
        <span>{selection.vehicles ? '' : 'Not included · '}{cases.length} cases</span>
      </header>
      {error && <p className="bs-error" role="alert">{error}</p>}
      {study.analyses.length ? <div className="bs-table-scroll" tabIndex={0} aria-label="Configured simulations">
        <table className="bs-table"><thead><tr><th scope="col">Simulation</th><th scope="col">Vehicles / specification</th><th scope="col">Cases</th><th scope="col"><span className="bs-sr-only">Actions</span></th></tr></thead>
          <tbody>{study.analyses.map(analysis => {
            const assigned = cases.filter(item => item.analysis_id === analysis.id);
            const vehicles = assigned.map(item => study.vehicles.find(vehicle => vehicle.id === item.vehicle_id)).filter(item => item !== undefined);
            return <tr key={analysis.id}>
              <td><strong>{analysis.name}</strong><small>{analysis.model?.fidelity}{analysis.parent_analysis_id ? ' · Required input' : ''}</small></td>
              <td>
                <div className="bs-variant-links">{vehicles.map((vehicle, index) => <Button key={`${vehicle.id}-${index}`} variant="minimal" data-variant={vehicle.id}>{vehicle.name}</Button>)}</div>
                {analysis.specification?.length ? <dl className="bs-specification">{analysis.specification.map(([label, value], index) => <div key={`${label}-${index}`}><dt>{label}</dt><dd>{value}</dd></div>)}</dl> : null}
              </td>
              <td className="bs-number">{assigned.length || 'Not assigned'}</td>
              <td><Button data-open-analysis={analysis.id} aria-label={`Edit ${analysis.name}`} disabled={busy}>Edit</Button></td>
            </tr>;
          })}</tbody>
        </table>
      </div> : <p>No vehicle simulations configured.</p>}
      <Button data-add-simulation disabled={busy}>Add simulation</Button>
    </section>
    {native && <section className="bs-run-section" aria-label="YMD">
      <header><Checkbox label="YMD" data-run-scope="native" checked={selection.native} disabled={busy}
        onChange={event => onChange({ ...selection, native: event.currentTarget.checked })} />
        <span>{selection.native ? '' : 'Not included · '}{native.speeds.length} speed slices</span></header>
      <p><strong>{source?.label ?? 'Compiled vehicle unavailable'}</strong></p>
      <p>{native.speeds.join(', ')} m/s · {native.workers} workers</p>
      <p>Separate calibration · Study variants excluded.</p>
      {!validNative && <p className="bs-error" role="alert">Select an available compiled vehicle in YMD setup.</p>}
      <Button data-study-tab="operating" disabled={busy}>Edit YMD</Button>
    </section>}
    <footer className="bs-run-launch">
      <div><strong data-run-total>{summary || 'No simulations selected'}</strong><p data-run-readiness role="status">{readiness}</p></div>
      {active ? <Button intent="danger" data-study-action="cancel-study">Cancel run</Button>
        : <Button intent="primary" data-study-action="launch-study" disabled={submitting || blocked || !summary}>Run simulation</Button>}
    </footer>
  </section>;
}
