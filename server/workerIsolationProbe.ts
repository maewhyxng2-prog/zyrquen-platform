import { probeIsolation } from './workerIsolation.ts';

probeIsolation()
  .then((report) => {
    console.log(JSON.stringify(report, null, 2));
  })
  .catch((error: unknown) => {
    console.error(error instanceof Error ? error.message : 'ISOLATION_PROBE_FAILED');
    process.exitCode = 1;
  });
