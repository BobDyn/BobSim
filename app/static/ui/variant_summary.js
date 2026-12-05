/* Configuration differences shared by editable studies and archived results. */
(() => {
  'use strict';
  const esc = BobSimForms.escape;
  const value = item => typeof item === 'number'
    ? item.toLocaleString(undefined, {maximumSignificantDigits:4}) : JSON.stringify(item);
  const words = {stabar:'Anti-roll bar',unsprung:'Unsprung',upper_control_arm:'Upper control arm',lower_control_arm:'Lower control arm',tie_rod:'Tie rod',cg_m:'Centre of mass',inertia_kg_m2:'Inertia',mass_kg:'Mass',rate_n_m_per_rad:'Rate',front_bias:'Front brake share',toe_deg:'Toe',camber_deg:'Camber',radius_m:'Radius',wheel_inertia_kg_m2:'Wheel inertia'};
  const title = text => words[text] || String(text).replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
  function parameter(path, fallback) {
    const parts=(Array.isArray(path)?path:String(path).replace(/^vehicle\./,'').split('.')).filter(p=>!['actuation','masses','table','pickups_m'].includes(p));
    return parts.map((p,i)=>typeof p==='number'?`Component ${p+1}`:i===parts.length-1&&fallback?fallback:title(p)).join(' · ');
  }
  function fieldLabel(field) {return parameter(field.path,words[field.path.at(-1)]||field.label);}
  function unit(path) {
    const leaf=(Array.isArray(path)?path:String(path).split('.')).at(-1);
    return ({mass_kg:'kg',rate_n_m_per_rad:'N·m/rad',toe_deg:'deg',camber_deg:'deg',radius_m:'m',wheel_inertia_kg_m2:'kg·m²'})[leaf]||'';
  }
  function label(variant) {
    const first=variant.changes?.[0];
    return variant.name+(first?` — ${parameter(first.path)}: ${value(first.after)} ${unit(first.path)}${variant.changes.length>1?` (+${variant.changes.length-1})`:''}`:'');
  }
  function changes(items = []) {
    if (!items.length) return '<span class="study-hint">No changes from source</span>';
    return `<dl class="variant-changes">${items.map(item => `<div><dt>${esc(parameter(item.path))}</dt>
      <dd><span>${esc(value(item.before))}</span> → <strong>${esc(value(item.after))}</strong> ${esc(unit(item.path))}</dd></div>`).join('')}</dl>`;
  }
  function table(variants = []) {
    return `<table class="study-analysis-table variant-configurations"><thead><tr><th>Variant</th><th>Configuration</th></tr></thead><tbody>${variants.map(v =>
      `<tr><td>${esc(v.name)}${v.changes?.length ? `<small>From ${esc(v.source)}</small>` : ''}</td><td>${changes(v.changes)}</td></tr>`).join('')}</tbody></table>`;
  }
  window.BobSimVariantSummary = Object.freeze({changes, table, label, parameter, fieldLabel, value, unit});
})();
