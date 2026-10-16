// Exports the local FastAPI OpenAPI schema to the repository root for orval.
import { writeFile } from 'node:fs/promises';

const base = process.env.SAM_API_URL ?? 'http://127.0.0.1:8765';
const target = new URL('../../openapi.json', import.meta.url);

const response = await fetch(`${base}/openapi.json`);
if (!response.ok) {
  throw new Error(`Backend not reachable at ${base} (HTTP ${response.status}); start the SAM API first`);
}
const schema = await response.json();
if (schema?.openapi === undefined) {
  throw new Error(`${base}/openapi.json did not return an OpenAPI document`);
}
await writeFile(target, `${JSON.stringify(schema, null, 2)}\n`);
console.log(`Wrote ${target.pathname} from ${base}`);
