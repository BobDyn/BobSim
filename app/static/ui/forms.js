/* Shared native form controls. No application state, network, or workflow IDs. */
(() => {
  'use strict';

  /**
   * Field descriptions extend the backend FieldSpec payload.
   * @typedef {Object} Field
   * @property {string} key Serialized configuration path.
   * @property {string} label Accessible display name.
   * @property {'string'|'number'|'integer'|'boolean'|'select'|'list'|'json'} kind
   * @property {*} value
   * @property {string} [group]
   * @property {string} [unit]
   * @property {Array<string|number>} [choices]
   * @property {Object<string,string>} [choice_labels]
   * @property {boolean} [disabled]
   * @property {number} [display_scale]
   * @property {number} [min]
   * @property {number} [max]
   * @property {string} [id]
   */

  let nextId = 0;
  const escape = value => String(value ?? '').replace(/[&<>"']/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[character]);

  function displayValue(value, scale = 1) {
    if (value === null || value === undefined || value === '') return '';
    return Number((Number(value) * scale).toPrecision(12));
  }

  function displayAttributes(value, scale = 1) {
    return `data-display-scale="${scale || 1}" data-original-value="${escape(value)}" data-original-display="${escape(displayValue(value, scale))}"`;
  }

  /** Render one scalar field; structured array editors are supplied by callers. */
  function field(spec, {label, wrapperAttributes = ''} = {}) {
    if (Array.isArray(spec.value) && spec.array_shape?.length === 1 && spec.coordinate === false) {
      return listField(spec, {label, wrapperAttributes});
    }
    const id = spec.id || `ui-field-${++nextId}`;
    const disabled = spec.disabled ? ' disabled' : '';
    const attributes = `id="${escape(id)}" name="${escape(spec.key)}" data-config-path="${escape(spec.key)}" data-kind="${escape(spec.kind)}"${disabled}`;
    const unit = spec.display_unit || spec.unit;
    const heading = label ? label(id) : `<div class="field-heading"><label class="field-heading-name" for="${escape(id)}">${escape(spec.label)}</label>${unit ? `<span class="field-label-meta">(${escape(unit)})</span>` : ''}</div>`;
    let control;

    switch (spec.kind) {
      case 'boolean':
        control = `<input ${attributes} type="checkbox"${spec.value ? ' checked' : ''}>`;
        break;
      case 'integer':
      case 'number': {
        const bounds = ['min', 'max'].filter(key => Number.isFinite(spec[key]))
          .map(key => ` ${key}="${spec[key]}"`).join('');
        control = `<input ${attributes} type="number" step="${spec.kind === 'integer' ? '1' : 'any'}"${bounds}${spec.disabled ? '' : ' required'} ${displayAttributes(spec.value, spec.display_scale)} value="${escape(displayValue(spec.value, spec.display_scale))}">`;
        break;
      }
      case 'select': {
        const configured = spec.choices || [];
        const choices = configured.some(value => String(value) === String(spec.value))
          ? configured : [spec.value, ...configured].filter(value => value !== undefined && value !== null);
        control = `<select ${attributes}>${choices.map(value => `<option value="${escape(value)}"${String(value) === String(spec.value) ? ' selected' : ''}>${escape(spec.choice_labels?.[value] ?? value)}</option>`).join('')}</select>`;
        break;
      }
      case 'list':
      case 'json':
        control = `<textarea ${attributes}>${escape(JSON.stringify(spec.value, null, spec.kind === 'json' ? 2 : undefined))}</textarea>`;
        break;
      default:
        control = `<input ${attributes} type="text" value="${escape(spec.value)}"${spec.placeholder ? ` placeholder="${escape(spec.placeholder)}"` : ''}>`;
    }

    return `<div class="form-field ui-field${spec.kind === 'boolean' ? ' toggle-field' : ''}${spec.disabled ? ' disabled-field' : ''}" ${wrapperAttributes}>${heading}${control}</div>`;
  }

  /** Numeric lists use the same array patch contract as vehicle vector editors. */
  function listField(spec, {label, wrapperAttributes = ''} = {}) {
    const id = spec.id || `ui-list-${++nextId}`;
    const kind = spec.array_element_kind || 'number';
    const disabled = Boolean(spec.disabled);
    const heading = label ? label(`${id}-0`) : `<div class="field-heading"><label class="field-heading-name" for="${escape(id)}-0">${escape(spec.label)}</label>${spec.unit ? `<span class="field-label-meta">(${escape(spec.unit)})</span>` : ''}</div>`;
    const values = spec.value.length ? spec.value : [''];
    const attrs = `id="${escape(id)}" data-ui-list data-list-label="${escape(spec.label || 'Value')}" data-list-unit="${escape(spec.unit || '')}" data-array-path="${escape(spec.key)}" data-array-rank="1" data-array-element-kind="${escape(kind)}" data-display-scale="${spec.display_scale || 1}"${disabled ? ' data-field-disabled="true"' : ''}`;
    return `<div class="form-field ui-field array-field" ${attrs} ${wrapperAttributes}>${heading}<div class="array-literal array-list-input array-queue-input" data-array-list><span class="array-bracket">[</span><div class="array-inline-cells">${values.map((value, index) => listItem(id, index, value, kind, spec.display_scale, disabled, spec.label, spec.unit)).join('')}</div><span class="array-bracket">]</span><div class="array-queue-actions"><button class="array-icon-button" type="button" data-array-action="add-item" aria-label="Add item"${disabled ? ' disabled' : ''}>+</button><button class="array-icon-button" type="button" data-array-action="remove-item" aria-label="Remove last item"${disabled || values.length <= 1 ? ' disabled' : ''}>−</button></div></div></div>`;
  }

  function listItem(id, index, value, kind, scale = 1, disabled = false, label = 'Value', unit = '') {
    const accessibleName = `${label} ${index + 1}${unit ? ` (${unit})` : ''}`;
    return `<label class="array-list-row array-cell"><span>#${index + 1}</span><input id="${escape(id)}-${index}" aria-label="${escape(accessibleName)}" data-array-cell data-index="${index}" type="number" step="${kind === 'integer' ? '1' : 'any'}" required${disabled ? ' disabled' : ''} ${displayAttributes(value, scale)} value="${escape(displayValue(value, scale))}"></label>`;
  }

  /** Handle list structure changes and emit the standard bubbling change event. */
  function editList(event) {
    const button = event.target.closest('[data-array-action]');
    const container = button?.closest('[data-ui-list]');
    if (!container || button.disabled || button.matches(':disabled')) return;
    event.preventDefault();
    const cells = container.querySelector('.array-inline-cells');
    if (button.dataset.arrayAction === 'add-item') {
      cells.insertAdjacentHTML('beforeend', listItem(container.id, cells.children.length, '',
        container.dataset.arrayElementKind, Number(container.dataset.displayScale), false,
        container.dataset.listLabel, container.dataset.listUnit));
      cells.lastElementChild.querySelector('input').focus();
    } else if (button.dataset.arrayAction === 'remove-item' && cells.children.length > 1) {
      cells.lastElementChild.remove();
    } else return;
    container.querySelector('[data-array-action="remove-item"]').disabled = cells.children.length <= 1;
    container.dispatchEvent(new Event('change', {bubbles: true}));
  }

  /** Group related inputs with a native fieldset and legend. */
  function section(title, fields, {renderField = field, help = '', className = ''} = {}) {
    const pages = fields.filter(item => item.path?.[0] === 'plots'
      && item.path.at(-1) === 'enabled' && item.kind === 'boolean');
    const settings = fields.filter(item => !pages.includes(item));
    return `<fieldset class="ui-section field-subsection expanded ${escape(className)}">
      <legend class="field-subsection-title">${escape(title)}${help}</legend>
      ${settings.length ? `<div class="field-grid">${settings.map(item => renderField(item)).join('')}</div>` : ''}
      ${pages.length ? `<details class="component-details report-page-picker"><summary>Pages <span data-report-page-count>${pages.filter(item => item.value).length} selected</span></summary><div class="field-grid report-page-options">${pages.map(item => renderField(item)).join('')}</div></details>` : ''}
    </fieldset>`;
  }

  /** Common analysis layout; field definitions determine content, not workflow IDs. */
  function analysis(fields, {disabled = false, renderField = field, groupHelp = () => '',
    advancedGroups = ['Numerics', 'Execution', 'Closed loop', 'Fit']} = {}) {
    const grouped = new Map();
    for (const item of fields) {
      const group = item.group || 'Parameters';
      if (!grouped.has(group)) grouped.set(group, []);
      grouped.get(group).push(item);
    }
    const regular = [], advanced = [], reporting = [];
    for (const [title, items] of grouped) {
      const target = /^Report( configuration)?$/.test(title) ? reporting : advancedGroups.includes(title) ? advanced : regular;
      target.push(section(title, items, {renderField, help: groupHelp(title, items)}));
    }
    return `<fieldset class="simulation-input-fields ui-analysis-fields"${disabled ? ' disabled' : ''}><legend class="visually-hidden">Analysis settings</legend>${regular.join('')}${advanced.length ? `<details class="component-details ui-advanced"><summary>Advanced</summary>${advanced.join('')}</details>` : ''}${reporting.length ? `<details class="component-details ui-reporting"><summary>Report output</summary>${reporting.join('')}</details>` : ''}</fieldset>`;
  }

  function context(items) {
    return `<dl class="analysis-context">${items.map(([label,value])=>`<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`).join('')}</dl>`;
  }

  function scalarValue(input, kind, reportInvalid = false) {
    input.setCustomValidity('');
    if (kind === 'boolean') return input.checked;
    if (kind !== 'number' && kind !== 'integer') return input.value;

    const raw = input.value.trim();
    const value = Number(raw);
    if (!raw || !Number.isFinite(value) || (kind === 'integer' && !Number.isInteger(value)) || !input.checkValidity()) {
      input.setCustomValidity(kind === 'integer' ? 'Enter a whole number within the allowed range.' : 'Enter a number within the allowed range.');
      if (reportInvalid) input.reportValidity();
      throw new Error('Fix invalid numeric entries before saving.');
    }
    // Preserve the exact original value when the rounded display was not edited.
    if (input.dataset.originalDisplay === raw) return Number(input.dataset.originalValue);
    return value / Number(input.dataset.displayScale || 1);
  }

  function primitiveValue(input, reportInvalid = false) {
    const kind = input.dataset.kind;
    input.setCustomValidity('');
    if (kind === 'list' || kind === 'json') {
      try {
        const value = input.value.trim() ? JSON.parse(input.value) : [];
        if (kind === 'list' && !Array.isArray(value)) throw new Error('Expected a list.');
        return value;
      } catch (_) {
        input.setCustomValidity(kind === 'list' ? 'Enter a JSON list.' : 'Enter valid JSON.');
        if (reportInvalid) input.reportValidity();
        throw new Error('Fix invalid structured entries before saving.');
      }
    }
    return scalarValue(input, kind, reportInvalid);
  }

  function arrayValue(container, reportInvalid = false) {
    const matrix = Number(container.dataset.arrayRank) === 2;
    const values = [];
    for (const input of container.querySelectorAll('[data-array-cell]')) {
      const value = scalarValue(input, container.dataset.arrayElementKind || 'string', reportInvalid);
      if (matrix) {
        const row = Number(input.dataset.row);
        values[row] ||= [];
        values[row][Number(input.dataset.col)] = value;
      } else values[Number(input.dataset.index)] = value;
    }
    return values;
  }

  /** Read a form without application globals. Disabled fields never become patches. */
  function values(root, {reportInvalid = false, skipInvalid = false} = {}) {
    const result = {};
    if (!root) return result;
    const read = (elements, key, parse) => {
      for (const element of elements) {
        try { result[element.dataset[key]] = parse(element, reportInvalid); }
        catch (error) { if (!skipInvalid) throw error; }
      }
    };
    read(root.querySelectorAll('[data-array-path]:not([data-field-disabled="true"])'), 'arrayPath', (element, report) => {
      if (element.closest('fieldset:disabled')) return undefined;
      return arrayValue(element, report);
    });
    read(root.querySelectorAll('[data-config-path]:not(:disabled)'), 'configPath', primitiveValue);
    return Object.fromEntries(Object.entries(result).filter(([, value]) => value !== undefined));
  }

  globalThis.BobSimForms = Object.freeze({
    escape, field, section, analysis, context, values, primitiveValue, scalarValue, arrayValue, listField, editList,
    displayValue, displayAttributes,
  });
})();
