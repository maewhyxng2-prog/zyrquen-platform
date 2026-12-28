import 'dotenv/config';
import { checkEnv } from '../server/envPreflight.ts';

const result = checkEnv(process.env);
console.log(JSON.stringify(result, null, 2));
if (!result.ready) {
  process.exitCode = 1;
}
