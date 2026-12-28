import { probeResourceLimits } from './resourceLimits.ts';

console.log(JSON.stringify(await probeResourceLimits(), null, 2));
