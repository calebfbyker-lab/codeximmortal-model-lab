import { defineConfig } from 'orval';

// Requires the local FastAPI backend running at SAM_API_URL (default 127.0.0.1:8765)
// and an exported OpenAPI schema at the repository root (npm run openapi).
export default defineConfig({
  sam: {
    input: '../openapi.json',
    output: {
      target: 'src/api/generated/client.gen.ts',
      schemas: 'src/api/generated/model.gen.ts',
      client: 'react-query',
      mode: 'tags-split',
      mock: true,
      baseUrl: '/api/v1',
      override: {
        mutator: { path: 'src/api/client.ts', name: 'samFetch' },
        query: { useQuery: true, useMutation: true },
      },
    },
  },
});
