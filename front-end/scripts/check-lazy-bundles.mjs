import { readFileSync } from 'node:fs';

const file = process.argv[2] ?? 'dist/san11-platform/stats.json';
const { outputs } = JSON.parse(readFileSync(file, 'utf8'));

// Angular's production builder emits esbuild metadata. Follow static imports
// through shared chunks instead of relying on the generated file names.
const entries = Object.keys(outputs).filter(key => outputs[key].entryPoint === 'src/main.ts');
if (entries.length !== 1) throw new Error('Expected one application entry point in ' + file);
const initial = new Set(entries);
for (const path of initial) {
  const { imports, inputs } = outputs[path];
  const eager = Object.keys(inputs).find(input =>
    /node_modules\/(aws-sdk|@ckeditor|ckeditor5)\//.test(input)
  );
  if (eager) throw new Error(`Unexpected eager dependency in ${path}: ${eager}`);
  for (const dependency of imports) {
    if (!dependency.external && dependency.kind !== 'dynamic-import') initial.add(dependency.path);
  }
}
console.log('CKEditor and AWS are absent from the initial application script and its static imports.');
