// Express 5 types route params as string | string[] (wildcard segments
// capture arrays). Named params must be a single string; anything else
// fails closed as an empty value so downstream validation rejects it.
export function routeParam(value: string | string[] | undefined): string {
  return typeof value === 'string' ? value : '';
}
