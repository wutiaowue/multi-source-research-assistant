import { execFileSync } from 'node:child_process'
import { writeFileSync } from 'node:fs'
import openapiTS, { astToString } from 'openapi-typescript'

const root = new URL('../../../', import.meta.url)
const stdout = execFileSync('uv', ['run', '--locked', 'python', '-c',
  'import json; from app.main import app; print(json.dumps(app.openapi()))'], { cwd: root, encoding: 'utf8' })
const { openapi, info, components } = JSON.parse(stdout)
const names = ['ActiveTaskResponse', 'ConversationResponse', 'EvidenceResponse', 'HistoryResponse',
  'ModelDiscoveryItem', 'ModelDiscoveryResponse', 'ModelListResponse',
  'ModelResponse', 'ResearchTaskResponse',
  'TaskEventResponse', 'TaskQueueResponse', 'TokenUsageResponse', 'TurnResponse', 'UploadCatalogResponse', 'UploadResponse']
const schemas = Object.fromEntries(names.map(name => [name, components.schemas[name]]))
const result = await openapiTS({ openapi, info, paths: {}, components: { schemas } })
writeFileSync(new URL('../../src/api-schema.d.ts', import.meta.url),
  '// 由 pnpm gen:types 生成。\n' + astToString(result))
