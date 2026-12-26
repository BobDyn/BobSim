const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('app/ui/static/app.js', 'utf8');
function definition(name) {
  const start = source.indexOf(`function ${name}(`);
  assert.ok(start >= 0);
  const end = source.indexOf('\nfunction ', start + 1);
  return source.slice(start, end < 0 ? source.length : end);
}
let html = '';
const form = {dataset: {}, classList: {toggle: () => {}, add: () => {}}, querySelectorAll: () => [], set innerHTML(value) {html = value;}};
const context = {
  document: {getElementById: () => form},
  state: {simConfigPayload: {fields: [
    {group: 'Simulation', path: ['generation', 'resolution']},
    {group: 'Numerics', path: ['generation', 'beta_points']},
    {group: 'Report', path: ['report', 'title']},
  ]}},
  selectedWorkflow: () => ({id: 'ymd'}), selectedSimulation: () => ({}),
  docsLink: () => '', workflowDocsUrl: () => '',
  fieldControl: field => field.path.join('.'), configGroupDocsUrl: () => '',
  handleArrayEditorClick: () => {},
};
const name = 'renderSimConfigForm';
vm.runInNewContext(fs.readFileSync('app/ui/static/ui/forms.js','utf8') + '\n' + definition(name) + `\n${name}();`, context);
assert.ok(html.includes('generation.resolution'));
const advanced = html.indexOf('<summary>Advanced</summary>');
assert.ok(advanced > html.indexOf('generation.resolution'));
assert.ok(html.indexOf('generation.beta_points') > advanced);
assert.ok(!html.includes('generation.model_dof'));
console.log('YMD setup keeps resolution visible and numerical controls collapsed.');
Object.assign(context, {
  fieldGroupClass: () => '', escapeHtml: value => value, humanizeToken: value => value,
  infoHint: () => '', sectionDocsUrl: () => '', SETUP_DOC_TOPICS: {},
  fieldControl: field => field.path.join('.'),
});
const report = vm.runInNewContext(definition('fieldSubsectionHtml') + `\nfieldSubsectionHtml('Report', [{path:['report','title']}]);`, context);
assert.ok(report.includes('report.title'));
assert.ok(!report.includes('data-edit-report'));
assert.ok(!source.includes('data-edit-report='));
const reportSource = fs.readFileSync('app/ui/static/report_editor.js', 'utf8');
assert.ok(!reportSource.includes('Back to results'));
assert.ok(!reportSource.includes('data-action="close"'));
assert.ok(source.includes('window.openReportViewer(result)'));
console.log('Results opens directly as the report without an editor entry or exit.');
