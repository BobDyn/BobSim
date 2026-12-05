import { Button, Checkbox } from '../ui/controls';
import type { RunReviewProps } from './types';

/** Pure view: every solver uses the same selection, scope and readiness controls. */
export function RunReview({ study, selection, active, submitting, onChange }: RunReviewProps) {
  function toggle(id: string, checked: boolean) {
    const ids = new Set(selection.analyses);
    if (checked) {
      const add = (value: string) => {
        if (ids.has(value)) return;
        ids.add(value);
        study.analyses.find(analysis => analysis.id === value)?.requires?.forEach(add);
      };
      add(id);
    } else {
      ids.delete(id);
      let changed = true;
      while (changed) {
        changed = false;
        for (const analysis of study.analyses) if (ids.has(analysis.id) && analysis.requires?.some(value => !ids.has(value))) {
          ids.delete(analysis.id); changed = true;
        }
      }
    }
    onChange({analyses: [...ids]});
  }
  const selected = study.analyses.filter(analysis => selection.analyses.includes(analysis.id));
  const count = selected.reduce((total, analysis) => total + analysis.case_count, 0);
  const blocked = selected.some(analysis => analysis.error || !analysis.case_count);
  const busy = active || submitting;
  const readiness = submitting ? 'Starting simulations…' : active ? 'Study running · progress above'
    : blocked ? 'Resolve the setup items above.' : count ? 'Ready to run' : 'Select a configured simulation.';
  return <section className="bs-ui study-run-review" aria-labelledby="run-review-title">
    <header className="bs-section-heading">
      <div><h2 id="run-review-title">Run study</h2><p>{study.name}</p></div>
      <Button data-study-tab="results">View results</Button>
    </header>
    <section className="bs-run-section" aria-label="Simulations">
      {study.analyses.length ? <div className="bs-table-scroll" tabIndex={0} aria-label="Configured simulations">
        <table className="bs-table"><thead><tr><th scope="col">Simulation</th><th scope="col">Configuration</th><th scope="col">Cases</th><th scope="col"><span className="bs-sr-only">Actions</span></th></tr></thead>
          <tbody>{study.analyses.map(analysis => <tr key={analysis.id}>
            <td><Checkbox label={analysis.name} checked={selection.analyses.includes(analysis.id)} disabled={busy}
              data-run-analysis={analysis.id} onChange={event => toggle(analysis.id, event.currentTarget.checked)} />
              <small>{analysis.model?.fidelity}{analysis.parent_analysis_id ? ' · Required input' : ''}</small></td>
            <td>
              <div className="bs-variant-links">{analysis.vehicles.map((vehicle, index) => <Button key={`${vehicle.id}-${index}`} variant="minimal" data-variant={vehicle.id}>{vehicle.name}</Button>)}</div>
              {analysis.scope && <p>{analysis.scope}</p>}
              {analysis.specification?.length ? <dl className="bs-specification">{analysis.specification.map(([label, value], index) => <div key={`${label}-${index}`}><dt>{label}</dt><dd>{value}</dd></div>)}</dl> : null}
              {analysis.error && <p className="bs-error" role="alert">{analysis.error}</p>}
            </td>
            <td className="bs-number">{analysis.case_count || 'Not assigned'}</td>
            <td><Button data-open-analysis={analysis.id} aria-label={`Configure ${analysis.name}`} disabled={busy}>Configure</Button></td>
          </tr>)}</tbody>
        </table>
      </div> : <p>No simulations configured.</p>}
      <Button data-add-simulation disabled={busy}>Add simulation</Button>
    </section>
    <footer className="bs-run-launch">
      <div><strong data-run-total>{count ? `${count} cases` : 'No simulations selected'}</strong><p data-run-readiness role="status">{readiness}</p></div>
      {active ? <Button intent="danger" data-study-action="cancel-study">Cancel run</Button>
        : <Button intent="primary" data-study-action="launch-study" disabled={submitting || blocked || !count}>Run simulation</Button>}
    </footer>
  </section>;
}
