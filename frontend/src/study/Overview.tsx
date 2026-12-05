import { Button } from '../ui/controls';

export interface OverviewVehicle {
  id: string; name: string; source: string; variant: boolean;
  changes: { label: string; before: string; after: string }[];
}
export interface OverviewAnalysis {
  id: string; name: string; method: string; specification: string;
}
export interface OverviewProps {
  vehicles: OverviewVehicle[];
  analyses: OverviewAnalysis[];
  error?: string;
  nativeSpeeds?: number[];
  busy: boolean;
  onRemove: (ids: string[]) => void;
}

/** Setup exposes a baseline, parameter variations and simulation settings. */
export function Overview({ vehicles, analyses, error, nativeSpeeds, busy, onRemove }: OverviewProps) {
  const baseline = vehicles.find(vehicle => !vehicle.variant) ?? vehicles[0];
  const variants = vehicles.filter(vehicle => vehicle !== baseline);
  return <section className="bs-ui study-dashboard bs-study-overview" aria-labelledby="study-overview-title">
    <header className="bs-section-heading"><h2 id="study-overview-title">Study setup</h2></header>
    {error && <p className="bs-error" role="alert">{error}</p>}
    <section className="bs-overview-section" aria-label="Parameter sweep">
      <div className="bs-section-heading">
        <div><h3>Vehicle</h3>{baseline ? <Button variant="minimal" data-variant={baseline.id}>{baseline.name}</Button> : <p>No vehicle selected.</p>}</div>
        <Button intent="primary" data-sweep-vehicle={baseline?.id} disabled={busy || !baseline}>Create parameter sweep</Button>
      </div>
      {variants.length > 0 && <details className="bs-variant-details"><summary>Variants · {variants.length}</summary>
        <div className="bs-table-scroll" tabIndex={0} aria-label="Variant configurations"><table className="bs-table bs-vehicle-table">
          <thead><tr><th scope="col">Variant</th><th scope="col">Configuration</th><th scope="col"><span className="bs-sr-only">Actions</span></th></tr></thead>
          <tbody>{variants.map(vehicle => <tr key={vehicle.id}>
            <th scope="row"><Button variant="minimal" data-variant={vehicle.id}>{vehicle.name}</Button></th>
            <td>{vehicle.changes.length ? <dl className="bs-config-changes">{vehicle.changes.map((change, index) => <div key={index}>
              <dt>{change.label}</dt><dd><span>{change.before}</span> → {change.after}</dd></div>)}</dl> : vehicle.source}</td>
            <td><Button variant="minimal" intent="danger" data-remove-vehicle={vehicle.id} disabled={busy} aria-label={`Remove ${vehicle.name}`}>Remove</Button></td>
          </tr>)}</tbody>
        </table></div>
        <Button intent="danger" variant="outlined" disabled={busy} onClick={() => onRemove(variants.map(vehicle => vehicle.id))}>Remove all variants</Button>
      </details>}
    </section>
    <section className="bs-overview-section" aria-label="Configured simulations">
      <header className="bs-section-heading"><h3>Simulations</h3><Button data-add-simulation disabled={busy}>Add simulation</Button></header>
      <ul className="bs-simulation-list">{analyses.map(analysis => <li key={analysis.id}>
        <div><strong>{analysis.name}</strong>
          <small>{[analysis.method, analysis.specification].filter(Boolean).join(' · ')}</small></div>
        <Button data-open-analysis={analysis.id} aria-label={`Configure ${analysis.name}`}>Configure</Button>
      </li>)}
        <li><div><strong>YMD</strong>
          <small>{nativeSpeeds ? `${nativeSpeeds.join(', ')} m/s · Separate compiled vehicle; study variants excluded` : 'Not configured · Separate compiled vehicle'}</small></div>
          <Button data-study-tab="operating" aria-label="Configure YMD">Configure</Button></li>
      </ul>
    </section>
  </section>;
}
