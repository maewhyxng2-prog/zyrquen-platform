export const ALLOWED_EXECUTABLES = new Set([
  'node',
  'npm',
  'git',
  'ls',
  'pwd',
  'echo',
]);

const SHELL_OPERATORS = new Set([';', '&', '|', '>', '<', '`', '$', '(', ')']);
const MAX_ARGS = 64;
export type CommandParse =
  | { valid: true; executable: string; args: string[] }
  | { valid: false; reason: string };

export function parseCommand(command: string): CommandParse {
  if (typeof command !== 'string' || !command.trim()) {
    return { valid: false, reason: 'COMMAND_REQUIRED' };
  }
  if (command.includes('\0') || command.includes('\n') || command.includes('\r')) {
    return { valid: false, reason: 'COMMAND_INVALID' };
  }

  const tokens: string[] = [];
  let current = '';
  let quote: "'" | '"' | null = null;
  let escaped = false;
  let tokenStarted = false;

  for (const char of command) {
    if (escaped) {
      current += char;
      tokenStarted = true;
      escaped = false;
      continue;
    }
    if (char === '\\' && quote !== "'") {
      escaped = true;
      tokenStarted = true;
      continue;
    }
    if (quote) {
      if (char === quote) {
        quote = null;
      } else {
        current += char;
      }
      tokenStarted = true;
      continue;
    }
    if (char === "'" || char === '"') {
      quote = char;
      tokenStarted = true;
      continue;
    }
    if (/\s/.test(char)) {
      if (tokenStarted) {
        tokens.push(current);
        current = '';
        tokenStarted = false;
      }
      continue;
    }
    if (SHELL_OPERATORS.has(char)) {
      return { valid: false, reason: 'SHELL_OPERATOR_NOT_ALLOWED' };
    }
    current += char;
    tokenStarted = true;
  }

  if (escaped) return { valid: false, reason: 'TRAILING_ESCAPE' };
  if (quote) return { valid: false, reason: 'UNTERMINATED_QUOTE' };
  if (tokenStarted) tokens.push(current);
  if (tokens.length === 0) return { valid: false, reason: 'COMMAND_REQUIRED' };

  const executable = tokens[0];
  const args = tokens.slice(1);
  if (executable.includes('/') || executable.includes('\\')) {
    return { valid: false, reason: 'EXECUTABLE_PATH_NOT_ALLOWED' };
  }
  if (!ALLOWED_EXECUTABLES.has(executable)) {
    return { valid: false, reason: 'EXECUTABLE_NOT_ALLOWED' };
  }
  if (args.length > MAX_ARGS) {
    return { valid: false, reason: 'TOO_MANY_ARGS' };
  }

  return { valid: true, executable, args };
}

