/* Shared contracts: precision, validation, safe labels, and native analysis fields. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
require('../ui/static/ui/forms.js');
require('../ui/static/analyses/native_ymd.js');
const forms = globalThis.BobSimForms;
// A DOM onclick handler returning false would cancel unrelated checkbox/disclosure clicks.
assert.equal(forms.editList({target: {closest: () => null}}), undefined);

function input(value, kind = 'number', dataset = {}) {
  return {
    value: String(value), dataset: {kind, ...dataset}, validityMessage: '',
    checkValidity() {return true;},
    setCustomValidity(message) {this.validityMessage = message;},
    reportValidity() {this.reported = true;},
  };
}
const original = Math.PI / 180;
const unchanged = input(forms.displayValue(original, 180 / Math.PI), 'number', {
  originalDisplay: '1', originalValue: String(original), displayScale: String(180 / Math.PI),
});
assert.equal(forms.primitiveValue(unchanged), original);
unchanged.value = '2';
assert.equal(forms.primitiveValue(unchanged), 2 * original);
for (const value of ['', 'NaN', 'Infinity', '1.5']) {
  const invalid = input(value, 'integer');
  assert.throws(() => forms.primitiveValue(invalid, true), /invalid numeric/);
  assert(invalid.reported);
}
const list = input('[10, 20]', 'list');
assert.deepEqual(forms.primitiveValue(list), [10, 20]);
list.value = '{}';
assert.throws(() => forms.primitiveValue(list, true), /structured/);
list.value = '[15]';
assert.deepEqual(forms.primitiveValue(list), [15]);
assert.equal(list.validityMessage, '');

const fields = BobSimNativeYmd.fields({source_id: 'model'}, [{id: 'model', label: 'Vehicle'}]);
const html = forms.analysis(fields);
assert(html.includes('for="op-source"'));
assert(html.includes('name="[&quot;source_id&quot;]"'));
assert(html.indexOf('Velocities') < html.indexOf('<summary>Advanced</summary>'));
assert(html.indexOf('Workers') > html.indexOf('<summary>Advanced</summary>'));
assert(forms.analysis(fields, {disabled: true}).includes('ui-analysis-fields" disabled'));
const malicious = forms.field({key: 'a', label: '<img src=x onerror=alert(1)>', kind: 'select', value: '"', choices: ['"']});
assert(!malicious.includes('<img'));
assert(malicious.includes('&lt;img'));
const zero = forms.field({key: 'n', label: 'Zero', kind: 'select', value: 0, choices: [1]});
assert(zero.includes('value="0" selected'));

const patch = {'["source_id"]': 'model', '["speeds"]': [10, 15], '["workers"]': 2};
assert.deepEqual(BobSimNativeYmd.settings(patch), {source_id: 'model', speeds: [10, 15], workers: 2});
for (const speeds of [[], [0], [101], [10, 10], ['10'], Array(17).fill(10)]) {
  assert.throws(() => BobSimNativeYmd.settings({...patch, '["speeds"]': speeds}), /Velocities/);
}
const valid = input('10', 'integer', {configPath: '["valid"]'});
const invalid = input('', 'number', {configPath: '["invalid"]'});
const root = {querySelectorAll: selector => selector.includes('data-array-path') ? [] : [valid, invalid]};
assert.throws(() => forms.values(root), /invalid numeric/);
assert.deepEqual(forms.values(root, {skipInvalid: true}), {'["valid"]': 10});
assert.equal(fs.readFileSync('app/ui/static/ui/forms.js', 'utf8').includes('fetch('), false);
console.log('Shared forms: precision, validation, schema, grouping, escaping, and patch collection passed.');
