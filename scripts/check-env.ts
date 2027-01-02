import 'dotenv/config';
import { checkEnv } from '../server/envPreflight.ts';
import { resolveAuthEnv } from '../server/auth.ts';

const result = checkEnv(resolveAuthEnv(process.env));
console.log(JSON.stringify(result, null, 2));
if (!result.ready) {
  process.exitCode = 1;
}
